"""Router jobs: Job.

Endpoint: POST /jobs, GET /jobs, GET /jobs/{job_id}, POST /jobs/{job_id}/cancel, POST /jobs/{job_id}/rerun,
POST /jobs/{job_id}/approve, DELETE /jobs/{job_id}, GET /jobs/{job_id}/export, GET /jobs/{job_id}/metrics
(CurrentUser, OwnedJob); POST /jobs/import (AdminUser). GET /jobs/{job_id}/events nằm ở router events.

POST /jobs và POST /jobs/import nhận `Request` thay vì UploadFile: hợp đồng yêu cầu kiểm QUEUE_FULL và
DISK_FULL TRƯỚC khi đọc body (FastAPI đọc hết form trước khi gọi handler nếu khai báo File/Form), và trả 413
ngay khi luồng upload vượt 500 MB. Schema multipart vì thế khai báo bằng openapi_extra (JOB_CREATE_MULTIPART).
Body của rerun đọc bằng dependency để lỗi trong options là 422 INVALID_OPTIONS, lỗi khác là 400
(docs/adr/0826).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Annotated, Any

import anyio
from fastapi import APIRouter, Body, Depends, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import delete, func, or_, select

from app.auth.deps import AdminUser, CurrentUser, OwnedJob
from app.core import events, orchestrator, storage
from app.core import jobfile_sync as sync
from app.core import tasks as task_service
from app.core.enums import BillingKind, InputExt, JobStatus, StageName
from app.core.job_options import (
    deep_merge,
    default_options,
    input_dump,
    merge_options,
    parse_options_json,
    parse_options_value,
    validate_adapters,
)
from app.core.job_views import job_detail, job_list_items, output_base_name, status_counts
from app.core.media import content_disposition
from app.core.pagination import PageParams, default_page, paginate
from app.core.redis import get_redis
from app.core.uploads import FileField, parse_multipart
from app.credits import service as credit_service
from app.db.models import Job, JobStage, Output, User
from app.db.models import JobMetrics as JobMetricsRow
from app.db.session import DbSession, SessionLocal, get_for_update, unique_id
from app.errors import ApiError, validation_error
from app.ids import SYSTEM_USER_ID
from app.schemas.common import error_responses
from app.schemas.jobs import (
    JOB_CREATE_MULTIPART,
    JOB_IMPORT_MULTIPART,
    AddressMetrics,
    ApproveRequest,
    ApproveResponse,
    CancelResponse,
    DurationMetrics,
    JobDetail,
    JobFileDocument,
    JobListResponse,
    JobMetrics,
    JobSort,
    JobStatusCounts,
    LoudnessMetrics,
    MeanMetric,
    RerunRequest,
    RerunResponse,
    SpeakerSimilarityMetrics,
    SpeedMetrics,
    StageTimes,
    inline_json_schema,
)
from app.settings import get_settings

logger = logging.getLogger(__name__)

router = APIRouter(tags=["jobs"])

_LOCATION_HEADER = {
    "Location": {"description": "/api/v1/jobs/{job_id} của job vừa tạo", "schema": {"type": "string"}}
}
_VIDEO_EXTS = frozenset(ext.value for ext in InputExt)
_TEXT_FIELD_MAX = 256 * 1024
_FORM_OVERHEAD = 2 * 1024 * 1024
_TIME_TOLERANCE = 0.05


def job_status_filter(
    status_param: Annotated[
        str | None,
        Query(
            alias="status",
            description=(
                "Lọc theo trạng thái, nhiều giá trị ngăn bằng dấu phẩy "
                "(queued, running, awaiting_speakers, awaiting_review, completed, failed, cancelled)"
            ),
            examples=["awaiting_speakers,completed"],
        ),
    ] = None,
) -> list[JobStatus]:
    """?status=a,b -> [JobStatus]; giá trị lạ thì 400 VALIDATION_ERROR (field status)."""
    if status_param is None or not status_param.strip():
        return []
    result: list[JobStatus] = []
    for raw in status_param.split(","):
        value = raw.strip()
        if not value:
            continue
        try:
            item = JobStatus(value)
        except ValueError:
            raise validation_error(
                [
                    (
                        "status",
                        f"giá trị không hợp lệ: {value!r}, chỉ nhận {', '.join(s.value for s in JobStatus)}",
                    )
                ]
            ) from None
        if item not in result:
            result.append(item)
    return result


# =====================================================================================================
# Tải lên: dùng chung cho POST /jobs và POST /jobs/import
# =====================================================================================================
@dataclass(frozen=True, slots=True)
class ProbedMedia:
    duration: float
    has_video: bool
    info: dict[str, Any]


def probe_upload(path: Path) -> ProbedMedia:
    """ffprobe file vừa nhận: không đọc được thì 422 MEDIA_PROBE_FAILED (reason unreadable), không có luồng
    audio thì reason no_audio_stream, dài hơn MAX_MEDIA_DURATION_SEC thì 422 MEDIA_TOO_LONG."""
    from dubcore.audio.probe import probe_media
    from dubcore.core.interfaces import AdapterError

    settings = get_settings()
    try:
        media = probe_media(path, timeout=max(settings.FFMPEG_TIMEOUT_SEC, 60.0))
    except AdapterError:
        raise ApiError("MEDIA_PROBE_FAILED", details={"reason": "unreadable"}) from None
    if not media.has_audio and not media.has_video:
        raise ApiError("MEDIA_PROBE_FAILED", details={"reason": "unreadable"})
    if not media.has_audio:
        raise ApiError("MEDIA_PROBE_FAILED", details={"reason": "no_audio_stream"})
    if media.duration <= 0:
        raise ApiError("MEDIA_PROBE_FAILED", details={"reason": "unreadable"})
    if media.duration > settings.MAX_MEDIA_DURATION_SEC:
        raise ApiError(
            "MEDIA_TOO_LONG",
            details={"duration": round(media.duration, 2), "max_duration": settings.MAX_MEDIA_DURATION_SEC},
        )
    return ProbedMedia(duration=round(media.duration, 3), has_video=media.has_video, info=asdict(media))


def _reserve_job(user_id: str) -> str:
    """Trước khi đọc body: kiểm hàng đợi (429) và chỗ trống ổ /data (507), rồi cấp job_id và thư mục job."""
    with SessionLocal() as db:
        owner = db.get(User, user_id)
        if owner is None:
            raise ApiError("UNAUTHORIZED")
        orchestrator.check_queue_capacity(db, owner)
        storage.require_free_disk()
        while True:
            job_id = unique_id(db, Job)
            if not storage.job_dir(job_id).exists():
                break
        db.rollback()
    storage.ensure_job_dirs(job_id)
    return job_id


def _parse_expected(raw: str | None) -> int | None:
    if raw is None or not raw.strip():
        return None
    value = raw.strip()
    if not value.isdigit():
        raise validation_error([("expected_credits", "phải là số nguyên không âm")])
    return int(value)


def _title_from(filename: str) -> str:
    stem = Path(filename).stem.strip() if filename else ""
    return (stem or "video")[:200]


def _video_field(job_id: str) -> FileField:
    settings = get_settings()
    return FileField(
        max_bytes=settings.max_upload_bytes,
        dest=lambda ext: storage.input_source_path(job_id, ext),
        allowed_exts=_VIDEO_EXTS,
        too_large_details={"max_mb": settings.MAX_UPLOAD_MB},
    )


async def _discard_job_dir(job_id: str) -> None:
    """Xoá thư mục của job chưa tạo xong (lỗi, client ngắt giữa chừng). Chạy trong vùng không bị huỷ để
    request bị huỷ vẫn dọn hết file đã nhận."""
    with anyio.CancelScope(shield=True):
        await run_in_threadpool(storage.remove_job_dir, job_id)


def _finish_creation(job_id: str) -> JobDetail:
    """Sau commit: advance_job (lỗi chỉ ghi log, job đã tạo), rồi đọc lại chi tiết job."""
    with SessionLocal() as db:
        try:
            orchestrator.advance_job(db, job_id)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("advance_job lỗi sau khi tạo job %s", job_id)
        job = db.get(Job, job_id)
        if job is None:
            raise ApiError("JOB_NOT_FOUND")
        return job_detail(db, job, queue_position=orchestrator.queue_position(db, job_id))


def _create_job_tx(
    *,
    job_id: str,
    user_id: str,
    filename: str,
    ext: str,
    size: int,
    probed: ProbedMedia,
    options: dict[str, Any],
    expected: int | None,
) -> None:
    """Một transaction: kiểm lại hàng đợi, báo giá (409 PRICE_CHANGED), tạo job, giữ credit (402), ghi
    job.json ban đầu, phát job.status sau commit."""
    with SessionLocal() as db:
        owner = db.get(User, user_id)
        if owner is None:
            raise ApiError("UNAUTHORIZED")
        orchestrator.check_queue_capacity(db, owner)
        exempt = owner.id == SYSTEM_USER_ID
        quote: credit_service.Quote | None = None
        if not exempt:
            tts = options["tts"]
            quote = credit_service.quote(
                db,
                None,
                None,
                credit_service.voice_key(str(tts["adapter"]), int(tts["duration_mode"])),
                duration=probed.duration,
            )
            if expected is not None and quote.credits > expected:
                raise ApiError("PRICE_CHANGED", details={"expected": expected, "actual": quote.credits})
        job = orchestrator.create_job_record(
            db,
            job_id=job_id,
            owner=owner,
            title=_title_from(filename),
            input_filename=filename or f"video.{ext}",
            input_ext=ext,
            size_bytes=size,
            duration=probed.duration,
            has_video=probed.has_video,
            media_info={"probe": probed.info},
            options=options,
            billing_kind=BillingKind.EXEMPT if exempt else BillingKind(quote.kind if quote else "dub"),
        )
        if quote is not None and quote.credits > 0:
            orchestrator.hold_with_pack(db, user_id=owner.id, job=job, quote=quote)
        sync.export_job_json(db, job_id, None, force=True)
        orchestrator.emit_job_status(db, job, None)
        db.commit()


@router.post(
    "/jobs",
    status_code=status.HTTP_201_CREATED,
    response_model=JobDetail,
    summary="Tạo job lồng tiếng từ video tải lên",
    openapi_extra={"requestBody": JOB_CREATE_MULTIPART},
    responses={
        201: {"description": "Đã tạo job", "headers": _LOCATION_HEADER},
        **error_responses(400, 401, 402, 409, 413, 415, 422, 429, 507),
    },
)
async def create_job(request: Request, user: CurrentUser, response: Response) -> JobDetail:
    """multipart/form-data: file (bắt buộc), expected_credits, options (chuỗi JSON theo JobOptionsInput).

    Trước khi đọc body: kiểm hàng đợi (429 QUEUE_FULL, details.scope system hoặc user, details.limit) và chỗ
    trống ổ /data (507 DISK_FULL). Rồi ghi file vào /data/jobs/{job_id}/input/source.{ext}.part, đổi tên khi
    nhận xong (quá 2048 MB: 413 FILE_TOO_LARGE; đuôi ngoài mp4, mkv, mov, webm: 415 UNSUPPORTED_MEDIA_TYPE;
    thiếu file hoặc options không phải JSON: 400 VALIDATION_ERROR; options sai: 422 INVALID_OPTIONS), chạy
    ffprobe (422 MEDIA_TOO_LONG quá 1800 giây, 422 MEDIA_PROBE_FAILED với details.reason no_audio_stream hoặc
    unreadable). Trong một transaction: kiểm lại hàng đợi, quote giá (lớn hơn expected_credits: 409
    PRICE_CHANGED details {expected, actual}), khoá users và giữ tạm credit (thiếu: 402 INSUFFICIENT_CREDITS
    details {required, balance, shortfall, suggested_pack_id}), tạo job queued cùng 7 khâu pending, ghi
    job.json ban đầu; sau commit phát job.status, credit.updated và gọi advance_job. Lỗi thì xoá thư mục job,
    không giữ credit. 201 kèm header Location: /api/v1/jobs/{job_id}.
    """
    settings = get_settings()
    user_id = user.id
    job_id = await run_in_threadpool(_reserve_job, user_id)
    try:
        form = await parse_multipart(
            request,
            files={"file": _video_field(job_id)},
            texts={"options": _TEXT_FIELD_MAX, "expected_credits": 64},
            max_total_bytes=settings.max_upload_bytes + _FORM_OVERHEAD,
        )
        received = form.files.get("file")
        if received is None or received.path is None:
            raise validation_error([("file", "bắt buộc phải có file video")])
        options_input = parse_options_json(form.texts.get("options"))
        expected = _parse_expected(form.texts.get("expected_credits"))
        options = merge_options(default_options(), options_input)
        await run_in_threadpool(validate_adapters, options, explicit=input_dump(options_input))
        probed = await run_in_threadpool(probe_upload, received.path)
        await run_in_threadpool(
            lambda: _create_job_tx(
                job_id=job_id,
                user_id=user_id,
                filename=received.filename,
                ext=received.ext,
                size=received.size,
                probed=probed,
                options=options,
                expected=expected,
            )
        )
    except BaseException:
        await _discard_job_dir(job_id)
        raise
    detail = await run_in_threadpool(_finish_creation, job_id)
    response.headers["Location"] = f"/api/v1/jobs/{job_id}"
    return detail


@router.get(
    "/jobs",
    response_model=JobListResponse,
    summary="Liệt kê job của người gọi: phân trang, lọc trạng thái, tìm theo tên, sắp xếp",
    responses=error_responses(400, 401),
)
def list_jobs(
    user: CurrentUser,
    db: DbSession,
    paging: Annotated[PageParams, Depends(default_page)],
    statuses: Annotated[list[JobStatus], Depends(job_status_filter)],
    q: Annotated[
        str | None,
        Query(max_length=200, description="Tìm không phân biệt hoa thường trong title và tên file gốc"),
    ] = None,
    sort: Annotated[
        JobSort,
        Query(description="newest (mặc định), oldest, title (A đến Z), longest (video dài nhất trước)"),
    ] = "newest",
) -> JobListResponse:
    """Chỉ job của người gọi (kể cả job mẫu khi người gọi là chủ). status_counts đếm mọi job của người gọi
    theo trạng thái, không phụ thuộc status, q và page. Mục là bản rút gọn: không có stages và options,
    error_code là jobs.error.code khi failed, có billing của lượt hiện tại và credits_spent."""
    stmt = select(Job).where(Job.owner_id == user.id)
    if statuses:
        stmt = stmt.where(Job.status.in_([item.value for item in statuses]))
    if q is not None and q.strip():
        escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        stmt = stmt.where(
            or_(Job.title.ilike(pattern, escape="\\"), Job.input_filename.ilike(pattern, escape="\\"))
        )
    if sort == "oldest":
        stmt = stmt.order_by(Job.created_at.asc(), Job.id.asc())
    elif sort == "title":
        stmt = stmt.order_by(func.lower(Job.title).asc(), Job.created_at.desc(), Job.id.desc())
    elif sort == "longest":
        stmt = stmt.order_by(Job.duration.desc().nulls_last(), Job.created_at.desc(), Job.id.desc())
    else:
        stmt = stmt.order_by(Job.created_at.desc(), Job.id.desc())
    jobs, total = paginate(db, stmt, paging)
    positions = orchestrator.queue_positions(db, [job.id for job in jobs])
    return JobListResponse(
        items=job_list_items(db, jobs, positions),
        page=paging.page,
        page_size=paging.page_size,
        total=total,
        status_counts=JobStatusCounts(**status_counts(db, user.id)),
    )


# =====================================================================================================
# Import
# =====================================================================================================
def _check_segments_within(document: Mapping[str, Any], duration: float) -> None:
    """Câu trong job_json phải nằm trong độ dài video thật (400 VALIDATION_ERROR với details.fields)."""
    issues: list[tuple[str, str]] = []
    for position, seg in enumerate(document.get("segments") or []):
        if isinstance(seg, Mapping) and float(seg.get("end", 0)) > duration + _TIME_TOLERANCE:
            issues.append((f"segments[{position}].end", f"end={seg.get('end')} vượt độ dài video {duration}"))
    if issues:
        raise validation_error(issues[:50])


def _import_job_tx(
    *,
    job_id: str,
    filename: str,
    ext: str,
    size: int,
    probed: ProbedMedia,
    options: dict[str, Any],
    document: dict[str, Any],
) -> None:
    asr_skipped, translate_skipped = sync.document_skips(document)
    skipped = [
        stage
        for stage, flag in ((StageName.ASR, asr_skipped), (StageName.TRANSLATE, translate_skipped))
        if flag
    ]
    with SessionLocal() as db:
        owner = db.get(User, SYSTEM_USER_ID)
        if owner is None:
            raise ApiError("UNAUTHORIZED")
        orchestrator.check_queue_capacity(db, owner)
        job = orchestrator.create_job_record(
            db,
            job_id=job_id,
            owner=owner,
            title=_title_from(filename),
            input_filename=filename or f"video.{ext}",
            input_ext=ext,
            size_bytes=size,
            duration=probed.duration,
            has_video=probed.has_video,
            media_info={"probe": probed.info},
            options=options,
            billing_kind=BillingKind.EXEMPT,
            skipped_stages=skipped,
        )
        sync.seed_job_from_document(db, job, document)
        sync.export_job_json(db, job_id, None, force=True)
        orchestrator.emit_job_status(db, job, None)
        db.commit()


@router.post(
    "/jobs/import",
    status_code=status.HTTP_201_CREATED,
    response_model=JobDetail,
    summary="Tạo job mới từ video và một job.json có sẵn (chỉ quản trị viên hoặc X-API-Key)",
    openapi_extra={"requestBody": JOB_IMPORT_MULTIPART},
    responses={
        201: {"description": "Đã tạo job", "headers": _LOCATION_HEADER},
        **error_responses(400, 401, 403, 413, 415, 422, 429, 507),
    },
)
async def import_job(request: Request, admin: AdminUser, response: Response) -> JobDetail:
    """multipart/form-data: file, job_json (tối đa 5 MB, sai job.schema.json thì 400 VALIDATION_ERROR với
    details.fields như segments[3].start), options (gộp đè lên options trong file).

    Job thuộc tài khoản hệ thống usr_00000001, billing_kind exempt, không ghi sổ credit. extract và separate
    luôn chạy lại; asr skipped khi mọi câu có text, translate skipped khi mọi câu có vi; diarize chỉ cắt lại
    refs theo speaker có sẵn; tts cũ trong file bị bỏ qua. translate skipped thì job bỏ qua awaiting_speakers
    và ma trận xưng hô, đi thẳng tới awaiting_review. Kiểm hàng đợi và đĩa như POST /jobs.
    """
    settings = get_settings()
    job_id = await run_in_threadpool(_reserve_job, SYSTEM_USER_ID)
    try:
        form = await parse_multipart(
            request,
            files={
                "file": _video_field(job_id),
                "job_json": FileField(
                    max_bytes=settings.job_json_max_bytes,
                    too_large_details={"max_mb": settings.JOB_JSON_MAX_MB},
                ),
            },
            texts={"options": _TEXT_FIELD_MAX},
            max_total_bytes=settings.max_upload_bytes + settings.job_json_max_bytes + _FORM_OVERHEAD,
        )
        received = form.files.get("file")
        if received is None or received.path is None:
            raise validation_error([("file", "bắt buộc phải có file video")])
        raw_document = form.files.get("job_json")
        if raw_document is None or raw_document.data is None:
            raise validation_error([("job_json", "bắt buộc phải có file job.json")])
        document = await run_in_threadpool(sync.parse_import_document, raw_document.data)
        file_options = parse_options_value(document.get("options"))
        form_options = parse_options_json(form.texts.get("options"))
        explicit = deep_merge(input_dump(file_options), input_dump(form_options))
        options = merge_options(default_options(), explicit)
        await run_in_threadpool(validate_adapters, options, explicit=explicit)
        probed = await run_in_threadpool(probe_upload, received.path)
        _check_segments_within(document, probed.duration)
        await run_in_threadpool(
            lambda: _import_job_tx(
                job_id=job_id,
                filename=received.filename,
                ext=received.ext,
                size=received.size,
                probed=probed,
                options=options,
                document=document,
            )
        )
    except BaseException:
        await _discard_job_dir(job_id)
        raise
    detail = await run_in_threadpool(_finish_creation, job_id)
    response.headers["Location"] = f"/api/v1/jobs/{job_id}"
    return detail


# =====================================================================================================
# Một job
# =====================================================================================================
@router.get(
    "/jobs/{job_id}",
    response_model=JobDetail,
    summary="Chi tiết job: trạng thái, tiến độ tổng, tuỳ chọn và 7 khâu",
    responses=error_responses(401, 404),
)
def get_job(job: OwnedJob, db: DbSession) -> JobDetail:
    """stages luôn đủ 7 phần tử theo thứ tự khâu; elapsed_sec của khâu đang chạy là thời gian đã chạy tới lúc
    đọc. Job của người khác (kể cả job mẫu): 404 JOB_NOT_FOUND."""
    return job_detail(db, job, queue_position=orchestrator.queue_position(db, job.id))


@router.post(
    "/jobs/{job_id}/cancel",
    response_model=CancelResponse,
    summary="Huỷ job đang chờ, đang chạy, chờ thông tin nhân vật hoặc chờ duyệt phụ đề",
    responses={
        202: {
            "model": CancelResponse,
            "description": "Job đang running: đã ghi cancel_requested, khâu dừng trong tối đa 5 giây",
        },
        **error_responses(401, 404, 409),
    },
)
def cancel_job(job: OwnedJob, db: DbSession, response: Response, user: CurrentUser) -> CancelResponse:
    """200: job queued, awaiting_speakers hoặc awaiting_review được huỷ ngay, gỡ khỏi hàng đợi, hoàn khoản giữ
    (body có billing). 202: job running, ghi cancel_requested (gọi lại vẫn 202). Job completed, failed hoặc
    cancelled: 409 JOB_NOT_CANCELLABLE. Huỷ cũng gỡ các task lẻ còn queued của job
    (orchestrator.request_cancel).
    """
    body, code = orchestrator.request_cancel(db, job, actor=user)
    db.commit()
    response.status_code = code
    return body


def _validation_fields(exc: ValidationError) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for item in exc.errors():
        loc = [str(part) for part in item.get("loc", ()) if not isinstance(part, int)]
        out.append((".".join(loc) or "body", str(item.get("msg"))))
    return out


async def rerun_body(request: Request) -> RerunRequest:
    """Đọc body JSON của rerun: không phải JSON hoặc sai trường gốc (from_stage...) là 400 VALIDATION_ERROR;
    sai trong options là 422 INVALID_OPTIONS với details.field (Hợp đồng: “options sai schema”). Body rỗng là
    mặc định."""
    raw = await request.body()
    if not raw.strip():
        return RerunRequest()
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise validation_error([("body", "không phải JSON hợp lệ")]) from None
    if not isinstance(value, dict):
        raise validation_error([("body", "phải là một object JSON")])
    options_value = value.pop("options", None)
    try:
        base = RerunRequest.model_validate(value)
    except ValidationError as exc:
        raise validation_error(_validation_fields(exc)) from None
    options = parse_options_value(options_value) if options_value is not None else base.options
    return base.model_copy(update={"options": options})


@router.post(
    "/jobs/{job_id}/rerun",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=RerunResponse,
    summary="Chạy lại job từ khâu lỗi, hoặc lồng lại và tạo lại video từ khâu tts",
    openapi_extra={
        "requestBody": {
            "required": False,
            "content": {"application/json": {"schema": inline_json_schema(RerunRequest)}},
        }
    },
    responses=error_responses(400, 401, 402, 404, 409, 422, 429),
)
def rerun_job(
    job: OwnedJob,
    db: DbSession,
    user: CurrentUser,
    body: Annotated[RerunRequest, Depends(rerun_body)],
) -> RerunResponse:
    """Lỗi: 409 JOB_BUSY (queued hoặc running), TASK_ALREADY_PENDING (details.task_ids), JOB_ARCHIVED,
    PRICE_CHANGED, ADDRESS_MATRIX_NOT_APPROVED (from_stage translate khi ma trận chưa duyệt); 402
    INSUFFICIENT_CREDITS; 422 INVALID_OPTIONS (details.field); 429 QUEUE_FULL. Xem orchestrator.rerun."""
    result = orchestrator.rerun(
        db,
        job,
        actor=user,
        from_stage=body.from_stage,
        only_stale=body.only_stale,
        keep_manual_edits=body.keep_manual_edits,
        expected_credits=body.expected_credits,
        options=body.options,
    )
    db.commit()
    _advance_after_commit(db, job.id)
    return result


def _advance_after_commit(db: Any, job_id: str) -> None:
    try:
        orchestrator.advance_job(db, job_id)
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("advance_job lỗi cho job %s", job_id)


@router.post(
    "/jobs/{job_id}/approve",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ApproveResponse,
    summary="Xác nhận đã duyệt phụ đề, bản dịch và giọng; job chạy tiếp tts rồi mix",
    responses=error_responses(400, 401, 404, 409, 422, 429),
)
def approve_job(
    job: OwnedJob,
    db: DbSession,
    user: CurrentUser,
    body: Annotated[ApproveRequest | None, Body()] = None,
) -> ApproveResponse:
    """Body tuỳ chọn (web gửi rỗng). Lỗi: 409 JOB_BUSY, TASK_ALREADY_PENDING; 422 INVALID_OPTIONS (job không ở
    awaiting_review, details.field "status"; adapter TTS available=false, details.field "tts.adapter"); 422
    REVIEW_INCOMPLETE details {segments_missing_vi, segments_bad_time, speakers_without_voice}; 429
    QUEUE_FULL. Câu quá dài chỉ sinh cảnh báo VI_TOO_LONG. Không giữ thêm credit. Xem
    orchestrator.approve_review."""
    result = orchestrator.approve_review(db, job, actor=user, note=body.note if body else None)
    db.commit()
    _advance_after_commit(db, job.id)
    return result


@router.delete(
    "/jobs/{job_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Xoá job cùng toàn bộ dữ liệu và thư mục file",
    responses=error_responses(401, 404, 409),
)
def delete_job(job: OwnedJob, db: DbSession) -> Response:
    """409 SAMPLE_JOB_PROTECTED (job mẫu, kể cả với chủ; kiểm trước vì không bao giờ xoá được), JOB_BUSY
    (queued hoặc running), TASK_ALREADY_PENDING (details.task_ids). Khoản giữ còn mở (awaiting_speakers,
    awaiting_review) được hoàn trong cùng transaction (settled_reason deleted). Xoá dòng jobs (CASCADE) và
    /data/jobs/{job_id}/ sau commit; không đụng MOS và /data/voices/."""
    locked = get_for_update(db, Job, job.id, key_update=True)
    if locked is None:
        raise ApiError("JOB_NOT_FOUND")
    if locked.is_sample:
        raise ApiError("SAMPLE_JOB_PROTECTED")
    if locked.status in (JobStatus.QUEUED, JobStatus.RUNNING):
        raise ApiError("JOB_BUSY", details={"status": locked.status})
    task_service.ensure_no_pending_tasks(db, locked.id)
    credit_service.settle_for_job(db, locked, "deleted")
    job_id = locked.id
    db.execute(delete(Job).where(Job.id == job_id))
    db.commit()
    storage.remove_job_dir(job_id)
    try:
        get_redis().expire(events.stream_key(job_id), 3600)
    except Exception:
        logger.warning("Không đặt hạn cho luồng sự kiện của job đã xoá %s", job_id, exc_info=True)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/jobs/{job_id}/export",
    response_model=JobFileDocument,
    summary="Tải file JSON chung (job.json) của job",
    responses={
        200: {
            "description": 'job.json; Content-Disposition: attachment; filename="<title>.json"',
            "headers": {"Content-Disposition": {"schema": {"type": "string"}}},
        },
        **error_responses(401, 404),
    },
)
def export_job(job: OwnedJob, db: DbSession) -> Response:
    """Dựng job.json từ CSDL lúc gọi (jobfile_sync.build_job_document) nên luôn có chỉnh sửa mới nhất; không
    xuất version, timing_edited, flags, tts.status. Khâu chưa chạy thì trường tương ứng là null."""
    document = sync.build_job_document(db, job, for_export=True)
    return JSONResponse(
        content=document,
        headers={"Content-Disposition": content_disposition(f"{output_base_name(job)}.json", "attachment")},
    )


def _group(model: Any, value: Any) -> Any:
    if not isinstance(value, Mapping):
        return None
    data = {name: value.get(name) for name in model.model_fields}
    if model is SpeakerSimilarityMetrics:
        data["by_speaker"] = dict(value.get("by_speaker") or {})
    return model.model_validate(data)


@router.get(
    "/jobs/{job_id}/metrics",
    response_model=JobMetrics,
    summary="Chỉ số tự động của một lượt chạy: thời gian khâu, sai lệch thời lượng, độ to, UTMOS, CER",
    responses=error_responses(400, 401, 404),
)
def job_metrics(
    job: OwnedJob,
    db: DbSession,
    run_no: Annotated[int | None, Query(ge=1, description="Lượt cần xem, mặc định lượt mới nhất")] = None,
) -> JobMetrics:
    """Đọc job_metrics (job_id, run_no). Nhóm chưa có dữ liệu trả null. run_no không có lượt nào (lớn hơn
    run_no của job): 404 OUTPUT_NOT_FOUND (docs/adr/0622)."""
    run = run_no or job.run_no
    if run > job.run_no:
        raise ApiError("OUTPUT_NOT_FOUND", details={"run_no": run})
    row = db.get(JobMetricsRow, (job.id, run))
    tts_options = job.options.get("tts") or {}
    data: Mapping[str, Any] = row.data if row is not None else {}
    if row is not None:
        adapter = row.tts_adapter
    elif run == job.run_no:
        adapter = str(tts_options.get("adapter"))
    else:
        adapter = db.scalar(
            select(Output.tts_adapter).where(Output.job_id == job.id, Output.run_no == run).limit(1)
        ) or str(tts_options.get("adapter"))
    mode = data.get("duration_mode") or (tts_options.get("duration_mode") if run == job.run_no else None)
    system = data.get("system") or (f"{adapter}_m{mode}" if mode else adapter)
    stage_data = data.get("stages") if isinstance(data.get("stages"), Mapping) else None
    if stage_data is None and run == job.run_no:
        stage_rows = db.execute(
            select(JobStage.stage, JobStage.elapsed_sec).where(JobStage.job_id == job.id)
        ).all()
        stage_data = {str(stage): elapsed for stage, elapsed in stage_rows}
    stages = StageTimes.model_validate({name.value: (stage_data or {}).get(name.value) for name in StageName})
    return JobMetrics(
        job_id=job.id,
        run_no=run,
        tts_adapter=adapter,
        system=str(system),
        segments=data.get("segments") if isinstance(data.get("segments"), int) else None,
        stages=stages,
        duration=_group(DurationMetrics, data.get("duration")),
        speed=_group(SpeedMetrics, data.get("speed")),
        loudness=_group(LoudnessMetrics, data.get("loudness")),
        utmos=_group(MeanMetric, data.get("utmos")),
        speaker_similarity=_group(SpeakerSimilarityMetrics, data.get("speaker_similarity")),
        cer_vi=_group(MeanMetric, data.get("cer_vi")),
        address=_group(AddressMetrics, data.get("address")),
        computed_at=row.computed_at if row is not None else None,
    )
