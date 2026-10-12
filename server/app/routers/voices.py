"""Router voices: Giọng đọc (Hợp đồng API, Giọng đọc).

Endpoint: POST /voices, GET /voices, PATCH /voices/{voice_id}, GET /voices/{voice_id}/audio,
DELETE /voices/{voice_id} (CurrentUser; OwnedVoice để đọc, WritableVoice để sửa hoặc xoá).

Giọng có sẵn (owner_id NULL) do script nạp bằng X-API-Key (tài khoản hệ thống), mọi tài khoản thấy và chỉ đọc
(403 FORBIDDEN khi sửa xoá). Giọng tự thêm chỉ chủ của nó thấy; của người khác luôn 404 VOICE_NOT_FOUND.
Tạo giọng không tốn credit.
"""

from __future__ import annotations

import logging
import secrets
import shutil
from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from sqlalchemy import func, or_, select

from app.auth.deps import CurrentUser, OwnedVoice, WritableVoice
from app.core import events, review, storage
from app.core.enums import VoiceSourceType
from app.core.media import MIME_WAV, media_file_response
from app.core.pagination import PageParams, page_params, paginate
from app.core.query import BlankAsNone, blank_as
from app.db.models import Job, Speaker, Voice
from app.db.session import DbSession, run_after_commit, unique_id
from app.errors import ApiError, validation_error
from app.ids import SYSTEM_USER_ID, speaker_id
from app.schemas.common import error_responses
from app.schemas.voices import (
    VOICE_UPLOAD_EXTENSIONS,
    FormGender,
    FormOptionalText,
    VoiceGender,
    VoiceOut,
    VoicePage,
    VoiceSort,
    VoiceUpdateRequest,
    check_ref_text,
    check_voice_name,
    file_responses,
)
from app.settings import get_settings
from app.voices.sample import normalize_voice_sample
from app.voices.service import (
    blocking_jobs,
    detach_voice,
    lock_jobs,
    lock_voice_for_delete,
    reset_default_voice,
    speaker_payload,
    voice_out,
    voice_usage,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["voices"])

# Tối đa 200 (Settings.VOICES_PAGE_SIZE_MAX); hằng số để không đọc cấu hình lúc import.
VoicesPage = page_params(default_size=20, max_size=200)


@router.post(
    "/voices",
    status_code=status.HTTP_201_CREATED,
    response_model=VoiceOut,
    summary="Tải lên một mẫu giọng để lưu vào thư viện giọng dùng lại giữa các job",
    responses=error_responses(400, 401, 413, 415, 422, 507),
)
def create_voice(
    request: Request,
    response: Response,
    user: CurrentUser,
    db: DbSession,
    file: Annotated[UploadFile, File(description="wav, mp3, flac hoặc m4a; 5 đến 15 giây; tối đa 10 MB")],
    name: Annotated[str, Form(description="Tên giọng", examples=["Giọng nam trầm (Minh)"])],
    gender: Annotated[FormGender, Form(description="male, female hoặc bỏ trống (null)")] = None,
    ref_text: Annotated[
        FormOptionalText, Form(description="Lời của đoạn mẫu, tối đa 500 ký tự (cần cho bản nhanh)")
    ] = None,
    consent_note: Annotated[
        FormOptionalText,
        Form(description="Xác nhận quyền dùng giọng; thiếu hoặc trống là 422 CONSENT_REQUIRED"),
    ] = None,
) -> VoiceOut:
    """Kiểm tra theo thứ tự: name rỗng, gender sai, ref_text dài hơn 500 ký tự (400 VALIDATION_ERROR);
    consent_note trống (422 CONSENT_REQUIRED); file trên 10 MB (413 FILE_TOO_LARGE); đuôi hoặc nội dung không
    phải wav, mp3, flac, m4a (415 UNSUPPORTED_MEDIA_TYPE); ổ /data dưới 20 GB (507 DISK_FULL). ffmpeg chạy
    trong tiến trình (timeout 15 giây) để chuyển về WAV mono 24 kHz và bỏ lặng đầu cuối; không có ref_text thì
    cắt về tối đa 10 giây. Mẫu dưới 5 giây, trên 15 giây, gần như im lặng hoặc không đọc được là
    422 VOICE_SAMPLE_INVALID. Lưu /data/voices/{voice_id}.wav (atomic), dòng voices với source_type upload,
    owner_id là người gọi (tài khoản hệ thống qua X-API-Key thì owner_id NULL: giọng có sẵn).
    201 kèm header Location: /api/v1/voices/{voice_id}."""
    settings = get_settings()
    issues: list[tuple[str, str]] = []
    clean_name = ""
    clean_ref_text: str | None = None
    try:
        clean_name = check_voice_name(name)
    except ValueError as exc:
        issues.append(("name", str(exc)))
    try:
        clean_ref_text = check_ref_text(ref_text)
    except ValueError as exc:
        issues.append(("ref_text", str(exc)))
    if issues:
        raise validation_error(issues)
    consent = (consent_note or "").strip()
    if not consent:
        raise ApiError("CONSENT_REQUIRED")
    size = _upload_size(file)
    if size > settings.voice_sample_max_bytes:
        raise ApiError(
            "FILE_TOO_LARGE",
            f"Mẫu giọng tối đa {settings.VOICE_SAMPLE_MAX_MB} MB.",
            {"max_bytes": settings.voice_sample_max_bytes, "size_bytes": size},
        )
    ext = _upload_extension(file.filename)
    if ext is None:
        raise ApiError(
            "UNSUPPORTED_MEDIA_TYPE",
            "Chỉ nhận file wav, mp3, flac hoặc m4a.",
            {"accepted": list(VOICE_UPLOAD_EXTENSIONS)},
        )
    storage.require_free_disk()

    voice_id = unique_id(db, Voice)
    target = storage.voice_audio_path(voice_id)
    tmp_dir = storage.voices_tmp_dir()
    tmp_dir.mkdir(parents=True, exist_ok=True)
    upload_path = tmp_dir / f"upload-{secrets.token_hex(8)}.{ext}"
    try:
        file.file.seek(0)
        with storage.atomic_open(upload_path) as out:
            shutil.copyfileobj(file.file, out, length=1024 * 1024)
        sample = normalize_voice_sample(upload_path, target, keep_full=clean_ref_text is not None)
    finally:
        upload_path.unlink(missing_ok=True)

    try:
        voice = Voice(
            id=voice_id,
            # Tài khoản hệ thống (X-API-Key) nạp giọng có sẵn dùng chung: owner_id NULL.
            owner_id=None if user.id == SYSTEM_USER_ID else user.id,
            name=clean_name,
            gender=gender,
            audio_path=storage.voice_audio_rel(voice_id),
            duration=sample.duration,
            ref_text=clean_ref_text,
            source_type=VoiceSourceType.UPLOAD.value,
            consent_note=consent,
        )
        db.add(voice)
        db.flush()
        db.refresh(voice)
        result = voice_out(voice)
        db.commit()
    except BaseException:
        db.rollback()
        target.unlink(missing_ok=True)
        raise
    response.headers["Location"] = f"/api/v1/voices/{voice_id}"
    return result


@router.get(
    "/voices",
    response_model=VoicePage,
    summary="Liệt kê giọng có sẵn (dùng chung) và giọng của chính người gọi, có lọc và phân trang",
    responses=error_responses(400, 401),
)
def list_voices(
    user: CurrentUser,
    db: DbSession,
    paging: Annotated[PageParams, Depends(VoicesPage)],
    gender: Annotated[
        VoiceGender | None, BlankAsNone, Query(description="Lọc theo giới tính; bỏ trống là tất cả")
    ] = None,
    q: Annotated[
        str | None, Query(max_length=100, description="Tìm theo name (không phân biệt hoa thường)")
    ] = None,
    sort: Annotated[
        VoiceSort,
        blank_as("-created_at"),
        Query(description="Sắp xếp, mặc định -created_at (mới nhất trước)"),
    ] = "-created_at",
) -> VoicePage:
    """Trả giọng owner_id NULL (is_builtin true) và giọng owner_id = người gọi; giọng tự thêm của tài khoản
    khác không có. page_size mặc định 20, tối đa 200 (frontend gọi một lần với page_size=200). Tham số để
    trống (?gender=) coi như không gửi; gender hoặc sort lạ là 400 VALIDATION_ERROR."""
    stmt = select(Voice).where(or_(Voice.owner_id.is_(None), Voice.owner_id == user.id))
    if gender is not None:
        stmt = stmt.where(Voice.gender == gender)
    if q is not None and q.strip():
        pattern = "%" + _escape_like(q.strip().lower()) + "%"
        stmt = stmt.where(func.lower(Voice.name).like(pattern, escape="\\"))
    order = {
        "-created_at": (Voice.created_at.desc(), Voice.id.desc()),
        "created_at": (Voice.created_at.asc(), Voice.id.asc()),
        "name": (func.lower(Voice.name).asc(), Voice.id.asc()),
        "-name": (func.lower(Voice.name).desc(), Voice.id.desc()),
    }[sort]
    items, total = paginate(db, stmt.order_by(*order), paging)
    return VoicePage(
        items=[voice_out(voice) for voice in items], page=paging.page, page_size=paging.page_size, total=total
    )


@router.patch(
    "/voices/{voice_id}",
    response_model=VoiceOut,
    summary="Đổi tên hoặc giới tính của một giọng đã lưu",
    responses=error_responses(400, 401, 403, 404),
)
def update_voice(voice: WritableVoice, body: VoiceUpdateRequest, db: DbSession) -> VoiceOut:
    """Chỉ đổi thông tin hiển thị nên không đánh dấu tts_stale ở job nào. Giọng có sẵn: 403 FORBIDDEN; giọng
    của người khác: 404 VOICE_NOT_FOUND (WritableVoice kiểm trước body)."""
    if "name" in body.model_fields_set and body.name is not None:
        voice.name = body.name
    if "gender" in body.model_fields_set:
        voice.gender = body.gender
    db.flush()
    result = voice_out(voice)
    db.commit()
    return result


@router.get(
    "/voices/{voice_id}/audio",
    response_class=Response,
    summary="Phát hoặc tải file audio của một giọng đã lưu",
    responses={**file_responses(MIME_WAV), **error_responses(401, 404)},
)
def get_voice_audio(voice: OwnedVoice, request: Request) -> Response:
    """Đọc /data/voices/{voice_id}.wav bằng media_file_response (Range 206, ETag), Content-Type audio/wav,
    Content-Disposition: inline; filename="{voice_id}.wav". Thiếu file: 404 VOICE_NOT_FOUND."""
    try:
        path = storage.resolve_in_data(voice.audio_path)
    except ValueError:
        raise ApiError("VOICE_NOT_FOUND") from None
    return media_file_response(
        request,
        path,
        media_type=MIME_WAV,
        filename=f"{voice.id}.wav",
        disposition="inline",
        missing_code="VOICE_NOT_FOUND",
    )


@router.delete(
    "/voices/{voice_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Xoá một giọng đã lưu; giọng đang được gán chỉ xoá được khi force=true",
    responses=error_responses(401, 403, 404, 409),
)
def delete_voice(
    voice: WritableVoice,
    user: CurrentUser,
    db: DbSession,
    force: Annotated[bool, Query(description="true: gỡ giọng khỏi các nhân vật đang gán rồi xoá")] = False,
) -> Response:
    """force=false mà còn nhân vật (trong job của chính người đó) gán giọng: 409 VOICE_IN_USE với
    details.speakers [{job_id, speaker_id}]. Có job dùng giọng đang queued hoặc running (nhân vật gán giọng,
    hoặc job lấy giọng làm giọng ban đầu mà diarize chưa xong): 409 JOB_NOT_REVIEWABLE với details.job_ids.
    force=true trong một transaction: đặt các nhân vật về voice_mode clone, voice_id NULL, đánh dấu tts_stale
    cho câu đã có giọng của họ (job completed thì outputs_stale=true), xoá dòng voices và file, rồi phát
    speaker.updated (và segment.updated cho câu vừa stale) sau commit. Job lấy giọng làm giọng ban đầu
    (options.tts.default_voice) quay về "clone" (docs/adr/0886-xoa-giong-dang-dung.md). 204 không có body."""
    usage = voice_usage(db, voice.id, voice.owner_id)
    if usage.owned_speakers and not force:
        raise _voice_in_use(usage.owned_speakers)
    # Thứ tự khoá: jobs trước (orchestrator không đổi trạng thái job giữa lúc kiểm và lúc ghi), rồi dòng
    # voices FOR UPDATE: từ đây không giao dịch nào gán thêm giọng này được nên lần đọc lại là đủ và DELETE
    # không vấp khoá ngoại speakers.voice_id (ON DELETE RESTRICT).
    jobs = lock_jobs(db, usage.job_ids) or {}
    lock_voice_for_delete(db, voice.id)
    usage = voice_usage(db, voice.id, voice.owner_id)
    late = usage.job_ids - jobs.keys()
    if late:
        # Có người vừa gán giọng (hoặc tạo job lấy giọng làm giọng ban đầu) giữa hai lần đọc.
        if usage.owned_speakers and not force:
            raise _voice_in_use(usage.owned_speakers)
        more = lock_jobs(db, late, nowait=True)
        if more is None:
            # Job đó đang bị giao dịch khác giữ (đổi giọng, đổi trạng thái): báo bận, chỉ nêu job của mình.
            raise _jobs_busy(sorted(late & usage.owned_jobs))
        jobs.update(more)
    busy = blocking_jobs(db, jobs, usage)
    if busy:
        raise _jobs_busy(busy)
    if usage.speakers:
        detached = detach_voice(db, usage.speakers)
        for speaker in usage.speakers:
            events.speaker_updated(
                speaker.job_id,
                speaker_id=speaker_id(speaker.label),
                fields=["voice_mode", "voice_id"],
                affected_segments=detached.affected.get((speaker.job_id, speaker.label), 0),
                speaker=speaker_payload(speaker),
                after_commit=db,
            )
        for job_id, segments in sorted(detached.stale.items()):
            job = jobs.get(job_id) or db.get(Job, job_id)
            if job is None:
                continue
            for out in review.segments_out(db, job, segments):
                events.segment_updated(
                    job_id,
                    segment_id=out.id,
                    fields=["tts"],
                    segment=review.segment_event_payload(out),
                    after_commit=db,
                )
    reset_default_voice(jobs[job_id] for job_id in usage.default_jobs if job_id in jobs)
    try:
        path = storage.resolve_in_data(voice.audio_path)
    except ValueError:
        path = None
    db.delete(voice)
    db.flush()
    if path is not None:
        audio_path = path
        run_after_commit(db, lambda: audio_path.unlink(missing_ok=True))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- Trợ giúp ----
def _voice_in_use(speakers: Sequence[Speaker]) -> ApiError:
    """409 VOICE_IN_USE, details.speakers [{job_id, speaker_id}] theo job rồi nhân vật."""
    return ApiError(
        "VOICE_IN_USE",
        details={"speakers": [{"job_id": s.job_id, "speaker_id": speaker_id(s.label)} for s in speakers]},
    )


def _jobs_busy(job_ids: Sequence[str]) -> ApiError:
    """409 JOB_NOT_REVIEWABLE: có video dùng giọng này đang xử lý (details.job_ids)."""
    return ApiError(
        "JOB_NOT_REVIEWABLE",
        "Có video dùng giọng này đang xử lý, hãy chờ xong rồi xoá.",
        {"job_ids": list(job_ids)},
    )


def _upload_size(file: UploadFile) -> int:
    """Dung lượng file tải lên (UploadFile.size, hoặc đo bằng seek khi không có)."""
    if file.size is not None:
        return int(file.size)
    current = file.file.tell()
    file.file.seek(0, 2)
    size = file.file.tell()
    file.file.seek(current)
    return int(size)


def _upload_extension(filename: str | None) -> str | None:
    """Đuôi file viết thường nếu thuộc wav, mp3, flac, m4a; ngược lại None."""
    if not filename or "." not in filename:
        return None
    ext = filename.rsplit(".", 1)[1].strip().lower()
    return ext if ext in VOICE_UPLOAD_EXTENSIONS else None


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
