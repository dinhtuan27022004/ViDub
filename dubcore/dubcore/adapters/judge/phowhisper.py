"""Giám khảo PhoWhisper (vinai/PhoWhisper-small, -large) qua transformers, chạy trong venv của adapter TTS.

Mọi venv TTS đều có transformers và torch (indextts 4.52.1, f5tts 4.57.6, xtts 4.49.0, llm 4.57.6); venv core
không có nên profile dev dùng giám khảo giả. API dùng được ở cả ba bản: WhisperProcessor.from_pretrained,
WhisperForConditionalGeneration.from_pretrained(torch_dtype=..., từ 4.56 là dtype=...),
generate(input_features, attention_mask, language="vi", task="transcribe", num_beams, max_new_tokens).
generation_config của PhoWhisper có sẵn forced_decoder_ids (transcribe, ngôn ngữ trống): bỏ đi để
language="vi" quyết định, tránh cảnh báo xung đột. Bản chép giống hệt nhau ở cả bốn venv TTS (đo 24/11/2026).

Thiết bị: auto chọn GPU khi torch.cuda.mem_get_info() còn trống ít nhất gpu_min_free_gb (đo SAU khi model TTS
đã nạp, nên số này là phần chừa cho kích hoạt của TTS cộng giám khảo), không thì CPU. GPU dùng fp16, CPU fp32.
Hết VRAM khi nạp hoặc khi chép thì chuyển hẳn sang CPU và chạy tiếp. Audio đọc bằng soundfile, đổi về 16 kHz
mono; Whisper nhận tối đa 30 giây mỗi file (phần sau bị bỏ, câu lồng tiếng thường ngắn hơn nhiều).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from dubcore.core.audio_utils import read_wav
from dubcore.core.interfaces import AdapterError, free_cuda, is_oom
from dubcore.tts.verify import JudgeItem

log = logging.getLogger(__name__)

SAMPLE_RATE = 16_000
MAX_SECONDS = 30.0
MIN_SECONDS = 0.1             # file ngắn hơn (gần như rỗng) không cần chép: bản chép rỗng


def resample(wav: np.ndarray, sr: int, target: int = SAMPLE_RATE) -> np.ndarray:
    """Đổi tần số lấy mẫu: torchaudio (lọc chống chồng phổ) nếu có, không thì scipy resample_poly, cuối cùng
    nội suy tuyến tính."""
    if sr == target:
        return wav.astype(np.float32, copy=False)
    try:
        import torch
        import torchaudio.functional as taf

        return taf.resample(torch.from_numpy(np.ascontiguousarray(wav, dtype=np.float32)), sr, target).numpy()
    except Exception:
        pass
    try:
        from math import gcd

        from scipy.signal import resample_poly

        g = gcd(int(sr), int(target))
        return resample_poly(wav, target // g, sr // g).astype(np.float32)
    except Exception:
        n = max(1, int(round(len(wav) * target / sr)))
        x = np.linspace(0.0, len(wav) - 1, n)
        return np.interp(x, np.arange(len(wav)), wav).astype(np.float32)


def _dtype_kwarg() -> str:
    """Tên tham số kiểu số của from_pretrained: "dtype" từ transformers 4.56 (torch_dtype bị khuyến cáo bỏ),
    "torch_dtype" ở các bản cũ hơn (indextts 4.52.1, xtts 4.49.0)."""
    import transformers

    try:
        major, minor = (int(x) for x in transformers.__version__.split(".")[:2])
    except ValueError:
        return "torch_dtype"
    return "dtype" if (major, minor) >= (4, 56) else "torch_dtype"


class PhoWhisperJudge:
    """Chép tiếng Việt bằng PhoWhisper, theo lô, giải mã tham lam (num_beams=1) để nhanh."""

    def __init__(self, name: str, model_path: str, device: str = "auto", *, gpu_min_free_gb: float = 3.0,
                 batch_size: int = 8, cpu_threads: int | None = None, num_beams: int = 1,
                 max_new_tokens: int = 224, fp16: bool = True) -> None:
        if not model_path:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"{name}: thiếu model_path")
        if not 1 <= int(num_beams) <= 8 or not 16 <= int(max_new_tokens) <= 440:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"{name}: num_beams 1–8, max_new_tokens 16–440")
        self.name = name
        self.model_path = Path(model_path)
        self.requested_device = device
        self.device = "cpu"
        self.gpu_min_free_gb = float(gpu_min_free_gb)
        self.batch_size = int(batch_size)
        self.cpu_threads = cpu_threads
        self.num_beams = int(num_beams)
        self.max_new_tokens = int(max_new_tokens)
        self.fp16 = bool(fp16)
        self._model: Any = None
        self._processor: Any = None
        self._dtype: Any = None

    # ---- nạp ----

    def _pick_device(self, torch: Any) -> str:
        want = self.requested_device
        if want == "cpu":
            return "cpu"
        if not torch.cuda.is_available():
            if want != "auto":
                log.warning("%s: không có CUDA, giám khảo chạy CPU", self.name)
            return "cpu"
        device = "cuda" if want == "auto" else want
        if want == "auto":
            try:
                free, _total = torch.cuda.mem_get_info(torch.device(device))
            except Exception:
                return "cpu"
            if free / 1e9 < self.gpu_min_free_gb:
                log.info("%s: GPU còn trống %.1f GB < %.1f GB, giám khảo chạy CPU", self.name, free / 1e9,
                         self.gpu_min_free_gb)
                return "cpu"
        return device

    def load(self) -> None:
        import torch
        from transformers import WhisperForConditionalGeneration, WhisperProcessor

        if not (self.model_path / "config.json").is_file():
            raise AdapterError("MODEL_LOAD_FAILED", f"{self.name}: không có model ở {self.model_path}")
        self._processor = WhisperProcessor.from_pretrained(str(self.model_path), local_files_only=True)
        device = self._pick_device(torch)
        try:
            self._to(device, torch, WhisperForConditionalGeneration)
        except Exception as e:
            if not (is_oom(e) and device != "cpu"):
                raise
            log.warning("%s: hết VRAM khi nạp lên %s, chuyển sang CPU", self.name, device)
            self._model = None
            free_cuda()
            self._to("cpu", torch, WhisperForConditionalGeneration)

    def _to(self, device: str, torch: Any, model_cls: Any) -> None:
        dtype = torch.float16 if device.startswith("cuda") and self.fp16 else torch.float32
        if self._model is None:
            model = model_cls.from_pretrained(str(self.model_path), local_files_only=True,
                                              **{_dtype_kwarg(): dtype})
            gen = model.generation_config
            gen.forced_decoder_ids = None    # language="vi", task="transcribe" quyết định prompt
            model.config.forced_decoder_ids = None
            self._model = model.eval()
        self._model = self._model.to(device=device, dtype=dtype)
        if device == "cpu" and self.cpu_threads:
            torch.set_num_threads(int(self.cpu_threads))
        self.device, self._dtype = device, dtype

    def unload(self) -> None:
        self._model = None
        self._processor = None
        free_cuda()

    # ---- chép ----

    def _read(self, path: Path) -> np.ndarray:
        wav, sr = read_wav(path, mono=True)
        wav = resample(np.asarray(wav, dtype=np.float32), sr)
        return wav[: int(MAX_SECONDS * SAMPLE_RATE)]

    def transcribe(self, items: Sequence[JudgeItem]) -> list[str]:
        """Bản chép thô (chưa chuẩn hoá) của từng file, cùng thứ tự. item.text không được dùng."""
        if self._model is None or self._processor is None:
            raise AdapterError("MODEL_NOT_LOADED", f"{self.name}: gọi load() trước")
        waves = [self._read(it.wav_path) for it in items]
        out = [""] * len(waves)
        todo = [i for i, w in enumerate(waves) if len(w) >= MIN_SECONDS * SAMPLE_RATE]
        for start in range(0, len(todo), self.batch_size):
            idx = todo[start:start + self.batch_size]
            for i, text in zip(idx, self._batch([waves[i] for i in idx])):
                out[i] = text
        return out

    def _batch(self, waves: list[np.ndarray]) -> list[str]:
        try:
            return self._generate(waves)
        except Exception as e:
            if not (is_oom(e) and self.device != "cpu"):
                raise
            import torch
            from transformers import WhisperForConditionalGeneration

            log.warning("%s: hết VRAM khi chép trên %s, chuyển sang CPU", self.name, self.device)
            free_cuda()
            self._to("cpu", torch, WhisperForConditionalGeneration)
            return self._generate(waves)

    def _generate(self, waves: list[np.ndarray]) -> list[str]:
        import torch

        feats = self._processor(waves, sampling_rate=SAMPLE_RATE, return_tensors="pt").input_features
        feats = feats.to(device=self.device, dtype=self._dtype)
        # mặt nạ toàn 1 trên khung đặc trưng (mọi file đã đệm đủ 30 s): không đổi kết quả, chỉ tránh cảnh báo
        # "attention mask is not set" của generate khi pad_token trùng eos_token
        mask = torch.ones(feats.shape[0], feats.shape[-1], dtype=torch.long, device=self.device)
        with torch.inference_mode():
            ids = self._model.generate(feats, attention_mask=mask, language="vi", task="transcribe",
                                       num_beams=self.num_beams, max_new_tokens=self.max_new_tokens,
                                       do_sample=False)
        texts = self._processor.batch_decode(ids, skip_special_tokens=True)
        return [str(t).strip() for t in texts]


__all__ = ["MAX_SECONDS", "PhoWhisperJudge", "SAMPLE_RATE", "resample"]
