"""app.core.tasks: tạo task lẻ, trùng việc, vị trí trong hàng, eta_hint, gỡ task khi huỷ job."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from app.core import tasks as task_service
from app.core.enums import TaskAction
from app.db.models import JobStage, Task, User
from app.db.session import SessionLocal, session_scope
from app.errors import ApiError
from tests.review_support import enqueued, gpu_online, seed_review_job, stream_events  # noqa: F401

pytestmark = pytest.mark.usefixtures("redis_client")


def _create(
    job_id: str | None, owner_id: str, kind: TaskAction, idxs: list[int], params: dict[str, Any] | None = None
) -> task_service.QueuedTask:
    from app.db.models import Job

    with SessionLocal() as db:
        job = db.get(Job, job_id) if job_id else None
        owner = db.get(User, owner_id)
        assert owner is not None
        queued = task_service.create_task(db, job, kind, idxs, params or {}, owner)
        db.commit()
        db.expunge(queued.task)
        return queued


@pytest.mark.usefixtures("gpu_online")
def test_queue_position_and_eta(
    make_user: Callable[..., Any],
    make_job: Callable[..., str],
    enqueued: list[Any],  # noqa: F811
    redis_client: Any,
) -> None:
    owner = make_user()
    job_a = seed_review_job(make_job, owner, with_audio=False, with_refs=False)
    job_b = seed_review_job(make_job, owner, with_audio=False, with_refs=False)
    first = _create(job_a, owner.id, TaskAction.RETRANSLATE, [1], {"hint": None})
    second = _create(job_b, owner.id, TaskAction.SYNTHESIZE, [1], {"seed": 1})
    third = _create(job_a, owner.id, TaskAction.ADDRESS_SUGGEST, [])
    assert (first.queue_position, second.queue_position, third.queue_position) == (1, 2, 3)
    assert first.eta_hint == "Đang nạp model, khoảng 30 giây"
    assert third.eta_hint == "Đang nạp model dịch, khoảng 30 giây"
    assert [call[0] for call in enqueued] == [job_a, job_b, job_a]

    with session_scope() as db:
        task = db.get(Task, first.task_id)
        assert task is not None
        task.status = "done"
        stage = db.get(JobStage, (job_b, "tts"))
        assert stage is not None
        stage.status = "running"
    with SessionLocal() as db:
        task = db.get(Task, second.task_id)
        assert task is not None
        assert task_service.task_queue_position(db, task) == 1
        assert task_service.eta_hint(db, task) == (
            f"Đang chờ khâu tts của {job_b} xong, sau đó nạp model khoảng 30 giây"
        )
        done = db.get(Task, first.task_id)
        assert done is not None
        assert task_service.task_queue_position(db, done) is None and task_service.eta_hint(db, done) is None
    events = stream_events(redis_client, job_a, "task.updated")
    assert [event["action"] for event in events] == ["retranslate", "address_suggest"]


@pytest.mark.usefixtures("gpu_online", "enqueued")
def test_pending_rules(make_user: Callable[..., Any], make_job: Callable[..., str]) -> None:
    owner = make_user()
    job_id = seed_review_job(make_job, owner, with_audio=False, with_refs=False)
    batch = _create(job_id, owner.id, TaskAction.SHORTEN, [2, 4], {"max_chars": {}})
    with SessionLocal() as db:
        assert [t.id for t in task_service.pending_tasks(db, job_id, segment_idxs=[4])] == [batch.task_id]
        assert task_service.pending_tasks(db, job_id, segment_idxs=[3]) == []
        assert task_service.pending_tasks(db, job_id, actions=[TaskAction.SYNTHESIZE]) == []
        assert task_service.pending_tasks(db, job_id, actions=[]) == []
        with pytest.raises(ApiError) as caught:
            task_service.ensure_no_pending_tasks(
                db, job_id, actions=[TaskAction.SHORTEN], segment_idxs=[1, 2, 3, 4], detail_key="segment_ids"
            )
        assert caught.value.details == {"segment_ids": ["seg_00002", "seg_00004"]}
        with pytest.raises(ApiError) as caught:
            task_service.ensure_no_pending_tasks(db, job_id)
        assert caught.value.details == {"task_ids": [batch.task_id]}
        with pytest.raises(ValueError):
            task_service.ensure_no_pending_tasks(db, job_id, detail_key="ids")
    with pytest.raises(ApiError) as caught:
        _create(job_id, owner.id, TaskAction.RETRANSLATE, [4])
    assert caught.value.code == "TASK_ALREADY_PENDING" and caught.value.details == {
        "task_ids": [batch.task_id]
    }
    # synthesize không trùng với shorten; address_suggest chỉ trùng address_suggest
    _create(job_id, owner.id, TaskAction.SYNTHESIZE, [4])
    _create(job_id, owner.id, TaskAction.ADDRESS_SUGGEST, [])
    with pytest.raises(ApiError):
        _create(job_id, owner.id, TaskAction.ADDRESS_SUGGEST, [])


@pytest.mark.usefixtures("enqueued")
def test_gpu_heartbeat_required(
    make_user: Callable[..., Any], make_job: Callable[..., str], fake_clock: Any
) -> None:
    from app.core.heartbeat import write_worker_status

    owner = make_user()
    job_id = seed_review_job(make_job, owner, with_audio=False, with_refs=False)
    with pytest.raises(ApiError) as caught:
        _create(job_id, owner.id, TaskAction.RETRANSLATE, [1])
    assert caught.value.code == "GPU_UNAVAILABLE"
    write_worker_status("gpu", {})
    fake_clock.advance(31)
    with pytest.raises(ApiError):
        _create(job_id, owner.id, TaskAction.RETRANSLATE, [1])
    write_worker_status("gpu", {})
    assert _create(job_id, owner.id, TaskAction.RETRANSLATE, [1]).queue_position == 1


@pytest.mark.usefixtures("gpu_online", "enqueued")
def test_create_task_shapes(make_user: Callable[..., Any], make_job: Callable[..., str]) -> None:
    owner = make_user()
    job_id = seed_review_job(make_job, owner, with_audio=False, with_refs=False)
    preview = _create(
        None, owner.id, TaskAction.PREVIEW, [], {"text": "Xin chào", "voice_id": "voice_3h8d1x7k"}
    )
    assert preview.task.job_id is None and preview.task.segment_idx is None
    assert preview.task.params == {"text": "Xin chào", "voice_id": "voice_3h8d1x7k"}
    for kind, idxs in [
        (TaskAction.RETRANSLATE, []),
        (TaskAction.ADDRESS_SUGGEST, [1]),
        (TaskAction.SHORTEN, [1, 1]),
    ]:
        with pytest.raises(ValueError):
            _create(job_id, owner.id, kind, idxs)
    with pytest.raises(ValueError):
        _create(None, owner.id, TaskAction.SYNTHESIZE, [1])


@pytest.mark.usefixtures("gpu_online", "enqueued")
def test_cancel_queued_tasks(
    make_user: Callable[..., Any],
    make_job: Callable[..., str],
    redis_client: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    revoked: list[str] = []
    monkeypatch.setattr(
        "app.worker.celery_app.celery_app.control.revoke", lambda celery_id: revoked.append(celery_id)
    )
    owner = make_user()
    job_id = seed_review_job(make_job, owner, with_audio=False, with_refs=False)
    queued = _create(job_id, owner.id, TaskAction.RETRANSLATE, [1])
    running = _create(job_id, owner.id, TaskAction.SYNTHESIZE, [2])
    with session_scope() as db:
        task = db.get(Task, running.task_id)
        assert task is not None
        task.status = "running"
    with SessionLocal() as db:
        removed = task_service.cancel_queued_tasks(db, job_id)
        db.commit()
    assert removed == [queued.task_id]
    with session_scope() as db:
        task = db.get(Task, queued.task_id)
        still = db.get(Task, running.task_id)
        assert task is not None and task.status == "failed" and task.finished_at is not None
        assert task.error == {
            "code": "STAGE_FAILED",
            "message": "Video đã bị huỷ nên việc này không chạy.",
            "details": {"reason": "job_cancelled"},
        }
        assert still is not None and still.status == "running"
    assert revoked == ["celery-1"]
    failed = [e for e in stream_events(redis_client, job_id, "task.updated") if e["status"] == "failed"]
    assert [e["task_id"] for e in failed] == [queued.task_id]
    assert failed[0]["error"]["details"] == {"reason": "job_cancelled"}
    with SessionLocal() as db:
        assert task_service.cancel_queued_tasks(db, job_id) == []
