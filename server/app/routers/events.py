"""Router events: Sự kiện.

Endpoint: GET /jobs/{job_id}/events (SSE, CurrentUser, OwnedJob); đọc Redis Stream qua app.core.events. Không
giữ session CSDL trong lúc stream (DbSession đóng khi hàm endpoint trả về).

Luồng (Hợp đồng API, mục SSE): mỗi lần kết nối gửi `retry: 3000`, rồi một job.status ảnh chụp không có id
(previous null), rồi gửi bù các sự kiện sau Last-Event-ID bằng XRANGE từ events:{job_id} (id quá cũ đã bị cắt
thì frontend tự tải lại job, segments, speakers), sau đó đẩy sự kiện mới bằng XREAD BLOCK; ping không id mỗi
15 giây. Mỗi sự kiện có `id:` là id của stream, `event:` là loại, `data:` là JSON một dòng. Luồng giữ mở ở mọi
trạng thái job.

Không có Last-Event-ID: id cuối của stream được đọc TRƯỚC khi chụp trạng thái job, rồi XREAD bắt đầu từ id đó,
nên sự kiện phát giữa lúc chụp và lúc đọc không bị mất (có thể lặp trạng thái, vô hại) (ADR 0864).
"""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator, Mapping
from typing import Annotated, Any, cast

import anyio
from fastapi import APIRouter, Header
from fastapi.responses import StreamingResponse

from app.auth.deps import OwnedJob
from app.core import events
from app.core.redis import async_redis, get_redis
from app.db.session import DbSession
from app.schemas.common import error_responses
from app.settings import get_settings

logger = logging.getLogger(__name__)

router = APIRouter(tags=["events"])

SSE_MEDIA_TYPE = "text/event-stream"
SSE_RETRY_MS = 3000
SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Accel-Buffering": "no",  # Nginx không gom bộ đệm luồng SSE
    "Connection": "keep-alive",
}
XREAD_COUNT = 100
REDIS_RETRY_SEC = 1.0


def _last_stream_id(job_id: str) -> str:
    """Id mục cuối của events:{job_id}; stream rỗng thì "0-0" (đọc mọi sự kiện sau đó)."""
    try:
        entries = cast("list[tuple[str, Any]]", get_redis().xrevrange(events.stream_key(job_id), count=1))
    except Exception:
        logger.warning("SSE: không đọc được id cuối của stream %s", job_id, exc_info=True)
        return "$"
    return entries[0][0] if entries else "0-0"


def _ping_block() -> str:
    return events.sse_format("ping", events.ping_payload())


async def event_stream(
    job_id: str,
    snapshot: Mapping[str, Any],
    *,
    start_id: str,
    replay_from: str | None,
    ping_sec: float,
    retry_ms: int,
) -> AsyncIterator[str]:
    """Sinh các khối SSE: retry, ảnh chụp job.status, sự kiện gửi bù (sau replay_from), rồi sự kiện mới đọc
    bằng XREAD BLOCK từ start_id; ping khi im lặng ping_sec giây. Chạy tới khi client ngắt kết nối."""
    yield f"retry: {retry_ms}\n\n"
    yield events.sse_format("job.status", snapshot)
    cursor = start_id
    if replay_from is not None:
        try:
            replayed, trimmed = await anyio.to_thread.run_sync(
                lambda: events.replay_after(job_id, replay_from)
            )
        except Exception:
            logger.warning("SSE: không gửi bù được cho %s", job_id, exc_info=True)
            replayed, trimmed = [], True
        if trimmed:
            logger.info("SSE %s: Last-Event-ID %s đã bị cắt, frontend tự tải lại", job_id, replay_from)
        for stream_id, event_type, data in replayed:
            yield events.sse_format(event_type, data, stream_id)
            cursor = stream_id
        if not replayed and not trimmed:
            cursor = replay_from
    key = events.stream_key(job_id)
    block_ms = max(100, int(ping_sec * 1000))
    last_sent = time.monotonic()
    async with async_redis(socket_timeout=ping_sec + 10) as client:
        while True:
            wait_ms = max(100, min(block_ms, int((last_sent + ping_sec - time.monotonic()) * 1000)))
            try:
                if cursor == "$":
                    cursor = await _async_last_id(client, key)
                response = await client.xread({key: cursor}, count=XREAD_COUNT, block=wait_ms)
            except Exception:
                logger.warning("SSE %s: lỗi đọc Redis, thử lại", job_id, exc_info=True)
                await anyio.sleep(REDIS_RETRY_SEC)
                response = None
            sent_any = False
            for _stream, entries in response or []:
                for stream_id, fields in entries:
                    cursor = stream_id
                    try:
                        event_type, data = events.parse_entry(fields)
                    except (KeyError, ValueError):
                        logger.warning("SSE %s: bỏ mục stream hỏng %s", job_id, stream_id)
                        continue
                    yield events.sse_format(event_type, data, stream_id)
                    sent_any = True
            if sent_any:
                last_sent = time.monotonic()
            elif time.monotonic() - last_sent >= ping_sec:
                yield _ping_block()
                last_sent = time.monotonic()


async def _async_last_id(client: Any, key: str) -> str:
    entries = await client.xrevrange(key, count=1)
    return entries[0][0] if entries else "0-0"


@router.get(
    "/jobs/{job_id}/events",
    response_class=StreamingResponse,
    response_model=None,
    summary="Luồng Server-Sent Events: trạng thái, tiến độ và thay đổi của job",
    responses={
        200: {
            "description": (
                "Mở luồng text/event-stream (Cache-Control: no-cache). Loại sự kiện: job.status, "
                "stage.started, stage.progress, stage.completed, stage.failed, segment.updated, "
                "speaker.updated, task.updated, address_matrix.updated, credit.updated, ping."
            ),
            "content": {SSE_MEDIA_TYPE: {"schema": {"type": "string"}}},
        },
        **error_responses(401, 404),
    },
)
async def job_events(
    job: OwnedJob,
    db: DbSession,
    last_event_id: Annotated[
        str | None,
        Header(
            alias="Last-Event-ID",
            description="id sự kiện cuối đã nhận (id của Redis Stream), ví dụ 1791369552000-0",
        ),
    ] = None,
) -> StreamingResponse:
    """Kiểm chủ job trước khi mở luồng (404 JOB_NOT_FOUND). Ảnh chụp job.status dựng từ job lúc mở (DbSession
    đóng khi hàm trả về, generator không dùng CSDL); phần đọc stream dùng app.core.redis.async_redis."""
    from app.core import orchestrator

    settings = get_settings()
    job_id = job.id
    replay_from = last_event_id.strip() if last_event_id and last_event_id.strip() else None
    if replay_from is not None and not events.is_valid_stream_id(replay_from):
        replay_from = None
    start_id = await anyio.to_thread.run_sync(lambda: _last_stream_id(job_id))

    def _snapshot() -> dict[str, Any]:
        db.refresh(job)
        position = orchestrator.queue_position(db, job.id)
        return events.job_status_snapshot(
            job.id,
            status=job.status,
            progress=float(job.progress or 0.0),
            current_stage=job.current_stage,
            queue_position=position,
            cancel_requested=bool(job.cancel_requested),
            run_no=job.run_no,
            outputs_stale=bool(job.outputs_stale),
            error=job.error,
        )

    snapshot = await anyio.to_thread.run_sync(_snapshot)
    if replay_from is not None:
        # Gửi bù bắt đầu từ Last-Event-ID; sự kiện mới đọc tiếp từ mục cuối được gửi bù.
        start_id = replay_from
    stream = event_stream(
        job_id,
        snapshot,
        start_id=start_id,
        replay_from=replay_from,
        ping_sec=float(settings.SSE_PING_SEC),
        retry_ms=int(settings.SSE_RETRY_MS),
    )
    return StreamingResponse(stream, media_type=SSE_MEDIA_TYPE, headers=SSE_HEADERS)
