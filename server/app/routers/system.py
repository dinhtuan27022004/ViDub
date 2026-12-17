"""Router system: health, trạng thái hệ thống, capabilities, dọn dẹp (Hợp đồng API, Hệ thống).

Endpoint: GET /health/live và GET /health (công khai); GET /system/capabilities (người dùng hoặc
admin_session, ADR 0980); GET /system/status và POST /system/cleanup (AdminUser: admin_session hoặc
X-API-Key).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app import __version__
from app.auth.deps import AdminUser, UserOrAdmin
from app.core import storage
from app.core.enums import TaskStatus
from app.core.heartbeat import WorkerStatus, read_gpu_capabilities, read_worker_status
from app.core.redis import get_redis
from app.core.request_context import client_ip
from app.core.timeutil import utcnow
from app.db.models import Job, PricingSettings, Task, User
from app.db.session import DbSession, get_engine
from app.errors import validation_error
from app.schemas.common import error_responses
from app.schemas.system import (
    CapabilitiesAdapters,
    CapabilitiesBilling,
    CapabilitiesLimits,
    CapabilitiesResponse,
    CapabilitiesTts,
    CleanupRequest,
    CleanupResponse,
    HealthChecks,
    HealthLiveResponse,
    HealthResponse,
    SystemCpuWorker,
    SystemGpu,
    SystemModel,
    SystemModels,
    SystemQueue,
    SystemQueueItem,
    SystemStatusResponse,
    SystemStorage,
    TranslateAdapterCapability,
    TtsAdapterCapability,
)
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


# ---- Trạng thái, capabilities, dọn dẹp ----
STATUS_MODEL_STAGES: tuple[str, ...] = ("separate", "asr", "diarize", "translate", "tts", "mix")
STAGE_NAMES = frozenset({"extract", "separate", "asr", "diarize", "translate", "tts", "mix"})
SOURCE_LANGS: list[Any] = ["auto", "en", "zh"]
# pricing_settings -> tên của API (như GET /admin/billing/settings).
EXTRA_VERSION_BY_POLICY = {"full": "same_as_new", "half": "half_price", "free": "free"}
CREDIT_EXPIRY_BY_MONTHS = {None: "none", 12: "12_months", 6: "6_months"}


def _pipeline() -> dict[str, Any]:
    from app.worker.runner import load_pipeline_config

    return load_pipeline_config()


def _safe_worker_status(kind: str) -> WorkerStatus:
    try:
        return read_worker_status(kind)  # type: ignore[arg-type]
    except Exception:
        logger.warning("Không đọc được heartbeat của worker %s", kind, exc_info=True)
        return WorkerStatus(online=False, last_heartbeat=None, data={})


def _int_or_none(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return int(value)


def _str_or_none(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _gpu_block(gpu: WorkerStatus) -> SystemGpu:
    data = gpu.data if gpu.last_heartbeat is not None else {}
    stage = _str_or_none(data.get("current_stage"))
    utilization = _int_or_none(data.get("utilization_percent"))
    return SystemGpu(
        name=_str_or_none(data.get("gpu_name")),
        memory_total_mb=_int_or_none(data.get("memory_total_mb")),
        memory_used_mb=_int_or_none(data.get("memory_used_mb")),
        utilization_percent=min(max(utilization, 0), 100) if utilization is not None else None,
        online=gpu.online,
        last_heartbeat=gpu.last_heartbeat,
        current_job_id=_str_or_none(data.get("current_job_id")) if gpu.online else None,
        current_stage=stage if gpu.online and stage in STAGE_NAMES else None,  # type: ignore[arg-type]
        current_adapter=_str_or_none(data.get("current_adapter")) if gpu.online else None,
    )


def _queue_block(db: Session) -> SystemQueue:
    from app.core import orchestrator

    rows = db.execute(
        select(Job.id, Job.title, Job.owner_id, User.display_name, Job.status, Job.current_stage)
        .join(User, User.id == Job.owner_id)
        .where(Job.status.in_(("queued", "running")))
        .order_by(Job.created_at, Job.id)
    ).all()
    positions = orchestrator.queue_positions(db, [row.id for row in rows]) if rows else {}
    items = [
        SystemQueueItem(
            job_id=row.id,
            title=row.title,
            owner_id=row.owner_id,
            owner_name=row.display_name,
            status=row.status,
            current_stage=row.current_stage if row.current_stage in STAGE_NAMES else None,
            position=positions.get(row.id, index),
        )
        for index, row in enumerate(rows, start=1)
    ]
    items.sort(key=lambda item: item.position)
    tasks_queued = db.scalar(
        select(func.count()).select_from(Task).where(Task.status == TaskStatus.QUEUED.value)
    )
    return SystemQueue(items=items, tasks_queued=int(tasks_queued or 0))


def _models_block(cfg: Mapping[str, Any], profile: str) -> SystemModels:
    from dubcore.core.registry import resolve_stage

    from app.worker.runner import model_label

    models: dict[str, SystemModel] = {}
    for stage in STATUS_MODEL_STAGES:
        try:
            st = resolve_stage(cfg, stage, profile)
            models[stage] = SystemModel(adapter=str(st.get("adapter")), model=model_label(st))
        except Exception:
            logger.warning("Không đọc được adapter mặc định của khâu %s", stage, exc_info=True)
            models[stage] = SystemModel(adapter="unknown", model=None)
    return SystemModels(**models)


@router.get(
    "/system/status",
    response_model=SystemStatusResponse,
    summary="Xem GPU, hàng đợi job, worker, adapter và model đang dùng, dung lượng đĩa cho trang Hệ thống",
    responses=error_responses(401, 403),
)
def system_status(admin: AdminUser, db: DbSession) -> SystemStatusResponse:
    """gpu và cpu_worker đọc từ worker:gpu:status, worker:cpu:status (read_worker_status; Redis lỗi thì
    online false, các trường đo null). queue.items: job queued và running của mọi người dùng, position theo
    created_at từ 1, kèm owner_id, owner_name (display_name); tasks_queued: số tasks status queued. models:
    adapter mặc định từng khâu theo configs/pipeline.yaml và profile DUB_PROFILE (model là mô tả checkpoint,
    null với ffmpeg_mix). storage: data_dir là DUB_DATA_DIR, free_gb làm tròn 1 chữ số. Trang /admin/system
    tự làm mới mỗi 5 giây."""
    settings = get_settings()
    gpu = _safe_worker_status("gpu")
    cpu = _safe_worker_status("cpu")
    try:
        free_gb = round(storage.disk_free_bytes() / 1024**3, 1)
    except OSError:
        free_gb = 0.0
    return SystemStatusResponse(
        version=__version__,
        profile=settings.DUB_PROFILE,
        gpu=_gpu_block(gpu),
        cpu_worker=SystemCpuWorker(online=cpu.online, last_heartbeat=cpu.last_heartbeat),
        queue=_queue_block(db),
        models=_models_block(_pipeline(), settings.DUB_PROFILE),
        storage=SystemStorage(data_dir=str(settings.DUB_DATA_DIR), free_gb=free_gb),
        time=utcnow(),
    )


def _range(value: Any) -> tuple[float, float] | None:
    if isinstance(value, list | tuple) and len(value) == 2:
        try:
            return float(value[0]), float(value[1])
        except (TypeError, ValueError):
            return None
    return None


def _modes(value: Any) -> list[Any]:
    if not isinstance(value, list | tuple):
        return []
    return sorted({int(v) for v in value if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 3})


def _billing_block(db: Session) -> CapabilitiesBilling:
    from app.credits.service import current_pricing

    pricing = current_pricing(db)
    row = None
    if pricing.version is not None:
        row = db.get(PricingSettings, pricing.version)
    policy = row.new_voice_policy if row is not None else "half"
    rerender_free = row.rerender_free if row is not None else True
    expiry = row.credit_expiry if row is not None else None
    return CapabilitiesBilling(
        credits_per_minute=pricing.credits_per_minute,
        signup_bonus=pricing.signup_bonus,
        rounding="ceil_minute",
        extra_version=EXTRA_VERSION_BY_POLICY.get(policy, "half_price"),  # type: ignore[arg-type]
        rerun_edited="free" if rerender_free else "full_price",
        credit_expiry=CREDIT_EXPIRY_BY_MONTHS.get(expiry, "none"),  # type: ignore[arg-type]
    )


def build_capabilities(db: Session) -> CapabilitiesResponse:
    """Gộp danh sách adapter (worker GPU ghi ở worker:gpu:capabilities; chưa có thì registry trong venv core
    với available=false) với adapter mặc định, giá và giới hạn của API (ADR 0863)."""
    from dubcore.core.registry import resolve_stage

    from app.worker.runner import describe_adapters

    settings = get_settings()
    cfg = _pipeline()
    profile = settings.DUB_PROFILE
    published: Mapping[str, Any] | None = None
    try:
        published = read_gpu_capabilities()
    except Exception:
        logger.warning("Không đọc được worker:gpu:capabilities", exc_info=True)
    if published is None:
        adapters: Mapping[str, Any] = describe_adapters(cfg, profile, check_venvs=False)
        force_unavailable = True
    else:
        adapters = published
        force_unavailable = False
    tts_default = str(cfg["stages"]["tts"]["adapter"])
    translate_default = str(cfg["stages"]["translate"]["adapter"])
    tts_items: list[TtsAdapterCapability] = []
    for item in adapters.get("tts") or []:
        if not isinstance(item, Mapping) or not item.get("name"):
            continue
        tts_items.append(
            TtsAdapterCapability(
                name=str(item["name"]),
                default=item["name"] == tts_default,
                clone=bool(item.get("clone", False)),
                needs_ref_text=bool(item.get("needs_ref_text", False)),
                duration_modes=_modes(item.get("duration_modes")),
                duration_factor_range=_range(item.get("duration_factor_range")),
                languages=[str(lang) for lang in item.get("languages") or []],
                available=bool(item.get("available")) and not force_unavailable,
            )
        )
    translate_items: list[TranslateAdapterCapability] = []
    for item in adapters.get("translate") or []:
        if not isinstance(item, Mapping) or not item.get("name"):
            continue
        translate_items.append(
            TranslateAdapterCapability(
                name=str(item["name"]),
                default=item["name"] == translate_default,
                languages=[str(lang) for lang in item.get("languages") or []],
                uses_context=bool(item.get("uses_context", False)),
                respects_max_chars=bool(item.get("respects_max_chars", False)),
                available=bool(item.get("available")) and not force_unavailable,
            )
        )
    default_tts = next((item for item in tts_items if item.default), None)
    try:
        diarize = str(resolve_stage(cfg, "diarize", profile).get("adapter")) != "single_speaker"
    except Exception:
        diarize = True
    return CapabilitiesResponse(
        source_langs=SOURCE_LANGS,
        tts=CapabilitiesTts(
            engine=tts_default,
            duration_modes=default_tts.duration_modes if default_tts else [],
            duration_factor_range=default_tts.duration_factor_range if default_tts else None,
        ),
        adapters=CapabilitiesAdapters(tts=tts_items, translate=translate_items),
        billing=_billing_block(db),
        diarize=diarize,
        limits=CapabilitiesLimits(
            max_upload_mb=settings.MAX_UPLOAD_MB,
            max_media_duration=settings.MAX_MEDIA_DURATION_SEC,
            max_active_jobs=settings.MAX_ACTIVE_JOBS,
            max_active_jobs_per_user=settings.MAX_ACTIVE_JOBS_PER_USER,
            voice_sample_seconds=(settings.VOICE_UPLOAD_MIN_SEC, settings.VOICE_UPLOAD_MAX_SEC),
            preview_max_chars=settings.PREVIEW_MAX_CHARS,
        ),
    )


@router.get(
    "/system/capabilities",
    response_model=CapabilitiesResponse,
    summary=(
        "Ngôn ngữ nguồn, adapter TTS và adapter dịch đang có, mức điều khiển thời lượng và giới hạn đầu vào"
    ),
    responses=error_responses(401),
)
def system_capabilities(user: UserOrAdmin, db: DbSession) -> CapabilitiesResponse:
    """adapters đọc từ worker:gpu:capabilities (read_gpu_capabilities) do worker GPU ghi khi khởi động
    (app.worker.runner.publish_capabilities); worker chưa từng chạy thì gọi
    dubcore.core.registry.describe_stage trong venv core và đặt available=false cho mọi adapter. default theo
    stages.<stage>.adapter của cấu hình; tts ở cấp gốc là adapter TTS mặc định. diarize là false khi adapter
    diarize của profile là single_speaker. billing từ cài đặt giá hiện hành; limits từ Settings."""
    return build_capabilities(db)


@router.post(
    "/system/cleanup",
    response_model=CleanupResponse,
    summary="Dọn file trung gian của job cũ để giải phóng đĩa; tuỳ chọn lưu trữ job để dọn sâu hơn",
    responses=error_responses(400, 401, 403),
)
def system_cleanup(
    body: CleanupRequest, request: Request, admin: AdminUser, db: DbSession
) -> CleanupResponse:
    """Chạy đồng bộ app.core.cleanup.run_cleanup (không qua worker). dry_run=true chỉ tính; dọn thật ghi một
    dòng system.cleanup vào admin_audit_log. Sổ credit không bị đụng tới."""
    from app.core.cleanup import run_cleanup

    try:
        report = run_cleanup(
            body.older_than_days,
            body.dry_run,
            body.archive,
            db=db,
            actor_id=admin.id,
            ip=client_ip(request),
        )
    except ValueError as exc:
        raise validation_error([("older_than_days", str(exc))]) from exc
    db.commit()
    return CleanupResponse(
        dry_run=report.dry_run,
        older_than_days=report.older_than_days,
        archive=report.archive,
        jobs=report.jobs,
        archived_jobs=report.archived_jobs,
        freed_bytes=report.freed_bytes,
    )
