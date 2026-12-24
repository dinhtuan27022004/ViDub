"""Đọc hiểu kịch bản và vai vế (docs/adr/1011): khối ``story`` của job.json.

Trước khi gợi ý ma trận xưng hô, adapter LLM (StoryReader của dubcore.translate.api) đọc toàn bộ lời thoại
theo thời gian, có nhãn người nói SPK_n, và trả: tóm tắt ngắn bằng tiếng Việt, bối cảnh, thể loại, thời đại
(cổ trang hay hiện đại quyết định "ta/ngươi" hay "tôi/bạn"), giọng điệu; từng nhân vật (tên như được gọi trong
lời thoại, giới tính suy từ ngữ cảnh, nhóm tuổi, vai trò, mô tả); quan hệ từng cặp có nói chuyện với nhau
(loại quan hệ, ai vai trên, mức trang trọng, gợi ý cách gọi và tự xưng).

Module này thuần Python: làm sạch câu trả lời (clean_story, parse_story), dấu vân tay để dùng lại story khi
chạy lại khâu (story_fingerprint, usable_story), chia kịch bản theo ngân sách ký tự cho model ngữ cảnh nhỏ
(chunk_lines), gộp các phần theo luật khi bước gộp của LLM hỏng (merge_partials), và suy ra từ story những gì
luật lùi của address_suggest cần (speaker_relations, hint_term, self_hint, display_names).

Dạng khối trong job.json (mọi trường có thể null):

    "story": {"version": 1, "fingerprint": "<sha1>", "source_lang": "zh", "adapter": "llm_api",
              "created_at": "2026-11-24T10:00:00Z", "chunks": 1,
              "summary": "...", "setting": "...", "genre": "...", "era": "ancient", "tone": "formal",
              "address_style": "ta – ngươi", "dub_style": "cổ trang nghiêm, lời gọn, không dùng tiếng lóng",
              "characters": {"SPK_0": {"name": "Lão Trương", "gender": "male", "age_group": "elderly",
                                       "role": "chủ quán trà", "description": "...",
                                       "speech_style": "chậm rãi, hay răn dạy, xen lời than"}},
              "relations": [{"a": "SPK_0", "b": "SPK_1", "type": "family", "detail": "cha con",
                             "senior": "SPK_0", "formality": "informal", "a_calls_b": "con",
                             "b_calls_a": "bố", "a_self": "bố", "b_self": "con"}]}
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, Sequence

from dubcore.core.interfaces import TranslateItem
from dubcore.translate.address import FIRST_PERSON_ONLY, SECOND_PERSON_ONLY, clean_term, label_key
from dubcore.translate.prompts import extract_json, has_han, looks_like_echo

STORY_VERSION = 1
AGE_GROUPS: tuple[str, ...] = ("child", "teen", "young_adult", "adult", "middle_aged", "elderly")
ERAS: tuple[str, ...] = ("ancient", "early_modern", "modern", "future", "fantasy")
TONES: tuple[str, ...] = ("formal", "neutral", "informal")
RELATION_TYPES: tuple[str, ...] = ("family", "work", "teacher_student", "friends", "romantic", "hostile",
                                   "strangers", "other")
GENDERS: tuple[str, ...] = ("male", "female")
MAX_STORY_PAIRS = 15             # cặp nhân vật hỏi quan hệ (nhiều lượt đối đáp nhất)
MAX_RELATIONS = 40
SUMMARY_CHARS = 600
TEXT_CHARS = 160                 # setting, genre, address_style, description, speech_style
DUB_STYLE_CHARS = 240            # văn phong lồng tiếng Việt của cả phim (docs/adr/1040)
NAME_CHARS = 40
LINE_CHARS = 300                 # mỗi câu trong kịch bản gửi LLM
DEFAULT_CHUNK_CHARS = 6000       # vừa ngữ cảnh 8192 token của bản GGUF (như RELATION_PROMPT_CHARS)
# Nhãn mặc định của khâu diarize ("Nhân vật 1", docs/adr/0150) hay nhãn trần: coi là chưa có tên.
_DEFAULT_NAME = re.compile(r"^(?:nhân vật\s*\d+|spk_\d+|speaker\s*\d+|người nói\s*\d+)$", re.IGNORECASE)
_PLACEHOLDER_NAMES = frozenset({"unknown", "null", "none", "n/a", "không rõ", "chưa rõ", "không biết", "?"})
_SYNONYMS: dict[str, dict[str, str]] = {
    "age_group": {"kid": "child", "children": "child", "teenager": "teen", "adolescent": "teen",
                  "youth": "young_adult", "young": "young_adult", "middle": "middle_aged",
                  "old": "elderly", "elder": "elderly", "senior": "elderly", "aged": "elderly"},
    "era": {"historical": "ancient", "period": "ancient", "imperial": "ancient", "wuxia": "ancient",
            "co_trang": "ancient", "cổ_trang": "ancient", "republican": "early_modern",
            "contemporary": "modern", "present": "modern", "present_day": "modern", "hiện_đại": "modern",
            "sci_fi": "future", "scifi": "future", "science_fiction": "future", "futuristic": "future"},
    "tone": {"casual": "informal", "intimate": "informal", "polite": "formal", "respectful": "formal",
             "mixed": "neutral", "normal": "neutral"},
    "type": {"colleagues": "work", "colleague": "work", "coworkers": "work", "professional": "work",
             "boss_employee": "work", "teacher": "teacher_student", "mentor": "teacher_student",
             "friend": "friends", "friendship": "friends", "lovers": "romantic", "couple": "romantic",
             "romance": "romantic", "spouse": "family", "married": "family", "enemies": "hostile",
             "enemy": "hostile", "rivals": "hostile", "stranger": "strangers"},
    "formality": {"casual": "informal", "intimate": "informal", "polite": "formal", "respectful": "formal",
                  "mixed": "neutral", "normal": "neutral"},
}
# Nhóm tuổi tuyệt đối -> age_group tương đối của speakers[].relation (default_term so hạng 0, 1, 2).
_AGE_TO_RELATION = {"child": "younger", "teen": "younger", "young_adult": "younger", "adult": "peer",
                    "middle_aged": "peer", "elderly": "older"}


# ---- làm sạch câu trả lời ----

def _text(value: Any, limit: int) -> str | None:
    """Chuỗi một dòng NFC, cắt ở limit ký tự; rỗng hay "null" thì None."""
    if not isinstance(value, str):
        return None
    t = " ".join(unicodedata.normalize("NFC", value).split()).strip()
    if not t or t.lower() in _PLACEHOLDER_NAMES:
        return None
    return t if len(t) <= limit else t[: limit - 1].rstrip() + "…"


def _enum(value: Any, allowed: Sequence[str], field: str) -> str | None:
    if not isinstance(value, str):
        return None
    key = re.sub(r"[\s\-/]+", "_", value.strip().lower())
    key = _SYNONYMS.get(field, {}).get(key, key)
    return key if key in allowed else None


def clean_name(value: Any) -> str | None:
    """Tên nhân vật dùng được trong prompt và giao diện: một dòng, tối đa 40 ký tự, không chữ Hán, không phải
    nhãn mặc định (SPK_0, Nhân vật 1) hay chữ "không rõ"."""
    t = _text(value, NAME_CHARS + 1)
    if t is None:
        return None
    t = t.strip(" \"'“”‘’«»「」『』.,;:")
    if not t or len(t) > NAME_CHARS or has_han(t) or _DEFAULT_NAME.fullmatch(t) or looks_like_echo(t):
        return None
    return t


def _hint(value: Any, *, self_term: bool) -> str | None:
    """Gợi ý từ gọi (self_term=False) hay từ tự xưng: từ xưng hô hợp lệ (clean_term); từ chỉ để tự xưng không
    làm từ gọi, từ chỉ để gọi không làm từ tự xưng."""
    term = clean_term(value)
    if term is None:
        return None
    if not self_term and term in FIRST_PERSON_ONLY:
        return None
    if self_term and term in SECOND_PERSON_ONLY:
        return None
    return term


def _label_map(labels: Iterable[str]) -> dict[str, str]:
    return {str(lab).strip().upper(): str(lab) for lab in labels}


def _clean_character(v: Mapping[str, Any]) -> dict[str, Any]:
    return {"name": clean_name(v.get("name")),
            "gender": _enum(v.get("gender"), GENDERS, "gender"),
            "age_group": _enum(v.get("age_group") or v.get("age"), AGE_GROUPS, "age_group"),
            "role": _text(v.get("role") or v.get("occupation"), TEXT_CHARS),
            "description": _text(v.get("description"), TEXT_CHARS),
            "speech_style": _text(v.get("speech_style"), TEXT_CHARS)}


def _first(v: Mapping[str, Any], *keys: str) -> Any:
    for k in keys:
        if v.get(k) not in (None, ""):
            return v.get(k)
    return None


def _clean_relations(raw: Any, wanted: Mapping[str, str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[frozenset[str]] = set()
    for r in raw if isinstance(raw, list) else []:
        if not isinstance(r, Mapping):
            continue
        a = wanted.get(str(_first(r, "a", "from", "speaker_a") or "").strip().upper())
        b = wanted.get(str(_first(r, "b", "to", "speaker_b") or "").strip().upper())
        if not a or not b or a == b or frozenset((a, b)) in seen:
            continue
        seen.add(frozenset((a, b)))
        senior = wanted.get(str(r.get("senior") or "").strip().upper())
        out.append({
            "a": a, "b": b,
            "type": _enum(r.get("type"), RELATION_TYPES, "type") or "other",
            "detail": _text(r.get("detail"), 60),
            "senior": senior if senior in (a, b) else None,
            "formality": _enum(r.get("formality"), TONES, "formality"),
            "a_calls_b": _hint(r.get("a_calls_b"), self_term=False),
            "b_calls_a": _hint(r.get("b_calls_a"), self_term=False),
            "a_self": _hint(r.get("a_self"), self_term=True),
            "b_self": _hint(r.get("b_self"), self_term=True),
        })
        if len(out) >= MAX_RELATIONS:
            break
    return out


def clean_story(data: Any, labels: Sequence[str]) -> dict[str, Any] | None:
    """Phần nội dung của khối story từ câu trả lời thô (dict) của adapter: chỉ giữ nhãn có trong labels, giá
    trị ngoài danh sách thành null, chuỗi cắt ngắn, gợi ý xưng hô qua clean_term. None khi không có cả tóm tắt
    lẫn nhân vật (câu trả lời vô dụng). Gọi lại trên kết quả của chính nó cho cùng kết quả."""
    if not isinstance(data, Mapping):
        return None
    wanted = _label_map(labels)
    raw_chars = data.get("characters")
    if isinstance(raw_chars, list):
        raw_chars = {str(_first(x, "speaker", "label", "id") or ""): x for x in raw_chars
                     if isinstance(x, Mapping)}
    characters: dict[str, dict[str, Any]] = {}
    for k, v in (raw_chars.items() if isinstance(raw_chars, Mapping) else []):
        lab = wanted.get(str(k).strip().upper())
        if lab and isinstance(v, Mapping) and lab not in characters:
            characters[lab] = _clean_character(v)
    summary = _text(data.get("summary"), SUMMARY_CHARS)
    if not characters and not summary:
        return None
    return {
        "summary": summary,
        "setting": _text(data.get("setting"), TEXT_CHARS),
        "genre": _text(data.get("genre"), 60),
        "era": _enum(data.get("era"), ERAS, "era"),
        "tone": _enum(data.get("tone"), TONES, "tone"),
        "address_style": _text(data.get("address_style"), TEXT_CHARS),
        "dub_style": _text(data.get("dub_style"), DUB_STYLE_CHARS),
        "characters": {lab: characters[lab] for lab in sorted(characters, key=label_key)},
        "relations": _clean_relations(data.get("relations"), wanted),
    }


def parse_story(text: str, labels: Sequence[str]) -> dict[str, Any] | None:
    """Câu trả lời đọc hiểu kịch bản của LLM -> nội dung story đã làm sạch; None khi không phải JSON object
    dùng được (ChatTranslator hỏi lại một lần)."""
    data = extract_json(text)
    if isinstance(data, Mapping) and isinstance(data.get("story"), Mapping):
        data = data["story"]
    return clean_story(data, labels)


# ---- dấu vân tay, dùng lại ----

def story_labels(job: Mapping[str, Any]) -> list[str]:
    """Nhãn nhân vật của job (khoá speakers, thêm nhãn chỉ có trong segments), theo số."""
    labels = {str(k) for k in (job.get("speakers") or {})}
    labels |= {str(s["speaker"]) for s in job.get("segments") or []
               if isinstance(s, Mapping) and s.get("speaker")}
    return sorted(labels, key=label_key)


def _ordered(segments: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return sorted((s for s in segments if isinstance(s, Mapping)),
                  key=lambda s: (float(s.get("start") or 0.0), int(s["id"])))


def story_fingerprint(job: Mapping[str, Any]) -> str:
    """sha1 của nhãn nhân vật và (id, người nói, câu gốc) của mọi câu theo thời gian: đổi khi nhận lại nhân
    vật, đổi người nói của câu hay sửa câu gốc; không đổi khi chỉ dịch, sửa lời Việt hay đặt tên."""
    h = hashlib.sha1()
    h.update(json.dumps(story_labels(job), ensure_ascii=False).encode("utf-8"))
    for s in _ordered(job.get("segments") or []):
        h.update(json.dumps([int(s["id"]), s.get("speaker"), str(s.get("text") or "")],
                            ensure_ascii=False).encode("utf-8"))
    return h.hexdigest()


def usable_story(job: Mapping[str, Any]) -> dict[str, Any] | None:
    """Khối story của job nếu còn đúng với kịch bản hiện tại (cùng version và fingerprint), không thì None."""
    story = job.get("story")
    if not isinstance(story, Mapping) or story.get("version") != STORY_VERSION:
        return None
    if story.get("fingerprint") != story_fingerprint(job):
        return None
    return dict(story)


def story_record(content: Mapping[str, Any], job: Mapping[str, Any], *, adapter: str | None,
                 source_lang: str | None, chunks: int) -> dict[str, Any]:
    """Khối story ghi vào job.json: siêu dữ liệu (version, fingerprint, adapter, thời điểm) cộng nội dung."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    return {"version": STORY_VERSION, "fingerprint": story_fingerprint(job), "source_lang": source_lang,
            "adapter": adapter, "created_at": now, "chunks": int(chunks), **dict(content)}


# ---- chuẩn bị kịch bản cho LLM ----

def transcript_line(item: TranslateItem) -> str:
    """"[12] SPK_0: lời gốc" (lời dài cắt ở LINE_CHARS ký tự)."""
    text = " ".join(str(item.text or "").split())
    if len(text) > LINE_CHARS:
        text = text[: LINE_CHARS - 1] + "…"
    return f"[{item.id}] {item.speaker or '?'}: {text}"


def chunk_lines(lines: Sequence[str], budget: int) -> list[list[str]]:
    """Chia kịch bản thành các phần liên tiếp, mỗi phần tối đa budget ký tự (một câu dài hơn budget vẫn là một
    phần)."""
    budget = max(200, int(budget))
    out: list[list[str]] = []
    cur: list[str] = []
    size = 0
    for line in lines:
        if cur and size + len(line) + 1 > budget:
            out.append(cur)
            cur, size = [], 0
        cur.append(line)
        size += len(line) + 1
    if cur:
        out.append(cur)
    return out


def talking_pairs(items: Sequence[TranslateItem],
                  limit: int = MAX_STORY_PAIRS) -> list[tuple[tuple[str, str], int]]:
    """Các cặp nhân vật nói nối tiếp nhau (đổi lượt), nhiều lượt nhất trước:
    [(("SPK_0", "SPK_1"), 12), ...]."""
    counts: Counter[tuple[str, str]] = Counter()
    prev: str | None = None
    for it in items:
        sp = it.speaker
        if not sp:
            continue
        if prev is not None and sp != prev:
            a, b = sorted((prev, sp), key=label_key)
            counts[(a, b)] += 1
        prev = sp
    return sorted(counts.items(), key=lambda kv: (-kv[1], label_key(kv[0][0]), label_key(kv[0][1])))[:limit]


def merge_partials(parts: Sequence[Mapping[str, Any]], labels: Sequence[str]) -> dict[str, Any] | None:
    """Gộp story của từng phần theo luật (khi bước gộp của LLM hỏng): tóm tắt nối các phần (cắt ngắn), trường
    đơn lấy giá trị xuất hiện nhiều nhất, nhân vật và quan hệ lấy giá trị khác null nhiều nhất theo từng
    trường."""
    parts = [p for p in parts if isinstance(p, Mapping)]
    if not parts:
        return None

    def vote(values: Iterable[Any]) -> Any:
        got = [v for v in values if v not in (None, "")]
        return Counter(got).most_common(1)[0][0] if got else None

    summary = " ".join(str(p["summary"]) for p in parts if p.get("summary"))
    chars: dict[str, dict[str, Any]] = {}
    for lab in labels:
        rows = [p["characters"][lab] for p in parts
                if isinstance(p.get("characters"), Mapping) and isinstance(p["characters"].get(lab), Mapping)]
        if rows:
            chars[lab] = {k: vote(r.get(k) for r in rows)
                          for k in ("name", "gender", "age_group", "role", "description", "speech_style")}
    rels: dict[frozenset[str], list[Mapping[str, Any]]] = {}
    for p in parts:
        for r in p.get("relations") or []:
            if isinstance(r, Mapping) and r.get("a") and r.get("b"):
                rels.setdefault(frozenset((r["a"], r["b"])), []).append(r)
    relations: list[dict[str, Any]] = []
    for group in rels.values():
        a, b = group[0]["a"], group[0]["b"]
        same = [r if r["a"] == a else _swap(r) for r in group]
        merged: dict[str, Any] = {"a": a, "b": b}
        for k in ("type", "detail", "senior", "formality", "a_calls_b", "b_calls_a", "a_self", "b_self"):
            merged[k] = vote(r.get(k) for r in same)
        relations.append(merged)
    data: dict[str, Any] = {"summary": summary, "characters": chars, "relations": relations}
    for k in ("setting", "genre", "era", "tone", "address_style", "dub_style"):
        data[k] = vote(p.get(k) for p in parts)
    return clean_story(data, labels)


def _swap(r: Mapping[str, Any]) -> dict[str, Any]:
    """Quan hệ ghi theo chiều ngược (b, a) -> chiều (a, b)."""
    return {**dict(r), "a": r.get("b"), "b": r.get("a"), "a_calls_b": r.get("b_calls_a"),
            "b_calls_a": r.get("a_calls_b"), "a_self": r.get("b_self"), "b_self": r.get("a_self")}


# ---- dùng story ----

def characters_of(story: Mapping[str, Any] | None) -> Mapping[str, Mapping[str, Any]]:
    chars = (story or {}).get("characters")
    return chars if isinstance(chars, Mapping) else {}


def relations_of(story: Mapping[str, Any] | None) -> list[Mapping[str, Any]]:
    rels = (story or {}).get("relations")
    return [r for r in rels if isinstance(r, Mapping)] if isinstance(rels, list) else []


def relation_between(story: Mapping[str, Any] | None, a: str, b: str) -> dict[str, Any] | None:
    """Quan hệ của cặp (a, b) theo chiều a -> b (đổi chiều nếu story ghi (b, a)); không có thì None."""
    for r in relations_of(story):
        if r.get("a") == a and r.get("b") == b:
            return dict(r)
        if r.get("a") == b and r.get("b") == a:
            return _swap(r)
    return None


def hint_term(story: Mapping[str, Any] | None, a: str, b: str) -> str | None:
    """Từ a gọi b theo story (đã qua clean_term), không có thì None."""
    rel = relation_between(story, a, b)
    return _hint(rel.get("a_calls_b"), self_term=False) if rel else None


def self_hint(story: Mapping[str, Any] | None, label: str, listeners: Iterable[str]) -> str | None:
    """Từ tự xưng chung của label theo story: mọi người nghe (trong listeners, bỏ "all") có gợi ý và các gợi ý
    trùng nhau thì lấy từ đó; khác nhau hay thiếu thì None (ma trận chỉ có một từ tự xưng mỗi nhân vật)."""
    hints: set[str] = set()
    for other in listeners:
        if other == label or other == "all":
            continue
        rel = relation_between(story, label, other)
        term = _hint(rel.get("a_self"), self_term=True) if rel else None
        if term is None:
            return None
        hints.add(term)
    return hints.pop() if len(hints) == 1 else None


def speaker_relations(story: Mapping[str, Any] | None, labels: Sequence[str]) -> dict[str, dict[str, Any]]:
    """speakers[].relation {age_group, gender, role} suy từ story: giới tính và nhóm tuổi của nhân vật (nhóm
    tuổi tuyệt đối đổi sang older/younger/peer); role chỉ theo quan hệ công việc (vai trên ở mọi quan hệ công
    việc là superior, vai dưới là subordinate, ngang hàng là peer) để không gọi cha mẹ là "sếp"."""
    chars = characters_of(story)
    out: dict[str, dict[str, Any]] = {}
    for lab in labels:
        c = chars.get(lab) or {}
        roles: set[str] = set()
        for r in relations_of(story):
            if r.get("type") != "work" or lab not in (r.get("a"), r.get("b")):
                continue
            senior = r.get("senior")
            roles.add("peer" if senior is None else "superior" if senior == lab else "subordinate")
        role = roles.pop() if len(roles) == 1 else None
        out[lab] = {"age_group": _AGE_TO_RELATION.get(str(c.get("age_group"))), "gender": c.get("gender")
                    if c.get("gender") in GENDERS else None, "role": role}
    return out


def is_default_name(name: Any, label: str) -> bool:
    """Tên trong speakers là nhãn mặc định (SPK_0, "Nhân vật 1") hay trống: người dùng chưa đặt tên."""
    if not isinstance(name, str) or not name.strip():
        return True
    return name.strip() == label or bool(_DEFAULT_NAME.fullmatch(name.strip()))


def display_names(names: Mapping[str, str], story: Mapping[str, Any] | None) -> dict[str, str]:
    """Tên dùng trong prompt: tên người dùng đặt; nhân vật còn tên mặc định thì lấy tên story gợi ý (chỉ trong
    prompt, không ghi đè speakers[].name)."""
    chars = characters_of(story)
    out = dict(names)
    for lab, c in chars.items():
        suggested = clean_name(c.get("name")) if isinstance(c, Mapping) else None
        if suggested and is_default_name(out.get(lab), lab):
            out[lab] = suggested
    return out


__all__ = [
    "AGE_GROUPS", "DEFAULT_CHUNK_CHARS", "ERAS", "MAX_STORY_PAIRS", "RELATION_TYPES", "STORY_VERSION",
    "TONES", "characters_of", "chunk_lines", "clean_name", "clean_story", "display_names", "hint_term",
    "is_default_name", "merge_partials", "parse_story", "relation_between", "relations_of", "self_hint",
    "speaker_relations", "story_fingerprint", "story_labels", "story_record", "talking_pairs",
    "transcript_line", "usable_story",
]
