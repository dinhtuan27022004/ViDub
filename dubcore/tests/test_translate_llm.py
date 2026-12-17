"""ChatTranslator (dubcore.translate.llm): translate/shorten/suggest_address/generate trên một hàm chat() giả,
hỏi lại khi thiếu câu hay JSON sai, dịch riêng câu còn thiếu, cửa sổ trượt suy người nghe."""

from __future__ import annotations

import json
import re
from typing import Any, Callable

import pytest

from dubcore.core.interfaces import (
    AdapterBase,
    AddressSuggester,
    Stage,
    StageError,
    TranslateItem,
    Translator,
)
from dubcore.translate.api import TranslateContext
from dubcore.translate.llm import ChatTranslator, chat_capabilities, sliding

Reply = str | Callable[[list[dict[str, str]]], str]


class FakeLLM(ChatTranslator, AdapterBase):
    name = "fake_chat"
    stage = Stage.TRANSLATE

    def __init__(self, replies: list[Reply], **kw: Any) -> None:
        super().__init__(**kw)
        self.capabilities = chat_capabilities(license="test")
        self.replies = list(replies)
        self.prompts: list[list[dict[str, str]]] = []
        self.budgets: list[int] = []

    def load(self) -> None: ...

    def chat(self, messages: list[dict[str, str]], *, max_new_tokens: int, temperature: float) -> str:
        self.prompts.append(messages)
        self.budgets.append(max_new_tokens)
        reply = self.replies.pop(0)
        return reply(messages) if callable(reply) else reply


def items(n: int, speaker_cycle: tuple[str, ...] = ("SPK_0", "SPK_1")) -> list[TranslateItem]:
    return [
        TranslateItem(
            id=i + 1,
            text=f"line {i + 1}",
            max_chars=40,
            speaker=speaker_cycle[i % len(speaker_cycle)],
            addressee=None,
        )
        for i in range(n)
    ]


def keys_in_prompt(messages: list[dict[str, str]]) -> list[int]:
    return [int(x) for x in re.findall(r"\[(\d+)\] Người nói", messages[-1]["content"])]


def echo_json(messages: list[dict[str, str]]) -> str:
    return json.dumps({str(k): f"Câu {k}." for k in keys_in_prompt(messages)}, ensure_ascii=False)


def test_protocols_and_capabilities() -> None:
    llm = FakeLLM([])
    assert isinstance(llm, Translator) and isinstance(llm, AddressSuggester)
    caps = llm.capabilities
    assert (
        caps.uses_context and caps.uses_address and caps.respects_max_chars and caps.languages == {"en", "zh"}
    )


def test_sliding_windows() -> None:
    assert sliding(list(range(10)), 8, 2) == [list(range(8)), [6, 7, 8, 9]]
    assert sliding(list(range(5)), 8, 2) == [list(range(5))]
    assert sliding([], 8, 2) == []
    assert sliding(list(range(7)), 3, 5) == [[0, 1, 2], [1, 2, 3], [2, 3, 4], [3, 4, 5], [4, 5, 6]]


def test_translate_in_chunks_with_previous_chunk_as_context() -> None:
    llm = FakeLLM([echo_json, echo_json, echo_json], batch_lines=2, context_lines=1)
    out = llm.translate(items(5), "en", [], lambda f, m=None: None, context=TranslateContext())
    assert out == [f"Câu {i}." for i in range(1, 6)]
    assert [keys_in_prompt(p) for p in llm.prompts] == [[1, 2], [3, 4], [5]]
    second = llm.prompts[1][-1]["content"]
    assert "Ngữ cảnh trước (không dịch):\n- SPK_1: line 2 → Câu 2." in second
    assert "Ngữ cảnh sau (không dịch):\n- SPK_0: line 5" in second
    assert llm.budgets[0] == 64 + 64 * 2


def test_missing_lines_are_asked_again_then_one_by_one() -> None:
    llm = FakeLLM(
        [
            '{"1": "Một.", "3": "Ba."}',  # thiếu 2 và 4
            '```json\n{"2": "Hai."}\n```',  # hỏi lại: vẫn thiếu 4
            "Bốn.",  # dịch riêng câu 4, trả lời trần
        ]
    )
    out = llm.translate(items(4), "zh", [], lambda f, m=None: None)
    assert out == ["Một.", "Hai.", "Ba.", "Bốn."]
    assert keys_in_prompt(llm.prompts[1]) == [2, 4] and "trả đủ mọi khoá" in llm.prompts[1][-1]["content"]
    assert keys_in_prompt(llm.prompts[2]) == [4]


def test_han_residue_retried_then_error() -> None:
    llm = FakeLLM(['{"1": "Anh 你 đi."}', "Anh đi."])
    assert llm.translate(items(1), "zh", [], lambda f, m=None: None) == ["Anh đi."]
    bad = FakeLLM(['{"1": "你好"}', "你好", "还是你好"])
    with pytest.raises(StageError) as ei:
        bad.translate(items(1), "zh", [], lambda f, m=None: None)
    assert (
        ei.value.details["adapter_code"] == "TRANSLATION_FAILED"
        and ei.value.details["segment_id"] == "seg_00001"
    )
    assert "không còn chữ Hán" in bad.prompts[-1][-1]["content"]


def test_shorten_keeps_current_when_answer_invalid() -> None:
    llm = FakeLLM(['{"1": "Ngắn.", "2": ""}'])
    out = llm.shorten(
        items(2),
        ["Dài quá một.", "Dài quá hai."],
        lambda f, m=None: None,
        context=TranslateContext(glossary=[("老张", "Lão Trương")]),
    )
    assert out == ["Ngắn.", "Dài quá hai."]
    assert "Lời Việt hiện tại" in llm.prompts[0][-1]["content"]


def test_generate() -> None:
    llm = FakeLLM(["xin chào"])
    assert llm.generate("Nói xin chào", max_new_tokens=16) == "xin chào"
    assert llm.prompts[0] == [{"role": "user", "content": "Nói xin chào"}] and llm.budgets == [16]


def addressee_reply(messages: list[dict[str, str]]) -> str:
    speakers = dict(re.findall(r"^\[(\d+)\] (SPK_\d+)", messages[1]["content"], re.M))
    return json.dumps({i: ("SPK_1" if spk == "SPK_0" else "SPK_0") for i, spk in speakers.items()})


def test_suggest_address_windows_relation_terms() -> None:
    llm = FakeLLM(
        [
            addressee_reply,
            addressee_reply,
            '{"SPK_0": {"age_group": "older", "gender": "male", "role": null},'
            ' "SPK_1": {"age_group": "younger"}}',
            '{"SPK_0->SPK_1": "cháu", "SPK_1->SPK_0": "ông"}',
        ]
    )
    events: list[tuple[float, str | None]] = []
    res = llm.suggest_address(
        items(10),
        ["SPK_0", "SPK_1"],
        "zh",
        lambda f, m=None: events.append((f, m)),
        context=TranslateContext(window=8),
    )
    assert len(llm.prompts) == 4
    assert res.addressee == {i: ("SPK_1" if i % 2 else "SPK_0") for i in range(1, 11)}
    assert res.relation["SPK_0"] == {"age_group": "older", "gender": "male", "role": None}
    assert res.terms == {("SPK_0", "SPK_1"): "cháu", ("SPK_1", "SPK_0"): "ông"}
    assert "SPK_0->SPK_1" in llm.prompts[3][-1]["content"] and "(5 câu)" in llm.prompts[3][-1]["content"]
    assert events[-1] == (1.0, "Gợi ý cách xưng hô")


def test_suggest_address_bad_json_asks_once_then_leaves_gaps() -> None:
    llm = FakeLLM(
        [
            "tôi nghĩ người nghe là SPK_1",  # cửa sổ: sai dạng
            '{"1": "SPK_1", "2": "SPK_0"}',  # hỏi lại: đúng dạng; "2" tự gọi mình nên bị bỏ
            "không biết",
            "vẫn không biết",  # quan hệ: sai hai lần -> rỗng
            "???",
            "???",  # từ gọi: sai hai lần -> rỗng
        ]
    )
    res = llm.suggest_address(items(2, ("SPK_0", "SPK_0")), ["SPK_0", "SPK_1"], "zh", lambda f, m=None: None)
    assert res.addressee == {1: "SPK_1"} and res.relation == {} and res.terms == {}
    retry = llm.prompts[1]
    assert [m["role"] for m in retry] == ["system", "user", "assistant", "user"]
    assert retry[2]["content"] == "tôi nghĩ người nghe là SPK_1" and "JSON" in retry[3]["content"]


def test_prompt_echo_is_rejected_and_retried() -> None:
    llm = FakeLLM(
        [
            '[{"1": "Lão Trương (tự xưng: tôi)"}, {"2": "Tối đa 40 ký tự."}]',
            '{"1": "Anh đến muộn thế.", "2": "Xin lỗi ông."}',
        ]
    )
    out = llm.translate(items(2), "zh", [], lambda f, m=None: None)
    assert out == ["Anh đến muộn thế.", "Xin lỗi ông."] and len(llm.prompts) == 2
