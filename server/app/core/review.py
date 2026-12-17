"""Dữ liệu duyệt của job: câu thoại, nhân vật, ma trận xưng hô (Hợp đồng API: Schema Segment, Schema Speaker,
Trạng thái cho phép sửa, Ma trận xưng hô).

Module dùng chung cho router segments, speakers, address và cho phần nhập kết quả tác vụ lẻ (orchestrator,
jobfile_sync) để mọi nơi trả cùng một dạng:

- `segments_out` / `segment_out`: dòng `segments` -> `Segment` của API (flags tính khi đọc: too_long,
  too_short theo số âm tiết của vi so với vi_max_syllables/vi_min_syllables, overlap, low_confidence;
  address_mismatch, speaker_conflict là cột; speaker_conflict false ở câu giữ tiếng gốc).
  `segment_event_payload` cho segment.updated. Ngân sách âm tiết (ADR 0993):
  `length_budget`, `syllable_budget_of`; số âm tiết đếm bằng dubcore.translate.budget.count_syllables (cùng
  luật với khâu dịch và trang Duyệt phụ đề).
- `speaker_out`: dòng `speakers` -> `Speaker` (tên mặc định “Nhân vật n+1”).
- `matrix_out`: dòng `job_address_matrix` -> `AddressMatrix` (cells đủ mọi cặp, line_count đếm trực tiếp từ
  segments nên luôn đúng sau khi gộp nhân vật).
- Kiểm trạng thái cho phép sửa: `ensure_speakers_editable`, `ensure_segments_editable`.
- Đánh dấu stale: `mark_tts_stale`, `mark_translation_stale`; `bump_data_version` sau mọi lần ghi để runner
  xuất lại job.json.

Quy ước lưu trữ: CSDL lưu nhãn nhân vật "SPK_n" (speakers.label, segments.speaker_label, segments.addressee,
job_address_matrix.cells[].from/to, self_terms); API dùng "spk_n". `to_label` và `to_api_ref` đổi qua lại và
chấp nhận cả hai dạng khi đọc (an toàn với dữ liệu do runner ghi).
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any

from fastapi import Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.enums import JobStatus, MatrixStatus, StageName, StageStatus, VoiceMode
from app.core.job_views import api_speaker_reason
from app.core.storage import ref_audio_path, resolve_in_job
from app.db.models import Job, JobAddressMatrix, JobStage, Segment, Speaker
from app.errors import ApiError
from app.ids import is_speaker_label, segment_id, speaker_id
from app.schemas.address import AddressCell, AddressMatrix, AddressSpeaker
from app.schemas.segments import Segment as SegmentOut
from app.schemas.segments import (
    SegmentFlags,
    SegmentReview,
    SegmentTranslation,
    SegmentTts,
    SegmentTtsVerify,
    Word,
)
from app.schemas.speakers import AddressMatrixBrief, SpeakerRef, SpeakerRelation, SpeakerUpdated, TimeSpan
from app.schemas.speakers import Speaker as SpeakerOut

__all__ = [
    "ADDRESSEE_ALL",
    "DEFAULT_SELF_TERM",
    "LOW_CONFIDENCE_THRESHOLD",
    "bump_data_version",
    "bytes_audio_response",
    "compute_vi_max_chars",
    "length_budget",
    "syllable_budget_of",
    "default_speaker_name",
    "ensure_segments_editable",
    "ensure_speakers_editable",
    "job_speakers",
    "mark_outputs_stale",
    "mark_translation_stale",
    "mark_tts_stale",
    "matrix_brief",
    "matrix_cells",
    "matrix_out",
    "segment_event_payload",
    "segment_has_tts",
    "segment_out",
    "segments_out",
    "speaker_has_voice",
    "speaker_out",
    "speaker_payload",
    "speaker_updated_out",
    "to_api_ref",
    "to_label",
    "translate_done",
]

ADDRESSEE_ALL = "all"
DEFAULT_SELF_TERM = "tôi"
LOW_CONFIDENCE_THRESHOLD = 0.6
DEFAULT_MAX_CHARS_PER_SECOND = 17.0
# Dung sai của lớp thời lượng (stages.tts.duration.tolerance, mặc định 5 % khe): giọng dài hơn khe quá mức này
# sau khi dùng hết ngân sách tăng tốc thì flags.too_long.
VOICE_OVERFLOW_TOLERANCE = 0.05
# Mốc thời gian của API có 2 chữ số thập phân; so chồng lấn với dung sai nửa centi-giây.
_TIME_EPS = 0.005

_BUSY_STATUSES = frozenset({JobStatus.QUEUED.value, JobStatus.RUNNING.value})
_SPEAKER_RE = re.compile(r"^(?:SPK|spk)_(0|[1-9]\d{0,3})$")


# =====================================================================================================
# Nhãn nhân vật
# =====================================================================================================
def to_label(value: object) -> str | None:
    """ "spk_1" hoặc "SPK_1" -> "SPK_1"; "all" -> "all"; giá trị khác -> None."""
    if not isinstance(value, str):
        return None
    if value == ADDRESSEE_ALL:
        return ADDRESSEE_ALL
    match = _SPEAKER_RE.fullmatch(value)
    return f"SPK_{match.group(1)}" if match else None


def to_api_ref(value: object) -> str | None:
    """Nhãn trong CSDL ("SPK_1", "all") -> id API ("spk_1", "all"); giá trị lạ -> None."""
    label = to_label(value)
    if label is None or label == ADDRESSEE_ALL:
        return label
    return speaker_id(label)


def default_speaker_name(label: str) -> str:
    """Tên mặc định của nhân vật: SPK_2 -> “Nhân vật 3”."""
    return f"Nhân vật {int(label.split('_', 1)[1]) + 1}"


# =====================================================================================================
# Trạng thái cho phép sửa
# =====================================================================================================
def translate_done(job: Job) -> bool:
    """Job đã qua khâu translate (done, hoặc skipped khi import có sẵn vi)."""
    for stage in job.stages:
        if stage.stage == StageName.TRANSLATE.value:
            return stage.status in (StageStatus.DONE.value, StageStatus.SKIPPED.value)
    return False


def ensure_speakers_editable(job: Job) -> None:
    """PATCH speaker, PUT ref-audio, merge, PUT ma trận: job archived thì 409 JOB_ARCHIVED; queued hoặc
    running (kể cả đã gửi cancel mà tiến trình con chưa dừng) thì 409 JOB_NOT_REVIEWABLE."""
    if job.archived:
        raise ApiError("JOB_ARCHIVED")
    if job.status in _BUSY_STATUSES:
        raise ApiError("JOB_NOT_REVIEWABLE", details={"status": job.status})


def ensure_segments_editable(job: Job) -> None:
    """PATCH segment, retranslate, shorten, synthesize: như ensure_speakers_editable, thêm điều kiện job đã
    qua translate; awaiting_speakers (hoặc job dừng trước translate) trả 409 JOB_NOT_REVIEWABLE với
    details.reason translate_pending."""
    ensure_speakers_editable(job)
    if job.status == JobStatus.AWAITING_SPEAKERS.value or not translate_done(job):
        raise ApiError("JOB_NOT_REVIEWABLE", details={"reason": "translate_pending"})


def bump_data_version(job: Job) -> None:
    """Dữ liệu duyệt đổi: runner sẽ xuất lại job.json trước khâu hoặc tác vụ kế tiếp."""
    job.data_version = int(job.data_version or 0) + 1


def mark_outputs_stale(job: Job) -> bool:
    """Job completed có chỉnh sửa sau lần mix gần nhất: outputs_stale=true. Trả True khi vừa đổi."""
    if job.status == JobStatus.COMPLETED.value and not job.outputs_stale:
        job.outputs_stale = True
        return True
    return False


# =====================================================================================================
# Segment
# =====================================================================================================
def max_chars_per_second(job: Job) -> float:
    translation = (job.options or {}).get("translation") or {}
    try:
        value = float(translation.get("max_chars_per_second", DEFAULT_MAX_CHARS_PER_SECOND))
    except (TypeError, ValueError):
        return DEFAULT_MAX_CHARS_PER_SECOND
    return value if value > 0 else DEFAULT_MAX_CHARS_PER_SECOND


def compute_vi_max_chars(start: float, end: float, max_cps: float) -> int:
    """round(duration × max_chars_per_second), duration làm tròn 10 ms trước; không nhỏ hơn 1 (cùng công thức
    dubcore.translate.core.vi_max_chars)."""
    duration = round(float(end) - float(start), 2)
    return max(1, int(round(duration * float(max_cps))))


def length_budget(job: Job) -> tuple[float, float]:
    """(sec_per_syllable, min_fill) của job: tốc độ nói của giọng TTS job dùng (stages.tts.duration của
    configs/pipeline.yaml sau profile DUB_PROFILE và preset options.tts.adapter) và
    options.translation.min_fill. Cấu hình không đọc được thì 0,24 giây mỗi âm tiết (ADR 0993)."""
    from dubcore.translate.budget import DEFAULT_SEC_PER_SYLLABLE, min_fill_of, resolve_sec_per_syllable

    from app.core.job_options import pipeline_config
    from app.settings import get_settings

    options = job.options or {}
    try:
        sps = resolve_sec_per_syllable(pipeline_config(), get_settings().DUB_PROFILE, options)
    except Exception:  # cấu hình hỏng không làm hỏng trang duyệt
        sps = DEFAULT_SEC_PER_SYLLABLE
    return sps, min_fill_of(options)


def syllable_budget_of(seg: Segment, budget: tuple[float, float]) -> tuple[int, int]:
    """(vi_min_syllables, vi_max_syllables): giá trị khâu translate đã lưu, NULL thì tính như khâu translate
    (dubcore.translate.budget.compute_syllable_budget: tối đa theo thời gian nói thật của câu gốc trong words
    và nhịp nói của hai ngôn ngữ, không vượt khe; tối thiểu theo thời gian nói và độ dài câu gốc)."""
    from dubcore.translate.budget import compute_syllable_budget, vi_min_syllables

    high, low = seg.vi_max_syllables, seg.vi_min_syllables
    if isinstance(high, int) and high > 0:
        if not (isinstance(low, int) and 0 < low <= high):
            low = vi_min_syllables(high, budget[1])
        return low, high
    doc = {
        "start": float(seg.start_sec),
        "end": float(seg.end_sec),
        "words": seg.words or [],
        "text": seg.text,
    }
    return compute_syllable_budget(doc, budget[0], budget[1])


def segment_has_tts(seg: Segment) -> bool:
    """Câu đã từng sinh giọng (tts khác null ở API)."""
    return seg.tts_status is not None or seg.tts_audio is not None


def _overlap_map(rows: Sequence[tuple[int, float, float]]) -> dict[int, bool]:
    """overlap của mọi câu: chồng thời gian với câu kề theo thứ tự start (mọi câu trước còn chưa kết thúc,
    hoặc câu ngay sau bắt đầu trước khi câu này kết thúc)."""
    ordered = sorted(rows, key=lambda row: (row[1], row[0]))
    result = dict.fromkeys((row[0] for row in ordered), False)
    max_end = -math.inf
    max_idx: int | None = None
    for idx, start, end in ordered:
        if max_idx is not None and start < max_end - _TIME_EPS:
            result[idx] = True
            result[max_idx] = True
        if end > max_end:
            max_end, max_idx = end, idx
    return result


def _timing_rows(db: Session, job_id: str) -> list[tuple[int, float, float]]:
    rows = db.execute(
        select(Segment.idx, Segment.start_sec, Segment.end_sec).where(Segment.job_id == job_id)
    ).all()
    return [(int(idx), float(start), float(end)) for idx, start, end in rows]


def _voice_too_long(seg: Segment) -> bool:
    if seg.tts_meta and seg.tts_meta.get("too_long") is True:
        return True
    if seg.tts_overflow_sec is None:
        return False
    slot = float(seg.end_sec) - float(seg.start_sec)
    return float(seg.tts_overflow_sec) > VOICE_OVERFLOW_TOLERANCE * slot


def _words(raw: object) -> list[Word]:
    words: list[Word] = []
    if not isinstance(raw, list):
        return words
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        try:
            words.append(Word(w=str(item["w"]), start=float(item["start"]), end=float(item["end"])))
        except (KeyError, TypeError, ValueError):
            continue
    return words


def _tts_file_exists(job_id: str, rel_path: str | None) -> bool:
    if not rel_path:
        return False
    try:
        return resolve_in_job(job_id, rel_path).is_file()
    except (OSError, ValueError):
        return False


def tts_verify_out(seg: Segment) -> SegmentTtsVerify | None:
    """tts_meta.verify của lần sinh được giữ (docs/adr/1014); khối hỏng thì coi như chưa nghe lại."""
    raw = (seg.tts_meta or {}).get("verify")
    if not isinstance(raw, Mapping):
        return None
    try:
        text = raw.get("asr_text")
        return SegmentTtsVerify(
            ok=bool(raw["ok"]),
            cer=round(float(raw["cer"]), 4),
            asr_text=text if isinstance(text, str) else None,
            attempts=int(raw.get("attempts") or 1),
        )
    except (KeyError, TypeError, ValueError):
        return None


def review_out(seg: Segment) -> SegmentReview | None:
    """segments.translation_review (docs/adr/1012); khối hỏng thì bỏ qua."""
    raw = seg.translation_review
    if not isinstance(raw, Mapping):
        return None
    try:
        return SegmentReview.model_validate(dict(raw))
    except ValueError:
        return None


def _tts_block(job_id: str, seg: Segment) -> SegmentTts | None:
    """Khối tts của câu; audio_url null khi file tts/{idx}.wav chưa có (hoặc đã bị dọn)."""
    if not segment_has_tts(seg):
        return None
    status = seg.tts_status or ("done" if seg.tts_audio else "pending")
    mode = seg.tts_duration_mode if seg.tts_duration_mode in (1, 2, 3) else None
    return SegmentTts(
        status=status,  # type: ignore[arg-type]
        stale=bool(seg.tts_stale),
        verify=tts_verify_out(seg),
        audio_url=(
            f"/api/v1/jobs/{job_id}/segments/{segment_id(seg.idx)}/audio?kind=tts"
            if _tts_file_exists(job_id, seg.tts_audio)
            else None
        ),
        duration=seg.tts_duration,
        target_duration=seg.tts_target_duration,
        duration_mode=mode,  # type: ignore[arg-type]
        speed=seg.tts_speed,
    )


def segment_out(
    job: Job,
    seg: Segment,
    *,
    overlap: bool,
    max_cps: float | None = None,
    budget: tuple[float, float] | None = None,
) -> SegmentOut:
    """Một dòng segments -> Segment của API; overlap do người gọi tính (cần câu kề). too_long và too_short
    theo số âm tiết của vi (cũng là lời vừa PATCH) so với ngân sách âm tiết của câu; too_long cả khi giọng đã
    sinh vẫn dài hơn khe."""
    from dubcore.translate.budget import length_flags

    cps = max_cps if max_cps is not None else max_chars_per_second(job)
    start, end = float(seg.start_sec), float(seg.end_sec)
    limit = compute_vi_max_chars(start, end, cps)
    low, high = syllable_budget_of(seg, budget or length_budget(job))
    text_long, too_short = length_flags(seg.vi, low, high)
    too_long = text_long or _voice_too_long(seg)
    kept = bool(seg.keep_original)  # câu giữ tiếng gốc: không có lời Việt để đo (ADR 0997)
    confidence = seg.asr_confidence
    tts = _tts_block(job.id, seg)
    return SegmentOut(
        id=segment_id(seg.idx),
        idx=seg.idx,
        start=start,
        end=end,
        duration=round(end - start, 2),
        speaker=to_api_ref(seg.speaker_label) if seg.speaker_label else None,
        speaker_source=seg.speaker_source,  # type: ignore[arg-type]
        speaker_confidence=seg.speaker_confidence,
        speaker_reason=api_speaker_reason(seg.speaker_reason),
        addressee=to_api_ref(seg.addressee) if seg.addressee else None,
        text=seg.text,
        words=_words(seg.words),
        vi=seg.vi,
        vi_max_chars=limit,
        vi_max_syllables=high,
        vi_min_syllables=low,
        asr_confidence=confidence,
        flags=SegmentFlags(
            too_long=too_long and not kept,
            too_short=too_short and not kept,
            overlap=overlap,
            low_confidence=confidence is not None and confidence < LOW_CONFIDENCE_THRESHOLD,
            address_mismatch=bool(seg.address_mismatch) and not kept,
            voice_mismatch=not kept and tts is not None and not tts.stale and tts.verify is not None
            and not tts.verify.ok,
            speaker_conflict=bool(seg.speaker_conflict) and not kept,
        ),
        vi_edited=bool(seg.vi_edited),
        timing_edited=bool(seg.timing_edited),
        translation=SegmentTranslation(
            stale=bool(seg.vi_stale), reviewed=bool(seg.translation_reviewed), review=review_out(seg)
        ),
        version=int(seg.version or 1),
        tts=tts,
        keep_original=kept,
        keep_original_by=seg.keep_original_by,  # type: ignore[arg-type]
    )


def segments_out(db: Session, job: Job, segments: Iterable[Segment]) -> list[SegmentOut]:
    """Nhiều câu cùng job; overlap tính trên mọi câu của job (một truy vấn mốc thời gian)."""
    overlaps = _overlap_map(_timing_rows(db, job.id))
    cps = max_chars_per_second(job)
    budget = length_budget(job)
    return [
        segment_out(job, seg, overlap=overlaps.get(seg.idx, False), max_cps=cps, budget=budget)
        for seg in segments
    ]


def segment_event_payload(segment: SegmentOut) -> dict[str, Any]:
    """Segment dạng JSON cho segment.updated và details.current."""
    return segment.model_dump(mode="json", by_alias=True)


def mark_tts_stale(segments: Iterable[Segment]) -> list[Segment]:
    """Câu đã có giọng chưa stale -> tts_stale=true, version + 1. Trả các câu vừa đổi."""
    changed: list[Segment] = []
    for seg in segments:
        if segment_has_tts(seg) and not seg.tts_stale:
            seg.tts_stale = True
            seg.version = int(seg.version or 1) + 1
            changed.append(seg)
    return changed


def mark_translation_stale(segments: Iterable[Segment]) -> list[Segment]:
    """Câu đã có vi chưa stale -> vi_stale=true (translation.stale), version + 1. Trả các câu vừa đổi."""
    changed: list[Segment] = []
    for seg in segments:
        if seg.vi is not None and not seg.vi_stale:
            seg.vi_stale = True
            seg.version = int(seg.version or 1) + 1
            changed.append(seg)
    return changed


# =====================================================================================================
# Speaker
# =====================================================================================================
def job_speakers(db: Session, job_id: str) -> list[Speaker]:
    """Nhân vật của job theo số thứ tự nhãn (SPK_0, SPK_1, ..., SPK_10)."""
    rows = list(db.scalars(select(Speaker).where(Speaker.job_id == job_id)).all())
    return sorted(rows, key=lambda sp: int(sp.label.split("_", 1)[1]) if is_speaker_label(sp.label) else 0)


def _relation(raw: object) -> SpeakerRelation | None:
    if not isinstance(raw, Mapping):
        return None
    values: dict[str, Any] = {}
    allowed = {
        "age_group": ("older", "younger", "peer"),
        "gender": ("male", "female"),
        "role": ("superior", "subordinate", "peer"),
    }
    for key, choices in allowed.items():
        value = raw.get(key)
        values[key] = value if value in choices else None
    return SpeakerRelation(**values)


def _spans(raw: object) -> list[TimeSpan]:
    spans: list[TimeSpan] = []
    if not isinstance(raw, list):
        return spans
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        try:
            start, end = float(item["start"]), float(item["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= start < end:
            spans.append(TimeSpan(start=start, end=end))
    return spans


def speaker_out(job_id: str, sp: Speaker) -> SpeakerOut:
    """Một dòng speakers -> Speaker của API."""
    sid = speaker_id(sp.label)
    return SpeakerOut(
        id=sid,
        label=sp.label,
        name=sp.name or default_speaker_name(sp.label),
        relation=_relation(sp.relation),
        segment_count=int(sp.segment_count or 0),
        total_speech=float(sp.total_speech or 0.0),
        voice_mode=sp.voice_mode,  # type: ignore[arg-type]
        voice_id=sp.voice_id if sp.voice_mode == VoiceMode.VOICE.value else None,
        ref=SpeakerRef(
            audio_url=f"/api/v1/jobs/{job_id}/speakers/{sid}/ref-audio",
            spans=_spans(sp.ref_spans),
            duration=float(sp.ref_duration or 0.0),
            source=sp.ref_source,  # type: ignore[arg-type]
        ),
    )


def speaker_updated_out(job_id: str, sp: Speaker, affected_segments: int) -> SpeakerUpdated:
    base = speaker_out(job_id, sp)
    return SpeakerUpdated(**base.model_dump(), affected_segments=affected_segments)


def speaker_payload(job_id: str, sp: Speaker) -> dict[str, Any]:
    """Speaker dạng JSON cho speaker.updated."""
    return speaker_out(job_id, sp).model_dump(mode="json")


def speaker_has_voice(job_id: str, sp: Speaker) -> bool:
    """Nhân vật đã có giọng: voice có voice_id; clone, clone_per_line có refs/SPK_n.wav (clone_per_line dùng
    file này làm mẫu dự phòng)."""
    if sp.voice_mode == VoiceMode.VOICE.value:
        return sp.voice_id is not None
    return ref_audio_path(job_id, sp.label).is_file()


def recount_speaker(db: Session, sp: Speaker) -> None:
    """Tính lại segment_count và total_speech của nhân vật từ segments."""
    count, total = db.execute(
        select(func.count(), func.coalesce(func.sum(Segment.end_sec - Segment.start_sec), 0.0)).where(
            Segment.job_id == sp.job_id, Segment.speaker_label == sp.label
        )
    ).one()
    sp.segment_count = int(count or 0)
    sp.total_speech = round(float(total or 0.0), 2)


# =====================================================================================================
# Ma trận xưng hô
# =====================================================================================================
def _stored_cells(matrix: JobAddressMatrix) -> dict[tuple[str, str], Mapping[str, Any]]:
    stored: dict[tuple[str, str], Mapping[str, Any]] = {}
    for raw in matrix.cells or []:
        if not isinstance(raw, Mapping):
            continue
        src, dst = to_label(raw.get("from")), to_label(raw.get("to"))
        if src is None or src == ADDRESSEE_ALL or dst is None:
            continue
        stored[(src, dst)] = raw
    return stored


def _line_counts(db: Session, job_id: str) -> dict[tuple[str, str], int]:
    rows = db.execute(
        select(Segment.speaker_label, Segment.addressee, func.count())
        .where(Segment.job_id == job_id, Segment.speaker_label.is_not(None), Segment.addressee.is_not(None))
        .group_by(Segment.speaker_label, Segment.addressee)
    ).all()
    counts: dict[tuple[str, str], int] = {}
    for src, dst, count in rows:
        key = (to_label(src), to_label(dst))
        if key[0] is None or key[1] is None:
            continue
        counts[(key[0], key[1])] = counts.get((key[0], key[1]), 0) + int(count)  # type: ignore[index]
    return counts


def _clean_term(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def matrix_cells(
    db: Session, job: Job, matrix: JobAddressMatrix, speakers: Sequence[Speaker] | None = None
) -> list[AddressCell]:
    """Mọi ô (from, to) giữa các nhân vật hiện có cộng cột "all", theo thứ tự nhãn; rỗng khi suggesting."""
    if matrix.status == MatrixStatus.SUGGESTING.value:
        return []
    speakers = list(speakers) if speakers is not None else job_speakers(db, job.id)
    labels = [sp.label for sp in speakers]
    stored = _stored_cells(matrix)
    counts = _line_counts(db, job.id)
    cells: list[AddressCell] = []
    for src in labels:
        for dst in [*[label for label in labels if label != src], ADDRESSEE_ALL]:
            raw = stored.get((src, dst), {})
            suggested = _clean_term(raw.get("suggested_term"))
            term = _clean_term(raw.get("term"))
            edited = bool(raw.get("edited")) and term is not None
            if not edited:
                # Ô chưa sửa tay luôn theo gợi ý mới nhất của address_suggest.
                term = suggested if suggested is not None else term
            cells.append(
                AddressCell(
                    from_=speaker_id(src),
                    to=to_api_ref(dst) or ADDRESSEE_ALL,
                    term=term,
                    suggested_term=suggested,
                    edited=edited,
                    line_count=counts.get((src, dst), 0),
                )
            )
    return cells


def _terms_by_api_id(raw: object, labels: Sequence[str], *, fill_default: bool) -> dict[str, str]:
    stored: dict[str, str] = {}
    if isinstance(raw, Mapping):
        for key, value in raw.items():
            label = to_label(key)
            term = _clean_term(value)
            if label is not None and label != ADDRESSEE_ALL and term is not None:
                stored[label] = term
    result: dict[str, str] = {}
    for label in labels:
        if label in stored:
            result[speaker_id(label)] = stored[label]
        elif fill_default:
            result[speaker_id(label)] = DEFAULT_SELF_TERM
    return result


def matrix_out(db: Session, job: Job, matrix: JobAddressMatrix) -> AddressMatrix:
    """job_address_matrix -> AddressMatrix (GET, details.current của 409, address_matrix.updated)."""
    speakers = job_speakers(db, job.id)
    labels = [sp.label for sp in speakers]
    ready = matrix.status == MatrixStatus.READY.value
    return AddressMatrix(
        job_id=job.id,
        version=int(matrix.version or 1),
        status=matrix.status,  # type: ignore[arg-type]
        approved_version=matrix.approved_version,
        speakers=[
            AddressSpeaker(
                id=speaker_id(sp.label),
                name=sp.name or default_speaker_name(sp.label),
                relation=_relation(sp.relation),
            )
            for sp in speakers
        ],
        self_terms=_terms_by_api_id(matrix.self_terms, labels, fill_default=True),
        suggested_self_terms=_terms_by_api_id(matrix.suggested_self_terms, labels, fill_default=ready),
        cells=matrix_cells(db, job, matrix, speakers),
    )


def matrix_brief(matrix: JobAddressMatrix) -> AddressMatrixBrief:
    return AddressMatrixBrief(
        status=matrix.status,  # type: ignore[arg-type]
        version=int(matrix.version or 1),
        approved_version=matrix.approved_version,
    )


def stored_cell(
    src: str, dst: str, *, term: str | None, suggested_term: str | None, edited: bool, line_count: int
) -> dict[str, Any]:
    """Một ô lưu trong job_address_matrix.cells (nhãn SPK_n hoặc "all")."""
    return {
        "from": src,
        "to": dst,
        "term": term,
        "suggested_term": suggested_term,
        "edited": edited,
        "line_count": line_count,
    }


def segments_of_pairs(
    db: Session, job_id: str, pairs: Collection[tuple[str, str]], speakers: Collection[str] = ()
) -> list[Segment]:
    """Câu của các cặp (from, to) theo nhãn cộng mọi câu của các người nói trong speakers."""
    if not pairs and not speakers:
        return []
    rows = db.scalars(
        select(Segment).where(Segment.job_id == job_id).order_by(Segment.start_sec, Segment.idx)
    ).all()
    wanted_pairs = set(pairs)
    wanted_speakers = set(speakers)
    result: list[Segment] = []
    for seg in rows:
        src = to_label(seg.speaker_label)
        dst = to_label(seg.addressee)
        if src is None:
            continue
        if src in wanted_speakers or (dst is not None and (src, dst) in wanted_pairs):
            result.append(seg)
    return result


# =====================================================================================================
# Trả audio từ bộ nhớ (Range, ETag)
# =====================================================================================================
_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")


def _etag_matches(header: str, etag: str) -> bool:
    candidates = [value.strip().removeprefix("W/") for value in header.split(",")]
    return "*" in candidates or etag.removeprefix("W/") in candidates


def content_etag(prefix: str, data: bytes) -> str:
    """ETag có hậu tố băm nội dung, ví dụ "spk_0-ref-manual-3f9a1c2e"."""
    return f'"{prefix}-{hashlib.sha1(data, usedforsecurity=False).hexdigest()[:8]}"'


def bytes_audio_response(
    request: Request,
    data: bytes,
    *,
    etag: str,
    media_type: str = "audio/wav",
    cache_control: str = "no-cache",
) -> Response:
    """Audio trong bộ nhớ có Accept-Ranges, ETag, Cache-Control; 304 khi If-None-Match khớp; Range một đoạn
    trả 206 (Content-Range), Range ngoài file trả 416."""
    headers = {"Accept-Ranges": "bytes", "ETag": etag, "Cache-Control": cache_control}
    if_none_match = request.headers.get("if-none-match")
    if if_none_match and _etag_matches(if_none_match, etag):
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": cache_control})
    size = len(data)
    range_header = request.headers.get("range")
    if range_header:
        match = _RANGE_RE.fullmatch(range_header.strip())
        if match is not None and (match.group(1) or match.group(2)):
            first, last = match.group(1), match.group(2)
            if first:
                start = int(first)
                end = min(int(last), size - 1) if last else size - 1
            else:
                start = max(0, size - int(last))
                end = size - 1
            if start >= size or start > end:
                return Response(status_code=416, headers={**headers, "Content-Range": f"bytes */{size}"})
            chunk = data[start : end + 1]
            return Response(
                content=chunk,
                status_code=206,
                media_type=media_type,
                headers={**headers, "Content-Range": f"bytes {start}-{end}/{size}"},
            )
    return Response(content=data, status_code=200, media_type=media_type, headers=headers)


def job_stage(job: Job, stage: StageName) -> JobStage | None:
    for item in job.stages:
        if item.stage == stage.value:
            return item
    return None
