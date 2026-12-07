"""Khớp mức giọng Việt theo giọng gốc từng câu, đo giọng gốc lọt vào nhạc nền, độ to đích của bản trộn
(docs/adr/1015).

Stem giọng gốc cộng stem nhạc nền chính là bản gốc, nên cách giữ đúng cân bằng của nhà làm phim là để nguyên
nhạc nền và đặt giọng Việt đúng mức giọng gốc của từng câu, thay vì hạ nhạc khi có thoại.

    source_levels(job, vocals)          {id câu: mức giọng gốc (dBFS có cổng) trong cửa sổ nói, hoặc None}
    match_gains(src, vi, speakers, p)   {id câu: số dB cộng vào giọng Việt}
    bleed_report(job, bgm)              giọng gốc lọt vào stem nhạc nền theo từng câu (dải 300–3400 Hz)
    auto_ducking_db(report, cap)        mức hạ nhạc nền của chế độ ducking "auto" (0 khi không lọt)

Khớp mức (match_gains):
- mức đích của câu = mức giọng gốc của câu; câu đo không tin được (dưới min_gated_s giây qua cổng, hoặc không
  có
  stem) dùng trung vị mức của cùng nhân vật, không có thì trung vị của cả phim;
- làm mượt nhẹ theo nhân vật: đích = (1 - smooth) × mức câu + smooth × trung vị của câu đó và hai câu kề cùng
  nhân vật, để hai câu liền nhau không nhảy mức vì một lần đo lệch, mà vẫn giữ chỗ thì thầm, chỗ quát;
- số dB = đích - mức giọng Việt (đo có cổng trên phần có tiếng của file tts), kẹp trong ±max_gain_db.
"""

from __future__ import annotations

import logging
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from dubcore.audio.levels import band_db, gated_db, gated_seconds, read_span
from dubcore.core.timing import segment_speech_window

log = logging.getLogger(__name__)

BLEED_CONTEXT_S = 3.0      # nhạc nền quanh câu dùng làm mốc so (mỗi bên)
BLEED_MIN_CONTEXT_S = 0.5  # cần ít nhất chừng này giây nhạc nền không có thoại quanh câu
BLEED_FLAG_DB = 6.0        # câu có dải tiếng nói của nhạc nền cao hơn quanh đó quá mức này: nghi lọt giọng


@dataclass(frozen=True)
class LevelPolicy:
    """stages.mix.level_match của cấu hình."""

    enabled: bool = True
    max_gain_db: float = 12.0
    smooth: float = 0.25
    min_gated_s: float = 0.3

    @classmethod
    def from_cfg(cls, value: Any) -> "LevelPolicy":
        if value is False:
            return cls(enabled=False)
        if not isinstance(value, Mapping):
            return cls()
        return cls(enabled=bool(value.get("enabled", True)),
                   max_gain_db=max(0.0, float(value.get("max_gain_db", 12.0))),
                   smooth=min(1.0, max(0.0, float(value.get("smooth", 0.25)))),
                   min_gated_s=max(0.0, float(value.get("min_gated_s", 0.3))))


@dataclass(frozen=True)
class SourceLevel:
    db: float | None          # mức có cổng của giọng gốc trong cửa sổ nói
    gated_s: float            # số giây qua cổng (độ tin của số đo)


def source_levels(job: Mapping[str, Any], vocals: Path | None) -> dict[int, SourceLevel]:
    """Mức giọng gốc của mọi câu trong cửa sổ nói (dubcore.core.timing), đo trên stems/vocals.wav."""
    out: dict[int, SourceLevel] = {}
    if vocals is None or not Path(vocals).is_file():
        return out
    for seg in job.get("segments") or []:
        if not isinstance(seg, Mapping):
            continue
        onset, offset = segment_speech_window(seg)
        x, sr = read_span(vocals, onset, offset)
        out[int(seg["id"])] = SourceLevel(gated_db(x, sr), gated_seconds(x, sr))
    return out


def clip_level(path: Path, start_s: float = 0.0, end_s: float | None = None) -> float | None:
    """Mức có cổng của file tts trong [start_s, end_s] (giây trong file)."""
    import soundfile as sf

    info = sf.info(str(path))
    end = float(info.duration) if end_s is None else float(end_s)
    x, sr = read_span(path, float(start_s), end)
    return gated_db(x, sr)


def _median(values: Sequence[float]) -> float | None:
    return float(statistics.median(values)) if values else None


def match_gains(src: Mapping[int, SourceLevel], vi: Mapping[int, float | None],
                speakers: Mapping[int, str | None], policy: LevelPolicy | None = None) -> dict[int, float]:
    """Số dB cộng vào giọng Việt của từng câu có mặt trong `vi` (xem đầu module). `vi` phải theo thứ tự thời
    gian (dict giữ thứ tự chèn): "câu kề cùng nhân vật" tính theo thứ tự đó."""
    policy = policy or LevelPolicy()
    if not policy.enabled:
        return {sid: 0.0 for sid in vi}
    reliable = {sid: lv.db for sid, lv in src.items()
                if lv.db is not None and lv.gated_s >= policy.min_gated_s}
    by_speaker: dict[str | None, list[int]] = {}
    for sid in vi:
        by_speaker.setdefault(speakers.get(sid), []).append(sid)
    global_med = _median([v for v in reliable.values() if v is not None])
    gains: dict[int, float] = {}
    for ids in by_speaker.values():
        spk_vals = [reliable[i] for i in ids if reliable.get(i) is not None]
        spk_med = _median([v for v in spk_vals if v is not None])
        fallback = spk_med if spk_med is not None else global_med
        raw = {i: reliable.get(i) if reliable.get(i) is not None else fallback for i in ids}
        for k, sid in enumerate(ids):
            level = raw[sid]
            vi_db = vi.get(sid)
            if level is None or vi_db is None:
                gains[sid] = 0.0
                continue
            neigh = [raw[ids[j]] for j in (k - 1, k, k + 1) if 0 <= j < len(ids) and raw[ids[j]] is not None]
            med = _median([v for v in neigh if v is not None])
            target = level if med is None else (1.0 - policy.smooth) * level + policy.smooth * med
            gain = max(-policy.max_gain_db, min(policy.max_gain_db, target - vi_db))
            gains[sid] = round(gain, 2)
    return gains


def _context(windows: Sequence[tuple[float, float]], a: float, b: float, span: float,
             duration: float | None) -> list[tuple[float, float]]:
    """Các đoạn trong [a - span, a) và (b, b + span] không chồng cửa sổ nói nào."""
    lo, hi = max(0.0, a - span), b + span if duration is None else min(float(duration), b + span)
    pieces = [(lo, a), (b, hi)]
    for ws, we in windows:
        nxt: list[tuple[float, float]] = []
        for pa, pb in pieces:
            if we <= pa or ws >= pb:
                nxt.append((pa, pb))
                continue
            if ws > pa:
                nxt.append((pa, ws))
            if we < pb:
                nxt.append((we, pb))
        pieces = nxt
    return [(pa, pb) for pa, pb in pieces if pb - pa > 0.05]


def bleed_report(job: Mapping[str, Any], bgm: Path | None, ids: Sequence[int] | None = None,
                 duration: float | None = None) -> dict[str, Any]:
    """Giọng gốc lọt vào stem nhạc nền: với mỗi câu (ids, mặc định mọi câu), mức dải 300–3400 Hz của nhạc nền
    trong cửa sổ nói trừ mức đó ở nhạc nền quanh câu (không có thoại, tối đa 3 giây mỗi bên). Trả
    {"segments": {id: dB}, "median_db", "flagged": [id có độ chênh > 6 dB]}."""
    out: dict[str, Any] = {"segments": {}, "median_db": None, "flagged": []}
    if bgm is None or not Path(bgm).is_file():
        return out
    segs = [s for s in job.get("segments") or [] if isinstance(s, Mapping)]
    windows = [segment_speech_window(s) for s in segs]
    wanted = set(ids) if ids is not None else None
    values: dict[int, float] = {}
    for seg, (a, b) in zip(segs, windows):
        sid = int(seg["id"])
        if wanted is not None and sid not in wanted:
            continue
        ctx = _context(windows, a, b, BLEED_CONTEXT_S, duration)
        if sum(pb - pa for pa, pb in ctx) < BLEED_MIN_CONTEXT_S:
            continue
        x, sr = read_span(bgm, a, b)
        inside = band_db(x, sr)
        parts = [read_span(bgm, pa, pb) for pa, pb in ctx]
        joined = np.concatenate([p[0] for p in parts]) if parts else np.zeros(0, dtype=np.float32)
        around = band_db(joined, parts[0][1]) if parts else None
        if inside is None or around is None:
            continue
        values[sid] = round(inside - around, 2)
    out["segments"] = values
    if values:
        out["median_db"] = round(float(statistics.median(values.values())), 2)
        out["flagged"] = sorted(sid for sid, v in values.items() if v > BLEED_FLAG_DB)
    return out


def auto_ducking_db(report: Mapping[str, Any], cap_db: float = 3.0, threshold_db: float = 1.0) -> float:
    """Mức hạ nhạc nền (dB, <= 0) của ducking "auto": chỉ hạ khi trung vị độ lọt quá threshold_db, hạ bằng
    phần
    vượt, tối đa cap_db."""
    med = report.get("median_db")
    if not isinstance(med, (int, float)):
        return 0.0
    return -round(min(abs(float(cap_db)), max(0.0, float(med) - threshold_db)), 2)


__all__ = ["BLEED_FLAG_DB", "LevelPolicy", "SourceLevel", "auto_ducking_db", "bleed_report", "clip_level",
           "match_gains", "source_levels"]
