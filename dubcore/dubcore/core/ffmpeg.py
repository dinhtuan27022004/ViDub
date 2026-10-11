"""Gọi ffmpeg/ffprobe dùng chung cho extract, mix, Stretcher và tiện ích audio.

Mọi lỗi của ffmpeg (mã thoát khác 0, không tìm thấy chương trình, quá thời gian) thành
AdapterError("FFMPEG_FAILED") với details.stderr_tail là các dòng cuối của stderr (06-hợp-đồng-api, Mã lỗi).
"""

from __future__ import annotations

import functools
import json
import os
import subprocess
from pathlib import Path
from typing import Any, Sequence

from dubcore.core.interfaces import AdapterError

STDERR_TAIL_CHARS = 2000
ATEMPO_MIN, ATEMPO_MAX = 0.5, 2.0


def ffmpeg_bin() -> str:
    """Chương trình ffmpeg: biến DUB_FFMPEG hoặc "ffmpeg" trên PATH."""
    return os.environ.get("DUB_FFMPEG") or "ffmpeg"


def ffprobe_bin() -> str:
    return os.environ.get("DUB_FFPROBE") or "ffprobe"


def _tail(text: str) -> str:
    return text[-STDERR_TAIL_CHARS:]


def run_ffmpeg(args: Sequence[str | Path], *, ffmpeg: str | None = None,
               timeout: float | None = None) -> subprocess.CompletedProcess[str]:
    """Chạy ffmpeg -y -hide_banner -loglevel error <args>. Lỗi thì AdapterError FFMPEG_FAILED."""
    exe = ffmpeg or ffmpeg_bin()
    cmd = [exe, "-y", "-hide_banner", "-nostdin", "-loglevel", "error", *map(str, args)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=timeout)
    except FileNotFoundError as e:
        raise AdapterError("FFMPEG_FAILED", f"không tìm thấy {exe}", stderr_tail="") from e
    except subprocess.TimeoutExpired as e:
        stderr = e.stderr.decode(errors="replace") if isinstance(e.stderr, bytes) else (e.stderr or "")
        raise AdapterError("FFMPEG_FAILED", f"ffmpeg quá {timeout} giây", stderr_tail=_tail(stderr)) from e
    if proc.returncode != 0:
        tail = _tail(proc.stderr)
        raise AdapterError("FFMPEG_FAILED", tail[-400:] or f"ffmpeg thoát mã {proc.returncode}",
                           stderr_tail=tail, returncode=proc.returncode)
    return proc


def ffprobe_json(path: str | Path, *, ffprobe: str | None = None,
                 timeout: float | None = 60.0) -> dict[str, Any]:
    """ffprobe -show_format -show_streams dạng JSON. Lỗi thì AdapterError FFMPEG_FAILED."""
    exe = ffprobe or ffprobe_bin()
    cmd = [exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=timeout)
    except FileNotFoundError as e:
        raise AdapterError("FFMPEG_FAILED", f"không tìm thấy {exe}", stderr_tail="") from e
    except subprocess.TimeoutExpired as e:
        raise AdapterError("FFMPEG_FAILED", f"ffprobe quá {timeout} giây", stderr_tail="") from e
    if proc.returncode != 0:
        tail = _tail(proc.stderr)
        raise AdapterError("FFMPEG_FAILED", tail[-400:] or f"ffprobe thoát mã {proc.returncode}",
                           stderr_tail=tail, returncode=proc.returncode)
    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError as e:
        raise AdapterError("FFMPEG_FAILED", f"ffprobe trả JSON hỏng: {e}",
                           stderr_tail=_tail(proc.stderr)) from e
    return data if isinstance(data, dict) else {}


@functools.lru_cache(maxsize=32)
def has_filter(name: str, ffmpeg: str | None = None) -> bool:
    """ffmpeg có filter này không (ví dụ rubberband cần build với --enable-librubberband)."""
    exe = ffmpeg or ffmpeg_bin()
    try:
        out = subprocess.run([exe, "-hide_banner", "-filters"], capture_output=True, text=True,
                             check=False, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    for line in out.splitlines():
        parts = line.split()
        if len(parts) > 1 and parts[1] == name:
            return True
    return False


def atempo_filter(tempo: float) -> str:
    """Chuỗi filter atempo cho hệ số bất kỳ > 0: ngoài [0,5; 2,0] thì nối nhiều atempo để không bỏ mẫu."""
    if tempo <= 0:
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"tempo phải dương: {tempo}")
    parts: list[str] = []
    t = float(tempo)
    while t > ATEMPO_MAX:
        parts.append(f"atempo={ATEMPO_MAX:.4f}")
        t /= ATEMPO_MAX
    while t < ATEMPO_MIN:
        parts.append(f"atempo={ATEMPO_MIN:.4f}")
        t /= ATEMPO_MIN
    parts.append(f"atempo={t:.4f}")
    return ",".join(parts)


__all__ = ["atempo_filter", "ffmpeg_bin", "ffprobe_bin", "ffprobe_json", "has_filter", "run_ffmpeg"]
