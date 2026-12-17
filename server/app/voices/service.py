"""Nghiệp vụ thư viện giọng dùng chung cho router voices (và router khác cần đổi dòng voices sang JSON).

- `voice_out(voice)`: dòng voices -> `VoiceOut` (is_builtin suy từ owner_id NULL; source theo source_type).
- `assigned_speakers(db, voice_id, owner_id)`: nhân vật (trong job của chủ giọng) đang gán giọng này.
- `default_voice_jobs(db, voice_id, owner_id)`: job lấy giọng này làm giọng ban đầu
  (options.tts.default_voice); `voice_usage` gộp cả hai.
- `lock_jobs`, `lock_voice_for_delete`, `blocking_jobs`: khoá và kiểm job trước khi xoá giọng (thứ tự khoá
  jobs rồi voices, docs/adr/0886-xoa-giong-dang-dung.md).
- `detach_voice(db, speakers)`: đặt các nhân vật về clone, voice_id NULL, đánh dấu tts_stale cho câu đã có
  giọng, outputs_stale cho job completed, tăng data_version; trả số câu và các câu vừa đổi theo nhân vật.
- `reset_default_voice(jobs)`: job lấy giọng bị xoá làm giọng ban đầu quay về "clone".
- `speaker_payload(speaker)`: dòng speakers -> dict theo schema Speaker cho sự kiện speaker.updated.
Dạng Speaker, cách đánh dấu stale dùng chung app.core.review để mọi router trả cùng một dạng.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core import review
from app.core.enums import ACTIVE_JOB_STATUSES, StageName, StageStatus, VoiceMode, VoiceSourceType
from app.db.models import Job, JobStage, Segment, Speaker, Voice
from app.db.session import get_for_update
from app.ids import speaker_id
from app.schemas.voices import VoiceOut, VoiceSourceSpeaker, VoiceSourceUpload

# SQLSTATE của PostgreSQL khi SELECT ... NOWAIT gặp dòng đang bị khoá.
LOCK_NOT_AVAILABLE = "55P03"
# Khâu diarize đã xong (hoặc bỏ qua vì job nhập sẵn nhân vật): options.tts.default_voice không còn được dùng.
_DIARIZE_FINISHED = frozenset({StageStatus.DONE.value, StageStatus.SKIPPED.value})


def voice_out(voice: Voice) -> VoiceOut:
    """Đối tượng voice đầy đủ của mọi response (ADR 0640)."""
    source: VoiceSourceUpload | VoiceSourceSpeaker
    if voice.source_type == VoiceSourceType.SPEAKER and voice.source_speaker_label:
        source = VoiceSourceSpeaker(
            job_id=voice.source_job_id, speaker_id=speaker_id(voice.source_speaker_label)
        )
    else:
        source = VoiceSourceUpload()
    return VoiceOut(
        id=voice.id,
        is_builtin=voice.owner_id is None,
        name=voice.name,
        gender=voice.gender,  # type: ignore[arg-type]
        duration=voice.duration,
        ref_text=voice.ref_text,
        source=source,
        consent_note=voice.consent_note,
        created_at=voice.created_at,
    )


# ---- Nơi đang dùng giọng ----
def assigned_speakers(db: Session, voice_id: str, owner_id: str | None) -> list[Speaker]:
    """Nhân vật đang gán giọng voice_id trong job của owner_id (None: mọi job), theo job rồi label.

    Đọc lại dữ liệu mới nhất của dòng (populate_existing) vì DELETE /voices đọc hai lần, trước và sau khi
    khoá.
    """
    stmt = (
        select(Speaker)
        .join(Job, Job.id == Speaker.job_id)
        .where(Speaker.voice_id == voice_id)
        .order_by(Speaker.job_id, Speaker.label)
        .execution_options(populate_existing=True)
    )
    if owner_id is not None:
        stmt = stmt.where(Job.owner_id == owner_id)
    return list(db.scalars(stmt).all())


def default_voice_jobs(db: Session, voice_id: str, owner_id: str | None) -> list[str]:
    """Job (của owner_id; None: mọi job) có options.tts.default_voice = voice_id, theo id.

    Khâu diarize gán giọng này cho mọi nhân vật mới của các job đó (Giao diện nội bộ, diarize).
    """
    stmt = select(Job.id).where(Job.options["tts"]["default_voice"].astext == voice_id).order_by(Job.id)
    if owner_id is not None:
        stmt = stmt.where(Job.owner_id == owner_id)
    return list(db.scalars(stmt).all())


@dataclass(frozen=True, slots=True)
class VoiceUsage:
    """Giọng đang được dùng ở đâu (mọi job, để xoá dòng voices không vấp khoá ngoại).

    speakers, default_jobs: mọi nhân vật gán giọng và mọi job lấy giọng làm giọng ban đầu. owned_jobs: các job
    thuộc chủ giọng; chỉ chúng được báo trong lỗi (VOICE_IN_USE chỉ xét job của chính người đó, không lộ job
    của tài khoản khác).
    """

    speakers: list[Speaker]
    default_jobs: list[str]
    owned_jobs: frozenset[str]

    @property
    def job_ids(self) -> set[str]:
        return {speaker.job_id for speaker in self.speakers} | set(self.default_jobs)

    @property
    def owned_speakers(self) -> list[Speaker]:
        return [speaker for speaker in self.speakers if speaker.job_id in self.owned_jobs]


def voice_usage(db: Session, voice_id: str, owner_id: str | None) -> VoiceUsage:
    """Nhân vật và job đang dùng giọng; owner_id None (giọng có sẵn) thì mọi job đều tính là của chủ."""
    speakers = assigned_speakers(db, voice_id, None)
    default_jobs = default_voice_jobs(db, voice_id, None)
    job_ids = {speaker.job_id for speaker in speakers} | set(default_jobs)
    if owner_id is None or not job_ids:
        owned = frozenset(job_ids)
    else:
        owned = frozenset(
            db.scalars(select(Job.id).where(Job.id.in_(job_ids), Job.owner_id == owner_id)).all()
        )
    return VoiceUsage(speakers=speakers, default_jobs=default_jobs, owned_jobs=owned)


# ---- Khoá trước khi xoá ----
def lock_jobs(db: Session, job_ids: Iterable[str], *, nowait: bool = False) -> dict[str, Job] | None:
    """Khoá các dòng jobs theo thứ tự id (FOR NO KEY UPDATE, thứ tự khoá jobs trước).

    nowait=True: gặp job đang bị giao dịch khác khoá thì trả None (không chờ, tránh chờ vòng khi đã giữ khoá
    dòng voices); savepoint giữ transaction ngoài dùng tiếp được. Job đã bị xoá thì bỏ qua.
    """
    locked: dict[str, Job] = {}
    for job_id in sorted(set(job_ids)):
        if not nowait:
            job = get_for_update(db, Job, job_id)
        else:
            try:
                with db.begin_nested():
                    job = get_for_update(db, Job, job_id, nowait=True)
            except OperationalError as exc:
                if getattr(exc.orig, "sqlstate", None) == LOCK_NOT_AVAILABLE:
                    return None
                raise
        if job is not None:
            locked[job_id] = job
    return locked


def lock_voice_for_delete(db: Session, voice_id: str) -> Voice | None:
    """SELECT ... FOR UPDATE dòng voices (gọi sau khi đã khoá jobs): giao dịch khác không gán thêm giọng này
    được nữa (khoá ngoại speakers.voice_id cần FOR KEY SHARE) cho tới khi xoá xong."""
    return get_for_update(db, Voice, voice_id, key_update=True)


def diarize_finished(db: Session, job_id: str) -> bool:
    status = db.scalar(
        select(JobStage.status).where(JobStage.job_id == job_id, JobStage.stage == StageName.DIARIZE.value)
    )
    return status in _DIARIZE_FINISHED


def blocking_jobs(db: Session, jobs: Mapping[str, Job], usage: VoiceUsage) -> list[str]:
    """Job của chủ giọng đang queued hoặc running còn cần giọng: có nhân vật gán giọng, hoặc lấy giọng làm
    giọng ban đầu mà khâu diarize chưa xong (diarize sắp gán giọng cho mọi nhân vật). Trả id theo thứ tự."""
    speaker_jobs = {speaker.job_id for speaker in usage.speakers}
    default_jobs = set(usage.default_jobs)
    busy: list[str] = []
    for job_id in sorted(jobs):
        if job_id not in usage.owned_jobs or jobs[job_id].status not in ACTIVE_JOB_STATUSES:
            continue
        if job_id in speaker_jobs or (job_id in default_jobs and not diarize_finished(db, job_id)):
            busy.append(job_id)
    return busy


# ---- Gỡ giọng ----
@dataclass(frozen=True, slots=True)
class DetachResult:
    """Kết quả gỡ giọng.

    affected: số câu đã có giọng của từng nhân vật (job_id, label), tức affected_segments của speaker.updated.
    stale: các câu vừa chuyển sang tts.stale theo job (phát segment.updated).
    """

    affected: dict[tuple[str, str], int]
    stale: dict[str, list[Segment]] = field(default_factory=dict)


def detach_voice(db: Session, speakers: Sequence[Speaker]) -> DetachResult:
    """Gỡ giọng khỏi các nhân vật (người gọi đã khoá dòng jobs của họ); không commit.

    Mỗi nhân vật về voice_mode clone, voice_id NULL; mọi câu đã có giọng của nhân vật bị tts.stale=true (câu
    chưa stale tăng version, app.core.review.mark_tts_stale) và job completed có câu như vậy thì
    outputs_stale=true, giống PATCH speaker đổi giọng. Job có nhân vật bị gỡ tăng data_version.
    """
    affected: dict[tuple[str, str], int] = {}
    stale: dict[str, list[Segment]] = defaultdict(list)
    by_job: dict[str, list[Speaker]] = defaultdict(list)
    for speaker in speakers:
        by_job[speaker.job_id].append(speaker)
    for job_id, job_speakers in by_job.items():
        job = db.get(Job, job_id)
        for speaker in job_speakers:
            segments = db.scalars(
                select(Segment)
                .where(Segment.job_id == job_id, Segment.speaker_label == speaker.label)
                .order_by(Segment.start_sec, Segment.idx)
            ).all()
            with_tts = [seg for seg in segments if review.segment_has_tts(seg)]
            affected[(job_id, speaker.label)] = len(with_tts)
            stale[job_id].extend(review.mark_tts_stale(with_tts))
            if with_tts and job is not None:
                review.mark_outputs_stale(job)
            speaker.voice_mode = VoiceMode.CLONE.value
            speaker.voice_id = None
        if job is not None:
            review.bump_data_version(job)
    db.flush()
    return DetachResult(affected=affected, stale={job_id: segs for job_id, segs in stale.items() if segs})


def reset_default_voice(jobs: Iterable[Job]) -> list[str]:
    """options.tts.default_voice của các job về "clone" (giọng ban đầu đã bị xoá) và tăng data_version để
    runner xuất lại job.json trước lần chạy sau. Trả id các job đã đổi. Không flush, không commit."""
    changed: list[str] = []
    for job in jobs:
        options = dict(job.options or {})
        tts = dict(options.get("tts") or {})
        tts["default_voice"] = VoiceMode.CLONE.value
        options["tts"] = tts
        job.options = options  # gán lại cả giá trị: cột JSONB không theo dõi sửa tại chỗ
        review.bump_data_version(job)
        changed.append(job.id)
    return changed


def speaker_payload(speaker: Speaker) -> dict[str, Any]:
    """Nhân vật theo schema Speaker (JSON) cho sự kiện speaker.updated."""
    return review.speaker_payload(speaker.job_id, speaker)


__all__ = [
    "DetachResult",
    "VoiceUsage",
    "assigned_speakers",
    "blocking_jobs",
    "default_voice_jobs",
    "detach_voice",
    "diarize_finished",
    "lock_jobs",
    "lock_voice_for_delete",
    "reset_default_voice",
    "speaker_payload",
    "voice_out",
    "voice_usage",
]
