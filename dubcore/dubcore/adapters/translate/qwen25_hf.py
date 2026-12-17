"""Adapter dịch qwen25_hf: Qwen2.5-7B-Instruct qua transformers, nén NF4 bằng bitsandbytes lúc nạp (venv llm).

Bộ dịch chính của kế hoạch (mục "Adapter dự kiến"): dịch theo lô có ngữ cảnh, theo vi_max_chars và ma trận
xưng hô, cùng hai tác vụ address_suggest và shorten. Toàn bộ prompt, cách đọc câu trả lời, hỏi lại khi thiếu
câu nằm ở ChatTranslator (dubcore.translate.llm); adapter này chỉ nạp model và cài chat().

API đọc trong transformers 4.57.6 của venv llm (docs/dev/envs.md):
  BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float16,
                     bnb_4bit_use_double_quant=True)    mặc định bnb_4bit_quant_type là "fp4" nên phải đặt rõ
  AutoModelForCausalLM.from_pretrained(path, quantization_config=..., dtype=..., device_map={"": device},
                                       local_files_only=True)   dùng dtype= thay torch_dtype= (bản 4.57)
  tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)   ChatML của Qwen
  model.generate(..., do_sample, temperature, top_p, top_k, repetition_penalty, max_new_tokens)

Thiết bị (docs/adr/0720): device "auto" chọn cuda khi torch thấy GPU, không thì cpu. bitsandbytes 0.50 chạy
được NF4 trên CPU nhưng chậm khoảng 100 lần (đo: Qwen2.5-0.5B sinh 30 token mất hơn 2 phút), nên trên CPU
adapter nạp trọng số không nén (float32) và ghi cảnh báo; quant chỉ có tác dụng trên GPU.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from dubcore.core.interfaces import AdapterBase, AdapterError, Stage, free_cuda
from dubcore.core.registry import register
from dubcore.translate import prompts
from dubcore.translate.llm import ChatTranslator, chat_capabilities
from dubcore.translate.story import DEFAULT_CHUNK_CHARS

log = logging.getLogger(__name__)

QUANTS = ("nf4", "int8", "none")
DEVICES = ("auto", "cuda", "cpu")
DTYPES = ("auto", "float16", "bfloat16", "float32")
VRAM_NF4_GB = 6.0             # ước tính của kế hoạch cho 7B NF4 + KV cache lô 20 câu (chưa đo với 7B)


def _check_device(device: str) -> str:
    dev = str(device or "").strip().lower()
    if dev not in DEVICES and not dev.startswith("cuda:"):
        raise AdapterError("INVALID_ADAPTER_PARAMS",
                           f"device phải là auto, cuda, cuda:N hoặc cpu, không phải {device!r}")
    return dev


def _check_threads(cpu_threads: int | None) -> int | None:
    if cpu_threads is None:
        return None
    if int(cpu_threads) < 1:
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"cpu_threads phải >= 1, không phải {cpu_threads!r}")
    return int(cpu_threads)


@register(Stage.TRANSLATE, "qwen25_hf", venv="llm")
class Qwen25HF(ChatTranslator, AdapterBase):
    """Qwen2.5 Instruct (mặc định 7B) nạp bằng transformers; NF4 bitsandbytes trên GPU."""

    def __init__(self, model: str, quant: str = "nf4", batch_lines: int = 20, context_lines: int = 3,
                 temperature: float = 0.3, max_new_tokens: int = 1024, device: str = "auto",
                 dtype: str = "auto", top_p: float = 0.8, top_k: int = 20, repetition_penalty: float = 1.05,
                 seed: int | None = 1234, cpu_threads: int | None = None,
                 story_chunk_chars: int = DEFAULT_CHUNK_CHARS) -> None:
        super().__init__(batch_lines=batch_lines, context_lines=context_lines, temperature=temperature,
                         max_new_tokens=max_new_tokens, story_chunk_chars=story_chunk_chars)
        if not model or not str(model).strip():
            raise AdapterError("INVALID_ADAPTER_PARAMS", "qwen25_hf cần đường dẫn model")
        if quant not in QUANTS:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"quant phải là một trong {QUANTS}, không phải "
                               f"{quant!r}")
        if dtype not in DTYPES:
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"dtype phải là một trong {DTYPES}, không phải {dtype!r}")
        if not 0.0 < float(top_p) <= 1.0 or int(top_k) < 0 or float(repetition_penalty) <= 0:
            raise AdapterError("INVALID_ADAPTER_PARAMS", "top_p, top_k, repetition_penalty không hợp lệ")
        self.model = str(model)
        self.quant = quant
        self.device = _check_device(device)
        self.dtype = dtype
        self.top_p = float(top_p)
        self.top_k = int(top_k)
        self.repetition_penalty = float(repetition_penalty)
        self.seed = None if seed is None else int(seed)
        self.cpu_threads = _check_threads(cpu_threads)
        on_gpu = self.device != "cpu"
        self.capabilities = chat_capabilities(
            vram_gb=VRAM_NF4_GB if on_gpu else 0.0, needs_gpu=on_gpu,
            license="Apache-2.0 (Qwen2.5-7B-Instruct, không gated)",
            notes=("Qwen2.5 Instruct qua transformers; GPU nạp NF4 (bitsandbytes, double quant, compute "
                   "fp16), CPU nạp float32 không nén. Dịch theo lô có ngữ cảnh, vi_max_chars, ma trận xưng "
                   "hô; cài address_suggest và shorten."))
        self._model: Any = None
        self._tok: Any = None
        self._device: str | None = None       # thiết bị thật sau khi nạp

    # ---- vòng đời ----

    def load(self) -> None:
        if self._model is None:
            self.wrap_load(self._load)        # lỗi nạp -> MODEL_LOAD_FAILED; OOM giữ nguyên (mã thoát 10)

    def _resolve_device(self, torch: Any) -> str:
        if self.device == "auto":
            return "cuda" if torch.cuda.is_available() else "cpu"
        if self.device.startswith("cuda") and not torch.cuda.is_available():
            raise AdapterError("MODEL_LOAD_FAILED", f"qwen25_hf đặt device {self.device} nhưng không có CUDA")
        return self.device

    def _load(self) -> None:
        path = Path(self.model)
        if not (path / "config.json").is_file():
            raise AdapterError("MODEL_LOAD_FAILED", f"không có model Qwen ở {path} (thiếu config.json)",
                               path=str(path))
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

        device = self._resolve_device(torch)
        on_gpu = device.startswith("cuda")
        if not on_gpu and self.cpu_threads:   # máy dùng chung: giới hạn luồng tránh tranh CPU (docs/adr/0724)
            torch.set_num_threads(self.cpu_threads)
        dtype = {"float16": torch.float16, "bfloat16": torch.bfloat16, "float32": torch.float32}.get(
            self.dtype, torch.float16 if on_gpu else torch.float32)
        kwargs: dict[str, Any] = {"local_files_only": True, "low_cpu_mem_usage": True,
                                  "device_map": {"": device}, "dtype": dtype}
        if on_gpu and self.quant == "nf4":
            kwargs["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=dtype,
                bnb_4bit_use_double_quant=True)
        elif on_gpu and self.quant == "int8":
            kwargs["quantization_config"] = BitsAndBytesConfig(load_in_8bit=True)
        elif not on_gpu and self.quant != "none":
            log.warning("qwen25_hf chạy CPU: bỏ nén %s (bitsandbytes trên CPU quá chậm), nạp %s", self.quant,
                        str(dtype).replace("torch.", ""))
        tok = AutoTokenizer.from_pretrained(str(path), local_files_only=True)
        if getattr(tok, "chat_template", None) in (None, ""):
            raise AdapterError("MODEL_LOAD_FAILED",
                               f"tokenizer ở {path} không có chat template (cần bản Instruct)")
        model = AutoModelForCausalLM.from_pretrained(str(path), **kwargs)
        model.eval()
        self._tok, self._model, self._device = tok, model, device
        log.info("qwen25_hf: nạp %s trên %s (quant %s)", path.name, device,
                 self.quant if on_gpu else "none")

    def unload(self) -> None:
        self._model = None
        self._tok = None
        self._device = None
        free_cuda()

    # ---- ChatTranslator ----

    def chat(self, messages: list[prompts.Message], *, max_new_tokens: int, temperature: float) -> str:
        if self._model is None or self._tok is None:
            raise AdapterError("MODEL_NOT_LOADED", "qwen25_hf chưa load()")
        import torch

        text = self._tok.apply_chat_template(list(messages), tokenize=False, add_generation_prompt=True)
        enc = self._tok(text, return_tensors="pt").to(self._model.device)
        n_in = int(enc["input_ids"].shape[1])
        if self.seed is not None:             # cùng prompt, cùng seed ra cùng bản dịch (tái lập được)
            torch.manual_seed(self.seed)
        sample = float(temperature) > 0
        gen: dict[str, Any] = {"max_new_tokens": int(max_new_tokens), "do_sample": sample,
                               "repetition_penalty": self.repetition_penalty,
                               "pad_token_id": self._tok.pad_token_id or self._tok.eos_token_id}
        if sample:
            gen.update(temperature=float(temperature), top_p=self.top_p, top_k=self.top_k)
        else:                                 # tắt tham số lấy mẫu của generation_config để khỏi cảnh báo
            gen.update(temperature=None, top_p=None, top_k=None)
        with torch.inference_mode():
            out = self._model.generate(**enc, **gen)
        return str(self._tok.decode(out[0][n_in:], skip_special_tokens=True)).strip()


__all__ = ["Qwen25HF"]
