"""Adapter dịch giả "mock" của profile dev (dubcore.adapters.mock.translate): đăng ký, capabilities, kiểm thử
chung cho adapter dịch (số câu, không rỗng, không chữ Hán, giữ thuật ngữ, độ dài), xưng hô, shorten,
suggest_address tất định."""

from __future__ import annotations

import pytest

from dubcore.core import registry
from dubcore.core.interfaces import AdapterError, AddressSuggester, TranslateItem, Translator
from dubcore.translate.address import check_address, other_terms_for
from dubcore.translate.api import AddressCtx, TranslateContext
from dubcore.translate.prompts import has_han


@pytest.fixture
def mock() -> object:
    adapter = registry.create("translate", "mock", {})
    adapter.load()
    return adapter


def item(
    i: int,
    text: str,
    term: str | None = "anh",
    self_term: str | None = "tôi",
    max_chars: int = 46,
    to: str = "SPK_1",
) -> TranslateItem:
    return TranslateItem(
        id=i,
        text=text,
        max_chars=max_chars,
        speaker="SPK_0",
        addressee=to,
        address_term=term,
        self_term=self_term,
    )


def test_registration_and_capabilities() -> None:
    spec = registry.get_spec("translate", "mock")
    assert spec.venv == "core" and spec.cls.name == "mock"
    adapter = registry.create("translate", "mock", {})
    assert isinstance(adapter, Translator) and isinstance(adapter, AddressSuggester)
    caps = adapter.capabilities
    assert caps.uses_context and caps.uses_address and caps.respects_max_chars
    assert caps.languages == {"en", "zh"} and caps.license and not caps.needs_gpu


def test_requires_load_and_language() -> None:
    adapter = registry.create("translate", "mock", {})
    with pytest.raises(AdapterError) as ei:
        adapter.translate([item(1, "hi")], "en", [], lambda f, m=None: None)
    assert ei.value.code == "MODEL_NOT_LOADED"
    adapter.load()
    with pytest.raises(AdapterError) as ei:
        adapter.translate([item(1, "hi")], "ja", [], lambda f, m=None: None)
    assert ei.value.code == "LANGUAGE_NOT_SUPPORTED"


FIXTURE_LINES = [
    "你怎么现在才来？",
    "路上堵车了，对不起。",
    "老张，你别生气了好不好？",
    "我在这儿等了你一个多小时。",
    "Where have you been all night?",
    "I told you not to go there!",
    "The car broke down on the highway.",
    "大家快走吧！",
    "你们先回去。",
    "Everyone, listen to me.",
    "Ừ.",
    "My name is Zhang.",
]


def test_generic_translate_contract(mock: object) -> None:
    items = [item(i + 1, t, max_chars=17 * 3) for i, t in enumerate(FIXTURE_LINES)]
    out = mock.translate(
        items,
        "zh",
        [("老张", "Lão Trương")],
        lambda f, m=None: None,  # type: ignore[attr-defined]
        context=TranslateContext(),
    )
    assert len(out) == len(items)
    assert all(v.strip() for v in out) and not any(has_han(v) for v in out)
    assert "Lão Trương" in out[2]
    fits = sum(len(v) <= it.max_chars * 1.2 for v, it in zip(out, items))
    assert fits >= 0.9 * len(items)
    assert out == mock.translate(items, "zh", [("老张", "Lão Trương")], lambda f, m=None: None)  # type: ignore[attr-defined]


def test_uses_matrix_terms_so_post_check_passes(mock: object) -> None:
    other = other_terms_for(
        {"cells": [{"from": "SPK_0", "to": "SPK_1", "term": "ông"}], "self_terms": {"SPK_0": "cháu"}}
    )
    for i, text in enumerate(FIXTURE_LINES):
        lang = "zh" if has_han(text) else "en"
        it = item(i, text, term="ông", self_term="cháu")
        vi = mock.translate([it], lang, [], lambda f, m=None: None)[0]  # type: ignore[attr-defined]
        ctx = AddressCtx(speaker="SPK_0", addressee="SPK_1", term="ông", self_term="cháu")
        assert check_address(text, vi, ctx, other, lang) is False, (text, vi)
    vi = mock.translate([item(1, "你怎么现在才来？", term="ông")], "zh", [], lambda f, m=None: None)[0]  # type: ignore[attr-defined]
    assert vi.lower().startswith("ông") and vi.endswith("?")


def test_respects_tiny_budget_keeping_term(mock: object) -> None:
    vi = mock.translate(
        [item(1, "Where are you going, my friend?", max_chars=14)],
        "en",
        [],  # type: ignore[attr-defined]
        lambda f, m=None: None,
    )[0]
    assert "anh" in vi.lower() and len(vi) <= 20


def test_shorten(mock: object) -> None:
    it = item(1, "你怎么现在才来？", max_chars=20)
    long_vi = "Anh ơi, tôi đợi anh lâu lắm rồi đó nha, anh biết không?"
    out = mock.shorten(
        [it, item(2, "x", max_chars=80)],
        [long_vi, "Ngắn rồi."],  # type: ignore[attr-defined]
        lambda f, m=None: None,
    )
    assert len(out[0]) <= 20 and len(out[0]) < len(long_vi) and "anh" in out[0].lower()
    assert out[1] == "Ngắn rồi."


def test_suggest_address(mock: object) -> None:
    items = [
        TranslateItem(id=1, text="你好", max_chars=10, speaker="SPK_0"),
        TranslateItem(id=2, text="你好", max_chars=10, speaker="SPK_1"),
        TranslateItem(id=3, text="大家好", max_chars=10, speaker="SPK_1"),
    ]
    ctx = TranslateContext(
        speakers={
            "SPK_0": {"name": "A", "gender": "male", "relation": {"age_group": "older"}},
            "SPK_1": {"name": "B", "gender": "female"},
        }
    )
    res = mock.suggest_address(
        items,
        ["SPK_0", "SPK_1"],
        "zh",
        lambda f, m=None: None,  # type: ignore[attr-defined]
        context=ctx,
    )
    assert res.addressee == {1: "SPK_1", 2: "SPK_0", 3: "all"}
    assert res.relation["SPK_0"] == {"age_group": "older", "gender": "male", "role": None}
    assert res.terms[("SPK_1", "SPK_0")] == "ông" and res.terms[("SPK_1", "all")] == "mọi người"
    assert res.self_terms == {"SPK_0": "tôi", "SPK_1": "tôi"}
