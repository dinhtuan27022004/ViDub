"""Nhận ra câu "không lời" (tiếng hét, tiếng cười, cảm thán, tiếng thở...) để giữ tiếng gốc, không
dịch, không lồng tiếng (docs/adr/0997).

    is_nonverbal("Aaaaah!") is True          # chỉ có tiếng cảm thán (kéo dài)
    is_nonverbal("[screams]") is True        # mô tả âm thanh trong ngoặc
    is_nonverbal("哈哈哈！") is True
    is_nonverbal("Nooooo!") is False         # "No" có nghĩa
    is_nonverbal("Oh, no!") is False         # lẫn chữ có nghĩa: dịch bình thường
    is_nonverbal("救命！") is False

Luật (hàm thuần, không cần model):
1. Bỏ các đoạn mô tả âm thanh trong ngoặc ([...], (...), （...）, 【...】, *...*) và lời hát giữa
   hai dấu ♪/♫. Câu chỉ có những đoạn đó (hoặc chỉ có dấu câu) là không lời.
2. Phần còn lại tách thành từ Latin và chuỗi chữ Hán. Câu không lời khi MỌI từ Latin là thán từ
   tiếng Anh và MỌI chuỗi chữ Hán ghép được hoàn toàn từ thán từ tiếng Trung.
   - Thán từ tiếng Anh: bảng EN_INTERJECTIONS; dạng kéo dài chỉ được gộp về thán từ ("Aaaaah" ->
     "ah", "Ohhh" -> "oh", "Hmmmm" -> "hm"), không gộp từ có nghĩa ("Nooooo" -> "no" không thuộc
     bảng nên vẫn là có lời); tiếng cười lặp ("hahaha", "hehe", "muahaha").
   - Thán từ tiếng Trung: bảng ZH_INTERJECTIONS, ghép tham lam từ dài tới ngắn, lặp tuỳ ý
     ("啊啊啊", "哈哈哈哈"); "嘿" chỉ tính khi cả câu toàn là "嘿" (嘿 hay dùng để gọi người như "Hey").
   - Từ một chữ có nghĩa (No, Yes, Yeah, Hey, Stop, Help, Wait, 不, 好, 喂, 走, 救命) không có
     trong bảng.

LLM là tín hiệu thứ hai: prompt dịch cho phép trả đúng KEEP_MARKER ("<GIỮ>") cho câu chỉ là âm thanh
mà luật chưa bắt được; chỉ nhận khi câu gốc ngắn (llm_keep_allowed: tối đa 3 từ Latin và 4 chữ Hán),
không thì dịch lại.
"""

from __future__ import annotations

import re
import unicodedata

KEEP_MARKER = "<GIỮ>"
REASON_NONVERBAL = "nonverbal"
# Ai quyết định giữ tiếng gốc (job.json segments[].keep_original_by, cột segments.keep_original_by).
BY_RULE, BY_LLM, BY_USER = "rule", "llm", "user"
KEEP_BY = (BY_RULE, BY_LLM, BY_USER)
LLM_MAX_WORDS = 3
LLM_MAX_HAN = 4

# Thán từ tiếng Anh (chữ thường, không dấu nháy). Dạng kéo dài được gộp về các mục này (xem _en_interjection).
EN_INTERJECTIONS: frozenset[str] = frozenset({
    "a", "aa", "aah", "ah", "ahh", "aha", "ahem", "argh", "aargh", "arg", "aw", "aww",
    "eh", "ew", "eww", "gah", "gr", "grr", "grrr", "ha", "hah", "heh", "hm", "hmm", "hmph", "huh",
    "mhm", "mm", "mmm", "nngh", "ngh", "o", "oh", "ohh", "oo", "ooh", "oof", "ouch", "ow", "oww",
    "phew", "pfft", "psst", "sh", "shh", "tsk", "ugh", "uh", "uhh", "um", "umm", "urgh", "whoa", "woah",
    "woo", "whoo", "woohoo", "wow", "yikes", "hmmm", "uggh", "eek", "ahhh", "oooh",
})
# Tiếng cười lặp: haha, hahaha, hehe, hihi, hoho, ahaha, muahaha, bwahaha (sau khi gộp chữ kéo dài).
_LAUGH = re.compile(r"^(?:bw|mu|mw)?a?(?:h[aeiou]){2,}h?$")

# Thán từ tiếng Trung, ghép tham lam từ dài tới ngắn.
ZH_INTERJECTIONS: tuple[str, ...] = tuple(sorted({
    "哎呀", "哎哟", "哎呦", "哎喲", "唉呀", "哈哈", "呵呵", "嘻嘻", "嘿嘿",
    "啊", "阿", "哦", "噢", "喔", "嗯", "呃", "额", "哎", "唉", "哇", "呀", "哈", "呵", "嘻", "哼",
    "呜", "嗚", "嘘", "噓", "嗷", "噗", "咦", "嘶", "呼", "嚯", "吼",
}, key=lambda w: (-len(w), w)))
_ZH_ALONE_ONLY = frozenset({"嘿"})   # chỉ tính khi cả câu chỉ có chữ này (lặp)

_HAN = re.compile(r"[㐀-䶿一-鿿豈-﫿\U00020000-\U0002ebef\U00030000-\U0003134f]")
_BRACKETS = re.compile(r"\[[^\]]*\]|\([^)]*\)|（[^）]*）|【[^】]*】|〔[^〕]*〕|\*[^*]+\*")
_MUSIC = re.compile(r"[♪♫♬♩][^♪♫♬♩]*[♪♫♬♩]|[♪♫♬♩]")
_TOKEN = re.compile(r"[^\W\d_]+|\d+", re.UNICODE)
_RUN2 = re.compile(r"(.)\1+")        # mọi chuỗi chữ lặp -> một chữ
_RUN3 = re.compile(r"(.)\1{2,}")     # chuỗi lặp từ ba chữ -> hai chữ
_QUOTE_CHARS = "\"'“”‘’«»「」"
_MARKER = re.compile(rf"^[\s{_QUOTE_CHARS}]*[<＜〈]\s*GI(?:Ữ|U)\s*[>＞〉][\s{_QUOTE_CHARS}.!。]*$",
                     re.IGNORECASE)


def _norm(text: str | None) -> str:
    return unicodedata.normalize("NFC", str(text or "")).strip()


def _strip_descriptions(text: str) -> tuple[str, bool]:
    """Bỏ mô tả âm thanh trong ngoặc và lời hát giữa hai dấu ♪; trả (phần còn lại, có bỏ gì không)."""
    out = _BRACKETS.sub(" ", text)
    out = _MUSIC.sub(" ", out)
    return out, out != text


def _en_interjection(token: str) -> bool:
    word = token.lower().replace("'", "").replace("’", "")
    if not word.isascii():
        return False
    if word in EN_INTERJECTIONS:
        return True
    once, twice = _RUN2.sub(r"\1", word), _RUN3.sub(r"\1\1", word)
    if once in EN_INTERJECTIONS or twice in EN_INTERJECTIONS:
        return True
    return bool(_LAUGH.match(once)) or bool(_LAUGH.match(word))


def _zh_interjections(run: str, whole_line_alone: bool) -> bool:
    """Chuỗi chữ Hán ghép được hoàn toàn từ thán từ (嘿 chỉ khi cả câu toàn 嘿)."""
    if set(run) <= _ZH_ALONE_ONLY:
        return whole_line_alone
    i = 0
    while i < len(run):
        for word in ZH_INTERJECTIONS:
            if run.startswith(word, i):
                i += len(word)
                break
        else:
            return False
    return True


def is_nonverbal(text: str | None) -> bool:
    """Câu gốc chỉ gồm tiếng cảm thán, tiếng hét, tiếng cười, tiếng thở, ậm ừ hoặc mô tả âm thanh trong
    ngoặc (xem đầu module). Câu rỗng trả False (không có gì để giữ hay dịch)."""
    raw = _norm(text)
    if not raw:
        return False
    rest, _ = _strip_descriptions(raw)
    tokens = _TOKEN.findall(rest)
    if not tokens:
        return True                       # chỉ có mô tả âm thanh, lời hát hoặc dấu câu
    han_runs: list[str] = []
    for tok in tokens:
        if tok.isdigit():
            return False
        if _HAN.search(tok):
            # \w gộp chữ Hán liền nhau (và chữ Latin dính liền); tách phần Hán và phần Latin.
            for part in re.findall(r"[^\W\d_]+", tok):
                hans = "".join(_HAN.findall(part))
                latin = _HAN.sub(" ", part).split()
                if hans:
                    han_runs.append(hans)
                if any(not _en_interjection(w) for w in latin):
                    return False
            continue
        if not _en_interjection(tok):
            return False
    if han_runs:
        alone = all(set(r) <= _ZH_ALONE_ONLY for r in han_runs) and \
            len(han_runs) == len(tokens)
        return all(_zh_interjections(r, alone) for r in han_runs)
    return True


def source_size(text: str | None) -> tuple[int, int]:
    """(số từ Latin, số chữ Hán) của câu gốc sau khi bỏ mô tả trong ngoặc."""
    rest, _ = _strip_descriptions(_norm(text))
    han = len(_HAN.findall(rest))
    words = len(re.findall(r"[A-Za-z0-9À-ɏ']+", _HAN.sub(" ", rest)))
    return words, han


def llm_keep_allowed(text: str | None) -> bool:
    """Nhận "<GIỮ>" của LLM cho câu này: câu gốc ngắn (tối đa 3 từ Latin và 4 chữ Hán)."""
    words, han = source_size(text)
    return words <= LLM_MAX_WORDS and han <= LLM_MAX_HAN and (words + han) > 0


def is_keep_marker(text: str | None) -> bool:
    """Câu trả lời của LLM là dấu "<GIỮ>" (chấp nhận "<GIU>", ngoặc toàn khổ, ngoặc kép, dấu chấm thừa)."""
    return bool(_MARKER.match(_norm(text)))


__all__ = [
    "BY_LLM", "BY_RULE", "BY_USER", "EN_INTERJECTIONS", "KEEP_BY", "KEEP_MARKER", "LLM_MAX_HAN",
    "LLM_MAX_WORDS", "REASON_NONVERBAL", "ZH_INTERJECTIONS", "is_keep_marker", "is_nonverbal",
    "llm_keep_allowed", "source_size",
]
