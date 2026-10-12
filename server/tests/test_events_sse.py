"""GET /api/v1/jobs/{job_id}/events: SSE từ Redis Stream (Hợp đồng API, mục SSE).

Kiểm: quyền (401, 404 với job của người khác), header, retry và ảnh chụp job.status không id, gửi bù sau
Last-Event-ID, sự kiện mới đọc bằng XREAD, ping khi im lặng.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core import events
from app.routers import events as events_router


@pytest.fixture(autouse=True)
def _queue_position(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import orchestrator

    monkeypatch.setattr(orchestrator, "queue_position", lambda db, job_id: 1)


def parse_blocks(text: str) -> list[dict[str, Any]]:
    blocks = []
    for raw in text.split("\n\n"):
        if not raw.strip():
            continue
        block: dict[str, Any] = {}
        for line in raw.splitlines():
            key, _, value = line.partition(": ")
            block[key] = json.loads(value) if key == "data" else value
        blocks.append(block)
    return blocks


async def take(stream: AsyncIterator[str], n: int, timeout: float = 10.0) -> list[str]:
    out: list[str] = []

    async def _run() -> None:
        async for chunk in stream:
            out.append(chunk)
            if len(out) >= n:
                break

    await asyncio.wait_for(_run(), timeout)
    await stream.aclose()  # type: ignore[attr-defined]
    return out


SNAPSHOT = {"job_id": "job_7k2m9qxa", "status": "running", "previous": None}


def publish(job_id: str, progress: float) -> str:
    stream_id = events.stage_progress(job_id, stage="asr", progress=progress, job_progress=0.2)
    assert stream_id is not None
    return stream_id


def test_stream_sends_retry_snapshot_then_new_events(redis_client: Any) -> None:
    job_id = "job_7k2m9qxa"
    old = publish(job_id, 0.1)

    async def scenario() -> list[str]:
        stream = events_router.event_stream(
            job_id, SNAPSHOT, start_id=old, replay_from=None, ping_sec=5, retry_ms=3000
        )
        loop = asyncio.get_running_loop()
        loop.call_later(0.5, publish, job_id, 0.5)
        return await take(stream, 3)

    chunks = asyncio.run(scenario())
    assert chunks[0] == "retry: 3000\n\n"
    snapshot = parse_blocks(chunks[1])[0]
    assert "id" not in snapshot and snapshot["event"] == "job.status" and snapshot["data"] == SNAPSHOT
    new = parse_blocks(chunks[2])[0]
    assert new["event"] == "stage.progress" and new["data"]["progress"] == 0.5 and new["id"] > old


def test_stream_replays_after_last_event_id(redis_client: Any) -> None:
    job_id = "job_7k2m9qxa"
    first = publish(job_id, 0.1)
    second = publish(job_id, 0.2)
    third = publish(job_id, 0.3)

    async def scenario() -> list[str]:
        stream = events_router.event_stream(
            job_id, SNAPSHOT, start_id=first, replay_from=first, ping_sec=5, retry_ms=3000
        )
        return await take(stream, 4)

    chunks = asyncio.run(scenario())
    replayed = [parse_blocks(c)[0] for c in chunks[2:]]
    assert [b["id"] for b in replayed] == [second, third]
    assert [b["data"]["progress"] for b in replayed] == [0.2, 0.3]


def test_stream_pings_when_idle(redis_client: Any) -> None:
    async def scenario() -> list[str]:
        stream = events_router.event_stream(
            "job_7k2m9qxa", SNAPSHOT, start_id="0-0", replay_from=None, ping_sec=0.3, retry_ms=3000
        )
        return await take(stream, 3)

    chunks = asyncio.run(scenario())
    ping = parse_blocks(chunks[2])[0]
    assert ping["event"] == "ping" and "id" not in ping and "at" in ping["data"]


def test_events_requires_login_and_ownership(
    client: TestClient,
    make_user: Callable[..., Any],
    make_job: Callable[..., str],
    login_user: Callable[..., str],
) -> None:
    owner = make_user()
    other = make_user()
    job_id = make_job(owner, status="running", current_stage="asr")
    assert client.get(f"/api/v1/jobs/{job_id}/events").status_code == 401
    login_user(client, other)
    response = client.get(f"/api/v1/jobs/{job_id}/events")
    assert response.status_code == 404 and response.json()["error"]["code"] == "JOB_NOT_FOUND"
    assert client.get("/api/v1/jobs/job_zzzzzzzz/events").status_code == 404


def test_events_http_stream_headers_and_snapshot(
    client: TestClient,
    make_user: Callable[..., Any],
    make_job: Callable[..., str],
    login_user: Callable[..., str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = make_user()
    job_id = make_job(owner, status="running", current_stage="asr")
    login_user(client, owner)
    sent: list[dict[str, Any]] = []

    # Luồng thật không bao giờ tự đóng: dùng bản rút gọn chỉ phát retry, snapshot, một sự kiện rồi dừng.
    original = events_router.event_stream

    async def finite(*args: Any, **kwargs: Any) -> AsyncIterator[str]:
        sent.append(kwargs)
        count = 0
        async for chunk in original(*args, **kwargs):
            yield chunk
            count += 1
            if count >= 3:
                return

    monkeypatch.setattr(events_router, "event_stream", finite)
    first = publish(job_id, 0.1)
    second = publish(job_id, 0.4)
    response = client.get(
        f"/api/v1/jobs/{job_id}/events", headers={"Accept": "text/event-stream", "Last-Event-ID": first}
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    blocks = parse_blocks(response.text)
    assert response.text.startswith("retry: 3000\n\n")
    snapshot = blocks[1]
    assert snapshot["event"] == "job.status" and "id" not in snapshot
    data = snapshot["data"]
    assert data["job_id"] == job_id and data["status"] == "running" and data["previous"] is None
    assert data["current_stage"] == "asr" and data["queue_position"] == 1 and data["run_no"] == 1
    assert blocks[2]["id"] == second and blocks[2]["event"] == "stage.progress"
    assert sent[0]["replay_from"] == first


def test_events_without_last_event_id_starts_at_stream_end(
    client: TestClient,
    make_user: Callable[..., Any],
    make_job: Callable[..., str],
    login_user: Callable[..., str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = make_user()
    job_id = make_job(owner, status="queued")
    login_user(client, owner)
    last = publish(job_id, 0.1)
    seen: list[dict[str, Any]] = []

    async def finite(*args: Any, **kwargs: Any) -> AsyncIterator[str]:
        seen.append(kwargs)
        yield "retry: 3000\n\n"

    monkeypatch.setattr(events_router, "event_stream", finite)
    response = client.get(f"/api/v1/jobs/{job_id}/events", headers={"Last-Event-ID": "khong-hop-le"})
    assert response.status_code == 200
    assert seen[0]["start_id"] == last and seen[0]["replay_from"] is None
