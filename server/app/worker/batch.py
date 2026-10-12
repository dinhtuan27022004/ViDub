"""Chế độ zip theo lô cho Colab/Kaggle (Giao diện nội bộ, ADR 0644, 0865), dùng bởi router internal.

GPU_MODE=batch: orchestrator không đẩy khâu GPU vào Celery mà để job running với thông báo chờ chạy theo lô.
Người vận hành tải bundle, chạy notebook, rồi gửi zip kết quả về.

- build_bundle: xuất CSDL ra job.json (runner-format, có khối run, options.tts.adapter,
  options.translation.adapter, ma trận đã duyệt) rồi nén job.json (bản trong zip có paths.voices_dir =
  "voices"), audio/, stems/, refs/ và voices/{voice_id}.wav của giọng được gán.
- import_results: kiểm zip, thay stems/, refs/, tts/ và job.json, rồi cho từng khâu GPU có kết quả (theo
  thứ tự separate, asr, diarize, translate, tts, bắt đầu từ khâu chưa xong đầu tiên) đặt running rồi gọi
  orchestrator.on_stage_finished như runner (nhập job.json vào CSDL, stage.completed, advance_job). Dừng khi
  khâu kế tiếp không có kết quả hoặc job rời running (ví dụ diarize xong thì chờ xác nhận nhân vật).
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import storage
from app.core.enums import GpuMode, StageName, StageStatus
from app.core.timeutil import utcnow
from app.db.models import Job, JobStage, Speaker
from app.db.session import get_for_update, lock_job, session_scope
from app.errors import ApiError, validation_error
from app.schemas.internal import BUNDLE_ALLOWED_DIRS, RESULTS_ALLOWED_DIRS
from app.settings import get_settings

logger = logging.getLogger(__name__)

BATCH_STAGES: tuple[StageName, ...] = (
    StageName.SEPARATE,
    StageName.ASR,
    StageName.DIARIZE,
    StageName.TRANSLATE,
    StageName.TTS,
)
BATCH_PROFILE = "batch"
ZIP_CHUNK = 1024 * 1024


@dataclass(frozen=True, slots=True)
class BatchImportResult:
    job_id: str
    imported_stages: tuple[StageName, ...]
    status: str
    next_stage: StageName | None


def _first_pending_gpu_stage(db: Session, job_id: str) -> StageName | None:
    rows = {row.stage: row.status for row in db.scalars(select(JobStage).where(JobStage.job_id == job_id))}
    for stage in BATCH_STAGES:
        if rows.get(stage.value) in (StageStatus.PENDING.value, StageStatus.RUNNING.value):
            return stage
    return None


def build_bundle(db: Session, job_id: str, out_path: Path) -> Path:
    """Xuất CSDL ra job.json rồi nén vào out_path (file .part rồi os.replace): job.json, audio/, stems/, refs/
    và voices/{voice_id}.wav của mọi giọng được gán (paths.voices_dir = "voices"). Không chép input/,
    output/, logs/. Ném ApiError JOB_NOT_FOUND, JOB_ARCHIVED. Trả out_path. Người gọi commit việc đổi
    json_version."""
    from app.core import jobfile_sync

    job = db.get(Job, job_id)
    if job is None:
        raise ApiError("JOB_NOT_FOUND")
    if job.archived:
        raise ApiError("JOB_ARCHIVED")
    storage.ensure_job_dirs(job_id)
    stage = _first_pending_gpu_stage(db, job_id)
    job_json = jobfile_sync.export_job_json(db, job_id, stage, force=True)
    document = json.loads(Path(job_json).read_text(encoding="utf-8"))
    paths = dict(document.get("paths") or {})
    paths["voices_dir"] = "voices"
    document["paths"] = paths
    voice_ids = sorted(
        {
            voice_id
            for voice_id in db.scalars(
                select(Speaker.voice_id).where(Speaker.job_id == job_id, Speaker.voice_id.is_not(None))
            )
            if voice_id
        }
    )
    root = storage.job_dir(job_id)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    part = storage.part_path(out_path)
    try:
        with zipfile.ZipFile(part, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
            archive.writestr("job.json", json.dumps(document, ensure_ascii=False, indent=2) + "\n")
            for sub in BUNDLE_ALLOWED_DIRS:
                if sub == "voices":
                    continue
                base = root / sub
                if not base.is_dir():
                    continue
                for path in sorted(base.rglob("*")):
                    if path.is_file() and not path.is_symlink() and not path.name.endswith(".part"):
                        archive.write(path, PurePosixPath(sub, *path.relative_to(base).parts).as_posix())
            for voice_id in voice_ids:
                voice_path = storage.voice_audio_path(voice_id)
                if voice_path.is_file():
                    archive.write(voice_path, f"voices/{voice_id}.wav")
                else:
                    logger.warning("Bundle %s: thiếu file giọng %s", job_id, voice_path)
        os.replace(part, out_path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return out_path


def check_results_allowed(db: Session, job_id: str) -> Job:
    """404 JOB_NOT_FOUND; 409 JOB_BUSY khi GPU_MODE khác batch hoặc job không running."""
    job = db.get(Job, job_id)
    if job is None:
        raise ApiError("JOB_NOT_FOUND")
    if str(get_settings().GPU_MODE) != str(GpuMode.BATCH) or job.status != "running":
        raise ApiError(
            "JOB_BUSY",
            "Chỉ nhận kết quả theo lô khi máy chủ ở chế độ batch và video đang chạy.",
            {"status": job.status, "gpu_mode": get_settings().GPU_MODE},
        )
    if job.archived:
        raise ApiError("JOB_ARCHIVED")
    return job


def _safe_member(name: str) -> str | None:
    """Tên trong zip -> đường dẫn tương đối hợp lệ, hoặc None nếu sai (tuyệt đối, .., thư mục lạ)."""
    if not name or "\\" in name or name.startswith("/") or ":" in name.split("/")[0]:
        return None
    parts = PurePosixPath(name).parts
    if any(part in ("..", ".") for part in parts):
        return None
    if name == "job.json":
        return name
    if len(parts) >= 2 and parts[0] in RESULTS_ALLOWED_DIRS:
        return PurePosixPath(*parts).as_posix()
    return None


def _validate_zip(archive: zipfile.ZipFile, job_id: str) -> dict[str, Any]:
    problems: list[tuple[str, str]] = []
    has_job_json = False
    for info in archive.infolist():
        if info.is_dir():
            name = info.filename.rstrip("/")
            top = name.split("/")[0]
            if name and (top in RESULTS_ALLOWED_DIRS and ".." not in name.split("/")):
                continue
            problems.append((info.filename, "thư mục không được phép trong zip kết quả"))
            continue
        mode = (info.external_attr >> 16) & 0o170000
        if mode == 0o120000:
            problems.append((info.filename, "không nhận liên kết tượng trưng"))
            continue
        if _safe_member(info.filename) is None:
            problems.append((info.filename, "chỉ nhận job.json, stems/, refs/, tts/"))
        if info.filename == "job.json":
            has_job_json = True
    if not has_job_json:
        problems.append(("job.json", "zip thiếu job.json"))
    if problems:
        raise validation_error(problems[:50])
    try:
        document = json.loads(archive.read("job.json").decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise validation_error([("job.json", f"không đọc được JSON: {exc}")]) from exc
    if not isinstance(document, dict):
        raise validation_error([("job.json", "phải là JSON object")])
    from dubcore.core.jobfile import validation_errors

    errors = validation_errors(document)
    if errors:
        raise validation_error([(f"job.json:{e['field']}", e["issue"]) for e in errors[:50]])
    doc_job_id = document.get("job_id")
    if doc_job_id is not None and doc_job_id != job_id:
        raise validation_error([("job.json:job_id", f"khác job {job_id}")])
    return document


def _has_results(stage: StageName, root: Path, document: Mapping[str, Any]) -> bool:
    segments = [s for s in document.get("segments") or [] if isinstance(s, Mapping)]
    if stage is StageName.SEPARATE:
        return (root / "stems" / "vocals.wav").is_file() and (root / "stems" / "bgm.wav").is_file()
    if not segments:
        return False
    if stage is StageName.ASR:
        return all(isinstance(s.get("text"), str) and s["text"].strip() for s in segments)
    if stage is StageName.DIARIZE:
        speakers = document.get("speakers")
        return bool(speakers) and all(s.get("speaker") for s in segments)
    if stage is StageName.TRANSLATE:
        return all(isinstance(s.get("vi"), str) and s["vi"].strip() for s in segments)
    if stage is StageName.TTS:
        for seg in segments:
            tts = seg.get("tts")
            audio = tts.get("audio") if isinstance(tts, Mapping) else None
            if not isinstance(audio, str) or not (root / audio).is_file():
                return False
        return True
    return False


def _install(archive: zipfile.ZipFile, job_id: str) -> None:
    """Giải nén vào thư mục tạm trong thư mục job rồi os.replace từng thư mục stems/, refs/, tts/ và
    job.json."""
    root = storage.job_dir(job_id)
    tmp = Path(tempfile.mkdtemp(prefix=".results-", dir=root))
    try:
        for info in archive.infolist():
            rel = _safe_member(info.filename)
            if info.is_dir() or rel is None:
                continue
            target = tmp / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst, ZIP_CHUNK)
        for sub in RESULTS_ALLOWED_DIRS:
            new_dir = tmp / sub
            if not new_dir.is_dir():
                continue
            dest = root / sub
            old = root / f".{sub}.old"
            if old.exists():
                shutil.rmtree(old)
            if dest.exists():
                os.replace(dest, old)
            os.replace(new_dir, dest)
            shutil.rmtree(old, ignore_errors=True)
        os.replace(tmp / "job.json", storage.job_json_path(job_id))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def import_results(db: Session, job_id: str, zip_path: Path) -> BatchImportResult:
    """Kiểm zip (chỉ job.json, stems/, refs/, tts/; không đường dẫn tuyệt đối hay ..; job.json đúng
    schemas/job.schema.json và cùng job id: sai thì ApiError VALIDATION_ERROR; không phải zip:
    UNSUPPORTED_MEDIA_TYPE), giải nén vào thư mục tạm trong /data/jobs/{job_id}/ rồi os.replace từng thư
    mục, rồi với từng khâu GPU có kết quả: đặt running và gọi orchestrator.on_stage_finished (nhập job.json
    vào CSDL như runner, khâu done, stage.completed, advance_job). Job không running hoặc GPU_MODE khác batch:
    ApiError JOB_BUSY. db chỉ dùng để kiểm; mỗi khâu chạy trong transaction riêng."""
    from app.core import orchestrator

    check_results_allowed(db, job_id)
    if not zipfile.is_zipfile(zip_path):
        raise ApiError("UNSUPPORTED_MEDIA_TYPE", "File gửi lên không phải zip.")
    with zipfile.ZipFile(zip_path) as archive:
        document = _validate_zip(archive, job_id)
        db.rollback()  # nhả snapshot đọc trước khi đổi file
        _install(archive, job_id)
    root = storage.job_dir(job_id)
    imported: list[StageName] = []
    for stage in BATCH_STAGES:
        with session_scope() as session:
            job = lock_job(session, job_id)
            if job is None or job.status != "running" or job.cancel_requested:
                break
            row = get_for_update(session, JobStage, (job_id, stage.value))
            if row is None or row.status in (StageStatus.DONE.value, StageStatus.SKIPPED.value):
                continue
            if row.status == StageStatus.FAILED.value or not _has_results(stage, root, document):
                break
            now = utcnow()
            row.status = StageStatus.RUNNING.value
            row.started_at = row.started_at or now
            row.heartbeat_at = now
            row.worker_id = "batch"
            row.profile = BATCH_PROFILE
            job.current_stage = stage.value
        stats = orchestrator.StageRunStats(
            adapter=None, model=None, profile=BATCH_PROFILE, elapsed_sec=None, gpu_peak_mb=None
        )
        orchestrator.on_stage_finished(job_id, stage, True, None, stats=stats)
        with session_scope() as session:
            done = session.get(JobStage, (job_id, stage.value))
            if done is None or done.status != StageStatus.DONE.value:
                break
        imported.append(stage)
    with session_scope() as session:
        job = session.get(Job, job_id)
        status = job.status if job is not None else "failed"
        next_stage = _first_pending_gpu_stage(session, job_id) if status in ("running", "queued") else None
        if next_stage is None and status in ("running", "queued"):
            mix = session.get(JobStage, (job_id, StageName.MIX.value))
            if mix is not None and mix.status == StageStatus.PENDING.value:
                next_stage = StageName.MIX
    return BatchImportResult(job_id, tuple(imported), status, next_stage)
