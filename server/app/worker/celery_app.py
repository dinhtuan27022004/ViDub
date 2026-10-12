"""Ứng dụng Celery của ViDub: broker Redis, ba hàng đợi cpu, gpu, gpu_interactive.

Quy tắc (Thiết kế hệ thống, Chạy model trên GPU):
- worker-gpu: `-Q gpu_interactive,gpu`, concurrency 1, prefetch 1, acks_late; broker_transport_options
  queue_order_strategy priority nên kombu luôn hỏi gpu_interactive trước gpu: tác vụ lẻ được lấy trước khâu
  của job khác nhưng vẫn chờ khâu đang chạy xong (concurrency 1).
- worker-cpu: `-Q cpu`, concurrency 2, chạy extract và mix bằng cùng runner.
- acks_late kèm task_reject_on_worker_lost: worker chết giữa chừng thì task về lại hàng đợi; runner vẫn kiểm
  khâu còn pending và attempt khớp CSDL nên chạy lại hai lần không gây hại. visibility_timeout lớn hơn thời
  gian tối đa của một khâu (3 lần độ dài video tối đa cộng 10 phút) để Redis không giao lại task đang chạy.
- Không lưu kết quả task (trạng thái nằm ở PostgreSQL), không chạy Celery beat.

Lệnh chạy: xem app.worker.__init__.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from celery import Celery
from kombu import Queue

from app.core.enums import STAGE_QUEUE, CeleryQueue, StageName, StageQueue
from app.core.heartbeat import WorkerKind
from app.settings import get_settings

# Tên task Celery cố định (độc lập với đường dẫn module).
RUN_STAGE_TASK = "vidub.run_stage"
RUN_SINGLE_TASKS_TASK = "vidub.run_single_tasks"

# Thứ tự hàng đợi của worker GPU: gpu_interactive trước (chiến lược priority của kombu theo thứ tự -Q).
GPU_WORKER_QUEUES: tuple[CeleryQueue, ...] = (CeleryQueue.GPU_INTERACTIVE, CeleryQueue.GPU)
CPU_WORKER_QUEUES: tuple[CeleryQueue, ...] = (CeleryQueue.CPU,)
GPU_WORKER_CONCURRENCY = 1
CPU_WORKER_CONCURRENCY = 2


def visibility_timeout_sec() -> int:
    """Lâu hơn khâu dài nhất: timeout khâu = 3 × MAX_MEDIA_DURATION_SEC + 600 giây, cộng dư 1 giờ."""
    settings = get_settings()
    return int(3 * settings.MAX_MEDIA_DURATION_SEC + 600 + 3600)


def queue_for_stage(stage: StageName | str) -> CeleryQueue:
    """extract, mix vào cpu; separate, asr, diarize, translate, tts vào gpu."""
    stage_queue = STAGE_QUEUE[StageName(stage)]
    return CeleryQueue.CPU if stage_queue is StageQueue.CPU else CeleryQueue.GPU


def worker_kind_from_queues(queues: Iterable[str]) -> WorkerKind:
    """Worker nghe gpu hoặc gpu_interactive là worker GPU, còn lại là worker CPU."""
    names = set(queues)
    if names & {CeleryQueue.GPU.value, CeleryQueue.GPU_INTERACTIVE.value}:
        return "gpu"
    return "cpu"


def _route_task(
    name: str, args: Any, kwargs: Any, options: Any, task: Any = None, **kw: Any
) -> dict[str, str]:
    """Định tuyến mặc định khi người gọi không ghi queue: run_stage theo khâu, task lẻ vào gpu_interactive."""
    if name == RUN_SINGLE_TASKS_TASK:
        return {"queue": CeleryQueue.GPU_INTERACTIVE.value}
    if name == RUN_STAGE_TASK:
        stage = kwargs.get("stage") if isinstance(kwargs, dict) else None
        if stage is None and isinstance(args, list | tuple) and len(args) >= 2:
            stage = args[1]
        if stage is not None:
            return {"queue": queue_for_stage(str(stage)).value}
    return {"queue": CeleryQueue.CPU.value}


def create_celery_app() -> Celery:
    settings = get_settings()
    app = Celery("vidub", broker=settings.REDIS_URL, include=["app.worker.tasks", "app.worker.signals"])
    app.conf.update(
        task_queues=tuple(Queue(queue.value, routing_key=queue.value) for queue in CeleryQueue),
        task_default_queue=CeleryQueue.CPU.value,
        task_routes=(_route_task,),
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        broker_transport_options={
            "queue_order_strategy": "priority",
            "visibility_timeout": visibility_timeout_sec(),
        },
        broker_connection_retry_on_startup=True,
        task_serializer="json",
        accept_content=["json"],
        task_ignore_result=True,
        result_backend=None,
        task_track_started=False,
        worker_send_task_events=False,
        worker_hijack_root_logger=False,
        enable_utc=True,
        timezone="UTC",
    )
    return app


celery_app = create_celery_app()
app = celery_app  # `celery -A app.worker.celery_app` tìm biến app hoặc celery_app
