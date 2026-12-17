"""Adapter TTS mms_tts_vie: facebook/mms-tts-vie (VITS, một giọng cố định) qua transformers (venv llm).

Mốc thấp không clone trong bộ MOS (khoá mms_tts_vie_m1) và TTS của profile cpu_debug (mục "Adapter dự kiến").
Không dùng mẫu giọng: mọi nhân vật cùng một giọng; ref trong TTSRequest bị bỏ qua (ghi meta.ref_ignored).
Núm thời lượng: chỉ SPEED qua speaking_rate (mức 1 là regenerate của DurationController).

API đọc trong transformers 4.57.6 của venv llm (models/vits/modeling_vits.py):
  VitsModel.from_pretrained(path); forward KHÔNG nhận speaking_rate ở bản này: đọc thuộc tính
  self.speaking_rate (length_scale = 1 / speaking_rate), self.noise_scale, self.noise_scale_duration
  (docs/dev/envs.md). Đầu ra .waveform [lô, mẫu], 16 kHz (config.sampling_rate).
  VitsTokenizer (vocab chữ thường, normalize=True, is_uroman=False với tiếng Việt): bỏ mọi ký tự ngoài vocab,
  kể cả dấu câu và chữ f, j, w, z.
Bộ dự đoán thời lượng có nhiễu ngẫu nhiên (model card): cố định seed bằng torch.manual_seed trước mỗi đoạn.

Chuẩn bị văn bản (docs/adr/0723): normalize_vi (số, ngày, ký hiệu thành chữ, dùng chung với cả hệ thống), chữ
thường NFC, chữ Latin ngoài vocab đổi theo cách đọc tiếng Việt (f -> ph, j -> gi, w -> u, z -> d). Vì VITS
không thấy dấu câu, câu được tách thành cụm ở dấu câu; mỗi cụm sinh riêng, cắt lặng hai đầu, rồi nối bằng
khoảng lặng pause_s (giống ước lượng estimate_speech_seconds), để câu có chỗ ngắt tự nhiên.
Giới hạn của checkpoint: pad_token (chỉ số 0, cũng là ký hiệu "blank" chèn giữa các ký tự) là chữ "ụ", nên
chữ "ụ" bị model đọc như khoảng trống (model đã học như vậy từ lúc huấn luyện); adapter giữ nguyên.
"""

from __future__ import annotations

import inspect
import logging
import re
import unicodedata
from pathlib import Path
from typing import Any

from dubcore.core.interfaces import (
    AdapterBase,
    AdapterError,
    Stage,
    TTSCapabilities,
    TTSRequest,
    TTSResult,
    free_cuda,
)
from dubcore.core.interfaces import DurationControl as DC
from dubcore.core.registry import register
from dubcore.tts.vi_normalize import normalize_vi

log = logging.getLogger(__name__)

SAMPLE_RATE = 16_000          # config.sampling_rate của facebook/mms-tts-vie
SPEED_RANGE = (0.7, 1.5)      # giới hạn tự đặt: ngoài khoảng này VITS đọc méo
DEVICES = ("auto", "cuda", "cpu")
EDGE_KEEP_S = 0.04            # lặng giữ lại ở hai đầu mỗi cụm sau khi cắt
PHRASE_SPLIT = re.compile(r"[,;:.!?…()\[\]{}\"“”«»/\n\r\t]+")
# Chữ Latin không có trong vocab MMS tiếng Việt -> cách viết tiếng Việt gần âm nhất.
FOREIGN_LETTERS: dict[str, str] = {"f": "ph", "j": "gi", "w": "u", "z": "d"}


def accepts_speaking_rate(model: Any) -> bool:
    """forward của VitsModel có tham số speaking_rate không (có trên transformers main, không có ở 4.57.6)."""
    try:
        return "speaking_rate" in inspect.signature(model.forward).parameters
    except (TypeError, ValueError, AttributeError):
        return False


@register(Stage.TTS, "mms_tts_vie", venv="llm")
class MmsTtsVie(AdapterBase):
    """MMS-TTS tiếng Việt (VITS): một giọng cố định, không clone, chỉnh tốc độ nói bằng speaking_rate."""

    def __init__(self, model: str, device: str = "auto", pause_s: float = 0.15, noise_scale: float = 0.667,
                 noise_scale_duration: float = 0.8, top_db: float = 40.0,
                 cpu_threads: int | None = None) -> None:
        if not model or not str(model).strip():
            raise AdapterError("INVALID_ADAPTER_PARAMS", "mms_tts_vie cần đường dẫn model")
        dev = str(device or "").strip().lower()
        if dev not in DEVICES and not dev.startswith("cuda:"):
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"device phải là auto, cuda, cuda:N hoặc cpu: {device!r}")
        if not 0.0 <= float(pause_s) <= 1.0 or float(noise_scale) < 0 or float(noise_scale_duration) < 0 \
                or float(top_db) <= 0:
            raise AdapterError("INVALID_ADAPTER_PARAMS", "pause_s 0..1, noise_scale >= 0, top_db > 0")
        if cpu_threads is not None and int(cpu_threads) < 1:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"cpu_threads phải >= 1: {cpu_threads!r}")
        self.cpu_threads = None if cpu_threads is None else int(cpu_threads)
        self.model = str(model)
        self.device = dev
        self.pause_s = float(pause_s)
        self.noise_scale = float(noise_scale)
        self.noise_scale_duration = float(noise_scale_duration)
        self.top_db = float(top_db)
        self.capabilities = TTSCapabilities(
            languages=frozenset({"vi"}), sample_rate=SAMPLE_RATE, vram_gb=0.0 if dev == "cpu" else 0.5,
            needs_gpu=False, license="CC-BY-NC-4.0 (ghi nguồn, không thương mại)",
            notes=("MMS-TTS tiếng Việt (VITS): một giọng cố định, không clone, bỏ qua mẫu giọng. Chỉ chỉnh "
                   "tốc độ nói (speaking_rate). Chạy được trên CPU. Câu tách cụm ở dấu câu, nối bằng khoảng "
                   "lặng."),
            clone=False, clone_per_line=False, needs_ref_text=False,
            duration_controls=frozenset({DC.NONE, DC.SPEED}), speed_range=SPEED_RANGE,
            duration_embedding=False, max_ref_seconds=None, seed_deterministic=True)
        self._model: Any = None
        self._tok: Any = None
        self._vocab: frozenset[str] = frozenset()
        self._rate_kwarg = False      # forward của bản transformers trong venv có nhận speaking_rate không

    # ---- vòng đời ----

    def load(self) -> None:
        if self._model is None:
            self.wrap_load(self._load)

    def _load(self) -> None:
        path = Path(self.model)
        if not (path / "config.json").is_file():
            raise AdapterError("MODEL_LOAD_FAILED", f"không có model MMS-TTS ở {path} (thiếu config.json)",
                               path=str(path))
        import torch
        from transformers import AutoTokenizer, VitsModel

        if self.device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        elif self.device.startswith("cuda") and not torch.cuda.is_available():
            raise AdapterError("MODEL_LOAD_FAILED",
                               f"mms_tts_vie đặt device {self.device} nhưng không có CUDA")
        else:
            device = self.device
        if not device.startswith("cuda") and self.cpu_threads:   # docs/adr/0724
            torch.set_num_threads(self.cpu_threads)
        tok = AutoTokenizer.from_pretrained(str(path), local_files_only=True)
        model = VitsModel.from_pretrained(str(path), local_files_only=True)
        sr = int(getattr(model.config, "sampling_rate", 0) or 0)
        if sr != SAMPLE_RATE:
            raise AdapterError("MODEL_LOAD_FAILED", f"model ra {sr} Hz, adapter khai {SAMPLE_RATE} Hz")
        model.to(device)
        model.eval()
        model.noise_scale = self.noise_scale
        model.noise_scale_duration = self.noise_scale_duration
        model.duration_predictor.register_forward_hook(self._duration_hook(model))
        self._tok, self._model = tok, model
        self._vocab = frozenset(k for k in tok.get_vocab() if len(k) == 1)
        self._rate_kwarg = accepts_speaking_rate(model)
        log.info("mms_tts_vie: nạp %s trên %s", path.name, device)

    @staticmethod
    def _duration_hook(model: Any) -> Any:
        """VitsModel tính số khung mỗi ký hiệu là ceil(exp(log_duration) × length_scale). Phần lớn ký hiệu chỉ
        dài 1–3 khung nên làm tròn lên từng ký hiệu ăn mất tác dụng của speaking_rate (1,25 chỉ rút câu khoảng
        11 % thay vì 20 %). Hook đổi log_duration để số khung là hiệu của tổng tích luỹ đã làm tròn
        round(cumsum(ceil(exp(log_duration))) × length_scale): tổng số khung đúng tỉ lệ 1 / speed, phần bớt
        (hoặc thêm) rải đều trên cả câu. Ở tốc độ 1,0 hook không đổi gì (docs/adr/0723)."""
        import torch

        def hook(_module: Any, _args: Any, log_duration: Any) -> Any:
            rate = float(model.speaking_rate)
            if abs(rate - 1.0) < 1e-6:
                return None
            scale = 1.0 / rate
            base = torch.ceil(torch.exp(log_duration))
            cum = torch.round(torch.cumsum(base, dim=-1) * scale)
            frames = torch.diff(cum, dim=-1, prepend=torch.zeros_like(cum[..., :1]))
            # forward lấy ceil(exp(log_duration') × scale) = ceil(frames - 0,5) = frames (0 khung -> log 0)
            return torch.log(torch.clamp(frames - 0.5, min=0.0) / scale)

        return hook

    def unload(self) -> None:
        self._model = None
        self._tok = None
        self._rate_kwarg = False
        free_cuda()

    # ---- văn bản ----

    def phrases(self, text: str) -> list[str]:
        """Văn bản -> các cụm chỉ gồm ký tự trong vocab (chữ thường), tách ở dấu câu."""
        text = unicodedata.normalize("NFC", normalize_vi(text)).lower()
        text = "".join(FOREIGN_LETTERS.get(ch, ch) for ch in text)
        out: list[str] = []
        for part in PHRASE_SPLIT.split(text):
            kept = "".join(ch if ch in self._vocab else " " for ch in part)
            kept = " ".join(kept.split())
            if any(ch.isalpha() for ch in kept):
                out.append(kept)
        return out

    # ---- TTSAdapter ----

    def synthesize(self, req: TTSRequest) -> TTSResult:
        if self._model is None:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        if req.lang not in self.capabilities.languages:
            raise AdapterError("LANGUAGE_NOT_SUPPORTED", req.lang)
        if req.control not in self.capabilities.duration_controls:
            raise AdapterError("DURATION_CONTROL_UNSUPPORTED", req.control.value)
        speed = 1.0
        if req.control is DC.SPEED:
            lo, hi = SPEED_RANGE
            if not lo - 1e-9 <= float(req.speed) <= hi + 1e-9:
                raise AdapterError("INVALID_DURATION_FACTOR", f"speed {req.speed} ngoài khoảng {lo}..{hi}")
            speed = float(req.speed)
        parts = self.phrases(req.text)
        if not parts:
            raise AdapterError("EMPTY_AUDIO", f"không có chữ đọc được: {req.text[:60]!r}")

        import numpy as np
        import torch

        from dubcore.core.audio_utils import speech_bounds, write_wav

        sr = SAMPLE_RATE
        keep = int(EDGE_KEEP_S * sr)
        pause = np.zeros(int(round(self.pause_s * sr / speed)), dtype=np.float32)
        pieces: list[Any] = []
        # Bản transformers có tham số speaking_rate ở forward thì truyền thẳng; luôn đặt cả thuộc tính (bản cũ
        # chỉ đọc thuộc tính, và hook thời lượng đọc thuộc tính này).
        rate_kw: dict[str, float] = {"speaking_rate": speed} if self._rate_kwarg else {}
        self._model.speaking_rate = speed
        try:
            for k, phrase in enumerate(parts):
                enc = self._tok(phrase, return_tensors="pt").to(self._model.device)
                if req.seed is not None:
                    torch.manual_seed(int(req.seed) + k)
                with torch.inference_mode():
                    wav = self._model(**enc, **rate_kw).waveform[0].float().cpu().numpy()
                start, end = speech_bounds(wav, sr, self.top_db)
                if end <= start:
                    continue                  # cụm không ra tiếng (rất hiếm): bỏ, các cụm khác vẫn đọc
                if pieces:
                    pieces.append(pause)
                pieces.append(wav[max(0, start - keep):min(len(wav), end + keep)])
        finally:
            self._model.speaking_rate = 1.0
        if not pieces:
            raise AdapterError("EMPTY_AUDIO", f"model không ra tiếng: {req.text[:60]!r}")
        out = np.concatenate(pieces).astype(np.float32)
        if not np.all(np.isfinite(out)):
            raise AdapterError("TTS_FAILED", "MMS-TTS ra giá trị NaN/inf")
        peak = float(np.max(np.abs(out)))
        if peak > 0.99:
            out = out * (0.99 / peak)
        write_wav(req.out_path, out, sr)
        return TTSResult(
            wav_path=Path(req.out_path), duration=len(out) / sr, sample_rate=sr, control=req.control,
            speed=speed, target_duration=req.target_duration, seed=req.seed,
            meta={"adapter": self.name, "n_chunks": len(parts), "ref_ignored": req.ref is not None,
                  "text_read": " | ".join(parts)})


__all__ = ["FOREIGN_LETTERS", "MmsTtsVie", "accepts_speaking_rate"]
