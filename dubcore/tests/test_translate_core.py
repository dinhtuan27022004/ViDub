"""Hàm dịch chung (dubcore.translate.core): vi_max_chars, translate_segments (lô, ngữ cảnh, dịch lại khi lệch
xưng hô, rút gọn tối đa 2 lần theo âm tiết, dịch lại đầy đủ hơn một lần khi quá ngắn), translate_one,
shorten_one, với adapter dịch giả viết bằng tay."""

from __future__ import annotations

from typing import Any, Callable, Sequence

import pytest

from dubcore.core.interfaces import AddressSuggestion, Stage, StageError, TranslateCapabilities, TranslateItem
from dubcore.translate.address import other_terms_for
from dubcore.translate.api import AddressCtx, TranslateContext
from dubcore.translate.budget import count_syllables
from dubcore.translate.core import (
    FULLER_NOTE,
    SHORTER_NOTE,
    shorten_one,
    translate_one,
    translate_segments,
    vi_max_chars,
)

OTHER = other_terms_for(None)


class Scripted:
    """Adapter dịch giả có ngữ cảnh: fn(item, số lần gọi, context) -> lời Việt; ghi lại mọi lời gọi."""

    name = "scripted"
    stage = Stage.TRANSLATE

    def __init__(
        self,
        fn: Callable[[TranslateItem, int, Any], str],
        *,
        uses_address: bool = True,
        respects_max_chars: bool = True,
    ) -> None:
        self.capabilities = TranslateCapabilities(
            languages=frozenset({"en", "zh"}),
            uses_context=True,
            uses_address=uses_address,
            respects_max_chars=respects_max_chars,
        )
        self.fn = fn
        self.calls: list[dict[str, Any]] = []

    def load(self) -> None: ...
    def unload(self) -> None: ...

    def translate(
        self,
        items: Sequence[TranslateItem],
        src_lang: str,
        glossary: Sequence[tuple[str, str]],
        progress: Any,
        *,
        context: TranslateContext | None = None,
    ) -> list[str]:
        self.calls.append(
            {
                "kind": "translate",
                "items": list(items),
                "context": context,
                "glossary": glossary,
                "src_lang": src_lang,
            }
        )
        n = len([c for c in self.calls if c["kind"] == "translate"])
        return [self.fn(it, n, context) for it in items]


class ScriptedSuggester(Scripted):
    """Như Scripted nhưng cài AddressSuggester: shorten(it, vi, lần gọi) -> lời mới."""

    def __init__(
        self,
        fn: Callable[[TranslateItem, int, Any], str],
        shorten_fn: Callable[[TranslateItem, str, int], str],
        **kw: Any,
    ) -> None:
        super().__init__(fn, **kw)
        self.shorten_fn = shorten_fn

    def shorten(
        self,
        items: Sequence[TranslateItem],
        current_vi: Sequence[str],
        progress: Any,
        *,
        context: TranslateContext | None = None,
    ) -> list[str]:
        self.calls.append(
            {"kind": "shorten", "items": list(items), "current": list(current_vi), "context": context}
        )
        n = len([c for c in self.calls if c["kind"] == "shorten"])
        return [self.shorten_fn(it, vi, n) for it, vi in zip(items, current_vi)]

    def suggest_address(
        self, items: Any, speakers: Any, src_lang: str, progress: Any, *, context: Any = None
    ) -> AddressSuggestion:
        return AddressSuggestion(addressee={}, relation={}, terms={}, self_terms={})


class Plain:
    """Adapter kiểu nllb200: không ngữ cảnh, không xưng hô, không theo vi_max_chars; translate KHÔNG nhận
    context=."""

    name = "plain"
    stage = Stage.TRANSLATE

    def __init__(self, fn: Callable[[TranslateItem], str]) -> None:
        self.capabilities = TranslateCapabilities(languages=frozenset({"en", "zh"}))
        self.fn = fn
        self.items: list[TranslateItem] = []

    def load(self) -> None: ...
    def unload(self) -> None: ...

    def translate(
        self,
        items: Sequence[TranslateItem],
        src_lang: str,
        glossary: Sequence[tuple[str, str]],
        progress: Any,
    ) -> list[str]:
        self.items.extend(items)
        return [self.fn(it) for it in items]


def make_segments(
    n: int, speakers: Sequence[str] = ("SPK_0", "SPK_1"), text: str = "Where have you been all night long?",
    dur: float = 2.68,
) -> list[dict[str, Any]]:
    out = []
    for i in range(n):
        start = round(10.0 + 3.0 * i, 2)
        out.append(
            {
                "id": i + 1,
                "start": start,
                "end": round(start + dur, 2),
                "speaker": speakers[i % len(speakers)],
                "text": f"{text} #{i + 1}",
                "vi": None,
            }
        )
    return out


def address_for(segments: Sequence[dict[str, Any]], term: str = "anh") -> dict[int, AddressCtx]:
    return {
        s["id"]: AddressCtx(
            speaker=s["speaker"],
            addressee="SPK_1" if s["speaker"] == "SPK_0" else "SPK_0",
            term=term,
            self_term="tôi",
        )
        for s in segments
    }


@pytest.mark.parametrize(
    ("start", "end", "cps", "expected"),
    [
        (83.42, 86.10, 17, 46),
        (86.40, 88.95, 17, 43),
        (0.0, 1.0, 17, 17),
        (0.0, 0.01, 17, 1),
        (0.0, 2.0, 12.5, 25),
        (0.0, 0.5, 17, 8),  # round của Python (làm tròn về số chẵn) như backend: 8,5 -> 8
    ],
)
def test_vi_max_chars(start: float, end: float, cps: float, expected: int) -> None:
    assert vi_max_chars(start, end, cps) == expected


def test_batches_order_progress_and_on_batch() -> None:
    segs = make_segments(20, dur=0.95)  # gốc nói rất nhanh: 0,95 / 0,24 × 1,3 = 5 âm tiết, tối thiểu 4
    tr = Scripted(lambda it, n, c: f"Anh ở đâu {it.id}?")  # "Anh ở đâu mười một?" 5 âm tiết
    batches: list[list[dict[str, Any]]] = []
    events: list[tuple[float, str | None]] = []
    out = translate_segments(
        tr,
        segs,
        "en",
        address_for(segs),
        batch_size=8,
        min_fill=0.7,
        on_batch=batches.append,
        progress=lambda f, m=None: events.append((f, m)),
    )
    assert [len(c["items"]) for c in tr.calls] == [8, 8, 4]
    assert [len(b) for b in batches] == [8, 8, 4]
    assert [r["id"] for r in out] == list(range(1, 21))
    assert out[0] == {"id": 1, "vi": "Anh ở đâu 1?", "vi_max_chars": 16, "vi_max_syllables": 5,
                      "vi_min_syllables": 4, "too_long": False, "too_short": False}
    assert events[0] == (0.0, "Đã dịch 0/20 câu") and events[-1] == (1.0, "Đã dịch 20/20 câu")
    assert (0.4, "Đã dịch 8/20 câu") in events


def test_items_carry_address_and_budget() -> None:
    segs = make_segments(2)
    tr = Scripted(lambda it, n, c: "Anh ơi.")
    translate_segments(tr, segs, "en", address_for(segs), max_cps=10, min_fill=0.7)
    it = tr.calls[0]["items"][0]
    assert (it.id, it.max_chars, it.speaker, it.addressee, it.address_term, it.self_term) == (
        1,
        27,
        "SPK_0",
        "SPK_1",
        "anh",
        "tôi",
    )
    # 2,68 giây: floor(2,68 / 0,24) = 11 âm tiết tối đa, ceil(0,7 × 11) = 8 tối thiểu
    assert (it.min_syllables, it.max_syllables) == (8, 11)
    tr2 = Scripted(lambda it, n, c: "Anh ơi.")
    translate_segments(tr2, segs, "en", address_for(segs), sec_per_syllable=0.27, min_fill=0.5)
    it2 = tr2.calls[0]["items"][0]
    assert (it2.min_syllables, it2.max_syllables) == (5, 9)  # floor(9,93) = 9; ceil(4,5) = 5


def test_context_lines_before_after_and_keep_ids() -> None:
    segs = make_segments(12)
    segs[0]["vi"] = "Câu một đã sửa tay."
    tr = Scripted(lambda it, n, c: f"Anh {it.id}.")
    translate_segments(
        tr,
        segs,
        "en",
        address_for(segs),
        batch_size=4,
        context=3,
        keep_ids={1},
        names={"SPK_0": "Lão Trương", "SPK_1": "Nhân vật 2"},
        max_expand=0,  # chỉ xem ngữ cảnh của lượt dịch chính
    )
    first, second = tr.calls[0], tr.calls[1]
    assert [it.id for it in first["items"]] == [2, 3, 4, 5]
    ctx0: TranslateContext = first["context"]
    assert [ln["id"] for ln in ctx0.before] == [1] and ctx0.before[0]["vi"] == "Câu một đã sửa tay."
    assert [ln["id"] for ln in ctx0.after] == [6, 7, 8] and all(ln["vi"] is None for ln in ctx0.after)
    assert ctx0.names == {"SPK_0": "Lão Trương", "SPK_1": "Nhân vật 2"}
    ctx1: TranslateContext = second["context"]
    assert [(ln["id"], ln["vi"]) for ln in ctx1.before] == [(3, "Anh 3."), (4, "Anh 4."), (5, "Anh 5.")]
    assert all(1 not in [it.id for it in c["items"]] for c in tr.calls)


def test_plain_adapter_gets_skeleton_call_without_address() -> None:
    segs = make_segments(3)
    tr = Plain(lambda it: "Cậu ở đâu?")
    out = translate_segments(
        tr, segs, "en", address_for(segs), glossary=[{"src": "老张", "vi": "Lão Trương"}], other_terms=OTHER
    )
    assert all(it.address_term is None and it.self_term is None for it in tr.items)
    assert len(tr.items) == 3  # không dịch lại khi lệch
    assert all(r["address_mismatch"] is True for r in out)  # hậu kiểm vẫn gắn cờ


def test_glossary_passed_as_pairs() -> None:
    segs = make_segments(1)
    tr = Scripted(lambda it, n, c: "Anh ơi.")
    translate_segments(
        tr, segs, "en", {}, glossary=[{"src": "老张", "vi": "Lão Trương"}, {"src": "", "vi": "x"}]
    )
    assert tr.calls[0]["glossary"] == [("老张", "Lão Trương")]


def test_address_retry_with_strict_reminder_fixes_line() -> None:
    segs = make_segments(3)

    def fn(it: TranslateItem, n: int, ctx: Any) -> str:
        if ctx.strict_address:
            return f"Anh đi đâu {it.id}?"
        return f"Cậu đi đâu {it.id}?" if it.id == 2 else f"Anh đi {it.id}."

    tr = Scripted(fn)
    out = translate_segments(tr, segs, "en", address_for(segs), max_expand=0, min_fill=0.7,
                             other_terms=OTHER)
    assert [c["context"].strict_address for c in tr.calls] == [False, True]
    assert [it.id for it in tr.calls[1]["items"]] == [2]
    assert out[1] == {"id": 2, "vi": "Anh đi đâu 2?", "vi_max_chars": 46, "vi_max_syllables": 11,
                      "vi_min_syllables": 8, "too_long": False, "too_short": True}


def test_address_retry_still_wrong_flags_and_keeps_first() -> None:
    segs = make_segments(2)
    tr = Scripted(lambda it, n, c: "Mày đi đâu?" if c.strict_address else "Cậu đi đâu?")
    out = translate_segments(tr, segs, "en", address_for(segs), other_terms=OTHER)
    assert all(r["vi"] == "Cậu đi đâu?" and r["address_mismatch"] is True for r in out)


def test_no_address_ctx_never_flags() -> None:
    segs = make_segments(2)
    tr = Scripted(lambda it, n, c: "Mày đi đâu?")
    out = translate_segments(tr, segs, "en", {}, max_expand=0)
    assert all("address_mismatch" not in r for r in out) and len(tr.calls) == 1


LONG_VI = "Anh ơi, anh đang đi đâu vậy hả anh?"  # 9 âm tiết


def test_shorten_up_to_two_attempts_keeps_fewest_syllables() -> None:
    segs = make_segments(2, dur=0.8)  # floor(0,8 / 0,24 × 1,3) = 4 âm tiết tối đa, 3 tối thiểu

    def shorten_fn(it: TranslateItem, vi: str, n: int) -> str:
        return {1: "Anh đi đâu vậy hả anh?", 2: "Anh đi đâu vậy hả?"}[n] if it.id == 1 else "Anh đi đâu?"

    tr = ScriptedSuggester(lambda it, n, c: LONG_VI, shorten_fn)
    out = translate_segments(tr, segs, "en", address_for(segs), min_fill=0.7)
    shorten_calls = [c for c in tr.calls if c["kind"] == "shorten"]
    assert [[it.id for it in c["items"]] for c in shorten_calls] == [[1, 2], [1]]
    assert shorten_calls[1]["current"] == ["Anh đi đâu vậy hả anh?"]  # lần 2 rút từ bản ít âm tiết nhất
    assert out[0]["vi"] == "Anh đi đâu vậy hả?" and count_syllables(out[0]["vi"]) == 5
    assert out[0]["too_long"] is True and out[0]["vi_max_syllables"] == 4
    assert out[1]["vi"] == "Anh đi đâu?" and out[1]["too_long"] is False and out[1]["too_short"] is False


def test_shorten_counts_syllables_not_characters() -> None:
    """Bản "ngắn hơn" về ký tự nhưng cùng số âm tiết không được nhận; số đọc thành chữ ("19" là 2 âm tiết)."""
    segs = make_segments(1, dur=0.8)  # tối đa 4 âm tiết
    tr = ScriptedSuggester(lambda it, n, c: "Có 19 người ở đó.",   # 6 âm tiết
                           lambda it, vi, n: "Có 19 người." if n == 1 else "Mười chín người.")
    out = translate_segments(tr, segs, "en", {}, max_expand=0, min_fill=0.7)
    assert out[0]["vi"] == "Có 19 người." and count_syllables(out[0]["vi"]) == 4
    item = [c for c in tr.calls if c["kind"] == "shorten"][0]["items"][0]
    assert (item.min_syllables, item.max_syllables) == (3, 4)


def test_shorten_candidate_breaking_address_is_rejected() -> None:
    segs = make_segments(1, dur=1.0)
    tr = ScriptedSuggester(lambda it, n, c: LONG_VI, lambda it, vi, n: "Cậu đi đâu?")  # gọi sai "cậu"
    out = translate_segments(tr, segs, "en", address_for(segs), other_terms=OTHER)
    assert out[0]["vi"] == LONG_VI and "address_mismatch" not in out[0] and out[0]["too_long"] is True


def test_shorten_via_translate_when_not_suggester() -> None:
    segs = make_segments(1, dur=0.8)
    tr = Scripted(lambda it, n, c: "Anh đi đâu?" if SHORTER_NOTE in c.notes else LONG_VI)
    out = translate_segments(tr, segs, "en", address_for(segs), min_fill=0.7)
    assert out[0]["vi"] == "Anh đi đâu?" and len(tr.calls) == 2


def test_no_length_fixing_when_adapter_ignores_budget() -> None:
    segs = make_segments(2, dur=1.0)
    tr = ScriptedSuggester(
        lambda it, n, c: LONG_VI if it.id == 1 else "Ừ.",
        lambda it, vi, n: "Anh?",
        respects_max_chars=False,
    )
    out = translate_segments(tr, segs, "en", {})
    assert [c["kind"] for c in tr.calls] == ["translate"]
    assert out[0]["too_long"] is True and out[1]["too_short"] is True


# ---- câu quá ngắn: dịch lại đầy đủ hơn một lần ----


def test_too_short_line_is_retranslated_fuller_once() -> None:
    segs = make_segments(3)  # 2,68 giây: 8–11 âm tiết

    def fn(it: TranslateItem, n: int, ctx: Any) -> str:
        if FULLER_NOTE in ctx.notes:
            return "Cả đêm qua anh đã đi đâu vậy hả?"  # 9 âm tiết
        return "Anh đi đâu?" if it.id == 2 else "Cả đêm nay anh đã đi đâu thế?"  # 3 và 8 âm tiết

    tr = Scripted(fn)
    out = translate_segments(tr, segs, "en", address_for(segs), min_fill=0.7, max_expand=1)
    assert len(tr.calls) == 2
    retry = tr.calls[1]
    assert [it.id for it in retry["items"]] == [2]
    assert FULLER_NOTE in retry["context"].notes
    assert "[2] bản trước 3 âm tiết (cần khoảng 11, tối đa 11): Anh đi đâu?" in retry["context"].notes
    assert out[1]["vi"] == "Cả đêm qua anh đã đi đâu vậy hả?" and out[1]["too_short"] is False
    assert out[0]["too_short"] is False and out[2]["too_short"] is False


def test_too_short_still_short_is_kept_and_flagged() -> None:
    segs = make_segments(2)
    tr = Scripted(lambda it, n, c: "Ừ." if FULLER_NOTE not in c.notes else "Ừ, được.")
    out = translate_segments(tr, segs, "en", {}, min_fill=0.7, max_expand=1)
    assert len(tr.calls) == 2  # chỉ một lần dịch lại
    assert [r["vi"] for r in out] == ["Ừ, được.", "Ừ, được."]  # nhiều âm tiết hơn thì nhận, vẫn gắn cờ
    assert all(r["too_short"] is True and r["too_long"] is False for r in out)
    same = Scripted(lambda it, n, c: "Ừ.")
    out2 = translate_segments(same, segs, "en", {}, min_fill=0.7, max_expand=1)
    assert len(same.calls) == 2 and [r["vi"] for r in out2] == ["Ừ.", "Ừ."]
    assert all(r["too_short"] is True for r in out2)


def test_fuller_candidate_over_max_or_breaking_address_is_rejected() -> None:
    segs = make_segments(2, dur=1.5)  # 6 âm tiết tối đa, 5 tối thiểu

    def fn(it: TranslateItem, n: int, ctx: Any) -> str:
        if FULLER_NOTE not in ctx.notes:
            return "Anh đi à?"
        return "Anh ơi, anh đang đi đâu vậy hả anh?" if it.id == 1 else "Cậu đi đâu đấy hả?"

    out = translate_segments(Scripted(fn), segs, "en", address_for(segs), other_terms=OTHER)
    assert out[0]["vi"] == "Anh đi à?" and out[0]["too_short"] is True  # bản mới 9 > 6 âm tiết: bỏ
    assert out[1]["vi"] == "Anh đi à?" and "address_mismatch" not in out[1]  # bản mới gọi sai "cậu": bỏ


def test_fuller_retry_can_follow_shortening() -> None:
    """Rút gọn quá tay xuống dưới tối thiểu thì vẫn được dịch lại đầy đủ hơn một lần."""
    segs = make_segments(1, dur=1.5)  # 5–6 âm tiết
    tr = ScriptedSuggester(
        lambda it, n, c: "Anh đi đâu vậy hả?" if FULLER_NOTE in c.notes else LONG_VI,
        lambda it, vi, n: "Anh đi?",
    )
    out = translate_segments(tr, segs, "en", address_for(segs), min_fill=0.7, max_expand=1)
    assert [c["kind"] for c in tr.calls] == ["translate", "shorten", "translate"]
    assert out[0]["vi"] == "Anh đi đâu vậy hả?" and not out[0]["too_long"] and not out[0]["too_short"]


def test_empty_answer_is_asked_again_then_fails() -> None:
    segs = make_segments(2, dur=0.5)  # 2 âm tiết tối đa
    tr = Scripted(lambda it, n, c: "" if (it.id == 1 and n == 1) else "Anh ơi.")
    out = translate_segments(tr, segs, "en", address_for(segs))
    assert out[0]["vi"] == "Anh ơi." and [len(c["items"]) for c in tr.calls] == [2, 1]
    tr2 = Scripted(lambda it, n, c: "  " if it.id == 2 else "Anh ơi.")
    with pytest.raises(StageError) as ei:
        translate_segments(tr2, segs, "en", address_for(segs))
    assert ei.value.code == "STAGE_FAILED" and ei.value.details["adapter_code"] == "EMPTY_TRANSLATION"
    assert ei.value.details["segment_id"] == "seg_00002"


def test_wrong_count_raises() -> None:
    class Broken(Scripted):
        def translate(
            self, items: Any, src_lang: str, glossary: Any, progress: Any, *, context: Any = None
        ) -> Any:
            return ["một câu"]

    with pytest.raises(StageError) as ei:
        translate_segments(Broken(lambda *a: ""), make_segments(3), "en", {})
    assert ei.value.details["adapter_code"] == "TRANSLATION_COUNT_MISMATCH"


def test_address_lookup_accepts_api_ids() -> None:
    segs = make_segments(1)
    tr = Scripted(lambda it, n, c: "Anh ơi.")
    translate_segments(
        tr,
        segs,
        "en",
        {"seg_00001": AddressCtx(speaker="SPK_0", addressee="SPK_1", term="anh", self_term="tôi")},
    )
    assert tr.calls[0]["items"][0].address_term == "anh"


def test_cleans_answers() -> None:
    segs = make_segments(1)
    tr = Scripted(lambda it, n, c: '  "Anh   ơi."\n')
    assert translate_segments(tr, segs, "en", address_for(segs))[0]["vi"] == "Anh ơi."


# ---- translate_one, shorten_one ----


def test_translate_one_context_hint_strict_budget() -> None:
    segs = make_segments(7)
    for s in segs:
        s["vi"] = f"Lời {s['id']}."
    seg = segs[3]
    tr = Scripted(lambda it, n, c: " Anh đi đâu? ")
    ctx = AddressCtx(speaker="SPK_1", addressee="SPK_0", term="anh", self_term="em")
    out = translate_one(tr, seg, segs, "en", ctx, hint="giọng nhẹ nhàng", names={"SPK_0": "A"}, strict=True)
    call = tr.calls[0]
    assert out == "Anh đi đâu?"
    assert [ln["id"] for ln in call["context"].before] == [2, 3] and [
        ln["id"] for ln in call["context"].after
    ] == [5, 6]
    assert call["context"].before[0]["vi"] == "Lời 2." and call["context"].hint == "giọng nhẹ nhàng"
    assert call["context"].strict_address is True and call["context"].names == {"SPK_0": "A"}
    item = call["items"][0]
    assert item.max_chars == 46 and item.address_term == "anh" and item.self_term == "em"
    assert translate_one(tr, {**seg, "vi_max_chars": 30}, [], "en", None).strip()
    assert tr.calls[-1]["items"][0].max_chars == 30


def test_translate_one_empty_raises() -> None:
    seg = make_segments(1)[0]
    with pytest.raises(StageError):
        translate_one(Scripted(lambda *a: ""), seg, [], "en", None)


def test_shorten_one_never_longer_and_stops_when_fits() -> None:
    seg = {**make_segments(1, dur=1.0)[0], "vi": LONG_VI}
    ctx = AddressCtx(speaker="SPK_0", addressee="SPK_1", term="anh", self_term="tôi")
    tr = ScriptedSuggester(lambda *a: "", lambda it, vi, n: "Anh đi đâu?")
    assert shorten_one(tr, seg, [], ctx, 4, min_syllables=3) == "Anh đi đâu?"
    calls = [c for c in tr.calls if c["kind"] == "shorten"]
    first = calls[0]["items"][0]
    assert len(calls) == 1 and (first.min_syllables, first.max_syllables) == (3, 4)
    longer = ScriptedSuggester(lambda *a: "", lambda it, vi, n: vi + " Nói mau lên đi nào!")
    assert shorten_one(longer, seg, [], ctx, 4) == seg["vi"]
    assert len([c for c in longer.calls if c["kind"] == "shorten"]) == 2


def test_shorten_one_rejects_address_break_when_checked() -> None:
    seg = {**make_segments(1, dur=1.0)[0], "vi": LONG_VI}
    ctx = AddressCtx(speaker="SPK_0", addressee="SPK_1", term="anh", self_term="tôi")
    tr = ScriptedSuggester(lambda *a: "", lambda it, vi, n: "Cậu đi đâu?")
    assert shorten_one(tr, seg, [], ctx, 4, source_lang="en", other_terms=OTHER) == seg["vi"]
    assert shorten_one(tr, seg, [], ctx, 4) == "Cậu đi đâu?"  # không kiểm thì nhận


def test_shorten_one_errors() -> None:
    seg = make_segments(1)[0]
    with pytest.raises(StageError) as ei:
        shorten_one(ScriptedSuggester(lambda *a: "", lambda *a: ""), seg, [], None, 10)
    assert ei.value.details["adapter_code"] == "NO_VI"
    with pytest.raises(StageError) as ei:
        shorten_one(Plain(lambda it: ""), {**seg, "vi": "dài quá đi mất thôi"}, [], None, 5)
    assert ei.value.details["adapter_code"] == "SHORTEN_UNSUPPORTED"


def test_default_expands_twice_and_names_target() -> None:
    """Mặc định (docs/adr/1008): min_fill 0,85, câu quá ngắn được dịch lại đầy đủ hơn tối đa hai lần, lời nhắc
    nêu số âm tiết nhắm tới; item mang số âm tiết mục tiêu."""
    segs = make_segments(1)  # 2,68 giây: tối thiểu 10, tối đa 11, nhắm 11

    def fn(it: TranslateItem, n: int, ctx: Any) -> str:
        if FULLER_NOTE not in ctx.notes:
            return "Anh đi đâu?"                          # 3 âm tiết
        if n == 2:
            return "Cả đêm qua anh đi đâu thế?"           # 7 âm tiết: dài hơn nhưng vẫn ngắn
        return "Cả đêm qua anh đã đi đâu vậy hả anh?"     # 10 âm tiết

    tr = Scripted(fn)
    out = translate_segments(tr, segs, "en", address_for(segs))
    assert len(tr.calls) == 3
    first = tr.calls[0]["items"][0]
    assert (first.min_syllables, first.max_syllables, first.target_syllables) == (10, 11, 11)
    assert out[0]["vi"] == "Cả đêm qua anh đã đi đâu vậy hả anh?" and out[0]["too_short"] is False
