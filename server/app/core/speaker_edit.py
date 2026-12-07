"""Sửa người nói của từng câu (docs/adr/1005): chuyển câu sang nhân vật có sẵn, tách câu thành nhân vật mới.

Dùng chung cho POST /jobs/{job_id}/speakers/{speaker_id}/assign và POST /jobs/{job_id}/speakers/split, cùng
luật với gộp nhân vật (POST speakers/merge):
- câu đổi người nói tăng version; câu đã có giọng tts.stale=true (job completed thì outputs_stale=true); job
  đã dịch thì câu có vi bị translation.stale=true vì cặp người nói - người nghe đổi; addressee trùng người nói
  mới thì về null (không ai tự gọi mình); người nói do người dùng quyết (speaker_source user, cờ
  speaker_conflict bỏ, speaker_confidence và speaker_reason về null, docs/adr/1017);
- nhân vật cũ không còn câu nào thì bị xoá như nhân vật nguồn của merge: ô ma trận của họ bị bỏ, addressee trỏ
  tới họ chuyển sang nhân vật nhận câu, refs/SPK_n.wav xoá sau commit;
- mẫu giọng auto của nhân vật cũ có span nằm trong câu vừa chuyển đi (giọng người khác lẫn vào) thì cắt lại
  từ câu còn lại; nhân vật mới hoặc nhân vật nhận câu chưa có mẫu thì cắt mẫu từ câu của họ (pick_ref_spans).
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audio_ops import SILENCE_MAX_VOLUME_DB, AudioToolError, Span, max_volume_db, render_spans
from app.core.enums import RefSource, SpeakerSource, VoiceMode
from app.core.review import mark_outputs_stale, recount_speaker, segment_has_tts, to_label, translate_done
from app.core.storage import ref_audio_path, ref_audio_rel, refs_dir, stems_vocals_path
from app.db.models import Job, JobAddressMatrix, Segment, Speaker
from app.settings import get_settings

SPAN_EPS = 0.02                 # mốc câu có 2 chữ số thập phân
MIN_REF_SEGMENT_SEC = 1.0       # câu ngắn hơn thế không dùng làm mẫu giọng


@dataclass
class EditResult:
    """Kết quả một lần sửa: câu đã đổi (idx -> trường đổi), nhân vật bị xoá, nhân vật đổi mẫu."""

    fields: dict[int, set[str]] = field(default_factory=dict)
    segments: dict[int, Segment] = field(default_factory=dict)
    moved: int = 0
    removed: list[Speaker] = field(default_factory=list)
    removed_files: list[Path] = field(default_factory=list)
    ref_changed: list[Speaker] = field(default_factory=list)
    matrix_changed: bool = False

    def touch(self, seg: Segment, name: str) -> None:
        if seg.idx not in self.fields:
            self.fields[seg.idx] = set()
            self.segments[seg.idx] = seg
        self.fields[seg.idx].add(name)


def mark_speaker_by_user(seg: Segment) -> bool:
    """Người dùng đã chọn người nói của câu (docs/adr/1017): speaker_source user, bỏ cờ speaker_conflict,
    độ tin và lý do của máy không còn áp dụng. Trả True khi cờ speaker_conflict vừa được bỏ (flags đổi)."""
    had_conflict = bool(seg.speaker_conflict)
    seg.speaker_source = SpeakerSource.USER.value
    seg.speaker_conflict = False
    seg.speaker_confidence = None
    seg.speaker_reason = None
    return had_conflict


def job_segments(db: Session, job_id: str) -> list[Segment]:
    return list(
        db.scalars(select(Segment).where(Segment.job_id == job_id).order_by(Segment.start_sec, Segment.idx))
    )


def next_label(db: Session, job_id: str) -> str:
    """SPK_<lớn nhất + 1> (nhãn đã xoá không dùng lại trong cùng lần sửa vì đã commit trước)."""
    labels = db.scalars(select(Speaker.label).where(Speaker.job_id == job_id)).all()
    used = [int(lbl.split("_", 1)[1]) for lbl in labels]
    return f"SPK_{max(used) + 1 if used else 0}"


def default_voice(job: Job) -> tuple[str, str | None]:
    """voice_mode, voice_id của nhân vật mới theo options.tts.default_voice như khâu diarize."""
    dv = str(((job.options or {}).get("tts") or {}).get("default_voice") or "clone")
    if dv == "clone":
        return VoiceMode.CLONE.value, None
    return VoiceMode.VOICE.value, dv


def move_segments(
    db: Session, job: Job, segments: Iterable[Segment], target: str, result: EditResult
) -> set[str]:
    """Chuyển câu sang nhãn target. Trả các nhãn cũ bị mất câu."""
    translated = translate_done(job)
    old: set[str] = set()
    for seg in segments:
        if seg.speaker_label == target:
            continue
        if seg.speaker_label is not None:
            old.add(seg.speaker_label)
        seg.speaker_label = target
        result.touch(seg, "speaker")
        if mark_speaker_by_user(seg):
            result.touch(seg, "flags")
        result.moved += 1
        if segment_has_tts(seg) and not seg.tts_stale:
            seg.tts_stale = True
            result.touch(seg, "tts")
        if to_label(seg.addressee) == target:
            seg.addressee = None
            result.touch(seg, "addressee")
        if translated and seg.vi is not None and not seg.vi_stale:
            seg.vi_stale = True
            result.touch(seg, "translation.stale")
        seg.version = int(seg.version or 1) + 1
    if any("tts" in f for f in result.fields.values()):
        mark_outputs_stale(job)
    return old


def drop_empty_speakers(
    db: Session, job: Job, labels: Iterable[str], absorb: str, result: EditResult
) -> None:
    """Nhân vật không còn câu nào bị xoá; addressee trỏ tới họ chuyển sang absorb; ô ma trận của họ bị bỏ."""
    db.flush()
    empty: list[Speaker] = []
    for label in sorted(labels):
        sp = db.get(Speaker, (job.id, label))
        if sp is None:
            continue
        recount_speaker(db, sp)
        if sp.segment_count == 0:
            empty.append(sp)
    if not empty:
        return
    gone = {sp.label for sp in empty}
    translated = translate_done(job)
    for seg in job_segments(db, job.id):
        if to_label(seg.addressee) in gone:
            seg.addressee = absorb if seg.speaker_label != absorb else None
            result.touch(seg, "addressee")
            if translated and seg.vi is not None and not seg.vi_stale:
                seg.vi_stale = True
                result.touch(seg, "translation.stale")
            seg.version = int(seg.version or 1) + 1
    matrix = db.get(JobAddressMatrix, job.id)
    if matrix is not None:
        matrix.cells = [c for c in (matrix.cells or [])
                        if to_label(c.get("from")) not in gone and to_label(c.get("to")) not in gone]
        for attr in ("self_terms", "suggested_self_terms"):
            terms = dict(getattr(matrix, attr) or {})
            setattr(matrix, attr, {k: v for k, v in terms.items() if to_label(k) not in gone})
        result.matrix_changed = True
    for sp in empty:
        result.removed_files.append(ref_audio_path(job.id, sp.label))
        result.removed.append(sp)
        db.delete(sp)
    db.flush()


def bump_matrix(db: Session, job: Job, result: EditResult) -> JobAddressMatrix | None:
    """Ma trận đổi version khi cặp người nói - người nghe đổi (câu chuyển hoặc nhân vật bị xoá)."""
    matrix = db.get(JobAddressMatrix, job.id)
    if matrix is None or not (result.matrix_changed or result.moved):
        return None
    matrix.version = int(matrix.version or 1) + 1
    result.matrix_changed = True
    return matrix


def _overlaps(a: float, b: float, c: float, d: float) -> bool:
    return min(b, d) - max(a, c) > SPAN_EPS


def pick_ref_spans(all_segments: Sequence[Segment], label: str) -> tuple[list[Span], str | None]:
    """Câu của label không chồng câu người khác, dài >= 1 s, dài trước, tổng tới VOICE_NORMALIZED_MAX_SEC
    (cắt câu cuối cho vừa); tổng dưới REF_AUDIO_MIN_SEC thì không có mẫu. Trả spans theo thời gian và lời mẫu
    (khi mọi span là trọn câu)."""
    settings = get_settings()
    own = [s for s in all_segments if s.speaker_label == label]
    others = [s for s in all_segments if s.speaker_label != label]
    clean = [s for s in own
             if float(s.end_sec) - float(s.start_sec) >= MIN_REF_SEGMENT_SEC
             and not any(_overlaps(float(s.start_sec), float(s.end_sec), float(o.start_sec), float(o.end_sec))
                         for o in others)]
    clean.sort(key=lambda s: (-(float(s.end_sec) - float(s.start_sec)), float(s.start_sec)))
    chosen: list[tuple[Segment, Span]] = []
    total = 0.0
    cap = float(settings.VOICE_NORMALIZED_MAX_SEC)
    for s in clean:
        if total >= cap - SPAN_EPS:
            break
        start, end = float(s.start_sec), float(s.end_sec)
        end = min(end, start + (cap - total))
        chosen.append((s, Span(start, end)))
        total += end - start
    if total < float(settings.REF_AUDIO_MIN_SEC) - 1e-6:
        return [], None
    chosen.sort(key=lambda sv: sv[1].start)
    whole = all(abs(sp.end - float(seg.end_sec)) <= SPAN_EPS for seg, sp in chosen)
    text = " ".join(seg.text.strip() for seg, _ in chosen if seg.text.strip()) if whole else None
    return [sp for _, sp in chosen], (text or None)


def ref_needs_recut(sp: Speaker, moved_away: Sequence[Segment]) -> bool:
    """Mẫu auto có span nằm trong câu vừa chuyển sang người khác, hoặc nhân vật chưa có mẫu dùng được."""
    if not sp.ref_spans or float(sp.ref_duration or 0.0) <= 0.0:
        return True
    if not ref_audio_path(sp.job_id, sp.label).is_file():
        return True
    if sp.ref_source != RefSource.AUTO.value:
        return False
    for span in sp.ref_spans:
        a, b = float(span.get("start", 0.0)), float(span.get("end", 0.0))
        if any(_overlaps(a, b, float(s.start_sec), float(s.end_sec)) for s in moved_away):
            return True
    return False


def recut_ref(db: Session, job: Job, sp: Speaker, result: EditResult, ref_lang: str | None) -> None:
    """Cắt lại mẫu auto của sp từ câu của họ (ffmpeg từ stems/vocals.wav, như PUT ref-audio). Không đủ lời
    hay không có vocals: mẫu rỗng (ref_duration 0, spans []), file cũ bị xoá sau commit; trang báo chưa có
    đoạn mẫu. Không ném lỗi: sửa người nói vẫn lưu được."""
    db.flush()
    spans, text = pick_ref_spans(job_segments(db, job.id), sp.label)
    vocals = stems_vocals_path(job.id)
    settings = get_settings()
    duration = 0.0
    if spans and vocals.is_file():
        directory = refs_dir(job.id)
        directory.mkdir(parents=True, exist_ok=True)
        staging = directory / f".{sp.label}.auto.wav"
        try:
            duration = render_spans(vocals, spans, staging, max_sec=settings.VOICE_NORMALIZED_MAX_SEC)
            if max_volume_db(staging) <= SILENCE_MAX_VOLUME_DB:
                duration = 0.0
            else:
                staging.replace(ref_audio_path(job.id, sp.label))
        except AudioToolError:
            duration = 0.0
        finally:
            with contextlib.suppress(FileNotFoundError):
                staging.unlink()
    if duration <= 0.0:
        spans, text = [], None
        result.removed_files.append(ref_audio_path(job.id, sp.label))
    sp.ref_audio = ref_audio_rel(sp.label)
    sp.ref_spans = [{"start": round(s.start, 2), "end": round(s.end, 2)} for s in spans]
    sp.ref_duration = round(duration, 2)
    sp.ref_source = RefSource.AUTO.value
    sp.ref_text = text
    sp.ref_lang = ref_lang if text else None
    if sp not in result.ref_changed:
        result.ref_changed.append(sp)
    if sp.voice_mode in (VoiceMode.CLONE.value, VoiceMode.CLONE_PER_LINE.value):
        stale = [s for s in job_segments(db, job.id) if s.speaker_label == sp.label and segment_has_tts(s)
                 and not s.tts_stale]
        for seg in stale:
            seg.tts_stale = True
            seg.version = int(seg.version or 1) + 1
            result.touch(seg, "tts")
        if stale:
            mark_outputs_stale(job)


__all__ = ["EditResult", "bump_matrix", "default_voice", "drop_empty_speakers", "job_segments",
           "mark_speaker_by_user", "move_segments", "next_label", "pick_ref_spans", "recut_ref",
           "ref_needs_recut"]
