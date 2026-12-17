"""Đổi xưng hô trong câu đã sửa tay khi approve ma trận (dubcore.translate.readdress, docs/adr/1033)."""

from __future__ import annotations

from typing import Any

from dubcore.translate.address import other_terms_for
from dubcore.translate.readdress import kept_ratio, readdress, swap_terms

OTHER = other_terms_for(None)
SRC = "你回来这么早，我给你做饭吧。"


def ctx(term: str | None, self_term: str | None = "tôi") -> dict[str, Any]:
    return {"speaker": "SPK_0", "addressee": "SPK_1", "term": term, "self_term": self_term}


class FakeLLM:
    def __init__(self, answer: str) -> None:
        self.answer = answer
        self.prompts: list[str] = []

    def generate(self, prompt: str, max_new_tokens: int = 512) -> str:
        self.prompts.append(prompt)
        return self.answer


def test_swaps_call_term_and_keeps_other_words() -> None:
    vi = "Anh về sớm thế, để tôi nấu cơm cho anh nhé."
    assert readdress(vi, SRC, ctx("cô"), OTHER, "zh") == ("Cô về sớm thế, để tôi nấu cơm cho cô nhé.", True)


def test_swaps_self_term_too() -> None:
    vi = "Anh về sớm thế, để tôi nấu cơm cho anh nhé."
    out, ok = readdress(vi, SRC, ctx("cô", "cháu"), OTHER, "zh")
    assert ok and out == "Cô về sớm thế, để cháu nấu cơm cho cô nhé."


def test_third_person_left_alone() -> None:
    out, ok = readdress("Anh ấy đi rồi, anh đừng lo.", "他走了，你别担心。", ctx("cô"), OTHER, "zh")
    assert ok and out == "Anh ấy đi rồi, cô đừng lo."


def test_line_already_matching_is_unchanged() -> None:
    assert readdress("Cô về rồi à?", "你回来了？", ctx("cô"), OTHER, "zh") == ("Cô về rồi à?", True)


def test_ambiguous_roles_without_llm_keep_line_and_flag() -> None:
    vi = "Anh xin lỗi em."
    assert swap_terms(vi, "我对不起你。", ctx("cô"), OTHER, "zh") is None
    assert readdress(vi, "我对不起你。", ctx("cô"), OTHER, "zh") == (vi, False)


def test_llm_rewrite_accepted_when_only_address_changes() -> None:
    llm = FakeLLM("Tôi xin lỗi cô.")
    out, ok = readdress("Anh xin lỗi em.", "我对不起你。", ctx("cô"), OTHER, "zh", generator=llm,
                        names={"SPK_0": "Minh", "SPK_1": "Lan"})
    assert (out, ok) == ("Tôi xin lỗi cô.", True)
    assert "Minh" in llm.prompts[0] and "Lan" in llm.prompts[0] and '"cô"' in llm.prompts[0]


def test_llm_rewrite_rejected_when_it_changes_other_words() -> None:
    llm = FakeLLM("Tôi thật lòng mong cô tha thứ cho mọi chuyện.")
    assert readdress("Anh xin lỗi em.", "我对不起你。", ctx("cô"), OTHER, "zh", generator=llm) == (
        "Anh xin lỗi em.", False)


def test_kept_ratio_ignores_address_terms() -> None:
    assert kept_ratio("Anh xin lỗi em.", "Tôi xin lỗi cô.", {"anh", "em", "tôi", "cô"}) == 1.0
