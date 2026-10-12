"""Adapter separate.demucs: tách audio/source_44k.wav thành giọng nói (vocals) và nhạc nền cùng mọi âm thanh
còn lại (bgm) bằng Demucs 4 (htdemucs_ft, hạ bậc OOM dùng htdemucs). Chạy trong venv "demucs".

API đọc ngày 11/10/2026 trong wheel demucs 4.1.0 của venv demucs (docs/adr/0700):
  demucs.pretrained.get_model(name, repo=Path) -> HTDemucs | BagOfModels; repo là thư mục cục bộ có
      <name>.yaml (bag) và các file <sig>.th, không tải gì từ mạng (LocalRepo).
  demucs.apply.apply_model(model, mix[1, C, T], shifts, split=True, overlap, device, segment, callback,
      callback_arg, progress) -> [1, S, C, T]. Bag di chuyển từng model con sang device rồi trả về chỗ cũ.
      callback nhận callback_arg cộng {model_idx_in_bag, shift_idx, segment_offset, state, models};
      audio_length chỉ có khi người gọi tự đặt trong callback_arg (như Separator), nên adapter tự truyền.
  demucs.api.Separator.separate_tensor chuẩn hoá (wav - mean) / std theo kênh trung bình rồi nhân ngược
      lại; demucs.separate.main với --two-stems=STEM ghi STEM và no_STEM = tổng các stem còn lại
      (--other-method add, mặc định của CLI) hoặc gốc - STEM (minus, mặc định của adapter: vocals + bgm
      dựng lại đúng bản gốc, docs/adr/0700). Adapter làm đúng các bước đó nhưng theo khối
      dài BLOCK_S giây (nối chồng có trộn chéo) để phim dài không phải giữ cả bốn stem trong RAM.
  HTDemucs chỉ nhận segment tối đa bằng segment lúc huấn luyện (7,8 s): segment lớn hơn báo
      INVALID_ADAPTER_PARAMS. shifts > 0 dịch ngẫu nhiên bằng random.randint: adapter đặt seed cố định
      để kết quả tái lập được.
"""

from __future__ import annotations

import logging
import math
import os
import random
from pathlib import Path
from typing import Any, Callable

import numpy as np
import soundfile as sf

from dubcore.core.interfaces import (
    AdapterBase,
    AdapterError,
    Capabilities,
    ProgressFn,
    SeparationResult,
    Stage,
    StageError,
    free_cuda,
)
from dubcore.core.registry import register

log = logging.getLogger(__name__)

MODELS = ("htdemucs_ft", "htdemucs")      # hai model có trong data/models/demucs (models.lock.yaml)
OTHER_METHODS = ("add", "minus")          # cách lấy phần nền, giống --other-method của demucs.separate
BLOCK_S = 120.0                           # độ dài một khối xử lý (giây audio)
CONTEXT_S = 4.0                           # ngữ cảnh thêm mỗi bên khối, bỏ đi sau khi tách
XFADE_S = 1.0                             # trộn chéo tuyến tính ở chỗ nối hai khối
SHIFT_SEED = 1234                         # seed cho dịch ngẫu nhiên (shifts > 0)


def block_plan(frames: int, sr: int, block_s: float = BLOCK_S, context_s: float = CONTEXT_S,
               xfade_s: float = XFADE_S) -> list[tuple[int, int, int, int]]:
    """Chia [0, frames) thành các khối: (đầu đọc, cuối đọc, đầu giữ, cuối giữ) tính theo mẫu.

    Phần giữ của hai khối kề nhau chồng nhau đúng xfade mẫu quanh ranh giới (để trộn chéo); phần đọc
    rộng hơn phần giữ context mẫu mỗi bên (cắt sát mép khối thì Demucs thiếu ngữ cảnh)."""
    if frames <= 0:
        return []
    block = max(1, int(round(block_s * sr)))
    ctx = max(0, int(round(context_s * sr)))
    half = max(0, int(round(xfade_s * sr / 2)))
    plan: list[tuple[int, int, int, int]] = []
    starts = list(range(0, frames, block))
    if len(starts) > 1 and frames - starts[-1] < max(2 * half, sr):
        starts.pop()                       # khối cuối quá ngắn: gộp vào khối trước
    for k, s in enumerate(starts):
        e = starts[k + 1] if k + 1 < len(starts) else frames
        keep_a = s if k == 0 else s - half
        keep_b = e if k + 1 == len(starts) else min(frames, e + half)
        plan.append((max(0, keep_a - ctx), min(frames, keep_b + ctx), keep_a, keep_b))
    return plan


def fade_weights(keep_a: int, keep_b: int, frames: int, half: int) -> np.ndarray:
    """Trọng số của phần giữ một khối: dốc tuyến tính 0→1 ở mép trái và 1→0 ở mép phải (trừ mép đầu và
    cuối file), để tổng trọng số của hai khối kề nhau trong vùng chồng luôn bằng 1."""
    n = keep_b - keep_a
    w = np.ones(n, dtype=np.float32)
    if half > 0 and keep_a > 0:
        ramp = (np.arange(min(2 * half, n), dtype=np.float32) + 0.5) / (2 * half)
        w[:len(ramp)] = ramp
    if half > 0 and keep_b < frames:
        ramp = (np.arange(min(2 * half, n), dtype=np.float32) + 0.5) / (2 * half)
        w[n - len(ramp):] = np.minimum(w[n - len(ramp):], ramp[::-1])
    return w


def pass_fraction(event: dict[str, Any], shifts: int, segment_frames: int) -> float | None:
    """Tỉ lệ đã xong (0..1) của một lần apply_model trên một khối, từ dict callback của Demucs; None nếu
    không phải sự kiện "end" của một đoạn.

    Một khối được chạy (số model trong bag) × max(1, shifts) lượt; mỗi lượt quét các đoạn theo
    segment_offset tăng dần trên audio_length mẫu."""
    if event.get("state") != "end":
        return None
    shifts = max(1, int(shifts))
    passes = max(1, int(event.get("models") or 1)) * shifts
    length = max(1, int(event.get("audio_length") or 1))
    done = int(event.get("model_idx_in_bag") or 0) * shifts + int(event.get("shift_idx") or 0)
    seg = min(1.0, (int(event.get("segment_offset") or 0) + max(1, segment_frames)) / length)
    return min(1.0, (done + seg) / passes)


def _param_problems(model: Any, two_stems: Any, segment: Any, shifts: Any, overlap: Any, device: Any,
                    other_method: Any, cpu_threads: Any) -> list[str]:
    """Kiểm tham số từ YAML; trả danh sách lỗi (rỗng là hợp lệ)."""
    out: list[str] = []
    if model not in MODELS:
        out.append(f"model {model!r} không có, chỉ nhận {MODELS}")
    if two_stems != "vocals":
        out.append(f"two_stems phải là 'vocals' (khâu cần giọng nói), nhận {two_stems!r}")
    if segment is not None and not (isinstance(segment, (int, float)) and not isinstance(segment, bool)
                                    and 1.0 <= float(segment) <= 7.8):
        out.append(f"segment phải trong [1; 7,8] giây (HTDemucs tối đa 7,8 s), nhận {segment!r}")
    if not isinstance(shifts, int) or isinstance(shifts, bool) or not 0 <= shifts <= 10:
        out.append(f"shifts phải là số nguyên 0..10, nhận {shifts!r}")
    if not isinstance(overlap, (int, float)) or isinstance(overlap, bool) or not 0.0 <= float(overlap) < 1.0:
        out.append(f"overlap phải trong [0; 1), nhận {overlap!r}")
    if not isinstance(device, str) or not (device == "cpu" or device.startswith("cuda")):
        out.append(f"device phải là cpu hoặc cuda[:n], nhận {device!r}")
    if other_method not in OTHER_METHODS:
        out.append(f"other_method phải là một trong {OTHER_METHODS}, nhận {other_method!r}")
    if cpu_threads is not None and (not isinstance(cpu_threads, int) or isinstance(cpu_threads, bool)
                                    or cpu_threads < 1):
        out.append(f"cpu_threads phải là số nguyên >= 1 hoặc bỏ trống, nhận {cpu_threads!r}")
    return out


@register(Stage.SEPARATE, "demucs", venv="demucs")
class DemucsSeparator(AdapterBase):
    """Demucs 4, chế độ hai stem: vocals và phần còn lại (bgm)."""

    def __init__(self, model: str = "htdemucs_ft", repo: str = "/data/models/demucs",
                 two_stems: str = "vocals", segment: float | None = 7, shifts: int = 1,
                 overlap: float = 0.25, device: str = "cuda", other_method: str = "minus",
                 cpu_threads: int | None = None) -> None:
        problems = _param_problems(model, two_stems, segment, shifts, overlap, device, other_method,
                                   cpu_threads)
        if problems:
            raise AdapterError("INVALID_ADAPTER_PARAMS", "demucs: " + "; ".join(problems))
        self.model = model
        self.repo = str(repo)
        self.two_stems = two_stems
        self.segment = float(segment) if segment is not None else None
        self.shifts = int(shifts)
        self.overlap = float(overlap)
        self.device = device
        self.other_method = other_method
        self.cpu_threads = cpu_threads            # chỉ có tác dụng khi chạy CPU (docs/adr/0705)
        gpu = device.startswith("cuda")
        self.capabilities = Capabilities(
            languages=frozenset({"en", "zh"}),     # tách giọng không phụ thuộc ngôn ngữ; theo hệ thống
            sample_rate=44_100,
            vram_gb=3.0 if gpu else 0.0,           # ước tính theo README (segment 7-8 s khoảng 3 GB), chưa đo
            needs_gpu=gpu,
            license="demucs MIT; trọng số htdemucs, htdemucs_ft MIT",
            notes=("Hai stem: vocals và bgm (gốc trừ vocals khi other_method=minus, mặc định; tổng các stem "
                   "còn lại khi add). Xử lý theo khối 120 s có ngữ cảnh 4 s mỗi bên và trộn chéo 1 s ở chỗ "
                   "nối. htdemucs_ft là bag 4 model, chậm hơn htdemucs khoảng 4 lần."),
        )
        self._model: Any = None
        self._segment_s = self.segment or 0.0     # độ dài đoạn thật (giây), biết sau khi nạp model

    # ---- vòng đời ----

    def load(self) -> None:
        if self._model is None:
            self.wrap_load(self._load)  # lỗi nạp -> MODEL_LOAD_FAILED; OOM để dubcore.run đổi mã 10

    def _load(self) -> None:
        repo = Path(self.repo)
        yaml_path = repo / f"{self.model}.yaml"
        if not repo.is_dir() or not yaml_path.is_file():
            raise AdapterError("MODEL_LOAD_FAILED",
                               f"demucs: thiếu {yaml_path} (tải bằng scripts/fetch_models.py)")
        import torch
        from demucs.apply import BagOfModels
        from demucs.htdemucs import HTDemucs
        from demucs.pretrained import get_model

        if self.device.startswith("cuda") and not torch.cuda.is_available():
            raise AdapterError("MODEL_LOAD_FAILED", f"demucs: device {self.device} nhưng máy không có CUDA")
        if self.device == "cpu" and self.cpu_threads:
            torch.set_num_threads(self.cpu_threads)   # mỗi khâu một tiến trình: không ảnh hưởng khâu khác
        model = get_model(name=self.model, repo=repo)
        if model is None:
            raise AdapterError("MODEL_LOAD_FAILED", f"demucs: không nạp được {self.model} từ {repo}")
        if self.two_stems not in model.sources:
            raise AdapterError("MODEL_LOAD_FAILED", f"demucs: {self.model} không có stem {self.two_stems}")
        if isinstance(model, HTDemucs):
            max_seg = float(model.segment)
        elif isinstance(model, BagOfModels):
            max_seg = float(model.max_allowed_segment)
        else:
            max_seg = math.inf
        if self.segment is not None and self.segment > max_seg:
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"demucs: segment {self.segment} > {max_seg} s mà {self.model} cho phép")
        self._segment_s = self.segment if self.segment is not None else (max_seg if math.isfinite(max_seg)
                                                                          else 0.0)
        model.eval()
        model.to(self.device)
        self._model = model

    def unload(self) -> None:
        self._model = None
        free_cuda()

    # ---- tách ----

    def separate(self, audio: Path, out_dir: Path, progress: ProgressFn) -> SeparationResult:
        if self._model is None:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        audio, out_dir = Path(audio), Path(out_dir)
        if not audio.is_file():
            raise AdapterError("FFMPEG_FAILED", f"demucs: không có file audio vào {audio}")
        out_dir.mkdir(parents=True, exist_ok=True)
        model = self._model
        model_sr = int(model.samplerate)
        channels = int(model.audio_channels)
        info = sf.info(str(audio))
        if info.frames <= 0:
            raise AdapterError("FFMPEG_FAILED", f"demucs: audio vào rỗng ({audio.name})")
        if info.samplerate != model_sr:
            # Khâu extract luôn ghi 44,1 kHz; tệp khác tần số thì đổi một lần cho cả file.
            src = self._resampled(audio, out_dir, model_sr)
        else:
            src = audio
        try:
            mean, std = self._stats(src)
            vocals_idx = list(model.sources).index(self.two_stems)
            vtmp, btmp = out_dir / "vocals.wav.float.part", out_dir / "bgm.wav.float.part"
            vocals, bgm = out_dir / "vocals.wav", out_dir / "bgm.wav"
            try:
                peaks = self._run_blocks(src, vtmp, btmp, model_sr, channels, vocals_idx, mean, std, progress)
                for tmp, final, peak in ((vtmp, vocals, peaks[0]), (btmp, bgm, peaks[1])):
                    _finish(tmp, final, keep_float=peak > 1.0)
            finally:
                vtmp.unlink(missing_ok=True)
                btmp.unlink(missing_ok=True)
        finally:
            if src != audio:
                src.unlink(missing_ok=True)
        progress(1.0, "Đã tách lời khỏi nhạc nền")
        log.info("demucs %s: %s -> vocals.wav, bgm.wav (%s, shifts %d, segment %s, %s)", self.model,
                 audio.name, self.device, self.shifts, self.segment, self.other_method)
        return SeparationResult(vocals=vocals, background=bgm)

    def _resampled(self, audio: Path, out_dir: Path, sr: int) -> Path:
        from dubcore.core.audio_utils import resample_wav

        dst = out_dir / f"{audio.stem}.{sr}.wav.part"
        try:
            resample_wav(audio, dst, sr, None)
        except Exception as e:  # ffmpeg lỗi -> mã khâu FFMPEG_FAILED
            dst.unlink(missing_ok=True)
            raise AdapterError("FFMPEG_FAILED",
                               f"demucs: không đổi được {audio.name} sang {sr} Hz: {e}") from e
        return dst

    @staticmethod
    def _stats(src: Path) -> tuple[float, float]:
        """Trung bình và độ lệch chuẩn của kênh trung bình (như Separator.separate_tensor), đọc theo khối."""
        n = 0
        s1 = 0.0
        s2 = 0.0
        with sf.SoundFile(str(src)) as f:
            while True:
                block = f.read(1 << 20, dtype="float64", always_2d=True)
                if len(block) == 0:
                    break
                ref = block.mean(axis=1)
                n += len(ref)
                s1 += float(ref.sum())
                s2 += float(np.dot(ref, ref))
        mean = s1 / max(1, n)
        var = max(0.0, s2 / max(1, n) - mean * mean) * n / max(1, n - 1)   # độ lệch chuẩn mẫu như torch.std
        return mean, math.sqrt(var) + 1e-8

    def _run_blocks(self, src: Path, vout_path: Path, bout_path: Path, sr: int, channels: int,
                    vocals_idx: int, mean: float, std: float, progress: ProgressFn) -> tuple[float, float]:
        """Tách từng khối, nối chồng có trộn chéo, ghi hai stem float; trả đỉnh của từng stem."""
        with sf.SoundFile(str(src)) as f_in, \
                sf.SoundFile(str(vout_path), "w", samplerate=sr, channels=channels, subtype="FLOAT",
                             format="WAV") as vout, \
                sf.SoundFile(str(bout_path), "w", samplerate=sr, channels=channels, subtype="FLOAT",
                             format="WAV") as bout:
            frames = f_in.frames
            plan = block_plan(frames, sr)
            half = int(round(XFADE_S * sr / 2))
            pending: tuple[np.ndarray, np.ndarray] | None = None   # đuôi khối trước, chờ cộng với khối sau
            written = 0
            vpeak = bpeak = 0.0
            for k, (read_a, read_b, keep_a, keep_b) in enumerate(plan):
                f_in.seek(read_a)
                chunk = _match_channels(f_in.read(read_b - read_a, dtype="float32", always_2d=True), channels)

                def on_chunk(fraction: float, k: int = k) -> None:
                    progress(0.02 + 0.93 * (k + fraction) / len(plan), "Đang tách lời khỏi nhạc nền")

                random.seed(SHIFT_SEED + k)   # dịch ngẫu nhiên (shifts > 0) tái lập được
                voc, rest = self._separate_chunk(chunk, vocals_idx, mean, std, on_chunk)
                w = fade_weights(keep_a, keep_b, frames, half)[:, None]
                lo, hi = keep_a - read_a, keep_b - read_a
                voc, rest = voc[lo:hi] * w, rest[lo:hi] * w
                if pending is not None:
                    n = min(len(pending[0]), len(voc))
                    voc[:n] += pending[0][:n]
                    rest[:n] += pending[1][:n]
                tail = min(2 * half if k + 1 < len(plan) else 0, len(voc))
                cut = len(voc) - tail
                pending = (voc[cut:], rest[cut:]) if tail else None
                vout.write(voc[:cut].astype(np.float32))
                bout.write(rest[:cut].astype(np.float32))
                written += cut
                if cut:
                    vpeak = max(vpeak, float(np.max(np.abs(voc[:cut]))))
                    bpeak = max(bpeak, float(np.max(np.abs(rest[:cut]))))
                progress(0.02 + 0.93 * (k + 1) / len(plan),
                         f"Đang tách lời khỏi nhạc nền ({k + 1}/{len(plan)} đoạn)")
            if written != frames:
                raise StageError("STAGE_FAILED", f"demucs: ghi {written} mẫu, cần {frames}")
        return vpeak, bpeak

    def _separate_chunk(self, chunk: np.ndarray, vocals_idx: int, mean: float, std: float,
                        on_progress: Callable[[float], None]) -> tuple[np.ndarray, np.ndarray]:
        """Một khối [T, C] -> (vocals [T, C], phần nền [T, C]) như Separator.separate_tensor."""
        import torch
        from demucs.apply import apply_model

        segment_frames = int(round(self._segment_s * int(self._model.samplerate)))

        def callback(d: dict[str, Any]) -> None:
            fraction = pass_fraction(d, self.shifts, segment_frames)
            if fraction is not None:
                on_progress(fraction)

        wav = torch.from_numpy(np.ascontiguousarray(chunk.T))
        with torch.inference_mode():
            out = apply_model(self._model, ((wav - mean) / std)[None], shifts=self.shifts, split=True,
                              overlap=self.overlap, device=self.device, segment=self.segment,
                              callback=callback, callback_arg={"audio_length": int(wav.shape[-1])},
                              progress=False)
        stems = (out[0] * std + mean).cpu().numpy()            # [S, C, T]
        voc = stems[vocals_idx]
        if self.other_method == "add":
            rest = np.delete(stems, vocals_idx, axis=0).sum(axis=0)
        else:
            rest = chunk.T - voc
        return voc.T.astype(np.float64), rest.T.astype(np.float64)


def _match_channels(chunk: np.ndarray, channels: int) -> np.ndarray:
    """[T, c] -> [T, channels]: mono nhân đôi, nhiều kênh hơn thì lấy trung bình rồi nhân lên."""
    if chunk.shape[1] == channels:
        return chunk
    mono = chunk.mean(axis=1, keepdims=True)
    return np.repeat(mono, channels, axis=1)


def _finish(tmp: Path, final: Path, *, keep_float: bool) -> None:
    """Stem float -> PCM16 (đỉnh không quá 1,0) hoặc giữ float (vượt 1,0, để vocals + bgm vẫn bằng gốc);
    ghi nguyên tử."""
    if keep_float:
        os.replace(tmp, final)
        return
    part = final.with_name(final.name + ".part")
    try:
        with sf.SoundFile(str(tmp)) as f, sf.SoundFile(str(part), "w", samplerate=f.samplerate,
                                                       channels=f.channels, subtype="PCM_16",
                                                       format="WAV") as out:
            while True:
                block = f.read(1 << 16, dtype="float32", always_2d=True)
                if len(block) == 0:
                    break
                out.write(block)
        os.replace(part, final)
    finally:
        part.unlink(missing_ok=True)


__all__ = ["DemucsSeparator", "block_plan", "fade_weights", "pass_fraction"]
