"""mix_and_render: dựng MixInput từ job.json rồi gọi adapter trộn (mục Giao diện nội bộ).

    mix_and_render(mixer, job, job_dir, run_no, ducking_db=-12.0, max_atempo=1.3, max_total_speedup=1.3,
                   loudness_lufs=-16.0, burn_subtitles=False, progress=None) -> dict

Câu nói theo cụm (seg.tts.pieces của khâu tts, docs/adr/1016) thành nhiều PieceClip, mỗi mảnh đặt tại chỗ cụm
gốc bắt đầu, lấn tối đa 0,3 giây vào khoảng ngừng sau, đọc trong [0,95; 1,25] (piece_specs). Từ ADR 1025
(stages.mix.pieces.keep_pauses) mảnh sau cách mảnh trước đúng bằng khoảng ngừng của diễn viên, sớm hơn chỗ cụm
gốc bắt đầu tối đa 1 s, và mảnh cắt hỏng (quá ngắn so với số âm tiết) được gộp vào mảnh kề. Mức giọng Việt
từng
câu được khớp theo giọng gốc (dubcore.mix.level, docs/adr/1015) và độ to đích có thể theo tiếng gốc.

Mỗi câu có tts.audio thành một MixClip đặt tại chỗ diễn viên bắt đầu nói theo mốc từng từ (dubcore.core.timing,
docs/adr/1008; không có mốc từ thì start), khe là tts.target_duration (thiếu thì độ dài đoạn nói), pre_speedup là
phần đã tăng tốc ở khâu tts (tts.total_speedup, thiếu thì tts.meta.total_speedup rồi tts.pre_speed). Ngân sách
đưa cho adapter là min(max_total_speedup, max_atempo), nên atempo của câu dài hơn khe bằng
min(max_atempo, max_total_speedup / pre_speedup, duration / target_duration); câu ngắn hơn khe đọc chậm lại tới
min_atempo của adapter (dubcore.mix.plan). Kế hoạch từng câu
(dubcore.mix.plan) tính một lần ở đây và đưa kèm RenderInput để adapter dùng đúng cùng số. Kết quả ghi vào
output/r{run_no}/dubbed.mp4 (khi có hình) và output/r{run_no}/vi_audio.wav; file tạm ở mix/. Khi có hình,
RenderInput.out_preview là output/r{run_no}/preview.mp4: adapter bật preview (ffmpeg_mix, mặc định) ghi bản
xem trước 480p cho trình phát web vào đó; bản cũ cùng lượt bị xoá trước khi trộn nên preview chỉ có khi lần
trộn này tạo ra. Hàm không ghi job.json: khâu mix (dubcore.mix.stage) ghi outputs và cập nhật tts từng câu.

Câu keep_original (câu không lời: tiếng hét, tiếng cười, cảm thán; docs/adr/0997) không có clip giọng Việt
(kể cả khi còn khối tts cũ). keep_spans(job) cho các khoảng phát lại giọng gốc: [start - 0,1 giây, end +
0,1 giây], gộp khoảng chồng nhau, không lấn vào khoảng [start, end] của câu lồng tiếng nào (mọi câu không
giữ tiếng gốc; cắt tại đầu câu lồng tiếng kế tiếp, bắt đầu sau cuối câu lồng tiếng trước).
RenderInput.keep_spans và vocals (stems/vocals.wav) đưa cho adapter; adapter đặt đoạn stem giọng gốc đó
(fade 30 ms) cùng track giọng, nên có trong cả vi_audio.wav, dubbed.mp4 và preview.

Lưới an toàn "không bỏ sót lời thoại" (docs/adr/1013, lồng tiếng trước rồi mới duyệt nên câu thiếu giọng Việt
không còn bị chặn ở bước duyệt): mix_and_render dùng original_voice(job) thay keep_spans. Câu có giọng Việt
(has_vi_voice: không keep_original, có lời Việt, có tts.audio) là câu lồng tiếng; giọng gốc được phát lại ở
câu keep_original, ở câu không có giọng Việt (chưa có lời Việt hoặc chưa có tts.audio) và ở các đoạn
uncovered_speech của khâu asr (có tiếng mà không câu nào phủ), cùng cách đệm, gộp và cắt quanh [start, end]
của câu lồng tiếng như keep_spans, nên giọng gốc và giọng Việt không bao giờ phát chồng nhau ở cùng một câu.
original_fallback=False (stages.mix.original_fallback) trở lại cách cũ: chỉ câu keep_original.

Tiếng không lời giữa các câu (tiếng thở dài, tiếng thở, nấc, sụt sịt; docs/adr/1023): khâu asr không ra câu
và VAD không coi là lời nên trước đây bị mất. dubcore.mix.sounds tìm chúng trên stems/vocals.wav theo mức năng
lượng, ngoài khe các câu lồng tiếng và phần đuôi lời liền câu; các khoảng đó được gộp vào khoảng phát giọng
gốc (outputs.original_voice.sounds là riêng phần này). stages.mix.vocal_sounds: false thì tắt.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import soundfile as sf

from dubcore.audio.levels import gated_db
from dubcore.audio.probe import probe_media
from dubcore.core import jobfile
from dubcore.core.interfaces import MixClip, Mixer, MixInput, ProgressFn, StageError
from dubcore.core.progress import null_progress, scaled
from dubcore.core.timing import phrases, segment_speech_window
from dubcore.mix.level import (
    LevelPolicy,
    auto_ducking_db,
    bleed_report,
    clip_level,
    match_gains,
    source_levels,
)
from dubcore.mix.loudness import measure_loudness
from dubcore.mix.plan import ClipPlan, PieceClip, SegmentClip, floor4, plan_clips, with_levels
from dubcore.mix.sounds import VocalSoundPolicy, vocal_sound_spans
from dubcore.mix.subtitles import render_subtitles
from dubcore.translate.budget import count_syllables

log = logging.getLogger(__name__)

SUBTITLES_NAME = "subtitles.srt"
KEEP_PAD_S = 0.1          # đệm hai đầu khoảng giữ tiếng gốc
KEEP_MIN_S = 0.05         # khoảng ngắn hơn (sau khi cắt tránh câu lồng tiếng) thì bỏ
PIECE_MAX_EXTEND_S = 0.3  # mảnh được lấn tối đa chừng này vào khoảng ngừng sau (docs/adr/1016)
PIECE_EXTEND_GAP_S = 0.05 # ... nhưng dừng trước cụm hoặc câu kế tiếp chừng này
PIECE_MIN_ATEMPO = 0.95   # mảnh ngắn hơn cụm gốc đọc chậm tới mức này (0,85 trước ADR 1025: nghe lề mề)
PIECE_MAX_ATEMPO = 1.25   # mảnh dài hơn cụm gốc (cộng phần lấn) tăng tốc tới mức này, trong ngân sách chung
PIECE_MIN_S_PER_SYLLABLE = 0.07   # mảnh ngắn hơn chừng này mỗi âm tiết là cắt hỏng: gộp vào mảnh kề
PIECE_CUT_MAX_REL_DB = -30.0   # điểm cắt thấp hơn mức lời của file chừng này: trong khoảng lặng (ADR 1026)
PIECE_CUT_PROBE_S = 0.015      # đo mức trong ±chừng này giây quanh điểm cắt
SOURCE_LUFS_RANGE = (-30.0, -10.0)   # độ to đích theo bản gốc được kẹp trong khoảng này
SOUND_VOICE_GAP_S = 0.1  # tiếng không lời (ADR 1023) cách chỗ giọng Việt dứt ít nhất chừng này
OPENING_GUARD_S = 0.08   # khoảng ngừng giữa câu mở cho tiếng thở cách chữ gốc ít nhất chừng này (ADR 1026)
OPENING_MIN_S = 0.15     # ... và dài ít nhất chừng này


@dataclass(frozen=True)
class PiecePolicy:
    """stages.mix.pieces: cách đặt mảnh của câu nói theo cụm (docs/adr/1016, 1025)."""

    min_atempo: float = PIECE_MIN_ATEMPO
    max_atempo: float = PIECE_MAX_ATEMPO
    keep_pauses: bool = True        # mảnh sau cách mảnh trước đúng bằng khoảng ngừng của diễn viên
    max_lead_s: float = 1.0         # ... sớm hơn chỗ cụm gốc bắt đầu tối đa chừng này
    same_tempo: bool = True         # mọi mảnh của một câu cùng một atempo (ADR 1026)

    @classmethod
    def from_cfg(cls, value: Any) -> "PiecePolicy":
        if not isinstance(value, Mapping):
            return cls()
        d = cls()
        return cls(min_atempo=min(1.0, max(0.5, float(value.get("min_atempo", d.min_atempo)))),
                   max_atempo=max(1.0, float(value.get("max_atempo", d.max_atempo))),
                   keep_pauses=bool(value.get("keep_pauses", d.keep_pauses)),
                   max_lead_s=max(0.0, float(value.get("max_lead_s", d.max_lead_s))),
                   same_tempo=bool(value.get("same_tempo", d.same_tempo)))


@dataclass
class RenderInput(MixInput):
    """MixInput kèm phần riêng của một job: thư mục file tạm (mix/), độ dài timeline, kế hoạch từng câu, chỗ
    ghi bản xem trước 480p (out_preview, chỉ khi có hình) và bản có phụ đề Việt trong hình (out_subtitled cùng
    subtitled_srt, docs/adr/1037).

    Adapter đọc các trường này bằng getattr nên vẫn nhận MixInput thường (khi đó tự tính kế hoạch, dùng
    thư mục tạm cạnh out_audio và không ghi bản xem trước)."""

    work_dir: Path | None = None
    duration: float | None = None
    plan: list[ClipPlan] | None = None
    out_preview: Path | None = None
    keep_spans: list[tuple[float, float]] | None = None   # giây trên timeline: phát lại giọng gốc (ADR 0997)
    vocals: Path | None = None                            # stems/vocals.wav
    out_subtitled: Path | None = None                     # output/r{n}/dubbed_subtitled.mp4
    subtitled_srt: Path | None = None                     # phụ đề ghép vào out_subtitled


def _num(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)) \
            and float(value) > 0:
        return float(value)
    return None


def pre_speedup_of(tts: Mapping[str, Any]) -> float:
    """Phần tăng tốc đã dùng ở khâu tts: total_speedup (code khung), meta.total_speedup (bộ metric) hoặc
    pre_speed (mục Giao diện nội bộ); không có thì 1."""
    meta = tts.get("meta") if isinstance(tts.get("meta"), Mapping) else {}
    for value in (tts.get("total_speedup"), meta.get("total_speedup"), tts.get("pre_speed")):
        v = _num(value)
        if v is not None:
            return v
    return 1.0


def has_vi_voice(seg: Mapping[str, Any]) -> bool:
    """Câu được lồng tiếng trong bản trộn: không keep_original, có lời Việt, có tts.audio (docs/adr/1013)."""
    tts = seg.get("tts")
    vi = seg.get("vi")
    return (not seg.get("keep_original") and isinstance(vi, str) and bool(vi.strip())
            and isinstance(tts, Mapping) and bool(tts.get("audio")))


def piece_specs(seg: Mapping[str, Any], next_onset: float | None,
                wav_path: Path | None = None) -> list[dict[str, float]]:
    """Các mảnh hợp lệ của câu nói theo cụm (seg.tts.pieces do khâu tts ghi, docs/adr/1016), kèm phần được lấn
    `extend`; không có hoặc hỏng (ít hơn 2 mảnh, mốc không tăng dần) thì []. Có wav_path thì điểm cắt không
    nằm trong khoảng lặng của file (cắt ngang tiếng) được gộp lại (docs/adr/1026)."""
    tts = seg.get("tts")
    raw = tts.get("pieces") if isinstance(tts, Mapping) else None
    if not isinstance(raw, list) or len(raw) < 2:
        return []
    specs: list[dict[str, float]] = []
    for item in raw:
        if not isinstance(item, Mapping):
            return []
        vals = [_num_or_none(item.get(k)) for k in ("start", "end", "file_start", "file_end")]
        if any(v is None for v in vals):
            return []
        a, b, fa, fb = (float(v) for v in vals)   # type: ignore[arg-type]
        if b <= a or fb <= fa or fa < 0:
            return []
        if specs and (a < specs[-1]["start"] or fa < specs[-1]["file_start"]):
            return []
        specs.append({"start": a, "end": b, "file_start": fa, "file_end": fb,
                      "syllables": float(count_syllables(str(item.get("text") or "")))})
    specs = _merge_broken_pieces(specs)
    if wav_path is not None and len(specs) >= 2:
        specs = _merge_loud_cuts(specs, wav_path)
    if len(specs) < 2:
        return []
    for k, spec in enumerate(specs):
        nxt = specs[k + 1]["start"] if k + 1 < len(specs) else next_onset
        room = PIECE_MAX_EXTEND_S if nxt is None else nxt - spec["end"] - PIECE_EXTEND_GAP_S
        spec["extend"] = round(max(0.0, min(PIECE_MAX_EXTEND_S, room)), 3)
    return specs


def _merge_broken_pieces(specs: list[dict[str, float]]) -> list[dict[str, float]]:
    """Gộp mảnh cắt hỏng (file ngắn hơn PIECE_MIN_S_PER_SYLLABLE mỗi âm tiết của đoạn Việt, ví dụ "thì gân
    cốt" chỉ có 0,06 s) vào mảnh sau, mảnh cuối thì vào mảnh trước (docs/adr/1025)."""
    out = [dict(s) for s in specs]
    k = 0
    while len(out) >= 2 and k < len(out):
        sp = out[k]
        if sp["file_end"] - sp["file_start"] >= PIECE_MIN_S_PER_SYLLABLE * sp.get("syllables", 0.0):
            k += 1
            continue
        a, b = (k, k + 1) if k + 1 < len(out) else (k - 1, k)
        x, y = out[a], out[b]
        out[a] = {"start": x["start"], "end": y["end"], "file_start": x["file_start"],
                  "file_end": y["file_end"], "syllables": x.get("syllables", 0.0) + y.get("syllables", 0.0)}
        del out[b]
        k = max(0, a)
    return out


def _merge_loud_cuts(specs: list[dict[str, float]], wav_path: Path) -> list[dict[str, float]]:
    """Gộp hai mảnh kề nhau khi điểm cắt giữa chúng không nằm trong khoảng lặng: mức trong ±PIECE_CUT_PROBE_S
    quanh điểm cắt cao hơn (mức lời có cổng của file + PIECE_CUT_MAX_REL_DB). Cắt ngang tiếng rồi chèn khoảng
    ngừng làm giọng bị cụt, sập xuống ở chỗ ngắt (docs/adr/1026). Đọc file lỗi thì giữ nguyên."""
    try:
        x, sr = sf.read(str(wav_path), dtype="float32", always_2d=True)
    except Exception:   # file hỏng: để bước sau báo lỗi như cũ
        return specs
    mono = x.mean(axis=1)
    level = gated_db(mono, int(sr))
    if level is None:
        return specs
    limit = 10 ** ((level + PIECE_CUT_MAX_REL_DB) / 10.0)
    out = [dict(specs[0])]
    for sp in specs[1:]:
        cut = float(sp["file_start"])
        a = max(0, int((cut - PIECE_CUT_PROBE_S) * sr))
        b = min(len(mono), int((cut + PIECE_CUT_PROBE_S) * sr))
        power = float(np.mean(np.square(mono[a:b], dtype=np.float64))) if b > a else 0.0
        if power <= limit:
            out.append(dict(sp))
            continue
        prev = out[-1]
        out[-1] = {"start": prev["start"], "end": sp["end"], "file_start": prev["file_start"],
                   "file_end": sp["file_end"],
                   "syllables": prev.get("syllables", 0.0) + sp.get("syllables", 0.0)}
    return out


def job_clips(job: Mapping[str, Any], job_dir: Path,
              pieces: PiecePolicy | None = None) -> tuple[list[MixClip], list[int]]:
    """MixClip của các câu đã có giọng Việt (has_vi_voice, theo start), kèm id câu tương ứng (mỗi clip một id;
    câu nói theo cụm có nhiều mảnh PieceClip cùng id). Thiếu file giọng thì lỗi."""
    policy = pieces or PiecePolicy()
    clips: list[MixClip] = []
    ids: list[int] = []
    segments = [s for s in job.get("segments") or [] if isinstance(s, Mapping)]
    ordered = sorted(segments, key=lambda s: (float(s["start"]), int(s["id"])))
    onsets = sorted(segment_speech_window(s)[0] for s in ordered)
    for seg in ordered:
        if not has_vi_voice(seg):
            continue
        tts = seg["tts"]
        path = jobfile.abs_path(job_dir, str(tts["audio"]))
        sid = int(seg["id"])
        if not path.is_file():
            raise StageError("STAGE_FAILED", f"Thiếu file giọng {tts['audio']} của câu {jobfile.seg_id(sid)}",
                             {"segment_id": jobfile.seg_id(sid), "missing": str(tts["audio"])})
        # Đặt câu ở chỗ diễn viên bắt đầu nói, dài bằng đoạn nói (docs/adr/1008).
        onset, offset = segment_speech_window(seg)
        next_onset = next((o for o in onsets if o > onset + 1e-6), None)
        pre = pre_speedup_of(tts)
        specs = piece_specs(seg, next_onset, path)
        if specs:
            # Câu nói theo cụm (docs/adr/1016): mỗi mảnh đặt tại chỗ cụm gốc bắt đầu (keep_pauses: cách mảnh
            # trước đúng bằng khoảng ngừng gốc, docs/adr/1025).
            for k, spec in enumerate(specs):
                pause = round(spec["start"] - specs[k - 1]["end"], 3) if k else None
                clips.append(PieceClip(wav_path=path, start=spec["start"],
                                       target_duration=max(0.01, spec["end"] - spec["start"]),
                                       pre_speedup=pre, segment_id=sid, src_start=spec["file_start"],
                                       src_end=spec["file_end"], piece=k, extend=spec["extend"],
                                       min_atempo=policy.min_atempo, max_atempo=policy.max_atempo,
                                       pause_before=pause))
                ids.append(sid)
            continue
        # khe là cửa sổ nói (docs/adr/1008); câu nói theo cụm mà khâu tts không cắt được mảnh có
        # target_duration ngắn hơn cửa sổ (chỉ tính thời gian nói), nên lấy số lớn hơn
        target = max(_num(tts.get("target_duration")) or 0.0, max(0.01, offset - onset))
        clips.append(SegmentClip(wav_path=path, start=onset, target_duration=target, pre_speedup=pre,
                                 segment_id=sid))
        ids.append(sid)
    return clips, ids


def keep_spans(job: Mapping[str, Any], pad: float = KEEP_PAD_S, min_len: float = KEEP_MIN_S,
               duration: float | None = None) -> list[tuple[float, float]]:
    """Khoảng (giây) phát lại giọng gốc cho các câu keep_original, theo thời gian (xem đầu module). Mọi câu
    không keep_original đều coi là câu lồng tiếng (ADR 0997); khâu mix dùng original_voice."""
    segments = [s for s in job.get("segments") or [] if isinstance(s, Mapping)]
    dubbed = [(float(s["start"]), float(s["end"])) for s in segments if not s.get("keep_original")]
    kept = [(float(s["start"]), float(s["end"])) for s in segments if s.get("keep_original")]
    return _cut_spans(kept, dubbed, pad, min_len, duration)


@dataclass(frozen=True)
class OriginalVoice:
    """Chỗ phát lại giọng gốc của một lần trộn (docs/adr/1013)."""

    spans: list[tuple[float, float]]     # khoảng trên timeline (đã đệm, gộp, cắt quanh câu lồng tiếng)
    no_voice_ids: list[int]              # câu không keep_original mà chưa có giọng Việt: phát giọng gốc
    uncovered: list[tuple[float, float]]  # uncovered_speech của khâu asr đã đưa vào
    sounds: list[tuple[float, float]] = field(default_factory=list)   # tiếng không lời (ADR 1023)


def inner_openings(job: Mapping[str, Any], fallback: bool = True) -> list[tuple[float, float, float, float]]:
    """Khoảng ngừng giữa các cụm lời (dubcore.core.timing.phrases) của câu bị chặn (dubbed_ranges), cách chữ
    gốc OPENING_GUARD_S: (đầu, cuối, đầu câu, cuối câu) cho dubcore.mix.sounds (docs/adr/1026)."""
    out: list[tuple[float, float, float, float]] = []
    for seg in job.get("segments") or []:
        if not isinstance(seg, Mapping):
            continue
        if (fallback and not has_vi_voice(seg)) or (not fallback and seg.get("keep_original")):
            continue
        found = phrases(seg)
        for p, q in zip(found, found[1:]):
            a, b = float(p.end) + OPENING_GUARD_S, float(q.start) - OPENING_GUARD_S
            if b - a >= OPENING_MIN_S:
                out.append((round(a, 3), round(b, 3), float(seg["start"]), float(seg["end"])))
    return out


def dubbed_ranges(job: Mapping[str, Any], fallback: bool = True) -> list[tuple[float, float]]:
    """[start, end] của các câu mà giọng gốc không được phát: câu có giọng Việt (has_vi_voice); fallback=False
    thì mọi câu không keep_original (cách trước ADR 1013)."""
    segments = [s for s in job.get("segments") or [] if isinstance(s, Mapping)]
    if fallback:
        return [(float(s["start"]), float(s["end"])) for s in segments if has_vi_voice(s)]
    return [(float(s["start"]), float(s["end"])) for s in segments if not s.get("keep_original")]


def original_voice(job: Mapping[str, Any], pad: float = KEEP_PAD_S, min_len: float = KEEP_MIN_S,
                   duration: float | None = None, fallback: bool = True,
                   sounds: Sequence[tuple[float, float]] = ()) -> OriginalVoice:
    """Khoảng phát lại giọng gốc: câu keep_original; khi fallback thì thêm câu chưa có giọng Việt và các đoạn
    uncovered_speech. Tất cả được đệm `pad`, gộp rồi cắt quanh [start, end] của câu có giọng Việt
    (has_vi_voice) như keep_spans (xem đầu module). sounds (tiếng không lời của dubcore.mix.sounds, đã nằm
    ngoài các câu lồng tiếng) được gộp thêm, không đệm."""
    segments = [s for s in job.get("segments") or [] if isinstance(s, Mapping)]
    voiced = dubbed_ranges(job, fallback=True)
    raw: list[tuple[float, float]] = []
    no_voice: list[int] = []
    for seg in sorted(segments, key=lambda s: (float(s["start"]), int(s["id"]))):
        if has_vi_voice(seg):
            continue
        if seg.get("keep_original"):
            raw.append((float(seg["start"]), float(seg["end"])))
        elif fallback:
            raw.append((float(seg["start"]), float(seg["end"])))
            no_voice.append(int(seg["id"]))
    uncovered: list[tuple[float, float]] = []
    if fallback:
        for item in job.get("uncovered_speech") or []:
            if not isinstance(item, Mapping):
                continue
            s, e = _num_or_none(item.get("start")), _num_or_none(item.get("end"))
            if s is not None and e is not None and e > s:
                uncovered.append((s, e))
    if not fallback:
        voiced = dubbed_ranges(job, fallback=False)
    spans = _cut_spans(raw + uncovered, voiced, pad, min_len, duration)
    extra = [(float(a), float(b)) for a, b in sounds if float(b) > float(a)]
    if extra:
        spans = _merge_spans(spans + extra, duration)
    return OriginalVoice(spans=spans, no_voice_ids=no_voice, uncovered=uncovered, sounds=extra)


def _merge_spans(ranges: list[tuple[float, float]], duration: float | None) -> list[tuple[float, float]]:
    """Gộp các khoảng chồng hoặc chạm nhau (kẹp trong [0, duration]), làm tròn 1 ms."""
    merged: list[list[float]] = []
    for a, b in sorted(ranges):
        a = max(0.0, a)
        b = b if duration is None else min(float(duration), b)
        if b <= a:
            continue
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [(round(a, 3), round(b, 3)) for a, b in merged]


def _num_or_none(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)):
        return float(value)
    return None


def _cut_spans(ranges: list[tuple[float, float]], blockers: list[tuple[float, float]], pad: float,
               min_len: float, duration: float | None) -> list[tuple[float, float]]:
    """Nới mỗi khoảng `pad` giây mỗi bên (kẹp trong [0, duration]), gộp khoảng chồng nhau, rồi bỏ phần chồng
    lên [start, end] của các blockers (câu lồng tiếng); bỏ đoạn ngắn hơn min_len. Làm tròn 1 ms."""
    raw: list[tuple[float, float]] = []
    for s, e in ranges:
        raw.append((max(0.0, s - pad), e + pad if duration is None else min(float(duration), e + pad)))
    raw.sort()
    merged: list[list[float]] = []
    for a, b in raw:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    out: list[tuple[float, float]] = []
    for a, b in merged:
        # Cắt quanh các câu lồng tiếng: chỉ giữ phần không chồng [start, end] của câu nào (giọng gốc của
        # câu đã lồng tiếng không được lọt ra). Một khoảng có thể bị chia làm nhiều đoạn.
        pieces = [(a, b)]
        for ds, de in blockers:
            nxt: list[tuple[float, float]] = []
            for pa, pb in pieces:
                if de <= pa or ds >= pb:
                    nxt.append((pa, pb))
                    continue
                if ds > pa:
                    nxt.append((pa, ds))
                if de < pb:
                    nxt.append((de, pb))
            pieces = nxt
        out += [(round(pa, 3), round(pb, 3)) for pa, pb in pieces if pb - pa >= min_len]
    return out


def _video_of(job: Mapping[str, Any], job_dir: Path) -> Path | None:
    rel = job.get("video")
    has_video = job.get("has_video")
    if not rel or has_video is False:
        return None
    path = jobfile.abs_path(job_dir, str(rel))
    if not path.is_file():
        if has_video:
            raise StageError("STAGE_FAILED", f"Không tìm thấy video gốc {rel}", {"missing": str(rel)})
        return None
    if has_video is None:
        return path if probe_media(path).has_video else None
    return path


def source_loudness(job: Mapping[str, Any], job_dir: Path, fallback: float) -> float:
    """Độ to tích hợp (LUFS) của tiếng gốc (audio.source_44k), kẹp trong SOURCE_LUFS_RANGE; không đo được thì
    fallback (docs/adr/1015)."""
    rel = (job.get("audio") or {}).get("source_44k") if isinstance(job.get("audio"), Mapping) else None
    path = jobfile.abs_path(job_dir, str(rel)) if rel else None
    if path is None or not path.is_file():
        return float(fallback)
    try:
        loud = measure_loudness(path)
    except Exception as e:   # ffmpeg lỗi không chặn khâu mix
        log.warning("không đo được độ to của %s (%s), dùng %.1f LUFS", rel, e, fallback)
        return float(fallback)
    if not loud.measurable or not math.isfinite(loud.integrated):
        return float(fallback)
    lo, hi = SOURCE_LUFS_RANGE
    return round(max(lo, min(hi, float(loud.integrated))), 1)


def segment_levels(job: Mapping[str, Any], job_dir: Path, plan: Sequence[ClipPlan], ids: Sequence[int],
                   policy: LevelPolicy) -> dict[int, float]:
    """Số dB khớp mức giọng gốc của từng câu có giọng Việt (dubcore.mix.level); tắt thì {}."""
    if not policy.enabled:
        return {}
    vocals = jobfile.abs_path(job_dir, str(job.get("vocals") or jobfile.VOCALS))
    if not vocals.is_file():
        log.warning("thiếu %s: không khớp mức giọng Việt theo giọng gốc", vocals.name)
        return {}
    src = source_levels(job, vocals)
    vi: dict[int, float | None] = {}
    speakers: dict[int, str | None] = {}
    by_id = {int(s["id"]): s for s in job.get("segments") or [] if isinstance(s, Mapping)}
    seen: set[int] = set()
    for p, sid in zip(plan, ids):
        if sid in seen or p.silent:
            continue
        seen.add(sid)
        # cả file tts của câu (mọi mảnh dùng chung một mức)
        vi[sid] = clip_level(p.wav_path)
        speakers[sid] = (by_id.get(sid) or {}).get("speaker")
    return match_gains(src, vi, speakers, policy)


def _aggregate(job: Mapping[str, Any], plan: Sequence[ClipPlan], ids: Sequence[int]) -> tuple[
        dict[str, float], list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """applied_speed, overflow, timing theo câu: atempo trung bình theo độ dài các mảnh; chỗ đặt từ mảnh đầu,
    chỗ dứt từ mảnh cuối; end_error so với chỗ câu gốc dứt (cửa sổ nói)."""
    by_id = {int(s["id"]): s for s in job.get("segments") or [] if isinstance(s, Mapping)}
    groups: dict[int, list[ClipPlan]] = {}
    for p, sid in zip(plan, ids):
        groups.setdefault(sid, []).append(p)
    applied: dict[str, float] = {}
    overflow: list[dict[str, Any]] = []
    timing: dict[str, dict[str, Any]] = {}
    for sid, plans in groups.items():
        voiced = [p for p in plans if not p.silent]
        if not voiced:
            applied[str(sid)] = 1.0
            continue
        weight = sum(p.duration for p in voiced)
        tempo = sum(p.atempo * p.duration for p in voiced) / weight if weight > 0 else voiced[0].atempo
        applied[str(sid)] = floor4(tempo) if tempo >= 1.0 else round(tempo, 4)
        first = min(voiced, key=lambda p: p.start)
        last = max(voiced, key=lambda p: p.placed_end)
        seg = by_id.get(sid)
        if seg is not None and len(voiced) > 1:
            offset = segment_speech_window(seg)[1]
            end_error = last.placed_end - offset
            over = max(0.0, end_error)
        else:
            end_error = first.end_error
            over = first.overflow
        entry: dict[str, Any] = {"placed_start": round(first.start, 3),
                                 "placed_duration": round(last.placed_end - first.start, 3),
                                 "end_error_sec": round(end_error, 3)}
        if any(p.is_piece for p in voiced):
            entry["pieces_placed"] = [
                {"placed_start": round(p.start, 3), "placed_end": round(p.placed_end, 3), "atempo": p.atempo}
                for p in sorted(voiced, key=lambda q: q.piece or 0)]
        timing[str(sid)] = entry
        if round(over, 2) > 0:
            overflow.append({"id": sid, "overflow_sec": round(over, 2)})
    return applied, overflow, timing


def mix_and_render(mixer: Mixer, job: dict[str, Any], job_dir: Path, run_no: int, ducking_db: float = -12.0,
                   max_atempo: float = 1.3, max_total_speedup: float = 1.3, loudness_lufs: float = -16.0,
                   burn_subtitles: bool = False, progress: ProgressFn | None = None,
                   original_fallback: bool = True, level_match: Any = None,
                   loudness_target: str = "fixed", tone: Any = None,
                   vocal_sounds: Any = None, pieces: Any = None,
                   subtitled_copy: bool = True) -> dict[str, Any]:
    """Trộn giọng Việt của job với nhạc nền, ghép vào video; trả {run_no, video, video_subtitled, preview,
    dubbed_audio,
    loudness_lufs, applied_speed, overflow, timing, keep_spans, original_voice} (đường dẫn tương đối với thư
    mục job; preview None khi không có bản xem trước). keep_spans là mọi khoảng phát lại giọng gốc;
    original_voice {spans: [{start, end}], segment_ids: câu chưa có giọng Việt được phát giọng gốc}
    (docs/adr/1013).
    original_fallback=False: chỉ câu keep_original được phát giọng gốc (cách trước ADR 1013).

    level_match (stages.mix.level_match): khớp mức giọng Việt theo giọng gốc từng câu, mặc định bật (ADR
    1015);
    kết quả có gains {id: dB}. loudness_target "source": độ to đích là độ to của tiếng gốc thay cho
    loudness_lufs. Adapter có ducking "auto": mức hạ nhạc nền tính từ độ lọt giọng gốc trong stem nhạc nền
    (bleed_report), tối đa min(3, |ducking_db|) dB; kết quả có bleed và ducking_db thực dùng. tone
    (stages.mix.tone, dubcore.mix.tone): khớp màu tiếng theo nhân vật (ADR 1018). vocal_sounds
    (stages.mix.vocal_sounds, dubcore.mix.sounds; None là mặc định, bật; False tắt): phát giọng gốc ở tiếng
    không lời giữa các câu (ADR 1023); original_voice có thêm sounds [{start, end}]. pieces
    (stages.mix.pieces, PiecePolicy): cách đặt mảnh của câu nói theo cụm (ADR 1016, 1025).

    subtitled_copy (stages.mix.subtitled_copy, mặc định bật): job có hình thì ghi thêm
    output/r{n}/dubbed_subtitled.mp4, cùng video nhưng có phụ đề Việt trong hình, để người dùng chọn lúc tải
    về (docs/adr/1037); video_subtitled None khi tắt, không có hình, đã đốt phụ đề vào video chính
    (burn_subtitles) hoặc ffmpeg không ghép được."""
    prog = progress or null_progress
    job_dir = Path(job_dir)
    if int(run_no) < 1:
        raise StageError("STAGE_FAILED", f"run_no phải từ 1: {run_no}")
    bg_rel = str(job.get("background") or jobfile.BACKGROUND)
    background = jobfile.abs_path(job_dir, bg_rel)
    if not background.is_file():
        raise StageError("STAGE_FAILED",
                         f"Chưa có nhạc nền {bg_rel}: cần chạy khâu tách lời (separate) trước",
                         {"missing": bg_rel})
    video = _video_of(job, job_dir)
    piece_policy = pieces if isinstance(pieces, PiecePolicy) else PiecePolicy.from_cfg(pieces)
    clips, ids = job_clips(job, job_dir, piece_policy)
    budget = max(1.0, min(float(max_total_speedup), float(max_atempo)))
    top_db = float(getattr(mixer, "top_db", 40.0))
    plan = plan_clips(clips, budget, None, top_db, float(getattr(mixer, "min_atempo", 1.0)),
                      keep_pauses=piece_policy.keep_pauses, max_lead=piece_policy.max_lead_s,
                      same_tempo=piece_policy.same_tempo)
    vocals_rel = str(job.get("vocals") or jobfile.VOCALS)
    vocals = jobfile.abs_path(job_dir, vocals_rel)
    # Tiếng thở dài, tiếng thở... giữa các câu: phát lại giọng gốc thay vì để mất (docs/adr/1023).
    sound_policy = vocal_sounds if isinstance(vocal_sounds, VocalSoundPolicy) \
        else VocalSoundPolicy.from_cfg(vocal_sounds)
    sounds: list[tuple[float, float]] = []
    if sound_policy.enabled and vocals.is_file():
        segments = [s for s in job.get("segments") or [] if isinstance(s, Mapping)]
        # chỗ giọng Việt thật sự phát (câu tràn khe, mảnh lấn vào khoảng ngừng), cộng đuôi vang ngắn
        busy = [(p.start, p.placed_end + SOUND_VOICE_GAP_S) for p in plan if not p.silent]
        found = vocal_sound_spans(vocals, segments, dubbed_ranges(job, original_fallback), sound_policy,
                                  bgm=background, busy=busy, openings=inner_openings(job, original_fallback))
        sounds = found.spans
        if sounds or found.masked:
            log.info("tiếng không lời giữa các câu: %d khoảng (%.1f giây) phát giọng gốc, mức lời %s dBFS, "
                     "ngưỡng %s dBFS, %d tiếng bị nhạc nền lấp bỏ qua", len(sounds),
                     sum(b - a for a, b in sounds), found.ref_db, found.threshold_db, found.masked)
    orig = original_voice(job, fallback=original_fallback, sounds=sounds)
    spans = orig.spans
    if spans and not vocals.is_file():
        log.warning("thiếu %s: %d khoảng giữ tiếng gốc sẽ chỉ có nhạc nền", vocals_rel, len(spans))
        spans = []
    elif orig.no_voice_ids:
        log.warning("%d câu chưa có giọng Việt, phát lại giọng gốc: %s", len(orig.no_voice_ids),
                    ", ".join(jobfile.seg_id(i) for i in orig.no_voice_ids[:10]))
    if spans and orig.uncovered:
        log.info("phát giọng gốc ở %d đoạn có tiếng chưa có câu (%.1f giây)", len(orig.uncovered),
                 sum(e - s for s, e in orig.uncovered))
    if not clips and not spans:
        log.warning("job chưa có câu nào có giọng Việt: bản trộn chỉ có nhạc nền")
    policy = level_match if isinstance(level_match, LevelPolicy) else LevelPolicy.from_cfg(level_match)
    gains = segment_levels(job, job_dir, plan, ids, policy)
    filters: dict[int, tuple[str, ...]] = {}
    if tone is not None:
        from dubcore.mix.tone import ToneSettings, tone_filters

        settings = tone if isinstance(tone, ToneSettings) else ToneSettings.from_cfg(tone)
        if settings.enabled:
            deltas: dict[int, float] = {}
            filters = tone_filters(job, job_dir, plan, ids, settings, deltas)
            # EQ và vang đổi mức chung: bù vào số dB khớp mức để giọng Việt vẫn bằng mức giọng gốc
            cap = policy.max_gain_db
            for sid, delta in deltas.items():
                if sid in gains:
                    gains[sid] = round(max(-cap, min(cap, gains[sid] - delta)), 2)
    plan = with_levels(plan, gains, filters)
    if gains:
        moved = [abs(g) for g in gains.values()]
        log.info("khớp mức %d câu theo giọng gốc: trung bình |%.1f| dB, lớn nhất %.1f dB", len(moved),
                 sum(moved) / len(moved), max(moved))
    # Giọng gốc lọt vào nhạc nền: đo để báo cáo và để ducking "auto" quyết định mức hạ (docs/adr/1015).
    duck_mode = str(getattr(mixer, "ducking", "sidechaincompress"))
    bleed = bleed_report(job, background, sorted(set(ids)))
    effective_duck = float(ducking_db)
    if duck_mode == "auto":
        effective_duck = auto_ducking_db(bleed, cap_db=min(3.0, abs(float(ducking_db))))
        log.info("ducking auto: giọng gốc lọt vào nhạc nền trung vị %s dB, %d câu nghi lọt, hạ nhạc %.1f dB",
                 bleed.get("median_db"), len(bleed.get("flagged") or []), effective_duck)
    target_lufs = float(loudness_lufs)
    if str(loudness_target) == "source":
        target_lufs = source_loudness(job, job_dir, float(loudness_lufs))
        log.info("độ to đích theo tiếng gốc: %.1f LUFS", target_lufs)
    audio_rel = jobfile.output_rel(int(run_no), jobfile.OUTPUT_AUDIO)
    video_rel = jobfile.output_rel(int(run_no), jobfile.OUTPUT_VIDEO) if video is not None else None
    preview_rel = jobfile.output_rel(int(run_no), jobfile.OUTPUT_PREVIEW)
    preview_path = jobfile.abs_path(job_dir, preview_rel)
    preview_path.unlink(missing_ok=True)     # của lần trộn trước cùng lượt: không trả nhầm bản cũ
    subtitled_rel = jobfile.output_rel(int(run_no), jobfile.OUTPUT_VIDEO_SUBTITLED)
    subtitled_path = jobfile.abs_path(job_dir, subtitled_rel)
    subtitled_path.unlink(missing_ok=True)
    work = job_dir / jobfile.MIX_DIR
    work.mkdir(parents=True, exist_ok=True)
    subtitles: Path | None = None
    if burn_subtitles:
        if video is None:
            log.warning("burn_subtitles=true nhưng job không có hình: bỏ qua phụ đề")
        else:
            subtitles = work / SUBTITLES_NAME
            jobfile.atomic_write_text(subtitles, render_subtitles(job.get("segments") or [], "srt", "vi"))
    subtitled_srt: Path | None = None
    if subtitled_copy and video is not None and subtitles is None:
        subtitled_srt = work / SUBTITLES_NAME
        jobfile.atomic_write_text(subtitled_srt, render_subtitles(job.get("segments") or [], "srt", "vi"))
    inp = RenderInput(background=background, clips=clips, out_audio=jobfile.abs_path(job_dir, audio_rel),
                      video=video, out_video=jobfile.abs_path(job_dir, video_rel) if video_rel else None,
                      ducking_db=effective_duck, max_total_speedup=budget, loudnorm_i=target_lufs,
                      subtitles=subtitles, work_dir=work, plan=plan,
                      out_preview=preview_path if video_rel else None,
                      keep_spans=spans or None, vocals=vocals if spans else None,
                      out_subtitled=subtitled_path if subtitled_srt is not None else None,
                      subtitled_srt=subtitled_srt)
    mixer.load()
    try:
        mixer.mix(inp, scaled(prog, 0.0, 0.96))
    finally:
        mixer.unload()
    loud = measure_loudness(inp.out_audio)
    applied, overflow, timing = _aggregate(job, plan, ids)
    for sid, gain in gains.items():
        if str(sid) in timing:
            timing[str(sid)]["mix_gain_db"] = gain
    prog(1.0, "Đã xong video lồng tiếng")
    return {
        "run_no": int(run_no),
        "video": video_rel,
        "video_subtitled": subtitled_rel if subtitled_srt is not None and subtitled_path.is_file() else None,
        "preview": preview_rel if video_rel and preview_path.is_file() else None,
        "dubbed_audio": audio_rel,
        "loudness_lufs": round(loud.integrated, 1) if math.isfinite(loud.integrated) else None,
        "loudness_target": round(target_lufs, 1),
        "applied_speed": applied,
        "overflow": overflow,
        "timing": timing,
        "gains": {str(k): v for k, v in gains.items()},
        "ducking_db": round(effective_duck, 2),
        "bleed": {"median_db": bleed.get("median_db"), "flagged": list(bleed.get("flagged") or [])},
        "keep_spans": [list(span) for span in spans],
        "original_voice": {"spans": [{"start": a, "end": b} for a, b in spans],
                           "segment_ids": list(orig.no_voice_ids) if spans else [],
                           "sounds": [{"start": a, "end": b} for a, b in orig.sounds] if spans else []},
    }


__all__ = ["KEEP_MIN_S", "KEEP_PAD_S", "PIECE_MAX_ATEMPO", "PIECE_MIN_ATEMPO", "OriginalVoice", "PiecePolicy",
           "RenderInput",
           "dubbed_ranges", "has_vi_voice", "inner_openings", "job_clips", "keep_spans", "mix_and_render",
           "original_voice",
           "piece_specs", "pre_speedup_of", "segment_levels", "source_loudness"]
