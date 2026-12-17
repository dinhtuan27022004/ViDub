"""Heartbeat và trạng thái worker trong Redis (Thiết kế hệ thống, Redis và Worker).

Hợp đồng khoá:
- `worker:gpu:status`, `worker:cpu:status`: JSON, ghi mỗi 10 giây với TTL 30 giây. Trường bắt buộc
  "at" (ISO 8601 UTC, lúc ghi); các trường khác do worker GPU điền: gpu_name, memory_total_mb,
  memory_used_mb, utilization_percent, temperature_c, current_job_id, current_stage, current_adapter,
  dubcore_version, worker_id.
- `worker:gpu:capabilities`: JSON danh sách adapter từ registry (clone, needs_ref_text, duration_modes,
  duration_factor_range, languages, available) để API trả capabilities.adapters.
- `cancel:{job_id}`: cờ huỷ cho runner.

Worker coi là offline khi khoá hết hạn hoặc "at" cũ hơn WORKER_HEARTBEAT_TIMEOUT_SEC (30 giây).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, cast

import redis

from app.core.redis import get_redis
from app.core.timeutil import iso_utc, parse_iso_utc, utcnow
from app.ids import IdPrefix, ensure_id
from app.settings import get_settings

WorkerKind = Literal["gpu", "cpu"]
WORKER_KINDS: tuple[WorkerKind, ...] = ("gpu", "cpu")
GPU_CAPABILITIES_KEY = "worker:gpu:capabilities"


def status_key(kind: WorkerKind) -> str:
    if kind not in WORKER_KINDS:
        raise ValueError(f"loại worker không hợp lệ: {kind!r}")
    return f"worker:{kind}:status"


def cancel_key(job_id: str) -> str:
    """Cờ huỷ job cho runner: cancel:{job_id}."""
    return f"cancel:{ensure_id(job_id, IdPrefix.JOB)}"


@dataclass(frozen=True, slots=True)
class WorkerStatus:
    online: bool
    last_heartbeat: datetime | None
    data: dict[str, Any] = field(default_factory=dict)


def write_worker_status(
    kind: WorkerKind,
    payload: dict[str, Any] | None = None,
    *,
    client: redis.Redis | None = None,
) -> dict[str, Any]:
    """Worker ghi heartbeat (mỗi WORKER_HEARTBEAT_INTERVAL_SEC giây), TTL WORKER_HEARTBEAT_TIMEOUT_SEC."""
    settings = get_settings()
    data = dict(payload or {})
    data["at"] = iso_utc(utcnow())
    r = client or get_redis()
    r.set(status_key(kind), json.dumps(data, ensure_ascii=False), ex=settings.WORKER_HEARTBEAT_TIMEOUT_SEC)
    return data


def read_worker_status(kind: WorkerKind, *, client: redis.Redis | None = None) -> WorkerStatus:
    """Đọc heartbeat; ném lỗi redis khi không kết nối được (người gọi quyết định cách báo)."""
    settings = get_settings()
    r = client or get_redis()
    raw = cast("str | None", r.get(status_key(kind)))
    if raw is None:
        return WorkerStatus(online=False, last_heartbeat=None, data={})
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("heartbeat không phải object")
    except ValueError:
        return WorkerStatus(online=False, last_heartbeat=None, data={})
    last: datetime | None = None
    at = data.get("at")
    if isinstance(at, str):
        try:
            last = parse_iso_utc(at)
        except ValueError:
            last = None
    if last is None:
        return WorkerStatus(online=False, last_heartbeat=None, data=data)
    age = (utcnow() - last).total_seconds()
    return WorkerStatus(online=age <= settings.WORKER_HEARTBEAT_TIMEOUT_SEC, last_heartbeat=last, data=data)


def gpu_worker_online(*, client: redis.Redis | None = None) -> bool:
    """True khi worker GPU còn heartbeat; tạo task lẻ khi offline thì trả 503 GPU_UNAVAILABLE."""
    return read_worker_status("gpu", client=client).online


def write_gpu_capabilities(adapters: dict[str, Any], *, client: redis.Redis | None = None) -> None:
    """Worker GPU ghi danh sách adapter (available theo venv đã cài) khi khởi động."""
    r = client or get_redis()
    r.set(
        GPU_CAPABILITIES_KEY, json.dumps({"at": iso_utc(utcnow()), "adapters": adapters}, ensure_ascii=False)
    )


def read_gpu_capabilities(*, client: redis.Redis | None = None) -> dict[str, Any] | None:
    """Danh sách adapter do worker GPU ghi; None khi worker chưa từng chạy."""
    r = client or get_redis()
    raw = cast("str | None", r.get(GPU_CAPABILITIES_KEY))
    if raw is None:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    adapters = data.get("adapters") if isinstance(data, dict) else None
    return adapters if isinstance(adapters, dict) else None
