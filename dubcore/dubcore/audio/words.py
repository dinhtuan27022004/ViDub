"""Tiện ích từ và văn bản cho khâu asr và diarize: tách từ, nhận dấu câu, định vị từ trong câu, gom chữ
Hán thành từ.

- Mảng words của job.json là [{"w", "start", "end"}]. Căn mốc tiếng Trung của WhisperX ra từng chữ;
  run_asr gom lại theo từ bằng jieba nếu venv có, không thì giữ theo chữ (mục Giao diện nội bộ: "Tiếng
  Trung tách theo từ, không tách được thì theo ký tự").
- locate_words tìm vị trí từng từ trong câu gốc để cắt câu theo ranh giới từ mà vẫn giữ dấu câu (tách câu
  hai người nói ở khâu diarize, ghép ref_text của mẫu giọng).
"""

from __future__ import annotations

import logging
import re
import unicodedata
from typing import Any, Callable, Mapping, Sequence

log = logging.getLogger(__name__)

_CJK_RANGES = (
    (0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xF900, 0xFAFF), (0x20000, 0x2A6DF), (0x2A700, 0x2EBEF),
    (0x30000, 0x3134F), (0x3040, 0x30FF),  # chữ Hán và kana
)
_LATIN_RUN = re.compile(r"[0-9A-Za-zÀ-ÖØ-öø-ÿĀ-ſƀ-ɏḀ-ỿ'’]+")


def is_cjk_char(ch: str) -> bool:
    cp = ord(ch)
    return any(lo <= cp <= hi for lo, hi in _CJK_RANGES)


def has_cjk(text: str) -> bool:
    return any(is_cjk_char(ch) for ch in text)


def is_punct_token(token: str) -> bool:
    """Token rỗng hoặc chỉ gồm dấu câu, ký hiệu, khoảng trắng (không phải một từ để căn mốc)."""
    stripped = token.strip()
    if not stripped:
        return True
    return all(unicodedata.category(ch)[0] in "PSZ" for ch in stripped)


def split_words(text: str, lang: str | None = None) -> list[str]:
    """Tách câu thành từ để căn mốc giả và đếm từ.

    Câu có chữ Hán (hoặc lang zh): mỗi chữ Hán một từ, chuỗi chữ Latin hoặc số liền nhau là một từ, bỏ dấu
    câu. Ngôn ngữ có dấu cách: tách theo khoảng trắng, giữ dấu câu dính vào từ như WhisperX, bỏ token chỉ
    có dấu câu."""
    text = unicodedata.normalize("NFC", text or "")
    if lang == "zh" or has_cjk(text):
        out: list[str] = []
        i = 0
        while i < len(text):
            ch = text[i]
            if is_cjk_char(ch):
                out.append(ch)
                i += 1
                continue
            m = _LATIN_RUN.match(text, i)
            if m:
                out.append(m.group(0))
                i = m.end()
                continue
            i += 1
        return out
    return [tok for tok in text.split() if not is_punct_token(tok)]


def join_tokens(tokens: Sequence[str], cjk: bool | None = None) -> str:
    """Ghép từ thành câu: tiếng Trung không dấu cách, ngôn ngữ khác cách nhau một dấu cách."""
    parts = [t.strip() for t in tokens if t and t.strip()]
    if cjk is None:
        cjk = any(has_cjk(t) for t in parts)
    return ("" if cjk else " ").join(parts)


def locate_words(text: str, words: Sequence[str]) -> list[tuple[int, int] | None]:
    """Vị trí [đầu, cuối) của từng từ trong text, tìm tuần tự từ trái sang phải; không thấy thì None.

    So khớp không phân biệt hoa thường; thử thêm bản bỏ dấu câu hai đầu của từ (WhisperX đôi khi giữ dấu
    câu khác với câu)."""
    lowered = text.casefold()
    pos = 0
    out: list[tuple[int, int] | None] = []
    for w in words:
        found: tuple[int, int] | None = None
        for cand in (w.strip(), w.strip().strip("".join(_punct_chars(w)))):
            if not cand:
                continue
            idx = lowered.find(cand.casefold(), pos)
            if idx >= 0:
                found = (idx, idx + len(cand))
                break
        out.append(found)
        if found is not None:
            pos = found[1]
    return out


def _punct_chars(token: str) -> set[str]:
    return {ch for ch in token if unicodedata.category(ch)[0] in "PS"}


def text_for_words(text: str, words: Sequence[str], i0: int, i1: int, *, to_end: bool = False,
                   from_start: bool = False, locs: Sequence[tuple[int, int] | None] | None = None) -> str:
    """Đoạn của câu gốc phủ các từ i0..i1 (gồm cả hai đầu), giữ nguyên dấu câu và cách viết.

    from_start/to_end: lấy từ đầu câu hoặc tới hết câu (dấu câu cuối câu thuộc đoạn cuối). Không định vị
    được từ thì ghép các từ lại (join_tokens)."""
    if not words or i0 > i1:
        return ""
    locs = list(locs) if locs is not None else locate_words(text, words)
    first, last = locs[i0], locs[i1]
    if first is None or last is None:
        return join_tokens(words[i0:i1 + 1])
    a = 0 if from_start else first[0]
    if to_end:
        b = len(text)
    else:
        nxt = next((loc for loc in locs[i1 + 1:] if loc is not None), None)
        b = last[1]
        # giữ dấu câu ngay sau từ cuối (", " hay "？") nếu chưa tới từ kế tiếp
        tail_end = nxt[0] if nxt is not None else len(text)
        while b < tail_end and unicodedata.category(text[b])[0] in "P":
            b += 1
    return text[a:b].strip()


def _jieba_cut() -> Callable[[str], list[str]] | None:
    try:
        import jieba  # type: ignore[import-not-found]
    except ImportError:
        return None
    return lambda s: list(jieba.lcut(s))


def group_zh_words(words: Sequence[Mapping[str, Any]], text: str,
                   cut: Callable[[str], list[str]] | None = None) -> list[dict[str, Any]]:
    """Gom các "từ" một chữ Hán (căn mốc theo ký tự) thành từ theo bộ tách từ (mặc định jieba nếu có).

    Không có bộ tách từ, hoặc words không phải từng chữ Hán, thì giữ nguyên theo ký tự."""
    items = [dict(w) for w in words]
    if not items or not all(len(str(w["w"])) == 1 and is_cjk_char(str(w["w"])) for w in items):
        return items
    cutter = cut or _jieba_cut()
    if cutter is None:
        return items
    tokens = [t for t in cutter(text) if t.strip() and not is_punct_token(t)]
    out: list[dict[str, Any]] = []
    i = 0
    for tok in tokens:
        chars = [ch for ch in tok if is_cjk_char(ch)]
        if not chars:
            continue
        n = len(chars)
        chunk = items[i:i + n]
        if len(chunk) < n or "".join(str(w["w"]) for w in chunk) != "".join(chars):
            break   # lệch giữa bộ tách từ và căn mốc: phần còn lại giữ theo ký tự
        out.append({"w": "".join(chars), "start": chunk[0]["start"], "end": chunk[-1]["end"]})
        i += n
    out.extend(items[i:])
    return out


__all__ = [
    "group_zh_words", "has_cjk", "is_cjk_char", "is_punct_token", "join_tokens", "locate_words",
    "split_words", "text_for_words",
]
