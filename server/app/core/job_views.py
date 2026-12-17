"""Dựng response của job từ CSDL (Hợp đồng API: Schema Job, Schema Segment, Ma trận xưng hô).

- `job_detail`, `job_list_items`: JobDetail (GET /jobs/{job_id}, POST /jobs, import) và JobListItem
  (GET /jobs).
- `billing_for_jobs`, `credits_spent_for_jobs`: billing của lượt hiện tại và tổng credit đã trừ, đọc
  theo lô.
- `segment_out`, `segments_out`: Segment (cờ tính khi đọc: too_long, too_short theo âm tiết, overlap,
  low_confidence).
- `address_matrix_out`: AddressMatrix đầy đủ như GET /address-matrix (dùng cho VERSION_CONFLICT
  details.current và sự kiện address_matrix.updated).

billing (docs/adr/0821): billing_kind exempt -> {kind exempt, status exempt, credits 0, hold_id null}; có
khoản giữ đang held của job -> khoản đó; không thì khoản của lượt job.run_no; không có khoản nào -> status
free, credits 0 (lượt miễn phí). billing_kind null (job tạo trước khi bật sổ) -> billing null.
"""

from __future__ import annotations

import re

from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import storage
from app.core.enums import (
    STAGE_ORDER,
    BillingKind,
    BillingStatus,
    HoldStatus,
    JobStatus,
    StageStatus,
)
from app.core.timeutil import ensure_utc, round_media_time, utcnow
from app.db.models import CreditHold, Job, JobAddressMatrix, JobStage, Segment, Speaker
from app.ids import segment_id, speaker_id
from app.schemas.address import AddressCell, AddressMatrix, AddressSpeaker
from app.schemas.jobs import (
    JobBilling,
    JobCounts,
    JobDetail,
    JobInputInfo,
    JobListItem,
    JobOptions,
    JobStageOut,
    JobStory,
    SpeechSpan,
    StageError,
    StoryCharacter,
    StoryRelation,
)
from app.schemas.segments import Segment as SegmentOut
from app.schemas.segments import SegmentFlags, SegmentTranslation, SegmentTts, Word
from app.schemas.speakers import AddressMatrixBrief, SpeakerRelation

API_PREFIX = "/api/v1"
LOW_CONFIDENCE_THRESHOLD = 0.6
# Câu vẫn dài hơn khe quá dung sai này (5 % độ dài khe) sau khi dùng hết ngân sách tăng tốc thì too_long.
TOO_LONG_TOLERANCE = 0.05
ADDRESSEE_ALL = "all"


# ---- Nhãn nhân vật ----
def label_of(value: str) -> str:
    """ "spk_0" hoặc "SPK_0" -> "SPK_0"; "all" giữ nguyên (ma trận lưu nhãn theo job.json)."""
    if value == ADDRESSEE_ALL:
        return value
    return value.upper() if value.lower().startswith("spk_") else value


_REASON_REF = re.compile(r"\{(SPK_\d+)\}")


def api_speaker_reason(text: str | None) -> str | None:
    """Lý do của LLM nhắc nhân vật bằng {SPK_n} (khâu diarize) -> {spk_n} theo id API; web thay bằng tên."""
    if not text:
        return text
    return _REASON_REF.sub(lambda m: "{" + speaker_id(label_of(m.group(1))) + "}", text)


def api_speaker_ref(value: str | None) -> str | None:
    """Nhãn trong CSDL hoặc job.json -> id API ("SPK_0" -> "spk_0", "all" giữ nguyên)."""
    if value is None:
        return None
    if value == ADDRESSEE_ALL:
        return value
    return speaker_id(label_of(value))


def label_sort_key(label: str) -> tuple[int, str]:
    digits = label.rsplit("_", 1)[-1]
    return (int(digits), label) if digits.isdigit() else (1 << 30, label)


def output_base_name(job: Job) -> str:
    """Phần đầu tên file tải về: title bỏ ký tự không dùng được trong tên file (phim_mau_01)."""
    cleaned = "".join("_" if ch in '/\\:*?"<>|' or ord(ch) < 32 else ch for ch in job.title).strip(" .")
    return cleaned or "video"


# ---- Thời gian ----
def thumbnail_url(job: Job) -> str | None:
    """/api/v1/jobs/{id}/outputs/thumbnail khi đã có ảnh (sau extract), không thì null."""
    try:
        exists = storage.thumbnail_path(job.id).is_file()
    except (OSError, ValueError):
        exists = False
    return f"{API_PREFIX}/jobs/{job.id}/outputs/thumbnail" if exists else None


def _elapsed(stage: JobStage, now: datetime) -> float | None:
    if stage.status == StageStatus.RUNNING and stage.started_at is not None:
        return round_media_time(max(0.0, (now - ensure_utc(stage.started_at)).total_seconds()))
    return round_media_time(stage.elapsed_sec) if stage.elapsed_sec is not None else None


def stage_outs(stages: Sequence[JobStage]) -> list[JobStageOut]:
    """Đủ 7 khâu theo STAGE_ORDER (khâu thiếu dòng coi như pending)."""
    now = utcnow()
    by_name = {row.stage: row for row in stages}
    out: list[JobStageOut] = []
    for name in STAGE_ORDER:
        row = by_name.get(name.value)
        if row is None:
            out.append(
                JobStageOut(
                    name=name,
                    status=StageStatus.PENDING,
                    progress=0.0,
                    started_at=None,
                    finished_at=None,
                    elapsed_sec=None,
                    message=None,
                    error=None,
                )
            )
            continue
        out.append(
            JobStageOut(
                name=name,
                status=StageStatus(row.status),
                progress=min(max(float(row.progress or 0.0), 0.0), 1.0),
                started_at=row.started_at,
                finished_at=row.finished_at,
                elapsed_sec=_elapsed(row, now),
                message=row.message,
                error=StageError.model_validate(row.error) if row.error else None,
            )
        )
    return out


# ---- Credit ----
def billing_for_jobs(db: Session, jobs: Sequence[Job]) -> dict[str, JobBilling | None]:
    """billing của lượt hiện tại cho nhiều job (một truy vấn credit_holds)."""
    ids = [job.id for job in jobs]
    holds: dict[str, list[CreditHold]] = {}
    if ids:
        for hold in db.scalars(
            select(CreditHold).where(CreditHold.job_id.in_(ids)).order_by(CreditHold.run_no.desc())
        ):
            holds.setdefault(hold.job_id, []).append(hold)
    return {job.id: _billing(job, holds.get(job.id, [])) for job in jobs}


def _billing(job: Job, holds: Sequence[CreditHold]) -> JobBilling | None:
    if job.billing_kind is None:
        return None
    kind = BillingKind(job.billing_kind)
    if kind == BillingKind.EXEMPT:
        return JobBilling(kind=kind, status=BillingStatus.EXEMPT, credits=0, run_no=job.run_no, hold_id=None)
    current = next((hold for hold in holds if hold.status == HoldStatus.HELD), None)
    if current is None:
        current = next((hold for hold in holds if hold.run_no == job.run_no), None)
    if current is None:
        return JobBilling(kind=kind, status=BillingStatus.FREE, credits=0, run_no=job.run_no, hold_id=None)
    return JobBilling(
        kind=kind,
        status=BillingStatus(current.status),
        credits=current.amount,
        run_no=current.run_no,
        hold_id=current.id,
    )


def billing_for_job(db: Session, job: Job) -> JobBilling | None:
    return billing_for_jobs(db, [job])[job.id]


def credits_spent_for_jobs(db: Session, job_ids: Collection[str]) -> dict[str, int]:
    """Tổng amount các khoản charged của từng video (credits_spent)."""
    if not job_ids:
        return {}
    rows = db.execute(
        select(CreditHold.job_id, func.coalesce(func.sum(CreditHold.amount), 0))
        .where(CreditHold.job_id.in_(list(job_ids)), CreditHold.status == HoldStatus.CHARGED.value)
        .group_by(CreditHold.job_id)
    ).all()
    return {job_id: int(total) for job_id, total in rows}


# ---- Ma trận ----
def matrix_brief(matrix: JobAddressMatrix | None) -> AddressMatrixBrief | None:
    if matrix is None:
        return None
    return AddressMatrixBrief(
        status=matrix.status,  # type: ignore[arg-type]
        version=matrix.version,
        approved_version=matrix.approved_version,
    )


def _relation(value: Mapping[str, Any] | None) -> SpeakerRelation | None:
    if not value:
        return None
    return SpeakerRelation.model_validate({key: value.get(key) for key in ("age_group", "gender", "role")})


def default_speaker_name(label: str) -> str:
    """Tên mặc định “Nhân vật n+1” (SPK_2 -> Nhân vật 3)."""
    digits = label.rsplit("_", 1)[-1]
    return f"Nhân vật {int(digits) + 1}" if digits.isdigit() else label


def address_matrix_out(db: Session, job: Job, matrix: JobAddressMatrix) -> AddressMatrix:
    """AddressMatrix như GET /jobs/{job_id}/address-matrix (id API spk_n, cột "all")."""
    speakers = sorted(
        db.scalars(select(Speaker).where(Speaker.job_id == job.id)).all(),
        key=lambda sp: label_sort_key(sp.label),
    )
    cells: list[AddressCell] = []
    status = matrix.status
    for raw in matrix.cells or []:
        if not isinstance(raw, Mapping):
            continue
        source, target = raw.get("from"), raw.get("to")
        if not isinstance(source, str) or not isinstance(target, str):
            continue
        cells.append(
            AddressCell.model_validate(
                {
                    "from": api_speaker_ref(source),
                    "to": api_speaker_ref(target),
                    "term": raw.get("term"),
                    "suggested_term": raw.get("suggested_term"),
                    "edited": bool(raw.get("edited", False)),
                    "line_count": int(raw.get("line_count") or 0),
                }
            )
        )
    return AddressMatrix(
        job_id=job.id,
        version=matrix.version,
        status=status,  # type: ignore[arg-type]
        approved_version=matrix.approved_version,
        speakers=[
            AddressSpeaker(
                id=speaker_id(sp.label),
                name=sp.name or default_speaker_name(sp.label),
                relation=_relation(sp.relation),
            )
            for sp in speakers
        ],
        self_terms={
            str(api_speaker_ref(str(key))): str(value) for key, value in (matrix.self_terms or {}).items()
        },
        suggested_self_terms={
            str(api_speaker_ref(str(key))): str(value)
            for key, value in (matrix.suggested_self_terms or {}).items()
        },
        cells=cells if status != "suggesting" else [],
    )


# ---- Câu thoại ----
def vi_max_chars_for(seg: Segment, max_chars_per_second: float) -> int:
    """vi_max_chars đã lưu, không có thì round(duration × max_chars_per_second)."""
    if seg.vi_max_chars is not None:
        return int(seg.vi_max_chars)
    return max(0, round((seg.end_sec - seg.start_sec) * max_chars_per_second))


def _too_long(seg: Segment, text_too_long: bool) -> bool:
    if text_too_long:
        return True
    if seg.tts_overflow_sec is not None and seg.tts_overflow_sec > 0:
        target = seg.tts_target_duration or (seg.end_sec - seg.start_sec)
        return seg.tts_overflow_sec > TOO_LONG_TOLERANCE * target
    return False


def segment_out(
    job: Job,
    seg: Segment,
    *,
    previous: Segment | None = None,
    following: Segment | None = None,
    length: tuple[float, float] | None = None,
) -> SegmentOut:
    """Segment của API; previous/following là câu kề theo start để tính cờ overlap; length là
    (sec_per_syllable, min_fill) của job (app.core.review.length_budget) để khỏi đọc cấu hình mỗi câu."""
    from dubcore.translate.budget import length_flags

    from app.core.review import length_budget, review_out, syllable_budget_of, tts_verify_out

    options = job.options or {}
    max_cps = float(((options.get("translation") or {}).get("max_chars_per_second")) or 17.0)
    budget = vi_max_chars_for(seg, max_cps)
    low, high = syllable_budget_of(seg, length or length_budget(job))
    text_long, too_short = length_flags(seg.vi, low, high)
    kept = bool(seg.keep_original)  # câu giữ tiếng gốc: không có lời Việt để đo (ADR 0997)
    overlap = bool(
        (previous is not None and previous.end_sec > seg.start_sec)
        or (following is not None and following.start_sec < seg.end_sec)
    )
    tts: SegmentTts | None = None
    if seg.tts_status is not None or seg.tts_audio is not None:
        audio_exists = False
        if seg.tts_audio:
            try:
                audio_exists = storage.resolve_in_job(job.id, seg.tts_audio).is_file()
            except (OSError, ValueError):
                audio_exists = False
        tts = SegmentTts(
            verify=tts_verify_out(seg),
            status=seg.tts_status or ("done" if seg.tts_audio else "pending"),  # type: ignore[arg-type]
            stale=bool(seg.tts_stale),
            audio_url=(
                f"{API_PREFIX}/jobs/{job.id}/segments/{segment_id(seg.idx)}/audio?kind=tts"
                if audio_exists
                else None
            ),
            duration=seg.tts_duration,
            target_duration=seg.tts_target_duration,
            duration_mode=seg.tts_duration_mode,  # type: ignore[arg-type]
            speed=seg.tts_speed,
        )
    words = [
        Word(w=str(word.get("w", "")), start=float(word.get("start", 0.0)), end=float(word.get("end", 0.0)))
        for word in seg.words or []
        if isinstance(word, Mapping)
    ]
    return SegmentOut(
        id=segment_id(seg.idx),
        idx=seg.idx,
        start=seg.start_sec,
        end=seg.end_sec,
        duration=round(seg.end_sec - seg.start_sec, 3),
        speaker=api_speaker_ref(seg.speaker_label),
        speaker_source=seg.speaker_source,  # type: ignore[arg-type]
        speaker_confidence=seg.speaker_confidence,
        speaker_reason=api_speaker_reason(seg.speaker_reason),
        addressee=api_speaker_ref(seg.addressee),
        text=seg.text,
        words=words,
        vi=seg.vi,
        vi_max_chars=budget,
        vi_max_syllables=high,
        vi_min_syllables=low,
        asr_confidence=seg.asr_confidence,
        flags=SegmentFlags(
            too_long=not kept and _too_long(seg, text_long),
            too_short=too_short and not kept,
            overlap=overlap,
            low_confidence=seg.asr_confidence is not None and seg.asr_confidence < LOW_CONFIDENCE_THRESHOLD,
            address_mismatch=bool(seg.address_mismatch) and not kept,
            voice_mismatch=not kept and tts is not None and not tts.stale and tts.verify is not None
            and not tts.verify.ok,
            speaker_conflict=bool(seg.speaker_conflict) and not kept,
        ),
        vi_edited=bool(seg.vi_edited),
        timing_edited=False,
        translation=SegmentTranslation(
            stale=bool(seg.vi_stale), reviewed=bool(seg.translation_reviewed), review=review_out(seg)
        ),
        version=seg.version,
        tts=tts,
        keep_original=kept,
        keep_original_by=seg.keep_original_by,  # type: ignore[arg-type]
    )


def ordered_segments(db: Session, job_id: str) -> list[Segment]:
    """Mọi câu của job theo start rồi idx."""
    return list(
        db.scalars(
            select(Segment).where(Segment.job_id == job_id).order_by(Segment.start_sec, Segment.idx)
        ).all()
    )


def segments_out(db: Session, job: Job, idxs: Iterable[int] | None = None) -> dict[int, SegmentOut]:
    """Segment của API cho các câu idxs (None: mọi câu), có câu kề để tính overlap."""
    from app.core.review import length_budget

    ordered = ordered_segments(db, job.id)
    wanted = set(idxs) if idxs is not None else None
    length = length_budget(job)
    out: dict[int, SegmentOut] = {}
    for position, seg in enumerate(ordered):
        if wanted is not None and seg.idx not in wanted:
            continue
        out[seg.idx] = segment_out(
            job,
            seg,
            previous=ordered[position - 1] if position > 0 else None,
            following=ordered[position + 1] if position + 1 < len(ordered) else None,
            length=length,
        )
    return out


# ---- Job ----
def _counts(db: Session, job_id: str) -> JobCounts:
    segments = db.scalar(select(func.count()).select_from(Segment).where(Segment.job_id == job_id)) or 0
    speakers = db.scalar(select(func.count()).select_from(Speaker).where(Speaker.job_id == job_id)) or 0
    return JobCounts(segments=int(segments), speakers=int(speakers))


def error_out(job: Job) -> StageError | None:
    return StageError.model_validate(job.error) if job.error else None


def job_stages(db: Session, job_id: str) -> list[JobStage]:
    return list(
        db.scalars(
            select(JobStage)
            .where(JobStage.job_id == job_id)
            .order_by(JobStage.seq)
            .execution_options(populate_existing=True)
        ).all()
    )


def _story_out(raw: Any) -> JobStory | None:
    """jobs.story -> JobStory với nhãn nhân vật dạng spk_n; khối hỏng thì coi như chưa đọc."""
    if not isinstance(raw, Mapping):
        return None
    try:
        characters = {
            api_speaker_ref(str(label)) or str(label): StoryCharacter.model_validate(dict(info))
            for label, info in (raw.get("characters") or {}).items()
            if isinstance(info, Mapping)
        }
        relations = []
        for rel in raw.get("relations") or []:
            if not isinstance(rel, Mapping) or not rel.get("a") or not rel.get("b"):
                continue
            item = dict(rel)
            for key in ("a", "b", "senior"):
                if isinstance(item.get(key), str):
                    item[key] = api_speaker_ref(item[key])
            relations.append(StoryRelation.model_validate(item))
        fields = ("summary", "setting", "genre", "era", "tone", "address_style")
        return JobStory(
            **{key: raw.get(key) if isinstance(raw.get(key), str) else None for key in fields},
            characters=characters,
            relations=relations,
        )
    except ValueError:
        return None


def _uncovered_out(db: Session, job: Job) -> list[SpeechSpan]:
    """jobs.uncovered_speech (docs/adr/1013) trừ phần các câu hiện có đã phủ (người dùng có thể đã thêm câu),
    cùng cách tính của khâu asr (dubcore.audio.asr.uncovered_speech)."""
    raw: list[tuple[float, float]] = []
    for item in job.uncovered_speech or []:
        if isinstance(item, Mapping):
            try:
                raw.append((float(item["start"]), float(item["end"])))
            except (KeyError, TypeError, ValueError):
                continue
    if not raw:
        return []
    from dubcore.audio.asr import uncovered_speech

    rows = db.execute(select(Segment.start_sec, Segment.end_sec).where(Segment.job_id == job.id)).all()
    spans = uncovered_speech(raw, [{"start": a, "end": b} for a, b in rows], job.duration)
    return [SpeechSpan(start=span["start"], end=span["end"]) for span in spans]


_PAUSE_REASONS = frozenset({"tts_unavailable", "segments_bad_time", "speakers_without_voice"})


def _pause_reason(job: Job) -> Any:
    """Lý do job dừng chờ sửa trước khâu tts (docs/adr/1010); chỉ có nghĩa khi job đang awaiting_review."""
    reason = (job.run_params or {}).get("pause_reason")
    return reason if job.status == JobStatus.AWAITING_REVIEW and reason in _PAUSE_REASONS else None


def job_detail(db: Session, job: Job, *, queue_position: int | None) -> JobDetail:
    """JobDetail đầy đủ (stages đủ 7 phần tử, billing của lượt hiện tại)."""
    matrix = db.get(JobAddressMatrix, job.id)
    media = job.media_info or {}
    size = media.get("size_bytes")
    return JobDetail(
        id=job.id,
        title=job.title,
        owner_id=job.owner_id,
        status=JobStatus(job.status),
        current_stage=job.current_stage,  # type: ignore[arg-type]
        progress=min(max(float(job.progress or 0.0), 0.0), 1.0),
        queue_position=queue_position,
        cancel_requested=bool(job.cancel_requested),
        detected_lang=job.detected_lang,
        detected_lang_prob=job.detected_lang_prob,
        run_no=job.run_no,
        outputs_stale=bool(job.outputs_stale),
        pause_reason=_pause_reason(job),
        has_video=bool(job.has_video),
        is_sample=bool(job.is_sample),
        archived=bool(job.archived),
        options=JobOptions.model_validate(job.options),
        input=JobInputInfo(
            filename=job.input_filename,
            size_bytes=int(size) if isinstance(size, int) else _input_size(job),
            duration=job.duration,
        ),
        counts=_counts(db, job.id),
        address_matrix=matrix_brief(matrix),
        story=_story_out(job.story),
        uncovered_speech=_uncovered_out(db, job),
        stages=stage_outs(job_stages(db, job.id)),
        billing=billing_for_job(db, job),
        credits_spent=credits_spent_for_jobs(db, [job.id]).get(job.id, 0),
        error=error_out(job),
        thumbnail_url=thumbnail_url(job),
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        updated_at=job.updated_at,
    )


def _input_size(job: Job) -> int:
    try:
        return storage.input_source_path(job.id, job.input_ext).stat().st_size
    except (OSError, ValueError):
        return 0


def job_list_items(db: Session, jobs: Sequence[Job], positions: Mapping[str, int]) -> list[JobListItem]:
    """JobListItem cho một trang (billing và credits_spent đọc theo lô)."""
    billing = billing_for_jobs(db, jobs)
    spent = credits_spent_for_jobs(db, [job.id for job in jobs])
    items: list[JobListItem] = []
    for job in jobs:
        error = job.error or {}
        items.append(
            JobListItem(
                id=job.id,
                title=job.title,
                status=JobStatus(job.status),
                current_stage=job.current_stage,  # type: ignore[arg-type]
                progress=min(max(float(job.progress or 0.0), 0.0), 1.0),
                queue_position=positions.get(job.id),
                source_lang=job.source_lang,  # type: ignore[arg-type]
                detected_lang=job.detected_lang,
                duration=job.duration,
                has_video=bool(job.has_video),
                is_sample=bool(job.is_sample),
                archived=bool(job.archived),
                outputs_stale=bool(job.outputs_stale),
                error_code=(
                    str(error.get("code")) if job.status == JobStatus.FAILED and error.get("code") else None
                ),
                billing=billing.get(job.id),
                credits_spent=spent.get(job.id, 0),
                thumbnail_url=thumbnail_url(job),
                created_at=job.created_at,
                updated_at=job.updated_at,
            )
        )
    return items


def status_counts(db: Session, owner_id: str) -> dict[str, int]:
    """Số job của tài khoản theo đủ 7 trạng thái (0 khi không có)."""
    counts = {status.value: 0 for status in JobStatus}
    for status, count in db.execute(
        select(Job.status, func.count()).where(Job.owner_id == owner_id).group_by(Job.status)
    ).all():
        counts[str(status)] = int(count)
    return counts


__all__ = [
    "ADDRESSEE_ALL",
    "address_matrix_out",
    "api_speaker_ref",
    "billing_for_job",
    "billing_for_jobs",
    "credits_spent_for_jobs",
    "default_speaker_name",
    "error_out",
    "job_detail",
    "job_list_items",
    "job_stages",
    "label_of",
    "label_sort_key",
    "matrix_brief",
    "ordered_segments",
    "output_base_name",
    "segment_out",
    "segments_out",
    "stage_outs",
    "status_counts",
    "thumbnail_url",
    "vi_max_chars_for",
]
