"""Hàm dịch chung của mục Giao diện nội bộ: vi_max_chars, translate_segments, translate_one, shorten_one.

Dùng adapter qua giao diện của code khung (Translator.translate, AddressSuggester.shorten) và chỉ đọc
capabilities, không viết if theo tên model: uses_context (truyền context=), uses_address (đưa xưng hô vào câu,
dịch lại khi lệch), respects_max_chars (rút gọn tối đa 2 lần khi vượt vi_max_chars).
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
from dubcore.translate.prompts import clean_text, has_han

log = logging.getLogger(__name__)

DEFAULT_MAX_CPS = 17.0          # options.translation.max_chars_per_second mặc định
DEFAULT_CONTEXT = 3             # câu ngữ cảnh trước và sau mỗi lô
DEFAULT_BATCH_SIZE = 8          # lô của gpu12; --degrade 1 còn 4 (khâu translate quyết định)
MAX_SHORTEN_ATTEMPTS = 2        # "rút gọn tối đa 2 lần, vẫn dài thì giữ bản ngắn nhất"
RETRANSLATE_CONTEXT = 2         # retranslate, shorten: 2 câu trước và 2 câu sau
SHORTER_NOTE = "Bản dịch trước dài hơn số ký tự cho phép; dịch ngắn hơn, giữ ý chính và cách xưng hô."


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


def _empty_error(seg_id: int) -> StageError:
    return StageError("STAGE_FAILED", f"adapter dịch trả lời rỗng cho câu seg_{seg_id:05d}",
                      {"adapter_code": "EMPTY_TRANSLATION", "segment_id": f"seg_{seg_id:05d}"})


def _mismatch(seg: Mapping[str, Any], vi: str, ctx: AddressCtx | None, other_terms: set[str],
              source_lang: str) -> bool:
    if ctx is None or not vi:
        return False
    return check_address(str(seg.get("text") or ""), vi, ctx, other_terms, source_lang)


def _acceptable(cand: str, current: str, seg: Mapping[str, Any], ctx: AddressCtx | None,
                other_terms: set[str] | None, source_lang: str | None) -> bool:
    """Bản rút gọn được nhận khi không rỗng, không còn chữ Hán, ngắn hơn bản hiện tại và không làm lệch
    xưng hô của một bản đang đúng."""
    if not cand or has_han(cand) or len(cand) >= len(current):
        return False
    if ctx is not None and other_terms is not None and source_lang:
        if _mismatch(seg, cand, ctx, other_terms, source_lang) and \
                not _mismatch(seg, current, ctx, other_terms, source_lang):
            return False
    return True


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
                       max_shorten: int = MAX_SHORTEN_ATTEMPTS) -> list[dict[str, Any]]:
    """Dịch mọi câu (trừ keep_ids, vẫn đưa vào ngữ cảnh) theo lô batch_size câu kèm context câu trước và sau.

    Mỗi lô: dịch; hậu kiểm xưng hô, lệch thì dịch lại một lần với nhắc rõ từ gọi và từ tự xưng (adapter
    uses_address), vẫn lệch thì "address_mismatch": True; câu dài hơn vi_max_chars được yêu cầu rút gọn tối
    đa max_shorten lần (adapter respects_max_chars), vẫn dài thì giữ bản ngắn nhất. Trả
    [{"id": 12, "vi": "Sao giờ anh mới tới?", "vi_max_chars": 46}, ...] theo thứ tự thời gian; on_batch nhận
    kết quả từng lô ngay khi xong để khâu ghi job.json."""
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
    base_ctx = TranslateContext(names=dict(names or {}), speakers=dict(speakers or {}))
    results: list[dict[str, Any]] = []
    total = len(todo)
    batch_size = max(1, int(batch_size))
    prog(0.0, f"Đã dịch 0/{total} câu")
    for b in range(0, total, batch_size):
        batch = todo[b:b + batch_size]
        budgets = [vi_max_chars(s["start"], s["end"], max_cps) for s in batch]
        ctxs = [lookup_ctx(address, int(s["id"])) for s in batch]
        items = [make_item(s, budgets[k], ctxs[k], caps.uses_address) for k, s in enumerate(batch)]
        before, after = _neighbors_ctx(ordered, index[int(batch[0]["id"])], index[int(batch[-1]["id"])],
                                       max(0, int(context)), vi_now)
        bctx = replace(base_ctx, before=before, after=after)
        outs = call_translate(translator, items, source_lang, pairs, bctx)
        for k, out in enumerate(outs):                       # câu trả lời rỗng: hỏi riêng câu đó một lần
            if not out:
                again = call_translate(translator, [items[k]], source_lang, pairs, bctx)[0]
                if not again:
                    raise _empty_error(items[k].id)
                outs[k] = again
        flags = [_mismatch(s, outs[k], ctxs[k], other, source_lang) for k, s in enumerate(batch)]
        wrong = [k for k, f in enumerate(flags) if f]
        if wrong and caps.uses_address:
            log.info("lô %d: %d câu lệch xưng hô, dịch lại với nhắc rõ", b // batch_size + 1, len(wrong))
            strict_outs = call_translate(translator, [items[k] for k in wrong], source_lang, pairs,
                                         replace(bctx, strict_address=True))
            for k, cand in zip(wrong, strict_outs):
                if cand and not has_han(cand) and not _mismatch(batch[k], cand, ctxs[k], other, source_lang):
                    outs[k], flags[k] = cand, False
        if caps.respects_max_chars:
            over = [k for k in range(len(batch)) if len(outs[k]) > budgets[k]]
            for _ in range(max(0, int(max_shorten))):
                if not over:
                    break
                cands = call_shorten(translator, [items[k] for k in over], [outs[k] for k in over],
                                     source_lang, pairs, bctx)
                still: list[int] = []
                for k, cand in zip(over, cands):
                    if _acceptable(cand, outs[k], batch[k], ctxs[k], other, source_lang):
                        outs[k] = cand
                        flags[k] = _mismatch(batch[k], cand, ctxs[k], other, source_lang)
                    if len(outs[k]) > budgets[k]:
                        still.append(k)
                over = still
        batch_results: list[dict[str, Any]] = []
        for k, s in enumerate(batch):
            sid = int(s["id"])
            vi_now[sid] = outs[k]
            res: dict[str, Any] = {"id": sid, "vi": outs[k], "vi_max_chars": budgets[k]}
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


def translate_one(translator: Any, segment: Mapping[str, Any], neighbors: Sequence[Mapping[str, Any]],
                  source_lang: str, address: AddressCtx | None, hint: str | None = None,
                  max_chars: int | None = None, glossary: Sequence[Any] | None = None, *,
                  names: Mapping[str, str] | None = None, max_cps: float = DEFAULT_MAX_CPS,
                  strict: bool = False) -> str:
    """Dịch một câu (lệnh retranslate, nút "Dịch giúp tôi"): neighbors là tối đa 2 câu trước và 2 câu sau kèm
    vi hiện có; max_chars mặc định là vi_max_chars của câu; address là ngữ cảnh xưng hô theo ma trận hiện tại.
    strict=True nhắc rõ từ gọi và từ tự xưng (dịch lại khi hậu kiểm lệch)."""
    budget = int(max_chars) if max_chars else segment_budget(segment, max_cps)
    item = make_item(segment, budget, address, capabilities_of(translator).uses_address)
    before, after = _split_neighbors(segment, neighbors)
    ctx = TranslateContext(before=before, after=after, names=dict(names or {}), hint=hint or None,
                           strict_address=strict)
    out = call_translate(translator, [item], source_lang, glossary_pairs(glossary), ctx)[0]
    if not out:
        raise _empty_error(item.id)
    return out


def shorten_one(translator: Any, segment: Mapping[str, Any], neighbors: Sequence[Mapping[str, Any]],
                address: AddressCtx | None, max_chars: int, glossary: Sequence[Any] | None = None, *,
                names: Mapping[str, str] | None = None, source_lang: str | None = None,
                other_terms: set[str] | None = None, attempts: int = MAX_SHORTEN_ATTEMPTS) -> str:
    """Viết lại lời Việt ngắn hơn (lệnh shorten, nút "Rút gọn giúp tôi"), tối đa 2 lần, giữ bản ngắn nhất;
    không bao giờ dài hơn bản cũ. Truyền source_lang và other_terms thì bỏ bản rút gọn làm lệch xưng hô."""
    current = str(segment.get("vi") or "")
    if not current:
        raise StageError("STAGE_FAILED", f"câu seg_{int(segment['id']):05d} chưa có lời Việt để rút gọn",
                         {"adapter_code": "NO_VI", "segment_id": f"seg_{int(segment['id']):05d}"})
    caps = capabilities_of(translator)
    if not is_suggester(translator) and not caps.respects_max_chars:
        raise StageError("STAGE_FAILED", f"adapter {getattr(translator, 'name', '?')} không rút gọn được",
                         {"adapter_code": "SHORTEN_UNSUPPORTED"})
    item = make_item(segment, int(max_chars), address, caps.uses_address)
    before, after = _split_neighbors(segment, neighbors)
    ctx = TranslateContext(before=before, after=after, names=dict(names or {}))
    best = current
    for _ in range(max(1, int(attempts))):
        out = call_shorten(translator, [item], [best], source_lang or "", glossary_pairs(glossary), ctx)[0]
        if _acceptable(out, best, segment, address, other_terms, source_lang):
            best = out
        if len(best) <= max_chars:
            break
    return best


__all__ = [
    "DEFAULT_BATCH_SIZE", "DEFAULT_CONTEXT", "DEFAULT_MAX_CPS", "MAX_SHORTEN_ATTEMPTS", "RETRANSLATE_CONTEXT",
    "call_shorten", "call_translate", "segment_budget", "shorten_one", "translate_one", "translate_segments",
    "vi_max_chars",
]
