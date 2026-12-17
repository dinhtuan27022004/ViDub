"""Adapter ffmpeg_extract của khâu extract: lấy âm thanh và ảnh đại diện từ file tải lên (venv core).

Không phải model AI. ffprobe đọc thời lượng, luồng hình và tiếng. Một lệnh ffmpeg giải mã luồng tiếng một lần
và ghi hai file (mono 16 kHz cho ASR, stereo 44,1 kHz cho tách giọng), canh theo mốc của video (bỏ mẫu mồi
của codec, đệm lặng nếu tiếng bắt đầu muộn) và cắt đúng tới hết luồng tiếng mà ffprobe báo (bộ giải mã AAC
hay trả dư vài chục ms). Một lệnh nữa lấy khung hình ở thumbnail_at × thời lượng (10 % theo cấu hình) làm
thumbnail.jpg, thu về rộng tối đa thumbnail_width. Có hình và preview=true (mặc định) thì ghi thêm bản xem
trước nhẹ cho trình duyệt source_preview.mp4 (H.264 480p, CRF 28, trần 900 kbps, preset veryfast, AAC
96 kbps stereo, +faststart; dubcore.core.preview), khâu đặt về input/source_preview.mp4. Bản xem trước chỉ
là tiện ích: ffmpeg lỗi khi tạo nó thì ghi cảnh báo và bỏ qua (trình phát dùng video gốc). File không có
luồng tiếng (API đã chặn bằng MEDIA_PROBE_FAILED) hay ffmpeg lỗi khi lấy âm thanh, ảnh thì FFMPEG_FAILED.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from dubcore.audio.fftools import run_ffmpeg_progress
from dubcore.audio.probe import MediaInfo, probe_media
from dubcore.core.audio_utils import audio_info
from dubcore.core.ffmpeg import run_ffmpeg
from dubcore.core.interfaces import (
    AdapterBase,
    AdapterError,
    Capabilities,
    ExtractResult,
    ProgressFn,
    Stage,
)
from dubcore.core.preview import PreviewSettings, render_preview
from dubcore.core.registry import register

log = logging.getLogger(__name__)

AUDIO_16K_NAME = "source_16k.wav"
AUDIO_44K_NAME = "source_44k.wav"
THUMBNAIL_NAME = "thumbnail.jpg"
SOURCE_PREVIEW_NAME = "source_preview.mp4"
THUMB_END_MARGIN_S = 0.1       # không lấy khung sát cuối luồng hình (có thể không giải mã được)


def audio_window(info: MediaInfo) -> tuple[float, float | None]:
    """(mốc gốc, độ dài) của âm thanh cần lấy, theo giây của video.

    Mốc gốc là start_time của luồng hình (dương, ví dụ luồng tiếng và hình lệch nhau), không có hình thì 0.
    Độ dài tính tới hết luồng tiếng (start_time + duration của luồng tiếng); bỏ phần đệm cuối mà bộ giải mã
    AAC trả thêm và mẫu mồi (start_time âm trong mkv)."""
    ref = info.video_start if info.has_video and info.video_start and info.video_start > 0 else 0.0
    if info.audio_duration:
        end = (info.audio_start or 0.0) + info.audio_duration
    elif info.duration > 0:
        end = info.duration
    else:
        return ref, None
    length = end - ref
    return ref, (length if length > 0 else None)


def thumbnail_time(duration: float, video_duration: float | None, fraction: float) -> float:
    """Giây lấy ảnh đại diện: fraction × thời lượng, kẹp trong luồng hình; video quá ngắn thì giây 0."""
    length = video_duration if video_duration else duration
    if length <= 0:
        return 0.0
    t = max(0.0, min(1.0, fraction)) * length
    return round(max(0.0, min(t, length - THUMB_END_MARGIN_S)), 3)


@register(Stage.EXTRACT, "ffmpeg_extract", venv="core")
class FfmpegExtract(AdapterBase):
    """Lấy audio 16 kHz mono, 44,1 kHz stereo và thumbnail.jpg bằng ffmpeg/ffprobe."""

    def __init__(self, asr_sr: int = 16_000, sep_sr: int = 44_100, thumbnail_at: float = 0.1,
                 thumbnail_width: int = 640, preview: bool = True, preview_height: int | None = None,
                 preview_crf: int | None = None, preview_maxrate: str | None = None,
                 preview_preset: str | None = None, preview_audio_bitrate: str | None = None,
                 timeout_s: float | None = None) -> None:
        if asr_sr <= 0 or sep_sr <= 0 or thumbnail_width <= 0 or not 0.0 <= thumbnail_at <= 1.0:
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"ffmpeg_extract: asr_sr={asr_sr}, sep_sr={sep_sr}, "
                               f"thumbnail_at={thumbnail_at}, thumbnail_width={thumbnail_width}")
        self.asr_sr = int(asr_sr)
        self.sep_sr = int(sep_sr)
        self.thumbnail_at = float(thumbnail_at)    # tỉ lệ thời lượng (0,1 = khung ở 10 % độ dài)
        self.thumbnail_width = int(thumbnail_width)
        self.preview = bool(preview)
        self.preview_settings = PreviewSettings.from_params({
            "preview_height": preview_height, "preview_crf": preview_crf, "preview_maxrate": preview_maxrate,
            "preview_preset": preview_preset, "preview_audio_bitrate": preview_audio_bitrate})
        self.timeout_s = timeout_s
        self.capabilities = Capabilities(
            languages=frozenset({"en", "zh"}), sample_rate=self.sep_sr, vram_gb=0.0, needs_gpu=False,
            license="ffmpeg: LGPL hoặc GPL tuỳ bản build",
            notes="Không có model. audio/source_16k.wav (mono) cho asr, audio/source_44k.wav (stereo) cho "
                  "separate, audio/thumbnail.jpg và bản xem trước 480p khi có hình.")
        self._loaded = False

    def load(self) -> None:
        self._loaded = True     # không có model; ffmpeg được gọi theo từng lệnh

    def unload(self) -> None:
        self._loaded = False

    def extract(self, media: Path, out_dir: Path, progress: ProgressFn) -> ExtractResult:
        media, out_dir = Path(media), Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        info = probe_media(media, timeout=self.timeout_s or 60.0)
        if not info.has_audio:
            raise AdapterError("FFMPEG_FAILED", f"{media.name} không có luồng âm thanh",
                               reason="no_audio_stream", stderr_tail="")
        out16, out44 = out_dir / AUDIO_16K_NAME, out_dir / AUDIO_44K_NAME
        with_preview = info.has_video and self.preview
        # bản xem trước mã hoá lại hình nên tốn nhiều thời gian hơn lấy âm thanh: chia lại thang tiến độ
        audio_span, thumb_at = (0.4, 0.43) if with_preview else (0.88, 0.92)
        self._extract_audio(media, info, out16, out44, lambda f, m: progress(0.02 + audio_span * f, m))
        duration = info.duration if info.duration > 0 else (info.audio_duration or 0.0)
        if duration <= 0:   # ffprobe không đọc được thời lượng: lấy theo audio đã giải mã
            duration = audio_info(out44).duration
        thumb: Path | None = None
        if info.has_video:
            progress(thumb_at, "Đang lấy ảnh đại diện")
            thumb = self._thumbnail(media, info, duration, out_dir / THUMBNAIL_NAME)
        preview: Path | None = None
        if with_preview:
            progress(0.45, "Đang tạo bản xem trước nhẹ cho trình duyệt")
            preview = self._preview(media, out_dir / SOURCE_PREVIEW_NAME, duration,
                                    lambda f, m: progress(0.45 + 0.54 * f, m))
        else:
            (out_dir / SOURCE_PREVIEW_NAME).unlink(missing_ok=True)
        return ExtractResult(audio_16k=out16, audio_44k=out44, duration=float(duration),
                             has_video=info.has_video, thumbnail=thumb, preview=preview)

    def _preview(self, media: Path, out: Path, duration: float, progress: ProgressFn) -> Path | None:
        """Bản xem trước của video gốc (tiếng gốc); ffmpeg lỗi thì cảnh báo và trả None."""
        try:
            return render_preview(media, out, settings=self.preview_settings, total_s=duration or None,
                                  progress=progress, timeout=self.timeout_s)
        except AdapterError as e:
            log.warning("không tạo được bản xem trước của %s: %s", media.name, str(e)[:300])
            out.unlink(missing_ok=True)
            return None

    def _extract_audio(self, media: Path, info: MediaInfo, out16: Path, out44: Path,
                       progress: ProgressFn) -> None:
        """progress nhận tỉ lệ 0..1 của riêng bước này."""
        part16 = out16.with_name(out16.name + ".part")
        part44 = out44.with_name(out44.name + ".part")
        ref, length = audio_window(info)

        def chain(sr: int) -> str:
            # -copyts giữ mốc gốc: mẫu mồi của codec (mốc âm) bị cắt, luồng tiếng bắt đầu muộn hơn hình thì
            # được đệm lặng, nên giây t của WAV đúng là giây t của video.
            flt = f"aresample={sr}:async=1:first_pts={int(round(ref * sr))}"
            if length:
                flt += f",atrim=end_sample={int(round(length * sr))}"
            return flt

        args: list[str] = ["-copyts", "-i", str(media),
                           "-map", "0:a:0", "-vn", "-sn", "-dn", "-af", chain(self.asr_sr), "-ac", "1",
                           "-c:a", "pcm_s16le", "-f", "wav", str(part16),
                           "-map", "0:a:0", "-vn", "-sn", "-dn", "-af", chain(self.sep_sr), "-ac", "2",
                           "-c:a", "pcm_s16le", "-f", "wav", str(part44)]
        total = length or info.audio_duration or info.duration or None

        try:
            run_ffmpeg_progress(args, total_s=total, progress=progress,
                                message="Đã lấy âm thanh {done}/{total} giây", timeout=self.timeout_s)
            os.replace(part16, out16)
            os.replace(part44, out44)
        except BaseException:   # kể cả SystemExit khi runner huỷ bằng SIGTERM: không để lại .part
            part16.unlink(missing_ok=True)
            part44.unlink(missing_ok=True)
            raise

    def _thumbnail(self, media: Path, info: MediaInfo, duration: float, out: Path) -> Path:
        part = out.with_name(out.name + ".part")
        vf = f"scale='min({self.thumbnail_width},iw)':-2,format=yuvj420p"
        t = thumbnail_time(duration, info.video_duration, self.thumbnail_at)
        # khung ở t không giải mã được (luồng hình ngắn hơn luồng tiếng) thì lấy giây 0
        try:
            for seek in dict.fromkeys((t, 0.0)):
                part.unlink(missing_ok=True)
                try:
                    run_ffmpeg(["-ss", f"{seek:.3f}", "-i", str(media), "-map", "0:v:0", "-frames:v", "1",
                                "-vf", vf, "-c:v", "mjpeg", "-q:v", "3", "-f", "image2", "-update", "1",
                                str(part)], timeout=self.timeout_s)
                except AdapterError:
                    if seek == 0.0:
                        raise
                    log.warning("không lấy được khung hình ở giây %.2f, thử giây 0", seek)
                    continue
                if part.is_file() and part.stat().st_size > 0:
                    os.replace(part, out)
                    return out
        finally:   # lỗi, hết khung hay bị huỷ bằng SIGTERM: không để lại .part
            part.unlink(missing_ok=True)
        raise AdapterError("FFMPEG_FAILED",
                           f"không lấy được khung hình nào của {media.name} làm ảnh đại diện", stderr_tail="")


__all__ = ["SOURCE_PREVIEW_NAME", "FfmpegExtract", "audio_window", "thumbnail_time"]
