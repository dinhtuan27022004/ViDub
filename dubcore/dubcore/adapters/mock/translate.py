"""Bộ dịch giả của profile dev (CI, test, laptop không GPU): adapter "mock" của khâu translate, venv core.

Cài đủ Translator và AddressSuggester của code khung (kể cả tham số từ khoá context= của
dubcore.translate.api), tất định, không cần model:
- translate: câu tiếng Việt giữ chỗ ghép từ một vị ngữ chọn theo băm câu gốc, có đúng từ gọi người nghe
  khi câu gốc có ngôi thứ hai (你, you), từ tự xưng khi có ngôi thứ nhất (我, I), thuật ngữ trong glossary;
  dấu câu theo câu gốc; nằm trong [min_syllables, max_syllables] âm tiết (ghép thêm vị ngữ khi ngắn, bỏ bớt
  chữ khi dài; docs/adr/0993), item không có ngân sách âm tiết thì vừa max_chars nếu bỏ bớt chữ được;
- shorten: bỏ chữ từ cuối câu, giữ từ gọi và từ tự xưng, tới khi vừa max_syllables (hoặc max_chars);
- suggest_address: người nghe theo luật lùi (người nói ngay trước hoặc ngay sau lượt nói, câu gọi cả nhóm là
  "all"), quan hệ chỉ có giới tính đoán theo cao độ (story có thì lấy giới tính, nhóm tuổi, vai trên trong
  công việc từ story), từ gọi theo gợi ý của story rồi default_term, tự xưng theo story rồi "tôi";
- read_story (docs/adr/1011): story tất định từ kịch bản: tóm tắt đếm câu và nhân vật, mỗi nhân vật có giới
  tính đoán theo cao độ và số câu, mỗi cặp đổi lượt là một quan hệ "other";
- review (docs/adr/1012): đề nghị sửa tất định khoảng một phần ba số câu (theo băm câu gốc) bằng cách thêm
  tiểu từ "nhé" trước dấu chấm cuối câu, loại "naturalness"; câu vượt ngân sách thì bị khâu từ chối.
"""

from __future__ import annotations

import re
import zlib
from collections import Counter
from typing import Any, Callable, Collection, Sequence

from dubcore.core.interfaces import (
    AdapterBase,
    AdapterError,
    AddressSuggestion,
    ProgressFn,
    Stage,
    TranslateCapabilities,
    TranslateItem,
)
from dubcore.core.registry import register
from dubcore.translate.address import (
    addresses_group,
    clean_relation,
    default_term,
    fallback_addressee,
    has_second_person,
    norm,
)
from dubcore.translate.api import TranslateContext
from dubcore.translate.budget import count_syllables
from dubcore.translate.story import hint_term, self_hint, speaker_relations, talking_pairs

# Vị ngữ giữ chỗ: không chứa âm tiết nào trùng từ xưng hô (anh, em, mình, ta...) để hậu kiểm không bắt nhầm.
PREDICATES: tuple[str, ...] = (
    "đến muộn quá", "nghĩ kỹ lại đi", "cứ bình tĩnh đã", "nói thật đi", "làm vậy là đúng",
    "cần nghỉ ngơi", "đi theo hướng này", "nhớ giữ lời hứa", "đợi thêm chút nữa", "xem lại chuyện này",
    "biết chuyện gì xảy ra không", "về nhà sớm đi",
)
NO_PERSON_SUBJECT = "Chuyện này"
_ZH_FIRST = re.compile(r"[我咱]")
_EN_FIRST = re.compile(r"\b(?:i|me|my|mine|myself|i'm|i've|i'll|i'd)\b", re.IGNORECASE)
_QUESTION = re.compile(r"[?？]\s*$|[吗嗎呢吧]\s*[？?。.!！]?\s*$")
_EXCLAIM = re.compile(r"[!！]\s*$")


def _has_first_person(text: str, lang: str) -> bool:
    if lang == "zh":
        return bool(_ZH_FIRST.search(text))
    if lang == "en":
        return bool(_EN_FIRST.search(text))
    return bool(_ZH_FIRST.search(text) or _EN_FIRST.search(text))


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def _null(_f: float, _m: str | None = None) -> None:
    """ProgressFn không làm gì."""


@register(Stage.TRANSLATE, "mock", venv="core")
class MockTranslator(AdapterBase):
    """Bộ dịch giả tất định (profile dev). seed đổi cách chọn vị ngữ để test thấy khác biệt khi cần."""

    def __init__(self, seed: int = 0) -> None:
        self.seed = int(seed)
        self.capabilities = TranslateCapabilities(
            languages=frozenset({"en", "zh"}), license="MIT", vram_gb=0.0, needs_gpu=False,
            notes="Adapter giả của profile dev: câu tiếng Việt giữ chỗ theo ma trận xưng hô, không cần "
                  "model.",
            target_languages=frozenset({"vi"}), uses_context=True, respects_max_chars=True, uses_address=True)
        self._loaded = False
        self.calls: Counter[str] = Counter()

    def load(self) -> None:
        self._loaded = True

    def unload(self) -> None:
        self._loaded = False

    def _require(self, src_lang: str | None = None) -> None:
        if not self._loaded:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        if src_lang is not None and src_lang not in self.capabilities.languages:
            raise AdapterError("LANGUAGE_NOT_SUPPORTED", f"mock không dịch {src_lang}", source_lang=src_lang)

    # ---- Translator ----

    def translate(self, items: Sequence[TranslateItem], src_lang: str, glossary: Sequence[tuple[str, str]],
                  progress: ProgressFn = _null, *, context: TranslateContext | None = None) -> list[str]:
        self._require(src_lang)
        self.calls["translate"] += 1
        out = [self._line(it, src_lang, glossary) for it in items]
        progress(1.0, f"Đã dịch {len(out)}/{len(out)} câu")
        return out

    def _line(self, it: TranslateItem, src_lang: str, glossary: Sequence[tuple[str, str]]) -> str:
        text = it.text or ""
        h = zlib.crc32(f"{self.seed}|{text}".encode())
        words = PREDICATES[h % len(PREDICATES)].split()
        term = it.address_term if it.address_term and (has_second_person(text, src_lang)
                                                        or addresses_group(text)) else None
        self_term = it.self_term if it.self_term and _has_first_person(text, src_lang) else None
        names = [vi for src, vi in glossary if src and vi and src in text]
        end = "?" if _QUESTION.search(text) else "!" if _EXCLAIM.search(text) else "."
        if it.max_syllables:
            k = 1 + (h // len(PREDICATES)) % (len(PREDICATES) - 1)
            while it.min_syllables and len(words) < 40 and \
                    count_syllables(self._compose(names, self_term, term, words, end)) < it.min_syllables:
                words += PREDICATES[(h + k) % len(PREDICATES)].split()   # câu ngắn: ghép thêm vị ngữ
                k += 1
            return self._fit(names, self_term, term, words, end, it.max_syllables, count_syllables)
        return self._fit(names, self_term, term, words, end, it.max_chars)

    @staticmethod
    def _compose(names: list[str], self_term: str | None, term: str | None, words: list[str],
                 end: str) -> str:
        if self_term and term:
            body = f"{self_term} mong {term} {' '.join(words)}".strip()
        elif term:
            body = f"{term} {' '.join(words)}".strip()
        elif self_term:
            body = f"{self_term} {' '.join(words)}".strip()
        else:
            body = f"{NO_PERSON_SUBJECT} {' '.join(words)}".strip() if words else NO_PERSON_SUBJECT
        prefix = ", ".join(names)
        return _cap(f"{prefix}, {body}" if prefix else body) + end

    def _fit(self, names: list[str], self_term: str | None, term: str | None, words: list[str], end: str,
             limit: int | None, size: Callable[[str], int] = len) -> str:
        """Bỏ dần chữ của vị ngữ, rồi thuật ngữ, cho tới khi size(câu) <= limit (giữ từ gọi và tự xưng).
        size là len (ký tự) hoặc count_syllables (âm tiết)."""
        words = list(words)
        text = self._compose(names, self_term, term, words, end)
        if not limit:
            return text
        while size(text) > limit and len(words) > 1:
            words.pop()
            text = self._compose(names, self_term, term, words, end)
        if size(text) > limit and names:
            names = []
            text = self._compose(names, self_term, term, words, end)
        if size(text) > limit and self_term and term:
            text = self._compose([], None, term, words, end)
        return text

    # ---- AddressSuggester ----

    def shorten(self, items: Sequence[TranslateItem], current_vi: Sequence[str], progress: ProgressFn = _null,
                *, context: TranslateContext | None = None) -> list[str]:
        self._require()
        self.calls["shorten"] += 1
        out = [self._shorten_one(it, vi) for it, vi in zip(items, current_vi)]
        progress(1.0, f"Đã rút gọn {len(out)}/{len(out)} câu")
        return out

    @staticmethod
    def _shorten_one(it: TranslateItem, vi: str) -> str:
        size: Callable[[str], int] = count_syllables if it.max_syllables else len
        limit = it.max_syllables or it.max_chars
        if not limit or size(vi) <= limit:
            return vi
        m = re.match(r"^(.*?)([.?!…]*)$", vi.strip())
        body, end = (m.group(1), m.group(2)) if m else (vi, "")
        words = body.split()
        keep = {norm(t) for t in (it.address_term, it.self_term) if t}
        keep_tokens = {w for t in keep for w in t.split()}
        while size(" ".join(words) + end) > limit:
            for k in range(len(words) - 1, -1, -1):
                if norm(words[k]).strip(",") not in keep_tokens:
                    del words[k]
                    break
            else:
                break
            if not words:
                break
        new = (" ".join(words).rstrip(",") + end).strip()
        new = _cap(new)
        return new if new and size(new) < size(vi) else vi

    def suggest_address(self, items: Sequence[TranslateItem], speakers: Sequence[str], src_lang: str,
                        progress: ProgressFn = _null, *,
                        context: TranslateContext | None = None) -> AddressSuggestion:
        self._require()
        self.calls["suggest_address"] += 1
        ctx = context or TranslateContext()
        items = [it for it in items if it.speaker]
        addressee = fallback_addressee([{"id": it.id, "speaker": it.speaker, "text": it.text, "start": n}
                                        for n, it in enumerate(items)])
        progress(0.5, "Phân tích quan hệ giữa các nhân vật")
        relation: dict[str, dict[str, Any]] = {}
        from_story = speaker_relations(ctx.story, list(speakers)) if ctx.story else {}
        for label in speakers:
            info = ctx.speakers.get(label) or {}
            raw = dict(info.get("relation") or {})
            for key, value in (from_story.get(label) or {}).items():
                if raw.get(key) is None and value is not None:
                    raw[key] = value
            relation[label] = clean_relation(raw, info.get("gender"))
        pairs = Counter((str(it.speaker), addressee[it.id]) for it in items)
        terms = {(a, b): (hint_term(ctx.story, a, b) if ctx.story and b != "all" else None)
                 or default_term(relation.get(a), relation.get(b), b) for (a, b) in pairs}
        self_terms = {label: (self_hint(ctx.story, label, [b for (a, b) in pairs if a == label])
                              if ctx.story else None) or "tôi" for label in speakers}
        progress(1.0, "Gợi ý cách xưng hô")
        return AddressSuggestion(addressee=addressee, relation=relation, terms=terms, self_terms=self_terms)

    # ---- StoryReader, TranslationReviewer ----

    def read_story(self, items: Sequence[TranslateItem], speakers: Sequence[str], src_lang: str,
                   progress: ProgressFn = _null, *,
                   context: TranslateContext | None = None) -> dict[str, Any] | None:
        self._require()
        self.calls["read_story"] += 1
        ctx = context or TranslateContext()
        items = [it for it in items if (it.text or "").strip()]
        if not items:
            return None
        counts = Counter(str(it.speaker) for it in items if it.speaker)
        characters = {
            label: {"name": None, "gender": (ctx.speakers.get(label) or {}).get("gender"), "age_group": None,
                    "role": None, "description": f"Nói {counts.get(label, 0)} câu trong đoạn phim."}
            for label in speakers}
        relations = [{"a": a, "b": b, "type": "other", "detail": None, "senior": None, "formality": "neutral",
                      "a_calls_b": None, "b_calls_a": None, "a_self": None, "b_self": None}
                     for (a, b), _n in talking_pairs(items)]
        progress(1.0, "Đọc hiểu kịch bản")
        return {"summary": f"Đoạn phim có {len(items)} câu thoại giữa {len(speakers)} nhân vật.",
                "setting": None, "genre": None, "era": "modern", "tone": "neutral", "address_style": None,
                "characters": characters, "relations": relations, "chunks": 1}

    def review(self, items: Sequence[TranslateItem], current_vi: Sequence[str | None], src_lang: str,
               progress: ProgressFn = _null, *, context: TranslateContext | None = None,
               fixed: Collection[int] = ()) -> list[dict[str, Any]]:
        self._require(src_lang)
        self.calls["review"] += 1
        frozen = set(fixed)
        out: list[dict[str, Any]] = []
        for it, vi in zip(items, current_vi):
            if it.id in frozen or not vi or not vi.endswith("."):
                continue
            if zlib.crc32(f"{self.seed}|review|{it.text}".encode()) % 3 == 0:
                out.append({"id": it.id, "category": "naturalness", "vi": vi[:-1] + " nhé.",
                            "note": "Thêm tiểu từ cho giống văn nói (adapter giả)."})
        progress(1.0, "Soát lại bản dịch")
        return out


__all__ = ["PREDICATES", "MockTranslator"]
