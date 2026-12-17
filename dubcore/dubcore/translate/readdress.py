"""Đổi xưng hô trong lời Việt đã có, giữ nguyên các chữ khác (docs/adr/1033).

Dùng khi người dùng sửa ma trận xưng hô mà câu đã được sửa tay: dịch lại sẽ mất lời họ viết, nên chỉ thay
từ gọi người nghe và từ tự xưng. Ví dụ ô SPK_0 -> SPK_1 đổi "anh" thành "cô":
"Anh về sớm thế, để tôi nấu cơm cho anh nhé." -> "Cô về sớm thế, để tôi nấu cơm cho cô nhé."

Hai bước, dừng ở bước đầu cho kết quả khớp ma trận (check_address không lệch):
1. thay theo luật: mỗi từ xưng hô của cặp khác trong câu được thay bằng từ gọi hoặc từ tự xưng của ô, giữ
   chữ hoa đầu từ. Từ chỉ dùng để tự xưng (tôi, tao...) thành từ tự xưng, từ chỉ dùng để gọi (mày, bạn...)
   thành từ gọi; từ dùng được cả hai vai (anh, em, chị...) chỉ thay khi chọn được vai không nhập nhằng.
2. adapter có generate (LLM): nhờ viết lại chỉ đổi xưng hô, nhận khi khớp ma trận và các chữ không phải
   xưng hô gần như giữ nguyên.
Không bước nào được thì giữ câu cũ, người gọi gắn cờ address_mismatch để người dùng tự xem.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any, Mapping

from dubcore.translate.address import (
    FIRST_PERSON_ONLY,
    SECOND_PERSON_ONLY,
    _is_address_use,
    check_address,
    find_terms,
    has_second_person,
    norm,
    tokens,
)
from dubcore.translate.api import ADDRESSEE_ALL, AddressCtx, GenerativeTranslator

log = logging.getLogger(__name__)

_WORD = re.compile(r"\w+", re.UNICODE)
# Phần chữ không phải xưng hô của bản LLM phải giống bản cũ ít nhất chừng này (tỉ lệ SequenceMatcher theo từ).
MIN_KEPT_RATIO = 0.8
MAX_NEW_TOKENS = 200


def readdress(vi: str, src: str, ctx: AddressCtx | None, other_terms: set[str], source_lang: str, *,
              generator: Any = None, names: Mapping[str, str] | None = None) -> tuple[str, bool]:
    """Trả (lời Việt mới, khớp ma trận). Câu đã khớp hoặc không có ngữ cảnh xưng hô thì trả nguyên câu."""
    if ctx is None or not vi.strip():
        return vi, True
    if not check_address(src, vi, ctx, other_terms, source_lang):
        return vi, True
    swapped = swap_terms(vi, src, ctx, other_terms, source_lang)
    if swapped is not None and not check_address(src, swapped, ctx, other_terms, source_lang):
        return swapped, True
    if generator is not None and isinstance(generator, GenerativeTranslator):
        try:
            out = _ask(generator, vi, src, ctx, source_lang, names or {})
        except Exception as e:   # LLM lỗi: giữ câu cũ và gắn cờ, không làm hỏng cả lô
            log.warning("đổi xưng hô bằng LLM lỗi: %s", e)
            out = None
        if out and not check_address(src, out, ctx, other_terms, source_lang) and \
                kept_ratio(vi, out, other_terms | _ctx_terms(ctx)) >= MIN_KEPT_RATIO:
            return out, True
    return vi, False


def swap_terms(vi: str, src: str, ctx: AddressCtx, other_terms: set[str], source_lang: str) -> str | None:
    """Bước 1: thay theo luật. None khi không biết thay thế nào (vai nhập nhằng, ô thiếu từ)."""
    term, self_term = _norm_or_none(ctx.get("term")), _norm_or_none(ctx.get("self_term"))
    second = has_second_person(src, source_lang)
    found = find_terms(vi, {norm(t) for t in other_terms} | {t for t in (term, self_term) if t},
                       ignore_capitalized=not second)
    wrong = found - {term, self_term}
    if not wrong:
        return None
    targets: dict[str, str] = {}
    ambiguous: list[str] = []
    for w in wrong:
        if w in FIRST_PERSON_ONLY:
            target = self_term
        elif w in SECOND_PERSON_ONLY:
            target = term
        else:
            ambiguous.append(w)
            continue
        if not target:
            return None
        targets[w] = target
    if len(ambiguous) > 1:
        return None
    if ambiguous:
        used = set(targets.values()) | (found & {t for t in (term, self_term) if t})
        missing = [t for t in (term if second else None, self_term, term) if t and t not in used]
        if not missing:
            return None
        targets[ambiguous[0]] = missing[0]
    return _replace(vi, targets)


def _replace(vi: str, targets: Mapping[str, str]) -> str:
    """Thay các lần dùng làm xưng hô của từng khoá bằng giá trị, từ dài trước, giữ chữ hoa đầu từ."""
    text = unicodedata.normalize("NFC", vi)
    matches = list(_WORD.finditer(text))
    words = [m.group().lower() for m in matches]
    taken: list[tuple[int, int]] = []
    edits: list[tuple[int, int, str]] = []
    for old in sorted(targets, key=lambda t: -len(tokens(t))):
        toks = tokens(old)
        n = len(toks)
        for i in range(len(words) - n + 1):
            if words[i:i + n] != toks or not _is_address_use(words, i, i + n):
                continue
            if any(a < i + n and i < b for a, b in taken):
                continue
            taken.append((i, i + n))
            start, end = matches[i].start(), matches[i + n - 1].end()
            new = targets[old]
            if text[start].isupper():
                new = new[:1].upper() + new[1:]
            edits.append((start, end, new))
    for start, end, new in sorted(edits, reverse=True):
        text = text[:start] + new + text[end:]
    return text


def kept_ratio(old: str, new: str, address_terms: set[str]) -> float:
    """Độ giống của hai câu sau khi bỏ mọi âm tiết thuộc từ xưng hô."""
    drop = {tok for t in address_terms for tok in tokens(t)}
    a = [w for w in tokens(old) if w not in drop]
    b = [w for w in tokens(new) if w not in drop]
    if not a and not b:
        return 1.0
    return SequenceMatcher(a=a, b=b, autojunk=False).ratio()


def readdress_prompt(vi: str, src: str, ctx: AddressCtx, source_lang: str, names: Mapping[str, str]) -> str:
    speaker = names.get(str(ctx.get("speaker")), str(ctx.get("speaker")))
    addressee = str(ctx.get("addressee"))
    listener = "cả nhóm người nghe" if addressee == ADDRESSEE_ALL else names.get(addressee, addressee)
    term, self_term = ctx.get("term"), ctx.get("self_term")
    asks = []
    if term:
        asks.append(f"gọi {listener} là \"{term}\"")
    if self_term:
        asks.append(f"tự xưng là \"{self_term}\"")
    return (
        "Bạn biên tập lời thoại lồng tiếng Việt.\n"
        f"Người nói: {speaker}. Người nghe: {listener}.\n"
        f"Câu gốc ({source_lang}): {src}\n"
        f"Lời Việt hiện tại: {vi}\n"
        f"Sửa lời Việt để người nói {' và '.join(asks)}. Chỉ thay các từ gọi người nghe và từ tự xưng; giữ "
        "nguyên mọi chữ khác, thứ tự và dấu câu. Không giải thích, chỉ trả về đúng một dòng lời Việt đã sửa."
    )


def _ask(generator: Any, vi: str, src: str, ctx: AddressCtx, source_lang: str,
         names: Mapping[str, str]) -> str | None:
    prompt = readdress_prompt(vi, src, ctx, source_lang, names)
    raw = generator.generate(prompt, max_new_tokens=MAX_NEW_TOKENS)
    for line in str(raw or "").splitlines():
        line = line.strip().strip("\"“”«»").strip()
        if line.lower().startswith("lời việt"):
            line = line.split(":", 1)[-1].strip().strip("\"“”«»").strip()
        if line:
            return line
    return None


def _norm_or_none(value: Any) -> str | None:
    return norm(str(value)) if value else None


def _ctx_terms(ctx: AddressCtx) -> set[str]:
    return {norm(str(t)) for t in (ctx.get("term"), ctx.get("self_term")) if t}


__all__ = ["MIN_KEPT_RATIO", "kept_ratio", "readdress", "readdress_prompt", "swap_terms"]
