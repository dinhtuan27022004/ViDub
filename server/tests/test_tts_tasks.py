"""POST /tts/preview, GET /tasks/{task_id}, GET /tasks/{task_id}/audio (Hợp đồng API, TTS và task lẻ)."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core import storage
from app.core.enums import JobStatus
from app.core.heartbeat import write_gpu_capabilities, write_worker_status
from app.core.timeutil import utcnow
from app.db.models import JobStage, Task
from app.db.session import session_scope, unique_id
from app.settings import get_settings
from tests.conftest import Account
from tests.test_voices_library import add_speaker, add_voice

PREVIEW = "/api/v1/tts/preview"
TASKS = "/api/v1/tasks"

CAPABILITIES: dict[str, Any] = {
    "tts": [
        {"name": "indextts25_vi", "available": True, "clone": True, "needs_ref_text": False,
         "duration_modes": [1, 2]},
        {"name": "indextts2_vi", "available": True, "clone": True, "needs_ref_text": False,
         "duration_modes": [1, 2]},
        {"name": "f5tts_vi", "available": True, "clone": True, "needs_ref_text": True,
         "duration_modes": [1, 2]},
        {"name": "vixtts", "available": False, "clone": True, "needs_ref_text": False,
         "duration_modes": [1]},
    ],
    "translate": [],
}  # fmt: skip


@pytest.fixture
def enqueued(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str | None, list[str]]]:
    """Ghi lại các lần đẩy Celery thay vì gửi thật."""
    calls: list[tuple[str | None, list[str]]] = []

    def _fake(job_id: str | None, task_ids: list[str]) -> str:
        calls.append((job_id, list(task_ids)))
        return f"celery-{len(calls)}"

    monkeypatch.setattr("app.worker.tasks.enqueue_single_tasks", _fake)
    return calls


@pytest.fixture
def gpu_ready(redis_client: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    # Máy chạy test có thể rất chậm (vài chục giây giữa fixture và request): nới hạn heartbeat để worker GPU
    # giả không bị coi là mất heartbeat giữa chừng.
    monkeypatch.setenv("WORKER_HEARTBEAT_TIMEOUT_SEC", "3600")
    get_settings.cache_clear()
    write_gpu_capabilities(CAPABILITIES)
    write_worker_status("gpu", {"worker_id": "gpu@test"})


def _code(response: Any) -> str:
    return str(response.json()["error"]["code"])


def add_task(
    owner_id: str,
    *,
    action: str = "preview",
    status: str = "queued",
    job_id: str | None = None,
    segment_idx: int | None = None,
    result: dict[str, Any] | None = None,
    error: dict[str, Any] | None = None,
) -> str:
    with session_scope() as db:
        task_id = unique_id(db, Task)
        db.add(
            Task(
                id=task_id,
                job_id=job_id,
                owner_id=owner_id,
                segment_idx=segment_idx,
                action=action,
                status=status,
                params={},
                result=result,
                error=error,
                finished_at=utcnow() if status in ("done", "failed") else None,
            )
        )
    return task_id


# ---- POST /tts/preview ----
def test_preview_by_voice_creates_task(
    client: TestClient,
    make_user: Callable[..., Account],
    login_user: Callable[..., str],
    gpu_ready: None,
    enqueued: list[tuple[str | None, list[str]]],
) -> None:
    me = make_user()
    voice_id = add_voice(None, ref_text=None)
    login_user(client, me)
    response = client.post(PREVIEW, json={"text": " Sao giờ anh mới tới? ", "voice_id": voice_id, "seed": 42})
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status"] == "queued"
    assert body["queue_position"] == 1
    with session_scope() as db:
        task = db.get(Task, body["task_id"])
        assert task is not None
        assert task.action == "preview"
        assert task.status == "queued"
        assert task.owner_id == me.id
        assert task.job_id is None
        assert task.params == {
            "text": "Sao giờ anh mới tới?",
            "voice_id": voice_id,
            "seed": 42,
            "adapter": "indextts25_vi",  # adapter mặc định (ADR 0992)
        }
    assert enqueued == [(None, [body["task_id"]])]

    second = client.post(PREVIEW, json={"text": "Câu hai", "voice_id": voice_id, "adapter": "indextts2_vi"})
    assert second.json()["queue_position"] == 2


def test_preview_by_speaker_uses_job_adapter(
    client: TestClient,
    make_user: Callable[..., Account],
    login_user: Callable[..., str],
    make_job: Callable[..., str],
    gpu_ready: None,
    enqueued: list[tuple[str | None, list[str]]],
    redis_client: Any,
) -> None:
    me = make_user()
    options = {
        "source_lang": "auto",
        "diarize": {"enabled": True, "min_speakers": None, "max_speakers": None},
        "translation": {"adapter": "qwen25_hf", "max_chars_per_second": 17, "glossary": []},
        "tts": {"adapter": "f5tts_vi", "duration_mode": 2, "default_voice": "clone"},
        "mix": {"ducking_db": -12, "max_atempo": 1.3, "burn_subtitles": False},
    }
    job_id = make_job(me, status=JobStatus.AWAITING_SPEAKERS.value, options=options)
    add_speaker(job_id, "SPK_0")
    login_user(client, me)
    response = client.post(PREVIEW, json={"text": "Thử nghe", "job_id": job_id, "speaker_id": "spk_0"})
    assert response.status_code == 202, response.text
    task_id = response.json()["task_id"]
    with session_scope() as db:
        task = db.get(Task, task_id)
        assert task is not None
        assert task.job_id == job_id
        assert task.params["speaker_id"] == "spk_0"
        assert task.params["adapter"] == "f5tts_vi"
    assert enqueued == [(job_id, [task_id])]
    events = [
        json.loads(fields["data"])
        for _, fields in redis_client.xrange(f"events:{job_id}")
        if fields["event"] == "task.updated"
    ]
    assert events[0]["task_id"] == task_id
    assert events[0]["status"] == "queued"


def test_preview_validation_and_ownership(
    client: TestClient,
    make_user: Callable[..., Account],
    login_user: Callable[..., str],
    make_job: Callable[..., str],
    gpu_ready: None,
    enqueued: list[tuple[str | None, list[str]]],
) -> None:
    me, other = make_user(), make_user()
    others_voice = add_voice(other.id)
    my_voice = add_voice(me.id, ref_text=None)
    others_job = make_job(other)
    my_job = make_job(me, status=JobStatus.AWAITING_SPEAKERS.value)
    login_user(client, me)

    def post(**body: Any) -> Any:
        return client.post(PREVIEW, json={"text": "Xin chào", **body})

    assert post(voice_id=my_voice, job_id=my_job, speaker_id="spk_0").status_code == 400
    assert client.post(PREVIEW, json={"text": "Xin chào"}).status_code == 400
    assert client.post(PREVIEW, json={"text": "  ", "voice_id": my_voice}).status_code == 400
    assert client.post(PREVIEW, json={"text": "a" * 201, "voice_id": my_voice}).status_code == 400
    assert _code(post(voice_id=others_voice)) == "VOICE_NOT_FOUND"
    assert _code(post(voice_id="voice_00000000")) == "VOICE_NOT_FOUND"
    assert _code(post(job_id=others_job, speaker_id="spk_0")) == "JOB_NOT_FOUND"
    assert _code(post(job_id=my_job, speaker_id="spk_7")) == "SPEAKER_NOT_FOUND"
    assert _code(post(job_id=my_job, speaker_id="khong-hop-le")) == "SPEAKER_NOT_FOUND"

    unknown = post(voice_id=my_voice, adapter="khong_co")
    assert unknown.status_code == 422
    assert unknown.json()["error"]["details"]["field"] == "adapter"
    unavailable = post(voice_id=my_voice, adapter="vixtts")
    assert unavailable.status_code == 422
    assert unavailable.json()["error"]["details"]["reason"] == "adapter_unavailable"
    needs_text = post(voice_id=my_voice, adapter="f5tts_vi")
    assert needs_text.status_code == 422
    assert needs_text.json()["error"]["details"]["reason"] == "ref_text_required"
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(Task)) == 0
    assert enqueued == []


def test_preview_gpu_offline_creates_nothing(
    client: TestClient,
    make_user: Callable[..., Account],
    login_user: Callable[..., str],
    redis_client: Any,
    enqueued: list[tuple[str | None, list[str]]],
) -> None:
    write_gpu_capabilities(CAPABILITIES)  # có capabilities nhưng không có heartbeat
    voice_id = add_voice(None)
    login_user(client, make_user())
    response = client.post(PREVIEW, json={"text": "Xin chào", "voice_id": voice_id})
    assert response.status_code == 503
    assert _code(response) == "GPU_UNAVAILABLE"
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(Task)) == 0
    assert enqueued == []


def test_preview_rate_limit(
    client: TestClient,
    make_user: Callable[..., Account],
    login_user: Callable[..., str],
    gpu_ready: None,
    enqueued: list[tuple[str | None, list[str]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TTS_PREVIEW_USER_PER_HOUR", "2")
    get_settings.cache_clear()
    voice_id = add_voice(None)
    login_user(client, make_user())
    for _ in range(2):
        assert client.post(PREVIEW, json={"text": "Xin chào", "voice_id": voice_id}).status_code == 202
    limited = client.post(PREVIEW, json={"text": "Xin chào", "voice_id": voice_id})
    assert limited.status_code == 429
    assert _code(limited) == "RATE_LIMITED"
    assert int(limited.headers["retry-after"]) > 0


def test_preview_requires_login(client: TestClient) -> None:
    assert client.post(PREVIEW, json={"text": "Xin chào", "voice_id": "voice_00000000"}).status_code == 401


# ---- GET /tasks/{task_id} ----
def test_get_task_states(
    client: TestClient,
    make_user: Callable[..., Account],
    login_user: Callable[..., str],
    make_job: Callable[..., str],
) -> None:
    me, other = make_user(), make_user()
    job_id = make_job(me, status=JobStatus.AWAITING_REVIEW.value)
    queued = add_task(me.id)
    done = add_task(
        me.id,
        status="done",
        result={"audio_url": "/api/v1/tasks/x/audio", "duration": 2.41, "adapter": "indextts2_vi"},
    )
    failed = add_task(
        me.id,
        action="synthesize",
        status="failed",
        job_id=job_id,
        segment_idx=12,
        error={
            "code": "TTS_FAILED",
            "message": "Adapter f5tts_vi trả về audio rỗng",
            "details": {"adapter": "f5tts_vi", "adapter_code": "EMPTY_AUDIO"},
        },
    )
    others = add_task(other.id)
    login_user(client, me)

    body = client.get(f"{TASKS}/{queued}").json()
    assert body["status"] == "queued"
    assert body["eta_hint"] == "Đang nạp model, khoảng 30 giây"
    assert body["result"] is None
    assert body["job_id"] is None
    assert body["segment_id"] is None
    assert body["finished_at"] is None

    body = client.get(f"{TASKS}/{done}").json()
    assert body == {
        "task_id": done,
        "action": "preview",
        "status": "done",
        "job_id": None,
        "segment_id": None,
        "result": {"audio_url": "/api/v1/tasks/x/audio", "duration": 2.41, "adapter": "indextts2_vi"},
        "error": None,
        "eta_hint": None,
        "created_at": body["created_at"],
        "finished_at": body["finished_at"],
    }
    assert body["finished_at"] is not None

    body = client.get(f"{TASKS}/{failed}").json()
    assert body["segment_id"] == "seg_00012"
    assert body["job_id"] == job_id
    assert body["error"]["code"] == "TTS_FAILED"
    assert body["error"]["details"]["adapter_code"] == "EMPTY_AUDIO"
    assert body["eta_hint"] is None

    assert _code(client.get(f"{TASKS}/{others}")) == "TASK_NOT_FOUND"
    assert _code(client.get(f"{TASKS}/task_khong")) == "TASK_NOT_FOUND"


# ---- GET /tasks/{task_id}/audio ----
def test_task_audio(
    client: TestClient,
    make_user: Callable[..., Account],
    login_user: Callable[..., str],
    make_job: Callable[..., str],
) -> None:
    me = make_user()
    job_id = make_job(me, status=JobStatus.AWAITING_SPEAKERS.value)
    by_voice = add_task(me.id, status="done")
    by_speaker = add_task(me.id, status="done", job_id=job_id)
    queued = add_task(me.id)
    synth = add_task(me.id, action="synthesize", status="done", job_id=job_id, segment_idx=1)
    missing = add_task(me.id, status="done")
    storage.atomic_write_bytes(storage.voice_preview_path(by_voice), b"RIFF" + b"\x00" * 300)
    storage.atomic_write_bytes(storage.job_preview_path(job_id, by_speaker), b"RIFF" + b"\x01" * 200)
    login_user(client, me)

    response = client.get(f"{TASKS}/{by_voice}/audio")
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert response.headers["content-disposition"] == f'inline; filename="{by_voice}.wav"'
    assert len(response.content) == 304
    partial = client.get(f"{TASKS}/{by_voice}/audio", headers={"Range": "bytes=0-9"})
    assert partial.status_code == 206
    assert partial.headers["content-range"] == "bytes 0-9/304"
    assert len(client.get(f"{TASKS}/{by_speaker}/audio").content) == 204
    for task_id in (queued, synth, missing):
        response = client.get(f"{TASKS}/{task_id}/audio")
        assert response.status_code == 404
        assert _code(response) == "OUTPUT_NOT_FOUND"


def test_eta_hint_while_gpu_stage_runs(
    client: TestClient,
    make_user: Callable[..., Account],
    login_user: Callable[..., str],
    make_job: Callable[..., str],
) -> None:
    me = make_user()
    running_job = make_job(
        me, status=JobStatus.RUNNING.value, stages={"extract": "done", "separate": "running"}
    )
    with session_scope() as db:
        stage = db.get(JobStage, (running_job, "separate"))
        assert stage is not None
        stage.started_at = utcnow() - timedelta(seconds=10)
    queued = add_task(me.id)
    login_user(client, me)
    body = client.get(f"{TASKS}/{queued}").json()
    expected = f"Đang chờ khâu separate của {running_job} xong, sau đó nạp model khoảng 30 giây"
    assert body["eta_hint"] == expected
