"""Kế hoạch đặt câu vào timeline của khâu mix: atempo từng câu, phần dư, làn trộn chồng.

Atempo của một câu (mục Giao diện nội bộ, mix_and_render; code khung, ghi chú cuối dubcore.tts.duration):

    atempo = min(max_atempo, max_total_speedup / max(1, pre_speedup), max(1, duration / target_duration))

với pre_speedup là phần đã tăng tốc ở khâu tts (tts.total_speedup, thiếu thì tts.pre_speed), duration đo
bằng speech_span(top_db=40) trên file tts. Hệ số được làm tròn XUỐNG 4 chữ số (giống post_stretch,
docs/adr/0107) nên pre_speedup × atempo không vượt ngân sách vì làm tròn. Câu ngắn hơn khe được đọc chậm lại
cho dài bằng khe, chậm nhất tới min_atempo (docs/adr/1008; min_atempo 1 thì không làm chậm, phần còn lại là
lặng); hệ số làm chậm làm tròn LÊN 4 chữ số để câu không dài quá khe. Câu vẫn dài hơn khe khi đã hết ngân
sách thì phần dư overflow = duration / atempo - target_duration lấn sang sau.

Mảnh của câu nói theo cụm (PieceClip, docs/adr/1016): một đoạn [src_start, src_end] của file tts ứng với một
cụm lời gốc (chỗ diễn viên ngừng giữa câu). Mảnh được đặt tại chỗ cụm gốc bắt đầu; khe là độ dài cụm, được lấn
thêm `extend` giây vào khoảng ngừng phía sau trước khi phải tăng tốc; đọc chậm tới min_atempo riêng của mảnh.
Mảnh sau không bắt đầu trước khi mảnh trước dứt (cách PIECE_GAP_S), fade PIECE_FADE_S ở hai mép cắt.
keep_pauses (mặc định, docs/adr/1025): mảnh sau bắt đầu sau mảnh trước đúng bằng khoảng ngừng của diễn viên
(pause_before) thay vì chờ tới chỗ cụm gốc bắt đầu, sớm hơn chỗ đó tối đa max_lead giây. Mảnh Việt thường ngắn
hơn cụm gốc, nên chờ đúng mốc gốc chèn khoảng lặng dài giữa câu (trung bình 0,8 s, có chỗ 2 s) nghe gượng.
Từ docs/adr/1026: mảnh giữ trọn phần tắt dần của âm cuối và phần mở của âm đầu tới điểm cắt (giữa khoảng lặng,
tối đa PIECE_EDGE_MAX_S) thay vì xén sát chỗ hết tiếng (40 ms, làm giọng cụt, "sập xuống" ở chỗ ngắt);
same_tempo: mọi mảnh của một câu cùng một atempo (tổng thời gian nói trên tổng khe các cụm), không còn vế
trước 1,12 vế sau 0,95.
gain_db (khớp mức theo giọng gốc, dubcore.mix.level) và filters (khớp màu tiếng, dubcore.mix.tone) do
mix_and_render gắn vào sau khi lập kế hoạch.

Câu được đặt sao cho chỗ bắt đầu có tiếng rơi đúng mốc start của MixClip, là chỗ diễn viên bắt đầu nói theo
mốc từng từ (dubcore.core.timing; bỏ phần lặng đầu file, giữ tối đa 50 ms đệm trước). Các câu chồng nhau (hai người nói cùng lúc) được xếp vào các làn khác nhau rồi
trộn chồng bằng amix, không ép tuần tự (assign_lanes).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Sequence

import soundfile as sf

from dubcore.core.audio_utils import speech_bounds
from dubcore.core.interfaces import MixClip

DEFAULT_BUDGET = 1.3          # max_total_speedup (canon mục 18)
PREROLL_S = 0.05              # giữ tối đa 50 ms trước chỗ có tiếng (DurationController chừa 50 ms)
PIECE_POSTROLL_S = 0.04       # (trước ADR 1026) mảnh giữ thêm chừng này sau chỗ hết tiếng
PIECE_EDGE_MAX_S = 0.3        # mảnh giữ đầu, đuôi âm tới điểm cắt (giữa khoảng lặng), tối đa chừng này
PIECE_GAP_S = 0.04            # mảnh sau bắt đầu sau khi mảnh trước dứt ít nhất chừng này
PIECE_FADE_S = 0.03           # fade ở mép cắt của mảnh (mép nằm trong khoảng lặng)


@dataclass
class SegmentClip(MixClip):
    """MixClip kèm id câu (để gắn mức, màu tiếng và báo cáo theo câu)."""

    segment_id: int | None = None


@dataclass
class PieceClip(SegmentClip):
    """Một mảnh của câu nói theo cụm (docs/adr/1016): đoạn [src_start, src_end] (giây trong file tts) đặt tại
    start (chỗ cụm gốc bắt đầu), khe target_duration (độ dài cụm gốc), được lấn `extend` giây vào khoảng ngừng
    phía sau. piece: thứ tự mảnh trong câu."""

    src_start: float = 0.0
    src_end: float | None = None
    piece: int = 0
    extend: float = 0.0
    min_atempo: float | None = None
    max_atempo: float | None = None
    pause_before: float | None = None    # khoảng ngừng gốc trước cụm này (giây), None với mảnh đầu


def floor4(x: float) -> float:
    """Làm tròn xuống 4 chữ số thập phân (chịu được sai số dấu phẩy động của số đã tròn sẵn)."""
    return math.floor(float(x) * 1e4 + 1e-6) / 1e4


def ceil4(x: float) -> float:
    """Làm tròn lên 4 chữ số thập phân (chịu được sai số dấu phẩy động của số đã tròn sẵn)."""
    return math.ceil(float(x) * 1e4 - 1e-6) / 1e4


def clip_atempo(duration: float, target: float, pre_speedup: float = 1.0, budget: float = DEFAULT_BUDGET,
                max_atempo: float | None = None, min_atempo: float = 1.0) -> float:
    """Hệ số atempo của một câu (xem đầu module); budget là max_total_speedup, min_atempo (<= 1) là mức đọc
    chậm nhất cho câu ngắn hơn khe."""
    if duration <= 0 or target <= 0:
        return 1.0
    want = float(duration) / float(target)
    if want < 1.0:
        floor = min(1.0, max(0.5, float(min_atempo)))
        return max(floor, ceil4(want))
    cap = float(budget) / max(1.0, float(pre_speedup))
    if max_atempo is not None:
        cap = min(cap, float(max_atempo))
    return max(1.0, floor4(min(cap, want)))


@dataclass(frozen=True)
class ClipPlan:
    """Cách đặt một câu: tính từ file tts, dùng chung cho mix_and_render và adapter ffmpeg_mix."""

    index: int                 # vị trí trong MixInput.clips
    wav_path: Path
    start: float               # chỗ diễn viên bắt đầu nói (giây trên timeline)
    target: float              # target_duration (khe của câu)
    pre_speedup: float
    sample_rate: int
    speech_start: float        # giây trong file tts: chỗ bắt đầu có tiếng
    speech_end: float
    trim_start: float          # giây trong file tts: chỗ bắt đầu dùng (speech_start trừ phần đệm)
    atempo: float
    trim_end: float | None = None      # giây trong file tts: chỗ dừng dùng (mảnh); None là tới cuối file
    segment_id: int | None = None
    piece: int | None = None           # thứ tự mảnh trong câu; None là cả câu
    extend: float = 0.0                # giây được lấn vào khoảng ngừng sau khe (mảnh)
    pause_before: float | None = None  # khoảng ngừng gốc trước cụm của mảnh (keep_pauses, docs/adr/1025)
    gain_db: float = 0.0               # khớp mức theo giọng gốc (dubcore.mix.level)
    filters: tuple[str, ...] = ()      # filter ffmpeg thêm sau volume (khớp màu tiếng, dubcore.mix.tone)

    @property
    def duration(self) -> float:
        """Độ dài phần có tiếng (speech_span) trước atempo."""
        return self.speech_end - self.speech_start

    @property
    def placed_duration(self) -> float:
        """Độ dài phần có tiếng sau atempo."""
        return self.duration / self.atempo

    @property
    def placed_end(self) -> float:
        """Giây trên timeline nơi phần có tiếng kết thúc sau atempo."""
        return self.start + self.placed_duration

    @property
    def end_error(self) -> float:
        """Lệch giữa chỗ giọng Việt dứt và chỗ câu gốc dứt (giây; dương là dài hơn, âm là dứt sớm)."""
        return self.placed_duration - self.target

    @property
    def overflow(self) -> float:
        """Số giây vẫn dài hơn khe (cộng phần được lấn) sau atempo (0 nếu vừa)."""
        return max(0.0, self.placed_duration - self.target - self.extend)

    @property
    def is_piece(self) -> bool:
        return self.piece is not None

    @property
    def silent(self) -> bool:
        return self.speech_end <= self.speech_start

    @property
    def offset(self) -> float:
        """Giây trên timeline của mẫu đầu tiên được dùng: phần đệm trước co theo atempo."""
        return self.start - (self.speech_start - self.trim_start) / self.atempo


def _plan_piece(clip: PieceClip, index: int, budget: float, max_atempo: float | None, top_db: float,
                min_atempo: float) -> ClipPlan:
    info = sf.info(str(clip.wav_path))
    sr = int(info.samplerate)
    lo = max(0.0, float(clip.src_start))
    hi = float(info.duration) if clip.src_end is None else min(float(info.duration), float(clip.src_end))
    wav, _sr = sf.read(str(clip.wav_path), start=int(round(lo * sr)),
                       frames=max(0, int(round((hi - lo) * sr))), dtype="float32", always_2d=False)
    a, b = speech_bounds(wav, sr, top_db)
    if b <= a:
        a, b = 0, len(wav)
    speech_start, speech_end = lo + a / sr, lo + b / sr
    start = max(0.0, float(clip.start))
    # mảnh sau bắt đầu ở điểm cắt giữa khoảng lặng: giữ phần mở của âm đầu (hơi thở, phụ âm) tới đó
    edge = PIECE_EDGE_MAX_S if int(clip.piece) > 0 else PREROLL_S
    preroll = min(edge, speech_start - lo, start)
    target = max(0.01, float(clip.target_duration))
    extend = max(0.0, float(clip.extend))
    dur = speech_end - speech_start
    floor = float(clip.min_atempo) if clip.min_atempo is not None else min_atempo
    if clip.max_atempo is not None:
        cap = float(clip.max_atempo)
        max_atempo = cap if max_atempo is None else min(float(max_atempo), cap)
    if dur <= target:
        atempo = clip_atempo(dur, target, clip.pre_speedup, budget, max_atempo, floor)
    else:
        # lấn vào khoảng ngừng sau trước khi tăng tốc
        atempo = clip_atempo(dur, target + extend, clip.pre_speedup, budget, max_atempo, 1.0)
    return ClipPlan(index=index, wav_path=Path(clip.wav_path), start=start, target=target,
                    pre_speedup=float(clip.pre_speedup), sample_rate=sr, speech_start=speech_start,
                    speech_end=speech_end, trim_start=max(lo, speech_start - preroll), atempo=atempo,
                    trim_end=min(hi, speech_end + PIECE_EDGE_MAX_S), segment_id=clip.segment_id,
                    piece=int(clip.piece), extend=extend, pause_before=clip.pause_before)


def plan_clip(clip: MixClip, index: int, budget: float = DEFAULT_BUDGET, max_atempo: float | None = None,
              top_db: float = 40.0, min_atempo: float = 1.0) -> ClipPlan:
    """Đo file tts của câu (hoặc đoạn của mảnh) và tính atempo, chỗ cắt, vị trí đặt."""
    if isinstance(clip, PieceClip):
        return _plan_piece(clip, index, budget, max_atempo, top_db, min_atempo)
    wav, sr = sf.read(str(clip.wav_path), dtype="float32", always_2d=False)
    a, b = speech_bounds(wav, int(sr), top_db)
    speech_start, speech_end = a / sr, b / sr
    start = max(0.0, float(clip.start))
    preroll = min(PREROLL_S, speech_start, start)
    target = float(clip.target_duration)
    atempo = clip_atempo(speech_end - speech_start, target, clip.pre_speedup, budget, max_atempo, min_atempo) \
        if b > a else 1.0
    return ClipPlan(index=index, wav_path=Path(clip.wav_path), start=start, target=target,
                    pre_speedup=float(clip.pre_speedup), sample_rate=int(sr), speech_start=speech_start,
                    speech_end=speech_end, trim_start=max(0.0, speech_start - preroll), atempo=atempo,
                    segment_id=getattr(clip, "segment_id", None))


def sequence_pieces(plans: Sequence[ClipPlan], keep_pauses: bool = False,
                    max_lead: float = 1.0) -> list[ClipPlan]:
    """Mảnh sau của cùng một câu không bắt đầu trước khi mảnh trước dứt (cách PIECE_GAP_S): dời start.
    keep_pauses: mảnh sau bắt đầu sau chỗ mảnh trước dứt đúng bằng pause_before, nhưng không muộn hơn chỗ cụm
    gốc bắt đầu và không sớm hơn chỗ đó quá max_lead giây (xem đầu module)."""
    out = list(plans)
    last_end: dict[int, float] = {}
    order = sorted(range(len(out)), key=lambda i: (out[i].segment_id if out[i].segment_id is not None else -1,
                                                  out[i].piece if out[i].piece is not None else -1, i))
    for i in order:
        p = out[i]
        if not p.is_piece or p.segment_id is None:
            continue
        prev = last_end.get(p.segment_id)
        if prev is not None and keep_pauses and p.pause_before is not None:
            want = prev + max(PIECE_GAP_S, float(p.pause_before))
            start = max(prev + PIECE_GAP_S, p.start - max(0.0, float(max_lead)), min(p.start, want))
            if abs(start - p.start) > 1e-6:
                p = replace(p, start=round(start, 4))
                out[i] = p
        elif prev is not None and p.start < prev + PIECE_GAP_S:
            p = replace(p, start=round(prev + PIECE_GAP_S, 4))
            out[i] = p
        if not p.silent:
            last_end[p.segment_id] = p.placed_end
    return out


def unify_piece_tempo(plans: Sequence[ClipPlan], clips: Sequence[MixClip], budget: float = DEFAULT_BUDGET,
                      max_atempo: float | None = None) -> list[ClipPlan]:
    """Mọi mảnh của một câu cùng một atempo: tổng thời gian nói của các mảnh trên tổng khe (cụm và phần lấn),
    trong [min_atempo, max_atempo] của mảnh và ngân sách chung (clip_atempo). Đổi tốc độ giữa câu nghe như
    người nói bỗng nhanh bỗng chậm (docs/adr/1026)."""
    out = list(plans)
    groups: dict[int, list[int]] = {}
    for i, p in enumerate(out):
        if p.is_piece and p.segment_id is not None and not p.silent:
            groups.setdefault(p.segment_id, []).append(i)
    for idx in groups.values():
        if len(idx) < 2:
            continue
        speech = sum(out[i].duration for i in idx)
        slot = sum(out[i].target + out[i].extend for i in idx)
        clip = clips[out[idx[0]].index]
        floor = float(getattr(clip, "min_atempo", None) or 1.0)
        cap = getattr(clip, "max_atempo", None)
        if max_atempo is not None:
            cap = float(max_atempo) if cap is None else min(float(cap), float(max_atempo))
        tempo = clip_atempo(speech, slot, out[idx[0]].pre_speedup, budget, cap, floor)
        for i in idx:
            out[i] = replace(out[i], atempo=tempo)
    return out


def plan_clips(clips: Sequence[MixClip], budget: float = DEFAULT_BUDGET, max_atempo: float | None = None,
               top_db: float = 40.0, min_atempo: float = 1.0, keep_pauses: bool = False,
               max_lead: float = 1.0, same_tempo: bool = False) -> list[ClipPlan]:
    plans = [plan_clip(c, i, budget, max_atempo, top_db, min_atempo) for i, c in enumerate(clips)]
    if same_tempo:
        plans = unify_piece_tempo(plans, clips, budget, max_atempo)
    return sequence_pieces(plans, keep_pauses=keep_pauses, max_lead=max_lead)


def with_levels(plans: Sequence[ClipPlan], gains: dict[int, float] | None = None,
                filters: dict[int, tuple[str, ...]] | None = None) -> list[ClipPlan]:
    """Gắn gain_db và filters theo segment_id (mảnh của một câu nhận cùng số)."""
    out: list[ClipPlan] = []
    for p in plans:
        sid = p.segment_id
        g = (gains or {}).get(sid, 0.0) if sid is not None else 0.0
        f = (filters or {}).get(sid, ()) if sid is not None else ()
        out.append(replace(p, gain_db=float(g), filters=tuple(f)) if (g or f) else p)
    return out


def assign_lanes(spans: Sequence[tuple[int, int]]) -> list[int]:
    """Xếp các đoạn [đầu, cuối) (tính bằng mẫu) vào ít làn nhất sao cho trong một làn không chồng nhau.

    Duyệt theo đầu đoạn tăng dần, đặt vào làn đầu tiên đã trống (tham lam, tối ưu cho đồ thị khoảng).
    Trả chỉ số làn của từng đoạn theo thứ tự đầu vào."""
    order = sorted(range(len(spans)), key=lambda i: (spans[i][0], spans[i][1], i))
    lane_end: list[int] = []
    lanes = [0] * len(spans)
    for i in order:
        a, b = spans[i]
        for k, end in enumerate(lane_end):
            if end <= a:
                lanes[i] = k
                lane_end[k] = b
                break
        else:
            lanes[i] = len(lane_end)
            lane_end.append(b)
    return lanes


__all__ = ["DEFAULT_BUDGET", "PIECE_EDGE_MAX_S", "PIECE_FADE_S", "PIECE_GAP_S", "PIECE_POSTROLL_S",
           "PREROLL_S", "ClipPlan",
           "PieceClip", "SegmentClip", "assign_lanes", "ceil4", "clip_atempo", "floor4", "plan_clip",
           "plan_clips", "sequence_pieces", "unify_piece_tempo", "with_levels"]
