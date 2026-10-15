"""Khâu extract: lấy âm thanh và ảnh đại diện từ file người dùng tải lên.

    run(job_dir, cfg, progress)    điểm vào của dubcore.run (dubcore.core.stage_api)

Đọc "video" của job.json (input/source.mp4, API ghi khi tạo job), gọi adapter ffmpeg_extract (venv core,
chỉ dùng ffmpeg và ffprobe; tạo qua registry như mọi khâu vì code khung có Stage.EXTRACT, Protocol
Extractor và stages.extract) để ghi audio/source_16k.wav (16 kHz mono), audio/source_44k.wav (44,1 kHz
stereo), audio/thumbnail.jpg khi có hình và input/source_preview.mp4 (bản xem trước 480p cho trình phát web,
stages.extract.params.preview, mặc định bật). job.json thêm duration, has_video và khối audio; file chỉ có
tiếng thì has_video=false, audio.thumbnail=null và audio.source_preview=null (cũng null khi tắt preview hay
ffmpeg không tạo được bản xem trước). ffmpeg lỗi khi lấy âm thanh, ảnh thì FFMPEG_FAILED (mã thoát 14).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Mapping

from dubcore.core import jobfile, registry
from dubcore.core.interfaces import ExtractResult, ProgressFn, Stage, StageError

log = logging.getLogger(__name__)


def _input_media(job_dir: Path, job: Mapping[str, Any]) -> Path:
    rel = job.get("video")
    if not rel:
        raise StageError("FFMPEG_FAILED", "job.json chưa có trường video (file tải lên)",
                         {"missing": "video"})
    path = jobfile.abs_path(job_dir, str(rel))
    if not path.is_file():
        raise StageError("FFMPEG_FAILED", f"Không tìm thấy file tải lên {rel}", {"missing": str(rel)})
    return path


def _place(src: Path | None, job_dir: Path, rel: str) -> str | None:
    """Đưa file adapter ghi về đúng đường dẫn chuẩn của thư mục job; trả đường dẫn tương đối."""
    if src is None:
        return None
    want = jobfile.abs_path(job_dir, rel)
    if Path(src).resolve() != want.resolve():
        want.parent.mkdir(parents=True, exist_ok=True)
        os.replace(src, want)
    return rel


def run(job_dir: Path, cfg: dict[str, Any], progress: ProgressFn) -> None:
    """Điểm vào của khâu extract (dubcore.run extract --job-dir ...)."""
    job_dir = Path(job_dir)
    job = jobfile.load(job_dir)
    media = _input_media(job_dir, job)
    out_dir = job_dir / "audio"
    out_dir.mkdir(parents=True, exist_ok=True)
    st = cfg["stages"][Stage.EXTRACT.value]
    extractor = registry.create_from_config(Stage.EXTRACT, st)
    progress(0.0, "Đang lấy âm thanh khỏi video")
    extractor.load()
    try:
        res: ExtractResult = extractor.extract(media, out_dir, progress)  # type: ignore[attr-defined]
    finally:
        extractor.unload()
    audio_16k = _place(Path(res.audio_16k), job_dir, jobfile.AUDIO_16K)
    audio_44k = _place(Path(res.audio_44k), job_dir, jobfile.AUDIO_44K)
    thumbnail = _place(Path(res.thumbnail), job_dir, jobfile.THUMBNAIL) if res.thumbnail else None
    if thumbnail is None:   # lần chạy trước có hình, file mới chỉ có tiếng: bỏ ảnh cũ
        jobfile.abs_path(job_dir, jobfile.THUMBNAIL).unlink(missing_ok=True)
    preview_src = getattr(res, "preview", None)
    preview = _place(Path(preview_src), job_dir, jobfile.SOURCE_PREVIEW) if preview_src else None
    if preview is None:     # không có hình hoặc tắt preview: bỏ bản xem trước của lần chạy trước
        jobfile.abs_path(job_dir, jobfile.SOURCE_PREVIEW).unlink(missing_ok=True)
    with jobfile.edit(job_dir) as job:
        job["duration"] = round(float(res.duration), 2)
        job["has_video"] = bool(res.has_video)
        job["audio"] = {"source_16k": audio_16k, "source_44k": audio_44k, "thumbnail": thumbnail,
                        "source_preview": preview}
    log.info("extract: %.2f giây, có hình: %s", res.duration, res.has_video)
    progress(1.0, "Đã lấy âm thanh khỏi video")


__all__ = ["run"]
