"""Đo độ dài phần có tiếng và tiện ích WAV, dùng CHUNG cho DurationController, khâu tts, mix và metric
(canon mục 18: speech_span(path, top_db=40) sau khi cắt lặng đầu và cuối).

Chỉ dùng numpy và soundfile; đổi tần số lấy mẫu bằng ffmpeg khi cần. dubcore.audio re-export các hàm này.
"""

from __future__ import annotations

import functools
import logging
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
import soundfile as sf

from dubcore.core.ffmpeg import run_ffmpeg
from dubcore.core.interfaces import AdapterError

log = logging.getLogger(__name__)

FRAME_S, HOP_S = 0.025, 0.010
SILENT_PEAK = 1e-4                  # khung to nhất dưới -80 dBFS: coi cả file là im lặng
_PAUSE = re.compile(r"[,;:.!?…]+")


@dataclass(frozen=True)
class AudioInfo:
    samplerate: int
    channels: int
    frames: int
    duration: float
    format: str
    subtype: str


def audio_info(path: Path | str) -> AudioInfo:
    """Thông tin file audio (đọc header bằng soundfile)."""
    info = sf.info(str(path))
    return AudioInfo(samplerate=int(info.samplerate), channels=int(info.channels), frames=int(info.frames),
                     duration=float(info.duration), format=str(info.format), subtype=str(info.subtype))


def audio_duration(path: Path | str) -> float:
    """Độ dài cả file (giây), kể cả lặng. Độ dài câu nói thì dùng speech_span."""
    return audio_info(path).duration


def to_mono(wav: np.ndarray) -> np.ndarray:
    x = np.asarray(wav, dtype=np.float32)
    return x.mean(axis=1) if x.ndim > 1 else x


def read_wav(path: Path | str, *, mono: bool = False) -> tuple[np.ndarray, int]:
    """Đọc audio thành float32 [-1, 1]; mono=True thì trộn các kênh."""
    wav, sr = sf.read(str(path), dtype="float32", always_2d=False)
    return (to_mono(wav) if mono else wav), int(sr)


def write_wav(path: Path | str, wav: np.ndarray, sr: int, subtype: str = "PCM_16") -> Path:
    """Ghi WAV nguyên tử (file tạm .part rồi os.replace). Giá trị ngoài [-1, 1] bị kẹp."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    data = np.clip(np.asarray(wav, dtype=np.float32), -1.0, 1.0)
    try:
        sf.write(str(tmp), data, int(sr), subtype=subtype, format="WAV")
        os.replace(tmp, path)
    except BaseException:   # kể cả SystemExit khi runner huỷ bằng SIGTERM: không để lại .part
        tmp.unlink(missing_ok=True)
        raise
    return path


def speech_bounds(wav: np.ndarray, sr: int, top_db: float = 40.0) -> tuple[int, int]:
    """(mẫu đầu, mẫu cuối) của phần có tiếng: khung có RMS không thấp hơn khung to nhất quá top_db dB.

    Khung 25 ms, bước 10 ms như code khung; RMS tính bằng tổng tích luỹ nên file dài không tốn bộ nhớ
    theo cỡ khung × số khung."""
    x = to_mono(wav)
    frame, hop = max(1, int(sr * FRAME_S)), max(1, int(sr * HOP_S))
    if len(x) < frame:
        return 0, 0
    n = 1 + (len(x) - frame) // hop
    csum = np.concatenate(([0.0], np.cumsum(np.square(x, dtype=np.float64))))
    starts = hop * np.arange(n)
    energy = np.maximum(csum[starts + frame] - csum[starts], 0.0)
    rms = np.sqrt(energy / frame)
    peak = float(rms.max())
    if peak < SILENT_PEAK:
        return 0, 0
    voiced = np.flatnonzero(rms >= peak * 10 ** (-top_db / 20))
    return int(voiced[0] * hop), int(voiced[-1] * hop + frame)


def speech_span(path: Path | str, top_db: float = 40.0) -> float:
    """Độ dài (giây) từ chỗ bắt đầu có tiếng tới chỗ hết tiếng."""
    wav, sr = sf.read(str(path), dtype="float32")
    start, end = speech_bounds(wav, sr, top_db)
    return (end - start) / sr


def trim_silence(path: Path | str, top_db: float = 40.0, keep_s: float = 0.05) -> float:
    """Cắt lặng đầu và cuối ngay trên file, chừa keep_s mỗi bên. Trả độ dài file mới (giây)."""
    wav, sr = sf.read(str(path), dtype="float32")
    start, end = speech_bounds(wav, sr, top_db)
    if end <= start:
        raise AdapterError("EMPTY_AUDIO", f"{path}: không có tiếng")
    keep = int(keep_s * sr)
    wav = wav[max(0, start - keep):min(len(wav), end + keep)]
    write_wav(path, wav, sr, subtype="PCM_16")
    return len(wav) / sr


# ---- Ước lượng thời lượng nói tự nhiên ----

def _fallback_normalize(text: str) -> str:
    """Chuẩn hoá tối thiểu khi chưa có dubcore.text.vi_normalize: NFC, mỗi chữ số tính một âm tiết."""
    t = unicodedata.normalize("NFC", text)
    return re.sub(r"\d", lambda m: f" {m.group(0)} ", t)


@functools.lru_cache(maxsize=1)
def _vi_normalizer() -> Callable[[str], str]:
    try:
        from dubcore.text.vi_normalize import normalize_vi  # số, ngày, ký hiệu -> chữ
    except ImportError:
        log.warning("chưa có dubcore.text.vi_normalize: ước lượng thời lượng chỉ chuẩn hoá NFC")
        return _fallback_normalize
    return normalize_vi


def estimate_speech_seconds(text: str, sec_per_syllable: float = 0.22, pause_s: float = 0.15,
                            min_s: float = 0.3, normalize: Callable[[str], str] | None = None) -> float:
    """Ước lượng thời lượng nói tự nhiên của câu tiếng Việt: số âm tiết × sec_per_syllable, cộng nghỉ
    ở dấu câu giữa câu. Số, ngày, ký hiệu được đọc thành chữ (normalize_vi) trước khi đếm."""
    t = (normalize or _vi_normalizer())(text)
    syllables = len(re.findall(r"\w+", t))
    pauses = len(_PAUSE.findall(t.rstrip(" .!?…")))
    return max(min_s, syllables * sec_per_syllable + pauses * pause_s)


# ---- Đổi định dạng, cắt đoạn ----

def resample_wav(src: Path | str, dst: Path | str, sr: int, channels: int | None = 1) -> Path:
    """Đổi tần số lấy mẫu (và số kênh) bằng ffmpeg, ghi WAV PCM16 nguyên tử. src có thể trùng dst."""
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".part")
    args: list[str | Path] = ["-i", str(src), "-vn", "-ar", str(int(sr))]
    if channels is not None:
        args += ["-ac", str(int(channels))]
    args += ["-c:a", "pcm_s16le", "-f", "wav", str(tmp)]
    try:
        run_ffmpeg(args)
        os.replace(tmp, dst)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return dst


def ensure_wav_format(path: Path | str, sr: int, channels: int | None = 1) -> Path:
    """Đưa file về đúng sample rate (và số kênh) ngay tại chỗ; đã đúng thì không làm gì.
    Ví dụ khâu tts chuyển mms_tts_vie 16 kHz về 24 kHz mono."""
    path = Path(path)
    info = audio_info(path)
    if info.samplerate == int(sr) and (channels is None or info.channels == int(channels)) \
            and info.format == "WAV":
        return path
    return resample_wav(path, path, sr, channels)


def cut_wav(src: Path | str, dst: Path | str, start: float, end: float, sr: int | None = None,
            mono: bool = True) -> Path:
    """Cắt đoạn [start, end) giây của src ra dst (WAV PCM16), trộn mono nếu cần, đổi sr bằng ffmpeg."""
    if not end > start >= 0:
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"đoạn cắt sai: {start}..{end}")
    info = audio_info(src)
    a = min(info.frames, int(round(start * info.samplerate)))
    b = min(info.frames, int(round(end * info.samplerate)))
    if b <= a:
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"đoạn {start}..{end} nằm ngoài file {src}")
    wav, file_sr = sf.read(str(src), start=a, stop=b, dtype="float32", always_2d=False)
    if mono:
        wav = to_mono(wav)
    dst = Path(dst)
    write_wav(dst, wav, file_sr)
    if sr is not None and int(sr) != int(file_sr):
        resample_wav(dst, dst, int(sr), 1 if mono else None)
    return dst


__all__ = [
    "FRAME_S", "HOP_S", "SILENT_PEAK", "AudioInfo", "audio_duration", "audio_info", "cut_wav",
    "ensure_wav_format", "estimate_speech_seconds", "read_wav", "resample_wav", "speech_bounds",
    "speech_span", "to_mono", "trim_silence", "write_wav",
]
