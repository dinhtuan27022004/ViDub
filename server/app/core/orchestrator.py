"""Orchestrator: nơi DUY NHẤT đổi jobs.status (Thiết kế hệ thống: Thành phần, Một job đi qua hệ thống, Trạng
thái job; Hợp đồng API: Trạng thái job và khâu, Hàng đợi, Luồng credit).

Nguyên tắc chung cho mọi hàm ở đây:
- Khoá theo thứ tự cố định: khoá tư vấn điều phối (khi hàm có thể đổi job running), jobs, rồi users
  (`SELECT ... FOR UPDATE`) để tránh deadlock; gọi CreditService (app.credits.service: quote, hold,
  settle_for_job) trong cùng transaction đổi trạng thái. Người gọi advance_job, dispatch_next không được giữ
  khoá dòng jobs từ trước (docs/adr/0823).
- Sự kiện (job.status, stage.*, task.updated, address_matrix.updated, segment.updated) phát SAU commit
  bằng `app.core.events.*(..., after_commit=db)`; credit.updated do CreditService phát; Celery task cũng chỉ
  gửi sau commit (`run_after_commit`).
- Hàm nhận `db` KHÔNG commit (người gọi, thường là endpoint, commit); hàm không nhận `db` (callback của
  worker) tự mở transaction bằng `session_scope()` và commit.
- Mỗi lúc chỉ một job running (giữ pipeline), bảo đảm bằng khoá tư vấn pg_advisory_xact_lock khi điều phối.
  Khâu đẩy vào hàng Celery đúng loại theo STAGE_QUEUE (extract, mix: cpu; còn lại: gpu); GPU_MODE=batch thì
  khâu GPU không đẩy mà chờ chạy theo lô (app.worker.batch). Không dùng Celery beat: reconcile chạy lúc
  worker khởi động.
- Chuyển trạng thái job (Trạng thái job): (chưa có) -> queued (POST /jobs, import); queued -> running
  (khi pipeline rảnh, job queued cũ nhất); running -> awaiting_speakers (diarize done, trừ job import đã có
  bản dịch; hoặc khâu kế là translate mà ma trận chưa duyệt); awaiting_speakers -> queued
  (address-matrix/approve, rerun); running -> awaiting_review (tts done khi lượt chạy chưa được duyệt phụ đề:
  dịch xong thì lồng tiếng sẵn mọi câu rồi mới dừng chờ duyệt, docs/adr/1007; hoặc translate done, diarize
  done của job import đã có bản dịch khi chưa lồng tiếng sẵn được); awaiting_review -> queued (approve,
  rerun); running -> completed (mix done);
  running -> failed (khâu lỗi); failed/completed/cancelled -> queued (rerun); queued/awaiting_* ->
  cancelled (cancel 200); running -> cancelled (khâu dở đã dừng sau cancel 202, hoặc khâu chưa được
  worker nhận: 200, docs/adr/0824).
- queue_position: job running đứng thứ 1, rồi các job queued theo created_at (docs/adr/0825).
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core import events, review, storage
from app.core import jobfile_sync as sync
from app.core import tasks as task_service
from app.core.enums import (
    STAGE_ORDER,
    STAGE_QUEUE,
    BillingKind,
    JobStatus,
    KeepOriginalBy,
    MatrixStatus,
    StageName,
    StageQueue,
    StageStatus,
    TaskAction,
    TaskStatus,
    VoiceMode,
    weighted_progress,
)
from app.core.heartbeat import WorkerKind, cancel_key
from app.core.job_options import (
    adapter_capabilities,
    adapter_clones,
    check_adapter_available,
    input_dump,
    invalid_options,
    merge_options,
    validate_adapters,
)
from app.core.job_views import address_matrix_out, billing_for_job, segments_out
from app.core.redis import get_redis
from app.core.timeutil import utcnow
from app.credits import service as credit_service
from app.db.models import Job, JobAddressMatrix, JobStage, Segment, Speaker, Task, User
from app.db.session import get_for_update, lock_job, run_after_commit, session_scope
from app.errors import ApiError, stage_error_payload
from app.ids import SYSTEM_USER_ID, segment_id
from app.schemas.address import AddressApproveQueued, AddressApproveRetranslate, RetranslateBatch
from app.schemas.common import ApiWarning
from app.schemas.jobs import (
    ApproveResponse,
    ApproveSummary,
    CancelResponse,
    JobOptionsInput,
    RerunResponse,
)
from app.settings import get_settings

logger = logging.getLogger(__name__)

__all__ = [
    "AdvanceResult",
    "StageRunStats",
    "advance_job",
    "approve_address_matrix",
    "approve_review",
    "check_queue_capacity",
    "create_job_record",
    "dispatch_next",
    "emit_job_status",
    "hold_with_pack",
    "on_stage_cancelled",
    "on_stage_finished",
    "on_task_finished",
    "queue_position",
    "queue_positions",
    "reconcile",
    "request_cancel",
    "rerun",
]

# Khoá tư vấn (pg_advisory_xact_lock): điều phối pipeline và giới hạn hàng đợi.
DISPATCH_LOCK_KEY = 72026100801
QUEUE_LOCK_KEY = 72026100802
BATCH_WAIT_MESSAGE = "Đang chờ chạy theo lô trên máy GPU ngoài"
CANCEL_FLAG_TTL_SEC = 24 * 3600
WORKER_LOST_KEY = "worker_lost"
ADDRESS_MATRIX_NOT_APPROVED = "ADDRESS_MATRIX_NOT_APPROVED"
_TIME_TOLERANCE = 0.05


@dataclass(frozen=True, slots=True)
class AdvanceResult:
    """Kết quả một lần advance_job cho job được hỏi.

    status: trạng thái job sau khi xử lý; enqueued_stage: khâu vừa được đẩy vào hàng Celery (None nếu không
    đẩy); started_job_id: job khác vừa được chuyển queued -> running khi pipeline rảnh (None nếu không có).
    """

    job_id: str
    status: str
    enqueued_stage: StageName | None
    started_job_id: str | None


@dataclass(frozen=True, slots=True)
class StageRunStats:
    """Thông tin runner ghi vào job_stages khi khâu kết thúc."""

    adapter: str | None
    model: str | None
    profile: str | None
    elapsed_sec: float | None
    gpu_peak_mb: int | None
    metrics: Mapping[str, Any] | None = None


# =====================================================================================================
# Hạ tầng: Celery, Redis, khoá
# =====================================================================================================
def _send_stage(job_id: str, stage: StageName, attempt: int) -> str:
    """Đẩy run_stage vào Celery (tách hàm để test thay được)."""
    from app.worker.tasks import enqueue_stage

    return enqueue_stage(job_id, stage, attempt)


def _revoke(celery_task_id: str) -> None:
    """Gỡ task Celery chưa chạy (runner vẫn tự bỏ qua task cũ nhờ kiểm attempt)."""
    from app.worker.celery_app import celery_app

    celery_app.control.revoke(celery_task_id)


def _set_cancel_flag(job_id: str) -> None:
    get_redis().set(cancel_key(job_id), "1", ex=CANCEL_FLAG_TTL_SEC)


def _clear_cancel_flag(job_id: str) -> None:
    get_redis().delete(cancel_key(job_id))


def _advisory_lock(db: Session, key: int) -> None:
    db.execute(select(func.pg_advisory_xact_lock(key)))


def _dispatch_lock(db: Session) -> None:
    """Khoá tư vấn của bộ điều phối (giữ tới hết transaction, gọi lại trong cùng transaction vẫn được)."""
    _advisory_lock(db, DISPATCH_LOCK_KEY)


def _after_commit(db: Session, fn: Any, *args: Any) -> None:
    def _call() -> None:
        fn(*args)

    run_after_commit(db, _call)


# =====================================================================================================
# Đọc trạng thái
# =====================================================================================================
def _stage_rows(db: Session, job_id: str) -> dict[StageName, JobStage]:
    rows = db.scalars(
        select(JobStage).where(JobStage.job_id == job_id).execution_options(populate_existing=True)
    ).all()
    return {StageName(row.stage): row for row in rows}


def _progress(stages: Mapping[StageName, JobStage]) -> float:
    return weighted_progress(
        {name: (StageStatus(row.status), float(row.progress or 0.0)) for name, row in stages.items()}
    )


def _first_pending(stages: Mapping[StageName, JobStage]) -> StageName | None:
    for name in STAGE_ORDER:
        row = stages.get(name)
        if row is not None and row.status == StageStatus.PENDING:
            return name
    return None


def _matrix_approved(db: Session, job_id: str) -> bool:
    matrix = db.get(JobAddressMatrix, job_id)
    return matrix is not None and matrix.is_approved


def _emit_status(db: Session, job: Job, previous: str | None, *, note: str | None = None) -> None:
    events.job_status(
        job.id,
        status=job.status,
        previous=previous,
        progress=float(job.progress or 0.0),
        current_stage=job.current_stage,
        queue_position=queue_position(db, job.id),
        cancel_requested=bool(job.cancel_requested),
        run_no=job.run_no,
        outputs_stale=bool(job.outputs_stale),
        error=job.error,
        note=note,
        after_commit=db,
    )


def emit_job_status(db: Session, job: Job, previous: str | None, *, note: str | None = None) -> None:
    """Phát job.status của job sau commit (queue_position tính trong transaction hiện tại)."""
    _emit_status(db, job, previous, note=note)


# ---- Hàng đợi ----
def _active_order(db: Session) -> list[str]:
    rows = db.execute(
        select(Job.id, Job.status)
        .where(Job.status.in_((JobStatus.QUEUED.value, JobStatus.RUNNING.value)))
        .order_by(Job.created_at, Job.id)
    ).all()
    running = [job_id for job_id, status in rows if status == JobStatus.RUNNING]
    queued = [job_id for job_id, status in rows if status == JobStatus.QUEUED]
    return running + queued


def queue_position(db: Session, job_id: str) -> int | None:
    """Thứ tự của job trong các job queued và running, bắt đầu từ 1: job running đứng trước, rồi các job
    queued theo created_at (rồi id). Job ở trạng thái khác: None."""
    return queue_positions(db, [job_id]).get(job_id)


def queue_positions(db: Session, job_ids: Collection[str] | None = None) -> dict[str, int]:
    """queue_position cho nhiều job trong một truy vấn (GET /jobs, /me/dashboard, /admin/jobs). job_ids None:
    mọi job queued và running. Job không queued/running không có trong kết quả."""
    order = _active_order(db)
    wanted = set(job_ids) if job_ids is not None else None
    return {
        job_id: position
        for position, job_id in enumerate(order, start=1)
        if wanted is None or job_id in wanted
    }


def check_queue_capacity(db: Session, owner: User) -> None:
    """Kiểm giới hạn hàng đợi trước khi giữ credit (POST /jobs, import, rerun, approve, address-matrix/approve
    khi job còn awaiting_speakers).

    Toàn hệ thống đã có MAX_ACTIVE_JOBS (5) job queued cộng running: 429 QUEUE_FULL details {"scope":
    "system", "limit": 5}. Tài khoản đã có MAX_ACTIVE_JOBS_PER_USER (2): 429 QUEUE_FULL details {"scope":
    "user", "limit": 2}; tài khoản hệ thống usr_00000001 không bị giới hạn theo tài khoản. awaiting_speakers
    và awaiting_review không tính. Job đang được xét (rerun, approve) chưa ở queued/running nên không tự tính.
    Giữ khoá tư vấn tới hết transaction để hai request cùng lúc không cùng lọt qua giới hạn.
    """
    settings = get_settings()
    _advisory_lock(db, QUEUE_LOCK_KEY)
    active = (JobStatus.QUEUED.value, JobStatus.RUNNING.value)
    total = db.scalar(select(func.count()).select_from(Job).where(Job.status.in_(active))) or 0
    if total >= settings.MAX_ACTIVE_JOBS:
        raise ApiError("QUEUE_FULL", details={"scope": "system", "limit": settings.MAX_ACTIVE_JOBS})
    if owner.id == SYSTEM_USER_ID:
        return
    mine = (
        db.scalar(
            select(func.count()).select_from(Job).where(Job.status.in_(active), Job.owner_id == owner.id)
        )
        or 0
    )
    if mine >= settings.MAX_ACTIVE_JOBS_PER_USER:
        raise ApiError("QUEUE_FULL", details={"scope": "user", "limit": settings.MAX_ACTIVE_JOBS_PER_USER})


# =====================================================================================================
# Tạo job
# =====================================================================================================
def create_job_record(
    db: Session,
    *,
    job_id: str,
    owner: User,
    title: str,
    input_filename: str,
    input_ext: str,
    size_bytes: int,
    duration: float,
    has_video: bool,
    media_info: Mapping[str, Any],
    options: Mapping[str, Any],
    billing_kind: BillingKind,
    skipped_stages: Collection[StageName] = (),
    sample_id: str | None = None,
    is_sample: bool = False,
) -> Job:
    """Tạo dòng jobs ở queued (run_no 1, progress tính theo khâu skipped, data_version 1, json_version 0) cùng
    7 dòng job_stages theo STAGE_ORDER (seq 1..7, queue theo STAGE_QUEUE, status pending; khâu trong
    skipped_stages, chỉ asr và translate của job import, là skipped với progress 1).

    job_id do endpoint cấp trước (thư mục /data/jobs/{job_id}/input đã có file). options là JobOptions đầy đủ
    (đã điền mặc định và adapter từ configs/pipeline.yaml); source_lang của jobs lấy từ options.source_lang.
    size_bytes lưu trong media_info["size_bytes"]. Không giữ credit (endpoint gọi CreditService trước, cùng
    transaction), không ghi job.json (gọi jobfile_sync.export_job_json sau khi flush), không commit. Sau khi
    người gọi commit: phát job.status (previous null) và gọi advance_job.
    """
    skipped = {StageName(stage) for stage in skipped_stages}
    bad = skipped - {StageName.ASR, StageName.TRANSLATE}
    if bad:
        raise ValueError(f"chỉ asr và translate được bỏ qua: {sorted(bad)}")
    stage_states = {
        stage: (
            StageStatus.SKIPPED if stage in skipped else StageStatus.PENDING,
            1.0 if stage in skipped else 0.0,
        )
        for stage in STAGE_ORDER
    }
    job = Job(
        id=job_id,
        title=title,
        status=JobStatus.QUEUED.value,
        current_stage=None,
        source_lang=str(options["source_lang"]),
        options=dict(options),
        input_filename=input_filename,
        input_ext=input_ext,
        sample_id=sample_id,
        duration=duration,
        has_video=has_video,
        media_info={**dict(media_info), "size_bytes": int(size_bytes)},
        progress=weighted_progress(stage_states),
        error=None,
        cancel_requested=False,
        data_version=1,
        json_version=0,
        run_no=1,
        run_params={"from_stage": None, "only_stale": False, "keep_manual_edits": True},
        outputs_stale=False,
        is_sample=is_sample,
        archived=False,
        owner_id=owner.id,
        billing_kind=billing_kind.value,
    )
    db.add(job)
    db.flush()
    for seq, stage in enumerate(STAGE_ORDER, start=1):
        status, progress = stage_states[stage]
        db.add(
            JobStage(
                job_id=job_id,
                stage=stage.value,
                seq=seq,
                status=status.value,
                queue=STAGE_QUEUE[stage].value,
                progress=progress,
                attempt=0,
            )
        )
    db.flush()
    return job


# =====================================================================================================
# Đẩy khâu, dừng, hoàn tất
# =====================================================================================================
def _record_celery_id(job_id: str, stage: StageName, attempt: int, celery_id: str) -> None:
    with session_scope() as db:
        db.execute(
            update(JobStage)
            .where(
                JobStage.job_id == job_id,
                JobStage.stage == stage.value,
                JobStage.attempt == attempt,
                JobStage.status.in_((StageStatus.PENDING.value, StageStatus.RUNNING.value)),
            )
            .values(celery_task_id=celery_id)
        )


def _push_stage(db: Session, job: Job, row: JobStage) -> StageName | None:
    """Khâu pending thành khâu hiện tại; đẩy run_stage sau commit (attempt + 1). Trả khâu đã đẩy, None khi
    GPU_MODE=batch giữ khâu GPU chờ chạy theo lô."""
    stage = StageName(row.stage)
    row.attempt = (row.attempt or 0) + 1
    row.status = StageStatus.PENDING.value
    row.error = None
    row.celery_task_id = None
    row.message = None
    job.current_stage = stage.value
    if get_settings().GPU_MODE == "batch" and STAGE_QUEUE[stage] == StageQueue.GPU:
        row.message = BATCH_WAIT_MESSAGE
        return None
    attempt = row.attempt
    job_id = job.id

    def _send() -> None:
        celery_id = _send_stage(job_id, stage, attempt)
        _record_celery_id(job_id, stage, attempt, celery_id)

    run_after_commit(db, _send)
    return stage


def _emit_skipped(
    db: Session, job: Job, stages: Mapping[StageName, JobStage], before: StageName | None
) -> None:
    """stage.completed (skipped) cho khâu bỏ qua đứng trước `before` mà chưa báo (asr, translate import)."""
    reported: list[str] = list((job.run_params or {}).get("skipped_reported") or [])
    changed = False
    for name in STAGE_ORDER:
        if before is not None and name == before:
            break
        row = stages.get(name)
        if row is None or row.status != StageStatus.SKIPPED or name.value in reported:
            continue
        reported.append(name.value)
        changed = True
        events.stage_completed(
            job.id,
            stage=name.value,
            status=StageStatus.SKIPPED.value,
            elapsed_sec=None,
            job_progress=_progress(stages),
            summary={},
            after_commit=db,
        )
    if changed:
        job.run_params = {**(job.run_params or {}), "skipped_reported": reported}


def _pause(db: Session, job: Job, stages: Mapping[StageName, JobStage], status: JobStatus) -> None:
    previous = job.status
    job.status = status.value
    job.current_stage = None
    job.progress = _progress(stages)
    _emit_status(db, job, previous)


def _complete(db: Session, job: Job, stages: Mapping[StageName, JobStage]) -> None:
    previous = job.status
    job.status = JobStatus.COMPLETED.value
    job.current_stage = None
    job.progress = 1.0
    job.finished_at = utcnow()
    job.outputs_stale = False
    job.cancel_requested = False
    credit_service.settle_for_job(db, job, "completed")
    _emit_status(db, job, previous)


def review_approved(job: Job) -> bool:
    """Lượt chạy hiện tại đã được duyệt phụ đề (approve), hoặc không cần duyệt (rerun từ tts/mix của job đã
    duyệt). false thì khâu tts đang lồng tiếng sẵn cho lúc duyệt và xong thì dừng chờ duyệt
    (docs/adr/1007)."""
    return bool((job.run_params or {}).get("review_approved"))


def _reset_stage(row: JobStage) -> None:
    row.status = StageStatus.PENDING.value
    row.progress = 0.0
    row.error = None
    row.started_at = None
    row.finished_at = None
    row.elapsed_sec = None
    row.message = None
    row.heartbeat_at = None
    row.worker_id = None
    row.celery_task_id = None
    row.metrics = None


def _can_dub_before_review(db: Session, job: Job) -> bool:
    """Lồng tiếng sẵn trước khi duyệt được khi adapter TTS sẵn sàng, mọi câu có thời gian hợp lệ và mọi nhân
    vật có giọng (cùng các điều kiện approve kiểm, trừ câu thiếu lời: khâu tts bỏ qua câu đó). Không được thì
    dừng chờ duyệt ngay như trước để người dùng sửa."""
    cap = adapter_capabilities("tts").get(str((job.options.get("tts") or {}).get("adapter")))
    if cap is None or not cap.available:
        return False
    blockers = _review_blockers(db, job)
    return not blockers["segments_bad_time"] and not blockers["speakers_without_voice"]


def _dub_before_review(db: Session, job: Job, stages: Mapping[StageName, JobStage]) -> StageName | None:
    """Đã có bản dịch (translate done, hoặc job import đã có lời Việt): đẩy khâu tts để mọi câu có giọng Việt
    trước khi người dùng duyệt; không lồng sẵn được thì dừng chờ duyệt. Trả khâu vừa đẩy."""
    tts = stages.get(StageName.TTS)
    if tts is None or tts.status != StageStatus.PENDING or not _can_dub_before_review(db, job):
        _pause(db, job, stages, JobStatus.AWAITING_REVIEW)
        return None
    job.progress = _progress(stages)
    return _push_stage(db, job, tts)


def _advance_running(
    db: Session, job: Job, stages: Mapping[StageName, JobStage], just_finished: StageName | None
) -> StageName | None:
    """Job running vừa xong khâu just_finished (None: vừa được chọn chạy): dừng chờ duyệt, hoàn tất hoặc đẩy
    khâu pending kế tiếp. Trả khâu vừa đẩy."""
    translate = stages.get(StageName.TRANSLATE)
    if just_finished == StageName.DIARIZE:
        if translate is not None and translate.status == StageStatus.SKIPPED:
            _emit_skipped(db, job, stages, StageName.TTS)
            return _dub_before_review(db, job, stages)
        _pause(db, job, stages, JobStatus.AWAITING_SPEAKERS)
        return None
    if just_finished == StageName.TRANSLATE:
        return _dub_before_review(db, job, stages)
    if just_finished == StageName.TTS and not review_approved(job):
        _pause(db, job, stages, JobStatus.AWAITING_REVIEW)
        return None
    following = _first_pending(stages)
    _emit_skipped(db, job, stages, following)
    if following is None:
        _complete(db, job, stages)
        return None
    if following == StageName.TRANSLATE and not _matrix_approved(db, job.id):
        _pause(db, job, stages, JobStatus.AWAITING_SPEAKERS)
        return None
    job.progress = _progress(stages)
    return _push_stage(db, job, stages[following])


def _start_job(db: Session, job: Job) -> bool:
    """queued -> running và đẩy khâu đầu; trả True khi job còn running sau đó."""
    previous = job.status
    job.status = JobStatus.RUNNING.value
    job.cancel_requested = False
    if job.started_at is None:
        job.started_at = utcnow()
    job.finished_at = None
    stages = _stage_rows(db, job.id)
    job.progress = _progress(stages)
    _advance_running(db, job, stages, None)
    if job.status == JobStatus.RUNNING:
        _emit_status(db, job, previous)
        return True
    return False


def dispatch_next(db: Session) -> str | None:
    """Pipeline rảnh (không job nào running) thì lấy job queued có created_at nhỏ nhất (khoá FOR UPDATE SKIP
    LOCKED), đặt running, started_at nếu chưa có, đẩy khâu pending đầu tiên vào hàng đúng loại, phát
    job.status sau commit. Job dừng ngay (khâu kế là translate mà ma trận chưa duyệt) thì xét job kế. Trả
    job_id vừa chạy, hoặc None. Không commit."""
    _dispatch_lock(db)
    running = db.scalar(select(Job.id).where(Job.status == JobStatus.RUNNING.value).limit(1))
    if running is not None:
        return None
    while True:
        candidate = db.scalars(
            select(Job)
            .where(Job.status == JobStatus.QUEUED.value)
            .order_by(Job.created_at, Job.id)
            .limit(1)
            .with_for_update(skip_locked=True, key_share=True)
            .execution_options(populate_existing=True)
        ).first()
        if candidate is None:
            return None
        if _start_job(db, candidate):
            return candidate.id


def advance_job(db: Session, job_id: str) -> AdvanceResult:
    """Đưa job đi bước kế tiếp; API và worker cùng gọi. Khoá jobs FOR UPDATE (sau khoá điều phối).

    - Job running mà khâu hiện tại đã done/skipped: chọn khâu pending kế tiếp theo STAGE_ORDER. Khâu vừa xong
      là diarize: đặt awaiting_speakers (current_stage null, progress 0.45), không đẩy gì; job import đã có
      bản dịch (translate skipped) thì như translate xong. Khâu kế là translate mà job_address_matrix chưa
      duyệt: đặt awaiting_speakers. Khâu vừa xong là translate: đẩy tts để lồng tiếng sẵn mọi câu
      (docs/adr/1007); adapter TTS chưa sẵn sàng, câu sai thời gian hoặc nhân vật chưa có giọng thì đặt
      awaiting_review ngay (progress 0.60). Khâu vừa xong là tts mà lượt chạy chưa duyệt
      (run_params.review_approved): đặt awaiting_review (progress 0.90), không đẩy gì. Không còn khâu pending
      (mix done): đặt completed, progress 1, finished_at, outputs_stale false, settle_for_job (charge) cùng
      transaction, phát job.status sau commit. Còn khâu pending khác: đẩy khâu
      đó (attempt + 1, celery_task_id), current_stage = khâu đó.
    - Job queued: nếu không có job nào running thì gọi dispatch_next (job queued cũ nhất được chạy, có thể là
      job khác).
    - Job vừa rời running (awaiting_*, completed, failed, cancelled): gọi dispatch_next để chuyển lượt.
    - Job có cancel_requested: không đẩy khâu mới; khâu hiện tại không còn chạy thì job chuyển cancelled.
    Không commit; Celery task gửi sau commit.
    """
    _dispatch_lock(db)
    job = lock_job(db, job_id)
    if job is None:
        raise ApiError("JOB_NOT_FOUND")
    enqueued: StageName | None = None
    started: str | None = None
    if job.status == JobStatus.RUNNING:
        stages = _stage_rows(db, job.id)
        current = stages.get(StageName(job.current_stage)) if job.current_stage else None
        if job.cancel_requested:
            if current is not None and current.status == StageStatus.RUNNING:
                return AdvanceResult(job.id, job.status, None, None)
            _finalize_cancel(db, job, stages)
        elif current is not None and current.status in (
            StageStatus.PENDING,
            StageStatus.RUNNING,
            StageStatus.FAILED,
        ):
            return AdvanceResult(job.id, job.status, None, None)
        else:
            just_finished = StageName(job.current_stage) if job.current_stage else None
            enqueued = _advance_running(db, job, stages, just_finished)
        if job.status != JobStatus.RUNNING:
            started = dispatch_next(db)
    else:
        started = dispatch_next(db)
        if started == job.id:
            db.refresh(job)
            enqueued = StageName(job.current_stage) if job.current_stage else None
            started = None
    return AdvanceResult(job.id, job.status, enqueued, started)


# =====================================================================================================
# Lỗi, huỷ
# =====================================================================================================
def _stage_error(error: Mapping[str, Any] | None) -> dict[str, Any]:
    """Chuẩn hoá error của runner về {code, message, details} với mã lỗi khâu chốt."""
    raw = dict(error or {})
    code = str(raw.get("code") or "STAGE_FAILED")
    details = dict(raw.get("details") or {})
    message = raw.get("message")
    try:
        return stage_error_payload(code, message if isinstance(message, str) else None, details)
    except KeyError:
        details.setdefault("adapter_code", code)
        return stage_error_payload("STAGE_FAILED", message if isinstance(message, str) else None, details)


def _fail(
    db: Session, job: Job, stages: Mapping[StageName, JobStage], row: JobStage, error: dict[str, Any]
) -> None:
    now = utcnow()
    row.status = StageStatus.FAILED.value
    row.error = error
    row.finished_at = now
    if row.started_at is not None and row.elapsed_sec is None:
        row.elapsed_sec = round(max(0.0, (now - row.started_at).total_seconds()), 2)
    previous = job.status
    job.status = JobStatus.FAILED.value
    job.error = {**error, "details": {**error.get("details", {}), "stage": row.stage}}
    job.current_stage = None
    job.cancel_requested = False
    job.finished_at = now
    job.progress = _progress(stages)
    credit_service.settle_for_job(db, job, "failed")
    events.stage_failed(job.id, stage=row.stage, error=error, after_commit=db)
    _emit_status(db, job, previous)


def _finalize_cancel(db: Session, job: Job, stages: Mapping[StageName, JobStage]) -> None:
    """Job thành cancelled: khâu dở về pending (task Celery chưa chạy bị gỡ), task lẻ queued bị gỡ, chốt khoản
    giữ (settled_reason cancelled), phát job.status sau commit."""
    for row in stages.values():
        if row.status == StageStatus.RUNNING or (
            row.status == StageStatus.PENDING and job.current_stage == row.stage
        ):
            if row.status == StageStatus.PENDING and row.celery_task_id:
                _after_commit(db, _revoke, row.celery_task_id)
            # attempt tăng để task Celery cũ (nếu còn) không khớp và bị runner bỏ qua.
            row.attempt = (row.attempt or 0) + 1
            row.status = StageStatus.PENDING.value
            row.progress = 0.0
            row.started_at = None
            row.finished_at = None
            row.heartbeat_at = None
            row.worker_id = None
            row.celery_task_id = None
            row.message = None
    previous = job.status
    job.status = JobStatus.CANCELLED.value
    job.cancel_requested = False
    job.current_stage = None
    job.finished_at = utcnow()
    job.progress = _progress(stages)
    task_service.cancel_queued_tasks(db, job.id)
    credit_service.settle_for_job(db, job, "cancelled")
    _emit_status(db, job, previous)
    _after_commit(db, _clear_cancel_flag, job.id)


# =====================================================================================================
# Callback của runner (worker)
# =====================================================================================================
def _apply_stats(row: JobStage, stats: StageRunStats | None) -> None:
    if stats is None:
        return
    if stats.adapter is not None:
        row.adapter = stats.adapter
    if stats.model is not None:
        row.model = stats.model
    if stats.profile is not None:
        row.profile = stats.profile
    if stats.elapsed_sec is not None:
        row.elapsed_sec = round(float(stats.elapsed_sec), 2)
    if stats.gpu_peak_mb is not None:
        row.gpu_peak_mb = int(stats.gpu_peak_mb)
    if stats.metrics is not None:
        keep = (
            {WORKER_LOST_KEY: row.metrics[WORKER_LOST_KEY]}
            if row.metrics and WORKER_LOST_KEY in row.metrics
            else {}
        )
        row.metrics = {**dict(stats.metrics), **keep}


def _summary(stage: StageName, imported: sync.ImportSummary) -> dict[str, Any]:
    summary: dict[str, Any] = {"speakers": imported.speakers, "segments": imported.segments}
    if stage == StageName.TRANSLATE and imported.address_mismatch is not None:
        summary["address_mismatch"] = imported.address_mismatch
    return summary


def on_stage_finished(
    job_id: str,
    stage: StageName,
    ok: bool,
    error: Mapping[str, Any] | None,
    *,
    stats: StageRunStats | None = None,
) -> None:
    """Runner gọi khi tiến trình con của khâu thoát. Tự mở transaction (session_scope) và commit.

    ok=True (thoát mã 0): jobfile_sync.import_job_json(db, job_id, stage) (kiểm job.schema.json, nhập vào
    PostgreSQL; sai thì coi như khâu lỗi STAGE_FAILED với details.fields), ghi adapter, model, profile,
    elapsed_sec, gpu_peak_mb, metrics vào job_stages, khâu done, progress 1, finished_at; khâu mix thì ghi
    outputs (tts_adapter) và job_metrics. Phát stage.completed (kèm summary speakers, segments; thêm
    address_mismatch sau translate) rồi advance_job. Job đã có cancel_requested thì khâu vẫn done nhưng job
    chuyển cancelled.

    ok=False: error là {code, message, details} với code là mã lỗi khâu (app.errors.STAGE_ERROR_CODES; mã
    riêng của adapter nằm trong details.adapter_code). Khâu failed với error; job failed, jobs.error = error
    kèm details.stage, current_stage null, finished_at; settle_for_job (release theo auto_refund_failed) cùng
    transaction; phát stage.failed, job.status, credit.updated sau commit; rồi dispatch_next. Riêng
    translate báo ADDRESS_MATRIX_NOT_APPROVED: khâu về pending, job về awaiting_speakers. Gọi lại cho khâu
    không còn running (đã xử lý) thì bỏ qua (idempotent).
    """
    stage = StageName(stage)
    with session_scope() as db:
        _dispatch_lock(db)
        job = lock_job(db, job_id)
        if job is None:
            logger.warning("on_stage_finished: không còn job %s", job_id)
            return
        stages = _stage_rows(db, job_id)
        row = stages.get(stage)
        if row is None or row.status != StageStatus.RUNNING:
            logger.info("on_stage_finished: %s/%s không còn running, bỏ qua", job_id, stage.value)
            return
        _apply_stats(row, stats)
        now = utcnow()
        if row.elapsed_sec is None and row.started_at is not None:
            row.elapsed_sec = round(max(0.0, (now - row.started_at).total_seconds()), 2)
        failure: dict[str, Any] | None = None
        imported: sync.ImportSummary | None = None
        if ok:
            try:
                imported = sync.import_job_json(db, job_id, stage)
            except (sync.JobImportError, ValueError) as exc:
                logger.error("Nhập job.json của %s sau khâu %s lỗi: %s", job_id, stage.value, exc)
                fields = getattr(exc, "errors", [])
                failure = stage_error_payload(
                    "STAGE_FAILED",
                    "Kết quả của khâu không hợp lệ.",
                    {"fields": fields[:20], "reason": str(exc)},
                )
        else:
            failure = _stage_error(error)
        if failure is not None:
            details = failure.get("details") or {}
            if stage == StageName.TRANSLATE and ADDRESS_MATRIX_NOT_APPROVED in (
                failure.get("code"),
                details.get("adapter_code"),
            ):
                row.status = StageStatus.PENDING.value
                row.progress = 0.0
                row.started_at = None
                row.finished_at = None
                row.message = None
                _pause(db, job, stages, JobStatus.AWAITING_SPEAKERS)
            else:
                _fail(db, job, stages, row, failure)
            dispatch_next(db)
            return
        assert imported is not None
        row.status = StageStatus.DONE.value
        row.progress = 1.0
        row.finished_at = now
        row.error = None
        row.message = None
        row.heartbeat_at = None
        job.progress = _progress(stages)
        events.stage_completed(
            job_id,
            stage=stage.value,
            status=StageStatus.DONE.value,
            elapsed_sec=row.elapsed_sec,
            job_progress=job.progress,
            summary=_summary(stage, imported),
            after_commit=db,
        )
        if job.cancel_requested:
            _finalize_cancel(db, job, stages)
            dispatch_next(db)
            return
        if job.status == JobStatus.RUNNING and job.current_stage == stage.value:
            _advance_running(db, job, stages, stage)
            if job.status != JobStatus.RUNNING:
                dispatch_next(db)
        else:
            advance_job(db, job_id)


def on_stage_cancelled(job_id: str, stage: StageName) -> None:
    """Runner gọi khi đã dừng tiến trình con vì cancel_requested (SIGTERM, sau 3 giây SIGKILL). Tự mở
    transaction và commit: khâu dở về pending (progress 0, started_at null), job cancelled, cancel_requested
    false, current_stage null, finished_at; settle_for_job (release theo auto_refund_cancelled, settled_reason
    cancelled); phát job.status và credit.updated sau commit (không phát stage.failed); rồi dispatch_next."""
    stage = StageName(stage)
    with session_scope() as db:
        _dispatch_lock(db)
        job = lock_job(db, job_id)
        if job is None:
            return
        if job.status != JobStatus.RUNNING:
            logger.info("on_stage_cancelled: job %s đã ở %s, bỏ qua", job_id, job.status)
            return
        stages = _stage_rows(db, job_id)
        _finalize_cancel(db, job, stages)
        dispatch_next(db)


def _task_segment_idxs(task: Task) -> list[int]:
    if task.segment_idx is not None:
        return [int(task.segment_idx)]
    raw = (task.params or {}).get("segments") or []
    return [int(idx) for idx in raw if isinstance(idx, int) and not isinstance(idx, bool)]


def _restore_matrix_after_failed_suggest(db: Session, job: Job, task: Task) -> None:
    """address_suggest lỗi khi ma trận đã có gợi ý từ lần trước (gọi lại speakers/confirm): ma trận về ready
    với các ô cũ thay vì kẹt ở suggesting, phát address_matrix.updated (gọi sau task.updated failed,
    docs/adr/0828). Lần gợi ý đầu tiên lỗi thì chưa có gì để trả về: ma trận giữ suggesting, người dùng bấm
    Tiếp tục ở Thông tin nhân vật lần nữa."""
    matrix = get_for_update(db, JobAddressMatrix, job.id)
    if (
        matrix is None
        or matrix.status != MatrixStatus.SUGGESTING
        or matrix.suggest_task_id != task.id
        or not matrix.cells
    ):
        return
    matrix.status = MatrixStatus.READY.value
    db.flush()
    events.address_matrix_updated(
        job.id,
        reason="suggested",
        version=matrix.version,
        status=matrix.status,
        approved_version=matrix.approved_version,
        matrix=address_matrix_out(db, job, matrix).model_dump(mode="json", by_alias=True),
        after_commit=db,
    )


_TASK_FIELDS: dict[TaskAction, list[str]] = {
    TaskAction.RETRANSLATE: ["vi", "vi_edited", "translation", "flags", "tts", "keep_original"],
    TaskAction.SHORTEN: ["vi", "vi_edited", "translation", "flags", "tts"],
    TaskAction.SYNTHESIZE: ["tts"],
}


def on_task_finished(
    task_id: str,
    ok: bool,
    result: Mapping[str, Any] | None,
    error: Mapping[str, Any] | None,
    *,
    segment_ids: Collection[int] = (),
) -> None:
    """Runner gọi khi một tác vụ lẻ (retranslate, shorten, synthesize, address_suggest, preview) xong. Tự mở
    transaction và commit; không đổi jobs.status.

    ok=True: nhập kết quả bằng jobfile_sync.import_task_results (chỉ vi, translation, flags với retranslate và
    shorten; tts với synthesize; addressee, relation, job_address_matrix với address_suggest), tasks.status
    done, result, finished_at; job completed có câu đổi thì outputs_stale=true; phát segment.updated cho từng
    câu, address_matrix.updated (address_suggest: status ready), task.updated. segment_ids: idx các câu đã
    xong (task theo lô có thể xong một phần; câu lỗi giữ lời cũ và vào result.failed); rỗng thì mọi câu của
    task. ok=False: tasks.status failed, error là mã lỗi khâu (STAGE_TIMEOUT, TTS_FAILED...), phát
    task.updated; address_suggest lỗi khi ma trận đã có gợi ý cũ thì ma trận về ready (docs/adr/0828). Task đã
    done hoặc failed thì bỏ qua (idempotent).
    """
    with session_scope() as db:
        job_id = db.scalar(select(Task.job_id).where(Task.id == task_id))
        job = lock_job(db, job_id) if job_id else None
        task = get_for_update(db, Task, task_id)
        if task is None:
            logger.warning("on_task_finished: không có task %s", task_id)
            return
        if task.status in (TaskStatus.DONE.value, TaskStatus.FAILED.value):
            return
        action = TaskAction(task.action)
        now = utcnow()
        seg_api_id = segment_id(task.segment_idx) if task.segment_idx is not None else None
        if not ok:
            task.status = TaskStatus.FAILED.value
            task.error = _stage_error(error)
            task.finished_at = now
            if job is not None:
                events.task_updated(
                    job.id,
                    task_id=task.id,
                    action=action.value,
                    status=task.status,
                    segment_id=seg_api_id,
                    error=task.error,
                    after_commit=db,
                )
                if action == TaskAction.ADDRESS_SUGGEST:
                    # Sau task.updated failed: hộp "Đang chuẩn bị ma trận xưng hô" báo lỗi chứ không coi ma
                    # trận ready là gợi ý xong.
                    _restore_matrix_after_failed_suggest(db, job, task)
            return
        changed: tuple[int, ...] = ()
        if job is not None and action != TaskAction.PREVIEW:
            wanted = list(segment_ids) or _task_segment_idxs(task)
            imported = sync.import_task_results(db, job.id, action, wanted)
            changed = imported.changed_segments
            if changed and job.status == JobStatus.COMPLETED:
                job.outputs_stale = True
        task.status = TaskStatus.DONE.value
        task.result = dict(result or {})
        task.error = None
        task.finished_at = now
        if job is None:
            return
        if changed and action in _TASK_FIELDS:
            outs = segments_out(db, job, changed)
            for idx in changed:
                if idx in outs:
                    events.segment_updated(
                        job.id,
                        segment_id=segment_id(idx),
                        fields=_TASK_FIELDS[action],
                        segment=outs[idx].model_dump(mode="json", by_alias=True),
                        task_id=task.id,
                        after_commit=db,
                    )
        if action == TaskAction.ADDRESS_SUGGEST:
            matrix = db.get(JobAddressMatrix, job.id)
            if matrix is not None:
                full = address_matrix_out(db, job, matrix)
                events.address_matrix_updated(
                    job.id,
                    reason="suggested",
                    version=matrix.version,
                    status=matrix.status,
                    approved_version=matrix.approved_version,
                    matrix=full.model_dump(mode="json", by_alias=True),
                    after_commit=db,
                )
        events.task_updated(
            job.id,
            task_id=task.id,
            action=action.value,
            status=task.status,
            segment_id=seg_api_id,
            result=task.result,
            after_commit=db,
        )


# =====================================================================================================
# Thao tác của người dùng (endpoint gọi, endpoint commit)
# =====================================================================================================
def request_cancel(db: Session, job: Job, *, actor: User) -> tuple[CancelResponse, int]:
    """POST /jobs/{job_id}/cancel. Khoá điều phối rồi jobs. Trả (body, mã HTTP).

    - queued, awaiting_speakers, awaiting_review: cancelled ngay, các khâu giữ trạng thái, current_stage null,
      finished_at; gỡ task lẻ queued của job (tasks.cancel_queued_tasks); settle_for_job (release,
      settled_reason cancelled) cùng transaction; phát job.status và credit.updated sau commit. Trả (body có
      billing, 200).
    - running mà khâu hiện tại đang chạy trong tiến trình con: cancel_requested=true, đặt cờ Redis
      cancel:{job_id} (app.core.heartbeat.cancel_key) sau commit, phát job.status (cancel_requested true);
      gọi lại khi cờ đã bật vẫn 202. Trả (body không billing, 202).
    - running mà khâu hiện tại chưa được worker nhận (còn trong hàng Celery hoặc chờ chạy theo lô): gỡ task
      Celery và huỷ ngay như trên rồi chuyển lượt cho job kế (200, docs/adr/0824).
    - completed, failed, cancelled: 409 JOB_NOT_CANCELLABLE.
    """
    _dispatch_lock(db)
    locked = lock_job(db, job.id)
    if locked is None:
        raise ApiError("JOB_NOT_FOUND")
    job = locked
    if job.status in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED):
        raise ApiError("JOB_NOT_CANCELLABLE", details={"status": job.status})
    stages = _stage_rows(db, job.id)
    if job.status == JobStatus.RUNNING:
        current = stages.get(StageName(job.current_stage)) if job.current_stage else None
        if current is not None and current.status == StageStatus.RUNNING:
            if not job.cancel_requested:
                job.cancel_requested = True
                _emit_status(db, job, job.status)
            _after_commit(db, _set_cancel_flag, job.id)
            return CancelResponse(id=job.id, status=JobStatus.RUNNING, cancel_requested=True), 202
    was_running = job.status == JobStatus.RUNNING
    _finalize_cancel(db, job, stages)
    if was_running:
        dispatch_next(db)
    return (
        CancelResponse(
            id=job.id,
            status=JobStatus.CANCELLED,
            cancel_requested=False,
            billing=billing_for_job(db, job),
        ),
        200,
    )


def _stage_index(stage: StageName) -> int:
    return STAGE_ORDER.index(stage)


def _resolve_from_stage(stages: Mapping[StageName, JobStage], from_stage: StageName | None) -> StageName:
    if from_stage is not None:
        return from_stage
    for name in STAGE_ORDER:
        row = stages.get(name)
        if row is not None and row.status in (StageStatus.FAILED, StageStatus.PENDING):
            return name
    raise invalid_options("from_stage", "không còn khâu lỗi hoặc chưa chạy để chạy lại")


def _stale_tts_segments(
    db: Session, job: Job, *, only_stale: bool, adapter_changed: bool, mode_changed: bool
) -> int:
    base = (
        select(func.count())
        .select_from(Segment)
        .where(Segment.job_id == job.id, Segment.vi.is_not(None), func.length(func.trim(Segment.vi)) > 0)
    )
    if not only_stale or adapter_changed or mode_changed:
        return int(db.scalar(base) or 0)
    return int(db.scalar(base.where(Segment.tts_audio.is_(None) | Segment.tts_stale.is_(True))) or 0)


def _clear_translations(db: Session, job: Job, *, keep_manual_edits: bool) -> None:
    """Rerun từ translate trở về trước: xoá vi của câu không giữ để khâu translate dịch lại. Câu máy đánh dấu
    giữ tiếng gốc (keep_original_by rule, llm) được xét lại; quyết định của người dùng được giữ (ADR 0997)."""
    rows = db.scalars(select(Segment).where(Segment.job_id == job.id)).all()
    for seg in rows:
        if seg.keep_original and seg.keep_original_by != KeepOriginalBy.USER:
            seg.keep_original = False
            seg.keep_original_by = None
            seg.version = (seg.version or 1) + 1
        if seg.vi is None:
            continue
        if seg.vi_edited and keep_manual_edits:
            continue
        seg.vi = None
        seg.vi_edited = False
        seg.vi_stale = False
        seg.vi_matrix_version = None
        seg.address_mismatch = False
        if seg.tts_audio:
            seg.tts_stale = True
        seg.version = (seg.version or 1) + 1


def _insufficient_with_pack(db: Session, exc: ApiError) -> ApiError:
    """Bổ sung suggested_pack_id vào 402 INSUFFICIENT_CREDITS (gói nhỏ nhất đủ bù phần thiếu)."""
    if exc.code != "INSUFFICIENT_CREDITS" or "suggested_pack_id" in exc.details:
        return exc
    from app.billing.service import suggest_pack

    shortfall = int(exc.details.get("shortfall") or 0)
    details = {**exc.details, "suggested_pack_id": suggest_pack(db, shortfall)}
    return ApiError("INSUFFICIENT_CREDITS", exc.message, details)


def hold_with_pack(db: Session, *, user_id: str, job: Job, quote: credit_service.Quote) -> None:
    """credit_service.hold; thiếu credit thì 402 kèm suggested_pack_id."""
    try:
        credit_service.hold(db, user_id=user_id, job=job, quote=quote)
    except ApiError as exc:
        raise _insufficient_with_pack(db, exc) from None


def rerun(
    db: Session,
    job: Job,
    *,
    actor: User,
    from_stage: StageName | None,
    only_stale: bool,
    keep_manual_edits: bool,
    expected_credits: int | None,
    options: JobOptionsInput,
) -> RerunResponse:
    """POST /jobs/{job_id}/rerun. Khoá jobs rồi users.

    Kiểm theo thứ tự: archived (409 JOB_ARCHIVED); queued/running (409 JOB_BUSY); task lẻ queued/running (409
    TASK_ALREADY_PENDING, details.task_ids); options và from_stage (422 INVALID_OPTIONS với details.field:
    only_stale khi from_stage khác tts; khâu trước from_stage chưa done/skipped; awaiting_review mà from_stage
    sau translate; awaiting_speakers mà from_stage sau diarize; from_stage null mà không còn khâu failed hoặc
    pending; adapter không có hoặc available=false; duration_mode ngoài duration_modes của adapter TTS mới;
    đổi tts.adapter khi from_stage là mix; đổi translation.adapter khi from_stage sau translate); from_stage
    translate mà ma trận chưa duyệt (409 ADDRESS_MATRIX_NOT_APPROVED); hàng đợi (check_queue_capacity, 429);
    giá (quote theo khoá giọng <adapter>_m<mức>; lớn hơn expected_credits: 409 PRICE_CHANGED details
    {expected, actual}; thiếu credit: 402 INSUFFICIENT_CREDITS).

    Thực hiện: from_stage null quy về khâu failed hoặc pending đầu tiên; khâu đó và các khâu sau về pending
    (xoá error, progress 0, started_at, finished_at); options gộp sâu vào options cũ; run_no + 1; run_params =
    {from_stage, only_stale, keep_manual_edits}; jobs.error null; billing_kind theo quote (dub, new_version,
    rerender) và giữ credit nếu có giá (job chờ duyệt dùng lại khoản giữ đang mở); job queued,
    cancel_requested false, finished_at null; data_version + 1; from_stage từ translate trở về trước thì xoá
    vi của câu không giữ. stale_segments: số câu sẽ sinh lại khi from_stage là tts (tts stale hoặc chưa có
    giọng; đổi adapter, mức thời lượng hoặc only_stale=false thì mọi câu có lời Việt), 0 với khâu khác. Sau
    commit: job.status, credit.updated, advance_job.
    """
    locked = lock_job(db, job.id)
    if locked is None:
        raise ApiError("JOB_NOT_FOUND")
    job = locked
    if job.archived:
        raise ApiError("JOB_ARCHIVED")
    if job.status in (JobStatus.QUEUED, JobStatus.RUNNING):
        raise ApiError("JOB_BUSY", details={"status": job.status})
    task_service.ensure_no_pending_tasks(db, job.id)
    stages = _stage_rows(db, job.id)
    if only_stale and from_stage != StageName.TTS:
        raise invalid_options("only_stale", "only_stale chỉ dùng khi from_stage là tts")
    start = _resolve_from_stage(stages, from_stage)
    for name in STAGE_ORDER[: _stage_index(start)]:
        row = stages.get(name)
        if row is None or row.status not in (StageStatus.DONE, StageStatus.SKIPPED):
            raise invalid_options("from_stage", f"khâu {name.value} chưa xong")
    if job.status == JobStatus.AWAITING_REVIEW and _stage_index(start) > _stage_index(StageName.TRANSLATE):
        raise invalid_options("from_stage", "job đang chờ duyệt phụ đề: dùng approve để chạy tiếp")
    if job.status == JobStatus.AWAITING_SPEAKERS and _stage_index(start) > _stage_index(StageName.DIARIZE):
        raise invalid_options("from_stage", "job đang chờ thông tin nhân vật")
    sent = input_dump(options)
    new_options = merge_options(job.options, options)
    validate_adapters(new_options, explicit=sent)
    old_tts = job.options.get("tts") or {}
    new_tts = new_options.get("tts") or {}
    adapter_changed = new_tts.get("adapter") != old_tts.get("adapter")
    mode_changed = new_tts.get("duration_mode") != old_tts.get("duration_mode")
    if adapter_changed and start == StageName.MIX:
        raise invalid_options("tts.adapter", "không đổi adapter TTS khi chỉ chạy lại khâu mix")
    old_translation = (job.options.get("translation") or {}).get("adapter")
    if (new_options.get("translation") or {}).get("adapter") != old_translation and _stage_index(
        start
    ) > _stage_index(StageName.TRANSLATE):
        raise invalid_options("translation.adapter", "đổi adapter dịch cần chạy lại từ khâu translate")
    if start == StageName.TRANSLATE and not _matrix_approved(db, job.id):
        raise ApiError("ADDRESS_MATRIX_NOT_APPROVED")
    owner = db.get(User, job.owner_id)
    if owner is None:
        raise ApiError("JOB_NOT_FOUND")
    check_queue_capacity(db, owner)
    exempt = job.billing_kind == BillingKind.EXEMPT or job.owner_id == SYSTEM_USER_ID
    quote: credit_service.Quote | None = None
    if not exempt:
        key = credit_service.voice_key(str(new_tts.get("adapter")), int(new_tts.get("duration_mode") or 2))
        quote = credit_service.quote(db, job, start, key)
        if expected_credits is not None and quote.credits > expected_credits:
            raise ApiError("PRICE_CHANGED", details={"expected": expected_credits, "actual": quote.credits})

    stale_segments = (
        _stale_tts_segments(
            db, job, only_stale=only_stale, adapter_changed=adapter_changed, mode_changed=mode_changed
        )
        if start == StageName.TTS
        else 0
    )
    # Đã duyệt phụ đề trước đó (cờ của lượt trước, hoặc job từng ghép xong video) mà chạy lại từ sau translate
    # thì không dừng chờ duyệt nữa; chạy lại từ translate trở về trước thì lồng tiếng sẵn rồi chờ duyệt lại.
    mix_row = stages.get(StageName.MIX)
    approved_before = review_approved(job) or (mix_row is not None and mix_row.status == StageStatus.DONE)
    keep_approval = approved_before and _stage_index(start) > _stage_index(StageName.TRANSLATE)
    reset: list[StageName] = list(STAGE_ORDER[_stage_index(start) :])
    for name in reset:
        _reset_stage(stages[name])
    if _stage_index(start) <= _stage_index(StageName.TRANSLATE):
        _clear_translations(db, job, keep_manual_edits=keep_manual_edits)
    previous = job.status
    job.options = new_options
    job.source_lang = str(new_options["source_lang"])
    job.run_no = job.run_no + 1
    job.run_params = {
        "from_stage": start.value,
        "only_stale": only_stale,
        "keep_manual_edits": keep_manual_edits,
        "review_approved": keep_approval,
    }
    job.error = None
    job.status = JobStatus.QUEUED.value
    job.current_stage = None
    job.cancel_requested = False
    job.finished_at = None
    job.progress = _progress(stages)
    job.data_version = (job.data_version or 0) + 1
    if exempt:
        job.billing_kind = BillingKind.EXEMPT.value
    elif quote is not None and quote.kind != "reuse_hold":
        job.billing_kind = BillingKind(quote.kind).value
    db.flush()
    if quote is not None and quote.credits > 0:
        hold_with_pack(db, user_id=job.owner_id, job=job, quote=quote)
    _emit_status(db, job, previous)
    return RerunResponse(
        id=job.id,
        from_stage=start,
        reset_stages=reset,
        stale_segments=stale_segments,
        queue_position=queue_position(db, job.id),
        run_no=job.run_no,
        tts_adapter=str(new_tts.get("adapter")),
        billing=billing_for_job(db, job),
    )


def _review_blockers(db: Session, job: Job) -> dict[str, list[str]]:
    segments = db.scalars(select(Segment).where(Segment.job_id == job.id).order_by(Segment.idx)).all()
    missing_vi: list[str] = []
    bad_time: list[str] = []
    limit = (job.duration + _TIME_TOLERANCE) if job.duration else None
    for seg in segments:
        if (seg.vi is None or not seg.vi.strip()) and not seg.keep_original:  # giữ tiếng gốc: không cần vi
            missing_vi.append(segment_id(seg.idx))
        if seg.start_sec < 0 or seg.start_sec >= seg.end_sec or (limit is not None and seg.end_sec > limit):
            bad_time.append(segment_id(seg.idx))
    without_voice: list[str] = []
    clones = adapter_clones(str((job.options.get("tts") or {}).get("adapter")))
    if clones:
        for sp in db.scalars(select(Speaker).where(Speaker.job_id == job.id)).all():
            if sp.voice_mode == VoiceMode.VOICE:
                if sp.voice_id is None:
                    without_voice.append(sp.label.lower())
            elif not storage.ref_audio_path(job.id, sp.label).is_file():
                without_voice.append(sp.label.lower())
    return {
        "segments_missing_vi": missing_vi,
        "segments_bad_time": bad_time,
        "speakers_without_voice": sorted(without_voice),
    }


def approve_review(db: Session, job: Job, *, actor: User, note: str | None) -> ApproveResponse:
    """POST /jobs/{job_id}/approve: awaiting_review -> queued, khâu kế là tts. Khoá jobs.

    Khâu tts đã lồng tiếng sẵn trước khi duyệt (docs/adr/1007) thì được đặt lại pending: lượt này chỉ sinh lại
    câu đã sửa (câu còn khớp hash được bỏ qua, không nạp model khi không còn câu nào) rồi ghép video. Ghi
    run_params.review_approved để tts xong thì chạy tiếp mix thay vì dừng chờ duyệt.

    Kiểm theo thứ tự: queued/running (409 JOB_BUSY); trạng thái khác awaiting_review (422 INVALID_OPTIONS,
    details.field "status"); task lẻ queued/running (409 TASK_ALREADY_PENDING, details.task_ids); adapter
    options.tts.adapter available=false (422 INVALID_OPTIONS, details.field "tts.adapter"); lỗi chặn (422
    REVIEW_INCOMPLETE details {segments_missing_vi, segments_bad_time, speakers_without_voice}: câu thiếu vi,
    câu start >= end hoặc ngoài độ dài video, nhân vật clone/clone_per_line chưa có refs/SPK_n.wav, nhân vật
    voice mà voice_id null; adapter không clone thì bỏ qua kiểm giọng); hàng đợi (429 QUEUE_FULL). Câu nhiều
    âm tiết hơn vi_max_syllables chỉ sinh cảnh báo VI_TOO_LONG ("Bản dịch 14 âm tiết, vượt tối đa 11 âm tiết",
    ADR 0993);
    flags.address_mismatch không chặn. Không giữ thêm credit. note lưu vào job_events qua
    job.status(note=...). Sau commit: job.status, advance_job.
    """
    locked = lock_job(db, job.id)
    if locked is None:
        raise ApiError("JOB_NOT_FOUND")
    job = locked
    if job.status in (JobStatus.QUEUED, JobStatus.RUNNING):
        raise ApiError("JOB_BUSY", details={"status": job.status})
    if job.status != JobStatus.AWAITING_REVIEW:
        raise invalid_options("status", f"job đang ở {job.status}, không có gì để duyệt")
    task_service.ensure_no_pending_tasks(db, job.id)
    check_adapter_available("tts", str((job.options.get("tts") or {}).get("adapter")), "tts.adapter")
    blockers = _review_blockers(db, job)
    if any(blockers.values()):
        raise ApiError("REVIEW_INCOMPLETE", details=blockers)
    owner = db.get(User, job.owner_id)
    if owner is None:
        raise ApiError("JOB_NOT_FOUND")
    check_queue_capacity(db, owner)
    segments = db.scalars(select(Segment).where(Segment.job_id == job.id).order_by(Segment.idx)).all()
    speakers = db.scalars(select(Speaker).where(Speaker.job_id == job.id)).all()
    from dubcore.translate.budget import count_syllables

    warnings: list[ApiWarning] = []
    length = review.length_budget(job)
    for seg in segments:
        if seg.vi is None or not seg.vi.strip() or seg.keep_original:
            continue
        _low, high = review.syllable_budget_of(seg, length)
        count = count_syllables(seg.vi)
        if count > high:
            warnings.append(
                ApiWarning(
                    code="VI_TOO_LONG",
                    segment_id=segment_id(seg.idx),
                    message=f"Bản dịch {count} âm tiết, vượt tối đa {high} âm tiết",
                )
            )
    stages = _stage_rows(db, job.id)
    tts = stages.get(StageName.TTS)
    if tts is not None and tts.status in (StageStatus.DONE, StageStatus.SKIPPED):
        _reset_stage(tts)
    job.run_params = {**(job.run_params or {}), "review_approved": True}
    previous = job.status
    job.status = JobStatus.QUEUED.value
    job.current_stage = None
    job.cancel_requested = False
    job.progress = _progress(stages)
    _emit_status(db, job, previous, note=note)
    return ApproveResponse(
        id=job.id,
        summary=ApproveSummary(
            segments=len(segments),
            vi_edited_segments=sum(1 for seg in segments if seg.vi_edited),
            speakers=len(speakers),
            speakers_using_clone=sum(1 for sp in speakers if sp.voice_mode == VoiceMode.CLONE),
            speakers_using_clone_per_line=sum(
                1 for sp in speakers if sp.voice_mode == VoiceMode.CLONE_PER_LINE
            ),
            speakers_using_voice=sum(1 for sp in speakers if sp.voice_mode == VoiceMode.VOICE),
        ),
        warnings=warnings,
    )


def approve_address_matrix(
    db: Session, job: Job, *, actor: User, version: int
) -> AddressApproveQueued | AddressApproveRetranslate:
    """POST /jobs/{job_id}/address-matrix/approve. Khoá jobs rồi job_address_matrix.

    Kiểm: archived (409 JOB_ARCHIVED); chưa có ma trận (404 ADDRESS_MATRIX_NOT_FOUND); queued/running (409
    JOB_BUSY); failed/cancelled (422 INVALID_OPTIONS, details.field "status"); status suggesting (409
    TASK_ALREADY_PENDING); version lệch (409 VERSION_CONFLICT, details.current là ma trận hiện tại).

    - awaiting_speakers: check_queue_capacity (429); approved_version = version, approved_at; job queued, khâu
      kế translate; phát address_matrix.updated, job.status sau commit, rồi advance_job. Trả
      AddressApproveQueued.
    - awaiting_review hoặc completed: trạng thái job giữ nguyên; approved_version = version; câu
      translation.stale=true chưa sửa tay gom vào MỘT task retranslate (tasks.create_task, 503 GPU_UNAVAILABLE
      khi worker GPU offline); câu vi_edited=true không bị ghi đè, chỉ gắn address_mismatch=true và
      translation.stale=false (kept_manual_edits); không có câu stale thì tasks rỗng. Trả
      AddressApproveRetranslate.
    """
    locked = lock_job(db, job.id)
    if locked is None:
        raise ApiError("JOB_NOT_FOUND")
    job = locked
    if job.archived:
        raise ApiError("JOB_ARCHIVED")
    matrix = get_for_update(db, JobAddressMatrix, job.id)
    if matrix is None:
        raise ApiError("ADDRESS_MATRIX_NOT_FOUND")
    if job.status in (JobStatus.QUEUED, JobStatus.RUNNING):
        raise ApiError("JOB_BUSY", details={"status": job.status})
    if job.status in (JobStatus.FAILED, JobStatus.CANCELLED):
        raise invalid_options("status", f"job đang ở {job.status}")
    if matrix.status == MatrixStatus.SUGGESTING:
        details = {"task_ids": [matrix.suggest_task_id]} if matrix.suggest_task_id else {}
        raise ApiError("TASK_ALREADY_PENDING", details=details)
    if matrix.version != version:
        current = address_matrix_out(db, job, matrix)
        raise ApiError(
            "VERSION_CONFLICT", details={"current": current.model_dump(mode="json", by_alias=True)}
        )
    owner = db.get(User, job.owner_id)
    if owner is None:
        raise ApiError("JOB_NOT_FOUND")

    def _emit_matrix(stale: list[str]) -> None:
        events.address_matrix_updated(
            job.id,
            reason="approved",
            version=matrix.version,
            status=matrix.status,
            approved_version=matrix.approved_version,
            stale_segments=stale,
            matrix=address_matrix_out(db, job, matrix).model_dump(mode="json", by_alias=True),
            after_commit=db,
        )

    if job.status == JobStatus.AWAITING_SPEAKERS:
        check_queue_capacity(db, owner)
        matrix.approved_version = version
        matrix.approved_at = utcnow()
        stages = _stage_rows(db, job.id)
        previous = job.status
        job.status = JobStatus.QUEUED.value
        job.current_stage = None
        job.cancel_requested = False
        job.progress = _progress(stages)
        job.data_version = (job.data_version or 0) + 1
        _emit_matrix([])
        _emit_status(db, job, previous)
        return AddressApproveQueued(
            job_id=job.id, approved_version=version, queue_position=queue_position(db, job.id)
        )

    stale = db.scalars(
        select(Segment)
        .where(Segment.job_id == job.id, Segment.vi_stale.is_(True))
        .order_by(Segment.start_sec, Segment.idx)
    ).all()
    to_retranslate = [seg.idx for seg in stale if not seg.vi_edited]
    kept = [seg for seg in stale if seg.vi_edited]
    batches: list[RetranslateBatch] = []
    if to_retranslate:
        queued = task_service.create_task(db, job, TaskAction.RETRANSLATE, to_retranslate, {}, owner)
        batches.append(
            RetranslateBatch(
                task_id=queued.task.id,
                segments=len(to_retranslate),
                status=TaskStatus(queued.task.status),
            )
        )
    for seg in kept:
        seg.address_mismatch = True
        seg.vi_stale = False
        seg.version = (seg.version or 1) + 1
    matrix.approved_version = version
    matrix.approved_at = utcnow()
    job.data_version = (job.data_version or 0) + 1
    db.flush()
    if kept:
        outs = segments_out(db, job, [seg.idx for seg in kept])
        for seg in kept:
            events.segment_updated(
                job.id,
                segment_id=segment_id(seg.idx),
                fields=["flags", "translation"],
                segment=outs[seg.idx].model_dump(mode="json", by_alias=True),
                after_commit=db,
            )
    _emit_matrix([segment_id(idx) for idx in to_retranslate])
    return AddressApproveRetranslate(
        job_id=job.id,
        status=JobStatus(job.status),  # type: ignore[arg-type]
        approved_version=version,
        tasks=batches,
        kept_manual_edits=len(kept),
    )


# =====================================================================================================
# Khởi động worker
# =====================================================================================================
def _requeue_waiting_stages(db: Session, queue: StageQueue) -> list[str]:
    """Khâu hiện tại của job running còn pending trong hàng `queue` lúc worker của hàng đó khởi động: task
    Celery có thể đã mất (gửi lỗi sau commit, Redis mất dữ liệu) và job sẽ giữ pipeline mãi. Đẩy lại với
    attempt + 1 (task cũ nếu còn trong hàng bị runner bỏ qua vì lệch attempt); khâu GPU chờ chạy theo lô
    (GPU_MODE=batch) giữ nguyên; job đã xin huỷ thì huỷ luôn vì không có gì đang chạy (docs/adr/0829)."""
    waiting = db.scalars(
        select(Job.id)
        .join(JobStage, (JobStage.job_id == Job.id) & (JobStage.stage == Job.current_stage))
        .where(
            Job.status == JobStatus.RUNNING.value,
            JobStage.status == StageStatus.PENDING.value,
            JobStage.queue == queue.value,
        )
        .order_by(Job.created_at, Job.id)
    ).all()
    batch = get_settings().GPU_MODE == "batch" and queue == StageQueue.GPU
    handled: list[str] = []
    for job_id in waiting:
        job = lock_job(db, job_id)
        if job is None or job.status != JobStatus.RUNNING or not job.current_stage:
            continue
        stages = _stage_rows(db, job_id)
        row = stages.get(StageName(job.current_stage))
        if row is None or row.status != StageStatus.PENDING or row.queue != queue.value:
            continue
        if job.cancel_requested:
            handled.append(job_id)
            _finalize_cancel(db, job, stages)
            continue
        if batch:
            continue
        handled.append(job_id)
        logger.warning("reconcile: đẩy lại khâu %s/%s còn pending", job_id, row.stage)
        _push_stage(db, job, row)
    return handled


def reconcile(db: Session, *, worker_kind: WorkerKind) -> list[str]:
    """Chạy lúc worker khởi động (không dùng Celery beat), không commit.

    Khâu hiện tại còn pending của job running trong hàng của worker này: đẩy lại (attempt + 1, docs/adr/0829).
    Khâu running thuộc hàng của worker này mà heartbeat_at (hoặc started_at khi chưa có heartbeat) cũ hơn
    WORKER_HEARTBEAT_TIMEOUT_SEC: lần đầu đưa về pending, attempt + 1 và đẩy lại (đếm vào
    job_stages.metrics.worker_lost); lần thứ hai thì khâu failed WORKER_LOST và job failed (settle_for_job,
    phát sự kiện). Job đã có cancel_requested thì chuyển cancelled. Task lẻ running của worker GPU mất: failed
    WORKER_LOST (address_suggest mất thì ma trận về ready khi đã có gợi ý cũ, docs/adr/0828). Sau cùng gọi
    dispatch_next. Trả danh sách job_id đã xử lý."""
    from datetime import timedelta

    settings = get_settings()
    _dispatch_lock(db)
    cutoff = utcnow() - timedelta(seconds=settings.WORKER_HEARTBEAT_TIMEOUT_SEC)
    queue = StageQueue.GPU if worker_kind == "gpu" else StageQueue.CPU
    handled: list[str] = _requeue_waiting_stages(db, queue)
    candidates = db.execute(
        select(JobStage.job_id, JobStage.stage).where(
            JobStage.status == StageStatus.RUNNING.value,
            JobStage.queue == queue.value,
            func.coalesce(JobStage.heartbeat_at, JobStage.started_at) < cutoff,
        )
    ).all()
    for job_id, stage_name in candidates:
        job = lock_job(db, job_id)
        if job is None:
            continue
        stages = _stage_rows(db, job_id)
        row = stages.get(StageName(stage_name))
        if row is None or row.status != StageStatus.RUNNING:
            continue
        handled.append(job_id)
        if job.cancel_requested:
            _finalize_cancel(db, job, stages)
            continue
        lost = int((row.metrics or {}).get(WORKER_LOST_KEY, 0))
        if lost >= 1 or job.status != JobStatus.RUNNING:
            error = stage_error_payload("WORKER_LOST", details={"stage": row.stage, "attempt": row.attempt})
            if job.status == JobStatus.RUNNING:
                _fail(db, job, stages, row, error)
            else:
                row.status = StageStatus.FAILED.value
                row.error = error
            continue
        row.metrics = {**(row.metrics or {}), WORKER_LOST_KEY: lost + 1}
        row.status = StageStatus.PENDING.value
        row.progress = 0.0
        row.started_at = None
        row.heartbeat_at = None
        row.worker_id = None
        job.progress = _progress(stages)
        _push_stage(db, job, row)
    if worker_kind == "gpu":
        lost_tasks = db.scalars(
            select(Task).where(Task.status == TaskStatus.RUNNING.value).with_for_update(skip_locked=True)
        ).all()
        for task in lost_tasks:
            task.status = TaskStatus.FAILED.value
            task.error = stage_error_payload("WORKER_LOST")
            task.finished_at = utcnow()
            if task.job_id:
                events.task_updated(
                    task.job_id,
                    task_id=task.id,
                    action=task.action,
                    status=task.status,
                    segment_id=segment_id(task.segment_idx) if task.segment_idx is not None else None,
                    error=task.error,
                    after_commit=db,
                )
                owner_job = db.get(Job, task.job_id) if task.action == TaskAction.ADDRESS_SUGGEST else None
                if owner_job is not None:
                    _restore_matrix_after_failed_suggest(db, owner_job, task)
    dispatch_next(db)
    return handled
