"""Lập kế hoạch đọc một kịch bản: chia mỗi dòng thành các cụm (Chunk) để sinh giọng riêng, đánh dấu cụm cần
nhấn nhá và đặt khoảng nghỉ sau từng cụm.

- Đơn vị sinh là câu: các câu liền nhau của một dòng gộp thành một cụm tới max_syllables âm tiết, để model tự
  ngắt ở dấu phẩy với ngữ điệu liền mạch. Cắt câu thành từng mệnh đề rồi ghép lại nghe vụn: mỗi mệnh đề tự lên
  xuống giọng như một câu riêng (người nghe đánh giá ngày 15/12/2026).
- Dấu ba chấm ("chỉ với… 99 nghìn đồng!") là chỗ ngừng hồi hộp duy nhất bên trong dòng: cắt cụm ở đó khi phần
  trước có ít nhất min_syllables âm tiết ("Ba… Hai… Một… Cười lên nào!" vẫn là một cụm).
- Cụm được nhấn (style "promo") khi có chữ in đậm trong kịch bản hoặc có nội dung khuyến mại (giá tiền, "miễn
  phí", "tặng ngay", "nhân đôi"...). Nhấn theo cả cụm, không đổi giọng giữa câu.
- Câu dài hơn max_syllables chia ở dấu phẩy (split_long): câu liệt kê rất dài đọc sai nhiều hơn hẳn.
- Nhịp (Chunk.pace, PacePolicy): hệ số nhân với tốc độ đích (âm tiết/giây, theo người đọc giọng mẫu) của
  phần sinh giọng. Câu kể đọc nhanh như người đọc; câu liệt kê dài đọc lướt nhanh hơn; câu có giá, khuyến mại
  chậm lại cho rõ số; câu hô ngắn chậm hơn nữa cho dứt khoát; phần "chốt" ngay sau dấu ba chấm chậm nhất.
- Đề mục (ScriptLine.kind == "heading") đọc như phần mới: nghỉ dài trước và sau, giọng nhấn.
- spoken_text: lời đưa vào TTS sau khi đổi tên riêng tiếng Anh sang cách đọc Việt (bảng LEXICON).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Literal, Mapping, Sequence

from dubcore.voiceover.script import Script, ScriptLine

Style = Literal["normal", "promo", "heading"]

# Tên riêng, từ mượn trong kịch bản quảng cáo đồ ăn -> cách đọc. Khớp không phân biệt hoa thường, theo ranh
# giới từ, cụm dài khớp trước. Model tiếng Việt đọc chữ Latin lạ theo kiểu đánh vần, nên viết lại theo âm
# Việt.
LEXICON: dict[str, str] = {
    "Hola’s Taco": "Hô la Ta cốt",       # cách người đọc giọng mẫu phát âm
    "Hola's Taco": "Hô la Ta cốt",
    "Hola Membership": "Hô la mem bơ síp",
    "Membership": "mem bơ síp",
    "Hola": "Hô la",
    "Tacos": "Ta cốt",
    "Taco": "Ta cốt",
    "MEATDeli": "Mít đe li",
    "Pepsi": "Pép si",
    "BBQ": "bi bi kiu",
    "Photobooth": "phô tô bút",
    "Teriyaki": "tê ri gia ki",
    "Big Mac": "bích mác",
    "Full Topping": "phun tóp ping",
    "topping": "tóp ping",
    "Hamburger": "Ham bơ gơ",
    "Best Seller": "bét se lơ",
    "Vinhomes": "Vin hôm",
    "combo": "com bô",
    "size XXL": "sai hai ích eo",
    "size XL": "sai ích eo",
    "size M": "sai em",
    "size L": "sai eo",
    "size S": "sai ét",
    "XXL": "hai ích eo",
    "XL": "ích eo",
    "size": "sai",
    "kilôgam": "ki lô gam",
    "A lô": "A lô",
}

# Nội dung khuyến mại cần nhấn (ngoài chữ in đậm của kịch bản).
PROMO_PATTERNS: tuple[str, ...] = (
    r"\d[\d.,]*\s*(nghìn|ngàn|k\b|triệu|đồng|điểm)",
    r"\b(một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười)\b[\w\s]{0,30}\bnghìn đồng\b",
    r"\bmiễn phí\b", r"\bmua một,?\s*tặng một\b", r"\btặng ngay\b", r"\bnhân đôi\b", r"\bđồng giá\b",
    r"\bgiảm\b", r"\bđiểm thưởng\b", r"\bhủy diệt\b", r"\bgiá (hời|ưu đãi|đặc quyền|cực)",
    r"\bưu đãi (đặc biệt|hấp dẫn|ngon|nhân đôi)", r"\btiết kiệm ngay\b",
)
_PROMO = re.compile("|".join(f"(?:{p})" for p in PROMO_PATTERNS), re.IGNORECASE)

_SENTENCE = re.compile(r"(.+?(?:\.{3}|…|[.!?]+)[”\"’)]*)(?=\s|$)|(.+?)$", re.S)
_CLAUSE_SPLIT = re.compile(r"(?<=,)\s+|\s+(?=[–—]\s)")
_WORD = re.compile(r"\w+", re.UNICODE)
_VOWELS = re.compile(r"[aeiouy]+")


@dataclass(frozen=True)
class PausePolicy:
    """Khoảng lặng chèn thêm (mili giây) sau cụm, theo dấu kết thúc cụm. Mỗi cụm còn giữ khoảng 0,1 s lặng tự
    nhiên ở hai đầu (RenderConfig.edge_keep_s), nên khoảng ngừng nghe được dài hơn số này chừng 0,2 s. jitter:
    lệch ± tối đa chừng này theo thứ tự cụm, để nhịp không đều như máy đếm."""

    comma: int = 150             # câu dài bị chia ở dấu phẩy
    period: int = 300
    exclaim: int = 280
    question: int = 350
    ellipsis: int = 480          # "chỉ với…" rồi mới đọc giá
    line: int = 350              # tối thiểu giữa hai dòng (đoạn) của kịch bản
    heading_before: int = 650    # sang phần mới
    heading_after: int = 380
    end: int = 500               # lặng cuối file
    jitter: int = 40


DEFAULT_PAUSES = PausePolicy()


@dataclass(frozen=True)
class PacePolicy:
    """Hệ số nhân với tốc độ đích theo loại cụm (ưu tiên từ trên xuống: chốt > hô ngắn > khuyến mại > liệt
    kê > đề mục > kể)."""

    narration: float = 1.05
    listing: float = 1.12          # cụm từ list_min_syllables âm tiết và có từ 3 dấu phẩy
    heading: float = 0.97
    promo: float = 0.92
    punch: float = 0.88            # cụm hô ngắn: tới punch_max_syllables âm tiết, kết thúc bằng "!"
    reveal: float = 0.85           # cụm ngay sau dấu ba chấm ("…99 nghìn đồng!")
    list_min_syllables: int = 18
    punch_max_syllables: int = 6


DEFAULT_PACE = PacePolicy()


@dataclass
class Chunk:
    """Một lần sinh giọng. text: lời gốc (để soát), tts_text: lời đưa vào TTS."""

    text: str
    tts_text: str
    style: Style
    pause_after_ms: int
    line_index: int
    pace: float = 1.0
    pace_reason: str = "kể"
    meta: dict[str, object] = field(default_factory=dict)


def _lexicon_pattern(lexicon: Mapping[str, str]) -> re.Pattern[str]:
    keys = sorted(lexicon, key=len, reverse=True)
    return re.compile(r"(?<!\w)(" + "|".join(re.escape(k) for k in keys) + r")(?!\w)", re.IGNORECASE)


_LEX_CACHE: dict[int, tuple[re.Pattern[str], dict[str, str]]] = {}


def spoken_text(text: str, lexicon: Mapping[str, str] = LEXICON) -> str:
    """Lời đưa vào TTS: NFC, bỏ ngoặc kép, đổi tên riêng theo bảng đọc, gạch ngang giữa câu thành dấu phẩy, số
    kèm K ("139K") thành "139 nghìn". normalize_vi của adapter lo phần số."""
    key = id(lexicon)
    if key not in _LEX_CACHE:
        _LEX_CACHE[key] = (_lexicon_pattern(lexicon), {k.casefold(): v for k, v in lexicon.items()})
    pattern, table = _LEX_CACHE[key]
    out = unicodedata.normalize("NFC", text)
    out = re.sub(r"[“”\"«»]", "", out)
    out = re.sub(r"(\d)\s*[kK]\b", r"\1 nghìn", out)
    out = pattern.sub(lambda m: table[m.group(1).casefold()], out)
    out = re.sub(r"\s+[–—-]\s+", ", ", out)
    out = re.sub(r"\s+", " ", out).strip()
    return out


def count_syllables(text: str) -> int:
    total = 0
    for word in _WORD.findall(text):
        base = "".join(c for c in unicodedata.normalize("NFD", word.lower()) if not unicodedata.combining(c))
        if base.isdigit():
            total += max(1, len(base))     # ước lượng: số đọc thành nhiều âm tiết
            continue
        total += len(_VOWELS.findall(base.replace("đ", "d"))) or 1
    return total


def split_sentences(text: str) -> list[tuple[int, int]]:
    """Các khoảng (start, end) của câu trên text, giữ dấu câu và ngoặc đóng."""
    out: list[tuple[int, int]] = []
    for m in _SENTENCE.finditer(text):
        a, b = m.span()
        while a < b and text[a].isspace():
            a += 1
        while b > a and text[b - 1].isspace():
            b -= 1
        if a < b:
            out.append((a, b))
    return out


def split_clauses(text: str, start: int, end: int) -> list[tuple[int, int]]:
    """Mệnh đề tách ở dấu phẩy và gạch ngang."""
    out: list[tuple[int, int]] = []
    pos = start
    for m in _CLAUSE_SPLIT.finditer(text, start, end):
        if m.start() > pos:
            out.append((pos, m.start()))
        pos = m.end()
    if pos < end:
        out.append((pos, end))
    return out


def _overlaps(a: int, b: int, spans: Sequence[tuple[int, int]]) -> bool:
    return any(s < b and a < e for s, e in spans)


def is_promo(text: str) -> bool:
    return bool(_PROMO.search(text))


def _ending(text: str) -> str:
    t = text.rstrip("”\"’) ")
    if t.endswith(("…", "...")):
        return "ellipsis"
    if t.endswith("?"):
        return "question"
    if t.endswith("!"):
        return "exclaim"
    if t.endswith("."):
        return "period"
    if t.endswith((",", ";", ":")):
        return "comma"
    return "none"


def _pause_for(text: str, pol: PausePolicy) -> int:
    return {"ellipsis": pol.ellipsis, "question": pol.question, "exclaim": pol.exclaim, "period": pol.period,
            "comma": pol.comma, "none": pol.comma}[_ending(text)]


def split_long(text: str, max_syllables: int) -> list[str]:
    """Cụm dài hơn max_syllables âm tiết chia ở dấu phẩy thành các phần gần bằng nhau (câu liệt kê dài:
    IndexTTS đọc sai nhiều hơn và người nghe khó theo). Không có dấu phẩy thì giữ nguyên."""
    total = count_syllables(text)
    if max_syllables <= 0 or total <= max_syllables:
        return [text]
    clauses = [text[a:b] for a, b in split_clauses(text, 0, len(text))]
    if len(clauses) < 2:
        return [text]
    n = -(-total // max_syllables)
    target = total / n
    out: list[str] = []
    buf: list[str] = []
    acc = 0
    for i, clause in enumerate(clauses):
        syl = count_syllables(clause)
        if buf and acc + syl > max_syllables:
            out.append(" ".join(buf))
            buf, acc = [], 0
        buf.append(clause)
        acc += syl
        rest = sum(count_syllables(c) for c in clauses[i + 1:])
        if acc >= target and rest >= 4:
            out.append(" ".join(buf))
            buf, acc = [], 0
    if buf:
        out.append(" ".join(buf))
    return out


def pace_for(text: str, style: Style, *, after_ellipsis: bool,
             pol: PacePolicy = DEFAULT_PACE) -> tuple[float, str]:
    """(hệ số nhịp, lý do) của một cụm."""
    syl = count_syllables(text)
    if after_ellipsis:
        return pol.reveal, "chốt sau dấu ba chấm"
    if syl <= pol.punch_max_syllables and _ending(text) == "exclaim":
        return pol.punch, "hô ngắn"
    if style == "promo":
        return pol.promo, "khuyến mại"
    if syl >= pol.list_min_syllables and text.count(",") >= 3:
        return pol.listing, "liệt kê"
    if style == "heading":
        return pol.heading, "đề mục"
    return pol.narration, "kể"


def plan_line(line: ScriptLine, line_index: int, pol: PausePolicy = DEFAULT_PAUSES, *,
              min_syllables: int = 4, max_syllables: int = 30, pace: PacePolicy = DEFAULT_PACE,
              lexicon: Mapping[str, str] = LEXICON, reveal_min_syllables: int = 8) -> list[Chunk]:
    text = line.text
    if line.kind == "heading":
        factor, reason = pace_for(text, "heading", after_ellipsis=False, pol=pace)
        return [Chunk(text=text, tts_text=spoken_text(text, lexicon), style="heading",
                      pause_after_ms=pol.heading_after, line_index=line_index, pace=factor,
                      pace_reason=reason)]
    groups: list[tuple[list[str], bool]] = []
    buf: list[str] = []
    buf_emph = False
    for sa, sb in split_sentences(text):
        sentence = text[sa:sb]
        emph = _overlaps(sa, sb, line.bold) or is_promo(sentence)
        if buf:
            joined = " ".join(buf)
            ellipsis = _ending(joined) == "ellipsis"
            # Phần chốt ngắn sau "…" không phải giá/khuyến mại ("cứ phải gọi là… ngon quên lối về!"): đọc liền
            # một lần. Tách riêng thì model kéo dài cụm ngắn (~2 âm tiết/s) rồi bị ép nhanh gần 2 lần sau một
            # khoảng nghỉ dài, nghe lủng củng (đo 15/12/2026). Giá in đậm vẫn tách để nhấn.
            short_tail = ellipsis and not emph and count_syllables(sentence) < reveal_min_syllables
            suspense = ellipsis and count_syllables(joined) >= min_syllables and not short_tail
            too_long = (count_syllables(joined) + count_syllables(sentence) > max_syllables
                        and not short_tail)
            if suspense or too_long:
                groups.append((buf, buf_emph))
                buf, buf_emph = [], False
        buf.append(sentence)
        buf_emph = buf_emph or emph
    if buf:
        groups.append((buf, buf_emph))
    out: list[Chunk] = []
    for sentences, emph in groups:
        for part in split_long(" ".join(sentences), max_syllables):
            style: Style = "promo" if emph else "normal"
            after = bool(out) and _ending(out[-1].text) == "ellipsis"
            factor, reason = pace_for(part, style, after_ellipsis=after, pol=pace)
            out.append(Chunk(text=part, tts_text=spoken_text(part, lexicon), style=style,
                             pause_after_ms=_pause_for(part, pol), line_index=line_index, pace=factor,
                             pace_reason=reason))
    if out:
        out[-1].pause_after_ms = max(out[-1].pause_after_ms, pol.line)
    return out


def plan_script(script: Script, pol: PausePolicy = DEFAULT_PAUSES, *, min_syllables: int = 4,
                max_syllables: int = 30, pace: PacePolicy = DEFAULT_PACE,
                lexicon: Mapping[str, str] = LEXICON, reveal_min_syllables: int = 8,
                merge_short_syllables: int = 6, merge_max_syllables: int = 20) -> list[Chunk]:
    """Toàn bộ cụm của kịch bản theo thứ tự đọc; nghỉ trước đề mục cộng vào cụm đứng trước; cụm kể rất ngắn
    gộp vào cụm kể liền sau (merge_short)."""
    out: list[Chunk] = []
    for i, line in enumerate(script.lines):
        chunks = plan_line(line, i, pol, min_syllables=min_syllables, max_syllables=max_syllables,
                           pace=pace, lexicon=lexicon, reveal_min_syllables=reveal_min_syllables)
        if not chunks:
            continue
        if line.kind == "heading" and out:
            out[-1].pause_after_ms = max(out[-1].pause_after_ms, pol.heading_before)
        out.extend(chunks)
    out = merge_short(out, short_syllables=merge_short_syllables, max_syllables=merge_max_syllables,
                      pace=pace)
    for k, chunk in enumerate(out):
        if pol.jitter > 0:
            # lệch tất định theo thứ tự cụm: -jitter..+jitter, bước jitter/4
            chunk.pause_after_ms = max(0, chunk.pause_after_ms + ((k * 7) % 9 - 4) * pol.jitter // 4)
    if out:
        out[-1].pause_after_ms = pol.end
    return out


def merge_short(chunks: Sequence[Chunk], *, short_syllables: int = 6, max_syllables: int = 20,
                pace: PacePolicy = DEFAULT_PACE) -> list[Chunk]:
    """Gộp cụm kể (normal) rất ngắn với cụm kể liền sau, khi tổng không quá max_syllables âm tiết.

    Đọc riêng một câu vài chữ ("Còn chần chờ gì nữa?"), IndexTTS không có ngữ cảnh: kéo dài chữ, ngập ngừng
    giữa câu, có khi kêu thêm âm thừa ở cuối vì không biết lúc nào dừng (đo 15/12/2026). Đọc liền với câu sau
    thì model tự ngừng ngắn ở dấu câu. Không gộp đề mục, khuyến mại, cụm chốt sau dấu ba chấm, và cụm kết thúc
    bằng "…" (giữ chỗ ngừng lấy đà)."""
    out: list[Chunk] = []
    for chunk in chunks:
        prev = out[-1] if out else None
        if prev is not None and prev.style == "normal" and chunk.style == "normal" \
                and _ending(prev.text) != "ellipsis" and chunk.pace_reason != "chốt sau dấu ba chấm" \
                and min(count_syllables(prev.text), count_syllables(chunk.text)) <= short_syllables \
                and count_syllables(prev.text) + count_syllables(chunk.text) <= max_syllables:
            text = f"{prev.text} {chunk.text}"
            factor, reason = pace_for(text, "normal", after_ellipsis=False, pol=pace)
            out[-1] = Chunk(text=text, tts_text=f"{prev.tts_text} {chunk.tts_text}", style="normal",
                            pause_after_ms=chunk.pause_after_ms, line_index=prev.line_index, pace=factor,
                            pace_reason=reason, meta={**prev.meta, "merged": True})
            continue
        out.append(chunk)
    return out


__all__ = ["Chunk", "LEXICON", "PacePolicy", "PausePolicy", "count_syllables", "is_promo", "merge_short",
           "pace_for", "plan_line", "plan_script",
           "split_long", "spoken_text", "split_clauses", "split_sentences"]
