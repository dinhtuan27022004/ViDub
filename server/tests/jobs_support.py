"""Hạ tầng test cho nhóm jobs (orchestrator, jobfile_sync, router jobs, outputs, me).

- `jobs_infra` (dùng autouse trong các module test): thay Celery bằng bộ ghi (không cần worker), ghi
  capabilities và heartbeat worker GPU vào Redis test, hạ ngưỡng chỗ trống đĩa.
- `media_files`: video thật rất ngắn sinh bằng ffmpeg (có tiếng, không tiếng, file hỏng).
- `run_stage(job_id, stage)`: giả lập runner: đặt khâu running, xuất job.json từ CSDL, ghi phần của khâu
  vào job.json như dubcore, rồi gọi orchestrator.on_stage_finished.
- `stream_events(redis, job_id)`: đọc lại các sự kiện trên events:{job_id}.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core import events, orchestrator, storage
from app.core import jobfile_sync as sync
from app.core.enums import StageName, StageStatus
from app.core.heartbeat import write_gpu_capabilities, write_worker_status
from app.core.job_options import clear_caches
from app.core.timeutil import utcnow
from app.db.models import Job, JobAddressMatrix, JobStage
from app.db.session import session_scope
from app.settings import get_settings

# Adapter TTS mặc định là indextts25_vi (ADR 0992; checkpoint chính chưa có mức 3); indextts2_vi
# (dinhthuan) là preset ở venv indextts nên đóng vai adapter chưa sẵn sàng.
CAPABILITIES: dict[str, Any] = {
    "tts": [
        {
            "name": "indextts25_vi",
            "clone": True,
            "needs_ref_text": False,
            "duration_modes": [1, 2],
            "languages": ["vi"],
            "available": True,
        },
        {
            "name": "f5tts_vi",
            "clone": True,
            "needs_ref_text": True,
            "duration_modes": [1, 2],
            "languages": ["vi"],
            "available": True,
        },
        {
            "name": "indextts2_vi",
            "clone": True,
            "needs_ref_text": False,
            "duration_modes": [1, 2],
            "languages": ["vi"],
            "available": False,
        },
        {
            "name": "mms_tts_vie",
            "clone": False,
            "needs_ref_text": False,
            "duration_modes": [1],
            "languages": ["vi"],
            "available": True,
        },
    ],
    "translate": [
        {"name": "llm_api", "languages": ["en", "zh"], "available": True},
        {"name": "qwen25_hf", "languages": ["en", "zh"], "available": True},
        {"name": "nllb200", "languages": ["en", "zh"], "available": False},
    ],
}


@dataclass
class Infra:
    sent: list[tuple[str, str, int]] = field(default_factory=list)
    revoked: list[str] = field(default_factory=list)
    single: list[tuple[str | None, list[str]]] = field(default_factory=list)

    def stages_sent(self, job_id: str) -> list[str]:
        return [stage for jid, stage, _attempt in self.sent if jid == job_id]


@pytest.fixture
def jobs_infra(redis_client: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[Infra]:
    infra = Infra()
    counter = {"n": 0}

    def fake_send(job_id: str, stage: StageName, attempt: int) -> str:
        counter["n"] += 1
        infra.sent.append((job_id, StageName(stage).value, attempt))
        return f"celery-{counter['n']}"

    def fake_single(job_id: str | None, task_ids: list[str]) -> str:
        infra.single.append((job_id, list(task_ids)))
        counter["n"] += 1
        return f"celery-task-{counter['n']}"

    from app.worker import celery_app as celery_module
    from app.worker import tasks as worker_tasks

    monkeypatch.setattr(orchestrator, "_send_stage", fake_send)
    monkeypatch.setattr(orchestrator, "_revoke", infra.revoked.append)
    monkeypatch.setattr(worker_tasks, "enqueue_single_tasks", fake_single)
    monkeypatch.setattr(
        celery_module.celery_app.control, "revoke", lambda *a, **k: infra.revoked.append(a[0])
    )
    monkeypatch.setenv("DISK_MIN_FREE_GB", "0.001")
    get_settings.cache_clear()
    clear_caches()
    write_gpu_capabilities(CAPABILITIES)
    write_worker_status("gpu", {"worker_id": "gpu@test"})
    yield infra
    clear_caches()


# ---- Media ----
def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], check=True, timeout=60)


@pytest.fixture(scope="session")
def media_files(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    root = tmp_path_factory.mktemp("jobs_media")
    ok = root / "phim_mau_01.mp4"
    _ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=3",
        "-f",
        "lavfi",
        "-i",
        "color=c=blue:s=64x48:d=3:r=10",
        "-shortest",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        str(ok),
    )
    silent = root / "khong_tieng.mp4"
    _ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "color=c=red:s=64x48:d=2:r=10",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        str(silent),
    )
    broken = root / "hong.mp4"
    broken.write_bytes(b"day khong phai video" * 100)
    return {"ok": ok, "silent": silent, "broken": broken}


def upload(
    client: TestClient,
    path: Path,
    *,
    filename: str | None = None,
    options: Any = None,
    expected: Any = None,
    url: str = "/api/v1/jobs",
    extra_files: dict[str, tuple[str, bytes, str]] | None = None,
    headers: dict[str, str] | None = None,
) -> Any:
    data: dict[str, str] = {}
    if options is not None:
        data["options"] = options if isinstance(options, str) else json.dumps(options)
    if expected is not None:
        data["expected_credits"] = str(expected)
    files: dict[str, tuple[str, bytes, str]] = {
        "file": (filename or path.name, path.read_bytes(), "video/mp4"),
        **(extra_files or {}),
    }
    return client.post(url, data=data, files=files, headers=headers)


def stream_events(redis_client: Any, job_id: str) -> list[tuple[str, dict[str, Any]]]:
    entries = redis_client.xrange(events.stream_key(job_id))
    return [(fields["event"], json.loads(fields["data"])) for _id, fields in entries]


def job_statuses(redis_client: Any, job_id: str) -> list[str]:
    return [data["status"] for event, data in stream_events(redis_client, job_id) if event == "job.status"]


# ---- Giả lập runner ----
SEGMENTS = [
    {
        "id": 1,
        "start": 0.2,
        "end": 1.2,
        "text": "Hello there.",
        "asr_confidence": 0.9,
        "words": [{"w": "Hello", "start": 0.2, "end": 0.6}, {"w": "there.", "start": 0.6, "end": 1.2}],
    },
    {
        "id": 2,
        "start": 1.4,
        "end": 2.6,
        "text": "How are you?",
        "asr_confidence": 0.5,
        "words": [{"w": "How", "start": 1.4, "end": 1.7}],
    },
]


def _touch(path: Path, data: bytes = b"RIFF0000WAVE") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def stage_writer(stage: StageName, job_dir: Path, doc: dict[str, Any]) -> None:
    """Phần job.json và file mà khâu dubcore ghi (dữ liệu nhỏ, đủ hợp lệ theo job.schema.json)."""
    if stage == StageName.EXTRACT:
        doc["duration"] = 3.0
        doc["has_video"] = True
        doc["audio"] = {
            "source_16k": "audio/source_16k.wav",
            "source_44k": "audio/source_44k.wav",
            "thumbnail": "audio/thumbnail.jpg",
            "source_preview": "input/source_preview.mp4",
        }
        for rel in ("audio/source_16k.wav", "audio/source_44k.wav"):
            _touch(job_dir / rel)
        _touch(job_dir / "audio/thumbnail.jpg", b"\xff\xd8\xff\xe0JPEG")
        _touch(job_dir / "input/source_preview.mp4", b"\x00\x00\x00\x18ftypisom" + b"\x00" * 100)
    elif stage == StageName.SEPARATE:
        doc["vocals"] = "stems/vocals.wav"
        doc["background"] = "stems/bgm.wav"
        _touch(job_dir / "stems/vocals.wav")
        _touch(job_dir / "stems/bgm.wav")
    elif stage == StageName.ASR:
        doc["segments"] = [dict(seg) for seg in SEGMENTS]
        doc["detected_lang"] = "en"
        doc["detected_lang_prob"] = 0.97
    elif stage == StageName.DIARIZE:
        doc["speakers"] = {
            "SPK_0": {
                "name": "SPK_0",
                "gender": "male",
                "voice_mode": "clone",
                "voice_id": None,
                "ref_audio": "refs/SPK_0.wav",
                "ref_spans": [{"start": 0.2, "end": 1.2}],
                "ref_duration": 1.0,
                "ref_text": "Hello there.",
                "ref_lang": "en",
                "ref_source": "auto",
            },
            "SPK_1": {
                "name": "SPK_1",
                "gender": "female",
                "voice_mode": "clone",
                "voice_id": None,
                "ref_audio": "refs/SPK_1.wav",
                "ref_spans": [{"start": 1.4, "end": 2.6}],
                "ref_duration": 1.2,
                "ref_text": "How are you?",
                "ref_lang": "en",
                "ref_source": "auto",
            },
        }
        for seg, label in zip(doc["segments"], ("SPK_0", "SPK_1"), strict=False):
            seg["speaker"] = label
        _touch(job_dir / "refs/SPK_0.wav")
        _touch(job_dir / "refs/SPK_1.wav")
    elif stage == StageName.TRANSLATE:
        # Như dubcore translate (docs/adr/1010): chưa có ma trận ready thì tự gợi ý (người nghe, ô), rồi tự
        # duyệt bản hiện tại.
        matrix = doc.get("address_matrix")
        if not isinstance(matrix, dict) or matrix.get("status") != "ready":
            matrix = {
                "version": 1,
                "status": "ready",
                "self_terms": {"SPK_0": "tôi", "SPK_1": "tôi"},
                "suggested_self_terms": {"SPK_0": "tôi", "SPK_1": "tôi"},
                "cells": [dict(cell) for cell in READY_CELLS],
            }
            for seg in doc["segments"]:
                seg["addressee"] = "SPK_1" if seg.get("speaker") == "SPK_0" else "SPK_0"
        matrix["approved_version"] = matrix["version"]
        matrix["approved_at"] = "2026-11-24T08:00:00Z"
        doc["address_matrix"] = matrix
        version = matrix["version"]
        for seg in doc["segments"]:
            if seg.get("vi_edited") and seg.get("vi"):
                continue
            seg["vi"] = f"Câu tiếng Việt {seg['id']}"
            seg["vi_max_chars"] = 17
            seg["vi_max_syllables"], seg["vi_min_syllables"] = 4, 3  # ngân sách âm tiết (ADR 0993)
            seg["vi_edited"] = False
            seg["translation"] = {"stale": False, "matrix_version": version}
            seg["flags"] = {"address_mismatch": seg["id"] == 2}
    elif stage == StageName.TTS:
        adapter = doc["options"]["tts"]["adapter"]
        for seg in doc["segments"]:
            seg["tts"] = {
                "audio": f"tts/{seg['id']}.wav",
                "adapter": adapter,
                "duration": 0.9,
                "target_duration": round(seg["end"] - seg["start"], 2),
                "duration_mode": doc["options"]["tts"]["duration_mode"],
                "speed": 1.0,
                "pre_speed": 1.0,
                "overflow_sec": 0.0,
                "seed": 7,
                "hash": f"h{seg['id']}",
                "strategy": "native",
                "attempts": 1,
            }
            seg["tts_stale"] = False
            _touch(job_dir / f"tts/{seg['id']}.wav")
    elif stage == StageName.MIX:
        run_no = doc["run"]["run_no"]
        adapter = doc["options"]["tts"]["adapter"]
        _touch(job_dir / f"output/r{run_no}/dubbed.mp4", b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 500)
        _touch(job_dir / f"output/r{run_no}/vi_audio.wav", b"RIFF" + b"\x00" * 300)
        _touch(job_dir / f"output/r{run_no}/preview.mp4", b"\x00\x00\x00\x18ftypisom" + b"\x00" * 200)
        subtitled = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 700
        _touch(job_dir / f"output/r{run_no}/dubbed_subtitled.mp4", subtitled)
        for seg in doc["segments"]:
            if isinstance(seg.get("tts"), dict):
                seg["tts"]["speed"] = 1.1 if seg["id"] == 2 else 1.0
                seg["tts"]["mix_atempo"] = seg["tts"]["speed"]
        doc["outputs"] = {
            "run_no": run_no,
            "tts_adapter": adapter,
            "video": f"output/r{run_no}/dubbed.mp4",
            "preview": f"output/r{run_no}/preview.mp4",
            "video_subtitled": f"output/r{run_no}/dubbed_subtitled.mp4",
            "dubbed_audio": f"output/r{run_no}/vi_audio.wav",
            "loudness_lufs": -16.2,
            "applied_speed": {"1": 1.0, "2": 1.1},
            "overflow": [],
        }


def claim_stage(job_id: str, stage: StageName) -> None:
    """Như StageRunner.claim: khâu pending của job running thành running, xuất job.json."""
    with session_scope() as db:
        row = db.get(JobStage, (job_id, stage.value))
        assert row is not None and row.status == StageStatus.PENDING, (stage, row and row.status)
        job = db.get(Job, job_id)
        assert job is not None and job.status == "running" and job.current_stage == stage.value
        row.status = StageStatus.RUNNING.value
        row.started_at = utcnow()
        row.heartbeat_at = utcnow()
        sync.export_job_json(db, job_id, stage)


def run_stage(
    job_id: str,
    stage: StageName,
    *,
    ok: bool = True,
    error: dict[str, Any] | None = None,
    writer: Callable[[StageName, Path, dict[str, Any]], None] = stage_writer,
) -> None:
    claim_stage(job_id, stage)
    job_dir = storage.job_dir(job_id)
    if ok:
        doc = json.loads((job_dir / "job.json").read_text(encoding="utf-8"))
        writer(stage, job_dir, doc)
        (job_dir / "job.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    orchestrator.on_stage_finished(
        job_id,
        stage,
        ok,
        error,
        stats=orchestrator.StageRunStats(
            adapter="mock", model=None, profile="dev", elapsed_sec=1.5, gpu_peak_mb=None
        ),
    )


def run_until_pause(job_id: str) -> str:
    """Chạy liên tiếp các khâu đang được đẩy cho tới khi job rời running; trả trạng thái job."""
    for _ in range(10):
        with session_scope() as db:
            job = db.get(Job, job_id)
            assert job is not None
            if job.status != "running":
                return job.status
            stage = StageName(str(job.current_stage))
        run_stage(job_id, stage)
    raise AssertionError("job chạy quá nhiều khâu")


def _cell(a: str, b: str, term: str | None, lines: int) -> dict[str, Any]:
    return {"from": a, "to": b, "term": term, "suggested_term": term, "edited": False, "line_count": lines}


READY_CELLS: tuple[dict[str, Any], ...] = (
    _cell("SPK_0", "SPK_1", "chị", 1),
    _cell("SPK_0", "all", None, 0),
    _cell("SPK_1", "SPK_0", "anh", 1),
    _cell("SPK_1", "all", None, 0),
)


def make_ready_matrix(job_id: str, *, approved: bool = False) -> None:
    """Ma trận xưng hô status ready (như sau address_suggest), lưu nhãn SPK_n như job.json."""
    with session_scope() as db:
        matrix = db.get(JobAddressMatrix, job_id)
        if matrix is None:
            matrix = JobAddressMatrix(job_id=job_id, status="ready", version=1, self_terms={}, cells=[])
            db.add(matrix)
        matrix.status = "ready"
        matrix.self_terms = {"SPK_0": "tôi", "SPK_1": "tôi"}
        matrix.suggested_self_terms = {"SPK_0": "tôi", "SPK_1": "tôi"}
        matrix.cells = [
            {
                "from": "SPK_0",
                "to": "SPK_1",
                "term": "chị",
                "suggested_term": "chị",
                "edited": False,
                "line_count": 1,
            },
            {
                "from": "SPK_0",
                "to": "all",
                "term": None,
                "suggested_term": None,
                "edited": False,
                "line_count": 0,
            },
            {
                "from": "SPK_1",
                "to": "SPK_0",
                "term": "anh",
                "suggested_term": "anh",
                "edited": False,
                "line_count": 1,
            },
            {
                "from": "SPK_1",
                "to": "all",
                "term": None,
                "suggested_term": None,
                "edited": False,
                "line_count": 0,
            },
        ]
        if approved:
            matrix.approved_version = matrix.version
            matrix.approved_at = utcnow()


def stage_status(job_id: str) -> dict[str, str]:
    with session_scope() as db:
        rows = db.scalars(select(JobStage).where(JobStage.job_id == job_id)).all()
        return {row.stage: row.status for row in rows}
