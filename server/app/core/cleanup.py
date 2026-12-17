"""Dọn file trung gian của job cũ (POST /system/cleanup; Thiết kế hệ thống, Thư mục dữ liệu).

API chạy đồng bộ ngay trong tiến trình (chỉ xoá file, không qua worker). Phạm vi:
- chỉ job status completed, failed hoặc cancelled có updated_at cũ hơn older_than_days, bỏ qua job mẫu
  (is_sample) và job đã archived (khi archive=true);
- archive=false: xoá audio/source_44k.wav, tts/tmp/, mix/ và các output/r{n} cũ (giữ bản mới nhất, xoá dòng
  outputs tương ứng); stems/, tts/, refs/ được giữ nên vẫn sửa và chạy lại được;
- archive=true: xoá thêm stems/, tts/, refs/ rồi đặt jobs.archived = true (mọi thao tác sửa hay chạy lại sau
  đó trả 409 JOB_ARCHIVED);
- không đụng /data/voices, /data/eval/mos, /data/eval/bench, /data/eval/runs; sổ credit không bị đụng tới.

Ngoài ra `sweep_preview_files` xoá file nghe thử quá 24 giờ (worker GPU gọi lúc khởi động và mỗi giờ,
ADR 0869).
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core import storage
from app.core.enums import AuditAction
from app.core.timeutil import utcnow
from app.db.models import Job, Output, User
from app.ids import IdPrefix, is_valid_id

logger = logging.getLogger(__name__)

# Thành phần bị dọn trong thư mục job, đường dẫn tương đối theo app.core.storage.
SHALLOW_TARGETS: tuple[str, ...] = ("audio/source_44k.wav", "tts/tmp", "mix")
DEEP_TARGETS: tuple[str, ...] = ("stems", "tts", "refs")
CLEANABLE_STATUSES: tuple[str, ...] = ("completed", "failed", "cancelled")
_OUTPUT_RUN_RE = re.compile(r"^r(\d+)$")
# File nghe thử tự xoá sau 24 giờ (Hợp đồng API, GET /tasks/{task_id}/audio).
PREVIEW_TTL_SEC = 24 * 3600
_JOB_PREVIEW_SUFFIXES: frozenset[str] = frozenset({".wav", ".json"})


@dataclass(frozen=True, slots=True)
class CleanupReport:
    """Kết quả một lần dọn (trùng các trường của CleanupResponse)."""

    dry_run: bool
    older_than_days: int
    archive: bool
    jobs: int
    archived_jobs: int
    freed_bytes: int
    job_ids: tuple[str, ...] = field(default=())


@dataclass(slots=True)
class _JobPlan:
    job_id: str
    paths: list[Path]
    old_runs: list[int]
    freed: int
    archive: bool


def _output_runs(job_id: str, db: Session) -> list[int]:
    """Các run_no có output: thư mục output/r{n} cộng dòng outputs (khớp cả khi một phía thiếu)."""
    runs: set[int] = set()
    out_root = storage.job_dir(job_id) / "output"
    if out_root.is_dir():
        for child in out_root.iterdir():
            match = _OUTPUT_RUN_RE.match(child.name)
            if match and child.is_dir():
                runs.add(int(match.group(1)))
    runs.update(db.scalars(select(Output.run_no).where(Output.job_id == job_id).distinct()))
    return sorted(runs)


def _plan_job(db: Session, job: Job, archive: bool) -> _JobPlan:
    root = storage.job_dir(job.id)
    targets = list(SHALLOW_TARGETS)
    deep = archive and not job.archived
    if deep:
        targets += [t for t in DEEP_TARGETS if t not in targets]
    paths: list[Path] = []
    for rel in targets:
        path = root / rel
        if path.exists() or path.is_symlink():
            # tts/tmp nằm trong tts: khi dọn sâu đã xoá cả tts thì không đếm hai lần.
            if any(path != p and path.is_relative_to(p) for p in paths):
                continue
            paths = [p for p in paths if not p.is_relative_to(path)]
            paths.append(path)
    runs = _output_runs(job.id, db)
    old_runs = runs[:-1] if len(runs) > 1 else []
    for run_no in old_runs:
        out_dir = storage.output_dir(job.id, run_no)
        if out_dir.exists():
            paths.append(out_dir)
    freed = sum(storage.dir_size_bytes(p) for p in paths)
    return _JobPlan(job.id, paths, old_runs, freed, deep)


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, ignore_errors=False)
    else:
        path.unlink(missing_ok=True)


def run_cleanup(
    older_than_days: int,
    dry_run: bool,
    archive: bool,
    *,
    db: Session,
    actor_id: str | None = None,
    ip: str | None = None,
) -> CleanupReport:
    """Tính (dry_run=true) hoặc dọn thật các job thoả phạm vi ở đầu module.

    - jobs: số job có ít nhất một thành phần bị (hoặc sẽ bị) xoá, hoặc vừa (sẽ) được lưu trữ; freed_bytes:
      tổng kích thước các thành phần đó (app.core.storage.dir_size_bytes), tính trước khi xoá.
    - archived_jobs: số job vừa đặt archived=true (0 khi dry_run hoặc archive=false).
    - Dọn thật: khoá dòng jobs (FOR NO KEY UPDATE SKIP LOCKED: job đang bị transaction khác khoá thì bỏ
      qua), xoá file trước, cập nhật CSDL (dòng outputs của các lượt cũ, jobs.archived) trong transaction của
      db, ghi một dòng admin_audit_log action system.cleanup (actor_id, ip, after = {older_than_days,
      archive, jobs, archived_jobs, freed_bytes}); người gọi commit.
    - older_than_days < 1: ValueError.
    """
    if isinstance(older_than_days, bool) or older_than_days < 1:
        raise ValueError("older_than_days phải từ 1 trở lên")
    cutoff = utcnow() - timedelta(days=older_than_days)
    stmt = (
        select(Job)
        .where(
            Job.status.in_(CLEANABLE_STATUSES),
            Job.updated_at < cutoff,
            Job.is_sample.is_(False),
        )
        .order_by(Job.created_at, Job.id)
    )
    if archive:
        stmt = stmt.where(Job.archived.is_(False))
    if not dry_run:
        stmt = stmt.with_for_update(skip_locked=True, key_share=True)
    jobs = list(db.scalars(stmt))
    plans = [_plan_job(db, job, archive) for job in jobs]
    touched = [p for p in plans if p.paths or p.old_runs or p.archive]
    freed = sum(p.freed for p in touched)
    archived_jobs = 0
    if not dry_run:
        by_id = {job.id: job for job in jobs}
        for plan in touched:
            for path in plan.paths:
                try:
                    _remove(path)
                except OSError:
                    logger.warning("Dọn dẹp: không xoá được %s", path, exc_info=True)
            if plan.old_runs:
                db.execute(
                    delete(Output).where(Output.job_id == plan.job_id, Output.run_no.in_(plan.old_runs))
                )
            if plan.archive:
                by_id[plan.job_id].archived = True
                archived_jobs += 1
        db.flush()
        if actor_id is not None:
            from app.admin.audit import audit

            actor = db.get(User, actor_id)
            if actor is not None:
                audit(
                    db,
                    actor,
                    AuditAction.SYSTEM_CLEANUP,
                    None,
                    None,
                    {
                        "older_than_days": older_than_days,
                        "archive": archive,
                        "jobs": len(touched),
                        "archived_jobs": archived_jobs,
                        "freed_bytes": freed,
                    },
                    None,
                    ip=ip,
                )
    return CleanupReport(
        dry_run=dry_run,
        older_than_days=older_than_days,
        archive=archive,
        jobs=len(touched),
        archived_jobs=archived_jobs,
        freed_bytes=freed,
        job_ids=tuple(p.job_id for p in touched),
    )


# ---- File nghe thử quá 24 giờ ----
@dataclass(frozen=True, slots=True)
class PreviewSweepReport:
    """Kết quả một lần sweep_preview_files: số file đã xoá và tổng dung lượng của chúng."""

    files: int
    freed_bytes: int


def _expired_files(directory: Path, cutoff: float, *, job_preview_only: bool) -> list[Path]:
    """File thường (không symlink) trong directory có mtime cũ hơn cutoff. job_preview_only: chỉ file nghe
    thử {task_id}.wav, {task_id}.json (tts/tmp của job còn bản sinh lần 1 của mức 1, không thuộc diện này)."""
    found: list[Path] = []
    try:
        entries = list(os.scandir(directory))
    except OSError:  # chưa có thư mục (job chưa từng nghe thử), không đọc được thư mục
        return found
    for entry in entries:
        if not entry.is_file(follow_symlinks=False):
            continue
        path = Path(entry.path)
        if job_preview_only and not (
            path.suffix in _JOB_PREVIEW_SUFFIXES and is_valid_id(path.stem, IdPrefix.TASK)
        ):
            continue
        try:
            if entry.stat(follow_symlinks=False).st_mtime < cutoff:
                found.append(path)
        except OSError:
            continue
    return found


def sweep_preview_files(
    max_age_sec: float = PREVIEW_TTL_SEC, *, now: float | None = None
) -> PreviewSweepReport:
    """Xoá file nghe thử cũ hơn max_age_sec (mặc định 24 giờ, theo mtime):

    - /data/voices/tmp/: mọi file thường (audio và file task .json của preview theo voice_id, log của lần chạy
      đó, file tải lên dở do tiến trình chết giữa chừng); thư mục này chỉ chứa file tạm;
    - /data/jobs/{job_id}/tts/tmp/: chỉ {task_id}.wav và {task_id}.json của preview theo nhân vật.

    Không đổi CSDL: task preview vẫn done, GET /tasks/{task_id}/audio trả 404 OUTPUT_NOT_FOUND khi file đã bị
    dọn. File không xoá được chỉ ghi cảnh báo."""
    cutoff = (time.time() if now is None else now) - max_age_sec
    candidates = _expired_files(storage.voices_tmp_dir(), cutoff, job_preview_only=False)
    jobs_root = storage.jobs_dir()
    try:
        job_dirs = [entry.name for entry in os.scandir(jobs_root) if entry.is_dir(follow_symlinks=False)]
    except OSError:
        job_dirs = []
    for name in job_dirs:
        if is_valid_id(name, IdPrefix.JOB):
            candidates += _expired_files(storage.tts_tmp_dir(name), cutoff, job_preview_only=True)
    files = 0
    freed = 0
    for path in candidates:
        try:
            size = path.stat().st_size
            path.unlink()
        except FileNotFoundError:
            continue
        except OSError:
            logger.warning("Không xoá được file nghe thử cũ %s", path, exc_info=True)
            continue
        files += 1
        freed += size
    if files:
        logger.info("Đã xoá %d file nghe thử quá hạn (%d byte)", files, freed)
    return PreviewSweepReport(files=files, freed_bytes=freed)
