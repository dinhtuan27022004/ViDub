"""Router system: health, trạng thái hệ thống, capabilities, dọn dẹp.

Endpoint: GET /health/live và GET /health (công khai, ở đây); GET /system/capabilities (CurrentUser),
GET /system/status và POST /system/cleanup (AdminUser) do router system bổ sung sau.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Response, status
from sqlalchemy import text

from app.core import storage
from app.core.heartbeat import read_worker_status
from app.core.redis import get_redis
from app.core.timeutil import utcnow
from app.db.session import get_engine
from app.schemas.common import error_responses
from app.schemas.system import HealthChecks, HealthLiveResponse, HealthResponse
from app.settings import get_settings

logger = logging.getLogger(__name__)

router = APIRouter(tags=["system"])


@router.get(
    "/health/live",
    response_model=HealthLiveResponse,
    summary="Kiểm tra tiến trình API còn sống (Docker healthcheck)",
)
def health_live() -> HealthLiveResponse:
    """Luôn 200, không chạm PostgreSQL hay Redis để container api không bị khởi động lại khi lỗi nằm ở
    thành phần khác."""
    return HealthLiveResponse()


def _check_database() -> str:
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        logger.warning("Health: không kết nối được PostgreSQL", exc_info=True)
        return "error"
    return "ok"


def _check_redis() -> str:
    try:
        get_redis().ping()
    except Exception:
        logger.warning("Health: không kết nối được Redis", exc_info=True)
        return "error"
    return "ok"


def _check_disk() -> str:
    try:
        free = storage.disk_free_bytes()
    except OSError:
        logger.warning("Health: không đo được chỗ trống của DUB_DATA_DIR", exc_info=True)
        return "error"
    return "low" if free < get_settings().disk_low_bytes else "ok"


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Kiểm tra PostgreSQL, Redis, worker và dung lượng đĩa",
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": HealthResponse, "description": "status down"},
        **error_responses(500),
    },
)
def health(response: Response) -> HealthResponse:
    """status ok khi mọi thành phần chạy; degraded khi worker GPU hoặc CPU mất heartbeat quá 30 giây hoặc ổ
    /data còn dưới 50 GB (web vẫn xem được kết quả cũ); down (503) khi không kết nối được PostgreSQL hoặc
    Redis. Mở công khai nên không trả đường dẫn, phiên bản hay thông tin job."""
    database = _check_database()
    redis_state = _check_redis()
    gpu_worker = cpu_worker = "error"
    gpu_last_heartbeat = None
    if redis_state == "ok":
        try:
            gpu = read_worker_status("gpu")
            cpu = read_worker_status("cpu")
        except Exception:
            logger.warning("Health: không đọc được heartbeat của worker", exc_info=True)
        else:
            gpu_worker = "ok" if gpu.online else "offline"
            cpu_worker = "ok" if cpu.online else "offline"
            gpu_last_heartbeat = gpu.last_heartbeat
    disk = _check_disk()

    checks = HealthChecks(
        database=database,  # type: ignore[arg-type]
        redis=redis_state,  # type: ignore[arg-type]
        gpu_worker=gpu_worker,  # type: ignore[arg-type]
        cpu_worker=cpu_worker,  # type: ignore[arg-type]
        disk=disk,  # type: ignore[arg-type]
    )
    if database != "ok" or redis_state != "ok":
        overall = "down"
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    elif gpu_worker != "ok" or cpu_worker != "ok" or disk != "ok":
        overall = "degraded"
    else:
        overall = "ok"
    return HealthResponse(
        status=overall,  # type: ignore[arg-type]
        checks=checks,
        gpu_last_heartbeat=gpu_last_heartbeat,
        time=utcnow(),
    )
