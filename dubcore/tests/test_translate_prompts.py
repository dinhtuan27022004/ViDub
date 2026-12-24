"""Prompt cho adapter LLM và cách đọc câu trả lời (dubcore.translate.prompts)."""

from __future__ import annotations

import pytest

from dubcore.core.interfaces import TranslateItem
from dubcore.translate import prompts as P
from dubcore.translate.address import label_or_all
from dubcore.translate.api import ContextLine, TranslateContext

NAMES = {"SPK_0": "Lão Trương", "SPK_1": "Nhân vật 2", "SPK_2": "Nhân vật 3"}


def item(
    i: int,
    text: str,
    speaker: str = "SPK_0",
    to: str | None = "SPK_1",
    term: str | None = "anh",
    self_term: str | None = "tôi",
    max_chars: int = 46,
) -> TranslateItem:
    return TranslateItem(
        id=i,
        text=text,
        max_chars=max_chars,
        speaker=speaker,
        addressee=to,
        address_term=term,
        self_term=self_term,
    )


def user_text(messages: list[dict[str, str]]) -> str:
    assert [m["role"] for m in messages] == ["system", "user"]
    return messages[1]["content"]


def test_translate_prompt_has_spec_address_line_and_budget() -> None:
    ctx = TranslateContext(names=NAMES)
    msgs = P.translate_messages([item(12, "你怎么现在才来？")], "zh", [("老张", "Lão Trương")], ctx)
    assert "tiếng Trung" in msgs[0]["content"] and "JSON" in msgs[0]["content"]
    text = user_text(msgs)
    assert (
        "[12] Người nói: Lão Trương (tự xưng: tôi). Người nghe: Nhân vật 2 (gọi là: anh). Tối đa 46 ký tự."
    ) in text
    assert "Lời gốc: 你怎么现在才来？" in text
    assert "老张" not in text  # thuật ngữ không có trong lô thì không đưa vào
    assert text.rstrip().endswith('Trả về JSON với đủ các khoá: "12".')


def test_translate_prompt_group_glossary_context_hint_notes() -> None:
    ctx = TranslateContext(
        names=NAMES,
        hint="nói nhẹ nhàng",
        notes=["dịch ngắn hơn"],
        before=[ContextLine(id=11, speaker="SPK_1", text="老张，你好", vi="Chào Lão Trương")],
        after=[ContextLine(id=14, speaker="SPK_0", text="走吧", vi=None)],
    )
    msgs = P.translate_messages(
        [
            item(12, "老张，大家走吧", to="all", term="mọi người"),
            item(13, "好", speaker="SPK_1", to="SPK_0", term=None),
        ],
        "zh",
        [("老张", "Lão Trương"), ("小王", "Tiểu Vương")],
        ctx,
    )
    text = user_text(msgs)
    assert "Người nghe: cả nhóm (gọi là: mọi người)" in text
    assert "[13] Người nói: Nhân vật 2 (tự xưng: tôi). Người nghe: Lão Trương. Tối đa 46 ký tự." in text
    assert "- 老张 → Lão Trương" in text and "小王" not in text
    assert "Ngữ cảnh trước (không dịch):\n- Nhân vật 2: 老张，你好 → Chào Lão Trương" in text
    assert "Ngữ cảnh sau (không dịch):\n- Lão Trương: 走吧" in text
    assert "Gợi ý của người dùng: nói nhẹ nhàng" in text and "- dịch ngắn hơn" in text
    assert text.index("Ngữ cảnh trước") < text.index("Câu cần dịch") < text.index("Ngữ cảnh sau")


def test_translate_prompt_strict_and_without_address() -> None:
    strict = P.translate_messages(
        [item(1, "You again?")], "en", [], TranslateContext(names=NAMES, strict_address=True)
    )
    must = "BẮT BUỘC: nếu gọi người nghe thì gọi là “anh”, nếu tự xưng thì xưng là “tôi”."
    assert must in user_text(strict)
    assert "sai cách xưng hô" in strict[0]["content"] and "tiếng Anh" in strict[0]["content"]
    plain = P.translate_messages(
        [TranslateItem(id=1, text="You again?", max_chars=0, speaker="SPK_0")], "en", []
    )
    assert "[1] Người nói: SPK_0." in user_text(plain) and "Tối đa" not in user_text(plain)


def test_prompts_localize_for_vietnamese_speakers() -> None:
    """Dịch và soát đều có luật Việt hoá; story đưa văn phong và giọng nhân vật vào prompt (ADR 1040)."""
    story = {"dub_style": "Hài đường phố, đốp chát.",
             "characters": {"SPK_0": {"role": "trùm xã hội đen", "speech_style": "cộc lốc, hay nạt"}}}
    ctx = TranslateContext(names=NAMES, story=story)
    translate = P.translate_messages([item(1, "You again?")], "en", [], ctx)
    review = P.review_messages([item(1, "You again?")], ["Lại là anh à?"], "en", [], ctx)
    for msgs in (translate, review):
        assert P.LOCALIZE_RULE in msgs[0]["content"]
        assert "Văn phong lồng tiếng: Hài đường phố, đốp chát." in user_text(msgs)
        assert "Giọng nói: cộc lốc, hay nạt" in user_text(msgs)
    assert "đừng nhét từ gọi" in translate[0]["content"]
    assert "còn mùi dịch" in review[0]["content"]
    system = P.story_messages(["[1] SPK_0: You again?"], ["SPK_0"], "en")[0]["content"]
    assert "dub_style" in system and "speech_style" in system
    terms = P.term_messages({("SPK_0", "SPK_1"): ["You again?"]}, {("SPK_0", "SPK_1"): 1}, {"SPK_0": {}}, ctx)
    assert "tôi – mày" in terms[0]["content"]


def test_shorten_prompt() -> None:
    msgs = P.shorten_messages(
        [item(31, "你怎么现在才来？", max_chars=38)],
        ["Sao giờ này anh mới chịu tới đây vậy hả?"],
        [],
        TranslateContext(names=NAMES),
    )
    text = user_text(msgs)
    assert "Lời Việt hiện tại (40 ký tự): Sao giờ này anh mới chịu tới đây vậy hả?" in text
    assert "Tối đa 38 ký tự." in text and "ngắn hơn" in msgs[0]["content"]


def test_suggest_prompts() -> None:
    ctx = TranslateContext(names=NAMES, speakers={"SPK_0": {"name": "Lão Trương", "gender": "male"}})
    items = [
        item(1, "你怎么现在才来？", to=None, term=None, self_term=None),
        item(2, "路上堵车了", speaker="SPK_1", to=None, term=None, self_term=None),
    ]
    a = user_text(P.addressee_messages(items, ["SPK_0", "SPK_1"], "zh", ctx))
    assert "- SPK_0: Lão Trương (giới tính đoán theo giọng: nam)" in a
    assert "[1] SPK_0 (Lão Trương): 你怎么现在才来？" in a and '"1", "2"' in a
    r = user_text(P.relation_messages(items, ["SPK_0", "SPK_1"], "zh", ctx))
    assert "SPK_0 (Lão Trương):" in r and '"SPK_0", "SPK_1"' in r
    t = user_text(
        P.term_messages(
            {("SPK_0", "SPK_1"): ["你怎么现在才来？"]},
            {("SPK_0", "SPK_1"): 31},
            {"SPK_0": {"gender": "male", "age_group": "older"}},
            ctx,
        )
    )
    assert "SPK_0->SPK_1: Lão Trương nói với Nhân vật 2 (31 câu)" in t
    assert "- SPK_0: Lão Trương (nam, lớn tuổi)" in t


@pytest.mark.parametrize(
    "text",
    [
        '{"12": "Sao giờ anh mới tới?"}',
        'Đây là bản dịch:\n```json\n{"12": "Sao giờ anh mới tới?",}\n```',
        'Kết quả: {"12": "Sao giờ anh mới tới?"} xong.',
        '{"seg_00012": "Sao giờ anh mới tới?"}',
        '{"[12]": "\\"Sao giờ anh mới tới?\\""}',
        '{"12": {"vi": "Sao giờ anh mới tới?"}}',
        '[{"id": 12, "vi": "Sao giờ anh mới tới?"}]',
        '["Sao giờ anh mới tới?"]',
        "[12] Sao giờ anh mới tới?",
        "12: Sao giờ anh mới tới?",
        "Sao giờ anh mới tới?",
    ],
)
def test_parse_id_map_forms(text: str) -> None:
    assert P.parse_id_map(text, [12]) == {12: "Sao giờ anh mới tới?"}


def test_parse_id_map_multi_and_filters() -> None:
    text = '{"12": "Một.", "13": "", "99": "Lạ.", "14": "Ba {kỳ lạ}."}'
    assert P.parse_id_map(text, [12, 13, 14]) == {12: "Một.", 14: "Ba {kỳ lạ}."}
    assert P.parse_id_map('["Một.", "Hai."]', [1, 2]) == {1: "Một.", 2: "Hai."}
    assert P.parse_id_map('["Một."]', [1, 2]) == {}  # thiếu phần tử: không đoán vị trí
    assert P.parse_id_map("1. Một.\n2) Hai.\n- [3] Ba.", [1, 2, 3]) == {1: "Một.", 2: "Hai.", 3: "Ba."}
    assert P.parse_id_map("", [1]) == {}


def test_extract_json() -> None:
    assert P.extract_json('xx {"a": "b}{"} yy') == {"a": "b}{"}
    assert P.extract_json("[1, 2,]") == [1, 2]
    assert P.extract_json("không có json") is None
    assert P.extract_json('{"a": 1') is None


def test_parse_labels_relations_terms() -> None:
    assert P.parse_label_map(
        '{"1": "spk_1", "2": "all", "3": "Lão Trương", "9": "SPK_0"}', [1, 2, 3], label_or_all
    ) == {1: "SPK_1", 2: "all"}
    assert P.parse_label_map("không phải json", [1], label_or_all) is None
    rel = P.parse_relations(
        '{"spk_0": {"age_group": "older", "gender": "male", "role": "null"}, "X": {}}', ["SPK_0", "SPK_1"]
    )
    assert rel == {"SPK_0": {"age_group": "older", "gender": "male", "role": None}}
    assert P.parse_relations('[{"speaker": "SPK_1", "gender": "female"}]', ["SPK_1"]) == {
        "SPK_1": {"age_group": None, "gender": "female", "role": None}
    }
    pairs = [("SPK_0", "SPK_1"), ("SPK_1", "all"), ("SPK_1", "SPK_0")]
    terms = P.parse_terms(
        '{"SPK_0->SPK_1": "anh", "spk_1 → all": "mọi người", "SPK_1": {"SPK_0": "ông"}, "SPK_2->SPK_0": "x"}',
        pairs,
    )
    assert terms == {("SPK_0", "SPK_1"): "anh", ("SPK_1", "all"): "mọi người", ("SPK_1", "SPK_0"): "ông"}
    assert P.parse_terms("[]", pairs) is None


def test_han_detection_and_clean_text() -> None:
    assert P.has_han("Sao giờ 你 mới tới") and not P.has_han("Sao giờ anh mới tới?")
    assert P.clean_text("  “Anh   ơi”  ") == "Anh ơi" and P.clean_text(None) == ""


def test_parse_list_of_single_key_objects_and_echo() -> None:
    reply = '```json\n[\n  {"12": "Sao giờ anh mới tới?"},\n  {"13": "Kẹt xe quá."}\n]\n```'
    assert P.parse_id_map(reply, [12, 13]) == {12: "Sao giờ anh mới tới?", 13: "Kẹt xe quá."}
    assert P.parse_id_map('[{"12": "Một.", "13": "Hai."}]', [12, 13]) == {12: "Một.", 13: "Hai."}
    assert P.looks_like_echo("Lão Trương (tự xưng: tôi)") and P.looks_like_echo("Tối đa 43 ký tự.")
    assert P.looks_like_echo("Người nghe: Nhân vật 2") and not P.looks_like_echo("Anh đi đâu thế?")
    assert "Ví dụ:" in P.translate_messages([item(1, "hi")], "en", [])[0]["content"]


def test_budget_text_names_the_target_syllable_count() -> None:
    """Có số âm tiết mục tiêu thì prompt nêu con số cần nhắm tới kèm khoảng được phép (docs/adr/1008)."""
    item = TranslateItem(id=1, text="x", max_chars=40, max_syllables=11, min_syllables=9, target_syllables=10)
    assert P.budget_text(item) == "Nhắm 10 âm tiết (được 9–11, tối đa 11)."
    tight = TranslateItem(id=2, text="x", max_chars=40, max_syllables=6, min_syllables=6, target_syllables=6)
    assert P.budget_text(tight) == "Nhắm 6 âm tiết (tối đa 6)."
    old = TranslateItem(id=3, text="x", max_chars=40, max_syllables=11, min_syllables=8)
    assert P.budget_text(old) == "Khoảng 8–11 âm tiết (tối đa 11)."


# ---- lời gốc là chữ ASR, ưu tiên đủ ý (docs/adr/1024) ----


def test_prompts_say_source_is_asr_and_priority() -> None:
    zh = P.translate_messages([item(1, "你别动。")], "zh", [], TranslateContext(names=NAMES))[0]["content"]
    en = P.translate_messages([item(1, "Don't move.")], "en", [], TranslateContext(names=NAMES))[0]["content"]
    for system in (zh, en):
        assert "máy nghe rồi chép lại (ASR)" in system and P.PRIORITY_RULE in system
        assert P.COMPACT_RULE in system and P.EXAMPLE_COMPACT_ANSWER in system
    assert "tiếng Quảng Đông" in zh and "tiếng Quảng Đông" not in en
    review = P.review_messages([item(1, "你别动。")], ["Đừng động."], "zh")[0]["content"]
    assert "máy nghe rồi chép lại (ASR)" in review and "tiếng Quảng Đông" in review
    assert "\"meaning\": sửa theo lời thật sự được nói" in review
    story = P.story_messages(["[1] SPK_0: 你别动。"], ["SPK_0"], "zh")[0]["content"]
    assert "máy nghe rồi chép lại (ASR)" in story and P.STORY_HINTS in story


def test_compact_example_fits_its_budget() -> None:
    from dubcore.translate.budget import count_syllables

    answer = P.extract_json("{" + P.EXAMPLE_COMPACT_ANSWER + "}")
    assert isinstance(answer, dict)
    assert count_syllables(answer["10"]) == 8 and "tối đa 8" in P.EXAMPLE_COMPACT_ITEM


@pytest.mark.parametrize("text", ['```json {"1":', '{"3', 'Kết quả: {"4": "Ai', "```json\n{"])
def test_parse_id_map_rejects_cut_json_as_plain_answer(text: str) -> None:
    """Câu trả lời bị cắt giữa chừng (model suy luận hết token) không được nhận làm lời dịch trần."""
    assert P.parse_id_map(text, [4]) == {}
    assert P.parse_id_map("Ừ, {vui} thôi.", [4]) == {4: "Ừ, {vui} thôi."}
