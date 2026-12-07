"""Chuẩn hoá văn bản tiếng Việt trước khi đọc (normalize_vi), dùng chung cho khâu tts, adapter TTS và
ước lượng thời lượng (estimate_speech_seconds).

Một hàm duy nhất cho chuẩn bị dữ liệu fine-tune và lúc suy luận (mục Rủi ro: lệch chuẩn hoá giữa huấn luyện
và suy luận). Hàm chỉ đổi những thứ TTS không đọc được thành chữ, giữ dấu câu và chữ hoa/thường (adapter tự
đổi chữ thường nếu model học trên chữ thường, ví dụ f5tts_vi):

- NFC, bỏ ký tự rộng 0, khoảng trắng lạ thành dấu cách, gộp dấu cách thừa.
- Số đếm theo cách đọc miền Bắc: 21 "hai mươi mốt", 24 "hai mươi tư", 15 "mười lăm", 105 "một trăm linh
  năm", 2024 "hai nghìn không trăm hai mươi tư", 1.000.000 "một triệu"; số thập phân đọc "phẩy"
  (3,5 "ba phẩy năm"); chuỗi số bắt đầu bằng 0 (số điện thoại, mã) đọc từng chữ số.
- Ngày (12/10/2026, 30/4), tháng (10/2026), giờ (10:30, 8h15), khoảng (10-15), phân số (1/2), số âm,
  thứ tự ("thứ 4" -> "thứ tư", "thứ 1" -> "thứ nhất"), số La Mã sau "thế kỷ", "thứ", "chương"...
- Đơn vị và tiền tệ đi kèm số: %, km, m, cm, kg, g, l, ml, km/h, m², °C, đ, VNĐ, USD, $, €, k (nghìn),
  tr (triệu)...; ký hiệu &, @, +, =, × khi đứng riêng.
- Chữ viết tắt thông dụng: TP.HCM, TP., VN, v.v., GS., PGS., TS., ThS., BS., ko, đc, OK.
- Dấu thanh của vần oa, oe, uy không có âm cuối theo kiểu cũ (hoà -> hòa, khoẻ -> khỏe, thuỷ -> thủy), như
  toàn bộ văn bản PhoAudiobook model đã học. Kiểu mới là ký tự khác nên tokenizer tách thành mảnh chữ model
  ít gặp (docs/adr/1027).

Hàm luỹ đẳng: normalize_vi(normalize_vi(x)) == normalize_vi(x). Bản ghi quyết định: docs/adr/0177.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Callable

DIGITS: tuple[str, ...] = ("không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín")
_BILLION = 1_000_000_000
MAX_GROUPED_DIGITS = 15          # chuỗi số dài hơn thì đọc từng chữ số (mã, số tài khoản)
# Chữ cái Latin kể cả chữ Việt có dấu (bỏ × và ÷ nằm giữa dải Latin-1).
_LETTER = "A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f\u1e00-\u1eff"
_NOT_LETTER_BEFORE = r"(?<![" + _LETTER + r"])"
_NOT_LETTER_AFTER = r"(?![" + _LETTER + r"])"

# ---- Đọc số ----


def _read_triple(n: int, leading: bool) -> str:
    """Đọc nhóm ba chữ số 0..999. leading=False nghĩa là có nhóm lớn hơn đứng trước, nên 5 đọc là
    "không trăm linh năm" và 24 là "không trăm hai mươi tư"."""
    hundreds, tens, units = n // 100, (n // 10) % 10, n % 10
    parts: list[str] = []
    if hundreds or not leading:
        parts += [DIGITS[hundreds], "trăm"]
    if tens == 0:
        if units:
            if parts:
                parts.append("linh")
            parts.append(DIGITS[units])
    elif tens == 1:
        parts.append("mười")
        if units == 5:
            parts.append("lăm")
        elif units:
            parts.append(DIGITS[units])
    else:
        parts += [DIGITS[tens], "mươi"]
        if units == 1:
            parts.append("mốt")
        elif units == 4:
            parts.append("tư")
        elif units == 5:
            parts.append("lăm")
        elif units:
            parts.append(DIGITS[units])
    return " ".join(parts)


def _read_below_billion(n: int, leading: bool) -> str:
    parts: list[str] = []
    first = leading
    for value, unit in ((n // 1_000_000, "triệu"), ((n // 1000) % 1000, "nghìn"), (n % 1000, "")):
        if value:
            parts.append(_read_triple(value, first))
            if unit:
                parts.append(unit)
            first = False
    return " ".join(parts)


def read_number(n: int) -> str:
    """Số nguyên -> chữ: 0 "không", 21 "hai mươi mốt", 2024 "hai nghìn không trăm hai mươi tư",
    1_000_005 "một triệu không trăm linh năm", 2_500_000_000 "hai tỷ năm trăm triệu", -5 "âm năm"."""
    if n < 0:
        return "âm " + read_number(-n)
    if n == 0:
        return DIGITS[0]
    high, low = divmod(n, _BILLION)
    if high:
        text = read_number(high) + " tỷ"
        return f"{text} {_read_below_billion(low, False)}" if low else text
    return _read_below_billion(low, True)


def read_digits(digits: str) -> str:
    """Đọc từng chữ số: "0912" -> "không chín một hai"."""
    return " ".join(DIGITS[int(d)] for d in digits if d.isdigit())


def read_ordinal(n: int) -> str:
    """Số thứ tự sau "thứ": 1 "nhất", 4 "tư", còn lại như số đếm."""
    if n == 1:
        return "nhất"
    if n == 4:
        return "tư"
    return read_number(n)


def _read_month(m: int) -> str:
    return "tư" if m == 4 else read_number(m)


def _read_int_str(digits: str) -> str:
    """Chuỗi chữ số -> chữ: bắt đầu bằng 0 (và dài hơn 1) hoặc quá dài thì đọc từng chữ số."""
    if (len(digits) > 1 and digits.startswith("0")) or len(digits) > MAX_GROUPED_DIGITS:
        return read_digits(digits)
    return read_number(int(digits))


def _read_fraction(digits: str) -> str:
    """Phần sau dấu thập phân: "5" -> "năm", "25" -> "hai mươi lăm", "05" và "125" đọc từng chữ số."""
    if digits.startswith("0") or len(digits) > 2:
        return read_digits(digits)
    return read_number(int(digits))


# Số có thể có dấu nghìn (1.000.000 kiểu Việt hoặc 1,000,000 kiểu Anh) và phần thập phân. Nhóm sau dấu
# đúng 3 chữ số thì là dấu nghìn (1.500 là một nghìn năm trăm), còn lại là dấu thập phân (1,5 và 1.5).
_VI_GROUPED = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?"
_EN_GROUPED = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?"
_NUM = rf"(?:{_VI_GROUPED}|{_EN_GROUPED}|\d+(?:[.,]\d+)?)"


def read_numeral(token: str) -> str:
    """Một số viết bằng chữ số (có thể có dấu nghìn, phần thập phân) -> chữ."""
    if re.fullmatch(_VI_GROUPED, token):                                # 1.000.000 hoặc 1.000,5
        int_part, _, frac = token.partition(",")
        text = read_number(int(int_part.replace(".", "")))
        return f"{text} phẩy {_read_fraction(frac)}" if frac else text
    if re.fullmatch(_EN_GROUPED, token):                                # 1,000,000 hoặc 1,000.5
        int_part, _, frac = token.partition(".")
        text = read_number(int(int_part.replace(",", "")))
        return f"{text} phẩy {_read_fraction(frac)}" if frac else text
    m = re.fullmatch(r"(\d+)[.,](\d+)", token)                          # 3,5 hoặc 3.5
    if m:
        return f"{_read_int_str(m.group(1))} phẩy {_read_fraction(m.group(2))}"
    return _read_int_str(token)


# ---- Bảng đơn vị, tiền tệ, viết tắt ----

# Đơn vị/tiền tệ đứng sau số (so khớp phân biệt hoa thường; khoá dài được thử trước khoá ngắn).
UNITS_AFTER: dict[str, str] = {
    "km/h": "ki lô mét trên giờ", "m/s": "mét trên giây",
    "km²": "ki lô mét vuông", "km2": "ki lô mét vuông",
    "m²": "mét vuông", "m2": "mét vuông", "m³": "mét khối", "m3": "mét khối",
    "cm": "xăng ti mét", "mm": "mi li mét", "km": "ki lô mét", "m": "mét",
    "kg": "ki lô gam", "mg": "mi li gam", "g": "gam",
    "ml": "mi li lít", "l": "lít",
    "°C": "độ C", "°F": "độ F", "°": "độ",
    "%": "phần trăm",
    "VNĐ": "đồng", "VND": "đồng", "vnđ": "đồng", "vnd": "đồng", "đồng": "đồng", "đ": "đồng",
    "USD": "đô la", "usd": "đô la", "$": "đô la", "€": "ơ rô", "EUR": "ơ rô", "£": "bảng", "¥": "yên",
    "k": "nghìn", "K": "nghìn", "tr": "triệu",
    "h": "giờ", "ph": "phút",
}
# Ký hiệu tiền đứng trước số: $100 -> "một trăm đô la".
CURRENCY_BEFORE: dict[str, str] = {"$": "đô la", "€": "ơ rô", "£": "bảng", "¥": "yên"}

_ABBREVIATIONS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(p), r) for p, r in (
        (r"\bTP\.?\s*HCM\b", "thành phố Hồ Chí Minh"),
        (r"\bTP\.\s*(?=[A-ZĐ\u00c0-\u00dd\u1ea0-\u1ef8])", "thành phố "),
        (r"\bTP\s+(?=[A-ZĐ\u00c0-\u00dd\u1ea0-\u1ef8][a-zđ\u00e0-\u00fd\u1ea1-\u1ef9])", "thành phố "),
        (r"\bHCM\b", "Hồ Chí Minh"),
        (r"\bVN\b", "Việt Nam"),
        (r"\bv\.v\.?(?=\W|$)", "vân vân"),
        (r"\bPGS\.?\s*TS\.?(?=\s)", "phó giáo sư tiến sĩ"),
        (r"\bGS\.?\s*TS\.?(?=\s)", "giáo sư tiến sĩ"),
        (r"\bPGS\.(?=\s)", "phó giáo sư"),
        (r"\bGS\.(?=\s)", "giáo sư"),
        (r"\bThS\.(?=\s)", "thạc sĩ"),
        (r"\bTS\.(?=\s)", "tiến sĩ"),
        (r"\bBS\.(?=\s)", "bác sĩ"),
        (_NOT_LETTER_BEFORE + r"[Kk]o" + _NOT_LETTER_AFTER, "không"),
        (_NOT_LETTER_BEFORE + r"[Đđ]c" + _NOT_LETTER_AFTER, "được"),
        (_NOT_LETTER_BEFORE + r"(?:OK|Ok|ok|okay|Okay)" + _NOT_LETTER_AFTER, "ô kê"),
    )
)

_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
# Từ đứng trước d/m báo đó là ngày (không phải phân số); nhóm đầu đã ngụ ý "ngày" nên không thêm chữ "ngày".
_DATE_WORDS_IMPLIED = ("ngày", "mùng", "mồng", "hôm", "sáng", "trưa", "chiều", "tối", "đêm", "lễ")
_DATE_WORDS = (*_DATE_WORDS_IMPLIED, "từ", "đến", "tới", "trước", "sau")


def roman_to_int(s: str) -> int | None:
    """Số La Mã viết đúng chuẩn (I..MMMCMXCIX) -> số nguyên; không hợp lệ thì None."""
    if not s or any(c not in _ROMAN for c in s):
        return None
    total, prev = 0, 0
    for c in reversed(s):
        v = _ROMAN[c]
        total += -v if v < prev else v
        prev = max(prev, v)
    return total if 0 < total < 4000 and _int_to_roman(total) == s else None


def _int_to_roman(n: int) -> str:
    out: list[str] = []
    for value, sym in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"),
                       (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= value:
            out.append(sym)
            n -= value
    return "".join(out)


# ---- Các bước thay thế ----

_SPACES = re.compile(r"[\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000\t\r\n\f\v]+")
_ZERO_WIDTH = re.compile(r"[\u200b-\u200d\u2060\ufeff\u00ad]")
_PREV_WORD = re.compile(r"([" + _LETTER + r"]+)\s*$")


def _preceding_word(text: str, pos: int) -> str:
    m = _PREV_WORD.search(text[max(0, pos - 40):pos])
    return m.group(1).lower() if m else ""


_FULL_DATE = re.compile(r"(?<![\d.,/])(0?[1-9]|[12]\d|3[01])([/.\-])(0?[1-9]|1[0-2])\2(\d{4})(?![\d/])")
_MONTH_YEAR = re.compile(r"(?<![\d.,/])(0?[1-9]|1[0-2])/(\d{4})(?![\d/])")
_DAY_MONTH = re.compile(r"(?<![\d.,/])(0?[1-9]|[12]\d|3[01])/(0?[1-9]|1[0-2])(?![\d/])")


def _sub_dates(text: str) -> str:
    def full(m: re.Match[str]) -> str:
        d, mo, y = int(m.group(1)), int(m.group(3)), int(m.group(4))
        prefix = "" if _preceding_word(m.string, m.start()) in _DATE_WORDS_IMPLIED else "ngày "
        return f"{prefix}{read_number(d)} tháng {_read_month(mo)} năm {read_number(y)}"

    def month_year(m: re.Match[str]) -> str:
        prefix = "" if _preceding_word(m.string, m.start()) == "tháng" else "tháng "
        return f"{prefix}{_read_month(int(m.group(1)))} năm {read_number(int(m.group(2)))}"

    def day_month(m: re.Match[str]) -> str:
        a, b = int(m.group(1)), int(m.group(2))
        word = _preceding_word(m.string, m.start())
        if word not in _DATE_WORDS and a < b:
            return f"{read_number(a)} phần {read_number(b)}"            # "1/2 số tiền": phân số
        prefix = "" if word in _DATE_WORDS_IMPLIED else "ngày "
        return f"{prefix}{read_number(a)} tháng {_read_month(b)}"

    text = _FULL_DATE.sub(full, text)
    text = _MONTH_YEAR.sub(month_year, text)
    return _DAY_MONTH.sub(day_month, text)


_CLOCK = re.compile(r"(?<![\d:.,])([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(?![\d:])")
_HOUR_H = re.compile(r"(?<![\d.,])([01]?\d|2[0-3])h([0-5]\d)?(?![" + _LETTER + r"\d])")


def _sub_times(text: str) -> str:
    def clock(m: re.Match[str]) -> str:
        h, mi, s = int(m.group(1)), int(m.group(2)), m.group(3)
        out = f"{read_number(h)} giờ"
        if mi:
            out += f" {read_number(mi)} phút"
        if s is not None and int(s):
            out += f" {read_number(int(s))} giây"
        return out

    def hour(m: re.Match[str]) -> str:
        h, mi = int(m.group(1)), m.group(2)
        return f"{read_number(h)} giờ" + (f" {read_number(int(mi))}" if mi and int(mi) else "")

    return _HOUR_H.sub(hour, _CLOCK.sub(clock, text))


_ROMAN_AFTER = re.compile(r"\b(thế kỷ|thế kỉ|Thế kỷ|Thế kỉ|thứ|Thứ|chương|Chương|phần|Phần|tập|Tập|hồi|Hồi"
                          r"|khoá|Khoá|khóa|Khóa)\s+([IVXLCDM]+)\b")
_ORDINAL = re.compile(r"\b([Tt]hứ)\s+(\d{1,3})(?!\d|[.,/:]\d)")


def _sub_roman(text: str) -> str:
    def repl(m: re.Match[str]) -> str:
        value = roman_to_int(m.group(2))
        if value is None:
            return m.group(0)
        word = m.group(1)
        return f"{word} {read_ordinal(value) if word.lower() == 'thứ' else read_number(value)}"

    return _ROMAN_AFTER.sub(repl, text)


def _sub_ordinals(text: str) -> str:
    return _ORDINAL.sub(lambda m: f"{m.group(1)} {read_ordinal(int(m.group(2)))}", text)


_UNIT_RE = "|".join(re.escape(k) for k in sorted(UNITS_AFTER, key=len, reverse=True))
_END = r"(?![" + _LETTER + r"\d²³])"
# Khoảng 10-15, 2020–2021, 10-15 km (không áp cho số bắt đầu bằng 0 như số điện thoại). Số trước lớn hơn
# hoặc bằng số sau thì là tỉ số ("3-0" đọc "ba không"), không phải khoảng.
_RANGE = re.compile(r"(?<![\d.,\-–—])((?!0\d)" + _NUM + r")\s?[-–—]\s?((?!0\d)" + _NUM + r")(?![\d.,])"
                    r"(?:\s?(" + _UNIT_RE + r")" + _END + r")?")
# Chiều cao kiểu 1m75: "một mét bảy mươi lăm".
_METER_CM = re.compile(r"(?<![\d.,])(\d)m(\d{1,2})(?![\d" + _LETTER + r"])")
_CURRENCY_FIRST = re.compile(r"([$€£¥])\s?(" + _NUM + r")(?![\d])")
_NEGATIVE = re.compile(r"(^|[\s(\[:=])[-−](" + _NUM + r")(?![\d])")
_NUM_UNIT = re.compile(r"(" + _NUM + r")\s?(" + _UNIT_RE + r")" + _END)
_PLAIN_NUM = re.compile(_NUM)


def _spaced(m: re.Match[str], words: str) -> str:
    """Chèn dấu cách khi số dính vào chữ (U23 -> "U hai mươi ba", 5người -> "năm người")."""
    s, start, end = m.string, m.start(), m.end()
    before = " " if start > 0 and re.match(r"[" + _LETTER + r"]", s[start - 1]) else ""
    after = " " if end < len(s) and re.match(r"[" + _LETTER + r"]", s[end]) else ""
    return f"{before}{words}{after}"


def _range(m: re.Match[str]) -> str:
    a, b, unit = m.group(1), m.group(2), m.group(3)
    va, vb = _value(a), _value(b)
    joiner = " đến " if va is not None and vb is not None and va < vb else " "
    out = f"{read_numeral(a)}{joiner}{read_numeral(b)}"
    return f"{out} {UNITS_AFTER[unit]}" if unit else out


def _value(token: str) -> float | None:
    if re.fullmatch(_VI_GROUPED, token):
        return float(token.replace(".", "").replace(",", "."))
    if re.fullmatch(_EN_GROUPED, token):
        return float(token.replace(",", ""))
    try:
        return float(token.replace(",", "."))
    except ValueError:
        return None


def _sub_numbers(text: str) -> str:
    text = _METER_CM.sub(lambda m: f"{read_number(int(m.group(1)))} mét {read_number(int(m.group(2)))}", text)
    text = _RANGE.sub(_range, text)
    text = _CURRENCY_FIRST.sub(
        lambda m: _spaced(m, f"{read_numeral(m.group(2))} {CURRENCY_BEFORE[m.group(1)]}"), text)
    text = _NEGATIVE.sub(lambda m: f"{m.group(1)}âm {read_numeral(m.group(2))}", text)
    text = _NUM_UNIT.sub(lambda m: _spaced(m, f"{read_numeral(m.group(1))} {UNITS_AFTER[m.group(2)]}"), text)
    return _PLAIN_NUM.sub(lambda m: _spaced(m, read_numeral(m.group(0))), text)


def _sub_symbols(text: str) -> str:
    text = re.sub(r"\s*&\s*", " và ", text)
    text = re.sub(r"(?<=\w)@(?=\w)", " a còng ", text)
    text = re.sub(r"(?<=\s)\+(?=\s)", "cộng", text)
    text = re.sub(r"(?<=\s)=(?=\s)", "bằng", text)
    text = re.sub(r"(?<=\s)[x×](?=\s)", "nhân", text)
    text = text.replace("%", " phần trăm ")
    text = text.replace("°", " độ ")
    return text


def _case_keeper(expansion: str) -> Callable[[re.Match[str]], str]:
    def repl(m: re.Match[str]) -> str:
        return _keep_case(m.group(0), expansion)
    return repl


def _keep_case(original: str, expansion: str) -> str:
    """Viết tắt viết hoa chữ đầu (Ko, Đc, Okay) thì từ thay thế cũng viết hoa chữ đầu; viết hoa toàn bộ
    (OK, TP, VN) thì giữ nguyên bảng thay thế."""
    if len(original) > 1 and original[0].isupper() and not original.isupper() and expansion[:1].islower():
        return expansion[:1].upper() + expansion[1:]
    return expansion


_TONE_MARKS = frozenset("̣̀́̃̉")   # huyền, sắc, ngã, hỏi, nặng (NFD)
_WORD_RE = re.compile(r"[" + _LETTER + r"]+")
# Vần oa, oe, uy đứng cuối âm tiết (không có âm cuối); "qu" + "y" (quý, quỳ) không phải vần uy.
_GLIDE_RHYME = re.compile(r"(.*?)([oO][aAeE]|[uU][yY])")


def _old_style_word(m: re.Match[str]) -> str:
    word = m.group(0)
    decomposed = unicodedata.normalize("NFD", word)
    tones = [c for c in decomposed if c in _TONE_MARKS]
    if len(tones) != 1:
        return word
    base = unicodedata.normalize("NFC", "".join(c for c in decomposed if c not in _TONE_MARKS))
    g = _GLIDE_RHYME.fullmatch(base)
    if g is None or (g.group(2).lower() == "uy" and g.group(1).lower().endswith("q")):
        return word
    head, rhyme = g.group(1), g.group(2)
    return head + unicodedata.normalize("NFC", rhyme[0] + tones[0]) + rhyme[1]


def old_style_tones(text: str) -> str:
    """Đặt dấu thanh của vần oa, oe, uy không có âm cuối ở nguyên âm đầu: "hoà" -> "hòa", "Thuỷ" -> "Thủy",
    "khoẻ" -> "khỏe". Từ có âm cuối (hoàn, khuyết), "quý", "quỳ" giữ nguyên."""
    return _WORD_RE.sub(_old_style_word, text)


_MULTI_SPACE = re.compile(r" {2,}")
_SPACE_BEFORE_PUNCT = re.compile(r" +([,.;:!?…)\]}”’])")
_SPACE_AFTER_OPEN = re.compile(r"([(\[{“‘]) +")


def _cleanup(text: str) -> str:
    text = _MULTI_SPACE.sub(" ", text)
    text = _SPACE_BEFORE_PUNCT.sub(r"\1", text)
    text = _SPACE_AFTER_OPEN.sub(r"\1", text)
    return text.strip()


def normalize_vi(text: str) -> str:
    """Chuẩn hoá câu tiếng Việt cho TTS: NFC, viết tắt, ngày giờ, số, đơn vị và ký hiệu thành chữ.

    Ví dụ: "Hẹn 8h30 ngày 12/10/2026 ở TP.HCM, giá 50.000đ (giảm 15%)." ->
    "Hẹn tám giờ ba mươi ngày mười hai tháng mười năm hai nghìn không trăm hai mươi sáu ở thành phố Hồ Chí
    Minh, giá năm mươi nghìn đồng (giảm mười lăm phần trăm)."
    """
    if not text:
        return ""
    t = unicodedata.normalize("NFC", text)
    t = _ZERO_WIDTH.sub("", t)
    t = _SPACES.sub(" ", t)
    for pattern, repl in _ABBREVIATIONS:
        t = pattern.sub(_case_keeper(repl), t)
    t = _sub_roman(t)
    t = _sub_dates(t)
    t = _sub_times(t)
    t = _sub_ordinals(t)
    t = _sub_numbers(t)
    t = _sub_symbols(t)
    t = old_style_tones(unicodedata.normalize("NFC", t))
    return _cleanup(t)


__all__ = [
    "CURRENCY_BEFORE", "DIGITS", "MAX_GROUPED_DIGITS", "UNITS_AFTER", "normalize_vi", "old_style_tones",
    "read_digits", "read_number", "read_numeral", "read_ordinal", "roman_to_int",
]
