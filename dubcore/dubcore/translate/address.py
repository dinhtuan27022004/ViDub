"""Xưng hô: hậu kiểm "áp xưng hô" (check_address) và gợi ý ma trận (suggest_address).

Thuần Python, không cần GPU, nên dubcore.bench và job_metrics dùng lại được check_address cho metric
"Tỉ lệ câu dùng đúng xưng hô theo ma trận" (term adherence).

So khớp từ xưng hô theo âm tiết trên chữ tiếng Việt đã NFC và chữ thường: "anh" khớp "Sao giờ anh mới
tới?" nhưng không khớp "ánh sáng" hay "thanh". Hai tinh chỉnh so với code của mục Giao diện nội bộ
(docs/adr/0172), đều chỉ làm bớt cờ nhầm:
- ngôi thứ ba "anh ấy", "cô ta", "ông kia"... không tính là gọi người nghe;
- vài từ ghép không phải xưng hô ("chú ý", "cô đơn", "anh hùng", "lông mày", "một mình"...) không tính;
- từ ngắn nằm gọn trong một từ dài hơn đã khớp ("bạn" trong "các bạn") không tính riêng.
Luật vẫn có thể bắt nhầm, nên chỉ gắn cờ address_mismatch để người dùng xem, không tự sửa câu.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence, TypedDict

from dubcore.core.interfaces import AddressSuggestion as AdapterSuggestion
from dubcore.core.interfaces import ProgressFn
from dubcore.translate.api import (
    ADDRESSEE_ALL,
    DEFAULT_GROUP_TERM,
    DEFAULT_SELF_TERM,
    AddressCtx,
    SpeakerInfo,
    TranslateContext,
    is_suggester,
    make_item,
    uses_context,
)

log = logging.getLogger(__name__)

# Bảng từ xưng hô thông dụng (mục Giao diện nội bộ: anh, em, chị, ông, bà, cậu, tớ, tao, mày, sếp...).
COMMON_TERMS: tuple[str, ...] = (
    "anh", "em", "chị", "ông", "bà", "cô", "chú", "bác", "cậu", "dì", "cháu", "con",
    "tôi", "tớ", "mình", "tao", "mày", "bạn", "sếp", "ngài", "mọi người", "các bạn", "các anh", "các chị",
    "các em", "các cậu", "chúng mày", "bọn mày", "tụi mày",
)
# "con" và "ta" quá nhập nhằng ("con mèo", "chúng ta") nên chỉ tính khi chính ma trận dùng chúng.
_AMBIGUOUS_COMMON = frozenset({"con"})
# Sau từ xưng hô một âm tiết, các từ này biến nó thành ngôi thứ ba: "anh ấy", "cô ta", "ông nọ". Không gồm
# "kia", "đó" vì "Ê, anh kia!", "Em đó hả?" vẫn là gọi người nghe.
THIRD_PERSON_MARKERS: frozenset[str] = frozenset({"ấy", "ta", "nọ"})
# Từ ghép mà âm tiết đầu (hoặc cuối) trông như từ xưng hô nhưng không phải: (âm tiết, âm tiết kề).
NON_ADDRESS_COMPOUNDS: frozenset[tuple[str, str]] = frozenset({
    ("chú", "ý"), ("cô", "đơn"), ("cô", "lập"), ("cô", "gắng"), ("anh", "hùng"), ("anh", "dũng"),
    ("anh", "minh"), ("anh", "tài"), ("anh", "đào"), ("tao", "nhã"), ("mày", "mò"), ("em", "bé"),
    ("mình", "mẩy"), ("ông", "trời"), ("bác", "sĩ"), ("bà", "đỡ"), ("con", "người"), ("bạn", "bè"),
})
NON_ADDRESS_PREFIXED: frozenset[tuple[str, str]] = frozenset({
    ("lông", "mày"), ("một", "mình"), ("bản", "thân"), ("tự", "mình"), ("thanh", "niên"),
})
_WORD = re.compile(r"\w+", re.UNICODE)
# Ngôi thứ hai trong câu gốc (mục Giao diện nội bộ: 你/您/you).
_ZH_SECOND = re.compile(r"[你您妳祢]")
_EN_SECOND = re.compile(r"\b(?:you|your|yours|yourself|yourselves|y'all|ya)\b", re.IGNORECASE)
_ZH_GROUP = re.compile(r"你们|您们|大家|各位|诸位|你們|大夥|大伙")
_EN_GROUP = re.compile(r"\b(?:everyone|everybody|you guys|you all|all of you|y'all|guys|folks|ladies and"
                       r" gentlemen)\b", re.IGNORECASE)


def norm(text: str) -> str:
    """NFC + chữ thường: cách so khớp chung của mọi từ xưng hô."""
    return unicodedata.normalize("NFC", text or "").lower().strip()


def tokens(text: str) -> list[str]:
    return _WORD.findall(norm(text))


def _spans(words: Sequence[str], phrase: Sequence[str]) -> list[tuple[int, int]]:
    n = len(phrase)
    if n == 0:
        return []
    return [(i, i + n) for i in range(len(words) - n + 1) if list(words[i:i + n]) == list(phrase)]


def _is_address_use(words: Sequence[str], start: int, end: int) -> bool:
    """Lần xuất hiện words[start:end] có đúng là từ xưng hô không (loại ngôi thứ ba và từ ghép)."""
    if end - start == 1:
        w = words[start]
        nxt = words[end] if end < len(words) else None
        prev = words[start - 1] if start > 0 else None
        if nxt is not None and (nxt in THIRD_PERSON_MARKERS and w not in ("tôi", "tớ", "tao", "mình", "ta")):
            return False
        if nxt is not None and (w, nxt) in NON_ADDRESS_COMPOUNDS:
            return False
        if prev is not None and (prev, w) in NON_ADDRESS_PREFIXED:
            return False
    return True


# Từ đứng trước làm âm tiết viết hoa sau nó thành tên riêng: "bảng Anh", "tiếng Anh", "phố Bà Triệu".
PROPER_NOUN_PREFIX: frozenset[str] = frozenset({
    "bảng", "nước", "tiếng", "người", "quốc", "đồng", "phố", "đường", "quận", "tỉnh", "thành", "sông",
    "núi", "đảo", "xứ", "vua", "nữ", "hoàng", "đế", "chùa", "đền", "hồ", "chợ", "phường", "xã", "làng",
})


def capitalized_mid_sentence(text: str) -> list[bool]:
    """Âm tiết viết hoa không đứng đầu câu (không sau . ! ? : … hay đầu chuỗi)."""
    t = unicodedata.normalize("NFC", text or "")
    out: list[bool] = []
    for m in _WORD.finditer(t):
        before = t[:m.start()].rstrip(" \t\"'“”‘’«»([-–—")
        sentence_start = not before or before[-1] in ".!?:…\n"
        out.append(m.group()[0].isupper() and not sentence_start)
    return out


def find_terms(text: str, terms: Iterable[str], *, ignore_capitalized: bool = False) -> set[str]:
    """Các từ xưng hô (trong terms) thực sự được dùng trong câu tiếng Việt, khớp theo âm tiết. Luôn bỏ qua tên
    riêng có từ dẫn ("bảng Anh", "tiếng Anh"); ignore_capitalized=True bỏ qua mọi âm tiết viết hoa giữa câu
    (dùng khi câu gốc không có ngôi thứ hai: "..., Anh bắt đầu phong toả" là nước Anh)."""
    words = tokens(text)
    caps = capitalized_mid_sentence(text)
    aligned = len(caps) == len(words)

    def proper(i: int) -> bool:
        if not aligned or not caps[i]:
            return False
        return ignore_capitalized or (i > 0 and words[i - 1] in PROPER_NOUN_PREFIX)

    cands = {norm(t): tokens(t) for t in terms if t and norm(t)}
    cands = {t: toks for t, toks in cands.items() if toks}
    hits: dict[str, list[tuple[int, int]]] = {}
    for term, toks in cands.items():
        spans = [s for s in _spans(words, toks) if _is_address_use(words, *s) and not proper(s[0])]
        if spans:
            hits[term] = spans
    found: set[str] = set()
    for term, spans in hits.items():
        longer = [s for t, ss in hits.items() if len(cands[t]) > len(cands[term]) for s in ss]
        if any(not any(a <= s0 and e0 <= b for a, b in longer) for s0, e0 in spans):
            found.add(term)
    return found


def has_phrase(text: str, phrase: str) -> bool:
    """Câu có dùng cụm từ xưng hô này không (khớp theo âm tiết, xem find_terms)."""
    return norm(phrase) in find_terms(text, [phrase])


def has_second_person(src: str, source_lang: str) -> bool:
    """Câu gốc có ngôi thứ hai (你/您, you/your...) không. source_lang khác en/zh thì xét cả hai."""
    if source_lang == "zh":
        return bool(_ZH_SECOND.search(src or ""))
    if source_lang == "en":
        return bool(_EN_SECOND.search(src or ""))
    return bool(_ZH_SECOND.search(src or "") or _EN_SECOND.search(src or ""))


def addresses_group(src: str) -> bool:
    """Câu gốc nói với cả nhóm (你们, 大家, everyone, you guys...)."""
    return bool(_ZH_GROUP.search(src or "") or _EN_GROUP.search(src or ""))


def matrix_terms(matrix: Mapping[str, Any] | None) -> set[str]:
    """Mọi từ gọi và từ tự xưng của ma trận (đã NFC, chữ thường)."""
    out: set[str] = set()
    for c in (matrix or {}).get("cells") or []:
        if isinstance(c, Mapping):
            for key in ("term", "suggested_term"):
                v = c.get(key)
                if isinstance(v, str) and v.strip():
                    out.add(norm(v))
    for v in ((matrix or {}).get("self_terms") or {}).values():
        if isinstance(v, str) and v.strip():
            out.add(norm(v))
    return out


def other_terms_for(matrix: Mapping[str, Any] | None) -> set[str]:
    """other_terms của check_address: từ của ma trận cộng bảng từ xưng hô thông dụng."""
    used = matrix_terms(matrix)
    common = {t for t in COMMON_TERMS if t not in _AMBIGUOUS_COMMON or t in used}
    return used | common


def check_address(src: str, vi: str, ctx: AddressCtx, other_terms: set[str], source_lang: str) -> bool:
    """True là lệch: lời Việt dùng từ gọi/tự xưng của cặp khác. Ví dụ src "你怎么现在才来？", term "anh": "Sao
    giờ cậu mới tới?" -> True, "Sao giờ anh mới tới?" -> False.

    Lời Việt không có từ gọi nào thì không lệch ("Sao giờ mới tới?"), kể cả khi câu gốc có you/你: người Việt
    thường lược đại từ, bắt phải có thì câu dịch bị nhét từ gọi nghe rất gượng (docs/adr/1040)."""
    raw_term, raw_self = ctx.get("term"), ctx.get("self_term")
    term = norm(raw_term) if raw_term else None
    self_term = norm(raw_self) if raw_self else None
    second = has_second_person(src, source_lang)
    found = find_terms(vi or "", {norm(t) for t in other_terms} | {t for t in (term, self_term) if t},
                       ignore_capitalized=not second)
    wrong = found - {term, self_term}
    return bool(wrong)                                 # dùng từ của cặp khác


# ---- Gợi ý ma trận (address_suggest) ----

AGE_GROUPS = ("older", "younger", "peer")
GENDERS = ("male", "female")
ROLES = ("superior", "subordinate", "peer")
_AGE_RANK = {"younger": 0, "peer": 1, "older": 2}
MAX_TERM_CHARS = 20                    # PUT address-matrix: term tối đa 20 ký tự
# Đại từ chỉ dùng để tự xưng: LLM gợi ý làm từ gọi người nghe thì bỏ, lùi về default_term.
FIRST_PERSON_ONLY: frozenset[str] = frozenset({"tôi", "tớ", "tao", "ta", "chúng tôi", "chúng tớ", "bọn tao",
                                               "tụi tao", "chúng tao"})
# Từ chỉ dùng để gọi người nghe: LLM gợi ý làm từ tự xưng thì bỏ, lùi về "tôi" (docs/adr/1011).
SECOND_PERSON_ONLY: frozenset[str] = frozenset({
    "mày", "ngươi", "các ngươi", "bạn", "các bạn", "mọi người", "chúng mày", "bọn mày", "tụi mày", "quý vị",
    "các anh", "các chị", "các em", "các cậu",
})


class AddressSuggestionDict(TypedDict):
    """AddressSuggestion của mục Giao diện nội bộ (khác dataclass AddressSuggestion mà adapter trả)."""

    addressee: dict[int, str]          # id câu -> nhãn SPK_n hoặc "all"
    relation: dict[str, dict[str, Any]]  # nhãn -> {age_group, gender, role}
    cells: list[dict[str, Any]]        # {from, to, term, line_count}, đủ mọi cặp kể cả "all" và cặp 0 câu
    self_terms: dict[str, str]         # nhãn -> "tôi"


# Từ xưng hô là chữ Latin (kể cả chữ Việt có dấu) và dấu cách; không nhận chữ Hán ("您") hay chữ số.
_TERM_CHARS = re.compile(r"[a-z\u00e0-\u00f6\u00f8-\u024f\u1e00-\u1eff ]+")


def clean_term(value: Any) -> str | None:
    """Từ xưng hô hợp lệ từ LLM hoặc người dùng: chữ, dấu cách; NFC chữ thường; tối đa 20 ký tự."""
    if not isinstance(value, str):
        return None
    t = norm(value).strip(" \"'“”‘’.,;:!?()[]{}«»-–—")
    t = re.sub(r"\s+", " ", t)
    if not t or len(t) > MAX_TERM_CHARS or not _TERM_CHARS.fullmatch(t):
        return None
    return t


# Cờ trong speakers[].relation: giới tính do người dùng sửa ở bảng Cách xưng hô (docs/adr/1036).
USER_GENDER_KEY = "gender_by_user"


def clean_relation(value: Any, gender_hint: str | None = None) -> dict[str, Any]:
    """{age_group, gender, role} với giá trị ngoài danh sách thành None; thiếu giới tính thì lấy giới tính
    đoán theo cao độ của khâu diarize."""
    v = value if isinstance(value, Mapping) else {}

    def pick(key: str, allowed: Sequence[str]) -> str | None:
        x = v.get(key)
        x = x.strip().lower() if isinstance(x, str) else None
        return x if x in allowed else None

    gender = pick("gender", GENDERS)
    if gender is None and gender_hint in GENDERS:
        gender = gender_hint
    return {"age_group": pick("age_group", AGE_GROUPS), "gender": gender, "role": pick("role", ROLES)}


def default_term(rel_from: Mapping[str, Any] | None, rel_to: Mapping[str, Any] | None,
                 to: str | None = None) -> str:
    """Từ gọi mặc định theo quan hệ (luật lùi khi LLM không trả được, docs/adr/0173).

    Người nghe cả nhóm -> "mọi người"; cấp trên -> "sếp"; người nói là cấp trên với cấp dưới -> "cậu"/"cô";
    người nghe lớn tuổi hơn hẳn -> "ông"/"bà"/"bác" (ví dụ của mục Giao diện nội bộ: older và male thì
    "ông"), hơn một bậc -> "anh"/"chị"; nhỏ tuổi hơn -> "em" (hơn hẳn: "cháu"); còn lại -> "bạn"."""
    if to == ADDRESSEE_ALL:
        return DEFAULT_GROUP_TERM
    a = rel_from or {}
    b = rel_to or {}
    if b.get("role") == "superior" and a.get("role") != "superior":
        return "sếp"
    if a.get("role") == "superior" and b.get("role") in ("subordinate", None, "peer"):
        if b.get("role") == "subordinate" or b.get("age_group") != "older":
            return "cô" if b.get("gender") == "female" else "cậu"
    ra, rb = _AGE_RANK.get(str(a.get("age_group"))), _AGE_RANK.get(str(b.get("age_group")))
    gender = b.get("gender")
    if rb is not None and (ra is None and rb == 2 or ra is not None and rb > ra):
        gap = 2 if ra is None or rb - ra >= 2 else 1
        if gap == 2:
            return {"male": "ông", "female": "bà"}.get(str(gender), "bác")
        return {"male": "anh", "female": "chị"}.get(str(gender), "anh")
    if ra is not None and rb is not None and rb < ra:
        return "cháu" if ra - rb >= 2 else "em"
    return "bạn"


def _turns(segments: Sequence[Mapping[str, Any]]) -> list[tuple[int, int]]:
    """Các lượt nói: đoạn liên tiếp cùng người nói, (chỉ số đầu, chỉ số cuối + 1)."""
    out: list[tuple[int, int]] = []
    i = 0
    while i < len(segments):
        j = i + 1
        while j < len(segments) and segments[j].get("speaker") == segments[i].get("speaker"):
            j += 1
        out.append((i, j))
        i = j
    return out


def fallback_addressee(segments: Sequence[Mapping[str, Any]]) -> dict[int, str]:
    """Luật lùi của mục Giao diện nội bộ: người nghe là người nói câu ngay trước hoặc ngay sau (khác người nói
    hiện tại), không xác định thì "all". Câu liên tiếp của cùng người nói là một lượt, nên "ngay trước" là
    câu ngay trước lượt đó (docs/adr/0173). Câu gốc gọi cả nhóm (你们, everyone) là "all"."""
    ordered = sorted(segments, key=lambda s: (float(s.get("start") or 0.0), int(s["id"])))
    out: dict[int, str] = {}
    for i, j in _turns(ordered):
        speaker = ordered[i].get("speaker")
        prev = ordered[i - 1].get("speaker") if i > 0 else None
        nxt = ordered[j].get("speaker") if j < len(ordered) else None
        target = prev if prev and prev != speaker else nxt if nxt and nxt != speaker else ADDRESSEE_ALL
        for k in range(i, j):
            seg = ordered[k]
            group = addresses_group(str(seg.get("text") or ""))
            out[int(seg["id"])] = ADDRESSEE_ALL if group else str(target)
    return out


def all_pairs(labels: Sequence[str]) -> list[tuple[str, str]]:
    """Mọi ô của ma trận: mỗi người nói với từng người khác và với "all" (đường chéo là self_terms)."""
    return [(a, b) for a in labels for b in [*[x for x in labels if x != a], ADDRESSEE_ALL]]


@dataclass
class _Plan:
    addressee: dict[Any, str]          # khoá id số (adapter trả từ JSON có thể là chuỗi "12")
    relation: dict[str, dict[str, Any]]
    terms: dict[tuple[str, str], str]
    self_terms: dict[str, str]


def _adapter_plan(llm: Any, segments: Sequence[Mapping[str, Any]], speakers: Mapping[str, SpeakerInfo],
                  labels: Sequence[str], source_lang: str, window: int, progress: ProgressFn,
                  story: Mapping[str, Any] | None = None) -> _Plan | None:
    if llm is None or not is_suggester(llm):
        return None
    items = [make_item(s, int(s.get("vi_max_chars") or 0), None, False) for s in segments]
    kwargs: dict[str, Any] = {}
    if uses_context(llm):
        from dubcore.translate.story import display_names

        names = display_names({k: str(v.get("name") or k) for k, v in speakers.items()}, story)
        kwargs["context"] = TranslateContext(names=names, speakers=dict(speakers), window=window,
                                             story=dict(story) if story else None)
    res: AdapterSuggestion = llm.suggest_address(items, list(labels), source_lang, progress, **kwargs)
    return _Plan(addressee=dict(getattr(res, "addressee", {}) or {}),
                 relation=dict(getattr(res, "relation", {}) or {}),
                 terms=dict(getattr(res, "terms", {}) or {}),
                 self_terms=dict(getattr(res, "self_terms", {}) or {}))


def suggest_address(llm: Any, segments: Sequence[Mapping[str, Any]], speakers: Mapping[str, Any],
                    source_lang: str, window: int = 8,
                    progress: ProgressFn | None = None, *,
                    story: Mapping[str, Any] | None = None) -> AddressSuggestionDict:
    """Gợi ý ma trận xưng hô cho cả job (lệnh dubcore.run address_suggest).

    llm là adapter dịch có AddressSuggester (qwen25_hf...) hoặc None. Adapter suy người nghe theo cửa sổ
    window câu, quan hệ và từ gọi; phần adapter không trả được (JSON sai đã hỏi lại một lần) thì lùi về
    luật: người nghe theo fallback_addressee, quan hệ chỉ có giới tính đoán theo cao độ, từ gọi theo
    default_term, tự xưng "tôi". cells đủ mọi cặp kể cả "all"; cặp 0 câu có term None.

    story là khối story của job (docs/adr/1011) hoặc None: adapter nhận trong context.story; luật lùi dùng nó
    trước bảng mặc định: quan hệ (giới tính suy theo ngữ cảnh, nhóm tuổi, vai trên trong công việc) lấp chỗ
    adapter để trống, từ gọi theo gợi ý của cặp, tự xưng theo gợi ý khi nhân vật xưng như nhau với mọi người
    nghe."""
    from dubcore.translate import story as story_mod

    prog: ProgressFn = progress or _null_progress
    segs = [s for s in segments if s.get("speaker")]
    infos: dict[str, SpeakerInfo] = {}
    for label, sp in speakers.items():
        sp = sp if isinstance(sp, Mapping) else {}
        infos[str(label)] = SpeakerInfo(name=str(sp.get("name") or label), gender=sp.get("gender"),
                                        relation=sp.get("relation") if isinstance(sp.get("relation"), Mapping)
                                        else None)
    labels = sorted(infos, key=_label_key)
    prog(0.0, "Phân tích quan hệ giữa các nhân vật")

    def sub(fraction: float, message: str | None = None) -> None:
        prog(0.9 * max(0.0, min(1.0, fraction)), message or "Phân tích quan hệ giữa các nhân vật")

    plan = _adapter_plan(llm, segs, infos, labels, source_lang, window, sub, story)
    rules = fallback_addressee(segs)
    valid_to = set(labels) | {ADDRESSEE_ALL}
    addressee: dict[int, str] = {}
    for s in segs:
        sid, speaker = int(s["id"]), str(s["speaker"])
        raw = (plan.addressee.get(sid) or plan.addressee.get(str(sid))) if plan else None
        cand = label_or_all(raw)
        addressee[sid] = cand if cand in valid_to and cand != speaker else rules[sid]
    from_story = story_mod.speaker_relations(story, labels) if story else {}
    relation: dict[str, dict[str, Any]] = {}
    for lab in labels:
        raw = dict(plan.relation.get(lab) or {}) if plan and isinstance(plan.relation.get(lab), Mapping) \
            else {}
        for key, value in (from_story.get(lab) or {}).items():   # story lấp chỗ adapter để trống
            if raw.get(key) in (None, "", "null") and value is not None:
                raw[key] = value
        relation[lab] = clean_relation(raw, infos[lab].get("gender"))
        prior = infos[lab].get("relation") or {}
        if prior.get(USER_GENDER_KEY):   # người dùng đã sửa giới tính (docs/adr/1036): máy không đoán đè
            relation[lab]["gender"] = prior.get("gender") if prior.get("gender") in GENDERS else None
            relation[lab][USER_GENDER_KEY] = True
    prog(0.9, "Gợi ý cách xưng hô")
    pairs = Counter((str(s["speaker"]), addressee[int(s["id"])]) for s in segs)
    cells: list[dict[str, Any]] = []
    for a, b in all_pairs(labels):
        n = pairs.get((a, b), 0)
        term: str | None = None
        if n > 0:
            term = clean_term(plan.terms.get((a, b))) if plan else None
            if term in FIRST_PERSON_ONLY:
                term = None
            term = term or (story_mod.hint_term(story, a, b) if story and b != ADDRESSEE_ALL else None) \
                or default_term(relation.get(a), relation.get(b), b)
        cells.append({"from": a, "to": b, "term": term, "line_count": n})
    self_terms: dict[str, str] = {}
    for lab in labels:
        own = clean_term(plan.self_terms.get(lab)) if plan else None
        if own in SECOND_PERSON_ONLY:
            own = None
        listeners = [b for (a, b), n in pairs.items() if a == lab and n > 0]
        hinted = story_mod.self_hint(story, lab, listeners) if story and listeners else None
        self_terms[lab] = own or hinted or DEFAULT_SELF_TERM
    prog(1.0, "Gợi ý cách xưng hô")
    return AddressSuggestionDict(addressee=addressee, relation=relation, cells=cells, self_terms=self_terms)


def label_or_all(value: Any) -> str | None:
    """Mã người nghe LLM trả ("SPK_1", "spk_1", "all", "cả nhóm") -> "SPK_1" hoặc "all"; sai dạng thì None."""
    if not isinstance(value, str):
        return None
    v = value.strip()
    if v.lower() in (ADDRESSEE_ALL, "cả nhóm", "everyone"):
        return ADDRESSEE_ALL
    m = re.fullmatch(r"(?i)spk_(\d+)", v)
    return f"SPK_{int(m.group(1))}" if m else None


def _null_progress(_fraction: float, _message: str | None = None) -> None:
    """Không báo tiến độ."""


def _label_key(label: str) -> tuple[int, str]:
    m = re.fullmatch(r"SPK_(\d+)", label)
    return (int(m.group(1)), label) if m else (1 << 30, label)


def label_key(label: str) -> tuple[int, str]:
    """Khoá sắp xếp nhãn theo số: SPK_2 trước SPK_10, nhãn lạ ở cuối."""
    return _label_key(str(label))


def build_matrix(suggestion: AddressSuggestionDict, previous: Mapping[str, Any] | None = None
                 ) -> dict[str, Any]:
    """Khối address_matrix của job.json sau address_suggest (mục Giao diện nội bộ):
    {"version", "status": "ready", "self_terms", "suggested_self_terms", "cells": [... suggested_term = term,
    edited false, line_count], "approved_version": null, "approved_at": null}.

    Gọi lại khi đã có ma trận (speakers/confirm lần nữa) thì giữ ô edited=true (chỉ suggested_term và
    line_count đổi) và từ tự xưng người dùng đã sửa; version tăng 1 (docs/adr/0173)."""
    prev: Mapping[str, Any] = previous if isinstance(previous, Mapping) else {}
    prev_cells = {(str(c.get("from")), str(c.get("to"))): c for c in prev.get("cells") or []
                  if isinstance(c, Mapping)}
    prev_self: Mapping[str, Any] = prev.get("self_terms") or {}
    prev_suggested_self = prev.get("suggested_self_terms")
    cells: list[dict[str, Any]] = []
    for c in suggestion["cells"]:
        old = prev_cells.get((c["from"], c["to"]))
        cell = {"from": c["from"], "to": c["to"], "term": c["term"], "suggested_term": c["term"],
                "edited": False, "line_count": int(c["line_count"])}
        if old is not None and old.get("edited") and isinstance(old.get("term"), str) and old["term"].strip():
            cell["term"] = old["term"]
            cell["edited"] = cell["term"] != cell["suggested_term"]
        cells.append(cell)
    self_terms: dict[str, str] = {}
    for label, suggested in suggestion["self_terms"].items():
        old_self = prev_self.get(label)
        if not isinstance(old_self, str) or not old_self.strip():
            edited = False
        elif isinstance(prev_suggested_self, Mapping):
            edited = old_self != prev_suggested_self.get(label)
        else:
            edited = norm(old_self) != DEFAULT_SELF_TERM
        self_terms[label] = str(old_self) if edited else suggested
    has_cells = bool(prev.get("cells"))
    raw_version = prev.get("version")
    prev_version: int = raw_version if isinstance(raw_version, int) else 0
    version = prev_version + 1 if has_cells else max(1, prev_version)
    matrix: dict[str, Any] = {
        "version": version,
        "status": "ready",
        "self_terms": self_terms,
        "suggested_self_terms": dict(suggestion["self_terms"]),
        "cells": cells,
        "approved_version": None,
        "approved_at": None,
    }
    if prev.get("suggest_task_id"):
        matrix["suggest_task_id"] = prev["suggest_task_id"]
    return matrix


__all__ = [
    "AGE_GROUPS", "COMMON_TERMS", "FIRST_PERSON_ONLY", "GENDERS", "MAX_TERM_CHARS", "NON_ADDRESS_COMPOUNDS",
    "NON_ADDRESS_PREFIXED", "ROLES", "SECOND_PERSON_ONLY", "THIRD_PERSON_MARKERS", "AddressSuggestionDict",
    "addresses_group", "all_pairs", "build_matrix", "check_address", "clean_relation", "clean_term",
    "default_term", "fallback_addressee", "find_terms", "has_phrase", "has_second_person", "label_key",
    "label_or_all", "matrix_terms", "norm", "other_terms_for", "suggest_address", "tokens",
]
