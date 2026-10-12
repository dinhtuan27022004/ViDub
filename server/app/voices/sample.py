"""Chuẩn hoá mẫu giọng tải lên (POST /voices) bằng ffmpeg, chạy ngay trong tiến trình API.

Quy tắc (Hợp đồng API, POST /voices; docs/adr/0880-chuan-hoa-mau-giong.md):
- Đọc file bằng ffprobe: không đọc được là 422 VOICE_SAMPLE_INVALID (reason unreadable); đọc được nhưng không
  phải wav, mp3, flac, m4a hoặc không có luồng âm thanh là 415 UNSUPPORTED_MEDIA_TYPE.
- Độ dài file gốc phải trong [VOICE_UPLOAD_MIN_SEC, VOICE_UPLOAD_MAX_SEC] = [5, 15] giây (reason too_short,
  too_long).
- ffmpeg chuyển về WAV PCM 16 bit mono 24 kHz, bỏ lặng đầu và cuối (ngưỡng -50 dBFS, giữ 50 ms), không có lời
  mẫu (ref_text) thì cắt về tối đa VOICE_NORMALIZED_MAX_SEC = 10 giây (có ref_text thì giữ nguyên để lời khớp
  audio).
- Sau khi bỏ lặng còn dưới REF_AUDIO_MIN_SEC = 3 giây, hoặc đỉnh âm dưới -45 dBFS: mẫu gần như im lặng (reason
  silent).
- Mọi lần gọi ffprobe/ffmpeg dùng chung ngân sách FFMPEG_TIMEOUT_SEC = 15 giây (hết giờ: reason timeout).
Ghi file đích bằng file tạm `.part` rồi os.replace.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import struct
import subprocess
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core import storage
from app.errors import ApiError
from app.settings import get_settings

TARGET_SAMPLE_RATE = 24000
SILENCE_THRESHOLD_DB = -50.0
SILENCE_KEEP_SEC = 0.05
SILENT_PEAK_DBFS = -45.0
# Họ định dạng ffprobe chấp nhận (m4a đọc ra "mov,mp4,m4a,3gp,3g2,mj2").
ACCEPTED_FORMATS: frozenset[str] = frozenset({"wav", "mp3", "flac", "mov", "mp4", "m4a"})

_MESSAGES: dict[str, str] = {
    "unreadable": "Không đọc được file âm thanh này.",
    "too_short": "Mẫu giọng cần dài ít nhất {min:g} giây.",
    "too_long": "Mẫu giọng dài tối đa {max:g} giây.",
    "silent": "Mẫu giọng gần như im lặng, hãy chọn đoạn có tiếng nói rõ.",
    "timeout": "Xử lý mẫu giọng quá lâu, hãy thử file khác.",
}


@dataclass(frozen=True, slots=True)
class ProbeResult:
    format_names: frozenset[str]
    duration: float
    has_audio: bool


@dataclass(frozen=True, slots=True)
class NormalizedSample:
    """Mẫu đã chuẩn hoá: độ dài (giây) của file WAV đích và độ dài file gốc."""

    path: Path
    duration: float
    source_duration: float


def sample_invalid(reason: str, **details: Any) -> ApiError:
    """422 VOICE_SAMPLE_INVALID với details.reason và câu tiếng Việt theo lý do."""
    settings = get_settings()
    template = _MESSAGES.get(reason, _MESSAGES["unreadable"])
    message = template.format(min=settings.VOICE_UPLOAD_MIN_SEC, max=settings.VOICE_UPLOAD_MAX_SEC)
    return ApiError("VOICE_SAMPLE_INVALID", message, {"reason": reason, **details})


class _Budget:
    """Ngân sách thời gian chung cho các tiến trình con của một lần chuẩn hoá."""

    def __init__(self, seconds: float) -> None:
        self.deadline = time.monotonic() + seconds

    def remaining(self) -> float:
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise sample_invalid("timeout")
        return left


def _run(cmd: list[str], budget: _Budget) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(cmd, capture_output=True, timeout=budget.remaining(), check=False)
    except subprocess.TimeoutExpired:
        raise sample_invalid("timeout") from None


def _binary(name: str) -> str:
    found = shutil.which(name)
    if found is None:
        raise RuntimeError(f"Không tìm thấy {name} trong PATH")
    return found


def probe(path: Path, budget: _Budget) -> ProbeResult:
    """ffprobe -show_format -show_streams; không đọc được thì 422 VOICE_SAMPLE_INVALID (unreadable)."""
    result = _run(
        [
            _binary("ffprobe"),
            "-v",
            "error",
            "-show_entries",
            "format=format_name,duration:stream=codec_type",
            "-of",
            "json",
            str(path),
        ],
        budget,
    )
    if result.returncode != 0:
        raise sample_invalid("unreadable")
    try:
        data = json.loads(result.stdout.decode("utf-8", "replace") or "{}")
    except ValueError:
        raise sample_invalid("unreadable") from None
    fmt = data.get("format") or {}
    names = frozenset(part.strip() for part in str(fmt.get("format_name") or "").split(",") if part.strip())
    streams = data.get("streams") or []
    has_audio = any(isinstance(s, dict) and s.get("codec_type") == "audio" for s in streams)
    try:
        duration = float(fmt.get("duration"))
    except (TypeError, ValueError):
        duration = math.nan
    return ProbeResult(format_names=names, duration=duration, has_audio=has_audio)


def _wav_stats(path: Path) -> tuple[float, float]:
    """(độ dài giây, đỉnh dBFS) của WAV PCM 16 bit mono do ffmpeg vừa ghi."""
    with wave.open(str(path), "rb") as wav:
        frames = wav.getnframes()
        rate = wav.getframerate()
        width = wav.getsampwidth()
        raw = wav.readframes(frames)
    duration = frames / rate if rate else 0.0
    if width != 2 or not raw:
        return duration, -math.inf
    count = len(raw) // 2
    samples = struct.unpack(f"<{count}h", raw[: count * 2])
    peak = max((abs(s) for s in samples), default=0)
    peak_db = 20 * math.log10(peak / 32768) if peak > 0 else -math.inf
    return duration, peak_db


def normalize_voice_sample(src: Path, dst: Path, *, keep_full: bool) -> NormalizedSample:
    """Kiểm và chuẩn hoá src thành WAV mono 24 kHz ở dst (ghi .part rồi os.replace).

    keep_full=False (không có ref_text) thì cắt về tối đa VOICE_NORMALIZED_MAX_SEC giây. Lỗi người dùng ném
    ApiError (415 UNSUPPORTED_MEDIA_TYPE, 422 VOICE_SAMPLE_INVALID); dst không bị tạo khi lỗi.
    """
    settings = get_settings()
    budget = _Budget(settings.FFMPEG_TIMEOUT_SEC)
    info = probe(src, budget)
    if not info.has_audio or not (info.format_names & ACCEPTED_FORMATS):
        raise ApiError(
            "UNSUPPORTED_MEDIA_TYPE",
            "File không phải âm thanh wav, mp3, flac hoặc m4a.",
            {"accepted": ["wav", "mp3", "flac", "m4a"]},
        )
    if not math.isfinite(info.duration) or info.duration <= 0:
        raise sample_invalid("unreadable")
    source_duration = round(info.duration, 2)
    if info.duration < settings.VOICE_UPLOAD_MIN_SEC:
        raise sample_invalid("too_short", duration=source_duration, min=settings.VOICE_UPLOAD_MIN_SEC)
    if info.duration > settings.VOICE_UPLOAD_MAX_SEC:
        raise sample_invalid("too_long", duration=source_duration, max=settings.VOICE_UPLOAD_MAX_SEC)

    trim = (
        f"silenceremove=start_periods=1:start_threshold={SILENCE_THRESHOLD_DB}dB:"
        f"start_silence={SILENCE_KEEP_SEC}:detection=peak"
    )
    audio_filter = f"{trim},areverse,{trim},areverse"
    cmd = [
        _binary("ffmpeg"),
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(src),
        "-vn",
        "-af",
        audio_filter,
        "-ac",
        "1",
        "-ar",
        str(TARGET_SAMPLE_RATE),
        "-c:a",
        "pcm_s16le",
    ]
    if not keep_full:
        cmd += ["-t", f"{settings.VOICE_NORMALIZED_MAX_SEC:g}"]
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = storage.part_path(dst)
    cmd += ["-f", "wav", str(part)]
    try:
        result = _run(cmd, budget)
        if result.returncode != 0 or not part.is_file():
            raise sample_invalid("unreadable")
        try:
            duration, peak_db = _wav_stats(part)
        except (wave.Error, EOFError, struct.error):
            raise sample_invalid("unreadable") from None
        if duration < settings.REF_AUDIO_MIN_SEC or peak_db < SILENT_PEAK_DBFS:
            raise sample_invalid("silent", duration=round(duration, 2))
        os.replace(part, dst)
    finally:
        part.unlink(missing_ok=True)
    return NormalizedSample(path=dst, duration=round(duration, 2), source_duration=source_duration)


__all__ = [
    "ACCEPTED_FORMATS",
    "NormalizedSample",
    "ProbeResult",
    "normalize_voice_sample",
    "probe",
    "sample_invalid",
]
