"""Lớp cha cho adapter dịch dạng LLM chat (qwen25_hf, qwen25_gguf): cài sẵn translate, shorten,
suggest_address (AddressSuggester của code khung) và generate (Hợp đồng API) trên một hàm chat().

Adapter chỉ cần nạp model trong load() và cài chat(messages, max_new_tokens=..., temperature=...) -> str,
ví dụ:

    @register("translate", "qwen25_hf", venv="llm")
    class Qwen25HF(ChatTranslator, AdapterBase):
        def __init__(self, model: str, quant: str = "nf4", batch_lines: int = 20, context_lines: int = 3,
                     temperature: float = 0.3, max_new_tokens: int = 1024, device: str = "cuda") -> None:
            super().__init__(batch_lines=batch_lines, context_lines=context_lines,
                             temperature=temperature, max_new_tokens=max_new_tokens)
            self.capabilities = chat_capabilities(vram_gb=6.0, needs_gpu=True, license="Apache-2.0")
            ...
        def chat(self, messages, *, max_new_tokens, temperature): ...   # apply_chat_template + generate

Prompt và cách đọc câu trả lời ở dubcore.translate.prompts. Câu trả lời thiếu hoặc sai dạng được hỏi lại
một lần cho đúng những câu thiếu, rồi dịch riêng từng câu; câu vẫn rỗng hoặc còn chữ Hán thì báo lỗi
(StageError STAGE_FAILED, details.adapter_code TRANSLATION_FAILED). address_suggest: JSON sai dạng thì hỏi
lại một lần rồi để trống phần đó cho luật lùi của dubcore.translate.address.suggest_address.
"""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import replace
from typing import Callable, Mapping, Sequence, TypeVar

from dubcore.core.interfaces import (
    AdapterError,
    AddressSuggestion,
    ProgressFn,
    StageError,
    TranslateCapabilities,
    TranslateItem,
)
from dubcore.translate import prompts
from dubcore.translate.address import fallback_addressee, label_or_all
from dubcore.translate.api import ContextLine, TranslateContext

log = logging.getLogger(__name__)

T = TypeVar("T")
TOKENS_PER_LINE = 64              # ngân sách token sinh cho mỗi câu (lời Việt ~ 46 ký tự cộng khoá JSON)
TOKENS_BASE = 64
SUGGEST_OVERLAP = 2               # cửa sổ suy người nghe chồng 2 câu (mục Giao diện nội bộ)


def chat_capabilities(*, vram_gb: float = 0.0, needs_gpu: bool = False, license: str = "unknown",
                      languages: frozenset[str] = frozenset({"en", "zh"}), notes: str = "",
                      vram_measured: bool = False) -> TranslateCapabilities:
    """Capabilities chung của adapter LLM: dịch theo lô có ngữ cảnh, theo vi_max_chars và ma trận xưng hô."""
    return TranslateCapabilities(languages=languages, vram_gb=vram_gb, vram_measured=vram_measured,
                                 needs_gpu=needs_gpu, license=license, notes=notes,
                                 target_languages=frozenset({"vi"}), uses_context=True,
                                 respects_max_chars=True, uses_address=True)


def sliding(items: Sequence[T], window: int, overlap: int = SUGGEST_OVERLAP) -> list[list[T]]:
    """Cửa sổ trượt window phần tử, hai cửa sổ liền nhau chồng overlap phần tử."""
    window = max(1, window)
    step = max(1, window - max(0, min(overlap, window - 1)))
    out: list[list[T]] = []
    for start in range(0, len(items), step):
        out.append(list(items[start:start + window]))
        if start + window >= len(items):
            break
    return out


def _null_progress(_fraction: float, _message: str | None = None) -> None:
    """Không báo tiến độ."""


def _label_parser(ids: Sequence[int]) -> Callable[[str], dict[int, str] | None]:
    """Hàm đọc câu trả lời suy người nghe của một cửa sổ (chỉ nhận id của cửa sổ đó)."""
    def parse(text: str) -> dict[int, str] | None:
        return prompts.parse_label_map(text, ids, label_or_all)
    return parse


class ChatTranslator:
    """Phần dùng chung của adapter dịch LLM. Lớp con đặt self.capabilities (chat_capabilities()) và
    cài chat()."""

    capabilities: TranslateCapabilities

    def __init__(self, *, batch_lines: int = 20, context_lines: int = 3, temperature: float = 0.3,
                 max_new_tokens: int = 1024) -> None:
        self.batch_lines = max(1, int(batch_lines))
        self.context_lines = max(0, int(context_lines))
        self.temperature = float(temperature)
        self.max_new_tokens = max(32, int(max_new_tokens))

    # ---- lớp con cài ----

    def chat(self, messages: list[prompts.Message], *, max_new_tokens: int, temperature: float) -> str:
        """Một lượt chat: danh sách tin nhắn -> văn bản trả lời của model."""
        raise NotImplementedError

    # ---- Hợp đồng API: lời gọi tự do ----

    def generate(self, prompt: str, max_new_tokens: int = 512) -> str:
        return self.chat([{"role": "user", "content": prompt}], max_new_tokens=max_new_tokens,
                         temperature=self.temperature)

    # ---- Translator ----

    def _budget(self, n_lines: int) -> int:
        return min(self.max_new_tokens, TOKENS_BASE + TOKENS_PER_LINE * max(1, n_lines))

    def _chunk_ctx(self, ctx: TranslateContext, items: Sequence[TranslateItem], done: Mapping[int, str],
                   start: int, end: int) -> TranslateContext:
        """Ngữ cảnh của một đoạn con: câu trước lấy từ đoạn trước (kèm bản dịch vừa có) hoặc ctx.before; câu
        sau lấy từ đoạn sau hoặc ctx.after; cắt theo context_lines của adapter."""
        n = self.context_lines
        before: list[ContextLine] = list(ctx.before)
        for it in items[:start]:
            before.append(ContextLine(id=it.id, speaker=it.speaker, text=it.text, vi=done.get(it.id)))
        after: list[ContextLine] = [ContextLine(id=it.id, speaker=it.speaker, text=it.text, vi=None)
                                    for it in items[end:]]
        after += list(ctx.after)
        return replace(ctx, before=before[-n:] if n else [], after=after[:n] if n else [],
                       notes=list(ctx.notes))

    @staticmethod
    def _valid(text: str | None) -> bool:
        """Câu trả lời dùng được: không rỗng, không còn chữ Hán, không phải phần mô tả của prompt bị chép
        lại."""
        return bool(text) and not prompts.has_han(text or "") and not prompts.looks_like_echo(text or "")

    def translate(self, items: Sequence[TranslateItem], src_lang: str,
                  glossary: Sequence[tuple[str, str]], progress: ProgressFn = _null_progress, *,
                  context: TranslateContext | None = None) -> list[str]:
        langs = self.capabilities.languages
        if langs and src_lang not in langs:   # mục Kiểm thử chung: ngôn ngữ ngoài languages báo lỗi có mã
            raise AdapterError("LANGUAGE_NOT_SUPPORTED", f"{getattr(self, 'name', '') or 'LLM'} không dịch "
                               f"{src_lang}", source_lang=src_lang)
        ctx = context or TranslateContext()
        items = list(items)
        done: dict[int, str] = {}
        for start in range(0, len(items), self.batch_lines):
            chunk = items[start:start + self.batch_lines]
            cctx = self._chunk_ctx(ctx, items, done, start, start + len(chunk))
            done.update(self._translate_chunk(chunk, src_lang, glossary, cctx))
            n = min(len(items), start + len(chunk))
            progress(n / max(1, len(items)), f"Đã dịch {n}/{len(items)} câu")
        return [done[it.id] for it in items]

    def _translate_chunk(self, chunk: Sequence[TranslateItem], src_lang: str,
                         glossary: Sequence[tuple[str, str]], ctx: TranslateContext) -> dict[int, str]:
        ids = [it.id for it in chunk]
        text = self.chat(prompts.translate_messages(chunk, src_lang, glossary, ctx),
                         max_new_tokens=self._budget(len(chunk)), temperature=self.temperature)
        got = {k: v for k, v in prompts.parse_id_map(text, ids).items() if self._valid(v)}
        missing = [it for it in chunk if it.id not in got]
        if missing and len(chunk) > 1:
            log.warning("LLM thiếu %d/%d câu trong lô, hỏi lại một lần", len(missing), len(chunk))
            retry_ctx = replace(ctx, notes=[*ctx.notes,
                                            "Lần trước thiếu câu hoặc sai định dạng; trả đủ mọi khoá."])
            text = self.chat(prompts.translate_messages(missing, src_lang, glossary, retry_ctx),
                             max_new_tokens=self._budget(len(missing)), temperature=self.temperature)
            got.update({k: v for k, v in prompts.parse_id_map(text, [it.id for it in missing]).items()
                        if self._valid(v)})
            missing = [it for it in chunk if it.id not in got]
        for it in missing:                         # dịch riêng từng câu còn thiếu, tối đa hai lần
            for attempt in range(2):
                notes = list(ctx.notes)
                if attempt:
                    notes.append("Chỉ trả lời câu thoại tiếng Việt đã dịch: không còn chữ Hán, không để "
                                 "trống, không chép lại phần mô tả.")
                one_ctx = replace(ctx, notes=notes)
                text = self.chat(prompts.single_line_messages(it, src_lang, glossary, one_ctx),
                                 max_new_tokens=self._budget(1), temperature=self.temperature)
                value = prompts.parse_id_map(text, [it.id]).get(it.id)
                if self._valid(value):
                    got[it.id] = value or ""
                    break
            else:
                raise StageError("STAGE_FAILED", f"LLM không dịch được câu seg_{it.id:05d}",
                                 {"adapter_code": "TRANSLATION_FAILED", "segment_id": f"seg_{it.id:05d}"})
        return got

    # ---- AddressSuggester ----

    def shorten(self, items: Sequence[TranslateItem], current_vi: Sequence[str],
                progress: ProgressFn = _null_progress, *,
                context: TranslateContext | None = None) -> list[str]:
        """Viết lại lời Việt ngắn hơn, giữ từ gọi/tự xưng (thuật ngữ lấy ở context.glossary). Câu LLM
        không trả được thì giữ lời hiện tại (người gọi so độ dài để biết đã rút gọn chưa)."""
        ctx = context or TranslateContext()
        items, current = list(items), list(current_vi)
        out = list(current)
        for start in range(0, len(items), self.batch_lines):
            chunk, cur = items[start:start + self.batch_lines], current[start:start + self.batch_lines]
            n = self.context_lines
            cctx = replace(ctx, before=ctx.before[-n:] if n else [], after=ctx.after[:n] if n else [])
            text = self.chat(prompts.shorten_messages(chunk, cur, ctx.glossary, cctx),
                             max_new_tokens=self._budget(len(chunk)), temperature=self.temperature)
            got = prompts.parse_id_map(text, [it.id for it in chunk])
            for k, it in enumerate(chunk):
                value = got.get(it.id)
                if self._valid(value):
                    out[start + k] = value or ""
            n = min(len(items), start + len(chunk))
            progress(n / max(1, len(items)), f"Đã rút gọn {n}/{len(items)} câu")
        return out

    def _ask_json(self, messages: list[prompts.Message], parse: Callable[[str], T | None],
                  max_new_tokens: int) -> T | None:
        """Hỏi LLM, đọc JSON; sai dạng thì hỏi lại một lần (kèm câu trả lời trước), vẫn sai thì None."""
        text = self.chat(messages, max_new_tokens=max_new_tokens, temperature=self.temperature)
        value = parse(text)
        if value is not None:
            return value
        log.warning("LLM trả JSON sai dạng, hỏi lại một lần")
        retry = [*messages, {"role": "assistant", "content": text[:2000]}, prompts.retry_json_message()]
        return parse(self.chat(retry, max_new_tokens=max_new_tokens, temperature=self.temperature))

    def suggest_address(self, items: Sequence[TranslateItem], speakers: Sequence[str], src_lang: str,
                        progress: ProgressFn = _null_progress, *,
                        context: TranslateContext | None = None) -> AddressSuggestion:
        """Suy người nghe theo cửa sổ (chồng 2 câu), quan hệ một lượt cho cả phim, rồi từ gọi cho từng cặp có
        câu. Phần nào LLM trả sai dạng hai lần thì để trống cho luật lùi."""
        ctx = context or TranslateContext()
        items = [it for it in items if it.speaker]
        labels = list(speakers)
        windows = sliding(items, ctx.window or 8, SUGGEST_OVERLAP)
        addressee: dict[int, str] = {}
        for k, win in enumerate(windows):
            ids = [it.id for it in win]
            got = self._ask_json(prompts.addressee_messages(win, labels, src_lang, ctx), _label_parser(ids),
                                 self._budget(len(win)) // 2 + 32)
            for sid, lab in (got or {}).items():
                speaker = next(it.speaker for it in win if it.id == sid)
                if lab != speaker and (lab in labels or lab == "all"):
                    addressee[sid] = lab
            progress(0.6 * (k + 1) / max(1, len(windows)), "Phân tích quan hệ giữa các nhân vật")
        rules = fallback_addressee([{"id": it.id, "speaker": it.speaker, "text": it.text, "start": n}
                                    for n, it in enumerate(items)])
        final = {it.id: addressee.get(it.id) or rules[it.id] for it in items}
        with_listener = [TranslateItem(id=it.id, text=it.text, max_chars=it.max_chars, speaker=it.speaker,
                                       addressee=final[it.id]) for it in items]
        relation = self._ask_json(prompts.relation_messages(with_listener, labels, src_lang, ctx),
                                  lambda t: prompts.parse_relations(t, labels), 96 * max(1, len(labels)) + 64)
        relation = relation or {}
        progress(0.75, "Gợi ý cách xưng hô")
        counts = Counter((str(it.speaker), final[it.id]) for it in items)
        samples: dict[tuple[str, str], list[str]] = {}
        for it in sorted(items, key=lambda x: len(x.text), reverse=True):
            pair = (str(it.speaker), final[it.id])
            if len(samples.setdefault(pair, [])) < prompts.TERM_SAMPLES_PER_PAIR:
                samples[pair].append(it.text)
        pairs = {p: samples.get(p, []) for p in sorted(counts, key=lambda p: (-counts[p], p))}
        terms: dict[tuple[str, str], str] = {}
        if pairs:
            rel_for_prompt = {
                lab: relation.get(lab) or {"gender": (ctx.speakers.get(lab) or {}).get("gender")}
                for lab in labels}
            got_terms = self._ask_json(prompts.term_messages(pairs, counts, rel_for_prompt, ctx),
                                       lambda t: prompts.parse_terms(t, list(pairs)),
                                       24 * len(pairs) + 64)
            terms = dict(got_terms or {})
        progress(1.0, "Gợi ý cách xưng hô")
        return AddressSuggestion(addressee=addressee, relation=relation, terms=terms, self_terms={})


__all__ = ["SUGGEST_OVERLAP", "ChatTranslator", "chat_capabilities", "sliding"]
