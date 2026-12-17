"""Ngân sách độ dài lời Việt theo ÂM TIẾT (docs/adr/0993).

Lời Việt được đọc bằng TTS với tốc độ nói tự nhiên đo được của preset
(``stages.tts.duration.sec_per_syllable``, indextts25_vi 0,24 giây mỗi âm tiết), nên độ dài một câu dịch đo
bằng số âm tiết đọc ra chứ không bằng số ký tự:

- ``count_syllables(text)``: đếm âm tiết của câu SAU ``normalize_vi`` (cùng hàm khâu tts dùng), nên số, đơn
  vị, ngày giờ, chữ viết tắt tính như khi đọc ("19" là "mười chín" = 2; "50.000đ" là "năm mươi nghìn đồng"
  = 4). Dấu câu không tính. Mỗi từ tiếng Việt là một âm tiết; từ nước ngoài (tên riêng Latin, pinyin) đếm
  theo số cụm nguyên âm, bỏ "e" câm cuối từ ("Steve" 1, "VisionQuest" 3); chữ viết tắt viết hoa 2–3 chữ cái
  không phải âm tiết tiếng Việt đọc từng chữ ("FBI" 3); từ không có nguyên âm ("hmm") tính 1; chữ Hán còn sót
  mỗi chữ 1. Bản TypeScript ở web/src/shared/syllables.ts; hai bên cùng kiểm bằng
  schemas/fixtures/text/vi_syllables.json (sinh bằng scripts/gen_vi_syllables.py).
- ``vi_max_syllables(start, end, sec_per_syllable)`` = floor(độ dài khe / sec_per_syllable), ít nhất 1: trần
  cứng để lời Việt không lấn sang câu sau.
- ``vi_min_syllables(max, min_fill)`` = max(1, ceil(min_fill × max)); min_fill là
  ``options.translation.min_fill`` (mặc định 0,85, docs/adr/1008): câu dịch nên lấp khoảng thời gian câu gốc nói, không ngắn
  hơn nhiều.
- ``compute_syllable_budget(seg, ...)``: ngân sách của một câu, tính trên THỜI GIAN NÓI THẬT của câu gốc
  (``speech_seconds``: theo mốc từng từ của asr, bỏ khoảng lặng từ 1 giây trở lên giữa hai từ; không có mốc
  từ thì là độ dài khe) và so NHỊP NÓI (âm tiết/giây) của hai ngôn ngữ (docs/adr/0998): tối đa là số âm tiết
  giọng Việt đọc hết trong thời gian nói đó, ở nhịp tự nhiên của giọng (1 / sec_per_syllable) hoặc nhịp của
  câu gốc nếu diễn viên nói nhanh hơn, nhưng không quá ``MAX_RATE_GAIN`` lần nhịp tự nhiên; không vượt trần
  của khe ở nhịp đó. Tối thiểu là min_fill phần số âm tiết đọc ở nhịp giọng dự kiến (``pace_gain``: giọng Việt
  bám cảm xúc câu gốc nên diễn viên nói nhanh thì giọng cũng nhanh, docs/adr/1038) và không vượt 1,5 lần số âm
  tiết của câu gốc (``CONTENT_RATIO``). Khe dài vì nhạc hay khoảng lặng không còn cho bản dịch dài gấp đôi, gấp ba câu gốc
  (kiểm thật trên trailer: "Something we fought this day is done." nói 2,18 giây trong khe 6,24 giây, tối
  đa cũ 26 âm tiết, LLM dịch 13 âm tiết, giọng đọc 3,01 giây; tối đa mới 9).
- ``resolve_sec_per_syllable(cfg, profile, job_options)``: sec_per_syllable của khối tts đã gộp profile và
  preset của job (options.tts.adapter), thiếu thì 0,24.

vi_max_chars (ký tự) vẫn được tính để tương thích nhưng prompt và hậu kiểm dùng âm tiết.
"""

from __future__ import annotations

import math
import re
import unicodedata
from typing import Any, Mapping

from dubcore.tts.vi_normalize import normalize_vi

DEFAULT_SEC_PER_SYLLABLE = 0.24   # indextts25_vi (configs/pipeline.yaml stages.tts.duration.sec_per_syllable)
DEFAULT_MIN_FILL = 0.85            # options.translation.min_fill mặc định
LONG_PAUSE_S = 1.0                # khoảng lặng giữa hai từ từ 1 giây trở lên không phải thời gian nói
CONTENT_RATIO = 1.5               # tối thiểu không quá 1,5 lần số âm tiết của câu gốc
MAX_RATE_GAIN = 1.3               # diễn viên nói nhanh: giọng Việt theo nhịp đó tới 1,3 lần nhịp tự nhiên
                                  # (= max_total_speedup mặc định, dubcore.mix.plan.DEFAULT_BUDGET)
# Giọng Việt đọc theo cảm xúc câu gốc (ADR 1020) nên diễn viên nói nhanh thì giọng cũng đọc nhanh hơn
# sec_per_syllable. Đo 139 câu của 9 job (docs/adr/1038): gốc dưới 4,5 âm tiết/giây giọng đọc khoảng 4,1; 5,5 thì
# 4,5; 6,5 thì 5,0; trên 7 thì 6,1. Mỗi âm tiết/giây vượt PACE_FROM nhịp giọng tăng PACE_SLOPE lần.
PACE_FROM = 4.5
PACE_SLOPE = 0.1
CROSSTALK_FILL = 0.8              # câu nói chồng (talk_room_s): nhắm từ chừng này số âm tiết của câu gốc
_EPS = 1e-9                       # 2,4 / 0,24 = 9,9999… vẫn là 10 âm tiết

# Một "từ": chuỗi chữ hoặc số (không gồm "_"), cho phép nháy đơn ở giữa ("don't", "I'm" là một từ).
_TOKEN = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")
_VOWEL_GROUP = re.compile(r"[aeiouy]+")
_CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3040-\u30ff\uac00-\ud7af"
                  r"\U00020000-\U0002ebef\U00030000-\U0003134f]")
# Dấu thanh tiếng Việt (huyền, sắc, ngã, hỏi, nặng); giữ dấu mũ, trăng, móc để nhận âm tiết tiếng Việt.
_TONE_MARKS = frozenset("\u0300\u0301\u0303\u0309\u0323")
# Hình dạng một âm tiết tiếng Việt (đã bỏ dấu thanh, chữ thường): phụ âm đầu, cụm nguyên âm, phụ âm cuối.
_VI_SYLLABLE = re.compile(r"^(?:ngh|ng|nh|ch|gh|gi|kh|ph|qu|th|tr|[bcdđghklmnpqrstvx])?"
                          r"[aăâeêioôơuưy]{1,3}(?:ch|ng|nh|[cmnpt])?$")
_SILENT_E = re.compile(r"[^aeiouy]e$")             # "Steve", "Mike": e cuối không đọc
_SILENT_ES = re.compile(r"[^aeiouyszxcgh]es$")     # "James", "Charles": es cuối không thành âm tiết riêng
_LE_END = re.compile(r"[^aeiouy]le$")              # "Apple", "Little": le cuối vẫn là một âm tiết


def _strip_tones(word: str) -> str:
    decomposed = unicodedata.normalize("NFD", word)
    return unicodedata.normalize("NFC", "".join(c for c in decomposed if c not in _TONE_MARKS))


def _ascii_base(word: str) -> str:
    """Bỏ mọi dấu (ă â ê ô ơ ư về a e o u, đ về d) để đếm cụm nguyên âm."""
    decomposed = unicodedata.normalize("NFD", word.replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def is_vietnamese_syllable(word: str) -> bool:
    """Từ có hình dạng một âm tiết tiếng Việt (bỏ dấu thanh): "người", "khuya", "quốc", "gì"."""
    return bool(_VI_SYLLABLE.match(_strip_tones(word.lower())))


def word_syllables(word: str) -> int:
    """Số âm tiết đọc ra của một từ (đã qua normalize_vi)."""
    if not word:
        return 0
    cjk = len(_CJK.findall(word))
    if cjk:
        rest = _CJK.sub(" ", word)
        return cjk + sum(word_syllables(w) for w in _TOKEN.findall(rest))
    if word.isdigit():                       # chữ số còn sót (normalize_vi đã đọc hết số): đọc từng chữ số
        return len(word)
    letters = [c for c in word if c.isalpha()]
    upper = len(letters) >= 2 and all(c.isupper() for c in letters)
    if upper and len(letters) <= 3 and not is_vietnamese_syllable(word):
        return len(letters)                  # FBI, TV, USA: đọc từng chữ cái
    base = _ascii_base(word.lower()).replace("'", "").replace("’", "")
    groups = len(_VOWEL_GROUP.findall(base))
    if groups == 0:
        return len(letters) if upper else 1  # "hmm", "shh" một âm tiết; "BBC" đã đọc từng chữ ở trên
    if groups > 1 and (_SILENT_E.search(base) and not _LE_END.search(base) or _SILENT_ES.search(base)):
        groups -= 1
    return groups


def count_syllables(text: str | None) -> int:
    """Số âm tiết đọc ra của lời Việt, đếm trên normalize_vi(text); dấu câu không tính."""
    if not text:
        return 0
    return sum(word_syllables(w) for w in _TOKEN.findall(normalize_vi(text)))


def slot_seconds(start: float, end: float) -> float:
    """Độ dài khe làm tròn 10 ms (mốc thời gian của API có 2 chữ số thập phân)."""
    return max(0.0, round(float(end) - float(start), 2))


def _sps(sec_per_syllable: float | None) -> float:
    return float(sec_per_syllable) if sec_per_syllable and sec_per_syllable > 0 else DEFAULT_SEC_PER_SYLLABLE


def vi_max_syllables(start: float, end: float, sec_per_syllable: float = DEFAULT_SEC_PER_SYLLABLE) -> int:
    """floor(độ dài khe / sec_per_syllable), không nhỏ hơn 1: 2,68 giây ở 0,24 s/âm tiết là 11."""
    return max(1, int(math.floor(slot_seconds(start, end) / _sps(sec_per_syllable) + _EPS)))


def vi_min_syllables(max_syllables: int, min_fill: float = DEFAULT_MIN_FILL) -> int:
    """max(1, ceil(min_fill × vi_max_syllables)): 11 âm tiết tối đa thì tối thiểu 8."""
    fill = min(1.0, max(0.0, float(min_fill)))
    return max(1, int(math.ceil(fill * int(max_syllables) - _EPS)))


def syllable_budget(start: float, end: float, sec_per_syllable: float = DEFAULT_SEC_PER_SYLLABLE,
                    min_fill: float = DEFAULT_MIN_FILL, *, speech: float | None = None,
                    source_syllables: int | None = None, room: float = 0.0) -> tuple[int, int]:
    """(vi_min_syllables, vi_max_syllables) của một khe theo thời gian nói thật (speech, mặc định cả khe).

    Tối đa: floor(speech × nhịp cho phép), nhịp cho phép là nhịp tự nhiên của giọng Việt
    (1 / sec_per_syllable) nâng lên theo nhịp câu gốc (source_syllables / speech) khi diễn viên nói nhanh hơn,
    tới MAX_RATE_GAIN lần, kể cả khi câu nói kín khe (docs/adr/1038). Tối thiểu: min_fill phần số âm tiết đọc
    hết speech ở nhịp giọng dự kiến (pace_gain), không quá CONTENT_RATIO lần source_syllables. 2,18 giây nói 9
    âm tiết (4,1 âm tiết/giây, chậm hơn giọng 0,24 s/âm tiết = 4,2) trong khe 6,24 giây: (7, 9). room: số
    giây được
    nói dư đè lên người khác ở chỗ hai người nói chồng (talk_room_s, docs/adr/1039), chỉ nới tối đa, tính
    ở nhịp tự nhiên."""
    sps = _sps(sec_per_syllable)
    slot = slot_seconds(start, end)
    said = slot if speech is None or speech <= 0 else min(slot, float(speech))
    gain = 1.0                                       # nhịp cho phép / nhịp tự nhiên của giọng
    if source_syllables and said > 0:
        gain = min(MAX_RATE_GAIN, max(1.0, int(source_syllables) / said * sps))
    top = max(1, int(math.floor(said / sps * gain + _EPS)))
    if room > 0:
        top = max(top, int(math.floor((said + float(room)) / sps + _EPS)))
    basis = max(1, min(top, int(math.floor(said / sps * pace_gain(source_syllables, said) + _EPS))))
    low = vi_min_syllables(basis, min_fill)
    if source_syllables:
        low = min(low, max(1, int(math.ceil(CONTENT_RATIO * int(source_syllables) - _EPS))))
    return min(low, top), top


def pace_gain(source_syllables: int | None, speech: float) -> float:
    """Nhịp giọng Việt dự kiến của câu so với nhịp tự nhiên (1..MAX_RATE_GAIN): diễn viên nói nhanh hơn
    PACE_FROM âm tiết/giây thì giọng Việt, bám cảm xúc câu gốc, cũng đọc nhanh lên (docs/adr/1038)."""
    if not source_syllables or speech <= 0:
        return 1.0
    rate = int(source_syllables) / speech
    return min(MAX_RATE_GAIN, max(1.0, 1.0 + PACE_SLOPE * (rate - PACE_FROM)))


def speech_seconds(seg: Mapping[str, Any]) -> float:
    """Thời gian nói thật của câu gốc theo mốc từng từ (segments[].words của asr): các từ cách nhau dưới
    LONG_PAUSE_S gộp thành một đoạn nói, cộng độ dài các đoạn; mốc từ cắt trong khe. Không có mốc từ dùng
    được thì là độ dài khe."""
    start, end = float(seg["start"]), float(seg["end"])
    slot = slot_seconds(start, end)
    spans: list[tuple[float, float]] = []
    for w in seg.get("words") or []:
        if not isinstance(w, Mapping):
            continue
        try:
            a, b = max(start, float(w["start"])), min(end, float(w["end"]))
        except (KeyError, TypeError, ValueError):
            continue
        if b > a:
            spans.append((a, b))
    if not spans:
        return slot
    spans.sort()
    total = 0.0
    cur_a, cur_b = spans[0]
    for a, b in spans[1:]:
        if a - cur_b < LONG_PAUSE_S:
            cur_b = max(cur_b, b)
        else:
            total += cur_b - cur_a
            cur_a, cur_b = a, b
    total += cur_b - cur_a
    return min(slot, round(total, 2))


def _room(seg: Mapping[str, Any]) -> float:
    """talk_room_s của câu (dubcore.core.crosstalk.annotate_rooms), không có thì 0."""
    value = seg.get("talk_room_s")
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else 0.0


def compute_syllable_budget(seg: Mapping[str, Any], sec_per_syllable: float = DEFAULT_SEC_PER_SYLLABLE,
                            min_fill: float = DEFAULT_MIN_FILL) -> tuple[int, int]:
    """(vi_min_syllables, vi_max_syllables) tính mới cho một câu của job.json từ start/end, words và text
    (câu gốc)."""
    source = count_syllables(str(seg.get("text") or ""))
    return syllable_budget(seg["start"], seg["end"], sec_per_syllable, min_fill,
                           speech=speech_seconds(seg), source_syllables=source or None, room=_room(seg))


def syllable_target(seg: Mapping[str, Any], low: int, top: int,
                    sec_per_syllable: float = DEFAULT_SEC_PER_SYLLABLE) -> int:
    """Số âm tiết nên nhắm tới (docs/adr/1008, 1038): số âm tiết giọng Việt đọc vừa hết thời gian nói
    thật của câu
    gốc ở nhịp giọng dự kiến (floor(speech / sec_per_syllable × pace_gain)), kẹp trong [low, top]."""
    slot = slot_seconds(seg["start"], seg["end"])
    said = min(slot, speech_seconds(seg)) if slot > 0 else 0.0
    gain = pace_gain(count_syllables(str(seg.get("text") or "")), said)
    want = int(math.floor(said / _sps(sec_per_syllable) * gain + _EPS))
    if _room(seg) > 0:      # hai người nói chồng: đủ ý trước, không rút cho vừa khe bị người kia cắt ngắn
        want = max(want, int(math.ceil(CROSSTALK_FILL * count_syllables(str(seg.get("text") or "")))))
    return max(int(low), min(int(top), want))


def compute_syllable_plan(seg: Mapping[str, Any], sec_per_syllable: float = DEFAULT_SEC_PER_SYLLABLE,
                          min_fill: float = DEFAULT_MIN_FILL) -> tuple[int, int, int]:
    """(vi_min_syllables, vi_max_syllables, số âm tiết mục tiêu) của một câu: ngân sách của
    compute_syllable_budget kèm syllable_target để prompt nêu một con số cụ thể cần nhắm tới."""
    low, top = compute_syllable_budget(seg, sec_per_syllable, min_fill)
    return low, top, syllable_target(seg, low, top, sec_per_syllable)


def segment_syllable_budget(seg: Mapping[str, Any], sec_per_syllable: float = DEFAULT_SEC_PER_SYLLABLE,
                            min_fill: float = DEFAULT_MIN_FILL) -> tuple[int, int]:
    """(min, max) đã lưu trong job.json (vi_min_syllables, vi_max_syllables), thiếu thì tính mới."""
    lo, hi = seg.get("vi_min_syllables"), seg.get("vi_max_syllables")
    if _positive_int(hi):
        return (lo if _positive_int(lo) and lo <= hi else vi_min_syllables(hi, min_fill)), hi
    return compute_syllable_budget(seg, sec_per_syllable, min_fill)


def length_flags(vi: str | None, min_syllables: int | None, max_syllables: int | None) -> tuple[bool, bool]:
    """(too_long, too_short) của lời Việt theo số âm tiết; câu chưa có lời thì cả hai False."""
    if not isinstance(vi, str) or not vi.strip():
        return False, False
    n = count_syllables(vi)
    too_long = isinstance(max_syllables, int) and n > max_syllables
    too_short = isinstance(min_syllables, int) and n < min_syllables
    return bool(too_long), bool(too_short)


def _positive_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def min_fill_of(options: Mapping[str, Any] | None) -> float:
    """options.translation.min_fill (0 < x <= 1), không có hoặc sai thì DEFAULT_MIN_FILL (0,85)."""
    value = (((options or {}).get("translation") or {}).get("min_fill"))
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < float(value) <= 1:
        return float(value)
    return DEFAULT_MIN_FILL


def sec_per_syllable_of(tts_stage: Mapping[str, Any] | None) -> float:
    """duration.sec_per_syllable của khối stages.tts đã gộp, thiếu hoặc sai thì 0,24."""
    value = (((tts_stage or {}).get("duration")) or {}).get("sec_per_syllable")
    if isinstance(value, (int, float)) and not isinstance(value, bool) and float(value) > 0:
        return float(value)
    return DEFAULT_SEC_PER_SYLLABLE


def resolve_sec_per_syllable(cfg: Mapping[str, Any], profile: str,
                             job_options: Mapping[str, Any] | None = None) -> float:
    """sec_per_syllable của adapter TTS mà job sẽ dùng: khối stages.tts -> profile -> preset của
    options.tts.adapter (dubcore.core.registry.resolve_stage). Cấu hình lỗi thì 0,24."""
    from dubcore.core.interfaces import AdapterError
    from dubcore.core.registry import resolve_stage

    try:
        st = resolve_stage(cfg, "tts", profile, 0, None, job_options)
    except (AdapterError, KeyError, TypeError, ValueError):
        return DEFAULT_SEC_PER_SYLLABLE
    return sec_per_syllable_of(st)


__all__ = [
    "CONTENT_RATIO", "DEFAULT_MIN_FILL", "DEFAULT_SEC_PER_SYLLABLE", "LONG_PAUSE_S", "MAX_RATE_GAIN", "PACE_FROM",
    "PACE_SLOPE",
    "compute_syllable_budget", "compute_syllable_plan", "count_syllables", "is_vietnamese_syllable", "length_flags", "min_fill_of", "pace_gain",
    "resolve_sec_per_syllable", "sec_per_syllable_of", "segment_syllable_budget", "slot_seconds", "syllable_target",
    "speech_seconds", "syllable_budget", "vi_max_syllables", "vi_min_syllables", "word_syllables",
]
