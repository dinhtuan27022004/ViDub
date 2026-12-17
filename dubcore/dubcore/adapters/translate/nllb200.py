"""Adapter dịch nllb200: facebook/nllb-200-distilled-600M qua transformers (venv llm).

Mốc so sánh BLEU/chrF/COMET và bộ dịch của profile cpu_debug (mục "Adapter dự kiến"): dịch từng câu riêng lẻ,
không ngữ cảnh, không theo vi_max_chars, không dùng ma trận xưng hô (uses_address=False: hậu kiểm xưng hô của
khâu vẫn chạy và gắn address_mismatch). Không cài AddressSuggester: address_suggest và shorten của job chọn
nllb200 chạy bằng adapter mặc định của máy chủ (dubcore.translate.stage._suggester).

API đọc trong transformers 4.57.6 của venv llm:
  AutoTokenizer.from_pretrained(path, src_lang="eng_Latn")   NllbTokenizerFast; đổi tokenizer.src_lang theo lô
  AutoModelForSeq2SeqLM.from_pretrained(path, dtype=..., local_files_only=True)
  model.generate(**enc, forced_bos_token_id=tokenizer.convert_tokens_to_ids("vie_Latn"), num_beams,
                 max_length)
Model card: tối đa 512 token mỗi câu vào, chỉ dùng cho nghiên cứu (CC-BY-NC-4.0).

Câu được dịch theo lô batch_size câu (một lần generate, đệm cùng độ dài) để tận dụng GPU; lô xếp theo độ dài
câu để ít đệm. Thuật ngữ glossary (docs/adr/0722): NLLB không nhận chỉ dẫn, nên thuật ngữ nguồn có trong câu
được thay sẵn bằng bản dịch đã chốt trước khi dịch (tên riêng chữ Latin được NLLB chép nguyên); câu dịch vẫn
thiếu thuật ngữ thì dịch lại câu gốc không thay để so, giữ bản nào có thuật ngữ.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Mapping, Sequence

from dubcore.core.interfaces import (
    AdapterBase,
    AdapterError,
    ProgressFn,
    Stage,
    TranslateCapabilities,
    TranslateItem,
    free_cuda,
)
from dubcore.core.registry import register
from dubcore.translate.prompts import clean_text, has_han

log = logging.getLogger(__name__)

DEFAULT_SRC_CODES: dict[str, str] = {"en": "eng_Latn", "zh": "zho_Hans"}
MAX_INPUT_TOKENS = 512        # giới hạn của model card
DEVICES = ("auto", "cuda", "cpu")
VRAM_GPU_GB = 2.0             # ước tính của kế hoạch (600M tham số, fp16), chưa đo


def _null(_fraction: float, _message: str | None = None) -> None:
    """ProgressFn không làm gì."""


def apply_glossary(text: str, glossary: Sequence[tuple[str, str]]) -> tuple[str, list[str]]:
    """Thay thuật ngữ nguồn có trong câu bằng bản dịch đã chốt (thuật ngữ dài thay trước để "老张三" không bị
    "老张" cắt). Trả (câu đã thay, các bản dịch phải có trong câu Việt)."""
    pairs = sorted(((s, v) for s, v in glossary if s and v), key=lambda p: len(p[0]), reverse=True)
    wanted: list[str] = []
    for src, vi in pairs:
        if src in text:
            text = text.replace(src, vi)
            wanted.append(vi)
    return text, wanted


def has_terms(vi: str, terms: Sequence[str]) -> bool:
    low = vi.casefold()
    return all(t.casefold() in low for t in terms)


@register(Stage.TRANSLATE, "nllb200", venv="llm")
class NLLB200(AdapterBase):
    """NLLB-200 distilled 600M: dịch từng câu en/zh -> vi, theo lô batch_size câu."""

    def __init__(self, model: str, src_codes: Mapping[str, str] | None = None, tgt_code: str = "vie_Latn",
                 num_beams: int = 4, max_length: int = 256, batch_size: int = 16, device: str = "auto",
                 dtype: str = "auto", cpu_threads: int | None = None) -> None:
        if not model or not str(model).strip():
            raise AdapterError("INVALID_ADAPTER_PARAMS", "nllb200 cần đường dẫn model")
        codes = dict(DEFAULT_SRC_CODES if src_codes is None else src_codes)
        if not codes or not all(isinstance(k, str) and len(k) == 2 and isinstance(v, str) and "_" in v
                                for k, v in codes.items()):
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"src_codes phải dạng {{en: eng_Latn}}, không phải {codes}")
        if not isinstance(tgt_code, str) or "_" not in tgt_code:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"tgt_code không hợp lệ: {tgt_code!r}")
        if int(num_beams) < 1 or int(max_length) < 8 or int(batch_size) < 1:
            raise AdapterError("INVALID_ADAPTER_PARAMS", "num_beams >= 1, max_length >= 8, batch_size >= 1")
        dev = str(device or "").strip().lower()
        if dev not in DEVICES and not dev.startswith("cuda:"):
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"device phải là auto, cuda, cuda:N hoặc cpu: {device!r}")
        if dtype not in ("auto", "float16", "bfloat16", "float32"):
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"dtype không hợp lệ: {dtype!r}")
        if cpu_threads is not None and int(cpu_threads) < 1:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"cpu_threads phải >= 1: {cpu_threads!r}")
        self.cpu_threads = None if cpu_threads is None else int(cpu_threads)
        self.model = str(model)
        self.src_codes = codes
        self.tgt_code = tgt_code
        self.num_beams = int(num_beams)
        self.max_length = int(max_length)
        self.batch_size = int(batch_size)
        self.device = dev
        self.dtype = dtype
        on_gpu = dev != "cpu"
        self.capabilities = TranslateCapabilities(
            languages=frozenset(codes), vram_gb=VRAM_GPU_GB if on_gpu else 0.0, needs_gpu=False,
            license="CC-BY-NC-4.0 (chỉ dùng nghiên cứu, không thương mại)",
            notes=("NLLB-200 distilled 600M: dịch từng câu, không ngữ cảnh, không theo vi_max_chars, không "
                   "dùng ma trận xưng hô; mốc so sánh BLEU/chrF/COMET và bộ dịch của profile cpu_debug. Dùng "
                   "GPU khi có, chạy được trên CPU."),
            target_languages=frozenset({"vi"}), uses_context=False,
            respects_max_chars=False, uses_address=False)
        self._model: Any = None
        self._tok: Any = None
        self._tgt_id: int | None = None

    # ---- vòng đời ----

    def load(self) -> None:
        if self._model is None:
            self.wrap_load(self._load)

    def _load(self) -> None:
        path = Path(self.model)
        if not (path / "config.json").is_file():
            raise AdapterError("MODEL_LOAD_FAILED", f"không có model NLLB ở {path} (thiếu config.json)",
                               path=str(path))
        import torch
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

        if self.device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        elif self.device.startswith("cuda") and not torch.cuda.is_available():
            raise AdapterError("MODEL_LOAD_FAILED", f"nllb200 đặt device {self.device} nhưng không có CUDA")
        else:
            device = self.device
        if not device.startswith("cuda") and self.cpu_threads:   # docs/adr/0724
            torch.set_num_threads(self.cpu_threads)
        dtype = {"float16": torch.float16, "bfloat16": torch.bfloat16, "float32": torch.float32}.get(
            self.dtype, torch.float16 if device.startswith("cuda") else torch.float32)
        tok = AutoTokenizer.from_pretrained(str(path), local_files_only=True)
        unk = tok.unk_token_id
        bad = [c for c in [*self.src_codes.values(), self.tgt_code]
               if tok.convert_tokens_to_ids(c) in (None, unk)]
        if bad:
            raise AdapterError("MODEL_LOAD_FAILED", f"tokenizer NLLB không có mã ngôn ngữ {bad}", codes=bad)
        model = AutoModelForSeq2SeqLM.from_pretrained(str(path), dtype=dtype, local_files_only=True,
                                                      low_cpu_mem_usage=True)
        model.to(device)
        model.eval()
        self._tok, self._model = tok, model
        self._tgt_id = int(tok.convert_tokens_to_ids(self.tgt_code))
        log.info("nllb200: nạp %s trên %s (%s)", path.name, device, str(dtype).replace("torch.", ""))

    def unload(self) -> None:
        self._model = None
        self._tok = None
        self._tgt_id = None
        free_cuda()

    # ---- Translator ----

    def translate(self, items: Sequence[TranslateItem], src_lang: str, glossary: Sequence[tuple[str, str]],
                  progress: ProgressFn = _null) -> list[str]:
        if self._model is None:
            raise AdapterError("MODEL_NOT_LOADED", "nllb200 chưa load()")
        if src_lang not in self.src_codes:
            raise AdapterError("LANGUAGE_NOT_SUPPORTED", f"nllb200 không dịch {src_lang}",
                               source_lang=src_lang)
        items = list(items)
        total = len(items)
        out: list[str] = [""] * total
        prepared = [apply_glossary(str(it.text or "").strip(), glossary) for it in items]
        todo = sorted((k for k in range(total) if prepared[k][0]), key=lambda k: len(prepared[k][0]))
        done = total - len(todo)                     # câu gốc rỗng giữ "" (khâu tự báo EMPTY_TRANSLATION)
        for b in range(0, len(todo), self.batch_size):
            ks = todo[b:b + self.batch_size]
            for k, vi in zip(ks, self._generate([prepared[k][0] for k in ks], src_lang)):
                out[k] = vi
            done += len(ks)
            progress(done / max(1, total), f"Đã dịch {done}/{total} câu")
        self._repair(items, prepared, out, src_lang)
        return out

    def _repair(self, items: Sequence[TranslateItem], prepared: Sequence[tuple[str, list[str]]],
                out: list[str], src_lang: str) -> None:
        """Câu còn chữ Hán hoặc thiếu thuật ngữ: dịch lại riêng (beam rộng hơn, cấm lặp), giữ bản tốt hơn."""
        for k, it in enumerate(items):
            text, terms = prepared[k]
            if not text or (not has_han(out[k]) and has_terms(out[k], terms)):
                continue
            candidates = [out[k], *self._generate([text], src_lang, num_beams=max(self.num_beams, 6),
                                                 no_repeat_ngram_size=3)]
            if terms:
                candidates += self._generate([str(it.text or "").strip()], src_lang)

            out[k] = max(candidates, key=lambda vi, t=terms, n=text: (
                int(bool(vi) and not has_han(vi)), int(has_terms(vi, t)), -abs(len(vi) - len(n))))

    def _generate(self, texts: Sequence[str], src_lang: str, **overrides: Any) -> list[str]:
        """Dịch một lô câu (đã thay thuật ngữ) bằng một lần model.generate. Không đặt tên generate: theo
        Giao diện nội bộ, adapter không có generate (lời gọi tự do của LLM) thì tác vụ dùng adapter qwen mặc
        định."""
        if self._model is None or self._tok is None:
            raise AdapterError("MODEL_NOT_LOADED", "nllb200 chưa load()")
        import torch

        self._tok.src_lang = self.src_codes[src_lang]
        enc = self._tok(list(texts), return_tensors="pt", padding=True, truncation=True,
                        max_length=MAX_INPUT_TOKENS).to(self._model.device)
        gen: dict[str, Any] = {"forced_bos_token_id": self._tgt_id, "num_beams": self.num_beams,
                               "max_length": self.max_length, "do_sample": False}
        gen.update(overrides)
        with torch.inference_mode():
            ids = self._model.generate(**enc, **gen)
        return [clean_text(t) for t in self._tok.batch_decode(ids, skip_special_tokens=True)]


__all__ = ["NLLB200", "apply_glossary", "has_terms"]
