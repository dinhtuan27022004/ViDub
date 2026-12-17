"""Adapter separate.roformer: tách audio/source_44k.wav thành giọng nói (vocals) và phần còn lại (bgm = gốc -
vocals) bằng Mel-Band RoFormer hoặc BS-RoFormer. Chạy trong venv "demucs" (venv tách nguồn, docs/adr/0708).

Mã model chép ở third_party/msst-roformer (ZFTurbo/Music-Source-Separation-Training, MIT, commit 84b1eac),
cài vào venv demucs thành gói ``msst_roformer``. Đọc ngày 14/10/2026 trong commit đó:
  msst_roformer.MelBandRoformer(**config["model"]), msst_roformer.BSRoformer(**config["model"]): forward nhận
      [B, 2, T] (stereo, 44,1 kHz) và trả [B, 2, T] khi num_stems = 1 (stem "vocals" của hai checkpoint dưới).
  Suy luận như utils.model_utils.demix của MSST (chế độ generic): đoạn dài audio.chunk_size mẫu, bước
      chunk_size // num_overlap, cửa sổ dốc tuyến tính chunk_size // 10 mẫu ở hai mép, đệm phản xạ
      chunk_size - bước mẫu ở hai đầu, cộng có trọng số rồi chia tổng trọng số; autocast float16 khi
      training.use_amp. Không chuẩn hoá biên độ (MSST mặc định không chuẩn hoá).
  File YAML cấu hình của MSST có thẻ !!python/tuple: adapter đọc bằng SafeLoader có thêm thẻ đó.
Adapter chạy demix trên từng khối 120 s (ngữ cảnh 4 s mỗi bên, trộn chéo 1 s; cùng block_plan với
separate.demucs) để phim dài không phải giữ cả bản tách trong RAM.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable

import numpy as np
import soundfile as sf

from dubcore.adapters.separate.demucs import XFADE_S, _finish, _match_channels, block_plan, fade_weights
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

# Tên model -> lớp trong msst_roformer. Thư mục repo chứa <tên>.ckpt và <tên>.yaml (models.lock.yaml).
MODELS: dict[str, str] = {
    "mel_band_roformer_kim": "MelBandRoformer",     # KimberleyJSN/melbandroformer, MIT
    "bs_roformer_viperx_1297": "BSRoformer",        # viperx ep_317 sdr 12.9755, trọng số không ghi giấy phép
}
SAMPLE_RATE = 44_100
CHANNELS = 2


def chunk_starts(frames: int, chunk: int, step: int) -> list[int]:
    """Vị trí đầu các đoạn cửa sổ trên tín hiệu dài frames mẫu (đã đệm), như vòng lặp demix của MSST."""
    if frames <= 0:
        return []
    return list(range(0, frames, step))


def window(chunk: int, fade: int) -> np.ndarray:
    """Cửa sổ dốc tuyến tính 0→1 ở fade mẫu đầu và 1→0 ở fade mẫu cuối (_getWindowingArray của MSST)."""
    w = np.ones(chunk, dtype=np.float32)
    if fade > 0:
        w[:fade] = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        w[-fade:] = np.linspace(1.0, 0.0, fade, dtype=np.float32)
    return w


def _param_problems(model: Any, device: Any, num_overlap: Any, batch_size: Any, fp16: Any,
                    cpu_threads: Any) -> list[str]:
    """Kiểm tham số từ YAML; trả danh sách lỗi (rỗng là hợp lệ)."""
    out: list[str] = []
    if model not in MODELS:
        out.append(f"model {model!r} không có, chỉ nhận {tuple(MODELS)}")
    if not isinstance(device, str) or not (device == "cpu" or device.startswith("cuda")):
        out.append(f"device phải là cpu hoặc cuda[:n], nhận {device!r}")
    # 1 = các đoạn nối sát nhau, cửa sổ dốc về 0 ở chỗ nối nên tổng trọng số ở đó bằng 0: chồng ít nhất 2.
    if not isinstance(num_overlap, int) or isinstance(num_overlap, bool) or not 2 <= num_overlap <= 8:
        out.append(f"num_overlap phải là số nguyên 2..8, nhận {num_overlap!r}")
    if not isinstance(batch_size, int) or isinstance(batch_size, bool) or not 1 <= batch_size <= 16:
        out.append(f"batch_size phải là số nguyên 1..16, nhận {batch_size!r}")
    if not isinstance(fp16, bool):
        out.append(f"fp16 phải là true/false, nhận {fp16!r}")
    if cpu_threads is not None and (not isinstance(cpu_threads, int) or isinstance(cpu_threads, bool)
                                    or cpu_threads < 1):
        out.append(f"cpu_threads phải là số nguyên >= 1 hoặc bỏ trống, nhận {cpu_threads!r}")
    return out


def _read_config(path: Path) -> dict[str, Any]:
    """YAML cấu hình MSST (có thẻ !!python/tuple) -> dict."""
    import yaml

    class _Loader(yaml.SafeLoader):
        pass

    _Loader.add_constructor("tag:yaml.org,2002:python/tuple",
                            lambda loader, node: tuple(loader.construct_sequence(node)))
    with open(path, encoding="utf-8") as f:
        cfg = yaml.load(f, Loader=_Loader)  # noqa: S506 - SafeLoader cộng đúng một thẻ tuple
    if not isinstance(cfg, dict) or not isinstance(cfg.get("model"), dict) \
            or not isinstance(cfg.get("audio"), dict):
        raise AdapterError("MODEL_LOAD_FAILED", f"roformer: {path.name} thiếu khối model/audio")
    return cfg


@register(Stage.SEPARATE, "roformer", venv="demucs")
class RoformerSeparator(AdapterBase):
    """Mel-Band RoFormer / BS-RoFormer một stem (vocals); bgm = gốc - vocals."""

    def __init__(self, model: str = "bs_roformer_viperx_1297", repo: str = "/data/models/roformer",
                 device: str = "cuda", num_overlap: int = 2, batch_size: int = 2, fp16: bool = True,
                 cpu_threads: int | None = None) -> None:
        problems = _param_problems(model, device, num_overlap, batch_size, fp16, cpu_threads)
        if problems:
            raise AdapterError("INVALID_ADAPTER_PARAMS", "roformer: " + "; ".join(problems))
        self.model = model
        self.repo = str(repo)
        self.device = device
        self.num_overlap = int(num_overlap)
        self.batch_size = int(batch_size)
        self.fp16 = fp16
        self.cpu_threads = cpu_threads            # chỉ có tác dụng khi chạy CPU (docs/adr/0705)
        gpu = device.startswith("cuda")
        self.capabilities = Capabilities(
            languages=frozenset({"en", "zh"}),     # tách giọng không phụ thuộc ngôn ngữ; theo hệ thống
            sample_rate=SAMPLE_RATE,
            vram_gb=4.0 if gpu else 0.0,           # đo 3,5-3,9 GB đỉnh với batch 4 (docs/adr/0708)
            needs_gpu=gpu,
            license=("mã MSST MIT; trọng số mel_band_roformer_kim MIT, bs_roformer_viperx_1297 không ghi "
                     "giấy phép"),
            notes=("Hai stem: vocals (RoFormer) và bgm = gốc - vocals. Đoạn 8 s, chồng theo num_overlap, xử "
                   "lý theo khối 120 s có ngữ cảnh 4 s mỗi bên và trộn chéo 1 s ở chỗ nối."),
        )
        self._model: Any = None
        self._chunk = 0
        self._amp = False

    # ---- vòng đời ----

    def load(self) -> None:
        if self._model is None:
            self.wrap_load(self._load)  # lỗi nạp -> MODEL_LOAD_FAILED; OOM để dubcore.run đổi mã 10

    def _load(self) -> None:
        repo = Path(self.repo)
        ckpt, yaml_path = repo / f"{self.model}.ckpt", repo / f"{self.model}.yaml"
        for p in (ckpt, yaml_path):
            if not p.is_file():
                raise AdapterError("MODEL_LOAD_FAILED",
                                   f"roformer: thiếu {p} (tải bằng scripts/fetch_models.py)")
        cfg = _read_config(yaml_path)
        import msst_roformer
        import torch

        if self.device.startswith("cuda") and not torch.cuda.is_available():
            raise AdapterError("MODEL_LOAD_FAILED", f"roformer: device {self.device} nhưng máy không có CUDA")
        if self.device == "cpu" and self.cpu_threads:
            torch.set_num_threads(self.cpu_threads)   # mỗi khâu một tiến trình: không ảnh hưởng khâu khác
        if int(cfg["audio"].get("sample_rate", SAMPLE_RATE)) != SAMPLE_RATE:
            raise AdapterError("MODEL_LOAD_FAILED", f"roformer: {yaml_path.name} không phải {SAMPLE_RATE} Hz")
        cls = getattr(msst_roformer, MODELS[self.model])
        net = cls(**cfg["model"])
        state = torch.load(str(ckpt), map_location="cpu", weights_only=True)
        for key in ("state", "state_dict", "model_state_dict"):
            if isinstance(state, dict) and key in state:
                state = state[key]
        try:
            net.load_state_dict(state)
        except RuntimeError as e:
            raise AdapterError("MODEL_LOAD_FAILED",
                               f"roformer: {ckpt.name} không khớp {yaml_path.name}: {e}") from e
        net.eval()
        net.to(self.device)
        self._model = net
        self._chunk = int(cfg["audio"]["chunk_size"])
        self._amp = self.fp16 and self.device.startswith("cuda") \
            and bool((cfg.get("training") or {}).get("use_amp", True))

    def unload(self) -> None:
        self._model = None
        free_cuda()

    # ---- tách ----

    def separate(self, audio: Path, out_dir: Path, progress: ProgressFn) -> SeparationResult:
        if self._model is None:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        audio, out_dir = Path(audio), Path(out_dir)
        if not audio.is_file():
            raise AdapterError("FFMPEG_FAILED", f"roformer: không có file audio vào {audio}")
        out_dir.mkdir(parents=True, exist_ok=True)
        info = sf.info(str(audio))
        if info.frames <= 0:
            raise AdapterError("FFMPEG_FAILED", f"roformer: audio vào rỗng ({audio.name})")
        src = self._resampled(audio, out_dir) if info.samplerate != SAMPLE_RATE else audio
        try:
            vtmp, btmp = out_dir / "vocals.wav.float.part", out_dir / "bgm.wav.float.part"
            vocals, bgm = out_dir / "vocals.wav", out_dir / "bgm.wav"
            try:
                peaks = self._run_blocks(src, vtmp, btmp, progress)
                for tmp, final, peak in ((vtmp, vocals, peaks[0]), (btmp, bgm, peaks[1])):
                    _finish(tmp, final, keep_float=peak > 1.0)
            finally:
                vtmp.unlink(missing_ok=True)
                btmp.unlink(missing_ok=True)
        finally:
            if src != audio:
                src.unlink(missing_ok=True)
        progress(1.0, "Đã tách lời khỏi nhạc nền")
        log.info("roformer %s: %s -> vocals.wav, bgm.wav (%s, num_overlap %d, batch %d, fp16 %s)", self.model,
                 audio.name, self.device, self.num_overlap, self.batch_size, self._amp)
        return SeparationResult(vocals=vocals, background=bgm)

    def _resampled(self, audio: Path, out_dir: Path) -> Path:
        from dubcore.core.audio_utils import resample_wav

        dst = out_dir / f"{audio.stem}.{SAMPLE_RATE}.wav.part"
        try:
            resample_wav(audio, dst, SAMPLE_RATE, None)
        except Exception as e:  # ffmpeg lỗi -> mã khâu FFMPEG_FAILED
            dst.unlink(missing_ok=True)
            raise AdapterError("FFMPEG_FAILED",
                               f"roformer: không đổi được {audio.name} sang {SAMPLE_RATE} Hz: {e}") from e
        return dst

    def _run_blocks(self, src: Path, vout_path: Path, bout_path: Path,
                    progress: ProgressFn) -> tuple[float, float]:
        """Tách từng khối, nối chồng có trộn chéo, ghi hai stem float; trả đỉnh của từng stem."""
        sr = SAMPLE_RATE
        with sf.SoundFile(str(src)) as f_in, \
                sf.SoundFile(str(vout_path), "w", samplerate=sr, channels=CHANNELS, subtype="FLOAT",
                             format="WAV") as vout, \
                sf.SoundFile(str(bout_path), "w", samplerate=sr, channels=CHANNELS, subtype="FLOAT",
                             format="WAV") as bout:
            frames = f_in.frames
            plan = block_plan(frames, sr)
            half = int(round(XFADE_S * sr / 2))
            pending: tuple[np.ndarray, np.ndarray] | None = None   # đuôi khối trước, chờ cộng với khối sau
            written = 0
            vpeak = bpeak = 0.0
            for k, (read_a, read_b, keep_a, keep_b) in enumerate(plan):
                f_in.seek(read_a)
                chunk = _match_channels(f_in.read(read_b - read_a, dtype="float32", always_2d=True), CHANNELS)

                def on_chunk(fraction: float, k: int = k) -> None:
                    progress(0.02 + 0.93 * (k + fraction) / len(plan), "Đang tách lời khỏi nhạc nền")

                voc = self._demix(chunk.T, on_chunk).T.astype(np.float64)        # [T, C]
                rest = chunk.astype(np.float64) - voc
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
                raise StageError("STAGE_FAILED", f"roformer: ghi {written} mẫu, cần {frames}")
        return vpeak, bpeak

    def _demix(self, mix: np.ndarray, on_progress: Callable[[float], None]) -> np.ndarray:
        """[C, T] -> stem vocals [C, T], đúng các bước demix (generic) của MSST."""
        import torch
        import torch.nn.functional as F

        chunk = self._chunk
        step = max(1, chunk // self.num_overlap)
        fade = chunk // 10
        border = chunk - step
        length = mix.shape[-1]
        x = torch.from_numpy(np.ascontiguousarray(mix, dtype=np.float32))
        padded = length > 2 * border and border > 0
        if padded:
            x = F.pad(x[None], (border, border), mode="reflect")[0]
        total = x.shape[-1]
        win = torch.from_numpy(window(chunk, fade))
        result = torch.zeros_like(x)
        counter = torch.zeros(total, dtype=torch.float32)
        starts = chunk_starts(total, chunk, step)
        batch: list[tuple[int, int, torch.Tensor]] = []
        done = 0

        def flush() -> None:
            nonlocal done
            arr = torch.stack([p for _s, _n, p in batch]).to(self.device)
            with torch.inference_mode(), torch.autocast("cuda", dtype=torch.float16, enabled=self._amp):
                out = self._model(arr)
            out = out.float().cpu()
            if out.dim() == 4:            # [B, S, C, T]: một stem
                out = out[:, 0]
            for j, (s, n, _p) in enumerate(batch):
                w = win.clone()
                if s == 0:
                    w[:fade] = 1.0            # đoạn đầu: không dốc vào
                if s + step >= total:
                    w[-fade:] = 1.0           # đoạn cuối: không dốc ra
                result[:, s:s + n] += out[j, :, :n] * w[:n]
                counter[s:s + n] += w[:n]
            done += len(batch)
            batch.clear()
            on_progress(done / len(starts))

        for s in starts:
            part = x[:, s:s + chunk]
            n = part.shape[-1]
            if n < chunk:
                mode = "reflect" if n > chunk // 2 else "constant"
                part = F.pad(part[None], (0, chunk - n), mode=mode)[0]
            batch.append((s, n, part))
            if len(batch) >= self.batch_size:
                flush()
        if batch:
            flush()
        est = result / counter.clamp_min(1e-8)
        if padded:
            est = est[:, border:total - border]
        return np.nan_to_num(est.numpy())


__all__ = ["MODELS", "RoformerSeparator", "chunk_starts", "window"]
