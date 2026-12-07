"""Router segments: Câu thoại.

Endpoint dưới /jobs/{job_id}/segments: GET danh sách (mặc định và tối đa 1000 câu), GET một câu, PATCH vi,
POST {seg_id}/retranslate, POST {seg_id}/shorten, POST shorten (theo lô), POST {seg_id}/synthesize, GET
{seg_id}/audio (CurrentUser, OwnedJob kiểm chủ job trước mọi việc khác).

seg_id nhận chuỗi tuỳ ý ở đường dẫn: id sai dạng hay không có đều là 404 SEGMENT_NOT_FOUND (không phải 400).
Trạng thái cho phép sửa (PATCH, retranslate, shorten, synthesize): awaiting_review, completed, failed,
cancelled; queued hoặc running: 409 JOB_NOT_REVIEWABLE; awaiting_speakers: 409 JOB_NOT_REVIEWABLE với
details.reason translate_pending; archived: 409 JOB_ARCHIVED.

Mọi lần ghi khoá dòng jobs trước (FOR NO KEY UPDATE) rồi mới đến dòng segments, tăng jobs.data_version và
phát segment.updated sau commit. Tác vụ lẻ tạo bằng app.core.tasks.create_task (hàng gpu_interactive).
"""

from __future__ import annotations

import secrets
from collections.abc import Sequence
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from sqlalchemy import select

from app.auth.deps import CurrentUser, OwnedJob
from app.core import events
from app.core.audio_ops import AudioToolError, cut_segment_wav
from app.core.enums import KeepOriginalBy, TaskAction
from app.core.heartbeat import read_gpu_capabilities
from app.core.pagination import PageParams, page_params
from app.core.review import (
    bump_data_version,
    bytes_audio_response,
    compute_vi_max_chars,
    ensure_segments_editable,
    length_budget,
    mark_outputs_stale,
    max_chars_per_second,
    segment_event_payload,
    segment_has_tts,
    segments_out,
    speaker_has_voice,
    syllable_budget_of,
)
from app.core.storage import audio_source_16k_path, resolve_in_job, stems_vocals_path
from app.core.tasks import create_task
from app.db.models import Job, JobAddressMatrix, Segment, Speaker
from app.db.session import DbSession, get_for_update, lock_job
from app.errors import ApiError
from app.ids import parse_segment_id, parse_speaker_id, segment_id
from app.schemas.common import error_responses
from app.schemas.segments import (
    BatchTaskAccepted,
    SegmentAudioKind,
    SegmentFilterName,
    SegmentList,
    SegmentPatch,
    SegmentTaskAccepted,
    ShortenBatchRequest,
)
from app.schemas.segments import Segment as SegmentOut

router = APIRouter(tags=["segments"])

SEGMENTS_PAGE_SIZE = 1000
segments_page = page_params(default_size=SEGMENTS_PAGE_SIZE, max_size=SEGMENTS_PAGE_SIZE)

SegId = Annotated[str, Path(description="ID câu, ví dụ seg_00012")]

_AUDIO_RESPONSES: dict[int | str, dict[str, object]] = {
    200: {
        "description": "audio/wav PCM 16-bit mono; Accept-Ranges: bytes, ETag, Cache-Control: no-cache",
        "content": {"audio/wav": {"schema": {"type": "string", "format": "binary"}}},
    },
    206: {
        "description": "Một phần theo header Range",
        "content": {"audio/wav": {"schema": {"type": "string", "format": "binary"}}},
    },
}

# Dung sai khi kiểm câu "ngoài độ dài video" (mốc thời gian có 2 chữ số thập phân).
_TIME_TOLERANCE = 0.01


# ---- Hàm phụ ----

def _speech_target(seg: Segment) -> float:
    """Độ dài mục tiêu của giọng Việt: cửa sổ nói thật theo mốc từng từ (dubcore.core.timing, docs/adr/1008)."""
    from dubcore.core.timing import speech_window

    onset, offset = speech_window(seg.start_sec, seg.end_sec, seg.words)
    return round(offset - onset, 2)

def _locked_job(db: DbSession, job: Job) -> Job:
    """Khoá dòng jobs (thứ tự khoá: jobs trước) và đọc lại bản mới nhất."""
    locked = lock_job(db, job.id)
    if locked is None:
        raise ApiError("JOB_NOT_FOUND")
    return locked


def _segment(db: DbSession, job_id: str, seg_id: str, *, for_update: bool = False) -> Segment:
    """Câu theo seg_id; id sai dạng hoặc không có: 404 SEGMENT_NOT_FOUND."""
    idx = parse_segment_id(seg_id)
    if idx is None:
        raise ApiError("SEGMENT_NOT_FOUND")
    seg = get_for_update(db, Segment, (job_id, idx)) if for_update else db.get(Segment, (job_id, idx))
    if seg is None:
        raise ApiError("SEGMENT_NOT_FOUND")
    return seg


def _one_out(db: DbSession, job: Job, seg: Segment) -> SegmentOut:
    return segments_out(db, job, [seg])[0]


def _ensure_matrix_approved(db: DbSession, job: Job) -> None:
    """retranslate, shorten khi ma trận xưng hô có mà chưa từng được duyệt: 409 ADDRESS_MATRIX_NOT_APPROVED
    (details version, approved_version). Job import không có ma trận thì dịch không theo cặp (ADR 0843)."""
    matrix = db.get(JobAddressMatrix, job.id)
    if matrix is not None and matrix.approved_version is None:
        raise ApiError(
            "ADDRESS_MATRIX_NOT_APPROVED",
            details={"version": matrix.version, "approved_version": matrix.approved_version},
        )


def _accepted(job: Job, action: TaskAction, idx: int, queued: Any) -> SegmentTaskAccepted:
    return SegmentTaskAccepted(
        task_id=queued.task_id,
        action=action,  # type: ignore[arg-type]
        status=queued.task.status,
        job_id=job.id,
        segment_id=segment_id(idx),
        queue_position=queued.queue_position,
        eta_hint=queued.eta_hint,
    )


def _shorten_params(job: Job, segments: Sequence[Segment]) -> dict[str, Any]:
    """Ngân sách của từng câu cho task shorten: max_chars (tương thích) và max_syllables (ADR 0993)."""
    cps = max_chars_per_second(job)
    budget = length_budget(job)
    return {
        "max_chars": {
            segment_id(seg.idx): compute_vi_max_chars(seg.start_sec, seg.end_sec, cps) for seg in segments
        },
        "max_syllables": {segment_id(seg.idx): syllable_budget_of(seg, budget)[1] for seg in segments},
    }


def _adapter_clones(adapter: str | None) -> bool:
    """Adapter TTS có clone (theo capabilities do worker GPU ghi); chưa rõ thì coi như có clone."""
    if not adapter:
        return True
    try:
        capabilities = read_gpu_capabilities()
    except Exception:
        return True
    items: object = (capabilities or {}).get("tts")
    if isinstance(items, dict):
        items = [{"name": name, **value} for name, value in items.items() if isinstance(value, dict)]
    if isinstance(items, list):
        for item in items:
            if isinstance(item, dict) and item.get("name") == adapter:
                return item.get("clone") is not False
    return True


# ---- Endpoint ----
@router.get(
    "/jobs/{job_id}/segments",
    response_model=SegmentList,
    summary="Liệt kê câu thoại của job cho trình sửa phụ đề (mặc định trả hết tới 1000 câu)",
    responses=error_responses(400, 401, 404),
)
def list_segments(
    job: OwnedJob,
    db: DbSession,
    paging: Annotated[PageParams, Depends(segments_page)],
    speaker: Annotated[str | None, Query(description="Chỉ câu của nhân vật này, ví dụ spk_0")] = None,
    flag: Annotated[
        SegmentFilterName | None,
        Query(description="Chỉ câu có cờ này bật; keep_original: câu không lời giữ tiếng gốc"),
    ] = None,
    stale: Annotated[
        bool | None,
        Query(
            description="true: câu có tts.stale hoặc translation.stale; false: câu không có cờ nào (ADR 0621)"
        ),
    ] = None,
) -> SegmentList:
    """Sắp theo start tăng dần. Trước diarize speaker null, trước translate vi null, chưa từng sinh giọng thì
    tts null, trước speakers/confirm addressee null. Job awaiting_speakers vẫn đọc được (vi null).
    speaker không thuộc job (hoặc sai dạng) cho danh sách rỗng."""
    stmt = select(Segment).where(Segment.job_id == job.id)
    if speaker is not None:
        label = parse_speaker_id(speaker)
        if label is None:
            return SegmentList(items=[], page=paging.page, page_size=paging.page_size, total=0)
        stmt = stmt.where(Segment.speaker_label == label)
    rows = list(db.scalars(stmt.order_by(Segment.start_sec, Segment.idx)).all())
    items = segments_out(db, job, rows)
    if flag == "keep_original":
        items = [item for item in items if item.keep_original]
    elif flag is not None:
        items = [item for item in items if getattr(item.flags, flag)]
    if stale is not None:
        items = [
            item
            for item in items
            if (item.translation.stale or (item.tts is not None and item.tts.stale)) is stale
        ]
    total = len(items)
    page_items = items[paging.offset : paging.offset + paging.limit]
    return SegmentList(items=page_items, page=paging.page, page_size=paging.page_size, total=total)


@router.post(
    "/jobs/{job_id}/segments/shorten",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=BatchTaskAccepted,
    summary="Rút gọn lời tiếng Việt của nhiều câu trong một task (“Rút gọn giúp tôi”)",
    responses=error_responses(400, 401, 404, 409, 422, 503),
)
def shorten_segments(
    job: OwnedJob, user: CurrentUser, db: DbSession, body: ShortenBatchRequest
) -> BatchTaskAccepted:
    """Một task shorten cho cả lô (1 đến 200 câu, không trùng). 404 SEGMENT_NOT_FOUND (details.segment_ids các
    id không có); 409 JOB_NOT_REVIEWABLE, JOB_ARCHIVED, ADDRESS_MATRIX_NOT_APPROVED, TASK_ALREADY_PENDING
    (details.segment_ids câu đang có shorten hoặc retranslate chưa xong); 422 REVIEW_INCOMPLETE
    (details.segments_missing_vi); 503 GPU_UNAVAILABLE. Miễn phí."""
    job = _locked_job(db, job)
    wanted = {seg_id: parse_segment_id(seg_id) for seg_id in body.segment_ids}
    idxs = [idx for idx in wanted.values() if idx is not None]
    found = {
        seg.idx: seg
        for seg in db.scalars(select(Segment).where(Segment.job_id == job.id, Segment.idx.in_(idxs))).all()
    }
    missing = [seg_id for seg_id, idx in wanted.items() if idx is None or idx not in found]
    if missing:
        raise ApiError("SEGMENT_NOT_FOUND", details={"segment_ids": missing})
    ensure_segments_editable(job)
    _ensure_matrix_approved(db, job)
    segments = [found[idx] for idx in sorted(found)]
    missing_vi = [segment_id(seg.idx) for seg in segments if not (seg.vi or "").strip()]
    if missing_vi:
        raise ApiError("REVIEW_INCOMPLETE", details={"segments_missing_vi": missing_vi})
    queued = create_task(
        db, job, TaskAction.SHORTEN, [seg.idx for seg in segments], _shorten_params(job, segments), user
    )
    db.commit()
    return BatchTaskAccepted(
        task_id=queued.task_id,
        status=queued.task.status,  # type: ignore[arg-type]
        job_id=job.id,
        segment_ids=[segment_id(seg.idx) for seg in segments],
        queue_position=queued.queue_position,
        eta_hint=queued.eta_hint,
    )


@router.get(
    "/jobs/{job_id}/segments/{seg_id}",
    response_model=SegmentOut,
    summary="Xem một câu thoại",
    responses=error_responses(401, 404),
)
def get_segment(job: OwnedJob, db: DbSession, seg_id: SegId) -> SegmentOut:
    """Cùng dạng phần tử items của danh sách. 404 SEGMENT_NOT_FOUND."""
    return _one_out(db, job, _segment(db, job.id, seg_id))


@router.patch(
    "/jobs/{job_id}/segments/{seg_id}",
    response_model=SegmentOut,
    summary="Sửa lời tiếng Việt (vi) của một câu, hoặc giữ tiếng gốc cho câu không lời (keep_original)",
    responses=error_responses(400, 401, 404, 409),
)
def patch_segment(job: OwnedJob, db: DbSession, seg_id: SegId, body: SegmentPatch) -> SegmentOut:
    """Nhận vi và/hoặc keep_original cùng version. Lệch version: 409 VERSION_CONFLICT, details.current là
    Segment hiện tại. Sửa vi thì vi_edited=true, translation.stale=false, tts.stale=true nếu câu đã có giọng
    và lời đổi; lời đổi thì bỏ vi_phrases (ADR 1016). keep_original=true (ADR 0997): vi=null,
    vi_edited=false, cờ xưng hô bỏ, tts.stale=false (câu không lồng tiếng, video phát giọng gốc);
    keep_original=false: câu dịch bình thường lại, vi là lời gửi
    kèm hoặc null (câu cần dịch lại: trang gọi retranslate), tts.stale=true nếu câu đã có giọng; gửi vi
    khác rỗng cho câu đang giữ tiếng gốc cũng là keep_original=false. Cả hai ghi keep_original_by="user".
    Version tăng, job completed thì outputs_stale=true khi có đổi; tăng jobs.data_version và phát
    segment.updated sau commit."""
    job = _locked_job(db, job)
    seg = _segment(db, job.id, seg_id, for_update=True)
    ensure_segments_editable(job)
    if body.version != seg.version:
        raise ApiError("VERSION_CONFLICT", details={"current": segment_event_payload(_one_out(db, job, seg))})
    fields: list[str] = []
    changed = False
    want_keep = body.keep_original
    if want_keep is None and seg.keep_original and body.vi is not None and body.vi.strip():
        want_keep = False  # gõ lời Việt cho câu đang giữ tiếng gốc: câu được lồng tiếng lại
    if want_keep is not None and want_keep != bool(seg.keep_original):
        changed = True
        fields += ["keep_original", "vi", "flags"]
        seg.keep_original = want_keep
        seg.keep_original_by = KeepOriginalBy.USER.value
        seg.vi_edited = False
        seg.vi_stale = False
        seg.vi_phrases = None  # lời đổi: khâu tts chia lại theo tỉ lệ thời lượng (docs/adr/1016)
        if want_keep:
            seg.vi = None
            seg.address_mismatch = False
            seg.tts_stale = False  # không sinh lại giọng Việt cho câu giữ tiếng gốc
        else:
            seg.vi = body.vi
            seg.vi_edited = body.vi is not None
            if segment_has_tts(seg):
                seg.tts_stale = True
                fields.append("tts")
    elif want_keep is not None:
        seg.keep_original_by = KeepOriginalBy.USER.value
    if body.vi is not None and not seg.keep_original and "vi" not in fields:
        fields += ["vi", "vi_edited", "translation.stale"]
        vi_changed = body.vi != seg.vi
        changed = changed or vi_changed
        seg.vi = body.vi
        seg.vi_edited = True
        seg.vi_stale = False
        if vi_changed:
            # Cách chia câu theo cụm lời gốc của máy không còn khớp lời mới: khâu tts chia lại theo tỉ lệ thời
            # lượng (docs/adr/1016).
            seg.vi_phrases = None
        if vi_changed and seg.translation_review is not None:
            # Người dùng đã tự quyết lời câu này: bỏ đề nghị của lượt soát bản dịch (docs/adr/1012).
            seg.translation_review = None
            fields.append("translation.review")
        if vi_changed and segment_has_tts(seg) and not seg.tts_stale:
            seg.tts_stale = True
            fields.append("tts")
    seg.version = int(seg.version) + 1
    if changed:
        mark_outputs_stale(job)
    bump_data_version(job)
    db.flush()
    out = _one_out(db, job, seg)
    events.segment_updated(
        job.id, segment_id=out.id, fields=fields, segment=segment_event_payload(out), after_commit=db
    )
    db.commit()
    return out


@router.post(
    "/jobs/{job_id}/segments/{seg_id}/retranslate",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=SegmentTaskAccepted,
    summary="Dịch lại một câu bằng adapter dịch của job, vừa với ngân sách âm tiết của câu",
    responses=error_responses(401, 404, 409, 503),
)
def retranslate_segment(
    job: OwnedJob, user: CurrentUser, db: DbSession, seg_id: SegId
) -> SegmentTaskAccepted:
    """Tạo task retranslate (hàng gpu_interactive, tasks.create_task). 409 TASK_ALREADY_PENDING khi câu đang
    có retranslate hoặc shorten chưa xong; 409 ADDRESS_MATRIX_NOT_APPROVED khi ma trận chưa từng được duyệt;
    503 GPU_UNAVAILABLE khi worker GPU offline. Miễn phí."""
    job = _locked_job(db, job)
    seg = _segment(db, job.id, seg_id)
    ensure_segments_editable(job)
    _ensure_matrix_approved(db, job)
    queued = create_task(db, job, TaskAction.RETRANSLATE, [seg.idx], {"hint": None}, user)
    db.commit()
    return _accepted(job, TaskAction.RETRANSLATE, seg.idx, queued)


@router.post(
    "/jobs/{job_id}/segments/{seg_id}/shorten",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=SegmentTaskAccepted,
    summary="Rút gọn lời tiếng Việt của một câu quá dài (“Rút gọn giúp tôi”)",
    responses=error_responses(401, 404, 409, 422, 503),
)
def shorten_segment(job: OwnedJob, user: CurrentUser, db: DbSession, seg_id: SegId) -> SegmentTaskAccepted:
    """409 TASK_ALREADY_PENDING khi câu đang có shorten hoặc retranslate chưa xong; 422 REVIEW_INCOMPLETE khi
    câu chưa có vi (details.segments_missing_vi); 503 GPU_UNAVAILABLE. Miễn phí."""
    job = _locked_job(db, job)
    seg = _segment(db, job.id, seg_id)
    ensure_segments_editable(job)
    _ensure_matrix_approved(db, job)
    if not (seg.vi or "").strip():
        raise ApiError("REVIEW_INCOMPLETE", details={"segments_missing_vi": [segment_id(seg.idx)]})
    queued = create_task(db, job, TaskAction.SHORTEN, [seg.idx], _shorten_params(job, [seg]), user)
    db.commit()
    return _accepted(job, TaskAction.SHORTEN, seg.idx, queued)


@router.post(
    "/jobs/{job_id}/segments/{seg_id}/synthesize",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=SegmentTaskAccepted,
    summary="Tạo giọng Việt mới cho một câu bằng thiết lập giọng của job",
    responses=error_responses(401, 404, 409, 422, 503),
)
def synthesize_segment(job: OwnedJob, user: CurrentUser, db: DbSession, seg_id: SegId) -> SegmentTaskAccepted:
    """Không nhận tham số: duration_mode từ options.tts.duration_mode, target_duration = end - start, giọng
    theo nhân vật hiện tại, adapter options.tts.adapter, seed mới mỗi lần bấm. 409 TASK_ALREADY_PENDING
    (synthesize chưa xong); 422 REVIEW_INCOMPLETE (câu chưa có vi, mốc thời gian sai hoặc nhân vật chưa có
    giọng; details {segments_missing_vi, segments_bad_time, speakers_without_voice} như approve; adapter
    không clone thì không kiểm giọng); 503 GPU_UNAVAILABLE."""
    job = _locked_job(db, job)
    seg = _segment(db, job.id, seg_id)
    ensure_segments_editable(job)
    tts_options = (job.options or {}).get("tts") or {}
    sid = segment_id(seg.idx)
    missing_vi = [] if (seg.vi or "").strip() else [sid]
    bad_time = []
    if seg.start_sec >= seg.end_sec or (
        job.duration is not None and seg.end_sec > float(job.duration) + _TIME_TOLERANCE
    ):
        bad_time.append(sid)
    without_voice: list[str] = []
    if _adapter_clones(tts_options.get("adapter")):
        speaker = db.get(Speaker, (job.id, seg.speaker_label)) if seg.speaker_label else None
        if speaker is None or not speaker_has_voice(job.id, speaker):
            without_voice.append(seg.speaker_label.lower() if seg.speaker_label else "spk_0")
    if missing_vi or bad_time or without_voice:
        raise ApiError(
            "REVIEW_INCOMPLETE",
            details={
                "segments_missing_vi": missing_vi,
                "segments_bad_time": bad_time,
                "speakers_without_voice": without_voice,
            },
        )
    mode = tts_options.get("duration_mode", 2)
    params = {
        "seed": secrets.randbelow(2**31 - 1),
        "duration_mode": mode if mode in (1, 2, 3) else 2,
        # Dài bằng đoạn diễn viên nói theo mốc từng từ, như khâu tts (docs/adr/1008).
        "target_duration": _speech_target(seg),
    }
    queued = create_task(db, job, TaskAction.SYNTHESIZE, [seg.idx], params, user)
    db.commit()
    return _accepted(job, TaskAction.SYNTHESIZE, seg.idx, queued)


@router.get(
    "/jobs/{job_id}/segments/{seg_id}/audio",
    response_class=Response,
    summary="Nghe audio của một câu: giọng Việt đã sinh, audio gốc hoặc stem giọng nói",
    responses={**_AUDIO_RESPONSES, **error_responses(400, 401, 404)},
)
def segment_audio(
    request: Request,
    job: OwnedJob,
    db: DbSession,
    seg_id: SegId,
    kind: Annotated[SegmentAudioKind, Query(description="tts (mặc định), source hoặc vocals")] = "tts",
) -> Response:
    """kind=tts đọc tts/{idx}.wav (chưa có giọng: 404 OUTPUT_NOT_FOUND); kind=source cắt từ
    audio/source_16k.wav và kind=vocals cắt từ stems/vocals.wav (chưa có: 404 OUTPUT_NOT_FOUND) theo start,
    end hiện tại bằng ffmpeg trong tiến trình API (timeout 15 giây). ETag dạng "seg_00012-v3-tts"."""
    seg = _segment(db, job.id, seg_id)
    sid = segment_id(seg.idx)
    etag = f'"{sid}-v{seg.version}-{kind}"'
    if kind == "tts":
        if not seg.tts_audio:
            raise ApiError("OUTPUT_NOT_FOUND")
        try:
            path = resolve_in_job(job.id, seg.tts_audio)
            data = path.read_bytes()
        except (ValueError, OSError):
            raise ApiError("OUTPUT_NOT_FOUND") from None
        return bytes_audio_response(request, data, etag=etag)
    source = audio_source_16k_path(job.id) if kind == "source" else stems_vocals_path(job.id)
    if not source.is_file():
        raise ApiError("OUTPUT_NOT_FOUND")
    try:
        data = cut_segment_wav(source, float(seg.start_sec), float(seg.end_sec))
    except AudioToolError as exc:
        raise RuntimeError(f"Không cắt được audio {kind} của {sid}: {exc}") from exc
    return bytes_audio_response(request, data, etag=etag)
