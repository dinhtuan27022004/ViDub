"""Task Celery của worker và hàm đẩy task cho orchestrator và API.

- `run_stage(job_id, stage, attempt)`: chạy một khâu của job (hàng cpu cho extract, mix; gpu cho khâu khác).
- `run_single_tasks(job_id, task_ids)`: chạy các task lẻ (retranslate, shorten, address_suggest, synthesize,
  preview) ở hàng gpu_interactive; job_id None với preview theo voice_id.
- `enqueue_stage`, `enqueue_single_tasks`: gọi sau khi transaction tạo hoặc đổi dòng đã commit (dùng
  `run_after_commit(db, ...)`), để worker không đọc CSDL cũ. Trả id task Celery (ghi vào
  job_stages.celery_task_id khi cần).

Task là lớp mỏng: mọi logic ở app.worker.runner.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.core.enums import CeleryQueue, StageName
from app.ids import IdPrefix, ensure_id
from app.worker import runner
from app.worker.celery_app import RUN_SINGLE_TASKS_TASK, RUN_STAGE_TASK, celery_app, queue_for_stage


@celery_app.task(name=RUN_STAGE_TASK, acks_late=True, ignore_result=True)
def run_stage(job_id: str, stage: str, attempt: int) -> None:
    """Chạy khâu `stage` của job nếu khâu còn pending, attempt khớp job_stages.attempt và job không có
    cancel_requested; ngược lại bỏ qua (task trùng hoặc cũ). Xem StageRunner.run."""
    runner.execute_stage(job_id, StageName(stage), attempt)


@celery_app.task(name=RUN_SINGLE_TASKS_TASK, acks_late=True, ignore_result=True)
def run_single_tasks(job_id: str | None, task_ids: list[str]) -> None:
    """Chạy các task lẻ còn queued trong task_ids, gom cùng job, cùng action, cùng adapter vào một lần chạy
    tiến trình con. Xem SingleTaskRunner.run."""
    runner.execute_single_tasks(job_id, list(task_ids))


def enqueue_stage(job_id: str, stage: StageName | str, attempt: int) -> str:
    """Đẩy run_stage vào hàng của khâu (cpu hoặc gpu). Chỉ orchestrator gọi (GPU_MODE=batch thì orchestrator
    không đẩy khâu GPU). Trả id task Celery."""
    ensure_id(job_id, IdPrefix.JOB)
    stage_name = StageName(stage)
    if attempt < 0:
        raise ValueError("attempt phải không âm")
    result = run_stage.apply_async(
        args=(job_id, stage_name.value, attempt), queue=queue_for_stage(stage_name).value
    )
    return str(result.id)


def enqueue_single_tasks(job_id: str | None, task_ids: Sequence[str]) -> str:
    """Đẩy run_single_tasks vào gpu_interactive. API gọi sau khi tạo dòng tasks queued (đã kiểm worker GPU còn
    heartbeat, nếu không thì 503 GPU_UNAVAILABLE và không tạo task). Trả id task Celery."""
    if job_id is not None:
        ensure_id(job_id, IdPrefix.JOB)
    ids = [ensure_id(task_id, IdPrefix.TASK) for task_id in task_ids]
    if not ids:
        raise ValueError("task_ids không được rỗng")
    result = run_single_tasks.apply_async(args=(job_id, ids), queue=CeleryQueue.GPU_INTERACTIVE.value)
    return str(result.id)
