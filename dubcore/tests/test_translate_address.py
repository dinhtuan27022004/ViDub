"""Xưng hô (dubcore.translate.address): khớp từ theo âm tiết, check_address, default_term, luật lùi người
nghe, build_matrix (giữ ô đã sửa, version), suggest_address với adapter mock, LLM giả và luật."""

from __future__ import annotations

import unicodedata
from typing import Any, Sequence

import pytest

from dubcore.core.interfaces import AddressSuggestion, Stage, TranslateCapabilities, TranslateItem
from dubcore.translate import address as A
from dubcore.translate.api import AddressCtx, build_address_ctx, matrix_is_approved

OTHER = A.other_terms_for(None)


def ctx(term: str | None, self_term: str = "tôi", speaker: str = "SPK_0", to: str = "SPK_1") -> AddressCtx:
    return AddressCtx(speaker=speaker, addressee=to, term=term, self_term=self_term)


# ---- khớp từ theo âm tiết ----


@pytest.mark.parametrize(
    ("text", "phrase", "hit"),
    [
        ("Sao giờ anh mới tới?", "anh", True),
        ("Sao giờ Anh mới tới?", "anh", True),
        ("Ánh sáng chói quá", "anh", False),  # dấu khác: "ánh" không phải "anh"
        ("Thanh niên bây giờ", "anh", False),  # chỉ khớp trọn âm tiết
        ("Anh ấy đi rồi", "anh", False),  # ngôi thứ ba
        ("Cô ta không đến", "cô", False),
        ("Ông nọ nói vậy", "ông", False),
        ("Ê, anh kia!", "anh", True),  # "kia" vẫn là gọi người nghe
        ("Chú ý nhé!", "chú", False),  # từ ghép không phải xưng hô
        ("Tôi cô đơn quá", "cô", False),
        ("Một mình tôi chịu", "mình", False),
        ("Lông mày rậm", "mày", False),
        ("Mọi người đi thôi", "mọi người", True),
        ("Các bạn đến rồi", "các bạn", True),
        ("Tao bảo mày rồi", "mày", True),
        ("Mày, tao không sợ", "tao", True),
    ],
)
def test_has_phrase(text: str, phrase: str, hit: bool) -> None:
    assert A.has_phrase(text, phrase) is hit


def test_find_terms_nfc_and_containment() -> None:
    decomposed = unicodedata.normalize("NFD", "Sếp ơi, mọi người chờ ông")
    assert A.find_terms(decomposed, ["sếp", "ông", "mọi người", "người"]) == {"sếp", "ông", "mọi người"}
    # "bạn" nằm gọn trong "các bạn" nên không tính riêng; đứng một mình thì vẫn tính.
    assert A.find_terms("Các bạn đến rồi", ["bạn", "các bạn"]) == {"các bạn"}
    assert A.find_terms("Các bạn đến rồi, bạn ngồi đi", ["bạn", "các bạn"]) == {"các bạn", "bạn"}


@pytest.mark.parametrize(
    ("src", "lang", "expected"),
    [
        ("你怎么现在才来？", "zh", True),
        ("您好", "zh", True),
        ("你们好", "zh", True),
        ("我来了", "zh", False),
        ("Where are you?", "en", True),
        ("Is this yours?", "en", True),
        ("I am here.", "en", False),
        ("Your turn", "auto", True),
        ("你好", "auto", True),
        ("Hello", "auto", False),
    ],
)
def test_has_second_person(src: str, lang: str, expected: bool) -> None:
    assert A.has_second_person(src, lang) is expected


def test_addresses_group() -> None:
    assert A.addresses_group("你们快走") and A.addresses_group("大家好") and A.addresses_group("Hi everyone!")
    assert not A.addresses_group("你好") and not A.addresses_group("Hello you")


# ---- check_address ----


def test_check_address_spec_examples() -> None:
    src = "你怎么现在才来？"
    assert A.check_address(src, "Sao giờ cậu mới tới?", ctx("anh"), OTHER, "zh") is True
    assert A.check_address(src, "Sao giờ anh mới tới?", ctx("anh"), OTHER, "zh") is False


def test_check_address_dropped_term_is_not_a_mismatch() -> None:
    """Người Việt thường lược đại từ: câu gốc có you/你 mà lời Việt nói trống thì không lệch (ADR 1040)."""
    assert A.check_address("你怎么现在才来？", "Sao giờ mới tới?", ctx("anh"), OTHER, "zh") is False
    assert A.check_address("Your Honor", "Thưa quý toà!", ctx("ông"), OTHER, "en") is False
    assert (
        A.check_address("路上堵车了，对不起。", "Đường kẹt xe quá, xin lỗi nhé.", ctx("ông"), OTHER, "zh")
        is False
    )


def test_check_address_wrong_self_term_and_other_pairs() -> None:
    other = A.other_terms_for(
        {
            "cells": [
                {"from": "SPK_0", "to": "SPK_1", "term": "anh"},
                {"from": "SPK_1", "to": "SPK_0", "term": "ông"},
            ],
            "self_terms": {"SPK_0": "tôi", "SPK_1": "cháu"},
        }
    )
    c = ctx("ông", self_term="cháu", speaker="SPK_1", to="SPK_0")
    assert A.check_address("I'm sorry", "Cháu xin lỗi ông.", c, other, "en") is False
    assert A.check_address("I'm sorry", "Tôi xin lỗi ông.", c, other, "en") is True  # tự xưng sai
    assert A.check_address("Sorry, you", "Cháu xin lỗi anh.", c, other, "en") is True  # từ gọi của cặp khác
    assert A.check_address("Sorry", "Cháu xin lỗi.", c, other, "en") is False


@pytest.mark.parametrize(
    "vi",
    [
        "Mày đi đi.",
        "Tao biết rồi.",
        "Sếp nói đúng.",
        "Em hiểu rồi.",
        "Bà ngồi đi.",
        "Chú ngồi đi.",
        "Cô ngồi đi.",
        "Cậu ngồi đi.",
        "Tớ ngồi đây.",
        "Mình về thôi.",
    ],
)
def test_check_address_flags_common_terms_not_in_cell(vi: str) -> None:
    assert A.check_address("Sit down", vi, ctx("anh"), OTHER, "en") is True


def test_check_address_third_person_not_flagged() -> None:
    assert A.check_address("He left", "Ông ấy đi rồi.", ctx("anh"), OTHER, "en") is False
    assert A.check_address("You know he left", "Anh biết ông ấy đi rồi.", ctx("anh"), OTHER, "en") is False


def test_check_address_group_term() -> None:
    c = ctx("mọi người", to="all")
    assert A.check_address("大家好", "Chào mọi người.", c, OTHER, "zh") is False
    assert A.check_address("你们好", "Chào các bạn.", c, OTHER, "zh") is True
    assert A.check_address("你们好", "Chào mọi người.", c, OTHER, "zh") is False


def test_check_address_null_term_cell() -> None:
    assert A.check_address("你好", "Chào.", ctx(None), OTHER, "zh") is False
    assert A.check_address("你好", "Chào anh.", ctx(None), OTHER, "zh") is True


def test_other_terms_for_matrix(load_fixture: Any) -> None:
    m = load_fixture("job_7k2m9qxa")["address_matrix"]
    terms = A.other_terms_for(m)
    assert {"anh", "sếp", "ông", "mọi người", "cậu", "tôi"} <= terms
    assert "con" not in terms  # quá nhập nhằng nên chỉ tính khi ma trận dùng
    assert "con" in A.other_terms_for({"cells": [{"from": "SPK_0", "to": "SPK_1", "term": "con"}]})


# ---- quan hệ, từ gọi mặc định ----


@pytest.mark.parametrize(
    ("rel_from", "rel_to", "to", "term"),
    [
        (
            {"age_group": "younger"},
            {"age_group": "older", "gender": "male"},
            "SPK_0",
            "ông",
        ),  # ví dụ của spec
        ({"age_group": "younger"}, {"age_group": "older", "gender": "female"}, "SPK_0", "bà"),
        ({"age_group": "younger"}, {"age_group": "older"}, "SPK_0", "bác"),
        ({"age_group": "peer"}, {"age_group": "older", "gender": "male"}, "SPK_0", "anh"),
        ({"age_group": "peer"}, {"age_group": "older", "gender": "female"}, "SPK_0", "chị"),
        ({"age_group": None}, {"age_group": "older", "gender": "male"}, "SPK_0", "ông"),
        ({"age_group": "older"}, {"age_group": "younger"}, "SPK_1", "cháu"),
        ({"age_group": "peer"}, {"age_group": "younger"}, "SPK_1", "em"),
        ({"role": None}, {"role": "superior"}, "SPK_2", "sếp"),
        ({"role": "superior"}, {"age_group": "younger", "gender": "male"}, "SPK_1", "cậu"),
        ({"role": "superior"}, {"role": "subordinate", "gender": "female"}, "SPK_1", "cô"),
        ({"role": "superior"}, {"age_group": "older", "gender": "male"}, "SPK_0", "ông"),
        ({}, {}, "SPK_1", "bạn"),
        (None, None, "all", "mọi người"),
    ],
)
def test_default_term(rel_from: Any, rel_to: Any, to: str, term: str) -> None:
    assert A.default_term(rel_from, rel_to, to) == term


def test_clean_term_and_relation() -> None:
    assert A.clean_term(" “Anh” ") == "anh"
    assert A.clean_term("Mọi  Người.") == "mọi người"
    assert A.clean_term("anh2") is None and A.clean_term("") is None and A.clean_term(None) is None
    assert A.clean_term("x" * 21) is None
    rel = A.clean_relation({"age_group": "OLDER", "gender": "unknown", "role": "boss"}, gender_hint="male")
    assert rel == {"age_group": "older", "gender": "male", "role": None}
    assert A.clean_relation(None) == {"age_group": None, "gender": None, "role": None}


def test_label_or_all() -> None:
    assert A.label_or_all("spk_1") == "SPK_1" and A.label_or_all("SPK_10") == "SPK_10"
    assert A.label_or_all("ALL") == "all" and A.label_or_all("cả nhóm") == "all"
    assert A.label_or_all("Lão Trương") is None and A.label_or_all(3) is None


# ---- luật lùi người nghe ----


def segs(*spec: tuple[int, str, str]) -> list[dict[str, Any]]:
    return [
        {"id": i, "start": float(k), "end": float(k) + 0.9, "speaker": spk, "text": text}
        for k, (i, spk, text) in enumerate(spec)
    ]


def test_fallback_addressee_turns() -> None:
    s = segs(
        (1, "SPK_0", "你好"),
        (2, "SPK_0", "你吃饭了吗"),
        (3, "SPK_1", "吃了"),
        (4, "SPK_0", "好"),
        (5, "SPK_1", "大家走吧"),
        (6, "SPK_2", "等等"),
    )
    out = A.fallback_addressee(s)
    assert out[1] == "SPK_1" and out[2] == "SPK_1"  # lượt đầu: người nói ngay sau lượt
    assert out[3] == "SPK_0" and out[4] == "SPK_1"  # người nói ngay trước
    assert out[5] == "all"  # câu gọi cả nhóm
    assert out[6] == "SPK_1"


def test_fallback_addressee_monologue_is_all() -> None:
    assert A.fallback_addressee(segs((1, "SPK_0", "a"), (2, "SPK_0", "b"))) == {1: "all", 2: "all"}


def test_fallback_addressee_orders_by_start() -> None:
    s = segs((1, "SPK_0", "x"), (2, "SPK_1", "y"))
    s[0]["start"], s[1]["start"] = 5.0, 1.0  # id 2 nói trước
    out = A.fallback_addressee(s)
    assert out == {2: "SPK_0", 1: "SPK_1"}


def test_all_pairs_grid() -> None:
    assert A.all_pairs(["SPK_0", "SPK_1"]) == [
        ("SPK_0", "SPK_1"),
        ("SPK_0", "all"),
        ("SPK_1", "SPK_0"),
        ("SPK_1", "all"),
    ]


# ---- build_address_ctx, matrix_is_approved ----


def test_build_address_ctx_from_fixture(load_fixture: Any) -> None:
    job = load_fixture("job_7k2m9qxa")
    out = build_address_ctx(job)
    assert out[12] == {"speaker": "SPK_0", "addressee": "SPK_1", "term": "anh", "self_term": "tôi"}


def test_build_address_ctx_null_cell_and_default_self() -> None:
    job = {
        "address_matrix": {
            "version": 1,
            "self_terms": {"SPK_0": ""},
            "cells": [{"from": "SPK_0", "to": "all", "term": None}],
        },
        "segments": [
            {"id": 1, "speaker": "SPK_0", "addressee": "all"},
            {"id": 2, "speaker": "SPK_0", "addressee": None},
        ],
    }
    out = build_address_ctx(job)
    assert out == {1: {"speaker": "SPK_0", "addressee": "all", "term": None, "self_term": "tôi"}}


@pytest.mark.parametrize(
    ("matrix", "ok"),
    [
        ({"version": 3, "approved_version": 3, "status": "ready"}, True),
        ({"version": 4, "approved_version": 3, "status": "ready"}, False),
        ({"version": 1, "approved_version": None, "status": "ready"}, False),
        ({"version": 1, "approved_version": 1, "status": "suggesting"}, False),
        (None, False),
    ],
)
def test_matrix_is_approved(matrix: Any, ok: bool) -> None:
    assert matrix_is_approved(matrix) is ok


# ---- build_matrix ----


def suggestion(
    cells: list[dict[str, Any]], self_terms: dict[str, str] | None = None
) -> A.AddressSuggestionDict:
    return A.AddressSuggestionDict(
        addressee={}, relation={}, cells=cells, self_terms=self_terms or {"SPK_0": "tôi", "SPK_1": "tôi"}
    )


CELLS = [
    {"from": "SPK_0", "to": "SPK_1", "term": "anh", "line_count": 3},
    {"from": "SPK_0", "to": "all", "term": None, "line_count": 0},
    {"from": "SPK_1", "to": "SPK_0", "term": "ông", "line_count": 2},
    {"from": "SPK_1", "to": "all", "term": "mọi người", "line_count": 1},
]


def test_build_matrix_first_time() -> None:
    m = A.build_matrix(
        suggestion(CELLS),
        {"status": "suggesting", "version": 1, "cells": [], "suggest_task_id": "task_3r6t9w2y"},
    )
    assert m["version"] == 1 and m["status"] == "ready"
    assert m["approved_version"] is None and m["approved_at"] is None
    assert m["self_terms"] == m["suggested_self_terms"] == {"SPK_0": "tôi", "SPK_1": "tôi"}
    assert m["cells"][0] == {
        "from": "SPK_0",
        "to": "SPK_1",
        "term": "anh",
        "suggested_term": "anh",
        "edited": False,
        "line_count": 3,
    }
    assert m["cells"][1]["term"] is None and m["cells"][1]["line_count"] == 0
    assert m["suggest_task_id"] == "task_3r6t9w2y"
    assert A.build_matrix(suggestion(CELLS), None)["version"] == 1


def test_build_matrix_rerun_keeps_edited_cells_and_self_terms() -> None:
    prev = {
        "version": 4,
        "status": "ready",
        "approved_version": 4,
        "self_terms": {"SPK_0": "tôi", "SPK_1": "em"},
        "suggested_self_terms": {"SPK_0": "tôi", "SPK_1": "tôi"},
        "cells": [
            {
                "from": "SPK_1",
                "to": "SPK_0",
                "term": "bác",
                "suggested_term": "ông",
                "edited": True,
                "line_count": 38,
            },
            {
                "from": "SPK_0",
                "to": "SPK_1",
                "term": "anh",
                "suggested_term": "anh",
                "edited": False,
                "line_count": 31,
            },
        ],
    }
    new_cells = [dict(c) for c in CELLS]
    new_cells[0]["term"] = "cậu"  # gợi ý mới cho ô chưa sửa: thay
    m = A.build_matrix(suggestion(new_cells), prev)
    by = {(c["from"], c["to"]): c for c in m["cells"]}
    assert m["version"] == 5 and m["approved_version"] is None
    assert by[("SPK_1", "SPK_0")] == {
        "from": "SPK_1",
        "to": "SPK_0",
        "term": "bác",
        "suggested_term": "ông",
        "edited": True,
        "line_count": 2,
    }
    assert by[("SPK_0", "SPK_1")]["term"] == "cậu" and by[("SPK_0", "SPK_1")]["edited"] is False
    assert m["self_terms"] == {"SPK_0": "tôi", "SPK_1": "em"}  # tự xưng đã sửa được giữ
    assert m["suggested_self_terms"] == {"SPK_0": "tôi", "SPK_1": "tôi"}


def test_build_matrix_without_suggested_self_terms_keeps_non_default() -> None:
    prev = {"version": 2, "self_terms": {"SPK_0": "tôi", "SPK_1": "tớ"}, "cells": CELLS}
    m = A.build_matrix(suggestion(CELLS), prev)
    assert m["self_terms"] == {"SPK_0": "tôi", "SPK_1": "tớ"} and m["version"] == 3


def test_build_matrix_is_valid_job_schema(load_fixture: Any) -> None:
    from dubcore.core import jobfile

    job = load_fixture("job_7k2m9qxa_after_diarize")
    sugg = A.suggest_address(None, job["segments"], job["speakers"], "zh")
    job["address_matrix"] = A.build_matrix(sugg, job.get("address_matrix"))
    for seg in job["segments"]:
        seg["addressee"] = sugg["addressee"][seg["id"]]
    jobfile.validate_job(job)


# ---- suggest_address ----

SPEAKERS = {
    "SPK_0": {"name": "Lão Trương", "gender": "male"},
    "SPK_1": {"name": "Nhân vật 2", "gender": "male"},
    "SPK_2": {"name": "Nhân vật 3", "gender": None},
}
DIALOG = segs(
    (1, "SPK_0", "你怎么现在才来？"),
    (2, "SPK_1", "路上堵车了，对不起。"),
    (3, "SPK_0", "你别找借口。"),
    (4, "SPK_2", "大家安静！"),
    (5, "SPK_1", "老板，对不起。"),
)


def test_suggest_address_keeps_user_gender() -> None:
    """docs/adr/1036: giới tính người dùng đã sửa (cờ gender_by_user) không bị máy đoán đè khi gợi ý lại."""
    speakers = {**SPEAKERS, "SPK_0": {"name": "Lão Trương", "gender": "male",
                                      "relation": {"gender": "female", "gender_by_user": True}}}
    out = A.suggest_address(None, DIALOG, speakers, "zh")
    assert out["relation"]["SPK_0"] == {"age_group": None, "gender": "female", "role": None,
                                        "gender_by_user": True}
    assert "gender_by_user" not in out["relation"]["SPK_1"]


def test_suggest_address_rules_only_full_grid() -> None:
    events: list[tuple[float, str | None]] = []
    out = A.suggest_address(None, DIALOG, SPEAKERS, "zh", progress=lambda f, m=None: events.append((f, m)))
    assert out["addressee"] == {1: "SPK_1", 2: "SPK_0", 3: "SPK_1", 4: "all", 5: "SPK_2"}
    assert out["relation"]["SPK_0"] == {"age_group": None, "gender": "male", "role": None}
    assert out["self_terms"] == {"SPK_0": "tôi", "SPK_1": "tôi", "SPK_2": "tôi"}
    cells = {(c["from"], c["to"]): c for c in out["cells"]}
    assert len(cells) == 9  # 3 người × (2 người khác + all)
    assert cells[("SPK_0", "SPK_1")]["line_count"] == 2 and cells[("SPK_0", "SPK_1")]["term"] == "bạn"
    assert cells[("SPK_2", "all")] == {"from": "SPK_2", "to": "all", "term": "mọi người", "line_count": 1}
    assert cells[("SPK_0", "SPK_2")] == {"from": "SPK_0", "to": "SPK_2", "term": None, "line_count": 0}
    messages = [m for _, m in events]
    assert "Phân tích quan hệ giữa các nhân vật" in messages and messages[-1] == "Gợi ý cách xưng hô"
    assert events[-1][0] == 1.0


class FakeSuggester:
    """AddressSuggester giả: trả đúng AddressSuggestion đã định (có thể thiếu hay sai)."""

    name = "fake_llm"
    stage = Stage.TRANSLATE

    def __init__(self, result: AddressSuggestion) -> None:
        self.capabilities = TranslateCapabilities(
            languages=frozenset({"en", "zh"}), uses_context=True, respects_max_chars=True, uses_address=True
        )
        self.result = result
        self.calls: list[dict[str, Any]] = []

    def load(self) -> None: ...
    def unload(self) -> None: ...

    def translate(
        self,
        items: Sequence[TranslateItem],
        src_lang: str,
        glossary: Any,
        progress: Any,
        *,
        context: Any = None,
    ) -> list[str]:
        return ["x" for _ in items]

    def shorten(self, items: Any, current_vi: Any, progress: Any, *, context: Any = None) -> list[str]:
        return list(current_vi)

    def suggest_address(
        self,
        items: Sequence[TranslateItem],
        speakers: Sequence[str],
        src_lang: str,
        progress: Any,
        *,
        context: Any = None,
    ) -> AddressSuggestion:
        self.calls.append({"items": list(items), "speakers": list(speakers), "context": context})
        progress(1.0, "xong")
        return self.result


def test_suggest_address_uses_llm_and_fills_gaps_with_rules() -> None:
    llm = FakeSuggester(
        AddressSuggestion(
            addressee={
                1: "SPK_1",
                2: "spk_0",
                3: "SPK_0",
                4: "all",
            },  # 3 tự gọi mình -> luật; 5 thiếu -> luật
            relation={
                "SPK_0": {"age_group": "older", "gender": "male", "role": None},
                "SPK_1": {"age_group": "younger", "gender": "male", "role": "subordinate"},
                "SPK_2": {"age_group": "peer", "gender": "weird", "role": "superior"},
            },
            terms={("SPK_0", "SPK_1"): "Cậu", ("SPK_1", "SPK_0"): "ông 123", ("SPK_2", "all"): "các em"},
            self_terms={"SPK_1": "Em", "SPK_0": ""},
        )
    )
    out = A.suggest_address(llm, DIALOG, SPEAKERS, "zh", window=4)
    assert out["addressee"] == {1: "SPK_1", 2: "SPK_0", 3: "SPK_1", 4: "all", 5: "SPK_2"}
    assert out["relation"]["SPK_2"] == {"age_group": "peer", "gender": None, "role": "superior"}
    cells = {(c["from"], c["to"]): c["term"] for c in out["cells"]}
    assert cells[("SPK_0", "SPK_1")] == "cậu"  # từ LLM, đã làm sạch
    assert cells[("SPK_1", "SPK_0")] == "ông"  # LLM trả bậy -> default_term (older, male)
    assert cells[("SPK_2", "all")] == "các em"
    assert cells[("SPK_1", "SPK_2")] == "sếp"  # cặp không có trong terms -> default_term
    assert out["self_terms"] == {"SPK_0": "tôi", "SPK_1": "em", "SPK_2": "tôi"}
    call = llm.calls[0]
    assert call["speakers"] == ["SPK_0", "SPK_1", "SPK_2"]
    assert call["context"].window == 4 and call["context"].names["SPK_0"] == "Lão Trương"
    assert call["context"].speakers["SPK_0"]["gender"] == "male"


def test_suggest_address_with_mock_adapter() -> None:
    from dubcore.core import registry

    mock = registry.create("translate", "mock", {})
    mock.load()
    out = A.suggest_address(mock, DIALOG, SPEAKERS, "zh")
    assert out["addressee"] == A.fallback_addressee(DIALOG)
    assert {c["from"] for c in out["cells"]} == {"SPK_0", "SPK_1", "SPK_2"}
    assert all((c["term"] is None) == (c["line_count"] == 0) for c in out["cells"])


def test_suggest_address_ignores_segments_without_speaker() -> None:
    s = [*DIALOG, {"id": 9, "start": 50.0, "end": 51.0, "speaker": None, "text": "?"}]
    out = A.suggest_address(None, s, SPEAKERS, "zh")
    assert 9 not in out["addressee"]


def test_clean_term_rejects_non_vietnamese() -> None:
    assert A.clean_term("您") is None and A.clean_term("老张") is None and A.clean_term("各位") is None
    assert A.clean_term("Bác") == "bác" and A.clean_term("các anh") == "các anh"


def test_first_person_term_suggestion_falls_back_to_default() -> None:
    llm = FakeSuggester(
        AddressSuggestion(
            addressee={1: "SPK_1", 2: "SPK_0"},
            relation={"SPK_0": {"age_group": "older", "gender": "male"}, "SPK_1": {"age_group": "younger"}},
            terms={("SPK_0", "SPK_1"): "anh", ("SPK_1", "SPK_0"): "tôi"},
            self_terms={},
        )
    )
    out = A.suggest_address(llm, DIALOG[:2], SPEAKERS, "zh")
    cells = {(c["from"], c["to"]): c["term"] for c in out["cells"]}
    assert cells[("SPK_0", "SPK_1")] == "anh" and cells[("SPK_1", "SPK_0")] == "ông"


def test_proper_noun_anh_is_not_an_address_term() -> None:
    """Tên riêng viết hoa giữa câu (bảng Anh, nước Anh) không phải từ gọi; đầu câu vẫn là từ gọi."""
    from dubcore.translate.address import find_terms

    assert find_terms("Quần đảo Falkland dùng đồng bảng Falkland, ngang giá với bảng Anh.", ["anh"]) == set()
    assert find_terms("Ngay sau khi xung đột nổ ra, Anh bắt đầu phong tỏa đường biển Đức.", ["anh"],
                      ignore_capitalized=True) == set()
    assert find_terms("Tôi học tiếng Anh.", ["anh"]) == set()
    assert find_terms("Sao giờ Anh mới tới?", ["anh"]) == {"anh"}       # viết hoa tôn kính vẫn là từ gọi
    assert find_terms("Anh đi đâu vậy?", ["anh"]) == {"anh"}
    assert find_terms("Tôi biết. Anh cứ yên tâm.", ["anh"]) == {"anh"}
    assert find_terms("Sao giờ anh mới tới?", ["anh"]) == {"anh"}


def test_check_address_ignores_country_names() -> None:
    from dubcore.translate.address import check_address

    ctx = {"term": "mọi người", "self_term": "tôi"}
    vi = "Ngay sau khi xung đột nổ ra, Anh bắt đầu phong tỏa đường biển Đức."
    src = "敌对行动爆发后不久，英国开始对德国实施海上封锁。"
    assert check_address(src, vi, ctx, {"anh", "em"}, "zh") is False
    vi2 = "Quần đảo Falkland dùng đồng bảng Falkland, ngang giá với bảng Anh."
    assert check_address("福克兰群岛的官方货币是福克兰英镑，与英镑等值。", vi2, ctx, {"anh"}, "zh") is False
