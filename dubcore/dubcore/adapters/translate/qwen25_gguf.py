"""Adapter dịch qwen25_gguf: Qwen2.5-7B-Instruct bản GGUF Q4_K_M chạy bằng llama-cpp-python (venv gguf).

Dự phòng của qwen25_hf (oom_fallback của preset qwen25_hf, canon mục 10; cũng dùng khi bitsandbytes lỗi):
cùng prompt, cùng cách đọc câu trả lời, cùng address_suggest và shorten (ChatTranslator ở
dubcore.translate.llm), chỉ khác chỗ sinh câu trả lời. Không cần torch.

API đọc trong llama-cpp-python 0.3.36 của venv gguf (llama_cpp/llama.py):
  Llama(model_path, n_gpu_layers=-1|0, n_ctx, n_batch, n_threads, seed, chat_format=None, verbose)
      chat_format None: lấy chat template Jinja trong metadata GGUF (tokenizer.chat_template, ChatML của Qwen)
  create_chat_completion(messages, temperature, top_p, top_k, min_p, repeat_penalty, max_tokens, seed)
      -> {"choices": [{"message": {"content": ...}}], "usage": {...}}
Không dùng Llama.from_pretrained vì hàm này tải từ Hugging Face lúc chạy (trái nguyên tắc chỉ nhận đường dẫn
cục bộ).

File tách đôi (qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf): llama.cpp tự đọc các phần còn lại khi
model_path trỏ vào phần 00001 (metadata split.count); adapter kiểm trước đủ mọi phần để báo
MODEL_LOAD_FAILED rõ ràng thay cho lỗi của llama.cpp (docs/adr/0721).
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from dubcore.core.interfaces import AdapterBase, AdapterError, Stage, StageError
from dubcore.core.registry import register
from dubcore.translate import prompts
from dubcore.translate.llm import ChatTranslator, chat_capabilities
from dubcore.translate.story import DEFAULT_CHUNK_CHARS

log = logging.getLogger(__name__)

GGUF_MAGIC = b"GGUF"
SPLIT_RE = re.compile(r"^(?P<prefix>.+)-(?P<no>\d{5})-of-(?P<count>\d{5})\.gguf$")
VRAM_GPU_GB = 6.0             # ước tính của kế hoạch: 5–6 GB, mọi lớp trên GPU, n_ctx 8192 (chưa đo với 7B)


def split_parts(path: Path) -> list[Path]:
    """Mọi phần của một model GGUF tách file ("<tên>-00001-of-00002.gguf"); file đơn thì chỉ có chính nó."""
    m = SPLIT_RE.match(path.name)
    if m is None:
        return [path]
    count = int(m.group("count"))
    return [path.with_name(f"{m.group('prefix')}-{k:05d}-of-{count:05d}.gguf") for k in range(1, count + 1)]


@register(Stage.TRANSLATE, "qwen25_gguf", venv="gguf")
class Qwen25GGUF(ChatTranslator, AdapterBase):
    """Qwen2.5 Instruct GGUF qua llama.cpp; n_gpu_layers=-1 đặt mọi lớp lên GPU, 0 chạy hoàn toàn CPU."""

    def __init__(self, model_path: str, n_gpu_layers: int = -1, n_ctx: int = 8192, batch_lines: int = 20,
                 context_lines: int = 3, temperature: float = 0.3, max_new_tokens: int = 1024,
                 top_p: float = 0.8, top_k: int = 20, min_p: float = 0.0, repeat_penalty: float = 1.05,
                 seed: int | None = 1234, n_batch: int = 512, n_threads: int | None = None,
                 flash_attn: bool = False, verbose: bool = False,
                 story_chunk_chars: int = DEFAULT_CHUNK_CHARS) -> None:
        super().__init__(batch_lines=batch_lines, context_lines=context_lines, temperature=temperature,
                         max_new_tokens=max_new_tokens, story_chunk_chars=story_chunk_chars)
        if not model_path or not str(model_path).strip():
            raise AdapterError("INVALID_ADAPTER_PARAMS", "qwen25_gguf cần model_path (file .gguf)")
        if int(n_ctx) < 512 or int(n_batch) < 1 or (n_threads is not None and int(n_threads) < 1):
            raise AdapterError("INVALID_ADAPTER_PARAMS", "n_ctx >= 512, n_batch >= 1, n_threads >= 1")
        if not 0.0 < float(top_p) <= 1.0 or int(top_k) < 0 or not 0.0 <= float(min_p) < 1.0 \
                or float(repeat_penalty) <= 0:
            raise AdapterError("INVALID_ADAPTER_PARAMS", "top_p, top_k, min_p, repeat_penalty không hợp lệ")
        self.model_path = str(model_path)
        self.n_gpu_layers = int(n_gpu_layers)
        self.n_ctx = int(n_ctx)
        self.n_batch = int(n_batch)
        self.n_threads = None if n_threads is None else int(n_threads)
        self.top_p = float(top_p)
        self.top_k = int(top_k)
        self.min_p = float(min_p)
        self.repeat_penalty = float(repeat_penalty)
        self.seed = None if seed is None else int(seed)
        self.flash_attn = bool(flash_attn)
        self.verbose = bool(verbose)
        on_gpu = self.n_gpu_layers != 0
        self.capabilities = chat_capabilities(
            vram_gb=VRAM_GPU_GB if on_gpu else 0.0, needs_gpu=False,
            license="model Apache-2.0; llama-cpp-python MIT",
            notes=("Qwen2.5 Instruct GGUF Q4_K_M qua llama.cpp; dự phòng OOM của qwen25_hf. Dùng GPU khi có "
                   "(n_gpu_layers=-1), chạy được trên CPU (n_gpu_layers=0). Dịch theo lô có ngữ cảnh, "
                   "vi_max_chars, ma trận xưng hô; cài address_suggest và shorten."))
        self._llm: Any = None

    # ---- vòng đời ----

    def load(self) -> None:
        if self._llm is None:
            self.wrap_load(self._load)

    def _check_files(self) -> Path:
        path = Path(self.model_path)
        parts = split_parts(path)
        missing = [str(p) for p in parts if not p.is_file()]
        if missing:
            raise AdapterError("MODEL_LOAD_FAILED", f"thiếu file GGUF: {', '.join(missing)}", missing=missing)
        for part in parts:
            with open(part, "rb") as f:
                if f.read(4) != GGUF_MAGIC:
                    raise AdapterError("MODEL_LOAD_FAILED", f"{part} không phải file GGUF", path=str(part))
        return path

    def _load(self) -> None:
        path = self._check_files()
        from llama_cpp import Llama

        kwargs: dict[str, Any] = {"model_path": str(path), "n_gpu_layers": self.n_gpu_layers,
                                  "n_ctx": self.n_ctx, "n_batch": self.n_batch, "flash_attn": self.flash_attn,
                                  "verbose": self.verbose}
        if self.n_threads is not None:
            kwargs["n_threads"] = self.n_threads
        if self.seed is not None:
            kwargs["seed"] = self.seed
        llm = Llama(**kwargs)
        if not llm.metadata.get("tokenizer.chat_template"):
            llm.close()
            raise AdapterError("MODEL_LOAD_FAILED", f"{path.name} không có chat template (cần bản Instruct)")
        self._llm = llm
        log.info("qwen25_gguf: nạp %s (%d phần), n_gpu_layers %d, n_ctx %d", path.name,
                 len(split_parts(path)), self.n_gpu_layers, self.n_ctx)

    def unload(self) -> None:
        llm, self._llm = self._llm, None
        if llm is not None:
            try:
                llm.close()                   # giải phóng model, context và VRAM của llama.cpp ngay
            except Exception as e:            # noqa: BLE001 - unload không được ném lỗi
                log.warning("qwen25_gguf: đóng llama.cpp lỗi: %s", e)

    # ---- ChatTranslator ----

    def chat(self, messages: list[prompts.Message], *, max_new_tokens: int, temperature: float) -> str:
        if self._llm is None:
            raise AdapterError("MODEL_NOT_LOADED", "qwen25_gguf chưa load()")
        # Bỏ phần prompt llama-cpp-python giữ lại từ lần gọi trước: đánh giá lại cả prompt thì logits không
        # phụ thuộc lần gọi trước, nên cùng prompt cùng seed ra cùng câu trả lời (chạy lại tái lập được).
        self._llm.reset()
        try:
            resp = self._llm.create_chat_completion(
                messages=list(messages), max_tokens=int(max_new_tokens), temperature=float(temperature),
                top_p=self.top_p, top_k=self.top_k, min_p=self.min_p, repeat_penalty=self.repeat_penalty,
                seed=self.seed)
        except ValueError as e:                # "Requested tokens (...) exceed context window of ..."
            raise StageError("STAGE_FAILED", f"qwen25_gguf: {e}", adapter_code="CONTEXT_OVERFLOW",
                             n_ctx=self.n_ctx) from e
        choice = (resp.get("choices") or [{}])[0]
        return str((choice.get("message") or {}).get("content") or "").strip()


__all__ = ["Qwen25GGUF", "split_parts"]
