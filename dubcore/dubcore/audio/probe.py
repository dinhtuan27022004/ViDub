"""Đọc thông tin media bằng ffprobe cho khâu extract và mix: thời lượng, có hình không, có tiếng không.

Luồng hình "thật" là luồng video không phải ảnh bìa (disposition.attached_pic của mp3/m4a có bìa), nên
file chỉ có tiếng kèm ảnh bìa vẫn là has_video=false. Thời lượng lấy từ format.duration, thiếu thì từ
luồng dài nhất; mkv/webm không ghi duration theo luồng mà ghi ở tags.DURATION ("00:05:12.480000000").
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from dubcore.core.ffmpeg import ffprobe_json


@dataclass(frozen=True)
class MediaInfo:
    duration: float                    # giây; 0.0 nếu ffprobe không đọc được
    has_video: bool
    has_audio: bool
    audio_duration: float | None = None
    video_duration: float | None = None
    audio_start: float | None = None   # start_time của luồng (âm khi codec có mẫu mồi, ví dụ AAC trong mkv)
    video_start: float | None = None
    audio_codec: str | None = None
    video_codec: str | None = None
    audio_channels: int | None = None
    audio_sample_rate: int | None = None
    width: int | None = None
    height: int | None = None


def parse_duration(value: Any) -> float | None:
    """"312.480000" hoặc "00:05:12.480000000" -> 312.48; "N/A", rỗng, âm, NaN -> None."""
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.upper() == "N/A":
        return None
    try:
        if ":" in text:
            parts = [float(p) for p in text.split(":")]
            seconds = 0.0
            for p in parts:
                seconds = seconds * 60 + p
        else:
            seconds = float(text)
    except ValueError:
        return None
    if math.isnan(seconds) or math.isinf(seconds) or seconds < 0:
        return None
    return seconds


def _stream_duration(stream: Mapping[str, Any]) -> float | None:
    d = parse_duration(stream.get("duration"))
    if d is None:
        tags = stream.get("tags") or {}
        d = parse_duration(tags.get("DURATION") or tags.get("duration"))
    return d


def _start_time(stream: Mapping[str, Any]) -> float | None:
    value = stream.get("start_time")
    if value is None or str(value).strip().upper() == "N/A":
        return None
    try:
        t = float(value)
    except (TypeError, ValueError):
        return None
    return t if math.isfinite(t) else None


def _is_cover_art(stream: Mapping[str, Any]) -> bool:
    disposition = stream.get("disposition") or {}
    return bool(disposition.get("attached_pic")) or bool(disposition.get("timed_thumbnails"))


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def media_info_from_probe(data: Mapping[str, Any]) -> MediaInfo:
    """Dựng MediaInfo từ JSON của ffprobe -show_format -show_streams (tách riêng để test không cần file)."""
    streams = [s for s in data.get("streams") or [] if isinstance(s, Mapping)]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    video = [s for s in streams if s.get("codec_type") == "video" and not _is_cover_art(s)]
    a = audio[0] if audio else None
    v = video[0] if video else None
    audio_d = _stream_duration(a) if a else None
    video_d = _stream_duration(v) if v else None
    duration = parse_duration((data.get("format") or {}).get("duration"))
    if duration is None:
        known = [d for d in (_stream_duration(s) for s in streams) if d is not None]
        duration = max(known) if known else 0.0
    return MediaInfo(
        duration=float(duration), has_video=v is not None, has_audio=a is not None,
        audio_duration=audio_d, video_duration=video_d,
        audio_start=_start_time(a) if a else None, video_start=_start_time(v) if v else None,
        audio_codec=str(a.get("codec_name")) if a and a.get("codec_name") else None,
        video_codec=str(v.get("codec_name")) if v and v.get("codec_name") else None,
        audio_channels=_int(a.get("channels")) if a else None,
        audio_sample_rate=_int(a.get("sample_rate")) if a else None,
        width=_int(v.get("width")) if v else None, height=_int(v.get("height")) if v else None,
    )


def probe_media(path: str | Path, *, timeout: float | None = 60.0) -> MediaInfo:
    """ffprobe file media; lỗi đọc file thì AdapterError FFMPEG_FAILED (từ ffprobe_json)."""
    return media_info_from_probe(ffprobe_json(path, timeout=timeout))


__all__ = ["MediaInfo", "media_info_from_probe", "parse_duration", "probe_media"]
