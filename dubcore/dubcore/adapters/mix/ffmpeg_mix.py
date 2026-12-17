"""Adapter ffmpeg_mix của khâu mix: đặt giọng Việt vào đúng mốc, trộn với nhạc nền, chuẩn hoá độ to và
ghép vào video (venv core, CPU, không có model).

Các bước của mix(inp, progress), file tạm nằm trong thư mục làm việc (mix/ của job, xem
dubcore.mix.render.RenderInput.work_dir):
1. Kế hoạch từng câu (dubcore.mix.plan): atempo = min(ngân sách / max(1, pre_speedup), max(1, độ dài /
   khe)), làm tròn xuống 4 chữ số; chỗ bắt đầu có tiếng đặt đúng mốc start của câu.
2. Mỗi câu (hoặc mảnh của câu nói theo cụm, docs/adr/1016) qua ffmpeg (theo lô): atrim bỏ lặng đầu (mảnh:
   cắt [trim_start, trim_end], fade 10 ms hai mép), volume theo gain_db (khớp mức giọng gốc, docs/adr/1015),
   filters của kế hoạch (khớp màu tiếng, docs/adr/1018), atempo (hoặc rubberband khi cấu hình và ffmpeg có),
   aresample 44,1 kHz mono float. Câu ngắn hơn khe được đọc chậm lại tới min_atempo (docs/adr/1008); câu
   vẫn ngắn hơn thì phần còn lại là lặng.
3. Các câu được xếp vào làn không chồng nhau (assign_lanes), ghi tuần tự từng làn dài đúng bằng timeline,
   rồi trộn chồng các làn bằng amix (normalize=0) thành mix/vi_voice.wav: hai câu nói cùng lúc được
   trộn chồng, không ép tuần tự. Câu giữ tiếng gốc (RenderInput.keep_spans, docs/adr/0997): đoạn stem
   giọng gốc (RenderInput.vocals) của từng khoảng được cắt bằng ffmpeg, fade vào/ra keep_original_fade_s
   (30 ms), chỉnh mức cho khớp giọng Việt (keep_original_match_level: chênh giữa mức giọng Việt và mức
   giọng gốc ở các câu đã lồng tiếng, đo có cổng -50 dBFS theo khối 50 ms, giới hạn
   ±keep_original_max_gain_db) rồi đặt cùng track giọng, nên tiếng hét, tiếng cười vẫn là giọng thật của
   diễn viên và nhạc nền được hạ như với câu lồng tiếng.
4. Hạ nhạc nền khi có giọng Việt bằng sidechaincompress với track giọng làm sidechain (mix/bgm_ducked.wav).
   ducking "none" giữ nguyên nhạc nền; "auto" (mặc định từ docs/adr/1015) cũng là sidechaincompress nhưng
   inp.ducking_db do khâu mix tính từ độ lọt giọng gốc trong nhạc nền (0 khi không lọt: giữ nguyên).
   Mức hạ đặt bằng tham số mix của filter (1 - 10^(ducking_db/20), có bù phần còn lại của bộ nén), mức
   sidechain chuẩn về -20 dBFS (level_sc) nên mức hạ gần đúng ducking_db dù giọng to hay nhỏ.
5. Cộng giọng (đặt giữa, hai kênh) với nhạc nền đã hạ bằng amix, chuẩn hoá hai lượt (đo bằng ebur128 rồi
   loudnorm áp tuyến tính) về loudnorm_i LUFS, true peak loudnorm_tp dBTP; out_audio là WAV 44,1 kHz stereo
   PCM16.
6. Có video: copy luồng hình, mã hoá tiếng AAC (audio_bitrate), +faststart. Luồng hình không đưa được vào
   MP4 nguyên trạng (ví dụ VP8 của webm) thì mã hoá lại bằng fallback_video_codec. Có phụ đề cần đốt vào
   hình (inp.subtitles) thì mã hoá lại với filter subtitles (libass).
7. Có video, preview=true (mặc định) và đầu vào là RenderInput có out_preview: ghi thêm bản xem trước nhẹ
   cho trình phát web (output/r{n}/preview.mp4) từ hình của dubbed.mp4 (kể cả phụ đề đã đốt) và out_audio:
   H.264 480p, CRF 28, trần 900 kbps, preset veryfast, AAC 96 kbps stereo, +faststart
   (dubcore.core.preview). Bản xem trước chỉ là tiện ích: ffmpeg lỗi khi tạo nó thì ghi cảnh báo và bỏ qua,
   dubbed.mp4 vẫn là kết quả.
8. Có video và RenderInput có out_subtitled cùng subtitled_srt: ghi thêm bản có phụ đề Việt trong hình
   (output/r{n}/dubbed_subtitled.mp4, docs/adr/1037) từ dubbed.mp4: mã hoá lại hình với filter subtitles
   (libass, subtitle_style), copy tiếng. Cũng là tiện ích: ffmpeg thiếu libass hay lỗi thì cảnh báo và bỏ qua.
Timeline dài đúng bằng luồng hình (không có hình thì bằng nhạc nền); câu tràn quá cuối bị cắt.
"""

from __future__ import annotations

import logging
import math
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Sequence

import numpy as np
import soundfile as sf

from dubcore.audio.fftools import run_ffmpeg_progress
from dubcore.audio.probe import probe_media
from dubcore.core.audio_utils import audio_info
from dubcore.core.ffmpeg import atempo_filter, has_filter, run_ffmpeg
from dubcore.core.interfaces import AdapterBase, AdapterError, Capabilities, MixInput, ProgressFn, Stage
from dubcore.core.preview import PreviewSettings, render_preview
from dubcore.core.registry import register
from dubcore.mix.loudness import EBUR128_FILTER, Loudness, loudnorm_filter, parse_ebur128_summary
from dubcore.mix.plan import PIECE_FADE_S, ClipPlan, assign_lanes, plan_clips

log = logging.getLogger(__name__)

DUCKING_MODES = ("sidechaincompress", "auto", "none")   # auto: mức hạ do khâu mix đo độ lọt (ADR 1015)
STRETCH_ENGINES = ("atempo", "rubberband")
SC_REF_DB = -20.0             # mức sidechain sau khi chuẩn (dBFS), để mức hạ không phụ thuộc độ to giọng
DUCK_RESIDUAL = 0.01          # phần còn lại của bộ nén (ratio 20, ngưỡng -60 dBFS) khi giọng ở -20 dBFS
LEVEL_SC_RANGE = (0.015625, 64.0)
FADE_IN_S = 0.005
BLOCK = 1 << 16
KEEP_LEVEL_SPANS = 200        # số câu lồng tiếng tối đa dùng để đo mức giọng gốc
GATE_POWER = 1e-5             # -50 dBFS: khối 50 ms nhỏ hơn coi là lặng khi đo mức
_FONT_SIZE_RE = re.compile(r"(?i)(\bFontSize\s*=\s*)(\d+(?:\.\d+)?)")


def scale_subtitle_style(style: str, width: int | None, height: int | None) -> str:
    """Thu nhỏ FontSize trong force_style cho video dọc (width < height): libass tính cỡ chữ theo
    height / 288 nên cùng một FontSize trên khung 9:16 sẽ to gấp nhiều lần so với bề ngang."""
    if not style or not width or not height or width <= 0 or height <= 0 or width >= height:
        return style
    factor = max(0.6, math.sqrt(width / height))

    def _shrink(m: re.Match[str]) -> str:
        scaled = max(6.0, round(float(m.group(2)) * factor, 1))
        text = f"{scaled:.1f}".rstrip("0").rstrip(".")
        return f"{m.group(1)}{text}"

    return _FONT_SIZE_RE.sub(_shrink, style)


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _gated_power(samples: np.ndarray, sr: int, block_s: float = 0.05) -> tuple[float, int]:
    """(tổng bình phương, số mẫu) của các khối 50 ms to hơn -50 dBFS."""
    block = max(1, int(sr * block_s))
    n = len(samples) // block
    if n == 0:
        return 0.0, 0
    blocks = np.square(samples[: n * block].astype(np.float64)).reshape(n, block)
    power = blocks.mean(axis=1)
    loud = power > GATE_POWER
    return float(blocks[loud].sum()), int(loud.sum()) * block


def duck_mix(ducking_db: float, residual: float = DUCK_RESIDUAL) -> float:
    """Tham số mix của sidechaincompress để nhạc nền giảm khoảng ducking_db khi có giọng."""
    gain = 10 ** (min(0.0, float(ducking_db)) / 20.0)
    return _clamp((1.0 - gain) / (1.0 - residual), 0.0, 1.0)


def _pan_mono(channels: int) -> str:
    if channels <= 1:
        return "pan=mono|c0=c0"
    return "pan=mono|c0=" + "+".join(f"{1.0 / channels:.6f}*c{k}" for k in range(channels))


def _pan_stereo(channels: int) -> str:
    if channels == 1:
        return "pan=stereo|c0=c0|c1=c0"
    if channels == 2:
        return "anull"
    return "pan=stereo|c0=c0|c1=c1"


def _replace(part: Path, final: Path) -> Path:
    final.parent.mkdir(parents=True, exist_ok=True)
    os.replace(part, final)
    return final


@register(Stage.MIX, "ffmpeg_mix", venv="core")
class FfmpegMix(AdapterBase):
    """Trộn giọng Việt với nhạc nền, chuẩn hoá -16 LUFS, ghép vào video bằng ffmpeg."""

    def __init__(self, ducking: str = "sidechaincompress", loudnorm_i: float = -16.0,
                 loudnorm_tp: float = -1.0, loudnorm_lra: float = 11.0, two_pass: bool = True,
                 audio_codec: str = "aac", audio_bitrate: str = "192k", video_codec: str = "copy",
                 stretch_engine: str = "atempo", sample_rate: int = 44_100,
                 duck_threshold: float = 0.001, duck_ratio: float = 20.0,
                 duck_attack_ms: float = 20.0, duck_release_ms: float = 250.0,
                 fallback_video_codec: str = "libx264", x264_preset: str = "veryfast", x264_crf: int = 20,
                 subtitle_style: str | None = None, top_db: float = 40.0, clip_batch: int = 24,
                 preview: bool = True, preview_height: int | None = None, preview_crf: int | None = None,
                 preview_maxrate: str | None = None, preview_preset: str | None = None,
                 preview_audio_bitrate: str | None = None, timeout_s: float | None = None,
                 keep_original_fade_s: float = 0.03, keep_original_match_level: bool = True,
                 keep_original_max_gain_db: float = 12.0, min_atempo: float = 1.0) -> None:
        if ducking not in DUCKING_MODES:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"ffmpeg_mix: ducking {ducking} không hỗ trợ "
                               f"({', '.join(DUCKING_MODES)})")
        if stretch_engine not in STRETCH_ENGINES:
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"ffmpeg_mix: stretch_engine {stretch_engine} không hỗ trợ")
        if not (-70.0 <= loudnorm_i <= -5.0 and -9.0 <= loudnorm_tp <= 0.0 and 1.0 <= loudnorm_lra <= 50.0
                and sample_rate > 0 and 1.0 <= duck_ratio <= 20.0 and 0.000976563 <= duck_threshold <= 1.0
                and 0.01 <= duck_attack_ms <= 2000 and 0.01 <= duck_release_ms <= 9000 and clip_batch >= 1
                and 0.5 <= min_atempo <= 1.0):
            raise AdapterError("INVALID_ADAPTER_PARAMS", "ffmpeg_mix: tham số ngoài khoảng cho phép")
        self.ducking = ducking
        self.min_atempo = float(min_atempo)       # câu ngắn hơn khe đọc chậm tới mức này (docs/adr/1008)
        self.loudnorm_i = float(loudnorm_i)
        self.loudnorm_tp = float(loudnorm_tp)
        self.loudnorm_lra = float(loudnorm_lra)
        self.two_pass = bool(two_pass)
        self.audio_codec = audio_codec
        self.audio_bitrate = str(audio_bitrate)
        self.video_codec = video_codec
        self.stretch_engine = stretch_engine
        self.sample_rate = int(sample_rate)
        self.duck_threshold = float(duck_threshold)
        self.duck_ratio = float(duck_ratio)
        self.duck_attack_ms = float(duck_attack_ms)
        self.duck_release_ms = float(duck_release_ms)
        self.fallback_video_codec = fallback_video_codec
        self.x264_preset = x264_preset
        self.x264_crf = int(x264_crf)
        self.subtitle_style = subtitle_style
        self.top_db = float(top_db)
        self.clip_batch = int(clip_batch)
        self.preview = bool(preview)
        self.preview_settings = PreviewSettings.from_params({
            "preview_height": preview_height, "preview_crf": preview_crf, "preview_maxrate": preview_maxrate,
            "preview_preset": preview_preset, "preview_audio_bitrate": preview_audio_bitrate})
        self.timeout_s = timeout_s
        self.keep_original_fade_s = max(0.0, float(keep_original_fade_s))
        self.keep_original_match_level = bool(keep_original_match_level)
        self.keep_original_max_gain_db = max(0.0, float(keep_original_max_gain_db))
        self.capabilities = Capabilities(
            languages=frozenset({"vi"}), sample_rate=self.sample_rate, vram_gb=0.0, needs_gpu=False,
            license="ffmpeg: LGPL hoặc GPL tuỳ bản build",
            notes="adelay/atempo theo từng câu, amix trộn chồng, sidechaincompress hạ nhạc nền, loudnorm "
                  "hai lượt, copy luồng hình; bản xem trước 480p cho trình phát web.")
        self._loaded = False
        self._engine = stretch_engine

    def load(self) -> None:
        if self.stretch_engine == "rubberband" and not has_filter("rubberband"):
            log.warning("ffmpeg không có filter rubberband, dùng atempo")
            self._engine = "atempo"
        self._loaded = True

    def unload(self) -> None:
        self._loaded = False

    # ---- mix ----

    def mix(self, inp: MixInput, progress: ProgressFn) -> Path:
        if not self._loaded:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        if not Path(inp.background).is_file():
            raise AdapterError("FFMPEG_FAILED", f"không có nhạc nền {inp.background}", stderr_tail="")
        out_audio = Path(inp.out_audio)
        out_audio.parent.mkdir(parents=True, exist_ok=True)
        given = getattr(inp, "work_dir", None)
        # MixInput thường (notebook, test): thư mục tạm riêng cạnh out_audio, xoá khi xong
        work = Path(given) if given else Path(tempfile.mkdtemp(prefix=".mix-", dir=out_audio.parent))
        work.mkdir(parents=True, exist_ok=True)
        try:
            return self._mix(inp, work, out_audio, progress)
        finally:
            if not given:
                shutil.rmtree(work, ignore_errors=True)

    def _mix(self, inp: MixInput, work: Path, out_audio: Path, progress: ProgressFn) -> Path:
        sr = self.sample_rate
        total_s = float(getattr(inp, "duration", None) or self.timeline_duration(inp))
        frames = max(1, int(round(total_s * sr)))
        plan: Sequence[ClipPlan] | None = getattr(inp, "plan", None)
        if plan is None:
            plan = plan_clips(inp.clips, inp.max_total_speedup, None, self.top_db, self.min_atempo)
        progress(0.02, "Đang đặt giọng Việt vào đúng mốc")
        rendered = self._render_clips(plan, work / "clips", lambda f, m: progress(0.02 + 0.3 * f, m))
        kept = self._render_keep(inp, plan, rendered, work / "keep")
        voice = work / "vi_voice.wav"
        active_db = self._build_voice(rendered, frames, work, voice, kept)
        progress(0.45, "Đang hạ nhạc nền khi có lời")
        ducked = work / "bgm_ducked.wav"
        self._duck(Path(inp.background), voice, ducked, frames, inp.ducking_db, active_db,
                   lambda f, m: progress(0.45 + 0.15 * f, m))
        progress(0.6, "Đang chỉnh độ to")
        self._normalize(voice, ducked, out_audio, frames / sr, float(inp.loudnorm_i),
                        lambda f, m: progress(0.6 + 0.25 * f, m))
        if inp.video is not None and inp.out_video is not None:
            out_preview = getattr(inp, "out_preview", None) if self.preview else None
            out_subtitled = getattr(inp, "out_subtitled", None)
            subtitled_srt = getattr(inp, "subtitled_srt", None)
            if out_subtitled is None or subtitled_srt is None:
                out_subtitled = subtitled_srt = None
            # Bản có phụ đề mã hoá lại cả hình nên chiếm phần lớn thời gian còn lại.
            end = 0.9 if out_subtitled is not None else 1.0
            mux_span = (end - 0.85) * (0.47 if out_preview is not None else 1.0)
            progress(0.85, "Đang ghép giọng Việt vào video")
            self._mux(Path(inp.video), out_audio, Path(inp.out_video), inp.subtitles, total_s,
                      lambda f, m: progress(0.85 + mux_span * f, m))
            if out_preview is not None:
                start = 0.85 + mux_span
                progress(start, "Đang tạo bản xem trước nhẹ cho trình duyệt")
                self._preview(Path(inp.out_video), out_audio, Path(out_preview), total_s,
                              lambda f, m: progress(start + (end - start) * f, m))
            if out_subtitled is not None and subtitled_srt is not None:
                progress(end, "Đang ghép phụ đề tiếng Việt vào bản tải về")
                self._subtitled(Path(inp.out_video), Path(subtitled_srt), Path(out_subtitled), total_s,
                                lambda f, m: progress(end + (1.0 - end) * f, m))
            progress(1.0, "Đã ghép xong video lồng tiếng")
            return Path(inp.out_video)
        progress(1.0, "Đã trộn xong âm thanh lồng tiếng")
        return out_audio

    def timeline_duration(self, inp: MixInput) -> float:
        """Độ dài timeline: luồng hình của video (không có thì cả file), không có video thì nhạc nền."""
        if inp.video is not None:
            info = probe_media(inp.video)
            if info.has_video and (info.video_duration or info.duration):
                return float(info.video_duration or info.duration)
        return audio_info(inp.background).duration

    # ---- bước 2: xử lý từng câu ----

    def _tempo_filter(self, tempo: float) -> str | None:
        if abs(tempo - 1.0) <= 0.00005:
            return None
        if self._engine == "rubberband":
            return f"rubberband=tempo={tempo:.4f}"
        return atempo_filter(tempo)

    def _render_clips(self, plan: Sequence[ClipPlan], clips_dir: Path,
                      progress: ProgressFn) -> list[tuple[ClipPlan, Path]]:
        if clips_dir.exists():
            shutil.rmtree(clips_dir)
        clips_dir.mkdir(parents=True)
        todo = [p for p in plan if not p.silent]
        for p in plan:
            if p.silent:
                log.warning("câu thứ %d (%s) không có tiếng, bỏ qua", p.index, p.wav_path.name)
        out: list[tuple[ClipPlan, Path]] = []
        for b in range(0, len(todo), self.clip_batch):
            batch = todo[b:b + self.clip_batch]
            args: list[str] = []
            chains: list[str] = []
            outputs: list[str] = []
            for k, p in enumerate(batch):
                args += ["-i", str(p.wav_path)]
                trim = f"atrim=start={p.trim_start:.6f}"
                if p.trim_end is not None:
                    trim += f":end={p.trim_end:.6f}"
                parts = [_pan_mono(audio_info(p.wav_path).channels), trim, "asetpts=PTS-STARTPTS"]
                if p.is_piece and p.trim_end is not None:
                    # mảnh cắt giữa file (docs/adr/1016): fade ngắn ở hai mép cắt để không nghe tiếng tách
                    length = max(0.0, p.trim_end - p.trim_start)
                    fade = min(PIECE_FADE_S, length / 2)
                    parts += [f"afade=t=in:st=0:d={fade:.4f}",
                              f"afade=t=out:st={max(0.0, length - fade):.6f}:d={fade:.4f}"]
                elif p.trim_start > 0:
                    parts.append(f"afade=t=in:st=0:d={FADE_IN_S}")
                if abs(p.gain_db) > 0.01:
                    parts.append(f"volume={p.gain_db:.2f}dB")   # khớp mức theo giọng gốc (docs/adr/1015)
                parts += list(p.filters)                        # khớp màu tiếng (docs/adr/1018)
                tempo = self._tempo_filter(p.atempo)
                if tempo:
                    parts.append(tempo)
                parts += [f"aresample={self.sample_rate}", "aformat=sample_fmts=flt:channel_layouts=mono"]
                chains.append(f"[{k}:a]" + ",".join(parts) + f"[o{k}]")
                part = clips_dir / f"{p.index}.wav.part"
                outputs += ["-map", f"[o{k}]", "-c:a", "pcm_f32le", "-f", "wav", str(part)]
                out.append((p, clips_dir / f"{p.index}.wav"))
            try:
                run_ffmpeg([*args, "-filter_complex", ";".join(chains), *outputs], timeout=self.timeout_s)
                for p in batch:
                    os.replace(clips_dir / f"{p.index}.wav.part", clips_dir / f"{p.index}.wav")
            except BaseException:   # kể cả SystemExit khi runner huỷ bằng SIGTERM: không để lại .part
                for p in batch:
                    (clips_dir / f"{p.index}.wav.part").unlink(missing_ok=True)
                raise
            done = min(len(todo), b + len(batch))
            progress(done / max(1, len(todo)), f"Đã đặt {done}/{len(todo)} câu")
        return out

    # ---- bước 3b: giữ tiếng gốc ở câu không lời ----

    def _render_keep(self, inp: MixInput, plan: Sequence[ClipPlan], rendered: Sequence[tuple[ClipPlan, Path]],
                     keep_dir: Path) -> list[tuple[float, Path]]:
        """Cắt stem giọng gốc theo keep_spans (fade hai đầu, chỉnh mức); trả [(giây trên timeline, file)]."""
        raw = getattr(inp, "keep_spans", None) or []
        spans = [(float(a), float(b)) for a, b in raw if float(b) > float(a)]
        vocals = getattr(inp, "vocals", None)
        if not spans or vocals is None or not Path(vocals).is_file():
            return []
        vocals = Path(vocals)
        gain = self._keep_gain(vocals, plan, rendered) if self.keep_original_match_level else 0.0
        log.info("giữ tiếng gốc ở %d khoảng (%.1f giây), chỉnh mức %+.1f dB", len(spans),
                 sum(b - a for a, b in spans), gain)
        if keep_dir.exists():
            shutil.rmtree(keep_dir)
        keep_dir.mkdir(parents=True)
        channels = audio_info(vocals).channels
        out: list[tuple[float, Path]] = []
        for b0 in range(0, len(spans), self.clip_batch):
            batch = list(enumerate(spans[b0:b0 + self.clip_batch], start=b0))
            args: list[str] = []
            chains: list[str] = []
            outputs: list[str] = []
            for k, (n, (a, b)) in enumerate(batch):
                dur = b - a
                fade = min(self.keep_original_fade_s, dur / 2)
                args += ["-ss", f"{a:.3f}", "-t", f"{dur:.3f}", "-i", str(vocals)]
                parts = [_pan_mono(channels), "asetpts=PTS-STARTPTS", f"aresample={self.sample_rate}",
                         "aformat=sample_fmts=flt:channel_layouts=mono"]
                if fade > 0:
                    parts += [f"afade=t=in:st=0:d={fade:.4f}",
                              f"afade=t=out:st={max(0.0, dur - fade):.4f}:d={fade:.4f}"]
                if abs(gain) > 0.01:
                    parts.append(f"volume={gain:.2f}dB")
                chains.append(f"[{k}:a]" + ",".join(parts) + f"[k{k}]")
                part = keep_dir / f"{n}.wav.part"
                outputs += ["-map", f"[k{k}]", "-c:a", "pcm_f32le", "-f", "wav", str(part)]
            try:
                run_ffmpeg([*args, "-filter_complex", ";".join(chains), *outputs], timeout=self.timeout_s)
                for n, _span in batch:
                    os.replace(keep_dir / f"{n}.wav.part", keep_dir / f"{n}.wav")
            except BaseException:
                for n, _span in batch:
                    (keep_dir / f"{n}.wav.part").unlink(missing_ok=True)
                raise
            out += [(a, keep_dir / f"{n}.wav") for n, (a, _b) in batch]
        return out

    def _keep_gain(self, vocals: Path, plan: Sequence[ClipPlan],
                   rendered: Sequence[tuple[ClipPlan, Path]]) -> float:
        """Độ chênh (dB) để giọng gốc giữ lại có mức tương ứng giọng Việt: mức giọng Việt (các clip đã
        đặt) trừ mức stem giọng gốc trong khe của các câu đã lồng tiếng; thiếu số đo thì 0."""
        vi_sum, vi_n = 0.0, 0
        for _p, path in rendered:
            data, sr = sf.read(str(path), dtype="float32", always_2d=False)
            s_, n_ = _gated_power(np.asarray(data, dtype=np.float32).reshape(-1), int(sr))
            vi_sum, vi_n = vi_sum + s_, vi_n + n_
        dubbed = [p for p in plan if not p.silent]
        if len(dubbed) > KEEP_LEVEL_SPANS:
            step = len(dubbed) / KEEP_LEVEL_SPANS
            dubbed = [dubbed[int(i * step)] for i in range(KEEP_LEVEL_SPANS)]
        info = sf.info(str(vocals))
        src_sum, src_n = 0.0, 0
        for p in dubbed:
            start = int(round(p.start * info.samplerate))
            length = int(round(p.target * info.samplerate))
            if start >= info.frames or length <= 0:
                continue
            data, _sr = sf.read(str(vocals), start=start, frames=length, dtype="float32", always_2d=True)
            s_, n_ = _gated_power(np.mean(data, axis=1), int(info.samplerate))
            src_sum, src_n = src_sum + s_, src_n + n_
        if vi_n == 0 or src_n == 0 or vi_sum <= 0 or src_sum <= 0:
            return 0.0
        diff = 10.0 * math.log10((vi_sum / vi_n) / (src_sum / src_n))
        cap = self.keep_original_max_gain_db
        return _clamp(diff, -cap, cap)

    # ---- bước 3: làn và track giọng ----

    def _build_voice(self, rendered: Sequence[tuple[ClipPlan, Path]], frames: int, work: Path,
                     voice: Path, kept: Sequence[tuple[float, Path]] = ()) -> float | None:
        """Ghi mix/vi_voice.wav (mono float, đúng `frames` mẫu) gồm giọng Việt và đoạn giọng gốc giữ lại
        (kept: (giây trên timeline, file)); trả mức trung bình của giọng (dBFS)."""
        sr = self.sample_rate
        items: list[tuple[int, int, Path]] = []
        for p, path in rendered:
            pos = int(round(p.offset * sr))
            length = min(int(sf.info(str(path)).frames), frames - pos)
            if pos >= frames or length <= 0:
                log.warning("câu thứ %d bắt đầu sau cuối video (%.2f giây), bỏ qua", p.index, p.start)
                continue
            items.append((pos, length, path))
        for at, path in kept:
            pos = int(round(float(at) * sr))
            length = min(int(sf.info(str(path)).frames), frames - pos)
            if pos < frames and length > 0:
                items.append((pos, length, path))
        lanes = assign_lanes([(pos, pos + length) for pos, length, _ in items])
        n_lanes = max(lanes, default=-1) + 1
        sumsq, count = 0.0, 0
        lane_paths = [work / f"lane{k}.wav" for k in range(n_lanes)]
        for k, lane_path in enumerate(lane_paths):
            mine = sorted((it for it, lane in zip(items, lanes) if lane == k), key=lambda it: it[0])
            s, c = self._write_lane(lane_path, mine, frames)
            sumsq += s
            count += c
        part = voice.with_name(voice.name + ".part")
        try:
            if n_lanes == 0:
                self._write_lane(part, [], frames)
            elif n_lanes == 1:
                os.replace(lane_paths[0], part)
            else:
                ins: list[str] = []
                for lp in lane_paths:
                    ins += ["-i", str(lp)]
                run_ffmpeg([*ins, "-filter_complex",
                            f"amix=inputs={n_lanes}:duration=longest:dropout_transition=0:normalize=0",
                            "-c:a", "pcm_f32le", "-f", "wav", str(part)], timeout=self.timeout_s)
            _replace(part, voice)
        finally:
            part.unlink(missing_ok=True)
            for lp in lane_paths:
                lp.unlink(missing_ok=True)
            shutil.rmtree(work / "clips", ignore_errors=True)
            shutil.rmtree(work / "keep", ignore_errors=True)
        if count == 0 or sumsq <= 0:
            return None
        return 10.0 * math.log10(sumsq / count)

    def _write_lane(self, path: Path, items: Sequence[tuple[int, int, Path]],
                    frames: int) -> tuple[float, int]:
        """Ghi một làn: lặng, câu, lặng, câu... dài đúng frames mẫu.

        Trả (tổng bình phương, số mẫu) của các câu để tính mức trung bình của giọng."""
        sumsq, count, cursor = 0.0, 0, 0
        zeros = np.zeros(BLOCK, dtype=np.float32)
        with sf.SoundFile(str(path), "w", samplerate=self.sample_rate, channels=1, subtype="FLOAT",
                          format="WAV") as out:
            def pad(n: int) -> None:
                while n > 0:
                    m = min(n, BLOCK)
                    out.write(zeros[:m])
                    n -= m

            for pos, length, clip in items:
                if pos > cursor:
                    pad(pos - cursor)
                    cursor = pos
                data, _ = sf.read(str(clip), frames=length, dtype="float32", always_2d=False)
                data = np.asarray(data, dtype=np.float32).reshape(-1)[:length]
                out.write(data)
                cursor += len(data)
                sumsq += float(np.sum(np.square(data, dtype=np.float64)))
                count += len(data)
            if cursor < frames:
                pad(frames - cursor)
        return sumsq, count

    # ---- bước 4: hạ nhạc nền ----

    def _duck(self, bgm: Path, voice: Path, out: Path, frames: int, ducking_db: float,
              active_db: float | None, progress: ProgressFn) -> None:
        sr = self.sample_rate
        bg = (f"[0:a]{_pan_stereo(audio_info(bgm).channels)},aresample={sr},"
              f"aformat=sample_fmts=flt:channel_layouts=stereo,apad=whole_len={frames},atrim=end_sample={frames}")
        part = out.with_name(out.name + ".part")
        if self.ducking == "none" or ducking_db >= -0.01 or active_db is None:
            args = ["-i", str(bgm), "-filter_complex", bg + "[out]", "-map", "[out]"]
        else:
            level_sc = _clamp(10 ** ((SC_REF_DB - active_db) / 20.0), *LEVEL_SC_RANGE)
            sc = (f"sidechaincompress=threshold={self.duck_threshold:g}:ratio={self.duck_ratio:g}"
                  f":attack={self.duck_attack_ms:g}:release={self.duck_release_ms:g}:knee=1"
                  f":level_sc={level_sc:.5f}:mix={duck_mix(ducking_db):.4f}")
            args = ["-i", str(bgm), "-i", str(voice), "-filter_complex",
                    f"{bg}[bg];[1:a]aformat=sample_fmts=flt[sc];[bg][sc]{sc}[out]", "-map", "[out]"]
        try:
            run_ffmpeg_progress([*args, "-c:a", "pcm_s16le", "-f", "wav", str(part)], total_s=frames / sr,
                                progress=progress, message="Đã hạ nhạc nền {done}/{total} giây",
                                timeout=self.timeout_s)
            _replace(part, out)
        finally:
            part.unlink(missing_ok=True)

    # ---- bước 5: trộn và chuẩn hoá độ to ----

    def _normalize(self, voice: Path, ducked: Path, out_audio: Path, total_s: float, target_i: float,
                   progress: ProgressFn) -> None:
        """Cộng giọng (giữa hai kênh) với nhạc nền đã hạ bằng amix rồi chuẩn hoá loudnorm hai lượt; không ghi
        bản trộn trung gian (mỗi lượt dựng lại đồ thị trộn, rẻ hơn ghi một file float stereo)."""
        sr = self.sample_rate
        inputs = ["-i", str(voice), "-i", str(ducked)]
        graph = ("[0:a]pan=stereo|c0=c0|c1=c0[v];"
                 "[v][1:a]amix=inputs=2:duration=longest:dropout_transition=0:normalize=0")
        measured: Loudness | None = None
        if self.two_pass:
            stderr = run_ffmpeg_progress(
                [*inputs, "-filter_complex", f"{graph},{EBUR128_FILTER}[out]", "-map", "[out]",
                 "-f", "null", "-"],
                total_s=total_s, progress=lambda f, m: progress(0.5 * f, m),
                message="Đã đo độ to {done}/{total} giây", timeout=self.timeout_s, loglevel="info")
            measured = parse_ebur128_summary(stderr)
        if measured is not None and not measured.measurable:
            log.warning("bản trộn gần như lặng (%.1f LUFS), không chuẩn hoá độ to", measured.integrated)
            flt = f"aresample={sr}"
        else:
            flt = loudnorm_filter(target_i, self.loudnorm_tp, self.loudnorm_lra, measured)
            flt += f",aresample={sr}"
        part = out_audio.with_name(out_audio.name + ".part")
        try:
            run_ffmpeg_progress([*inputs, "-filter_complex", f"{graph},{flt}[out]", "-map", "[out]",
                                 "-ar", str(sr), "-ac", "2", "-c:a", "pcm_s16le", "-f", "wav", str(part)],
                                total_s=total_s, progress=lambda f, m: progress(0.5 + 0.5 * f, m),
                                message="Đã chỉnh độ to {done}/{total} giây", timeout=self.timeout_s)
            _replace(part, out_audio)
        finally:
            part.unlink(missing_ok=True)

    # ---- bước 6: ghép vào video ----

    def _encode_args(self, codec: str) -> list[str]:
        if codec in ("libx264", "h264"):
            return ["-c:v", "libx264", "-preset", self.x264_preset, "-crf", str(self.x264_crf),
                    "-pix_fmt", "yuv420p"]
        return ["-c:v", codec]

    def _mux(self, video: Path, audio: Path, out_video: Path, subtitles: Path | None, total_s: float,
             progress: ProgressFn) -> None:
        part = out_video.with_name(out_video.name + ".part")
        out_video.parent.mkdir(parents=True, exist_ok=True)
        tail = ["-c:a", self.audio_codec, "-b:a", self.audio_bitrate, "-movflags", "+faststart", "-f", "mp4",
                str(part)]
        base = ["-i", str(video), "-i", str(audio), "-map", "0:v:0", "-map", "1:a:0"]
        msg = "Đã ghép {done}/{total} giây video"
        try:
            if subtitles is not None:
                if not has_filter("subtitles"):
                    raise AdapterError("FFMPEG_FAILED",
                                       "ffmpeg không có filter subtitles (cần build với libass)",
                                       stderr_tail="")
                vf = self._subtitle_filter(subtitles, video)
                codec = self.video_codec if self.video_codec != "copy" else self.fallback_video_codec
                run_ffmpeg_progress([*base, "-vf", vf, *self._encode_args(codec), *tail], total_s=total_s,
                                    progress=progress, message=msg, timeout=self.timeout_s,
                                    cwd=Path(subtitles).parent)
            elif self.video_codec == "copy":
                try:
                    run_ffmpeg_progress([*base, "-c:v", "copy", *tail], total_s=total_s, progress=progress,
                                        message=msg, timeout=self.timeout_s)
                except AdapterError as e:
                    log.warning("không copy được luồng hình vào MP4 (%s), mã hoá lại bằng %s",
                                str(e)[:200], self.fallback_video_codec)
                    part.unlink(missing_ok=True)
                    run_ffmpeg_progress([*base, *self._encode_args(self.fallback_video_codec), *tail],
                                        total_s=total_s, progress=progress, message=msg,
                                        timeout=self.timeout_s)
            else:
                run_ffmpeg_progress([*base, *self._encode_args(self.video_codec), *tail], total_s=total_s,
                                    progress=progress, message=msg, timeout=self.timeout_s)
            _replace(part, out_video)
        finally:
            part.unlink(missing_ok=True)

    def _subtitle_filter(self, subtitles: Path, video: Path | None = None) -> str:
        vf = f"subtitles=filename={Path(subtitles).name}:charenc=UTF-8"
        if self.subtitle_style:
            style = self.subtitle_style.replace("'", "")
            if video is not None:
                try:
                    info = probe_media(video)
                    style = scale_subtitle_style(style, info.width, info.height)
                except AdapterError:
                    pass
            vf += ":force_style='" + style + "'"
        return vf

    # ---- bước 8: bản có phụ đề Việt trong hình ----

    def _subtitled(self, video: Path, subtitles: Path, out: Path, total_s: float,
                   progress: ProgressFn) -> Path | None:
        """dubbed.mp4 + phụ đề SRT -> bản có phụ đề trong hình (tiếng copy); lỗi thì cảnh báo và trả None."""
        if not has_filter("subtitles"):
            log.warning("ffmpeg không có filter subtitles (cần libass): bỏ qua bản có phụ đề")
            return None
        part = out.with_name(out.name + ".part")
        codec = self.video_codec if self.video_codec != "copy" else self.fallback_video_codec
        try:
            run_ffmpeg_progress(["-i", str(video), "-map", "0:v:0", "-map", "0:a:0?",
                                 "-vf", self._subtitle_filter(subtitles, video), *self._encode_args(codec),
                                 "-c:a", "copy", "-movflags", "+faststart", "-f", "mp4", str(part)],
                                total_s=total_s, progress=progress,
                                message="Đã ghép phụ đề {done}/{total} giây",
                                timeout=self.timeout_s, cwd=Path(subtitles).parent)
            _replace(part, out)
            return out
        except AdapterError as e:
            log.warning("không ghép được phụ đề vào %s: %s", video.name, str(e)[:300])
            out.unlink(missing_ok=True)
            return None
        finally:
            part.unlink(missing_ok=True)

    # ---- bước 7: bản xem trước cho trình phát web ----

    def _preview(self, video: Path, audio: Path, out: Path, total_s: float,
                 progress: ProgressFn) -> Path | None:
        """Hình của dubbed.mp4 + out_audio -> bản xem trước 480p; ffmpeg lỗi thì cảnh báo và trả None."""
        try:
            return render_preview(video, out, audio=audio, settings=self.preview_settings, total_s=total_s,
                                  progress=progress, timeout=self.timeout_s)
        except AdapterError as e:
            log.warning("không tạo được bản xem trước của %s: %s", video.name, str(e)[:300])
            out.unlink(missing_ok=True)
            return None


__all__ = ["DUCK_RESIDUAL", "FfmpegMix", "SC_REF_DB", "duck_mix", "scale_subtitle_style"]
