"""Tiếng không lời giữa các câu lồng tiếng: tiếng thở dài, tiếng thở, nấc, sụt sịt, rên (docs/adr/1023).

Khâu mix chỉ phát lại giọng gốc ở câu keep_original, câu chưa có giọng Việt và các đoạn uncovered_speech (VAD
ngưỡng 0,5 coi là lời, docs/adr/1013). Tiếng thở dài không thành chữ nên khâu asr không ra câu, VAD cũng không
coi là lời: trước đây chỗ đó trong bản lồng tiếng chỉ còn nhạc nền. Module này tìm các tiếng đó trên
stems/vocals.wav bằng mức năng lượng (không cần model) để khâu mix phát lại đúng tiếng của diễn viên.

    VocalSoundPolicy.from_cfg(stages.mix.vocal_sounds)
    vocal_sound_spans(vocals, segments, dubbed, policy, bgm=None, busy=(), openings=()) -> VocalSounds

Cách tìm (khung 20 ms, công suất làm mượt 3 khung):
1. Mức lời tham chiếu `ref` = phân vị 90 mức các khung nằm trong cửa sổ nói của mọi câu (dubcore.core.timing);
   job chưa có câu thì phân vị 95 của cả stem.
2. Ngưỡng tiếng = max(floor_db, ref - below_speech_db). Các khung qua ngưỡng thành tiếng, hai tiếng cách nhau
   không quá merge_gap_s thì nối; mép tiếng được nới tiếp khi khung còn trên (ngưỡng - edge_db), tối đa
   edge_max_s mỗi bên, để giữ phần đầu, phần tắt dần của tiếng thở.
3. Vùng cấm quanh mỗi câu lồng tiếng (`dubbed`): [start, end] của câu, nới thêm phần đuôi lời liền câu, tức
   các khung liền mép câu còn to trong khoảng tail_drop_db so với mức câu (phân vị 75 mức các khung trong khe,
   tối đa tail_max_s mỗi bên). Mốc từ cuối của câu hay sớm hơn chỗ diễn viên thật sự dứt (chữ cuối kéo dài),
   nên không có vùng này thì đuôi lời gốc của câu đã lồng tiếng sẽ lọt ra ngay sau giọng Việt. Tiếng thở sau
   câu thường nhỏ hơn lời từ 15 dB nên vẫn được giữ. Chỗ giọng Việt thật sự phát (`busy`: câu tràn khe, mảnh
   lấn vào khoảng ngừng) cũng là vùng cấm, để tiếng gốc không phát chồng lên giọng Việt.
4. Mỗi tiếng bỏ phần nằm trong vùng cấm; phần còn lại phải có ít nhất min_s giây khung qua ngưỡng, và không
   nhỏ hơn nhạc nền cùng chỗ (stems/bgm.wav) quá max_below_bgm_db: tiếng bị nhạc lấp thì trong phim gốc cũng
   không nghe thấy, phát lại chỉ làm nhạc nền bị hạ theo (ducking) vô ích.
5. Đệm pad_s mỗi bên (không lấn vào vùng cấm), gộp các khoảng chồng nhau, làm tròn 1 ms.

Khoảng ngừng giữa câu (`openings`, inner_pauses, docs/adr/1026): giữa hai cụm lời của một câu lồng tiếng, chỗ
giọng Việt không phát (busy), khung nhỏ hơn mức câu từ tail_drop_db được mở cho tiếng thở, tiếng phòng của
diễn viên. Trước đây cả khe câu bị cấm nên chỗ ngắt giữa hai vế chỉ còn nhạc nền, giọng như "tụt" hẳn xuống;
phần to bằng lời (chữ bị mốc lệch, đuôi chữ) vẫn bị cấm nên lời gốc không lọt ra.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import soundfile as sf

from dubcore.core.timing import segment_speech_window

log = logging.getLogger(__name__)

FRAME_S = 0.02          # độ dài khung đo
SMOOTH_FRAMES = 3       # làm mượt công suất theo chừng này khung
_EPS = 1e-12


@dataclass(frozen=True)
class VocalSoundPolicy:
    """stages.mix.vocal_sounds của cấu hình."""

    enabled: bool = True
    below_speech_db: float = 35.0   # ngưỡng tiếng thấp hơn mức lời tham chiếu chừng này
    floor_db: float = -55.0         # nhưng không thấp hơn mức này (dBFS)
    edge_db: float = 10.0           # mép tiếng nới tới khi khung còn trên (ngưỡng - edge_db)
    edge_max_s: float = 0.3
    merge_gap_s: float = 0.15
    min_s: float = 0.12             # tiếng có ít hơn chừng này giây khung qua ngưỡng thì bỏ (tiếng click)
    tail_drop_db: float = 15.0      # đuôi lời liền câu lồng tiếng: còn to trong khoảng này so với mức câu
    tail_max_s: float = 0.8
    max_below_bgm_db: float = 12.0  # tiếng nhỏ hơn nhạc nền quá mức này (bị lấp) thì bỏ
    pad_s: float = 0.05
    inner_pauses: bool = True       # mở khoảng ngừng giữa câu cho tiếng thở nhỏ (ADR 1026)

    @classmethod
    def from_cfg(cls, value: Any) -> "VocalSoundPolicy":
        """False thì tắt; không phải mapping (None, True) thì mặc định (bật)."""
        if value is False:
            return cls(enabled=False)
        if not isinstance(value, Mapping):
            return cls()
        d = cls()

        def num(key: str, lo: float = 0.0) -> float:
            return max(lo, float(value.get(key, getattr(d, key))))

        return cls(enabled=bool(value.get("enabled", True)),
                   below_speech_db=num("below_speech_db"), floor_db=float(value.get("floor_db", d.floor_db)),
                   edge_db=num("edge_db"), edge_max_s=num("edge_max_s"), merge_gap_s=num("merge_gap_s"),
                   min_s=num("min_s"), tail_drop_db=num("tail_drop_db"), tail_max_s=num("tail_max_s"),
                   max_below_bgm_db=num("max_below_bgm_db"), pad_s=num("pad_s"),
                   inner_pauses=bool(value.get("inner_pauses", d.inner_pauses)))


@dataclass(frozen=True)
class VocalSounds:
    """Kết quả: khoảng phát lại giọng gốc (giây trên timeline) và các mức đã dùng (để ghi log)."""

    spans: list[tuple[float, float]] = field(default_factory=list)
    ref_db: float | None = None
    threshold_db: float | None = None
    masked: int = 0                 # số tiếng bỏ vì bị nhạc nền lấp


def frame_power(path: str | Path, frame_s: float = FRAME_S) -> tuple[np.ndarray, float]:
    """(công suất trung bình từng khung, độ dài khung thật tính bằng giây) của file, trộn về mono; đọc theo
    khối nên không nạp cả file vào bộ nhớ."""
    info = sf.info(str(path))
    sr = int(info.samplerate)
    hop = max(1, int(round(sr * frame_s)))
    parts: list[np.ndarray] = []
    for block in sf.blocks(str(path), blocksize=hop * 2048, dtype="float32", always_2d=True):
        mono = block.mean(axis=1, dtype=np.float64)
        n = len(mono) // hop
        if n:
            parts.append(np.mean(np.square(mono[: n * hop].reshape(n, hop)), axis=1))
    power = np.concatenate(parts) if parts else np.zeros(0, dtype=np.float64)
    return power, hop / sr


def _smooth(power: np.ndarray, k: int = SMOOTH_FRAMES) -> np.ndarray:
    if k <= 1 or power.size < k:
        return power
    return np.convolve(power, np.ones(k) / k, mode="same")


def _db(power: np.ndarray) -> np.ndarray:
    return 10.0 * np.log10(power + _EPS)


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """Các đoạn [a, b) liên tiếp True."""
    if mask.size == 0:
        return []
    padded = np.concatenate([[False], mask, [False]])
    diff = np.diff(padded.astype(np.int8))
    starts = np.flatnonzero(diff == 1)
    ends = np.flatnonzero(diff == -1)
    return list(zip(starts.tolist(), ends.tolist()))


def _zones(db: np.ndarray, frame: float, dubbed: Sequence[tuple[float, float]],
           policy: VocalSoundPolicy, busy: Sequence[tuple[float, float]] = ()) -> list[tuple[int, int]]:
    """Vùng cấm (chỉ số khung [a, b)) quanh mỗi câu lồng tiếng: khe của câu cộng đuôi lời liền câu; cộng các
    khoảng `busy` (chỗ giọng Việt phát) nguyên trạng."""
    n = db.size
    tail_max = int(round(policy.tail_max_s / frame))
    out: list[tuple[int, int]] = []
    for s, e in busy:
        a, b = max(0, int(math.floor(s / frame))), min(n, int(math.ceil(e / frame)))
        if b > a:
            out.append((a, b))
    for s, e in dubbed:
        a = max(0, int(math.floor(s / frame)))
        b = min(n, int(math.ceil(e / frame)))
        if b <= a:
            if a < n:
                out.append((a, min(n, a + 1)))
            continue
        level = float(np.percentile(db[a:b], 75))
        floor = level - policy.tail_drop_db
        lo, hi = a, b
        while lo > 0 and a - lo < tail_max and db[lo - 1] >= floor:
            lo -= 1
        while hi < n and hi - b < tail_max and db[hi] >= floor:
            hi += 1
        out.append((lo, hi))
    out.sort()
    merged: list[list[int]] = []
    for a, b in out:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged]


def _frames(s: float, e: float, frame: float, n: int) -> tuple[int, int]:
    return max(0, int(math.floor(s / frame))), min(n, int(math.ceil(e / frame)))


def _blocked(db: np.ndarray, frame: float, dubbed: Sequence[tuple[float, float]], policy: VocalSoundPolicy,
             busy: Sequence[tuple[float, float]],
             openings: Sequence[tuple[float, float, float, float]]) -> np.ndarray:
    """Mảng bool theo khung: True là không được phát tiếng gốc. Vùng cấm quanh câu lồng tiếng (_zones), trừ
    các khung nhỏ (dưới mức câu - tail_drop_db) trong khoảng ngừng giữa câu (openings: đầu, cuối, đầu câu,
    cuối câu), rồi cấm lại chỗ giọng Việt phát (busy)."""
    n = db.size
    mask = np.zeros(n, dtype=bool)
    for a, b in _zones(db, frame, dubbed, policy):
        mask[a:b] = True
    for s, e, ls, le in openings:
        a, b = _frames(s, e, frame, n)
        la, lb = _frames(ls, le, frame, n)
        if b <= a or lb <= la:
            continue
        level = float(np.percentile(db[la:lb], 75))
        quiet = db[a:b] < level - policy.tail_drop_db
        mask[a:b] &= ~quiet
    for s, e in busy:
        a, b = _frames(s, e, frame, n)
        mask[a:b] = True
    return mask


def _reference_db(db: np.ndarray, frame: float, segments: Sequence[Mapping[str, Any]]) -> float | None:
    """Mức lời tham chiếu: phân vị 90 các khung trong cửa sổ nói của mọi câu; không có câu thì phân vị 95 của
    cả stem."""
    if db.size == 0:
        return None
    mask = np.zeros(db.size, dtype=bool)
    for seg in segments:
        try:
            onset, offset = segment_speech_window(seg)
        except (KeyError, TypeError, ValueError):
            continue
        a, b = max(0, int(onset / frame)), min(db.size, int(math.ceil(offset / frame)))
        if b > a:
            mask[a:b] = True
    values = db[mask] if mask.any() else db
    return float(np.percentile(values, 90 if mask.any() else 95))


def vocal_sound_spans(vocals: str | Path, segments: Sequence[Mapping[str, Any]],
                      dubbed: Sequence[tuple[float, float]], policy: VocalSoundPolicy | None = None,
                      bgm: str | Path | None = None, busy: Sequence[tuple[float, float]] = (),
                      openings: Sequence[tuple[float, float, float, float]] = ()) -> VocalSounds:
    """Khoảng (giây) có tiếng không lời trên stem giọng gốc, ngoài các câu lồng tiếng `dubbed` ([start, end])
    và chỗ giọng Việt phát (`busy`), theo cách ở đầu module; openings (đầu, cuối, đầu câu, cuối câu) là khoảng
    ngừng giữa câu được mở cho tiếng nhỏ khi policy.inner_pauses. segments là mọi câu của job (để đo mức lời
    tham chiếu)."""
    policy = policy or VocalSoundPolicy()
    if not policy.enabled or not Path(vocals).is_file():
        return VocalSounds()
    power, frame = frame_power(vocals)
    power = _smooth(power)
    db = _db(power)
    ref = _reference_db(db, frame, segments)
    if ref is None or ref < policy.floor_db + 10.0:      # stem gần như lặng: không có gì để tìm
        return VocalSounds(ref_db=ref)
    thr = max(policy.floor_db, ref - policy.below_speech_db)
    core = db > thr
    edge = db > thr - policy.edge_db
    gap = int(round(policy.merge_gap_s / frame))
    edge_max = int(round(policy.edge_max_s / frame))
    events: list[list[int]] = []
    for a, b in _runs(core):
        if events and a - events[-1][1] <= gap:
            events[-1][1] = b
        else:
            events.append([a, b])
    n = db.size
    for ev in events:
        a, b = ev
        lo, hi = a, b
        while lo > 0 and a - lo < edge_max and edge[lo - 1]:
            lo -= 1
        while hi < n and hi - b < edge_max and edge[hi]:
            hi += 1
        ev[0], ev[1] = lo, hi
    blocked = _blocked(db, frame, dubbed, policy, busy, openings if policy.inner_pauses else ())
    bgm_power: np.ndarray | None = None
    if bgm is not None and Path(bgm).is_file():
        bgm_power = _smooth(frame_power(bgm, frame)[0])
    min_frames = max(1, int(math.ceil(policy.min_s / frame - 1e-9)))
    pad = int(round(policy.pad_s / frame))
    kept: list[tuple[int, int]] = []
    masked = 0
    for a, b in events:
        for ra, rb in _runs(~blocked[a:b]):
            pa, pb = a + ra, a + rb
            loud = core[pa:pb]
            if int(loud.sum()) < min_frames:
                continue
            if bgm_power is not None and pb <= bgm_power.size:
                level = 10.0 * math.log10(float(np.mean(power[pa:pb][loud])) + _EPS)
                music = 10.0 * math.log10(float(np.mean(bgm_power[pa:pb])) + _EPS)
                if level < music - policy.max_below_bgm_db:
                    masked += 1
                    continue
            qa, qb = pa, pb
            while qa > 0 and pa - qa < pad and not blocked[qa - 1]:
                qa -= 1
            while qb < n and qb - pb < pad and not blocked[qb]:
                qb += 1
            kept.append((qa, qb))
    kept.sort()
    merged: list[list[int]] = []
    for a, b in kept:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    spans = [(round(a * frame, 3), round(b * frame, 3)) for a, b in merged]
    return VocalSounds(spans=spans, ref_db=round(ref, 1), threshold_db=round(thr, 1), masked=masked)


__all__ = ["FRAME_S", "VocalSoundPolicy", "VocalSounds", "frame_power", "vocal_sound_spans"]
