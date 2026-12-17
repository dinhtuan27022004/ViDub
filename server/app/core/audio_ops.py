"""Xử lý audio ngắn ngay trong tiến trình API bằng ffmpeg/ffprobe (Hợp đồng API: GET segment audio kind=source
và kind=vocals, PUT ref-audio, save-as-voice).

- Mọi lệnh có timeout FFMPEG_TIMEOUT_SEC (15 giây); quá hạn hoặc ffmpeg báo lỗi thì ném `AudioToolError`
  (router quyết định mã lỗi: 422 VOICE_SAMPLE_INVALID cho file người dùng gửi, 500 cho file của hệ thống).
- File ghi ra luôn qua file tạm `.part` rồi `os.replace` (quy ước repo); WAV PCM 16-bit mono.
- Mẫu giọng (refs/SPK_n.wav, voices/{voice_id}.wav) cùng định dạng khâu diarize ghi: 24 kHz mono
  (dubcore.audio.refs.REF_SR).
- Không import thư viện nặng; chỉ subprocess và module `wave` của thư viện chuẩn.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import subprocess
import wave
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from app.core.storage import part_path
from app.settings import get_settings

__all__ = [
    "REF_SAMPLE_RATE",
    "SILENCE_MAX_VOLUME_DB",
    "AudioToolError",
    "Span",
    "cut_segment_wav",
    "max_volume_db",
    "probe_duration",
    "render_spans",
    "transcode_sample",
    "wav_duration",
]

# Tần số mẫu của mẫu giọng, trùng dubcore.audio.refs.REF_SR.
REF_SAMPLE_RATE = 24_000
# Mẫu có đỉnh âm lượng thấp hơn ngưỡng này coi là im lặng (422 VOICE_SAMPLE_INVALID, reason silent).
SILENCE_MAX_VOLUME_DB = -50.0

_MAX_VOLUME_RE = re.compile(r"max_volume:\s*(-?inf|-?[0-9.]+)\s*dB")


class AudioToolError(RuntimeError):
    """ffmpeg hoặc ffprobe lỗi, quá hạn, hoặc file không đọc được. reason: timeout, failed, unreadable."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class Span:
    """Một khoảng thời gian (giây) trong file nguồn."""

    start: float
    end: float

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


def _timeout() -> float:
    return float(get_settings().FFMPEG_TIMEOUT_SEC)


def _run(args: Sequence[str], *, timeout: float | None = None) -> subprocess.CompletedProcess[bytes]:
    """Chạy ffmpeg/ffprobe, gom stdout và stderr; lỗi thì AudioToolError."""
    try:
        result = subprocess.run(  # noqa: S603 - đối số do server dựng, không qua shell
            list(args),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout if timeout is not None else _timeout(),
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise AudioToolError("timeout", f"{args[0]} chạy quá {exc.timeout} giây") from None
    except OSError as exc:
        raise AudioToolError("failed", f"không chạy được {args[0]}: {exc}") from None
    if result.returncode != 0:
        tail = result.stderr.decode("utf-8", "replace").strip().splitlines()[-3:]
        raise AudioToolError("failed", f"{args[0]} thoát mã {result.returncode}: {' | '.join(tail)}")
    return result


def _ffmpeg_base() -> list[str]:
    return ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y"]


def _fmt(value: float) -> str:
    return f"{max(0.0, value):.3f}"


def probe_duration(path: Path) -> float:
    """Độ dài luồng audio đầu tiên (giây) theo ffprobe; không đọc được hoặc không có audio: AudioToolError
    reason unreadable."""
    try:
        result = _run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=duration,codec_type:format=duration",
                "-of",
                "json",
                str(path),
            ]
        )
    except AudioToolError as exc:
        if exc.reason == "timeout":
            raise
        raise AudioToolError("unreadable", str(exc)) from None
    try:
        data = json.loads(result.stdout.decode("utf-8", "replace") or "{}")
    except ValueError:
        raise AudioToolError("unreadable", "ffprobe trả JSON hỏng") from None
    streams = data.get("streams") or []
    if not streams:
        raise AudioToolError("unreadable", "file không có luồng audio")
    for candidate in (streams[0].get("duration"), (data.get("format") or {}).get("duration")):
        try:
            value = float(candidate)
        except (TypeError, ValueError):
            continue
        if value > 0:
            return value
    raise AudioToolError("unreadable", "không đọc được độ dài audio")


def wav_duration(path: Path) -> float:
    """Độ dài file WAV PCM do server ghi (đọc header, không gọi ffprobe)."""
    try:
        with contextlib.closing(wave.open(str(path), "rb")) as handle:
            rate = handle.getframerate()
            return handle.getnframes() / float(rate) if rate else 0.0
    except (wave.Error, EOFError, OSError):
        return probe_duration(path)


def max_volume_db(path: Path) -> float:
    """Đỉnh âm lượng (dBFS) theo bộ lọc volumedetect; file im lặng hoàn toàn trả -inf."""
    args = [*_ffmpeg_base(), "-loglevel", "info", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"]
    result = _run(args)
    match = _MAX_VOLUME_RE.search(result.stderr.decode("utf-8", "replace"))
    if match is None:
        return float("-inf")
    value = match.group(1)
    return float("-inf") if value.endswith("inf") else float(value)


def cut_segment_wav(src: Path, start: float, end: float) -> bytes:
    """Cắt [start, end) của src thành WAV PCM 16-bit mono giữ tần số mẫu gốc, trả bytes (GET .../audio
    kind=source|vocals). Câu dài tối đa vài chục giây nên giữ trong bộ nhớ."""
    if end <= start:
        raise AudioToolError("failed", "khoảng cắt rỗng")
    result = _run(
        [
            *_ffmpeg_base(),
            "-ss",
            _fmt(start),
            "-t",
            _fmt(end - start),
            "-i",
            str(src),
            "-vn",
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            "-f",
            "wav",
            "-",
        ]
    )
    if len(result.stdout) <= 44:
        raise AudioToolError("failed", "ffmpeg không ghi ra mẫu nào")
    return result.stdout


def _replace_from_part(tmp: Path, out_path: Path) -> None:
    os.replace(tmp, out_path)


def render_spans(
    src: Path,
    spans: Sequence[Span],
    out_path: Path,
    *,
    max_sec: float | None,
    sample_rate: int = REF_SAMPLE_RATE,
) -> float:
    """Cắt các span từ src, ghép theo thứ tự, đổi về mono sample_rate, cắt về tối đa max_sec giây (None:
    giữ nguyên), ghi nguyên tử ra out_path. Trả độ dài file đã ghi (giây)."""
    if not spans:
        raise AudioToolError("failed", "không có đoạn nào để cắt")
    parts: list[str] = []
    labels: list[str] = []
    for n, span in enumerate(spans):
        label = f"a{n}"
        parts.append(
            f"[0:a]atrim=start={_fmt(span.start)}:end={_fmt(span.end)},asetpts=PTS-STARTPTS[{label}]"
        )
        labels.append(f"[{label}]")
    chain = "".join(labels) + f"concat=n={len(spans)}:v=0:a=1,aresample={sample_rate}"
    if max_sec is not None:
        chain += f",atrim=end={_fmt(max_sec)}"
    graph = ";".join([*parts, chain + "[out]"])
    return _render(["-i", str(src), "-filter_complex", graph, "-map", "[out]"], out_path, sample_rate)


def transcode_sample(
    src: Path, out_path: Path, *, max_sec: float | None, sample_rate: int = REF_SAMPLE_RATE
) -> float:
    """Đổi file người dùng tải lên (wav, mp3, flac, m4a) hoặc mẫu có sẵn về WAV mono sample_rate, cắt về tối
    đa max_sec giây; ghi nguyên tử. Trả độ dài file đã ghi."""
    args = ["-i", str(src), "-vn", "-map", "0:a:0"]
    if max_sec is not None:
        args += ["-t", _fmt(max_sec)]
    return _render(args, out_path, sample_rate)


def _render(input_args: Sequence[str], out_path: Path, sample_rate: int) -> float:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = part_path(out_path)
    try:
        _run(
            [
                *_ffmpeg_base(),
                *input_args,
                "-ac",
                "1",
                "-ar",
                str(sample_rate),
                "-c:a",
                "pcm_s16le",
                "-f",
                "wav",
                str(tmp),
            ]
        )
        duration = wav_duration(tmp)
        if duration <= 0:
            raise AudioToolError("unreadable", "file sau khi đổi không có mẫu âm thanh nào")
        _replace_from_part(tmp, out_path)
        return duration
    finally:
        with contextlib.suppress(FileNotFoundError):
            tmp.unlink()
