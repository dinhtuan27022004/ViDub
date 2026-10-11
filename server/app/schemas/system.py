"""Schema của router system: health, health/live.

status, capabilities, cleanup do phần router system bổ sung sau.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import UtcDateTime

DbCheck = Literal["ok", "error"]
WorkerCheck = Literal["ok", "offline", "error"]
DiskCheck = Literal["ok", "low", "error"]


class HealthLiveResponse(BaseModel):
    status: Literal["ok"] = "ok"


class HealthChecks(BaseModel):
    database: DbCheck
    redis: DbCheck
    gpu_worker: WorkerCheck = Field(description="offline khi mất heartbeat quá 30 giây")
    cpu_worker: WorkerCheck = Field(description="offline khi mất heartbeat quá 30 giây")
    disk: DiskCheck = Field(description="low khi ổ /data còn dưới 50 GB")


class HealthResponse(BaseModel):
    """ok: mọi thành phần chạy; degraded: worker mất heartbeat hoặc ổ còn dưới 50 GB; down (503): không kết
    nối được PostgreSQL hoặc Redis. Không trả đường dẫn, phiên bản hay thông tin job."""

    status: Literal["ok", "degraded", "down"]
    checks: HealthChecks
    gpu_last_heartbeat: UtcDateTime | None
    time: UtcDateTime
