"""Phát hiện vùng có tiếng theo năng lượng (VAD đơn giản) cho adapter giả của profile dev và tiện ích đo.

Đọc file theo khối nên file dài không tốn bộ nhớ: năng lượng tính theo bước 10 ms (trung bình bình
phương của tín hiệu mono), làm mượt 3 bước, rồi coi là có tiếng khi không thấp hơn bước to nhất quá
top_db và không dưới ngưỡng tuyệt đối floor_db (dBFS). Khoảng lặng ngắn hơn min_gap_s được lấp, vùng
ngắn hơn min_speech_s bị bỏ, vùng dài hơn max_region_s được cắt ở chỗ nhỏ tiếng nhất.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

HOP_S = 0.010
EPS = 1e-12


@dataclass(frozen=True)
class Region:
    start: float                       # giây
    end: float
    level_db: float                    # năng lượng trung bình của vùng (dBFS)

    @property
    def duration(self) -> float:
        return self.end - self.start


def hop_energies(path: str | Path, hop_s: float = HOP_S, block_hops: int = 4096) -> tuple[np.ndarray, float]:
    """(năng lượng mean-square mono của từng bước, độ dài thật của một bước tính bằng giây).

    Bước cuối ngắn hơn hop vẫn được tính. Độ dài bước là round(sr × hop_s) mẫu chia sr."""
    info = sf.info(str(path))
    sr = int(info.samplerate)
    hop = max(1, int(round(sr * hop_s)))
    chunks: list[np.ndarray] = []
    rest = np.zeros(0, dtype=np.float64)
    with sf.SoundFile(str(path)) as f:
        while True:
            block = f.read(hop * block_hops, dtype="float32", always_2d=True)
            if len(block) == 0:
                break
            mono = block.astype(np.float64).mean(axis=1)
            data = np.concatenate([rest, mono]) if len(rest) else mono
            n = len(data) // hop
            if n:
                chunks.append(np.mean(np.square(data[:n * hop].reshape(n, hop)), axis=1))
            rest = data[n * hop:]
    if len(rest):
        chunks.append(np.array([float(np.mean(np.square(rest)))]))
    energies = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float64)
    return energies, hop / sr


def to_db(energies: np.ndarray) -> np.ndarray:
    """mean-square -> dBFS (sin biên độ 1 có mean-square 0,5, tức khoảng -3 dBFS)."""
    return 10.0 * np.log10(np.asarray(energies, dtype=np.float64) + EPS)


def smooth(energies: np.ndarray, hops: int = 3) -> np.ndarray:
    """Trung bình trượt trên miền năng lượng, giữ nguyên độ dài."""
    x = np.asarray(energies, dtype=np.float64)
    if hops <= 1 or len(x) == 0:
        return x
    kernel = np.ones(hops) / hops
    return np.convolve(x, kernel, mode="same")


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """Các đoạn liên tiếp True dạng [a, b) theo chỉ số bước."""
    if len(mask) == 0:
        return []
    padded = np.concatenate([[False], mask.astype(bool), [False]])
    edges = np.flatnonzero(np.diff(padded.astype(np.int8)))
    return [(int(a), int(b)) for a, b in zip(edges[0::2], edges[1::2])]


def _split_long(a: int, b: int, db: np.ndarray, max_hops: int) -> list[tuple[int, int]]:
    """Cắt vùng [a, b) dài hơn max_hops ở bước nhỏ tiếng nhất trong nửa sau của cửa sổ max_hops."""
    out: list[tuple[int, int]] = []
    while b - a > max_hops:
        lo, hi = a + max_hops // 2, a + max_hops
        cut = lo + int(np.argmin(db[lo:hi])) if hi > lo else a + max_hops
        cut = max(cut, a + 1)
        out.append((a, cut))
        a = cut
    out.append((a, b))
    return out


def energy_regions(energies: np.ndarray, hop_dur: float, *, top_db: float = 30.0, floor_db: float = -45.0,
                   min_speech_s: float = 0.3, min_gap_s: float = 0.35, max_region_s: float = 15.0,
                   smooth_hops: int = 3) -> list[Region]:
    """Vùng có tiếng từ năng lượng theo bước (kết quả của hop_energies)."""
    if len(energies) == 0 or hop_dur <= 0:
        return []
    power = smooth(energies, smooth_hops)
    db = to_db(power)
    peak = float(db.max())
    if peak < floor_db:
        return []
    voiced = db >= max(peak - top_db, floor_db)
    runs = _runs(voiced)
    min_gap = max(0, int(round(min_gap_s / hop_dur)))
    merged: list[tuple[int, int]] = []
    for a, b in runs:
        if merged and a - merged[-1][1] < min_gap:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    min_speech = max(1, int(round(min_speech_s / hop_dur)))
    max_hops = max(min_speech + 1, int(round(max_region_s / hop_dur)))
    regions: list[Region] = []
    for a, b in merged:
        if b - a < min_speech:
            continue
        for x, y in _split_long(a, b, db, max_hops):
            level = float(10.0 * np.log10(float(np.mean(power[x:y])) + EPS))
            regions.append(Region(start=x * hop_dur, end=y * hop_dur, level_db=level))
    return regions


def file_regions(path: str | Path, **kwargs: Any) -> list[Region]:
    """energy_regions đọc thẳng từ file WAV; kwargs như energy_regions."""
    energies, hop_dur = hop_energies(path)
    duration = float(sf.info(str(path)).duration)
    regions = energy_regions(energies, hop_dur, **kwargs)
    return [Region(r.start, min(r.end, duration), r.level_db) for r in regions if r.start < duration]


__all__ = ["HOP_S", "Region", "energy_regions", "file_regions", "hop_energies", "smooth", "to_db"]
