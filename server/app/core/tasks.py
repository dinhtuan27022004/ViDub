"""Tác vụ lẻ: retranslate, shorten, synthesize, address_suggest, preview (Hợp đồng API, Tác vụ lẻ; Giao diện
nội bộ, dubcore.run retranslate|shorten|synthesize|address_suggest và preview).

Quy tắc xếp hàng:
- Worker GPU offline (heartbeat quá WORKER_HEARTBEAT_TIMEOUT_SEC = 30 giây,
  app.core.heartbeat.gpu_worker_online) thì không tạo task: 503 GPU_UNAVAILABLE.
- Task vào hàng Celery gpu_interactive (worker GPU lấy trước hàng gpu nhưng vẫn chờ khâu đang chạy xong);
  worker gom mọi task queued cùng job, cùng action và cùng adapter vào một lần chạy tiến trình con.
- retranslate, shorten, address_suggest chạy bằng options.translation.adapter của job; synthesize bằng
  options.tts.adapter; preview bằng adapter trong params (mặc định options.tts.adapter của job hoặc adapter
  TTS mặc định của configs/pipeline.yaml). Task không nhận tham số adapter riêng ngoài preview.
- Trùng việc (409 TASK_ALREADY_PENDING): retranslate khi câu đang có retranslate hoặc shorten chưa xong;
  shorten khi câu đang có shorten hoặc retranslate chưa xong (bảng Mã lỗi: "Câu đang có retranslate thì
  shorten cũng bị chặn và ngược lại"); synthesize khi câu đang có synthesize chưa xong; address_suggest khi
  address_suggest trước chưa xong. details.task_ids, hoặc details.segment_ids khi task gồm nhiều câu.
- Celery task chỉ gửi sau commit (run_after_commit); task.updated (status queued) phát sau commit. Id task
  Celery được nhớ ở Redis `task:{task_id}:celery` (7 ngày) để gỡ task khi job bị huỷ (docs/adr/0623).
- queue_position bắt đầu từ 1: thứ tự của task trong các task queued và running của hàng gpu_interactive, theo
  created_at (rồi id). eta_hint mô tả việc đang chờ, ví dụ "Đang chờ khâu asr của job_5r7t2v9c xong, sau đó
  nạp model khoảng 30 giây", "Đang nạp model, khoảng 30 giây".
- tasks.segment_idx chỉ ghi khi task cho đúng một câu; task theo lô ghi danh sách idx vào params["segments"].
- Mọi tác vụ lẻ miễn phí, không ghi sổ credit.

Dạng params theo action (runner đọc để ghi task_params của job.json, docs/adr/0841):
- retranslate {"hint": str | null} hoặc, từ approve ma trận, {"readdress": {"seg_00031": true, ...}} cho các
  câu đã sửa tay (runner ghi true/null vào task_params từng câu, docs/adr/1033)
- shorten {"max_chars": {"seg_00031": 46, ...}, "max_syllables": {"seg_00031": 11, ...}} (mỗi câu của task một
  mục; runner ghi vào task_params của từng câu dạng số, ADR 0993)
- synthesize {"seed": int, "duration_mode": 1|2|3, "target_duration": float}
- address_suggest {}
- preview {text, voice_id | speaker_id, adapter, seed} (router tts quyết định)
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import redis
from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session

from app.core import events
from app.core.enums import StageQueue, StageStatus, TaskAction, TaskStatus
from app.core.heartbeat import gpu_worker_online
from app.core.redis import get_redis
from app.core.timeutil import utcnow
from app.db.models import Job, JobStage, Task, User
from app.db.session import run_after_commit, unique_id
from app.errors import ApiError, stage_error_payload
from app.ids import segment_id

logger = logging.getLogger(__name__)

__all__ = [
    "CANCELLED_TASK_MESSAGE",
    "CONFLICTING_ACTIONS",
    "TASK_QUEUE",
    "QueuedTask",
    "cancel_queued_tasks",
    "celery_id_key",
    "create_task",
    "ensure_gpu_online",
    "ensure_no_pending_tasks",
    "eta_hint",
    "pending_tasks",
    "task_queue_position",
    "task_segment_idxs",
]

# Hàng Celery của tác vụ lẻ.
TASK_QUEUE = "gpu_interactive"

# Lời giải thích lưu ở tasks.error khi task queued bị gỡ vì job bị huỷ (docs/adr/0623).
CANCELLED_TASK_MESSAGE = "Video đã bị huỷ nên việc này không chạy."

# Thời gian nhớ id task Celery để gỡ khi huỷ job.
CELERY_ID_TTL_SEC = 7 * 24 * 3600

ETA_LOADING = "Đang nạp model, khoảng 30 giây"
ETA_LOADING_TRANSLATE = "Đang nạp model dịch, khoảng 30 giây"
ETA_WAIT_STAGE = "Đang chờ khâu {stage} của {job_id} xong, sau đó nạp model khoảng 30 giây"

# Task chưa xong của action ở khoá chặn task mới của action ở giá trị (theo câu, hoặc theo job với
# address_suggest). preview không bị chặn.
CONFLICTING_ACTIONS: dict[TaskAction, frozenset[TaskAction]] = {
    TaskAction.RETRANSLATE: frozenset({TaskAction.RETRANSLATE, TaskAction.SHORTEN}),
    TaskAction.SHORTEN: frozenset({TaskAction.SHORTEN, TaskAction.RETRANSLATE}),
    TaskAction.SYNTHESIZE: frozenset({TaskAction.SYNTHESIZE}),
    TaskAction.ADDRESS_SUGGEST: frozenset({TaskAction.ADDRESS_SUGGEST}),
    TaskAction.PREVIEW: frozenset(),
}

_PENDING_STATUSES = (TaskStatus.QUEUED.value, TaskStatus.RUNNING.value)
_TRANSLATE_ACTIONS = frozenset({TaskAction.ADDRESS_SUGGEST.value})


@dataclass(frozen=True, slots=True)
class QueuedTask:
    """Task vừa tạo kèm vị trí trong hàng và gợi ý thời gian chờ (cho response 202)."""

    task: Task
    queue_position: int | None
    eta_hint: str | None

    @property
    def task_id(self) -> str:
        return self.task.id


def celery_id_key(task_id: str) -> str:
    """Khoá Redis nhớ id task Celery của một task lẻ."""
    return f"task:{task_id}:celery"


def task_segment_idxs(task: Task) -> list[int]:
    """idx các câu của task: segment_idx (một câu) hoặc params["segments"] (lô)."""
    if task.segment_idx is not None:
        return [int(task.segment_idx)]
    raw = (task.params or {}).get("segments")
    if not isinstance(raw, list):
        return []
    return [int(value) for value in raw if isinstance(value, int) and not isinstance(value, bool)]


def ensure_gpu_online() -> None:
    """503 GPU_UNAVAILABLE khi worker GPU mất heartbeat quá 30 giây (gọi trước khi tạo task). Redis không trả
    lời cũng coi là offline."""
    try:
        online = gpu_worker_online()
    except redis.RedisError:
        logger.warning("Không đọc được heartbeat worker GPU", exc_info=True)
        online = False
    if not online:
        raise ApiError("GPU_UNAVAILABLE")


def pending_tasks(
    db: Session,
    job_id: str,
    *,
    actions: Collection[TaskAction] | None = None,
    segment_idxs: Collection[int] | None = None,
) -> list[Task]:
    """Task queued hoặc running của job, lọc theo action và theo câu (segment_idx hoặc params["segments"] giao
    với segment_idxs), cũ nhất trước."""
    stmt = select(Task).where(Task.job_id == job_id, Task.status.in_(_PENDING_STATUSES))
    if actions is not None:
        if not actions:
            return []
        stmt = stmt.where(Task.action.in_([TaskAction(action).value for action in actions]))
    tasks = list(db.scalars(stmt.order_by(Task.created_at, Task.id)).all())
    if segment_idxs is None:
        return tasks
    wanted = {int(idx) for idx in segment_idxs}
    return [task for task in tasks if wanted.intersection(task_segment_idxs(task))]


def ensure_no_pending_tasks(
    db: Session,
    job_id: str,
    *,
    actions: Collection[TaskAction] | None = None,
    segment_idxs: Collection[int] | None = None,
    detail_key: str = "task_ids",
) -> None:
    """409 TASK_ALREADY_PENDING khi pending_tasks(...) khác rỗng. detail_key "task_ids": details.task_ids là
    id các task đó (rerun, approve, DELETE, confirm); "segment_ids": details.segment_ids là seg_id các câu
    trùng (shorten theo lô)."""
    if detail_key not in ("task_ids", "segment_ids"):
        raise ValueError(f"detail_key không hợp lệ: {detail_key!r}")
    tasks = pending_tasks(db, job_id, actions=actions, segment_idxs=segment_idxs)
    if not tasks:
        return
    if detail_key == "task_ids":
        raise ApiError("TASK_ALREADY_PENDING", details={"task_ids": [task.id for task in tasks]})
    busy: set[int] = set()
    for task in tasks:
        busy.update(task_segment_idxs(task))
    if segment_idxs is not None:
        busy &= {int(idx) for idx in segment_idxs}
    raise ApiError("TASK_ALREADY_PENDING", details={"segment_ids": [segment_id(idx) for idx in sorted(busy)]})


def create_task(
    db: Session,
    job: Job | None,
    kind: TaskAction,
    segment_ids: Sequence[int],
    params: Mapping[str, Any],
    owner: User,
) -> QueuedTask:
    """Tạo dòng tasks (status queued, owner_id = owner.id, job_id = job.id hoặc NULL với preview theo
    voice_id) và hẹn gửi Celery task vào hàng gpu_interactive sau commit; không commit.

    segment_ids là idx các câu (rỗng với address_suggest và preview); một câu thì ghi tasks.segment_idx, nhiều
    câu ghi params["segments"]. params là tham số riêng của action (dạng ở đầu module).

    Kiểm trước khi tạo: ensure_gpu_online (503 GPU_UNAVAILABLE) rồi trùng việc theo CONFLICTING_ACTIONS (409
    TASK_ALREADY_PENDING; details.segment_ids khi task gồm nhiều câu, ngược lại details.task_ids). Sau commit
    phát task.updated (status queued) lên events:{job_id} nếu task gắn job. Trả QueuedTask với queue_position
    (từ 1) và eta_hint.
    """
    action = TaskAction(kind)
    idxs = sorted({int(idx) for idx in segment_ids})
    if len(idxs) != len(segment_ids):
        raise ValueError("segment_ids có idx trùng")
    if action in (TaskAction.RETRANSLATE, TaskAction.SHORTEN, TaskAction.SYNTHESIZE) and (
        job is None or not idxs
    ):
        raise ValueError(f"task {action.value} cần job và ít nhất một câu")
    if action == TaskAction.ADDRESS_SUGGEST and (job is None or idxs):
        raise ValueError("address_suggest gắn job và không nhận câu")

    ensure_gpu_online()

    conflicts = CONFLICTING_ACTIONS[action]
    if job is not None and conflicts:
        ensure_no_pending_tasks(
            db,
            job.id,
            actions=conflicts,
            segment_idxs=idxs if idxs else None,
            detail_key="segment_ids" if len(idxs) > 1 else "task_ids",
        )

    task_params = dict(params)
    if len(idxs) > 1:
        task_params["segments"] = idxs
    else:
        task_params.pop("segments", None)
    task = Task(
        id=unique_id(db, Task),
        job_id=job.id if job is not None else None,
        owner_id=owner.id,
        segment_idx=idxs[0] if len(idxs) == 1 else None,
        action=action.value,
        status=TaskStatus.QUEUED.value,
        params=task_params,
    )
    db.add(task)
    db.flush()
    db.refresh(task, ["created_at"])

    position = task_queue_position(db, task)
    hint = eta_hint(db, task)
    job_id = job.id if job is not None else None
    task_id = task.id

    def _enqueue() -> None:
        # Import muộn: app.worker kéo theo Celery, không cần cho các module chỉ đọc task.
        from app.worker.tasks import enqueue_single_tasks

        celery_id = enqueue_single_tasks(job_id, [task_id])
        try:
            get_redis().set(celery_id_key(task_id), celery_id, ex=CELERY_ID_TTL_SEC)
        except redis.RedisError:
            logger.warning("Không ghi được id Celery của %s", task_id, exc_info=True)

    run_after_commit(db, _enqueue)
    if job_id is not None:
        events.task_updated(
            job_id,
            task_id=task_id,
            action=action.value,
            status=TaskStatus.QUEUED.value,
            segment_id=segment_id(idxs[0]) if len(idxs) == 1 else None,
            queue_position=position,
            eta_hint=hint,
            after_commit=db,
        )
    return QueuedTask(task=task, queue_position=position, eta_hint=hint)


def task_queue_position(db: Session, task: Task) -> int | None:
    """Thứ tự của task trong các task queued và running của hàng gpu_interactive (created_at rồi id), từ 1;
    task đã done hoặc failed: None."""
    if task.status not in _PENDING_STATUSES:
        return None
    ahead = db.scalar(
        select(func.count())
        .select_from(Task)
        .where(
            Task.status.in_(_PENDING_STATUSES),
            tuple_(Task.created_at, Task.id) < tuple_(task.created_at, task.id),
        )
    )
    return int(ahead or 0) + 1


def eta_hint(db: Session, task: Task) -> str | None:
    """Câu mô tả việc đang chờ: queued sau một khâu GPU đang chạy thì "Đang chờ khâu {stage} của {job_id}
    xong, sau đó nạp model khoảng 30 giây"; queued khi GPU rảnh hoặc running thì "Đang nạp model, khoảng 30
    giây" (address_suggest: "Đang nạp model dịch, khoảng 30 giây"); done hoặc failed: None."""
    if task.status not in _PENDING_STATUSES:
        return None
    loading = ETA_LOADING_TRANSLATE if task.action in _TRANSLATE_ACTIONS else ETA_LOADING
    if task.status == TaskStatus.RUNNING.value:
        return loading
    running_stage = db.execute(
        select(JobStage.job_id, JobStage.stage)
        .where(JobStage.status == StageStatus.RUNNING.value, JobStage.queue == StageQueue.GPU.value)
        .order_by(JobStage.started_at.asc().nulls_last())
        .limit(1)
    ).first()
    if running_stage is not None:
        return ETA_WAIT_STAGE.format(stage=running_stage.stage, job_id=running_stage.job_id)
    return loading


def cancel_queued_tasks(db: Session, job_id: str) -> list[str]:
    """Khi job bị huỷ: mọi task queued của job thành failed với error {code STAGE_FAILED, message
    CANCELLED_TASK_MESSAGE, details {"reason": "job_cancelled"}}, finished_at; revoke Celery task sau commit;
    phát task.updated. Task running để chạy nốt. Trả id các task đã gỡ. Không commit."""
    tasks = list(
        db.scalars(
            select(Task)
            .where(Task.job_id == job_id, Task.status == TaskStatus.QUEUED.value)
            .order_by(Task.created_at, Task.id)
            .with_for_update()
        ).all()
    )
    if not tasks:
        return []
    error = stage_error_payload("STAGE_FAILED", CANCELLED_TASK_MESSAGE, {"reason": "job_cancelled"})
    finished = utcnow()
    for task in tasks:
        task.status = TaskStatus.FAILED.value
        task.error = dict(error)
        task.finished_at = finished
        events.task_updated(
            job_id,
            task_id=task.id,
            action=task.action,
            status=TaskStatus.FAILED.value,
            segment_id=segment_id(task.segment_idx) if task.segment_idx is not None else None,
            queue_position=None,
            eta_hint=None,
            error=error,
            after_commit=db,
        )
    task_ids = [task.id for task in tasks]

    def _revoke() -> None:
        from app.worker.celery_app import celery_app

        client = get_redis()
        for task_id in task_ids:
            try:
                celery_id = client.get(celery_id_key(task_id))
                if celery_id:
                    celery_app.control.revoke(str(celery_id))
                    client.delete(celery_id_key(task_id))
            except Exception:
                logger.warning("Không gỡ được Celery task của %s", task_id, exc_info=True)

    run_after_commit(db, _revoke)
    return task_ids
