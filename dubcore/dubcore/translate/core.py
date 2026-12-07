"""Hàm dịch chung của mục Giao diện nội bộ: vi_max_chars, translate_segments, translate_one, shorten_one,
fit_lengths.

Dùng adapter qua giao diện của code khung (Translator.translate, AddressSuggester.shorten) và chỉ đọc
capabilities, không viết if theo tên model: uses_context (truyền context=), uses_address (đưa xưng hô vào câu,
dịch lại khi lệch), respects_max_chars (theo ngân sách độ dài).

Ngân sách độ dài tính bằng âm tiết (dubcore.translate.budget, docs/adr/0993): mỗi câu có khoảng
[vi_min_syllables, vi_max_syllables] theo độ dài khe và tốc độ nói của preset TTS. Hậu kiểm: vượt tối đa thì
rút gọn tối đa 2 lần (giữ bản ít âm tiết nhất); dưới tối thiểu thì dịch lại MỘT lần cho đầy đủ, tự nhiên hơn
(cùng ý, không thêm thông tin), vẫn ngắn thì giữ và gắn cờ too_short. vi_max_chars vẫn tính để tương thích.

Câu không lời (docs/adr/0997): khâu translate đã bỏ câu luật dubcore.translate.nonverbal nhận ra. LLM
còn có thể trả "<GIỮ>" cho câu chỉ là âm thanh: translate_segments nhận khi câu gốc ngắn
(llm_keep_allowed) và người dùng chưa yêu cầu dịch câu đó (keep_original_by khác "user"), trả
{"keep_original": True, "vi": None}; không thì hỏi lại câu đó với lời nhắc phải dịch. translate_one
(retranslate) không cho phép giữ tiếng gốc. Bản rút gọn hay bản đầy đủ hơn là "<GIỮ>" thì bỏ.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import Any, Callable, Mapping, Sequence

from dubcore.core.interfaces import ProgressFn, StageError, TranslateItem
from dubcore.translate.address import check_address
from dubcore.translate.api import (
    AddressCtx,
    SpeakerInfo,
    TranslateContext,
    capabilities_of,
    context_line,
    glossary_pairs,
    is_suggester,
    lookup_ctx,
    make_item,
    uses_context,
)
from dubcore.translate.budget import (
    DEFAULT_MIN_FILL,
    DEFAULT_SEC_PER_SYLLABLE,
    compute_syllable_plan,
    count_syllables,
    segment_syllable_budget,
)
from dubcore.translate.nonverbal import BY_LLM, BY_USER, is_keep_marker, llm_keep_allowed
from dubcore.translate.prompts import MUST_TRANSLATE_NOTE, clean_text, has_han, looks_like_echo

log = logging.getLogger(__name__)

DEFAULT_MAX_CPS = 17.0          # options.translation.max_chars_per_second mặc định
DEFAULT_CONTEXT = 3             # câu ngữ cảnh trước và sau mỗi lô
DEFAULT_BATCH_SIZE = 8          # lô của gpu12; --degrade 1 còn 4 (khâu translate quyết định)
MAX_SHORTEN_ATTEMPTS = 2        # "rút gọn tối đa 2 lần, vẫn dài thì giữ bản ngắn nhất"
MAX_EXPAND_ATTEMPTS = 2         # câu quá ngắn: dịch lại đầy đủ hơn tối đa hai lần, vẫn ngắn thì gắn cờ too_short
RETRANSLATE_CONTEXT = 2         # retranslate, shorten: 2 câu trước và 2 câu sau
SHORTER_NOTE = "Bản dịch trước nhiều âm tiết hơn mức cho phép; dịch ngắn hơn, giữ ý chính và cách xưng hô."
FULLER_NOTE = ("Bản dịch trước quá ngắn so với thời gian nhân vật nói. Dịch lại cùng ý cho đầy đủ, tự "
               "nhiên như lời thoại tiếng Việt để lấp khoảng số âm tiết yêu cầu; không thêm thông tin mới, "
               "không thêm từ đệm vô nghĩa, không vượt quá số âm tiết tối đa.")


def vi_max_chars(start: float, end: float, max_cps: float = DEFAULT_MAX_CPS) -> int:
    """round((end - start) × max_cps), ví dụ round(2.68 × 17) = 46; độ dài làm tròn 10 ms trước (mốc thời
    gian của API là 2 chữ số thập phân). Không nhỏ hơn 1."""
    duration = round(float(end) - float(start), 2)
    return max(1, int(round(duration * float(max_cps))))


def segment_budget(seg: Mapping[str, Any], max_cps: float = DEFAULT_MAX_CPS) -> int:
    """vi_max_chars của câu: giá trị đã có trong job.json, không có thì tính từ start/end."""
    value = seg.get("vi_max_chars")
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return vi_max_chars(seg["start"], seg["end"], max_cps)


def fuller_notes(items: Sequence[TranslateItem], current: Sequence[str]) -> list[str]:
    """Lưu ý cho lần dịch lại câu quá ngắn: FULLER_NOTE và bản trước của từng câu kèm số âm tiết."""
    notes = [FULLER_NOTE]
    for it, vi in zip(items, current):
        if it.target_syllables and it.max_syllables:
            want = f"cần khoảng {it.target_syllables}, tối đa {it.max_syllables}"
        elif it.max_syllables:
            want = f"cần khoảng {it.min_syllables}–{it.max_syllables}"
        else:
            want = "cần dài hơn"
        notes.append(f"[{it.id}] bản trước {count_syllables(vi)} âm tiết ({want}): {vi}")
    return notes


def _seg_key(seg: Mapping[str, Any]) -> tuple[float, int]:
    return float(seg.get("start") or 0.0), int(seg["id"])


def _null(_fraction: float, _message: str | None = None) -> None:
    """ProgressFn không làm gì."""


def call_translate(translator: Any, items: Sequence[TranslateItem], source_lang: str,
                   glossary: Sequence[tuple[str, str]], ctx: TranslateContext | None,
                   progress: ProgressFn | None = None) -> list[str]:
    """Gọi adapter.translate đúng giao diện (context= chỉ khi uses_context) và kiểm số câu trả về."""
    prog = progress or _null
    if uses_context(translator):
        out = translator.translate(list(items), source_lang, list(glossary), prog, context=ctx)
    else:
        out = translator.translate(list(items), source_lang, list(glossary), prog)
    if not isinstance(out, (list, tuple)) or len(out) != len(items):
        got = len(out) if isinstance(out, (list, tuple)) else type(out).__name__
        raise StageError("STAGE_FAILED", f"adapter dịch trả {got} câu cho {len(items)} câu vào",
                         {"adapter_code": "TRANSLATION_COUNT_MISMATCH", "expected": len(items), "got": got})
    return [clean_text(x) for x in out]


def call_shorten(translator: Any, items: Sequence[TranslateItem], current: Sequence[str], source_lang: str,
                 glossary: Sequence[tuple[str, str]], ctx: TranslateContext | None,
                 progress: ProgressFn | None = None) -> list[str]:
    """Rút gọn bằng AddressSuggester.shorten; adapter chỉ có translate (và theo vi_max_chars) thì dịch lại
    với lời nhắc dịch ngắn hơn."""
    prog = progress or _null
    if is_suggester(translator):
        if uses_context(translator):
            sctx = replace(ctx or TranslateContext(), glossary=list(glossary))
            out = translator.shorten(list(items), list(current), prog, context=sctx)
        else:
            out = translator.shorten(list(items), list(current), prog)
        if not isinstance(out, (list, tuple)) or len(out) != len(items):
            raise StageError("STAGE_FAILED", "adapter rút gọn trả sai số câu",
                             {"adapter_code": "TRANSLATION_COUNT_MISMATCH", "expected": len(items)})
        return [clean_text(x) for x in out]
    rctx = replace(ctx or TranslateContext(), notes=[*(ctx.notes if ctx else []), SHORTER_NOTE])
    return call_translate(translator, items, source_lang, glossary, rctx, prog)


def call_expand(translator: Any, items: Sequence[TranslateItem], current: Sequence[str], source_lang: str,
                glossary: Sequence[tuple[str, str]], ctx: TranslateContext | None,
                progress: ProgressFn | None = None) -> list[str]:
    """Dịch lại câu quá ngắn cho đầy đủ hơn: translate với FULLER_NOTE và bản trước của từng câu."""
    notes = [*(ctx.notes if ctx else []), *fuller_notes(items, current)]
    rctx = replace(ctx or TranslateContext(), notes=notes)
    return call_translate(translator, items, source_lang, glossary, rctx, progress)


def _empty_error(seg_id: int) -> StageError:
    return StageError("STAGE_FAILED", f"adapter dịch trả lời rỗng cho câu seg_{seg_id:05d}",
                      {"adapter_code": "EMPTY_TRANSLATION", "segment_id": f"seg_{seg_id:05d}"})


def _mismatch(seg: Mapping[str, Any], vi: str, ctx: AddressCtx | None, other_terms: set[str],
              source_lang: str) -> bool:
    if ctx is None or not vi:
        return False
    return check_address(str(seg.get("text") or ""), vi, ctx, other_terms, source_lang)


def _keeps_address(cand: str, current: str, seg: Mapping[str, Any], ctx: AddressCtx | None,
                   other_terms: set[str] | None, source_lang: str | None) -> bool:
    """Bản mới không làm lệch xưng hô của một bản đang đúng (chỉ kiểm khi có đủ ngữ cảnh)."""
    if ctx is not None and other_terms is not None and source_lang:
        if _mismatch(seg, cand, ctx, other_terms, source_lang) and \
                not _mismatch(seg, current, ctx, other_terms, source_lang):
            return False
    return True


def _acceptable(cand: str, current: str, seg: Mapping[str, Any], ctx: AddressCtx | None,
                other_terms: set[str] | None, source_lang: str | None) -> bool:
    """Bản rút gọn được nhận khi không rỗng, không còn chữ Hán, ít âm tiết hơn bản hiện tại và không làm lệch
    xưng hô của một bản đang đúng."""
    if not cand or has_han(cand) or is_keep_marker(cand) or count_syllables(cand) >= count_syllables(current):
        return False
    return _keeps_address(cand, current, seg, ctx, other_terms, source_lang)


def _acceptable_fuller(cand: str, current: str, max_syllables: int | None, seg: Mapping[str, Any],
                       ctx: AddressCtx | None, other_terms: set[str] | None, source_lang: str | None) -> bool:
    """Bản dịch lại đầy đủ hơn được nhận khi không rỗng, không còn chữ Hán, không chép prompt, nhiều âm tiết
    hơn bản hiện tại nhưng không vượt tối đa, và không làm lệch xưng hô của một bản đang đúng."""
    if not cand or has_han(cand) or looks_like_echo(cand) or is_keep_marker(cand):
        return False
    n = count_syllables(cand)
    if n <= count_syllables(current) or (max_syllables is not None and n > max_syllables):
        return False
    return _keeps_address(cand, current, seg, ctx, other_terms, source_lang)


def _over(vi: str, it: TranslateItem) -> bool:
    if it.max_syllables is not None:
        return count_syllables(vi) > it.max_syllables
    return bool(it.max_chars) and len(vi) > it.max_chars


def _under(vi: str, it: TranslateItem) -> bool:
    return it.min_syllables is not None and bool(vi) and count_syllables(vi) < it.min_syllables


def fit_lengths(translator: Any, items: Sequence[TranslateItem], segs: Sequence[Mapping[str, Any]],
                outs: list[str], source_lang: str, glossary: Sequence[tuple[str, str]],
                ctx: TranslateContext | None, *, address: Sequence[AddressCtx | None] | None = None,
                other_terms: set[str] | None = None, max_shorten: int = MAX_SHORTEN_ATTEMPTS,
                max_expand: int = MAX_EXPAND_ATTEMPTS) -> list[int]:
    """Hậu kiểm độ dài theo âm tiết (sửa outs tại chỗ, trả chỉ số các câu đã đổi).

    Câu vượt max_syllables: rút gọn tối đa max_shorten lần, nhận bản ít âm tiết hơn, vẫn dài thì giữ bản ngắn
    nhất. Câu dưới min_syllables: dịch lại tối đa max_expand lần (mặc định hai) với lời nhắc dịch đầy đủ, tự nhiên
    hơn; nhận bản nhiều âm tiết hơn mà không vượt tối đa, không thì giữ bản cũ (người gọi gắn cờ too_short).
    Bản mới làm lệch xưng hô của một bản đang đúng thì bỏ."""
    ctxs = list(address) if address is not None else [None] * len(items)
    changed: set[int] = set()
    over = [k for k in range(len(items)) if _over(outs[k], items[k])]
    for _ in range(max(0, int(max_shorten))):
        if not over:
            break
        cands = call_shorten(translator, [items[k] for k in over], [outs[k] for k in over], source_lang,
                             glossary, ctx)
        still: list[int] = []
        for k, cand in zip(over, cands):
            if _acceptable(cand, outs[k], segs[k], ctxs[k], other_terms, source_lang):
                outs[k] = cand
                changed.add(k)
            if _over(outs[k], items[k]):
                still.append(k)
        over = still
    under = [k for k in range(len(items)) if _under(outs[k], items[k])]
    for _ in range(max(0, int(max_expand))):
        if not under:
            break
        cands = call_expand(translator, [items[k] for k in under], [outs[k] for k in under], source_lang,
                            glossary, ctx)
        still = []
        for k, cand in zip(under, cands):
            if _acceptable_fuller(cand, outs[k], items[k].max_syllables, segs[k], ctxs[k], other_terms,
                                  source_lang):
                outs[k] = cand
                changed.add(k)
            if _under(outs[k], items[k]):
                still.append(k)
        under = still
    return sorted(changed)


def _neighbors_ctx(ordered: Sequence[Mapping[str, Any]], first: int, last: int, n: int,
                   vi_now: Mapping[int, str | None]) -> tuple[list[Any], list[Any]]:
    before = [context_line(s, vi_now.get(int(s["id"])) or "") for s in ordered[max(0, first - n):first]]
    after = [context_line(s, vi_now.get(int(s["id"])) or "") for s in ordered[last + 1:last + 1 + n]]
    return before, after


def translate_segments(translator: Any, segments: Sequence[Mapping[str, Any]], source_lang: str,
                       address: Mapping[Any, AddressCtx], glossary: Sequence[Any] | None = None,
                       max_cps: float = DEFAULT_MAX_CPS, context: int = DEFAULT_CONTEXT,
                       batch_size: int = DEFAULT_BATCH_SIZE, keep_ids: set[int] | None = None,
                       progress: ProgressFn | None = None, *, names: Mapping[str, str] | None = None,
                       speakers: Mapping[str, SpeakerInfo] | None = None,
                       other_terms: set[str] | None = None,
                       on_batch: Callable[[list[dict[str, Any]]], None] | None = None,
                       max_shorten: int = MAX_SHORTEN_ATTEMPTS,
                       sec_per_syllable: float = DEFAULT_SEC_PER_SYLLABLE, min_fill: float = DEFAULT_MIN_FILL,
                       max_expand: int = MAX_EXPAND_ATTEMPTS,
                       allow_keep: bool = True,
                       story: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Dịch mọi câu (trừ keep_ids, vẫn đưa vào ngữ cảnh) theo lô batch_size câu kèm context câu trước và sau.

    Mỗi lô: dịch; hậu kiểm xưng hô, lệch thì dịch lại một lần với nhắc rõ từ gọi và từ tự xưng (adapter
    uses_address), vẫn lệch thì "address_mismatch": True; hậu kiểm độ dài theo âm tiết (fit_lengths, adapter
    respects_max_chars): vượt vi_max_syllables thì rút gọn tối đa max_shorten lần, dưới vi_min_syllables thì
    dịch lại đầy đủ hơn một lần. Trả [{"id": 12, "vi": "Sao giờ anh mới tới?", "vi_max_chars": 46,
    "vi_max_syllables": 11, "vi_min_syllables": 8, "too_long": False, "too_short": True}, ...] theo thứ tự
    thời gian; on_batch nhận kết quả từng lô ngay khi xong để khâu ghi job.json.

    allow_keep: LLM trả "<GIỮ>" cho câu gốc ngắn (llm_keep_allowed) mà người dùng chưa yêu cầu dịch thì
    câu được giữ tiếng gốc: {"id", "vi": None, "keep_original": True, "keep_original_by": "llm", ngân
    sách}; không đủ điều kiện thì hỏi lại riêng câu đó với lời nhắc phải dịch (vẫn "<GIỮ>" hay rỗng thì
    lỗi EMPTY_TRANSLATION).

    story: khối story của job (docs/adr/1011), đưa vào ngữ cảnh mọi lô (TranslateContext.story)."""
    prog = progress or _null
    caps = capabilities_of(translator)
    pairs = glossary_pairs(glossary)
    keep = {int(x) for x in keep_ids or ()}
    ordered = sorted(segments, key=_seg_key)
    index = {int(s["id"]): i for i, s in enumerate(ordered)}
    todo = [s for s in ordered if int(s["id"]) not in keep]
    vi_now: dict[int, str | None] = {int(s["id"]): (s.get("vi") if int(s["id"]) in keep else None)
                                     for s in ordered}
    other = set(other_terms or ())
    base_ctx = TranslateContext(names=dict(names or {}), speakers=dict(speakers or {}), allow_keep=allow_keep,
                                story=dict(story) if story else None)
    results: list[dict[str, Any]] = []
    total = len(todo)
    batch_size = max(1, int(batch_size))
    prog(0.0, f"Đã dịch 0/{total} câu")
    for b in range(0, total, batch_size):
        batch = todo[b:b + batch_size]
        budgets = [vi_max_chars(s["start"], s["end"], max_cps) for s in batch]
        syl = [compute_syllable_plan(s, sec_per_syllable, min_fill) for s in batch]
        ctxs = [lookup_ctx(address, int(s["id"])) for s in batch]
        items = [make_item(s, budgets[k], ctxs[k], caps.uses_address, syllables=syl[k])
                 for k, s in enumerate(batch)]
        before, after = _neighbors_ctx(ordered, index[int(batch[0]["id"])], index[int(batch[-1]["id"])],
                                       max(0, int(context)), vi_now)
        bctx = replace(base_ctx, before=before, after=after)
        outs = call_translate(translator, items, source_lang, pairs, bctx)
        kept: set[int] = set()                               # câu LLM trả "<GIỮ>" và được giữ tiếng gốc
        must: set[int] = set()                               # câu LLM trả "<GIỮ>" mà phải dịch
        for k, out in enumerate(outs):
            if is_keep_marker(out):
                user_wants = batch[k].get("keep_original_by") == BY_USER
                if allow_keep and not user_wants and llm_keep_allowed(items[k].text):
                    kept.add(k)
                else:
                    must.add(k)
                outs[k] = ""
        for k, out in enumerate(outs):                       # câu trả lời rỗng: hỏi riêng câu đó một lần
            if not out and k not in kept:
                one_ctx = replace(bctx, notes=[*bctx.notes, MUST_TRANSLATE_NOTE]) if k in must else bctx
                again = call_translate(translator, [items[k]], source_lang, pairs, one_ctx)[0]
                if not again or is_keep_marker(again):
                    raise _empty_error(items[k].id)
                outs[k] = again
        flags = [_mismatch(s, outs[k], ctxs[k], other, source_lang) for k, s in enumerate(batch)]
        wrong = [k for k, f in enumerate(flags) if f]
        if wrong and caps.uses_address:
            log.info("lô %d: %d câu lệch xưng hô, dịch lại với nhắc rõ", b // batch_size + 1, len(wrong))
            strict_outs = call_translate(translator, [items[k] for k in wrong], source_lang, pairs,
                                         replace(bctx, strict_address=True))
            for k, cand in zip(wrong, strict_outs):
                if cand and not has_han(cand) and not is_keep_marker(cand) and \
                        not _mismatch(batch[k], cand, ctxs[k], other, source_lang):
                    outs[k], flags[k] = cand, False
        if caps.respects_max_chars:
            for k in fit_lengths(translator, items, batch, outs, source_lang, pairs, bctx, address=ctxs,
                                 other_terms=other, max_shorten=max_shorten, max_expand=max_expand):
                flags[k] = _mismatch(batch[k], outs[k], ctxs[k], other, source_lang)
        batch_results: list[dict[str, Any]] = []
        for k, s in enumerate(batch):
            sid = int(s["id"])
            if k in kept:
                vi_now[sid] = None
                batch_results.append({"id": sid, "vi": None, "keep_original": True,
                                      "keep_original_by": BY_LLM, "vi_max_chars": budgets[k],
                                      "vi_max_syllables": syl[k][1], "vi_min_syllables": syl[k][0],
                                      "too_long": False, "too_short": False})
                continue
            vi_now[sid] = outs[k]
            n = count_syllables(outs[k])
            res: dict[str, Any] = {"id": sid, "vi": outs[k], "vi_max_chars": budgets[k],
                                   "vi_max_syllables": syl[k][1], "vi_min_syllables": syl[k][0],
                                   "too_long": n > syl[k][1], "too_short": n < syl[k][0]}
            if flags[k]:
                res["address_mismatch"] = True
            batch_results.append(res)
        results.extend(batch_results)
        if on_batch is not None:
            on_batch(batch_results)
        done = min(total, b + len(batch))
        prog(done / total if total else 1.0, f"Đã dịch {done}/{total} câu")
    return results


def _split_neighbors(segment: Mapping[str, Any], neighbors: Sequence[Mapping[str, Any]],
                     n: int = RETRANSLATE_CONTEXT) -> tuple[list[Any], list[Any]]:
    key = _seg_key(segment)
    sid = int(segment["id"])
    others = sorted((s for s in neighbors if int(s["id"]) != sid), key=_seg_key)
    before = [context_line(s) for s in others if _seg_key(s) < key][-n:]
    after = [context_line(s) for s in others if _seg_key(s) > key][:n]
    return before, after


def one_item(translator: Any, segment: Mapping[str, Any], address: AddressCtx | None,
             max_chars: int | None = None, syllables: tuple[int, ...] | None = None, *,
             max_cps: float = DEFAULT_MAX_CPS, sec_per_syllable: float = DEFAULT_SEC_PER_SYLLABLE,
             min_fill: float = DEFAULT_MIN_FILL) -> TranslateItem:
    """TranslateItem của một câu kèm ngân sách: max_chars mặc định là vi_max_chars của câu, syllables mặc định
    là (vi_min_syllables, vi_max_syllables) đã lưu hoặc tính từ start/end."""
    budget = int(max_chars) if max_chars else segment_budget(segment, max_cps)
    syl = syllables or segment_syllable_budget(segment, sec_per_syllable, min_fill)
    return make_item(segment, budget, address, capabilities_of(translator).uses_address, syllables=syl)


def neighbors_context(segment: Mapping[str, Any], neighbors: Sequence[Mapping[str, Any]], *,
                      names: Mapping[str, str] | None = None, hint: str | None = None,
                      strict: bool = False, story: Mapping[str, Any] | None = None) -> TranslateContext:
    """Ngữ cảnh của tác vụ một câu: tối đa 2 câu trước và 2 câu sau kèm vi hiện có, story nếu có."""
    before, after = _split_neighbors(segment, neighbors)
    return TranslateContext(before=before, after=after, names=dict(names or {}), hint=hint or None,
                            strict_address=strict, allow_keep=False, story=dict(story) if story else None)


def translate_one(translator: Any, segment: Mapping[str, Any], neighbors: Sequence[Mapping[str, Any]],
                  source_lang: str, address: AddressCtx | None, hint: str | None = None,
                  max_chars: int | None = None, glossary: Sequence[Any] | None = None, *,
                  names: Mapping[str, str] | None = None, max_cps: float = DEFAULT_MAX_CPS,
                  strict: bool = False, syllables: tuple[int, ...] | None = None,
                  sec_per_syllable: float = DEFAULT_SEC_PER_SYLLABLE,
                  min_fill: float = DEFAULT_MIN_FILL, story: Mapping[str, Any] | None = None) -> str:
    """Dịch một câu (lệnh retranslate, nút "Dịch giúp tôi"): neighbors là tối đa 2 câu trước và 2 câu sau kèm
    vi hiện có; max_chars mặc định là vi_max_chars của câu, syllables là (min, max) âm tiết (mặc định theo
    câu); address là ngữ cảnh xưng hô theo ma trận hiện tại. strict=True nhắc rõ từ gọi và từ tự xưng (dịch
    lại khi hậu kiểm lệch). Hậu kiểm độ dài do người gọi làm bằng fit_lengths."""
    item = one_item(translator, segment, address, max_chars, syllables, max_cps=max_cps,
                    sec_per_syllable=sec_per_syllable, min_fill=min_fill)
    ctx = neighbors_context(segment, neighbors, names=names, hint=hint, strict=strict, story=story)
    out = call_translate(translator, [item], source_lang, glossary_pairs(glossary), ctx)[0]
    if is_keep_marker(out):        # người dùng đã yêu cầu dịch câu này: hỏi lại với lời nhắc phải dịch
        ctx = replace(ctx, notes=[*ctx.notes, MUST_TRANSLATE_NOTE])
        out = call_translate(translator, [item], source_lang, glossary_pairs(glossary), ctx)[0]
    if not out or is_keep_marker(out):
        raise _empty_error(item.id)
    return out


def shorten_one(translator: Any, segment: Mapping[str, Any], neighbors: Sequence[Mapping[str, Any]],
                address: AddressCtx | None, max_syllables: int, glossary: Sequence[Any] | None = None, *,
                names: Mapping[str, str] | None = None, source_lang: str | None = None,
                other_terms: set[str] | None = None, attempts: int = MAX_SHORTEN_ATTEMPTS,
                min_syllables: int | None = None, max_chars: int | None = None,
                max_cps: float = DEFAULT_MAX_CPS) -> str:
    """Viết lại lời Việt ít âm tiết hơn (lệnh shorten, nút "Rút gọn giúp tôi"), tối đa 2 lần, giữ bản ít âm
    tiết nhất, dừng khi không vượt max_syllables; không bao giờ dài hơn bản cũ. Truyền source_lang và
    other_terms thì bỏ bản rút gọn làm lệch xưng hô."""
    current = str(segment.get("vi") or "")
    if not current:
        raise StageError("STAGE_FAILED", f"câu seg_{int(segment['id']):05d} chưa có lời Việt để rút gọn",
                         {"adapter_code": "NO_VI", "segment_id": f"seg_{int(segment['id']):05d}"})
    caps = capabilities_of(translator)
    if not is_suggester(translator) and not caps.respects_max_chars:
        raise StageError("STAGE_FAILED", f"adapter {getattr(translator, 'name', '?')} không rút gọn được",
                         {"adapter_code": "SHORTEN_UNSUPPORTED"})
    top = int(max_syllables)
    low = min(top, int(min_syllables)) if min_syllables else None
    chars = int(max_chars) if max_chars else segment_budget(segment, max_cps)
    item = make_item(segment, chars, address, caps.uses_address,
                     syllables=(low if low is not None else 1, top))
    if low is None:
        item.min_syllables = None
    ctx = neighbors_context(segment, neighbors, names=names)
    best = current
    for _ in range(max(1, int(attempts))):
        out = call_shorten(translator, [item], [best], source_lang or "", glossary_pairs(glossary), ctx)[0]
        if _acceptable(out, best, segment, address, other_terms, source_lang):
            best = out
        if count_syllables(best) <= top:
            break
    return best


__all__ = [
    "DEFAULT_BATCH_SIZE", "DEFAULT_CONTEXT", "DEFAULT_MAX_CPS", "FULLER_NOTE", "MAX_EXPAND_ATTEMPTS",
    "MAX_SHORTEN_ATTEMPTS", "RETRANSLATE_CONTEXT", "SHORTER_NOTE", "call_expand", "call_shorten",
    "call_translate", "fit_lengths", "fuller_notes", "neighbors_context", "one_item", "segment_budget",
    "shorten_one", "translate_one", "translate_segments", "vi_max_chars",
]
