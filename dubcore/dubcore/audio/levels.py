"""Đo mức tiếng cho khâu mix và lệnh đo đồng bộ (docs/adr/1015).

Hàm thuần numpy (venv core), không ghi file:

    gated_db(x, sr)                mức trung bình (dBFS) của các khối 50 ms to hơn -50 dBFS; None khi lặng
    gated_seconds(x, sr)           tổng thời lượng các khối đó
    activity(x, sr, threshold_db)  mảng bool theo khung 50 ms: có tiếng hay không
    band_db(x, sr, lo, hi)         mức năng lượng trong dải [lo, hi] Hz (dB), None khi lặng
    read_span(path, start, end)    đọc một đoạn [start, end) giây của file, trộn về mono

Mức "có cổng" giống cách khâu mix đo mức giọng gốc trước đây (_gated_power của ffmpeg_mix): khối 50 ms dưới
-50 dBFS coi là lặng, không kéo mức trung bình xuống. Hai đoạn cùng lời nói nhưng một đoạn có nhiều khoảng
ngừng
vẫn cho cùng mức.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import soundfile as sf

GATE_DB = -50.0          # khối nhỏ hơn coi là lặng
BLOCK_S = 0.05           # độ dài khối đo
ACTIVE_DB = -42.0        # ngưỡng "có tiếng" của activity
_EPS = 1e-12


def _mono(x: np.ndarray) -> np.ndarray:
    arr = np.asarray(x, dtype=np.float32)
    if arr.ndim == 2:
        arr = arr.mean(axis=1)
    return arr.reshape(-1)


def block_power(x: np.ndarray, sr: int, block_s: float = BLOCK_S) -> np.ndarray:
    """Bình phương trung bình của từng khối block_s giây (bỏ phần lẻ cuối)."""
    arr = _mono(x)
    block = max(1, int(round(sr * block_s)))
    n = len(arr) // block
    if n == 0:
        return np.zeros(0, dtype=np.float64)
    frames = arr[: n * block].astype(np.float64).reshape(n, block)
    return np.mean(np.square(frames), axis=1)


def gated_db(x: np.ndarray, sr: int, gate_db: float = GATE_DB, block_s: float = BLOCK_S) -> float | None:
    """Mức trung bình (dBFS) của các khối to hơn gate_db; không khối nào qua cổng thì None."""
    power = block_power(x, sr, block_s)
    loud = power[power > 10 ** (gate_db / 10.0)]
    if loud.size == 0:
        return None
    return float(10.0 * math.log10(float(np.mean(loud)) + _EPS))


def gated_seconds(x: np.ndarray, sr: int, gate_db: float = GATE_DB, block_s: float = BLOCK_S) -> float:
    """Tổng thời lượng (giây) các khối to hơn gate_db."""
    power = block_power(x, sr, block_s)
    return float(np.count_nonzero(power > 10 ** (gate_db / 10.0)) * block_s)


def activity(x: np.ndarray, sr: int, threshold_db: float = ACTIVE_DB, block_s: float = BLOCK_S) -> np.ndarray:
    """Mảng bool theo khung block_s: khung to hơn threshold_db là có tiếng."""
    power = block_power(x, sr, block_s)
    return power > 10 ** (threshold_db / 10.0)


def band_db(x: np.ndarray, sr: int, lo: float = 300.0, hi: float = 3400.0,
            frame: int = 2048) -> float | None:
    """Mức năng lượng (dB) trong dải [lo, hi] Hz, trung bình theo khung frame mẫu (cửa sổ Hann); lặng thì
    None.

    Dùng để đo giọng gốc lọt vào stem nhạc nền: dải tiếng nói của nhạc nền trong vùng thoại so với quanh
    đó."""
    arr = _mono(x)
    if len(arr) < frame:
        if len(arr) < 64:
            return None
        frame = 1 << int(math.floor(math.log2(len(arr))))
    n = len(arr) // frame
    frames = arr[: n * frame].astype(np.float64).reshape(n, frame) * np.hanning(frame)
    spec = np.abs(np.fft.rfft(frames, axis=1)) ** 2
    freqs = np.fft.rfftfreq(frame, 1.0 / sr)
    sel = (freqs >= lo) & (freqs <= hi)
    if not np.any(sel):
        return None
    power = float(np.mean(np.sum(spec[:, sel], axis=1))) / (frame * frame)
    if power <= 1e-14:
        return None
    return float(10.0 * math.log10(power))


def read_span(path: str | Path, start: float, end: float) -> tuple[np.ndarray, int]:
    """Đọc [start, end) giây của file âm thanh, trộn về mono float32; ngoài file thì mảng rỗng."""
    info = sf.info(str(path))
    sr = int(info.samplerate)
    a = max(0, int(round(float(start) * sr)))
    b = min(int(info.frames), int(round(float(end) * sr)))
    if b <= a:
        return np.zeros(0, dtype=np.float32), sr
    data, _sr = sf.read(str(path), start=a, frames=b - a, dtype="float32", always_2d=True)
    return _mono(data), sr


__all__ = ["ACTIVE_DB", "BLOCK_S", "GATE_DB", "activity", "band_db", "block_power", "gated_db",
           "gated_seconds", "read_span"]
