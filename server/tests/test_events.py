"""Sự kiện SSE qua Redis Stream events:{job_id} và quy tắc lưu job_events."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import events
from app.core.enums import PERSISTED_EVENT_TYPES, EventType
from app.db.models import JobEvent, JobStage
from app.db.session import lock_job, run_after_commit, session_scope
from app.settings import get_settings
from tests.conftest import Account


@pytest.fixture
def job_id(make_user: Callable[..., Account], make_job: Callable[..., str]) -> str:
    return make_job(make_user(), status="running", current_stage="asr")


def _stream(redis_client: Any, job_id: str) -> list[tuple[str, str, dict[str, Any]]]:
    return [
        (entry_id, fields["event"], json.loads(fields["data"]))
        for entry_id, fields in redis_client.xrange(events.stream_key(job_id))
    ]


def _job_events(db: Session, job_id: str) -> list[JobEvent]:
    db.expire_all()
    return list(db.scalars(select(JobEvent).where(JobEvent.job_id == job_id).order_by(JobEvent.id)))


def test_stream_key_and_persisted_types() -> None:
    assert events.stream_key("job_7k2m9qxa") == "events:job_7k2m9qxa"
    with pytest.raises(ValueError, match="ID không hợp lệ"):
        events.stream_key("job_../x")
    assert {event.value for event in PERSISTED_EVENT_TYPES} == {
        "job.status",
        "stage.started",
        "stage.completed",
        "stage.failed",
    }


def test_job_status_event_written_and_persisted(redis_client: Any, db: Session, job_id: str) -> None:
    stream_id = events.job_status(
        job_id,
        status="awaiting_review",
        previous="running",
        progress=0.6,
        current_stage=None,
        queue_position=None,
        cancel_requested=False,
        run_no=1,
        outputs_stale=False,
        error=None,
        note="Đã sửa 6 câu dịch",
    )
    assert stream_id
    ((entry_id, event, data),) = _stream(redis_client, job_id)
    assert entry_id == stream_id
    assert event == "job.status"
    assert set(data) == {
        "job_id",
        "status",
        "previous",
        "progress",
        "current_stage",
        "queue_position",
        "cancel_requested",
        "run_no",
        "outputs_stale",
        "error",
        "at",
    }
    assert data["status"] == "awaiting_review" and data["previous"] == "running"
    assert data["at"].endswith("Z")
    (row,) = _job_events(db, job_id)
    assert row.stream_id == stream_id
    assert row.type == "job.status"
    assert row.stage is None
    # note chỉ nằm trong bảng lưu vết, không gửi qua SSE.
    assert row.data["note"] == "Đã sửa 6 câu dịch"
    assert "note" not in data


def test_non_persisted_events(redis_client: Any, db: Session, job_id: str) -> None:
    events.stage_progress(
        job_id, stage="asr", progress=0.42, job_progress=0.23, message="Đã nhận dạng 131/312 giây"
    )
    events.segment_updated(
        job_id,
        segment_id="seg_00012",
        fields=["vi"],
        segment={"id": "seg_00012", "vi": "Sao giờ anh mới tới?"},
    )
    events.speaker_updated(
        job_id, speaker_id="spk_1", fields=["voice_mode"], affected_segments=63, speaker=None
    )
    events.task_updated(
        job_id, task_id="task_k2p9x4mz", action="synthesize", status="done", segment_id="seg_00012"
    )
    events.address_matrix_updated(
        job_id,
        reason="edited",
        version=3,
        status="ready",
        approved_version=None,
        stale_segments=["seg_00047"],
    )
    events.credit_updated(
        job_id, run_no=1, kind="dub", status="released", credits=6, hold_id="hld_9p3x7k2m", balance=24, held=0
    )
    kinds = [event for _id, event, _data in _stream(redis_client, job_id)]
    assert kinds == [
        "stage.progress",
        "segment.updated",
        "speaker.updated",
        "task.updated",
        "address_matrix.updated",
        "credit.updated",
    ]
    assert _job_events(db, job_id) == []
    data = {event: payload for _id, event, payload in _stream(redis_client, job_id)}
    assert data["segment.updated"]["task_id"] is None
    assert data["speaker.updated"]["speaker"] is None
    assert data["address_matrix.updated"]["stale_segments"] == ["seg_00047"]
    assert data["address_matrix.updated"]["changed_cells"] == []
    assert data["credit.updated"] == {
        "job_id": job_id,
        "run_no": 1,
        "kind": "dub",
        "status": "released",
        "credits": 6,
        "hold_id": "hld_9p3x7k2m",
        "balance": 24,
        "held": 0,
        "at": data["credit.updated"]["at"],
    }


def test_stage_events_are_persisted_with_stage(redis_client: Any, db: Session, job_id: str) -> None:
    events.stage_started(job_id, stage="asr", run_no=1, adapter="faster_whisper", message="Đang nạp model")
    events.stage_completed(
        job_id, stage="asr", status="done", elapsed_sec=48.2, job_progress=0.35, summary={"segments": 142}
    )
    events.stage_failed(
        job_id,
        stage="diarize",
        error={"code": "GPU_OUT_OF_MEMORY", "message": "Hết bộ nhớ GPU", "details": {"downgraded": True}},
    )
    rows = _job_events(db, job_id)
    assert [(row.type, row.stage) for row in rows] == [
        ("stage.started", "asr"),
        ("stage.completed", "asr"),
        ("stage.failed", "diarize"),
    ]
    assert rows[1].data["summary"] == {"segments": 142}
    with pytest.raises(ValueError, match="done hoặc skipped"):
        events.stage_completed(job_id, stage="asr", status="failed", elapsed_sec=1, job_progress=0)


def test_after_commit_publishes_only_on_commit(redis_client: Any, db: Session, job_id: str) -> None:
    stage = db.get(JobStage, (job_id, "asr"))
    assert stage is not None
    stage.progress = 0.5
    assert (
        events.stage_started(job_id, stage="asr", run_no=1, adapter="faster_whisper", after_commit=db) is None
    )
    assert _stream(redis_client, job_id) == []
    db.rollback()
    assert _stream(redis_client, job_id) == []

    stage = db.get(JobStage, (job_id, "asr"))
    assert stage is not None
    stage.progress = 0.6
    events.stage_started(job_id, stage="asr", run_no=1, adapter="faster_whisper", after_commit=db)
    db.commit()
    assert [event for _id, event, _data in _stream(redis_client, job_id)] == ["stage.started"]
    assert [row.type for row in _job_events(db, job_id)] == ["stage.started"]


def test_persisted_event_not_blocked_by_job_lock(redis_client: Any, db: Session, job_id: str) -> None:
    """Phát job.status ngay trong transaction đang khoá job không được treo (FOR NO KEY UPDATE)."""
    with session_scope() as session:
        job = lock_job(session, job_id)
        assert job is not None
        started = time.monotonic()
        events.job_status(
            job_id,
            status="running",
            previous="queued",
            progress=0.0,
            current_stage="extract",
            queue_position=1,
            cancel_requested=False,
            run_no=1,
            outputs_stale=False,
            error=None,
        )
        assert time.monotonic() - started < 2
    assert [row.type for row in _job_events(db, job_id)] == ["job.status"]


def test_run_after_commit_without_transaction_runs_now(db: Session) -> None:
    calls: list[str] = []
    run_after_commit(db, lambda: calls.append("ngay"))
    assert calls == ["ngay"]


def test_after_commit_callback_error_does_not_break_commit(db: Session, job_id: str) -> None:
    def boom() -> None:
        raise RuntimeError("lỗi trong callback")

    stage = db.get(JobStage, (job_id, "extract"))
    assert stage is not None
    stage.message = "thử"
    run_after_commit(db, boom)
    db.commit()
    db.expire_all()
    stage = db.get(JobStage, (job_id, "extract"))
    assert stage is not None and stage.message == "thử"


def test_ping_cannot_be_streamed(redis_client: Any, job_id: str) -> None:
    with pytest.raises(ValueError, match="ping"):
        events.emit(job_id, EventType.PING, events.ping_payload())
    assert set(events.ping_payload()) == {"at"}


def test_maxlen_trims_and_replay_reports_gap(
    redis_client: Any, job_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("EVENTS_STREAM_MAXLEN", "5")
    get_settings.cache_clear()
    ids = [
        events.stage_progress(job_id, stage="tts", progress=i / 300, job_progress=0.6, message=f"câu {i}")
        for i in range(300)
    ]
    length = redis_client.xlen(events.stream_key(job_id))
    assert length < 300  # MAXLEN ~ cắt theo khối, không cần đúng 5
    replay, trimmed = events.replay_after(job_id, ids[0])
    assert trimmed is True
    assert replay and replay[-1][0] == ids[-1]
    recent, trimmed_recent = events.replay_after(job_id, ids[-3])
    assert trimmed_recent is False
    assert [entry[0] for entry in recent] == ids[-2:]
    _none, bad = events.replay_after(job_id, "khong-phai-id")
    assert bad is True


def test_sse_format() -> None:
    block = events.sse_format(
        "job.status", {"job_id": "job_7k2m9qxa", "status": "running"}, "1791369553000-0"
    )
    assert block == (
        'id: 1791369553000-0\nevent: job.status\ndata: {"job_id":"job_7k2m9qxa","status":"running"}\n\n'
    )
    assert events.sse_format("ping", {"at": "2026-10-07T10:39:28Z"}).startswith("event: ping\n")


def test_snapshot_has_no_previous() -> None:
    snapshot = events.job_status_snapshot(
        "job_7k2m9qxa",
        status="running",
        progress=0.23,
        current_stage="asr",
        queue_position=1,
        cancel_requested=False,
        run_no=1,
        outputs_stale=False,
        error=None,
    )
    assert snapshot["previous"] is None
    assert snapshot["status"] == "running"
