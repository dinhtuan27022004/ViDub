"""Router speakers: Nhân vật.

Endpoint dưới /jobs/{job_id}/speakers: GET danh sách, PATCH {speaker_id}, GET/PUT {speaker_id}/ref-audio, POST
merge, POST {speaker_id}/assign và POST split (sửa người nói từng câu, docs/adr/1005), POST confirm, POST
{speaker_id}/save-as-voice (CurrentUser, OwnedJob).

speaker_id nhận chuỗi tuỳ ý: sai dạng hay không có đều là 404 SPEAKER_NOT_FOUND. PATCH, PUT ref-audio, merge,
assign và split chạy khi job ở awaiting_speakers, awaiting_review, completed, failed hoặc cancelled (queued,
running: 409 JOB_NOT_REVIEWABLE; archived: 409 JOB_ARCHIVED); confirm chỉ nhận awaiting_speakers.

PUT ref-audio nhận hai kiểu nội dung (application/json với spans hoặc segment_ids, hoặc multipart/form-data
với file) nên handler đọc `Request` và tự phân tích; schema hai kiểu khai báo bằng openapi_extra.

Mọi lần ghi khoá dòng jobs trước (FOR NO KEY UPDATE), tăng jobs.data_version và phát speaker.updated (cùng
segment.updated, address_matrix.updated khi có) sau commit. Đổi giọng hoặc mẫu của nhân vật đang dùng mẫu làm
mọi câu đã có giọng của nhân vật tts.stale=true; job completed thì outputs_stale=true.
"""

from __future__ import annotations

import contextlib
import json
import os
from collections.abc import Sequence
from pathlib import Path as FsPath
from typing import Annotated, Any

from fastapi import APIRouter, Path, Request, Response, status
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import CurrentUser, OwnedJob, load_voice
from app.core import events
from app.core.audio_ops import (
    SILENCE_MAX_VOLUME_DB,
    AudioToolError,
    Span,
    max_volume_db,
    probe_duration,
    render_spans,
    transcode_sample,
)
from app.core.enums import JobStatus, MatrixStatus, RefSource, TaskAction, VoiceMode, VoiceSourceType
from app.core.review import (
    bump_data_version,
    bytes_audio_response,
    content_etag,
    default_speaker_name,
    ensure_speakers_editable,
    job_speakers,
    mark_outputs_stale,
    mark_tts_stale,
    matrix_brief,
    matrix_out,
    recount_speaker,
    segment_event_payload,
    segment_has_tts,
    segments_out,
    speaker_has_voice,
    speaker_out,
    speaker_payload,
    speaker_updated_out,
    to_label,
    translate_done,
)
from app.core.speaker_edit import (
    EditResult,
    bump_matrix,
    default_voice,
    drop_empty_speakers,
    move_segments,
    next_label,
    recut_ref,
    ref_needs_recut,
)
from app.core.storage import (
    ref_audio_path,
    ref_audio_rel,
    refs_dir,
    require_free_disk,
    stems_vocals_path,
    voice_audio_path,
    voice_audio_rel,
)
from app.core.tasks import create_task as create_single_task
from app.core.tasks import ensure_no_pending_tasks
from app.core.timeutil import VN_TZ, utcnow
from app.core.uploads import FileField, parse_multipart
from app.db.models import Job, JobAddressMatrix, Segment, Speaker, Voice
from app.db.session import DbSession, lock_job, run_after_commit, unique_id
from app.errors import ApiError
from app.ids import parse_segment_id, parse_speaker_id, segment_id
from app.ids import speaker_id as api_speaker_id
from app.schemas.common import error_responses
from app.schemas.jobs import inline_json_schema
from app.schemas.speakers import (
    ConfirmTask,
    RefAudioSelection,
    SaveAsVoiceRequest,
    SpeakerAssignRequest,
    SpeakerConfirmRequest,
    SpeakerConfirmResponse,
    SpeakerEditResponse,
    SpeakerList,
    SpeakerMergeRequest,
    SpeakerMergeResponse,
    SpeakerPatch,
    SpeakerSplitRequest,
    SpeakerUpdated,
)
from app.schemas.voices import VOICE_UPLOAD_EXTENSIONS, VoiceOut, VoiceSourceSpeaker
from app.settings import get_settings

router = APIRouter(tags=["speakers"])

SpeakerId = Annotated[str, Path(description="ID nhân vật, ví dụ spk_0")]

REF_AUDIO_REQUEST_BODY: dict[str, Any] = {
    "required": True,
    "content": {
        "application/json": {
            "schema": inline_json_schema(RefAudioSelection),
            "examples": {
                "spans": {
                    "summary": "Cách 1: chọn khoảng thời gian",
                    "value": {"spans": [{"start": 95.2, "end": 100.9}, {"start": 121.35, "end": 124.8}]},
                },
                "segment_ids": {
                    "summary": "Cách 2: chọn câu của nhân vật",
                    "value": {"segment_ids": ["seg_00012", "seg_00017"]},
                },
            },
        },
        "multipart/form-data": {
            "schema": {
                "type": "object",
                "required": ["file"],
                "properties": {
                    "file": {
                        "type": "string",
                        "format": "binary",
                        "description": "Cách 3: wav, mp3, flac hoặc m4a, 3 đến 15 giây, tối đa 10 MB",
                    }
                },
            }
        },
    },
}

_AUDIO_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "audio/wav mono (refs/SPK_n.wav); Accept-Ranges: bytes, ETag, Cache-Control: no-cache",
        "content": {"audio/wav": {"schema": {"type": "string", "format": "binary"}}},
    },
    206: {
        "description": "Một phần theo header Range",
        "content": {"audio/wav": {"schema": {"type": "string", "format": "binary"}}},
    },
}

# JSON của PUT ref-audio nhỏ (tối đa 20 span hoặc 50 câu): giới hạn đọc body để không giữ dữ liệu lạ lớn.
_REF_JSON_MAX_BYTES = 64 * 1024
# Phần form ngoài file (header multipart) cộng thêm vào giới hạn tổng.
_MULTIPART_OVERHEAD_BYTES = 64 * 1024
# Dung sai khi so span với mốc câu (mốc thời gian có 2 chữ số thập phân).
_SPAN_EPS = 0.02
# Mẫu tối thiểu để lưu thành giọng thư viện (save-as-voice).
SAVE_AS_VOICE_MIN_SEC = 5.0

_VOICE_FIELDS = ("voice_mode", "voice_id")


# =====================================================================================================
# Hàm phụ
# =====================================================================================================
def _locked_job(db: Session, job: Job) -> Job:
    locked = lock_job(db, job.id)
    if locked is None:
        raise ApiError("JOB_NOT_FOUND")
    return locked


def _speaker(db: Session, job_id: str, value: str) -> Speaker:
    """Nhân vật theo id API (spk_0); sai dạng hoặc không có: 404 SPEAKER_NOT_FOUND."""
    label = parse_speaker_id(value)
    speaker = db.get(Speaker, (job_id, label)) if label is not None else None
    if speaker is None:
        raise ApiError("SPEAKER_NOT_FOUND", details={"speaker_id": value})
    return speaker


def _speaker_segments(db: Session, job_id: str, label: str) -> list[Segment]:
    return list(
        db.scalars(
            select(Segment)
            .where(Segment.job_id == job_id, Segment.speaker_label == label)
            .order_by(Segment.start_sec, Segment.idx)
        ).all()
    )


def _apply_voice(
    db: Session,
    user: CurrentUser,
    speaker: Speaker,
    *,
    fields_set: set[str],
    voice_mode: str | None,
    voice_id: str | None,
) -> bool:
    """Áp voice_mode và voice_id theo luật của PATCH: clone, clone_per_line thì voice_id về null; voice_id
    khác null mà không gửi voice_mode thì chuyển sang voice. Trả True khi giọng của nhân vật đổi."""
    before = (speaker.voice_mode, speaker.voice_id)
    mode = voice_mode if "voice_mode" in fields_set and voice_mode is not None else speaker.voice_mode
    new_voice = speaker.voice_id
    if "voice_id" in fields_set:
        new_voice = voice_id
        if voice_id is not None and "voice_mode" not in fields_set:
            mode = VoiceMode.VOICE.value
    if mode != VoiceMode.VOICE.value:
        new_voice = None
    if new_voice is not None and new_voice != speaker.voice_id:
        load_voice(db, user, new_voice)  # 404 VOICE_NOT_FOUND khi không phải giọng có sẵn hay của mình
    speaker.voice_mode = mode
    speaker.voice_id = new_voice
    return (speaker.voice_mode, speaker.voice_id) != before


def _stale_tts_of(db: Session, job: Job, speaker: Speaker) -> tuple[int, list[Segment]]:
    """Mọi câu đã có giọng của nhân vật bị tts.stale=true. Trả (số câu đã có giọng, câu vừa đổi)."""
    segments = _speaker_segments(db, job.id, speaker.label)
    with_tts = [seg for seg in segments if segment_has_tts(seg)]
    changed = mark_tts_stale(with_tts)
    if with_tts:
        mark_outputs_stale(job)
    return len(with_tts), changed


def _emit_segments(
    db: Session, job: Job, segments: Sequence[Segment], fields: Sequence[str], *, task_id: str | None = None
) -> None:
    if not segments:
        return
    db.flush()
    for out in segments_out(db, job, segments):
        events.segment_updated(
            job.id,
            segment_id=out.id,
            fields=list(fields),
            segment=segment_event_payload(out),
            task_id=task_id,
            after_commit=db,
        )


def _emit_speaker(db: Session, job: Job, speaker: Speaker, fields: Sequence[str], affected: int) -> None:
    events.speaker_updated(
        job.id,
        speaker_id=api_speaker_id(speaker.label),
        fields=list(fields),
        affected_segments=affected,
        speaker=speaker_payload(job.id, speaker),
        after_commit=db,
    )


def _sample_invalid(reason: str, **details: Any) -> ApiError:
    return ApiError("VOICE_SAMPLE_INVALID", details={"reason": reason, **details})


def _merge_intervals(intervals: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    merged: list[tuple[float, float]] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1] + _SPAN_EPS:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _check_spans(db: Session, job_id: str, label: str, spans: Sequence[Span]) -> None:
    """Span phải nằm trong câu của chính nhân vật (các câu liền nhau được nối) và không chồng lời người khác:
    sai thì 422 VOICE_SAMPLE_INVALID (reason span_outside_speaker, span_overlaps_other)."""
    rows = db.execute(
        select(Segment.speaker_label, Segment.start_sec, Segment.end_sec).where(Segment.job_id == job_id)
    ).all()
    own = _merge_intervals([(float(s), float(e)) for lbl, s, e in rows if lbl == label])
    others = [(float(s), float(e)) for lbl, s, e in rows if lbl != label]
    for n, span in enumerate(spans):
        if not any(start - _SPAN_EPS <= span.start and span.end <= end + _SPAN_EPS for start, end in own):
            raise _sample_invalid("span_outside_speaker", span_index=n)
        for start, end in others:
            if min(span.end, end) - max(span.start, start) > _SPAN_EPS:
                raise _sample_invalid("span_overlaps_other", span_index=n)


def _ref_text_for(segments: Sequence[Segment], spans: Sequence[Span]) -> str | None:
    """Lời mẫu khi mỗi span trùng trọn một câu của nhân vật, nối theo thứ tự span; không thì None."""
    texts: list[str] = []
    for span in spans:
        match = next(
            (
                seg
                for seg in segments
                if abs(float(seg.start_sec) - span.start) <= _SPAN_EPS
                and abs(float(seg.end_sec) - span.end) <= _SPAN_EPS
            ),
            None,
        )
        if match is None or not match.text.strip():
            return None
        texts.append(match.text.strip())
    return " ".join(texts) if texts else None


def _ref_lang(job: Job) -> str | None:
    if job.source_lang in ("en", "zh"):
        return job.source_lang
    return job.detected_lang


def _ensure_not_silent(path: FsPath) -> None:
    try:
        peak = max_volume_db(path)
    except AudioToolError as exc:
        raise _sample_invalid("unreadable") from exc
    if peak <= SILENCE_MAX_VOLUME_DB:
        raise _sample_invalid("silent", max_volume_db=None if peak == float("-inf") else round(peak, 1))


def _staging_path(job_id: str, label: str, suffix: str) -> FsPath:
    """File tạm trong refs/ (cùng ổ với đích để os.replace nguyên tử)."""
    directory = refs_dir(job_id)
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f".{label}.{suffix}"


async def _read_selection(request: Request) -> RefAudioSelection:
    body = await request.body()
    if len(body) > _REF_JSON_MAX_BYTES:
        raise ApiError("FILE_TOO_LARGE", details={"max_bytes": _REF_JSON_MAX_BYTES})
    try:
        data = json.loads(body or b"null")
    except ValueError:
        raise RequestValidationError(
            [{"type": "json_invalid", "loc": ("body",), "msg": "JSON không hợp lệ", "input": None}]
        ) from None
    try:
        return RefAudioSelection.model_validate(data)
    except ValidationError as exc:
        errors = [{**error, "loc": ("body", *error.get("loc", ()))} for error in exc.errors()]
        raise RequestValidationError(errors) from None


def _selection_spans(
    db: Session, job: Job, speaker: Speaker, selection: RefAudioSelection
) -> tuple[list[Span], list[Segment]]:
    """Quy đổi lựa chọn JSON thành spans (segment_ids: theo start, end của câu) và kiểm hợp lệ."""
    own = _speaker_segments(db, job.id, speaker.label)
    if selection.segment_ids is not None:
        wanted = {value: parse_segment_id(value) for value in selection.segment_ids}
        idxs = [idx for idx in wanted.values() if idx is not None]
        found = {
            seg.idx: seg
            for seg in db.scalars(
                select(Segment).where(Segment.job_id == job.id, Segment.idx.in_(idxs))
            ).all()
        }
        missing = [value for value, idx in wanted.items() if idx is None or idx not in found]
        if missing:
            raise ApiError("SEGMENT_NOT_FOUND", details={"segment_ids": missing})
        foreign = [value for value, idx in wanted.items() if found[idx].speaker_label != speaker.label]  # type: ignore[index]
        if foreign:
            raise _sample_invalid("segment_other_speaker", segment_ids=foreign)
        chosen = [found[idx] for idx in idxs]  # giữ thứ tự người dùng chọn
        spans = [Span(float(seg.start_sec), float(seg.end_sec)) for seg in chosen]
    else:
        assert selection.spans is not None
        spans = [Span(float(span.start), float(span.end)) for span in selection.spans]
    _check_spans(db, job.id, speaker.label, spans)
    return spans, own


def _check_total(total: float) -> None:
    settings = get_settings()
    if total < settings.REF_AUDIO_MIN_SEC - 1e-6 or total > settings.REF_AUDIO_MAX_SEC + 1e-6:
        raise _sample_invalid(
            "duration",
            duration=round(total, 2),
            min_sec=settings.REF_AUDIO_MIN_SEC,
            max_sec=settings.REF_AUDIO_MAX_SEC,
        )


# =====================================================================================================
# Endpoint
# =====================================================================================================
@router.get(
    "/jobs/{job_id}/speakers",
    response_model=SpeakerList,
    summary="Liệt kê nhân vật của job cùng mẫu giọng tham chiếu và giọng được gán",
    responses=error_responses(401, 404),
)
def list_speakers(job: OwnedJob, db: DbSession) -> SpeakerList:
    """Không phân trang; items rỗng trước khâu diarize. relation null cho tới khi address_suggest xong."""
    return SpeakerList(items=[speaker_out(job.id, sp) for sp in job_speakers(db, job.id)])


@router.post(
    "/jobs/{job_id}/speakers/merge",
    response_model=SpeakerMergeResponse,
    summary="Gộp các nhân vật bị tách nhầm vào một nhân vật",
    responses=error_responses(400, 401, 404, 409),
)
def merge_speakers(job: OwnedJob, db: DbSession, body: SpeakerMergeRequest) -> SpeakerMergeResponse:
    """Một transaction: câu của nhân vật nguồn chuyển sang target (version tăng, câu đã có giọng tts.stale),
    xoá dòng speaker nguồn và refs/SPK_n.wav (sau commit); ma trận (nếu có) bỏ ô của nguồn, addressee trỏ tới
    nguồn chuyển sang target, version tăng; job đã dịch thì câu của các cặp bị ảnh hưởng translation.stale.
    Phát speaker.updated (target và từng nguồn với speaker null), address_matrix.updated, segment.updated."""
    job = _locked_job(db, job)
    target = _speaker(db, job.id, body.target_id)
    sources: list[Speaker] = []
    missing: list[str] = []
    for value in body.source_ids:
        label = parse_speaker_id(value)
        found = db.get(Speaker, (job.id, label)) if label is not None else None
        if found is None:
            missing.append(value)
        else:
            sources.append(found)
    if missing:
        raise ApiError("SPEAKER_NOT_FOUND", details={"speaker_ids": missing})
    ensure_speakers_editable(job)

    source_labels = {sp.label for sp in sources}
    translated = translate_done(job)
    all_segments = list(
        db.scalars(select(Segment).where(Segment.job_id == job.id).order_by(Segment.start_sec, Segment.idx))
    )
    changed: dict[int, Segment] = {}
    field_map: dict[int, set[str]] = {}
    moved = 0
    for seg in all_segments:
        fields: set[str] = set()
        if seg.speaker_label in source_labels:
            seg.speaker_label = target.label
            fields.add("speaker")
            moved += 1
            if segment_has_tts(seg) and not seg.tts_stale:
                seg.tts_stale = True
                fields.add("tts")
        if to_label(seg.addressee) in source_labels:
            seg.addressee = target.label
            fields.add("addressee")
        if fields:
            if translated and seg.vi is not None and not seg.vi_stale:
                seg.vi_stale = True
                fields.add("translation.stale")
            seg.version = int(seg.version or 1) + 1
            changed[seg.idx] = seg
            field_map[seg.idx] = fields
    if any("tts" in fields for fields in field_map.values()):
        mark_outputs_stale(job)
    db.flush()

    matrix = db.get(JobAddressMatrix, job.id)
    if matrix is not None:
        matrix.cells = [
            cell
            for cell in (matrix.cells or [])
            if to_label(cell.get("from")) not in source_labels
            and to_label(cell.get("to")) not in source_labels
        ]
        for attr in ("self_terms", "suggested_self_terms"):
            terms = dict(getattr(matrix, attr) or {})
            setattr(
                matrix,
                attr,
                {key: value for key, value in terms.items() if to_label(key) not in source_labels},
            )
        matrix.version = int(matrix.version or 1) + 1

    removed_ids = [api_speaker_id(sp.label) for sp in sources]
    removed_files = [ref_audio_path(job.id, sp.label) for sp in sources]
    for sp in sources:
        db.delete(sp)
    db.flush()
    recount_speaker(db, target)
    bump_data_version(job)
    db.flush()

    for out in segments_out(db, job, list(changed.values())):
        events.segment_updated(
            job.id,
            segment_id=out.id,
            fields=sorted(field_map[out.idx]),
            segment=segment_event_payload(out),
            after_commit=db,
        )
    _emit_speaker(db, job, target, ["segment_count", "total_speech"], moved)
    for removed in removed_ids:
        events.speaker_updated(
            job.id, speaker_id=removed, fields=["merged"], affected_segments=0, speaker=None, after_commit=db
        )
    if matrix is not None:
        current = matrix_out(db, job, matrix)
        stale_ids = [segment_id(idx) for idx, fields in field_map.items() if "translation.stale" in fields]
        events.address_matrix_updated(
            job.id,
            reason="edited",
            version=current.version,
            status=current.status,
            approved_version=current.approved_version,
            stale_segments=sorted(stale_ids),
            matrix=current.model_dump(mode="json", by_alias=True),
            after_commit=db,
        )

    def _remove_refs() -> None:
        for path in removed_files:
            with contextlib.suppress(FileNotFoundError):
                path.unlink()

    run_after_commit(db, _remove_refs)
    response = SpeakerMergeResponse(
        target=speaker_out(job.id, target), removed_ids=removed_ids, affected_segments=moved
    )
    db.commit()
    return response


def _load_segments(db: Session, job: Job, values: Sequence[str]) -> list[Segment]:
    """Câu theo id API, giữ thứ tự gửi; id sai dạng hay không thuộc job: 404 SEGMENT_NOT_FOUND."""
    wanted = {value: parse_segment_id(value) for value in values}
    idxs = [idx for idx in wanted.values() if idx is not None]
    found = {
        seg.idx: seg
        for seg in db.scalars(select(Segment).where(Segment.job_id == job.id, Segment.idx.in_(idxs))).all()
    }
    missing = [value for value, idx in wanted.items() if idx is None or idx not in found]
    if missing:
        raise ApiError("SEGMENT_NOT_FOUND", details={"segment_ids": missing})
    return [found[idx] for idx in idxs]


def _apply_edit(
    db: Session, job: Job, segments: Sequence[Segment], target: Speaker, result: EditResult
) -> list[Speaker]:
    """Chuyển câu sang target, xoá nhân vật hết câu, cắt lại mẫu khi cần. Trả nhân vật cũ còn lại."""
    moved_from: dict[str, list[Segment]] = {}
    for seg in segments:
        if seg.speaker_label is not None and seg.speaker_label != target.label:
            moved_from.setdefault(seg.speaker_label, []).append(seg)
    old = move_segments(db, job, segments, target.label, result)
    drop_empty_speakers(db, job, old, target.label, result)
    removed = {sp.label for sp in result.removed}
    survivors = [
        sp for label in sorted(old - removed) if (sp := db.get(Speaker, (job.id, label))) is not None
    ]
    ref_lang = _ref_lang(job)
    for sp in survivors:
        if ref_needs_recut(sp, moved_from.get(sp.label, [])):
            recut_ref(db, job, sp, result, ref_lang)
    if ref_needs_recut(target, []):
        recut_ref(db, job, target, result, ref_lang)
    for sp in (target, *survivors):
        recount_speaker(db, sp)
    return survivors


def _finish_edit(
    db: Session, job: Job, target: Speaker, survivors: Sequence[Speaker], result: EditResult, *, created: bool
) -> SpeakerEditResponse:
    matrix = bump_matrix(db, job, result)
    bump_data_version(job)
    db.flush()
    for out in segments_out(db, job, list(result.segments.values())):
        events.segment_updated(
            job.id,
            segment_id=out.id,
            fields=sorted(result.fields[out.idx]),
            segment=segment_event_payload(out),
            after_commit=db,
        )
    counts = ["segment_count", "total_speech"]
    for sp in (target, *survivors):
        fields = (["created"] if created and sp is target else []) + counts
        if sp in result.ref_changed:
            fields.append("ref")
        moved = result.moved if sp is target else 0
        _emit_speaker(db, job, sp, fields, moved)
    removed_ids = [api_speaker_id(sp.label) for sp in result.removed]
    for removed in removed_ids:
        events.speaker_updated(
            job.id, speaker_id=removed, fields=["merged"], affected_segments=0, speaker=None, after_commit=db
        )
    if matrix is not None:
        current = matrix_out(db, job, matrix)
        stale_ids = [
            segment_id(idx) for idx, fields in result.fields.items() if "translation.stale" in fields
        ]
        events.address_matrix_updated(
            job.id,
            reason="edited",
            version=current.version,
            status=current.status,
            approved_version=current.approved_version,
            stale_segments=sorted(stale_ids),
            matrix=current.model_dump(mode="json", by_alias=True),
            after_commit=db,
        )
    files = list(result.removed_files)

    def _remove_refs() -> None:
        for path in files:
            with contextlib.suppress(FileNotFoundError):
                path.unlink()

    run_after_commit(db, _remove_refs)
    response = SpeakerEditResponse(
        speaker=speaker_out(job.id, target), removed_ids=removed_ids, affected_segments=result.moved
    )
    db.commit()
    return response


@router.post(
    "/jobs/{job_id}/speakers/{speaker_id}/assign",
    response_model=SpeakerEditResponse,
    summary="Chuyển các câu đã chọn sang nhân vật này",
    responses=error_responses(400, 401, 404, 409),
)
def assign_segments(
    job: OwnedJob, db: DbSession, speaker_id: SpeakerId, body: SpeakerAssignRequest
) -> SpeakerEditResponse:
    """Một transaction, cùng luật với merge (docs/adr/1005): câu chuyển sang nhân vật (version tăng, câu đã
    có giọng tts.stale, job đã dịch thì translation.stale), nhân vật cũ hết câu bị xoá, mẫu auto của nhân vật
    cũ có câu vừa chuyển đi được cắt lại; ma trận (nếu có) tăng version. Câu đã thuộc nhân vật này được bỏ
    qua."""
    job = _locked_job(db, job)
    ensure_speakers_editable(job)
    target = _speaker(db, job.id, speaker_id)
    segments = _load_segments(db, job, body.segment_ids)
    result = EditResult()
    survivors = _apply_edit(db, job, segments, target, result)
    return _finish_edit(db, job, target, survivors, result, created=False)


@router.post(
    "/jobs/{job_id}/speakers/split",
    response_model=SpeakerEditResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Tách các câu đã chọn thành một nhân vật mới",
    responses=error_responses(400, 401, 404, 409),
)
def split_speaker(job: OwnedJob, db: DbSession, body: SpeakerSplitRequest) -> SpeakerEditResponse:
    """Tạo nhân vật SPK_<lớn nhất + 1> (tên body.name hoặc “Nhân vật n+1”, giọng theo
    options.tts.default_voice như khâu diarize) rồi chuyển các câu sang như assign. Mẫu giọng auto cắt từ câu
    của nhân vật mới (câu không chồng lời người khác, dài nhất trước, tối đa 10 giây); dưới 3 giây lời thì
    chưa có mẫu (ref.duration 0)."""
    job = _locked_job(db, job)
    ensure_speakers_editable(job)
    segments = _load_segments(db, job, body.segment_ids)
    label = next_label(db, job.id)
    voice_mode, voice_id = default_voice(job)
    target = Speaker(
        job_id=job.id,
        label=label,
        name=body.name or default_speaker_name(label),
        relation=None,
        gender=None,
        voice_mode=voice_mode,
        voice_id=voice_id,
        ref_audio=ref_audio_rel(label),
        ref_spans=[],
        ref_duration=0.0,
        ref_text=None,
        ref_lang=None,
        ref_source=RefSource.AUTO.value,
        segment_count=0,
        total_speech=0.0,
    )
    db.add(target)
    db.flush()
    result = EditResult()
    survivors = _apply_edit(db, job, segments, target, result)
    return _finish_edit(db, job, target, survivors, result, created=True)


@router.post(
    "/jobs/{job_id}/speakers/confirm",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=SpeakerConfirmResponse,
    summary="Lưu tên và giọng của mọi nhân vật rồi chạy gợi ý xưng hô (address_suggest)",
    responses=error_responses(400, 401, 404, 409, 422, 503),
)
def confirm_speakers(
    job: OwnedJob, user: CurrentUser, db: DbSession, body: SpeakerConfirmRequest | None = None
) -> SpeakerConfirmResponse:
    """409 JOB_NOT_AWAITING_SPEAKERS; 409 TASK_ALREADY_PENDING (address_suggest trước chưa xong,
    details.task_ids); 404 SPEAKER_NOT_FOUND, VOICE_NOT_FOUND; 422 SPEAKER_VOICE_MISSING details {"speakers":
    [{speaker_id, name}]} (voice mà voice_id null, hoặc clone/clone_per_line chưa có refs/SPK_n.wav); 503
    GPU_UNAVAILABLE. Tạo hoặc giữ job_address_matrix với status suggesting (gọi lại: ô edited và tự xưng đã
    sửa được giữ). Lỗi thì không lưu gì."""
    job = _locked_job(db, job)
    if job.status != JobStatus.AWAITING_SPEAKERS.value:
        raise ApiError("JOB_NOT_AWAITING_SPEAKERS", details={"status": job.status})
    ensure_no_pending_tasks(db, job.id, actions=[TaskAction.ADDRESS_SUGGEST])
    items = body.speakers if body is not None else []
    speakers = {sp.label: sp for sp in job_speakers(db, job.id)}
    targets: list[tuple[Speaker, Any]] = []
    for item in items:
        label = parse_speaker_id(item.id)
        if label is None or label not in speakers:
            raise ApiError("SPEAKER_NOT_FOUND", details={"speaker_id": item.id})
        targets.append((speakers[label], item))

    for sp, item in targets:
        fields: list[str] = []
        if "name" in item.model_fields_set and item.name is not None and item.name != sp.name:
            sp.name = item.name
            fields.append("name")
        voice_changed = _apply_voice(
            db,
            user,
            sp,
            fields_set=set(item.model_fields_set),
            voice_mode=item.voice_mode,
            voice_id=item.voice_id,
        )
        affected = 0
        if voice_changed:
            fields.extend(_VOICE_FIELDS)
            affected, stale = _stale_tts_of(db, job, sp)
            _emit_segments(db, job, stale, ["tts"])
        if fields:
            _emit_speaker(db, job, sp, fields, affected)

    without_voice = [sp for sp in speakers.values() if not speaker_has_voice(job.id, sp)]
    if without_voice:
        raise ApiError(
            "SPEAKER_VOICE_MISSING",
            details={
                "speakers": [
                    {
                        "speaker_id": api_speaker_id(sp.label),
                        "name": sp.name or default_speaker_name(sp.label),
                    }
                    for sp in without_voice
                ]
            },
        )

    matrix = db.get(JobAddressMatrix, job.id)
    if matrix is None:
        matrix = JobAddressMatrix(
            job_id=job.id,
            status=MatrixStatus.SUGGESTING.value,
            version=1,
            self_terms={},
            suggested_self_terms={},
            cells=[],
        )
        db.add(matrix)
    else:
        matrix.status = MatrixStatus.SUGGESTING.value
    bump_data_version(job)
    db.flush()
    queued = create_single_task(db, job, TaskAction.ADDRESS_SUGGEST, [], {}, user)
    matrix.suggest_task_id = queued.task_id
    db.flush()
    response = SpeakerConfirmResponse(
        job_id=job.id,
        task=ConfirmTask(
            task_id=queued.task_id,
            status=queued.task.status,  # type: ignore[arg-type]
            queue_position=queued.queue_position,
            eta_hint=queued.eta_hint,
        ),
        address_matrix=matrix_brief(matrix),
    )
    db.commit()
    return response


@router.patch(
    "/jobs/{job_id}/speakers/{speaker_id}",
    response_model=SpeakerUpdated,
    summary="Đổi tên hoặc chọn giọng cho nhân vật (clone, clone_per_line hoặc voice)",
    responses=error_responses(400, 401, 404, 409),
)
def patch_speaker(
    job: OwnedJob, user: CurrentUser, db: DbSession, speaker_id: SpeakerId, body: SpeakerPatch
) -> SpeakerUpdated:
    """voice_mode clone hoặc clone_per_line thì voice_id về null; voice_id khác null phải là giọng có sẵn hoặc
    của người gọi (404 VOICE_NOT_FOUND); gửi voice_id mà không gửi voice_mode thì chuyển sang voice. Đổi giọng
    làm câu đã có giọng của nhân vật tts.stale=true (affected_segments); job completed thì outputs_stale=true.
    Phát speaker.updated."""
    job = _locked_job(db, job)
    sp = _speaker(db, job.id, speaker_id)
    ensure_speakers_editable(job)
    fields: list[str] = []
    if "name" in body.model_fields_set and body.name is not None and body.name != sp.name:
        sp.name = body.name
        fields.append("name")
    affected = 0
    if _apply_voice(
        db,
        user,
        sp,
        fields_set=set(body.model_fields_set),
        voice_mode=body.voice_mode,
        voice_id=body.voice_id,
    ):
        fields.extend(_VOICE_FIELDS)
        affected, stale = _stale_tts_of(db, job, sp)
        _emit_segments(db, job, stale, ["tts"])
    if fields:
        bump_data_version(job)
        _emit_speaker(db, job, sp, fields, affected)
    db.flush()
    response = speaker_updated_out(job.id, sp, affected)
    db.commit()
    return response


@router.get(
    "/jobs/{job_id}/speakers/{speaker_id}/ref-audio",
    response_class=Response,
    summary="Nghe mẫu giọng tham chiếu cắt từ phim của nhân vật",
    responses={**_AUDIO_RESPONSES, **error_responses(401, 404)},
)
def get_ref_audio(request: Request, job: OwnedJob, db: DbSession, speaker_id: SpeakerId) -> Response:
    """Luôn trả mẫu clone refs/SPK_n.wav, kể cả khi voice_mode là voice. Chưa có file: 404 OUTPUT_NOT_FOUND.
    ETag dạng "spk_0-ref-auto-<8 ký tự băm nội dung>" (ADR 0845)."""
    sp = _speaker(db, job.id, speaker_id)
    path = ref_audio_path(job.id, sp.label)
    try:
        data = path.read_bytes()
    except OSError:
        raise ApiError("OUTPUT_NOT_FOUND") from None
    etag = content_etag(f"{api_speaker_id(sp.label)}-ref-{sp.ref_source}", data)
    return bytes_audio_response(request, data, etag=etag)


@router.put(
    "/jobs/{job_id}/speakers/{speaker_id}/ref-audio",
    response_model=SpeakerUpdated,
    summary="Thay mẫu giọng tham chiếu bằng đoạn khác trong phim hoặc file tải lên",
    openapi_extra={"requestBody": REF_AUDIO_REQUEST_BODY},
    responses=error_responses(400, 401, 404, 409, 413, 415, 422),
)
async def put_ref_audio(
    request: Request, job: OwnedJob, db: DbSession, speaker_id: SpeakerId
) -> SpeakerUpdated:
    """JSON (RefAudioSelection: đúng một trong spans, segment_ids) hoặc multipart file. ffmpeg trong tiến
    trình API (timeout 15 giây) cắt từ stems/vocals.wav, ghép, chuẩn hoá (24 kHz mono, tối đa 10 giây) rồi ghi
    đè refs/SPK_n.wav; ref.source manual hoặc upload. 413 FILE_TOO_LARGE (trên 10 MB), 415
    UNSUPPORTED_MEDIA_TYPE, 422 VOICE_SAMPLE_INVALID (details.reason: duration khi dưới 3 hoặc trên 15 giây,
    span_outside_speaker, span_overlaps_other, segment_other_speaker, silent, unreadable), 404
    SEGMENT_NOT_FOUND, 404 OUTPUT_NOT_FOUND khi job chưa có stems/vocals.wav. Nhân vật đang clone hoặc
    clone_per_line thì câu đã có giọng tts.stale=true (affected_segments)."""
    # Kiểm sớm, chưa khoá: không giữ khoá dòng jobs trong lúc nhận file và chạy ffmpeg.
    ensure_speakers_editable(job)
    sp = _speaker(db, job.id, speaker_id)
    label = sp.label
    settings = get_settings()
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    staging = _staging_path(job.id, label, "new.wav")
    upload_path: FsPath | None = None
    try:
        if content_type == "application/json":
            selection = await _read_selection(request)
            spans, own = _selection_spans(db, job, sp, selection)
            _check_total(sum(span.duration for span in spans))
            vocals = stems_vocals_path(job.id)
            if not vocals.is_file():
                raise ApiError("OUTPUT_NOT_FOUND", details={"file": "stems/vocals.wav"})
            try:
                duration = render_spans(vocals, spans, staging, max_sec=settings.VOICE_NORMALIZED_MAX_SEC)
            except AudioToolError as exc:
                raise RuntimeError(f"Không cắt được mẫu giọng của {label}: {exc}") from exc
            _ensure_not_silent(staging)
            total = sum(span.duration for span in spans)
            ref_text = (
                _ref_text_for(own, spans) if total <= settings.VOICE_NORMALIZED_MAX_SEC + _SPAN_EPS else None
            )
            source = RefSource.MANUAL.value
            stored_spans = [{"start": round(s.start, 2), "end": round(s.end, 2)} for s in spans]
            ref_lang = _ref_lang(job) if ref_text else None
        elif content_type == "multipart/form-data":
            form = await parse_multipart(
                request,
                files={
                    "file": FileField(
                        max_bytes=settings.voice_sample_max_bytes,
                        dest=lambda ext: _staging_path(job.id, label, f"upload.{ext}"),
                        allowed_exts=frozenset(VOICE_UPLOAD_EXTENSIONS),
                    )
                },
                texts={},
                max_total_bytes=settings.voice_sample_max_bytes + _MULTIPART_OVERHEAD_BYTES,
            )
            received = form.files.get("file")
            if received is None or received.path is None:
                raise RequestValidationError(
                    [{"type": "missing", "loc": ("body", "file"), "msg": "Field required", "input": None}]
                )
            upload_path = received.path
            try:
                original = probe_duration(upload_path)
            except AudioToolError as exc:
                raise _sample_invalid("unreadable") from exc
            _check_total(original)
            try:
                duration = transcode_sample(upload_path, staging, max_sec=settings.VOICE_NORMALIZED_MAX_SEC)
            except AudioToolError as exc:
                raise _sample_invalid("unreadable") from exc
            _ensure_not_silent(staging)
            ref_text = None
            ref_lang = None
            source = RefSource.UPLOAD.value
            stored_spans = []
        else:
            raise ApiError(
                "UNSUPPORTED_MEDIA_TYPE",
                details={
                    "content_type": content_type,
                    "accepted": ["application/json", "multipart/form-data"],
                },
            )

        job = _locked_job(db, job)
        ensure_speakers_editable(job)
        sp = _speaker(db, job.id, speaker_id)
        os.replace(staging, ref_audio_path(job.id, label))
    finally:
        for leftover in (staging, upload_path):
            if leftover is not None:
                with contextlib.suppress(FileNotFoundError):
                    leftover.unlink()

    sp.ref_audio = ref_audio_rel(label)
    sp.ref_spans = stored_spans
    sp.ref_duration = round(duration, 2)
    sp.ref_source = source
    sp.ref_text = ref_text
    sp.ref_lang = ref_lang
    affected = 0
    if sp.voice_mode in (VoiceMode.CLONE.value, VoiceMode.CLONE_PER_LINE.value):
        affected, stale = _stale_tts_of(db, job, sp)
        _emit_segments(db, job, stale, ["tts"])
    bump_data_version(job)
    db.flush()
    _emit_speaker(db, job, sp, ["ref"], affected)
    response = speaker_updated_out(job.id, sp, affected)
    db.commit()
    return response


@router.post(
    "/jobs/{job_id}/speakers/{speaker_id}/save-as-voice",
    status_code=status.HTTP_201_CREATED,
    response_model=VoiceOut,
    summary="Lưu đoạn mẫu của nhân vật thành giọng trong thư viện để dùng lại",
    responses={
        201: {
            "description": "Đã tạo giọng",
            "headers": {
                "Location": {"description": "/api/v1/voices/{voice_id}", "schema": {"type": "string"}}
            },
        },
        **error_responses(400, 401, 404, 409, 422, 507),
    },
)
def save_speaker_as_voice(
    response: Response,
    job: OwnedJob,
    user: CurrentUser,
    db: DbSession,
    speaker_id: SpeakerId,
    body: SaveAsVoiceRequest,
) -> VoiceOut:
    """Chép refs/SPK_n.wav sang /data/voices/{voice_id}.wav (cắt về tối đa 10 giây), gender từ
    relation.gender, ref_text khi mẫu gồm trọn các câu của nhân vật và không dài quá 10 giây, consent_note do
    server điền. 409 JOB_ARCHIVED; 422 VOICE_SAMPLE_INVALID (reason too_short khi mẫu ngắn hơn 5 giây, missing
    khi chưa có file mẫu); 507 DISK_FULL. Nhận job ở mọi trạng thái sau diarize (ADR 0846). Không tốn
    credit."""
    if job.archived:
        raise ApiError("JOB_ARCHIVED")
    sp = _speaker(db, job.id, speaker_id)
    source_path = ref_audio_path(job.id, sp.label)
    if not source_path.is_file():
        raise _sample_invalid("missing")
    try:
        ref_duration = probe_duration(source_path)
    except AudioToolError as exc:
        raise _sample_invalid("unreadable") from exc
    if ref_duration < SAVE_AS_VOICE_MIN_SEC - 1e-6:
        raise _sample_invalid("too_short", duration=round(ref_duration, 2), min_sec=SAVE_AS_VOICE_MIN_SEC)
    require_free_disk()

    settings = get_settings()
    max_sec = settings.VOICE_NORMALIZED_MAX_SEC
    ref_text: str | None = None
    if ref_duration <= max_sec + _SPAN_EPS:
        if sp.ref_text and sp.ref_text.strip():
            ref_text = sp.ref_text.strip()
        elif sp.ref_source != RefSource.UPLOAD.value:
            spans = [
                Span(float(item["start"]), float(item["end"]))
                for item in (sp.ref_spans or [])
                if isinstance(item, dict) and "start" in item and "end" in item
            ]
            ref_text = _ref_text_for(_speaker_segments(db, job.id, sp.label), spans) if spans else None

    voice_id = unique_id(db, Voice)
    out_path = voice_audio_path(voice_id)
    try:
        duration = transcode_sample(source_path, out_path, max_sec=max_sec)
    except AudioToolError as exc:
        raise _sample_invalid("unreadable") from exc
    gender = (sp.relation or {}).get("gender") if isinstance(sp.relation, dict) else None
    today = utcnow().astimezone(VN_TZ)
    voice = Voice(
        id=voice_id,
        owner_id=user.id,
        name=body.name,
        gender=gender if gender in ("male", "female") else None,
        audio_path=voice_audio_rel(voice_id),
        duration=round(duration, 2),
        ref_text=ref_text,
        source_type=VoiceSourceType.SPEAKER.value,
        source_job_id=job.id,
        source_speaker_label=sp.label,
        consent_note=f"Lưu từ {job.title} ngày {today:%d/%m/%Y}, mẫu cắt từ video của chính người dùng",
    )
    db.add(voice)
    try:
        db.flush()
        db.refresh(voice, ["created_at"])
        result = VoiceOut(
            id=voice.id,
            is_builtin=False,
            name=voice.name,
            gender=voice.gender,  # type: ignore[arg-type]
            duration=voice.duration,
            ref_text=voice.ref_text,
            source=VoiceSourceSpeaker(job_id=job.id, speaker_id=api_speaker_id(sp.label)),
            consent_note=voice.consent_note,
            created_at=voice.created_at,
        )
        db.commit()
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            out_path.unlink()
        raise
    response.headers["Location"] = f"/api/v1/voices/{voice_id}"
    return result
