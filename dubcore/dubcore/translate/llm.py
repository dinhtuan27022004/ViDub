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

read_story (docs/adr/1011): đọc cả kịch bản trong một lượt khi vừa story_chunk_chars ký tự (llm_api mặc định
60000, Qwen cục bộ 6000 cho ngữ cảnh 8192 token); dài hơn thì đọc từng phần rồi gộp (map-reduce: gộp theo
nhóm vừa ngân sách, bước gộp hỏng thì gộp theo luật). review (docs/adr/1012): một lượt cho một cửa sổ câu, chỉ
nhận JSON {"corrections": [...]}; sai dạng hai lần thì coi như không có bản sửa.
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from dataclasses import replace
from typing import Any, Callable, Collection, Mapping, Sequence, TypeVar

from dubcore.core.interfaces import (
    AdapterError,
    AddressSuggestion,
    ProgressFn,
    StageError,
    TranslateCapabilities,
    TranslateItem,
)
from dubcore.translate import prompts
from dubcore.translate import story as story_mod
from dubcore.translate.address import fallback_addressee, label_or_all
from dubcore.translate.api import ContextLine, TranslateContext
from dubcore.translate.review import MSG_REVIEW, parse_review

log = logging.getLogger(__name__)

T = TypeVar("T")
TOKENS_PER_LINE = 64              # ngân sách token sinh cho mỗi câu (lời Việt ~ 46 ký tự cộng khoá JSON)
TOKENS_BASE = 64
SUGGEST_OVERLAP = 2               # cửa sổ suy người nghe chồng 2 câu (mục Giao diện nội bộ)
MSG_STORY = "Đọc hiểu kịch bản"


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
                 max_new_tokens: int = 1024,
                 story_chunk_chars: int = story_mod.DEFAULT_CHUNK_CHARS) -> None:
        self.batch_lines = max(1, int(batch_lines))
        self.context_lines = max(0, int(context_lines))
        self.temperature = float(temperature)
        self.max_new_tokens = max(32, int(max_new_tokens))
        self.story_chunk_chars = max(1000, int(story_chunk_chars))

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

    # ---- gán người nói có LLM đọc kịch bản (docs/adr/1017) ----

    def attribute_speakers(self, units: Sequence[Any], src_lang: str, *, window: int = 80, overlap: int = 15,
                           strong: tuple[float, float, float] = (0.15, 1.5, 0.9)) -> Any:
        """LLMResult cho các đơn vị lời (dubcore.translate.attribution.ask_attribution)."""
        from dubcore.translate.attribution import ask_attribution

        return ask_attribution(self.chat, units, src_lang, window, overlap, strong)

    # ---- chia câu Việt theo cụm lời gốc (docs/adr/1016) ----

    def align_phrases(self, items: Sequence[Any], src_lang: str) -> dict[int, list[str]]:
        """Chèn dấu ｜ vào câu Việt cho khớp các cụm lời gốc (dubcore.translate.phrasing); theo lô
        phrasing.ALIGN_BATCH câu, câu trả sai được hỏi lại một lần trong lô nhỏ hơn; câu vẫn sai không có
        trong
        kết quả (người gọi dùng luật lùi)."""
        from dubcore.translate import phrasing

        items = list(items)
        out: dict[int, list[str]] = {}
        for start in range(0, len(items), phrasing.ALIGN_BATCH):
            chunk = items[start:start + phrasing.ALIGN_BATCH]
            text = self.chat(phrasing.align_messages(chunk, src_lang),
                             max_new_tokens=self._budget(len(chunk)), temperature=0.0)
            out.update(phrasing.parse_alignment(text, chunk))
            missing = [it for it in chunk if it.id not in out]
            if missing:
                text = self.chat(phrasing.align_messages(missing, src_lang),
                                 max_new_tokens=self._budget(len(missing)), temperature=0.0)
                out.update(phrasing.parse_alignment(text, missing))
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
        if story_mod.characters_of(ctx.story):     # đã đọc hiểu kịch bản: quan hệ lấy từ story, đỡ một lượt
            relation: dict[str, dict[str, Any]] | None = story_mod.speaker_relations(ctx.story, labels)
        else:
            relation = self._ask_json(prompts.relation_messages(with_listener, labels, src_lang, ctx),
                                      lambda t: prompts.parse_relations(t, labels),
                                      96 * max(1, len(labels)) + 64)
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
        self_terms: dict[str, str] = {}
        if pairs:
            rel_for_prompt: dict[str, dict[str, Any]] = {}
            for lab in labels:          # giới tính theo ngữ cảnh (story, LLM) trước, theo giọng sau
                rel_for_prompt[lab] = dict(relation.get(lab) or {})
                if not rel_for_prompt[lab].get("gender"):
                    rel_for_prompt[lab]["gender"] = (ctx.speakers.get(lab) or {}).get("gender")

            def parse_terms(text: str) -> tuple[dict[tuple[str, str], str], dict[str, str]] | None:
                got = prompts.parse_terms(text, list(pairs))
                return None if got is None else (got, prompts.parse_self_terms(text, labels))

            answer = self._ask_json(prompts.term_messages(pairs, counts, rel_for_prompt, ctx), parse_terms,
                                    24 * len(pairs) + 16 * len(labels) + 64)
            if answer is not None:
                terms, self_terms = dict(answer[0]), dict(answer[1])
        progress(1.0, "Gợi ý cách xưng hô")
        return AddressSuggestion(addressee=addressee, relation=relation, terms=terms, self_terms=self_terms)

    # ---- StoryReader (docs/adr/1011) ----

    def _story_budget(self, n_labels: int, n_pairs: int) -> int:
        """Token sinh cho một bản story: theo số nhân vật và số cặp, tối đa gấp đôi max_new_tokens."""
        want = 320 + 150 * max(1, n_labels) + 90 * n_pairs
        return max(512, min(max(self.max_new_tokens, 1024) * 2, want))

    def read_story(self, items: Sequence[TranslateItem], speakers: Sequence[str], src_lang: str,
                   progress: ProgressFn = _null_progress, *,
                   context: TranslateContext | None = None) -> dict[str, Any] | None:
        """Đọc hiểu cả kịch bản: một lượt khi vừa story_chunk_chars ký tự, không thì từng phần rồi gộp. Trả
        nội dung story đã làm sạch kèm "chunks" (số phần), hoặc None khi LLM không trả được (JSON sai hai lần
        ở mọi phần)."""
        ctx = context or TranslateContext()
        labels = list(speakers)
        items = [it for it in items if str(it.text or "").strip()]
        if not items:
            return None
        pairs = story_mod.talking_pairs(items)
        lines = [story_mod.transcript_line(it) for it in items]
        chunks = story_mod.chunk_lines(lines, self.story_chunk_chars)
        budget = self._story_budget(len(labels), len(pairs))

        def parse(text: str) -> dict[str, Any] | None:
            return story_mod.parse_story(text, labels)

        progress(0.0, MSG_STORY)
        if len(chunks) == 1:
            messages = prompts.story_messages(chunks[0], labels, src_lang, ctx, pairs)
            got = self._ask_json(messages, parse, budget)
            progress(1.0, MSG_STORY)
            return {**got, "chunks": 1} if got else None
        parts: list[dict[str, Any]] = []
        for k, chunk in enumerate(chunks, 1):
            got = self._ask_json(prompts.story_messages(chunk, labels, src_lang, ctx, pairs,
                                                        part=(k, len(chunks))), parse, budget)
            if got:
                parts.append(got)
            progress(0.8 * k / len(chunks), f"{MSG_STORY} ({k}/{len(chunks)})")
        if not parts:
            return None
        merged = self._merge_story(parts, labels, src_lang, ctx, budget)
        progress(1.0, MSG_STORY)
        return {**merged, "chunks": len(chunks)} if merged else None

    def _merge_story(self, parts: list[dict[str, Any]], labels: Sequence[str], src_lang: str,
                     ctx: TranslateContext, budget: int) -> dict[str, Any] | None:
        """Gộp story từng phần theo nhóm vừa story_chunk_chars ký tự (mỗi nhóm ít nhất hai phần) cho tới khi
        còn một; nhóm nào LLM gộp hỏng thì gộp theo luật (dubcore.translate.story.merge_partials)."""
        def compact(part: Mapping[str, Any]) -> str:
            return json.dumps(_drop_nulls(part), ensure_ascii=False)

        def parse(text: str) -> dict[str, Any] | None:
            return story_mod.parse_story(text, labels)

        while len(parts) > 1:
            groups: list[list[dict[str, Any]]] = []
            size = 0
            for part in parts:
                n = len(compact(part))
                if groups and (len(groups[-1]) < 2 or size + n <= self.story_chunk_chars):
                    groups[-1].append(part)
                    size += n
                else:
                    groups.append([part])
                    size = n
            if len(groups) > 1 and len(groups[-1]) == 1:   # phần lẻ cuối gộp vào nhóm trước
                groups[-2] += groups.pop()
            merged: list[dict[str, Any]] = []
            for group in groups:
                messages = prompts.story_merge_messages([compact(p) for p in group], labels, src_lang, ctx)
                got = self._ask_json(messages, parse, budget)
                merged.append(got or story_mod.merge_partials(group, labels) or group[0])
            parts = merged
        return parts[0] if parts else None

    # ---- TranslationReviewer (docs/adr/1012) ----

    def review(self, items: Sequence[TranslateItem], current_vi: Sequence[str | None], src_lang: str,
               progress: ProgressFn = _null_progress, *, context: TranslateContext | None = None,
               fixed: Collection[int] = ()) -> list[dict[str, Any]]:
        """Soát một cửa sổ câu: trả các bản sửa thô [{"id", "vi", "category", "note"}] cho câu không thuộc
        fixed; JSON sai dạng hai lần thì [] (khâu coi như không có gì để sửa)."""
        ctx = context or TranslateContext()
        frozen = set(fixed)
        editable = [it.id for it in items if it.id not in frozen]
        if not editable:
            return []
        got = self._ask_json(prompts.review_messages(items, current_vi, src_lang, ctx.glossary, ctx, frozen),
                             lambda t: parse_review(t, editable), self._budget(len(editable)))
        progress(1.0, MSG_REVIEW)
        return list(got or [])


def _drop_nulls(value: Any) -> Any:
    """Bỏ khoá null trong dict lồng (JSON gọn hơn cho bước gộp story)."""
    if isinstance(value, Mapping):
        return {k: _drop_nulls(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_drop_nulls(v) for v in value]
    return value


__all__ = ["MSG_STORY", "SUGGEST_OVERLAP", "ChatTranslator", "chat_capabilities", "sliding"]
