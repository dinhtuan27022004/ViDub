"""Kế hoạch đặt câu vào timeline của khâu mix: atempo từng câu, phần dư, làn trộn chồng.

Atempo của một câu (mục Giao diện nội bộ, mix_and_render; code khung, ghi chú cuối dubcore.tts.duration):

    atempo = min(max_atempo, max_total_speedup / max(1, pre_speedup), max(1, duration / target_duration))

với pre_speedup là phần đã tăng tốc ở khâu tts (tts.total_speedup, thiếu thì tts.pre_speed), duration đo
bằng speech_span(top_db=40) trên file tts. Hệ số được làm tròn XUỐNG 4 chữ số (giống post_stretch,
docs/adr/0107) nên pre_speedup × atempo không vượt ngân sách vì làm tròn. Câu ngắn hơn khe được đọc chậm lại
cho dài bằng khe, chậm nhất tới min_atempo (docs/adr/1008; min_atempo 1 thì không làm chậm, phần còn lại là
lặng); hệ số làm chậm làm tròn LÊN 4 chữ số để câu không dài quá khe. Câu vẫn dài hơn khe khi đã hết ngân
sách thì phần dư overflow = duration / atempo - target_duration lấn sang sau.

Câu được đặt sao cho chỗ bắt đầu có tiếng rơi đúng mốc start của MixClip, là chỗ diễn viên bắt đầu nói theo
mốc từng từ (dubcore.core.timing; bỏ phần lặng đầu file, giữ tối đa 50 ms đệm trước). Các câu chồng nhau (hai người nói cùng lúc) được xếp vào các làn khác nhau rồi
trộn chồng bằng amix, không ép tuần tự (assign_lanes).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import soundfile as sf

from dubcore.core.audio_utils import speech_bounds
from dubcore.core.interfaces import MixClip

DEFAULT_BUDGET = 1.3          # max_total_speedup (canon mục 18)
PREROLL_S = 0.05              # giữ tối đa 50 ms trước chỗ có tiếng (DurationController chừa 50 ms)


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
        """Số giây vẫn dài hơn khe sau atempo (0 nếu vừa)."""
        return max(0.0, self.placed_duration - self.target)

    @property
    def silent(self) -> bool:
        return self.speech_end <= self.speech_start

    @property
    def offset(self) -> float:
        """Giây trên timeline của mẫu đầu tiên được dùng: phần đệm trước co theo atempo."""
        return self.start - (self.speech_start - self.trim_start) / self.atempo


def plan_clip(clip: MixClip, index: int, budget: float = DEFAULT_BUDGET, max_atempo: float | None = None,
              top_db: float = 40.0, min_atempo: float = 1.0) -> ClipPlan:
    """Đo file tts của câu và tính atempo, chỗ cắt đầu, vị trí đặt."""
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
                    speech_end=speech_end, trim_start=max(0.0, speech_start - preroll), atempo=atempo)


def plan_clips(clips: Sequence[MixClip], budget: float = DEFAULT_BUDGET, max_atempo: float | None = None,
               top_db: float = 40.0, min_atempo: float = 1.0) -> list[ClipPlan]:
    return [plan_clip(c, i, budget, max_atempo, top_db, min_atempo) for i, c in enumerate(clips)]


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


__all__ = ["DEFAULT_BUDGET", "PREROLL_S", "ClipPlan", "assign_lanes", "ceil4", "clip_atempo", "floor4", "plan_clip",
           "plan_clips"]
