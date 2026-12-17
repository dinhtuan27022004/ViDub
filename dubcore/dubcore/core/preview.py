"""Bản xem trước nhẹ cho trình duyệt: H.264 480p, AAC 96 kbps stereo, +faststart.

Người dùng thường xem qua đường truyền chậm (khoảng 1 MB/s). Video lồng tiếng giữ nguyên luồng hình gốc
(1080p, khoảng 2,5 Mbps) nên phát trên web nặng. Khâu extract ghi input/source_preview.mp4 (hình và tiếng
gốc), khâu mix ghi output/r{n}/preview.mp4 (tiếng Việt). Trình phát của trang Duyệt phụ đề và Xem và tải về
dùng hai file này; nút tải về vẫn là file đầy đủ.

    PreviewSettings(height=480, crf=28, maxrate="900k", bufsize="1800k", preset="veryfast",
                    audio_bitrate="96k", keyframe_s=2.0)
    preview_args(video, part, audio=None, settings=None) -> list[str]
    render_preview(video, out, audio=None, settings=None, total_s=None, progress=None, timeout=None) -> Path

- Hình: thu về cao settings.height, giữ tỉ lệ khung hình, rộng chẵn. Video thấp hơn thì giữ chiều cao (làm
  chẵn), không phóng to. libx264 CRF có trần bitrate (maxrate, bufsize), yuv420p, khung khoá mỗi keyframe_s
  giây để tua nhanh trên đường truyền chậm.
- Tiếng: AAC audio_bitrate, stereo. `audio` là file tiếng thay luồng tiếng của video (mix dùng
  vi_audio.wav); None thì lấy luồng tiếng đầu tiên của video, nếu có.
- moov đặt trước mdat (+faststart) để trình duyệt phát ngay khi mới tải phần đầu.
- Ghi ra out + ".part" rồi os.replace; lỗi hay bị huỷ thì không để lại file dở.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from dubcore.audio.fftools import ProgressCallback, run_ffmpeg_progress
from dubcore.core.interfaces import AdapterError

PREVIEW_PRESETS = ("ultrafast", "superfast", "veryfast", "faster", "fast", "medium")


@dataclass(frozen=True)
class PreviewSettings:
    height: int = 480
    crf: int = 28
    maxrate: str = "900k"
    bufsize: str = "1800k"
    preset: str = "veryfast"
    audio_bitrate: str = "96k"
    keyframe_s: float = 2.0

    def __post_init__(self) -> None:
        if not (144 <= int(self.height) <= 2160 and 0 <= int(self.crf) <= 51
                and self.preset in PREVIEW_PRESETS and 0.5 <= float(self.keyframe_s) <= 10.0):
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"bản xem trước: height={self.height}, crf={self.crf}, preset={self.preset}, "
                               f"keyframe_s={self.keyframe_s} ngoài khoảng cho phép")

    @classmethod
    def from_params(cls, params: Mapping[str, Any]) -> PreviewSettings:
        """Từ tham số adapter dạng preview_height, preview_crf... (bỏ qua giá trị None)."""
        fields = ("height", "crf", "maxrate", "bufsize", "preset", "audio_bitrate", "keyframe_s")
        return cls(**{f: params[f"preview_{f}"] for f in fields if params.get(f"preview_{f}") is not None})


DEFAULT_SETTINGS = PreviewSettings()


def scale_filter(height: int) -> str:
    """Cao tối đa `height` (chẵn), rộng theo tỉ lệ khung hình và chẵn; không phóng to video thấp hơn."""
    return f"scale=w=-2:h='trunc(min({int(height)},ih)/2)*2'"


def preview_args(video: Path, part: Path, audio: Path | None = None,
                 settings: PreviewSettings | None = None) -> list[str]:
    """Tham số ffmpeg (không gồm -y, -loglevel) để ghi bản xem trước của `video` ra `part`."""
    st = settings or DEFAULT_SETTINGS
    args: list[str] = ["-i", str(video)]
    if audio is not None:
        args += ["-i", str(audio)]
    args += ["-map", "0:v:0", "-map", "1:a:0" if audio is not None else "0:a:0?", "-sn", "-dn",
             "-vf", scale_filter(st.height),
             "-c:v", "libx264", "-preset", st.preset, "-crf", str(int(st.crf)),
             "-maxrate", str(st.maxrate), "-bufsize", str(st.bufsize), "-pix_fmt", "yuv420p",
             "-force_key_frames", f"expr:gte(t,n_forced*{float(st.keyframe_s):g})",
             "-c:a", "aac", "-b:a", str(st.audio_bitrate), "-ac", "2",
             "-movflags", "+faststart", "-max_muxing_queue_size", "4096", "-f", "mp4", str(part)]
    return args


def render_preview(video: Path, out: Path, audio: Path | None = None, settings: PreviewSettings | None = None,
                   total_s: float | None = None, progress: ProgressCallback | None = None,
                   timeout: float | None = None) -> Path:
    """Ghi bản xem trước của `video` (tiếng lấy từ `audio` nếu có) ra `out`; lỗi thì FFMPEG_FAILED."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.name + ".part")
    try:
        run_ffmpeg_progress(preview_args(Path(video), part, audio, settings), total_s=total_s,
                            progress=progress, message="Đã tạo bản xem trước {done}/{total} giây",
                            timeout=timeout)
        if not part.is_file() or part.stat().st_size == 0:
            raise AdapterError("FFMPEG_FAILED",
                               f"ffmpeg không ghi được bản xem trước của {Path(video).name}", stderr_tail="")
        os.replace(part, out)
    finally:   # lỗi hay bị huỷ bằng SIGTERM: không để lại .part
        part.unlink(missing_ok=True)
    return out


__all__ = ["DEFAULT_SETTINGS", "PREVIEW_PRESETS", "PreviewSettings", "preview_args", "render_preview",
           "scale_filter"]
