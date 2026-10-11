"""Client Redis dùng chung (hàng đợi Celery, Redis Stream sự kiện, heartbeat, giới hạn tần suất).

- `get_redis()`: client đồng bộ, dùng lại theo REDIS_URL trong một tiến trình, timeout ngắn để /health
  không treo khi Redis chết.
- `async_redis()`: context manager tạo client async riêng cho mỗi luồng SSE (XREAD BLOCK), đóng khi xong;
  không dùng chung vì client async gắn với event loop.
"""

from __future__ import annotations

import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import redis
import redis.asyncio as aioredis

from app.settings import get_settings

SOCKET_CONNECT_TIMEOUT_SEC = 2.0
SOCKET_TIMEOUT_SEC = 5.0

_clients: dict[str, redis.Redis] = {}
_lock = threading.Lock()


def get_redis() -> redis.Redis:
    """Client đồng bộ (decode_responses=True) theo REDIS_URL hiện hành."""
    url = get_settings().REDIS_URL
    client = _clients.get(url)
    if client is None:
        with _lock:
            client = _clients.get(url)
            if client is None:
                client = redis.Redis.from_url(
                    url,
                    decode_responses=True,
                    socket_connect_timeout=SOCKET_CONNECT_TIMEOUT_SEC,
                    socket_timeout=SOCKET_TIMEOUT_SEC,
                    health_check_interval=30,
                )
                _clients[url] = client
    return client


def reset_redis_clients() -> None:
    """Đóng mọi client đồng bộ đã tạo (test, hoặc sau khi đổi REDIS_URL)."""
    with _lock:
        for client in _clients.values():
            client.close()
        _clients.clear()


@asynccontextmanager
async def async_redis(*, socket_timeout: float | None = None) -> AsyncIterator[aioredis.Redis]:
    """Client async riêng cho một tác vụ dài (SSE). socket_timeout phải lớn hơn thời gian XREAD BLOCK."""
    client = aioredis.Redis.from_url(
        get_settings().REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=SOCKET_CONNECT_TIMEOUT_SEC,
        socket_timeout=socket_timeout,
    )
    try:
        yield client
    finally:
        await client.aclose()
