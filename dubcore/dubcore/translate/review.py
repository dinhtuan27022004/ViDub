"""LLM soát lại bản dịch (docs/adr/1012): bước cuối của khâu translate, sau khi dịch theo lô, khớp độ dài, áp
xưng hô và kiểm độ dài.

Khâu chia mọi câu (theo thời gian) thành cửa sổ ``stages.translate.review.window`` câu (mặc định 25), cửa sổ
nào có câu cần soát thì gửi adapter (TranslationReviewer của dubcore.translate.api) kèm vài câu trước và sau
làm ngữ cảnh, xưng hô theo ma trận, ngân sách âm tiết và khối story (docs/adr/1011). Câu cần soát: có lời
Việt, máy dịch (vi_edited false), không giữ tiếng gốc, chưa soát (translation.reviewed khác true). Câu khác
trong cửa sổ là ngữ cảnh "(không sửa)".

LLM chỉ trả các câu cần sửa kèm loại lỗi (meaning, address, omission, terminology, naturalness). Bản sửa chỉ
được nhận khi qua validate_correction: không rỗng, không còn chữ Hán, không phải "<GIỮ>", không chép phần mô
tả của prompt, khác lời hiện tại, độ dài không tệ hơn (vượt vi_max_syllables chỉ khi ít âm tiết hơn bản cũ,
dưới vi_min_syllables chỉ khi nhiều âm tiết hơn bản cũ), xưng hô không tệ hơn (check_address không lệch khi
bản cũ đang đúng), không làm mất thuật ngữ của glossary mà bản cũ có. Bản sửa sai nghĩa, sót ý, thuật ngữ
bị từ chối vì quá dài thì được adapter rút gọn (shorten) cho vừa rồi kiểm lại (docs/adr/1024): lỗi nghĩa
quan trọng hơn câu chữ, không vứt bỏ chỉ vì dài.

Kết quả ghi vào job.json sau mỗi cửa sổ (chạy lại bỏ qua câu đã soát), trong segments[].translation:
- ``reviewed: true`` cho mọi câu đã soát;
- ``review: {category, applied, previous_vi, suggested_vi, reject_reason, note}`` khi LLM đề nghị sửa:
  applied true là đã sửa (previous_vi là lời cũ, tts_stale true nếu câu đã có giọng, cờ xưng hô và độ dài
  tính lại); applied false là bản sửa bị từ chối vì độ dài, xưng hô hay thuật ngữ (suggested_vi để người
  dùng xem). Bản sửa rác (rỗng, chữ Hán, chép prompt, trùng lời cũ) không ghi.
"""

from __future__ import annotations

import logging
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Collection, Mapping, Sequence

from dubcore.core import jobfile
from dubcore.core.interfaces import ProgressFn, is_oom
from dubcore.core.progress import emit_metrics
from dubcore.translate.address import check_address, norm, other_terms_for
from dubcore.translate.api import (
    AddressCtx,
    TranslateContext,
    build_address_ctx,
    capabilities_of,
    context_line,
    glossary_pairs,
    make_item,
    speaker_infos,
    speaker_names,
    uses_context,
)
from dubcore.translate.budget import (
    DEFAULT_MIN_FILL,
    DEFAULT_SEC_PER_SYLLABLE,
    count_syllables,
    length_flags,
    segment_syllable_budget,
)
from dubcore.translate.core import DEFAULT_MAX_CPS, segment_budget
from dubcore.translate.nonverbal import is_keep_marker
from dubcore.translate.prompts import clean_text, extract_json, has_han, looks_like_echo, seg_id_of
from dubcore.translate.story import display_names, usable_story

log = logging.getLogger(__name__)

REVIEW_CATEGORIES: tuple[str, ...] = ("meaning", "address", "omission", "terminology", "naturalness")
REVIEW_CATEGORY_LABELS: dict[str, str] = {
    "meaning": "Sai nghĩa", "address": "Sai xưng hô", "omission": "Sót ý",
    "terminology": "Tên riêng, thuật ngữ", "naturalness": "Chưa tự nhiên",
}
# Lý do từ chối có ghi vào job.json (bản sửa có nội dung nhưng làm hỏng ràng buộc khác) và lý do bỏ qua
# lặng lẽ.
RECORDED_REJECTS: tuple[str, ...] = ("too_long", "too_short", "address", "glossary")
SILENT_REJECTS: tuple[str, ...] = ("empty", "han", "echo", "keep_marker", "unchanged")
# Bản sửa đúng nghĩa hơn mà quá dài thì nhờ LLM rút gọn cho vừa thay vì bỏ (docs/adr/1024): lỗi sai nghĩa,
# sót ý quan trọng hơn câu chữ; lỗi "chưa tự nhiên" quá dài thì bỏ như cũ.
FIT_CATEGORIES: tuple[str, ...] = ("meaning", "omission", "terminology")
FIT_NOTE = "đã rút gọn cho vừa thời lượng"
DEFAULT_REVIEW_WINDOW = 25
DEFAULT_REVIEW_CONTEXT = 3
NOTE_CHARS = 200
MSG_REVIEW = "Soát lại bản dịch"
_CATEGORY_WORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("address", ("address", "pronoun", "xưng", "xung ho", "honorific")),
    ("terminology", ("termin", "name", "proper", "glossary", "thuật ngữ", "tên")),
    ("omission", ("omission", "omit", "missing", "addition", "sót", "thiếu", "thêm ý")),
    ("meaning", ("meaning", "mistransl", "accuracy", "wrong", "nghĩa", "sai ý", "nhầm")),
    ("naturalness", ("natural", "fluency", "style", "grammar", "awkward", "stiff", "tự nhiên", "cứng",
                     "ngữ pháp")),
)


@dataclass(frozen=True)
class ReviewSettings:
    """stages.translate.review của cấu hình: bật/tắt, số câu mỗi cửa sổ, số câu ngữ cảnh trước và sau."""

    enabled: bool = True
    window: int = DEFAULT_REVIEW_WINDOW
    context: int = DEFAULT_REVIEW_CONTEXT


def review_settings(cfg: Mapping[str, Any]) -> ReviewSettings:
    """Đọc stages.translate.review {enabled, window, context_lines}; thiếu thì bật, 25 câu, 3 câu ngữ cảnh.
    ``review: false`` cũng là tắt."""
    st = (cfg.get("stages") or {}).get("translate") or {}
    raw = st.get("review")
    if raw is False:
        return ReviewSettings(enabled=False)
    if not isinstance(raw, Mapping):
        return ReviewSettings()
    window = raw.get("window")
    context = raw.get("context_lines", raw.get("context"))
    return ReviewSettings(
        enabled=bool(raw.get("enabled", True)),
        window=max(1, int(window)) if isinstance(window, int) and not isinstance(window, bool)
        else DEFAULT_REVIEW_WINDOW,
        context=max(0, int(context)) if isinstance(context, int) and not isinstance(context, bool)
        else DEFAULT_REVIEW_CONTEXT)


# ---- đọc câu trả lời ----

def normalize_category(value: Any) -> str:
    """Loại lỗi LLM trả (mã tiếng Anh, chữ tiếng Việt "sai nghĩa"...) -> một mã của REVIEW_CATEGORIES; không
    nhận ra thì "naturalness" (loại nhẹ nhất)."""
    t = unicodedata.normalize("NFC", str(value or "")).strip().lower().replace("_", " ")
    if t.replace(" ", "_") in REVIEW_CATEGORIES:
        return t.replace(" ", "_")
    for code, words in _CATEGORY_WORDS:
        if any(w in t for w in words):
            return code
    return "naturalness"


def _note(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    t = " ".join(unicodedata.normalize("NFC", value).split())
    if not t:
        return None
    return t if len(t) <= NOTE_CHARS else t[: NOTE_CHARS - 1] + "…"


def parse_review(text: str, ids: Collection[int]) -> list[dict[str, Any]] | None:
    """Câu trả lời soát -> [{"id", "vi", "category", "note"}] (chỉ id trong ids, mỗi id một lần, lời Việt đã
    clean_text và không rỗng). Nhận {"corrections": [...]}, danh sách trần [...], hay {"12": {"vi": ...}}.
    None khi không phải JSON dạng đó (ChatTranslator hỏi lại một lần); [] là không có câu nào cần sửa."""
    data = extract_json(text)
    entries: list[Any]
    if isinstance(data, dict):
        found = next((data[k] for k in ("corrections", "sửa", "fixes", "items") if k in data), None)
        if isinstance(found, list):
            entries = found
        elif found is None and all(seg_id_of(k) is not None for k in data):
            entries = [{"id": k, **(v if isinstance(v, Mapping) else {"vi": v})} for k, v in data.items()]
        else:
            return None
    elif isinstance(data, list):
        entries = data
    else:
        return None
    wanted = {int(x) for x in ids}
    out: list[dict[str, Any]] = []
    seen: set[int] = set()
    for e in entries:
        if not isinstance(e, Mapping):
            continue
        sid = seg_id_of(e.get("id", e.get("segment_id")))
        vi = clean_text(e.get("vi") or e.get("text") or e.get("translation"))
        if sid is None or sid not in wanted or sid in seen or not vi:
            continue
        seen.add(sid)
        out.append({"id": sid, "vi": vi, "category": normalize_category(e.get("category") or e.get("type")),
                    "note": _note(e.get("note") or e.get("reason"))})
    return out


# ---- kiểm bản sửa ----

def is_reviewable(seg: Mapping[str, Any]) -> bool:
    """Câu cần soát: có lời Việt do máy dịch, không giữ tiếng gốc, chưa soát."""
    vi = seg.get("vi")
    if not isinstance(vi, str) or not vi.strip() or seg.get("vi_edited") or seg.get("keep_original"):
        return False
    tr = seg.get("translation")
    return not (isinstance(tr, Mapping) and tr.get("reviewed"))


def _same(a: str, b: str) -> bool:
    def flat(x: str) -> str:
        return " ".join(unicodedata.normalize("NFC", x).split())
    return flat(a) == flat(b)


def validate_correction(seg: Mapping[str, Any], old: str, new: str, ctx: AddressCtx | None,
                        other_terms: set[str], source_lang: str,
                        glossary: Sequence[tuple[str, str]] = ()) -> str | None:
    """None khi nhận bản sửa new thay lời hiện tại old của câu seg; không thì mã lý do từ chối:
    empty, han, echo, keep_marker, unchanged (bỏ qua lặng lẽ); too_long, too_short, address, glossary (ghi vào
    translation.review để người dùng xem). Độ dài theo vi_min_syllables/vi_max_syllables của câu (đã có sau
    bước kiểm độ dài): "không tệ hơn" bản cũ."""
    if not new or not new.strip():
        return "empty"
    if has_han(new):
        return "han"
    if is_keep_marker(new):
        return "keep_marker"
    if looks_like_echo(new):
        return "echo"
    if _same(old, new):
        return "unchanged"
    high, low = seg.get("vi_max_syllables"), seg.get("vi_min_syllables")
    n_new, n_old = count_syllables(new), count_syllables(old)
    if isinstance(high, int) and n_new > high and n_new > n_old:
        return "too_long"
    if isinstance(low, int) and n_new < low and n_new < n_old:
        return "too_short"
    src = str(seg.get("text") or "")
    if ctx is not None and check_address(src, new, ctx, other_terms, source_lang) \
            and not check_address(src, old, ctx, other_terms, source_lang):
        return "address"
    for term_src, term_vi in glossary:
        if term_src and term_vi and term_src in src and norm(term_vi) in norm(old) \
                and norm(term_vi) not in norm(new):
            return "glossary"
    return None


def _record(category: str, note: str | None, *, applied: bool, previous_vi: str | None = None,
            suggested_vi: str | None = None, reject_reason: str | None = None) -> dict[str, Any]:
    return {"category": category, "applied": applied, "previous_vi": previous_vi,
            "suggested_vi": suggested_vi, "reject_reason": reject_reason, "note": note}


def _mark_reviewed(seg: dict[str, Any], review: dict[str, Any] | None = None) -> None:
    tr = dict(seg.get("translation") or {}) if isinstance(seg.get("translation"), Mapping) else {}
    tr["reviewed"] = True
    if review is not None:
        tr["review"] = review
    else:
        tr.pop("review", None)
    seg["translation"] = tr


def apply_correction(seg: dict[str, Any], new: str, category: str, note: str | None, ctx: AddressCtx | None,
                     other_terms: set[str], source_lang: str) -> None:
    """Thay lời Việt bằng bản sửa đã qua validate_correction: ghi translation.reviewed và review (applied
    true, previous_vi), tts_stale true nếu câu đã có giọng, tính lại cờ address_mismatch, too_long,
    too_short."""
    old = str(seg.get("vi") or "")
    seg["vi"] = new
    _mark_reviewed(seg, _record(category, note, applied=True, previous_vi=old))
    if seg.get("tts"):
        seg["tts_stale"] = True
    src = str(seg.get("text") or "")
    mismatch = ctx is not None and check_address(src, new, ctx, other_terms, source_lang)
    jobfile.set_flag(seg, "address_mismatch", mismatch)
    low, high = seg.get("vi_min_syllables"), seg.get("vi_max_syllables")
    if isinstance(low, int) and isinstance(high, int):
        too_long, too_short = length_flags(new, low, high)
        jobfile.set_flag(seg, "too_long", too_long)
        jobfile.set_flag(seg, "too_short", too_short)


# ---- vòng soát của khâu ----

def _ordered(job: Mapping[str, Any]) -> list[dict[str, Any]]:
    return sorted((s for s in job.get("segments") or [] if isinstance(s, dict)),
                  key=lambda s: (float(s.get("start") or 0.0), int(s["id"])))


def review_windows(segments: Sequence[Mapping[str, Any]], window: int) -> list[tuple[int, int]]:
    """Cửa sổ [đầu, cuối) liên tiếp window câu theo thời gian, chỉ giữ cửa sổ có ít nhất một câu cần soát."""
    window = max(1, int(window))
    return [(a, min(len(segments), a + window)) for a in range(0, len(segments), window)
            if any(is_reviewable(s) for s in segments[a:a + window])]


def count_reviewable(job: Mapping[str, Any]) -> int:
    return sum(1 for s in job.get("segments") or [] if isinstance(s, Mapping) and is_reviewable(s))


def _null(_fraction: float, _message: str | None = None) -> None:
    """ProgressFn không làm gì."""


def fit_long_proposals(translator: Any, proposals: dict[int, Mapping[str, Any]],
                       segs: Mapping[int, Mapping[str, Any]], editable: Mapping[int, str],
                       items: Mapping[int, Any], address: Mapping[int, AddressCtx], other: set[str],
                       source_lang: str, pairs: Sequence[tuple[str, str]], ctx: TranslateContext,
                       uses_ctx: bool) -> int:
    """Bản sửa loại FIT_CATEGORIES bị validate_correction từ chối vì too_long: nhờ translator.shorten viết
    lại cho vừa số âm tiết tối đa (docs/adr/1024). Bản rút gọn hợp lệ thay "vi" của proposal (note thêm
    FIT_NOTE); không được thì để nguyên cho vòng ghi từ chối như cũ. Gọi ngoài khoá job.json. Trả số câu đã
    rút gọn được."""
    shorten = getattr(translator, "shorten", None)
    if not callable(shorten):
        return 0
    todo: list[int] = []
    for sid, p in proposals.items():
        seg, old = segs.get(sid), editable.get(sid)
        if seg is None or old is None or sid not in items:
            continue
        if normalize_category(p.get("category")) not in FIT_CATEGORIES:
            continue
        new = clean_text(p.get("vi"))
        if validate_correction(seg, old, new, address.get(sid), other, source_lang, pairs) == "too_long":
            todo.append(sid)
    if not todo:
        return 0
    kwargs: dict[str, Any] = {"context": ctx} if uses_ctx else {}
    try:
        out = shorten([items[sid] for sid in todo], [clean_text(proposals[sid].get("vi")) for sid in todo],
                      _null, **kwargs)
    except Exception as e:
        if is_oom(e):
            raise
        log.warning("rút gọn bản sửa quá dài lỗi (%s), giữ từ chối", e)
        return 0
    fitted = 0
    for sid, short in zip(todo, out):
        short = clean_text(short)
        seg, old = segs[sid], editable[sid]
        if validate_correction(seg, old, short, address.get(sid), other, source_lang, pairs) is not None:
            continue
        note = _note(proposals[sid].get("note"))
        proposals[sid] = {**proposals[sid], "vi": short,
                          "note": _note(f"{note}; {FIT_NOTE}" if note else FIT_NOTE)}
        fitted += 1
    return fitted


def review_job(translator: Any, job_dir: Path, source_lang: str, settings: ReviewSettings,
               progress: ProgressFn, *, glossary: Sequence[Any] | None = None,
               max_cps: float = DEFAULT_MAX_CPS, sec_per_syllable: float = DEFAULT_SEC_PER_SYLLABLE,
               min_fill: float = DEFAULT_MIN_FILL) -> dict[str, Any]:
    """Soát mọi cửa sổ có câu cần soát của job (adapter đã load()); ghi job.json sau mỗi cửa sổ; trả số liệu
    {windows, lines, applied, rejected, applied_by_category, rejected_by_reason, errors} và gửi emit_metrics.
    Adapter lỗi (trừ OOM) thì dừng soát, giữ các cửa sổ đã xong, khâu vẫn thành công (câu chưa soát được soát
    ở lần chạy sau)."""
    t0 = time.monotonic()
    job = jobfile.load(job_dir)
    windows = review_windows(_ordered(job), settings.window)
    total = count_reviewable(job)
    pairs = glossary_pairs(glossary)
    caps = capabilities_of(translator)
    applied: Counter[str] = Counter()
    rejected: Counter[str] = Counter()
    lines = 0
    errors = 0
    fitted = 0
    progress(0.0, MSG_REVIEW)
    for k, (a, b) in enumerate(windows):
        job = jobfile.load(job_dir)
        ordered = _ordered(job)
        chunk = ordered[a:b]
        editable = {int(s["id"]): str(s["vi"]) for s in chunk if is_reviewable(s)}
        if not editable:
            continue
        story = usable_story(job)
        address = build_address_ctx(job)
        other = other_terms_for(job.get("address_matrix") if isinstance(job.get("address_matrix"), Mapping)
                                else None)
        items = [make_item(s, segment_budget(s, max_cps), address.get(int(s["id"])), caps.uses_address,
                           syllables=segment_syllable_budget(s, sec_per_syllable, min_fill)) for s in chunk]
        current = [s.get("vi") if isinstance(s.get("vi"), str) else None for s in chunk]
        n = settings.context
        ctx = TranslateContext(before=[context_line(s) for s in ordered[max(0, a - n):a]] if n else [],
                               after=[context_line(s) for s in ordered[b:b + n]] if n else [],
                               names=display_names(speaker_names(job), story), speakers=speaker_infos(job),
                               story=story, glossary=pairs, allow_keep=False)
        fixed = {int(s["id"]) for s in chunk} - set(editable)
        kwargs: dict[str, Any] = {"context": ctx} if uses_context(translator) else {}
        try:
            raw = translator.review(items, current, source_lang, _null, fixed=fixed, **kwargs)
        except Exception as e:
            if is_oom(e):
                raise
            log.error("soát bản dịch lỗi ở cửa sổ %d/%d (%s), dừng soát", k + 1, len(windows), e,
                      exc_info=True)
            errors += 1
            break
        proposals: dict[int, Mapping[str, Any]] = {}
        for p in raw or []:
            sid = seg_id_of(p.get("id")) if isinstance(p, Mapping) else None
            if sid is not None and sid in editable and sid not in proposals:
                proposals[sid] = p
        fitted += fit_long_proposals(translator, proposals, {int(s["id"]): s for s in chunk}, editable,
                                     {it.id: it for it in items}, address, other, source_lang, pairs, ctx,
                                     bool(kwargs))
        with jobfile.edit(job_dir) as current_job:
            by_id = jobfile.segment_map(current_job)
            for sid, old in editable.items():
                seg = by_id.get(sid)
                if seg is None or not is_reviewable(seg) or seg.get("vi") != old:
                    continue                      # người dùng vừa sửa câu này: để nguyên
                lines += 1
                p = proposals.get(sid)
                if p is None:
                    _mark_reviewed(seg)
                    continue
                new = clean_text(p.get("vi"))
                category = normalize_category(p.get("category"))
                note = _note(p.get("note"))
                ctx_a = address.get(sid)
                reason = validate_correction(seg, old, new, ctx_a, other, source_lang, pairs)
                if reason is None:
                    apply_correction(seg, new, category, note, ctx_a, other, source_lang)
                    applied[category] += 1
                    continue
                rejected[reason] += 1
                record = _record(category, note, applied=False, suggested_vi=new, reject_reason=reason)
                _mark_reviewed(seg, record if reason in RECORDED_REJECTS else None)
        done = min(total, lines)
        progress((k + 1) / max(1, len(windows)), f"Đã soát {done}/{total} câu")
    stats = {"windows": len(windows), "lines": lines, "applied": sum(applied.values()),
             "rejected": sum(rejected.values()), "applied_by_category": dict(applied),
             "rejected_by_reason": dict(rejected), "errors": errors, "fitted": fitted}
    emit_metrics(review_windows=stats["windows"], review_lines=lines, review_applied=stats["applied"],
                 review_rejected=stats["rejected"], review_applied_by_category=dict(applied),
                 review_rejected_by_reason=dict(rejected), review_errors=errors, review_fitted=fitted,
                 review_s=round(time.monotonic() - t0, 2))
    log.info("soát bản dịch: %d cửa sổ, %d câu, sửa %d %s (rút gọn cho vừa %d), từ chối %d %s", len(windows),
             lines, stats["applied"], dict(applied), fitted, stats["rejected"], dict(rejected))
    return stats


__all__ = [
    "DEFAULT_REVIEW_CONTEXT", "DEFAULT_REVIEW_WINDOW", "MSG_REVIEW", "RECORDED_REJECTS", "REVIEW_CATEGORIES",
    "REVIEW_CATEGORY_LABELS", "SILENT_REJECTS", "ReviewSettings", "apply_correction", "count_reviewable",
    "is_reviewable", "normalize_category", "parse_review", "review_job", "review_settings", "review_windows",
    "validate_correction",
]
