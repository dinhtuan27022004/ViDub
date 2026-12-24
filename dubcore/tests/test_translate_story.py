"""Đọc hiểu kịch bản và vai vế (docs/adr/1011): làm sạch câu trả lời story, fingerprint và dùng lại, chia
phần, gộp theo luật, suy quan hệ và gợi ý xưng hô từ story; ChatTranslator.read_story (một lượt,
map-reduce, JSON sai); story trong prompt suy người nghe, chọn từ gọi, dịch; luật lùi của suggest_address
dùng story; khâu translate đọc, ghi, dùng lại story và đi tiếp khi đọc lỗi."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Sequence

import pytest
from test_translate_address import FakeSuggester
from test_translate_stage import build_job, make_cfg, stage_over, write_job

from dubcore.core import jobfile, progress
from dubcore.core.interfaces import (
    AdapterBase,
    AddressSuggestion,
    Stage,
    TranslateCapabilities,
    TranslateItem,
)
from dubcore.core.registry import register
from dubcore.translate import address as A
from dubcore.translate import prompts as P
from dubcore.translate import stage as translate_stage
from dubcore.translate import story as S
from dubcore.translate.api import TranslateContext, is_reviewer, is_story_reader
from dubcore.translate.llm import ChatTranslator, chat_capabilities

LABELS = ["SPK_0", "SPK_1"]
STORY_JSON = {
    "summary": "Hùng hỏi bố về chuyến đi xa; hai bố con cãi nhau rồi làm lành.",
    "setting": "căn hộ ở Hà Nội",
    "genre": "gia đình",
    "era": "contemporary",
    "tone": "casual",
    "address_style": "bố – con",
    "characters": {
        "spk_0": {
            "name": "Hùng",
            "gender": "Male",
            "age_group": "young adult",
            "role": "sinh viên",
            "description": "Con trai, nóng tính.",
            "speech_style": "cãi nhanh, cộc lốc",
        },
        "SPK_1": {"name": "Nhân vật 2", "gender": "male", "age_group": "middle-aged", "role": "kỹ sư"},
        "SPK_9": {"name": "Người lạ"},
    },
    "relations": [
        {
            "a": "SPK_1",
            "b": "SPK_0",
            "type": "family",
            "detail": "cha con",
            "senior": "SPK_1",
            "formality": "informal",
            "a_calls_b": "Con",
            "b_calls_a": "bố",
            "a_self": "bố",
            "b_self": "con",
        },
        {"a": "SPK_0", "b": "SPK_1", "type": "friends"},  # cặp trùng: bỏ
        {"a": "SPK_0", "b": "SPK_0", "type": "family"},  # tự với mình: bỏ
    ],
}


def story_text(data: Any = STORY_JSON) -> str:
    return "```json\n" + json.dumps(data, ensure_ascii=False) + "\n```"


# ---- làm sạch, đọc câu trả lời ----


def test_parse_story_cleans_values_and_labels() -> None:
    got = S.parse_story(story_text(), LABELS)
    assert got is not None
    assert got["era"] == "modern" and got["tone"] == "informal" and got["genre"] == "gia đình"
    assert set(got["characters"]) == {"SPK_0", "SPK_1"}  # SPK_9 không có trong job: bỏ
    c0, c1 = got["characters"]["SPK_0"], got["characters"]["SPK_1"]
    assert c0 == {
        "name": "Hùng",
        "gender": "male",
        "age_group": "young_adult",
        "role": "sinh viên",
        "description": "Con trai, nóng tính.",
        "speech_style": "cãi nhanh, cộc lốc",
    }
    assert c1["name"] is None and c1["age_group"] == "middle_aged"  # tên mặc định không phải tên
    assert len(got["relations"]) == 1
    rel = got["relations"][0]
    assert rel == {
        "a": "SPK_1",
        "b": "SPK_0",
        "type": "family",
        "detail": "cha con",
        "senior": "SPK_1",
        "formality": "informal",
        "a_calls_b": "con",
        "b_calls_a": "bố",
        "a_self": "bố",
        "b_self": "con",
    }
    assert S.clean_story(got, LABELS) == got  # làm sạch lần nữa không đổi


def test_parse_story_rejects_bad_values() -> None:
    data = {
        "summary": "x",
        "era": "medieval-ish",
        "tone": 3,
        "characters": [
            {"speaker": "SPK_0", "name": "老张", "gender": "robot", "age_group": "ancient"},
            {"label": "SPK_1", "name": "unknown", "description": "  "},
        ],
        "relations": [
            {
                "from": "SPK_0",
                "to": "SPK_1",
                "type": "rivals",
                "senior": "SPK_7",
                "a_calls_b": "您",
                "b_calls_a": "tôi",
                "a_self": "mày",
                "b_self": "một từ quá dài vượt hai mươi",
            }
        ],
    }
    got = S.parse_story(json.dumps(data, ensure_ascii=False), LABELS)
    assert got is not None and got["era"] is None and got["tone"] is None
    assert got["characters"]["SPK_0"] == {
        "name": None,
        "gender": None,
        "age_group": None,
        "role": None,
        "description": None,
        "speech_style": None,
    }  # tên chữ Hán bị bỏ
    assert got["characters"]["SPK_1"]["name"] is None
    rel = got["relations"][0]
    assert rel["type"] == "hostile" and rel["senior"] is None
    # chữ Hán, đại từ chỉ để tự xưng làm từ gọi, đại từ chỉ để gọi làm tự xưng, quá 20 ký tự: bỏ
    assert (rel["a_calls_b"], rel["b_calls_a"], rel["a_self"], rel["b_self"]) == (None, None, None, None)


@pytest.mark.parametrize(
    "text",
    [
        "tôi không biết",
        "[1, 2, 3]",
        '{"summary": "", "characters": {}}',
        '{"characters": {"SPK_5": {"name": "A"}}}',
        "",
    ],
)
def test_parse_story_useless_answers_are_none(text: str) -> None:
    assert S.parse_story(text, LABELS) is None


# ---- fingerprint, dùng lại ----


def test_fingerprint_changes_only_with_script() -> None:
    job = build_job(4)
    fp = S.story_fingerprint(job)
    job["segments"][0]["vi"] = "Anh đi đâu thế?"  # dịch, đổi tên: không đổi
    job["speakers"]["SPK_1"]["name"] = "Ông Tư"
    assert S.story_fingerprint(job) == fp
    changed = json.loads(json.dumps(job))
    changed["segments"][1]["text"] = "Where?"
    assert S.story_fingerprint(changed) != fp
    moved = json.loads(json.dumps(job))
    moved["segments"][1]["speaker"] = "SPK_0"
    assert S.story_fingerprint(moved) != fp
    more = json.loads(json.dumps(job))
    more["speakers"]["SPK_2"] = {"name": "Nhân vật 3", "voice_mode": "clone"}
    assert S.story_fingerprint(more) != fp
    content = S.parse_story(story_text(), LABELS)
    assert content is not None
    job["story"] = S.story_record(content, job, adapter="fake", source_lang="en", chunks=1)
    assert S.usable_story(job) == job["story"]
    assert S.usable_story({**job, "story": {**job["story"], "version": 99}}) is None
    assert S.usable_story({**changed, "story": job["story"]}) is None
    jobfile.validate_job(job)  # khối story đúng schema


def test_chunks_pairs_and_transcript_lines() -> None:
    items = [
        TranslateItem(id=i, text=f"line {i} " + "x" * 50, max_chars=0, speaker=s)
        for i, s in enumerate(["SPK_0", "SPK_1", "SPK_1", "SPK_0", "SPK_2", "SPK_0"], 1)
    ]
    lines = [S.transcript_line(it) for it in items]
    assert lines[0].startswith("[1] SPK_0: line 1 ")
    long_item = TranslateItem(id=9, text="y" * 400, max_chars=0, speaker=None)
    assert S.transcript_line(long_item).endswith("…") and S.transcript_line(long_item).startswith("[9] ?: ")
    chunks = S.chunk_lines(lines, 200)
    assert sum(len(c) for c in chunks) == 6 and all(len("\n".join(c)) <= 200 for c in chunks)
    assert S.chunk_lines(lines, 100000) == [lines]
    assert S.talking_pairs(items) == [(("SPK_0", "SPK_1"), 2), (("SPK_0", "SPK_2"), 2)]


def test_relations_hints_and_names_from_story() -> None:
    story = S.parse_story(story_text(), LABELS)
    rel = S.speaker_relations(story, LABELS)
    # gia đình: không suy role (không gọi bố là "sếp"); nhóm tuổi tuyệt đối -> tương đối
    assert rel["SPK_0"] == {"age_group": "younger", "gender": "male", "role": None}
    assert rel["SPK_1"] == {"age_group": "peer", "gender": "male", "role": None}
    assert S.hint_term(story, "SPK_1", "SPK_0") == "con" and S.hint_term(story, "SPK_0", "SPK_1") == "bố"
    assert S.self_hint(story, "SPK_1", ["SPK_0", "all"]) == "bố"
    assert S.self_hint(story, "SPK_1", ["SPK_0", "SPK_2"]) is None  # thiếu gợi ý với SPK_2
    work = {"characters": {}, "relations": [{"a": "SPK_0", "b": "SPK_1", "type": "work", "senior": "SPK_1"}]}
    assert S.speaker_relations(work, LABELS)["SPK_1"]["role"] == "superior"
    assert S.speaker_relations(work, LABELS)["SPK_0"]["role"] == "subordinate"
    names = S.display_names(
        {"SPK_0": "Lão Trương", "SPK_1": "Nhân vật 2"},
        {"characters": {"SPK_0": {"name": "Hùng"}, "SPK_1": {"name": "Ông Tư"}}},
    )
    assert names == {"SPK_0": "Lão Trương", "SPK_1": "Ông Tư"}  # tên người dùng đặt được giữ


def test_merge_partials_votes() -> None:
    a = S.clean_story(
        {
            "summary": "Phần một.",
            "era": "modern",
            "characters": {"SPK_0": {"name": "Hùng", "gender": "male"}},
            "relations": [{"a": "SPK_0", "b": "SPK_1", "type": "family", "a_calls_b": "bố"}],
        },
        LABELS,
    )
    b = S.clean_story(
        {
            "summary": "Phần hai.",
            "era": "modern",
            "characters": {"SPK_0": {"gender": "male", "age_group": "teen"}, "SPK_1": {"name": "Tư"}},
            "relations": [
                {"a": "SPK_1", "b": "SPK_0", "type": "family", "a_calls_b": "con", "senior": "SPK_1"}
            ],
        },
        LABELS,
    )
    assert a and b
    merged = S.merge_partials([a, b], LABELS)
    assert merged is not None and merged["summary"] == "Phần một. Phần hai." and merged["era"] == "modern"
    assert (
        merged["characters"]["SPK_0"]["name"] == "Hùng"
        and merged["characters"]["SPK_0"]["age_group"] == "teen"
    )
    [rel] = merged["relations"]
    assert (rel["a"], rel["a_calls_b"], rel["b_calls_a"], rel["senior"]) == ("SPK_0", "bố", "con", "SPK_1")


# ---- ChatTranslator.read_story ----


class FakeChat(ChatTranslator, AdapterBase):
    name = "fake_chat"
    stage = Stage.TRANSLATE

    def __init__(self, replies: list[Any], **kw: Any) -> None:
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


def dialog(n: int) -> list[TranslateItem]:
    return [
        TranslateItem(
            id=i, text=f"Where are you going tonight, number {i}?", max_chars=0, speaker=LABELS[i % 2]
        )
        for i in range(1, n + 1)
    ]


def test_read_story_one_pass() -> None:
    llm = FakeChat([story_text()])
    assert is_story_reader(llm) and is_reviewer(llm)
    events: list[tuple[float, str | None]] = []
    got = llm.read_story(
        dialog(6),
        LABELS,
        "en",
        lambda f, m=None: events.append((f, m)),
        context=TranslateContext(names={"SPK_0": "Lão Trương"}),
    )
    assert got is not None and got["chunks"] == 1 and got["characters"]["SPK_0"]["name"] == "Hùng"
    [msgs] = llm.prompts
    assert "tiếng Anh" in msgs[0]["content"] and '"relations"' in msgs[0]["content"]
    user = msgs[1]["content"]
    assert "[1] SPK_1: Where are you going tonight, number 1?" in user and "[6] SPK_0:" in user
    assert "SPK_0 – SPK_1 (5 lượt)" in user and "SPK_0: Lão Trương" in user
    assert events[0] == (0.0, "Đọc hiểu kịch bản") and events[-1] == (1.0, "Đọc hiểu kịch bản")
    assert 512 <= llm.budgets[0] <= 2048


def test_read_story_bad_json_twice_is_none() -> None:
    llm = FakeChat(["không phải JSON", '{"characters": {}}'])
    assert llm.read_story(dialog(3), LABELS, "zh") is None
    assert len(llm.prompts) == 2 and llm.prompts[1][-1]["role"] == "user"


def lines_for_chunks(n_chunks: int, budget: int = 1000) -> list[TranslateItem]:
    """Kịch bản vừa đúng n_chunks phần với ngân sách budget ký tự."""
    k = 1
    while len(S.chunk_lines([S.transcript_line(it) for it in dialog(k)], budget)) < n_chunks:
        k += 1
    return dialog(k)


def test_read_story_map_reduce_and_rule_merge() -> None:
    parts = [{"summary": f"Phần {k}.", "characters": {"SPK_0": {"name": "Hùng"}}} for k in range(1, 4)]
    replies: list[Any] = [json.dumps(p, ensure_ascii=False) for p in parts]
    replies += ["sai", "vẫn sai"]  # bước gộp hỏng hai lần: gộp theo luật
    llm = FakeChat(replies, story_chunk_chars=1000)
    got = llm.read_story(lines_for_chunks(3), LABELS, "en")
    assert got is not None and got["chunks"] == 3 and len(llm.prompts) == 5
    assert got["summary"] == "Phần 1. Phần 2. Phần 3." and got["characters"]["SPK_0"]["name"] == "Hùng"
    heads = [p[1]["content"] for p in llm.prompts]
    assert [bool(re.search(r"phần \d/3:", h)) for h in heads[:3]] == [True, True, True]
    assert "Phần 1/3:" in heads[3] and "Phần 3/3:" in heads[3]  # gộp ba phần một lượt
    assert "phần 1/3" in llm.prompts[0][0]["content"]


def test_read_story_llm_merge() -> None:
    parts = [json.dumps({"summary": f"Phần {k}.", "characters": {"SPK_0": {"name": "Hùng"}}}) for k in (1, 2)]
    llm = FakeChat([*parts, story_text()], story_chunk_chars=1000)
    got = llm.read_story(lines_for_chunks(2), LABELS, "en")
    assert got is not None and got["chunks"] == 2 and got["summary"] == STORY_JSON["summary"]


# ---- story trong prompt và gợi ý xưng hô ----


def test_story_block_in_prompts() -> None:
    story = S.parse_story(story_text(), LABELS)
    ctx = TranslateContext(names={"SPK_0": "Hùng", "SPK_1": "Ông Tư"}, story=story)
    it = TranslateItem(
        id=3,
        text="Where are you going?",
        max_chars=40,
        speaker="SPK_0",
        addressee="SPK_1",
        address_term="bố",
        self_term="con",
    )
    text = P.translate_messages([it], "en", [], ctx)[1]["content"]
    assert (
        "Bối cảnh phim" in text
        and "thời đại hiện đại" in text
        and "Nhân vật Hùng (SPK_0): nam, thanh niên" in text
    )
    assert "Quan hệ Ông Tư và Hùng: gia đình (cha con); vai trên: Ông Tư" in text
    assert "gọi Hùng là" not in text  # khi dịch, ma trận là chuẩn: không kèm gợi ý
    terms = P.term_messages(
        {("SPK_1", "SPK_0"): ["Hey"]}, {("SPK_1", "SPK_0"): 1}, {"SPK_0": {}, "SPK_1": {}}, ctx
    )[1]["content"]
    assert "Ông Tư gọi Hùng là “con”, tự xưng “bố”" in terms and 'khoá "self"' in terms
    assert "Bối cảnh phim" in P.addressee_messages([it], LABELS, "en", ctx)[1]["content"]
    assert P.story_block(TranslateContext()) == []


def addressee_reply(messages: list[dict[str, str]]) -> str:
    speakers = dict(re.findall(r"^\[(\d+)\] (SPK_\d+)", messages[1]["content"], re.M))
    return json.dumps({i: ("SPK_1" if spk == "SPK_0" else "SPK_0") for i, spk in speakers.items()})


def test_chat_suggest_address_uses_story_instead_of_relation_pass() -> None:
    story = S.parse_story(story_text(), LABELS)
    llm = FakeChat(
        [
            addressee_reply,
            '{"SPK_1->SPK_0": "con", "SPK_0->SPK_1": "bố", "self": {"SPK_1": "bố", "SPK_0": "con"}}',
        ]
    )
    res = llm.suggest_address(
        dialog(6),
        LABELS,
        "en",
        lambda f, m=None: None,
        context=TranslateContext(window=8, story=story, names={"SPK_0": "Hùng", "SPK_1": "Ông Tư"}),
    )
    assert len(llm.prompts) == 2  # không có lượt hỏi quan hệ
    assert res.relation["SPK_1"] == {"age_group": "peer", "gender": "male", "role": None}
    assert res.terms == {("SPK_1", "SPK_0"): "con", ("SPK_0", "SPK_1"): "bố"}
    assert res.self_terms == {"SPK_1": "bố", "SPK_0": "con"}
    assert (
        "Bối cảnh phim" in llm.prompts[0][1]["content"]
        and "gọi Hùng là “con”" in llm.prompts[1][1]["content"]
    )


def test_rules_use_story_hints_and_gender() -> None:
    story = S.parse_story(story_text(), LABELS)
    segs = [
        {"id": i, "start": float(i), "speaker": LABELS[i % 2], "text": "Where are you going?"}
        for i in range(1, 5)
    ]
    speakers = {
        "SPK_0": {"name": "SPK_0", "gender": "female"},
        "SPK_1": {"name": "Nhân vật 2", "gender": None},
    }
    out = A.suggest_address(None, segs, speakers, "en", story=story)
    cells = {(c["from"], c["to"]): c["term"] for c in out["cells"]}
    assert cells[("SPK_1", "SPK_0")] == "con" and cells[("SPK_0", "SPK_1")] == "bố"
    assert out["self_terms"] == {"SPK_0": "con", "SPK_1": "bố"}
    assert out["relation"]["SPK_0"]["gender"] == "male"  # ngữ cảnh thắng cao độ giọng
    # không có story: như cũ
    plain = A.suggest_address(None, segs, speakers, "en")
    assert (
        plain["self_terms"] == {"SPK_0": "tôi", "SPK_1": "tôi"}
        and plain["relation"]["SPK_0"]["gender"] == "female"
    )
    # LLM gợi ý đại từ chỉ để gọi làm tự xưng ("mày"): bỏ, lùi về gợi ý của story; context có story và tên
    llm = FakeSuggester(
        AddressSuggestion(addressee={}, relation={}, terms={}, self_terms={"SPK_0": "mày", "SPK_1": "ta"})
    )
    got = A.suggest_address(llm, segs, speakers, "en", story=story)
    assert got["self_terms"] == {"SPK_0": "con", "SPK_1": "ta"}
    ctx = llm.calls[0]["context"]
    assert ctx.story is not None and ctx.names["SPK_1"] == "Nhân vật 2" and ctx.names["SPK_0"] == "Hùng"


# ---- khâu translate: đọc, ghi, dùng lại story ----


def register_llm_fake(rec: dict[str, Any]) -> type:
    """Adapter dịch giả "fakellm" có read_story và review (như ChatTranslator) ghi lại mọi lời gọi."""
    rec.setdefault("loads", 0)
    rec.setdefault("unloads", 0)
    for key in ("translate", "contexts", "read_story", "review"):
        rec.setdefault(key, [])

    @register(Stage.TRANSLATE, "fakellm", venv="core")
    class FakeLLMAdapter(AdapterBase):
        def __init__(self) -> None:
            self.capabilities = TranslateCapabilities(
                languages=frozenset({"en", "zh"}),
                uses_context=True,
                uses_address=True,
                respects_max_chars=True,
            )

        def load(self) -> None:
            rec["loads"] += 1

        def unload(self) -> None:
            rec["unloads"] += 1

        def translate(
            self,
            items: Sequence[TranslateItem],
            src_lang: str,
            glossary: Any,
            prog: Any,
            *,
            context: TranslateContext | None = None,
        ) -> list[str]:
            rec["translate"].append([it.id for it in items])
            rec["contexts"].append(context)
            return [
                f"{(it.address_term or 'này').capitalize()} đi đâu thế {it.id}, nói mau lên nào?"
                for it in items
            ]

        def read_story(
            self,
            items: Sequence[TranslateItem],
            speakers: Sequence[str],
            src_lang: str,
            prog: Any,
            *,
            context: TranslateContext | None = None,
        ) -> dict[str, Any] | None:
            rec["read_story"].append({"ids": [it.id for it in items], "speakers": list(speakers)})
            if rec.get("story_error"):
                raise RuntimeError("API sập")
            return rec.get("story")

        def review(
            self,
            items: Sequence[TranslateItem],
            current_vi: Sequence[str | None],
            src_lang: str,
            prog: Any,
            *,
            context: TranslateContext | None = None,
            fixed: Any = (),
        ) -> list[dict[str, Any]]:
            rec["review"].append(
                {
                    "ids": [it.id for it in items],
                    "fixed": set(fixed),
                    "context": context,
                    "vi": list(current_vi),
                    "items": list(items),
                }
            )
            if rec.get("review_error"):
                raise RuntimeError("API sập")
            fn = rec.get("corrections")
            return list(fn(items, current_vi) if callable(fn) else fn or [])

    return FakeLLMAdapter


@pytest.fixture
def llm_fake(registry_sandbox: Any) -> dict[str, Any]:
    rec: dict[str, Any] = {"story": dict(STORY_JSON)}
    register_llm_fake(rec)
    return rec


def run_stage(jd: Path, cfg: dict[str, Any]) -> progress.MemoryChannel:
    ch = progress.MemoryChannel("translate")
    progress.set_current(ch)
    try:
        translate_stage.run(jd, cfg, ch)
    finally:
        progress.set_current(None)
    return ch


def test_stage_reads_story_once_and_feeds_prompts(
    tmp_path: Path, pipeline_cfg: dict[str, Any], llm_fake: dict[str, Any]
) -> None:
    jd = write_job(tmp_path, build_job(4))
    cfg = make_cfg(pipeline_cfg, jd, stage_over=stage_over("fakellm"))
    ch = run_stage(jd, cfg)
    job = jobfile.load(jd, validate=True)
    story = job["story"]
    assert story["adapter"] == "fakellm" and story["fingerprint"] == S.story_fingerprint(job)
    assert story["characters"]["SPK_0"]["name"] == "Hùng" and story["chunks"] == 1
    assert llm_fake["read_story"] == [{"ids": [1, 2, 3, 4], "speakers": ["SPK_0", "SPK_1"]}]
    ctx = llm_fake["contexts"][0]
    assert ctx.story is not None and ctx.story["summary"] == STORY_JSON["summary"]
    assert ctx.names == {"SPK_0": "Lão Trương", "SPK_1": "Nhân vật 2"}  # story không có tên cho SPK_1
    metrics = [e for e in ch.of("metrics") if "story" in e]
    assert metrics[0]["story"] == "computed" and metrics[0]["story_characters"] == 2
    steps = [(e["progress"], e["message"]) for e in ch.of("progress")]
    assert steps[0] == (0.0, "Đọc hiểu kịch bản") and (0.04, "Dịch lời thoại sang tiếng Việt") in steps
    # chạy lại, câu stale: dùng lại story, không gọi read_story
    with jobfile.edit(jd) as j:
        j["segments"][0]["translation"]["stale"] = True
    ch = run_stage(jd, cfg)
    assert len(llm_fake["read_story"]) == 1 and len(llm_fake["translate"]) >= 2
    assert [e["story"] for e in ch.of("metrics") if "story" in e] == ["reused"]
    assert llm_fake["contexts"][-1].story["fingerprint"] == story["fingerprint"]
    # đổi câu gốc (và câu đó cần dịch lại): story cũ, đọc lại
    with jobfile.edit(jd) as j:
        j["segments"][1].update(
            text="Where are you going now?", translation={"stale": True, "matrix_version": 1}
        )
    run_stage(jd, cfg)
    assert len(llm_fake["read_story"]) == 2
    assert jobfile.load(jd)["story"]["fingerprint"] != story["fingerprint"]


def test_stage_story_failure_is_not_fatal(
    tmp_path: Path, pipeline_cfg: dict[str, Any], llm_fake: dict[str, Any]
) -> None:
    llm_fake["story_error"] = True
    jd = write_job(tmp_path, build_job(2))
    ch = run_stage(jd, make_cfg(pipeline_cfg, jd, stage_over=stage_over("fakellm")))
    job = jobfile.load(jd, validate=True)
    assert "story" not in job and all(s["vi"] for s in job["segments"])
    assert [e["story"] for e in ch.of("metrics") if "story" in e] == ["failed"]
    assert llm_fake["contexts"][0].story is None


def test_stale_story_dropped_when_nothing_reads_it(
    tmp_path: Path, pipeline_cfg: dict[str, Any], llm_fake: dict[str, Any]
) -> None:
    job = build_job(2)
    for s in job["segments"]:
        s.update(vi="Anh đi đâu thế?", translation={"stale": False, "matrix_version": 1, "reviewed": True})
    job["story"] = {
        "version": 1,
        "fingerprint": "cu",
        "summary": "Phim cũ",
        "characters": {},
        "relations": [],
    }
    jd = write_job(tmp_path, job)
    run_stage(jd, make_cfg(pipeline_cfg, jd, stage_over=stage_over("fakellm")))
    out = jobfile.load(jd, validate=True)
    assert out["story"] is None and llm_fake["loads"] == 0 and llm_fake["read_story"] == []


def test_story_disabled_by_config(
    tmp_path: Path, pipeline_cfg: dict[str, Any], llm_fake: dict[str, Any]
) -> None:
    jd = write_job(tmp_path, build_job(2))
    over = {**stage_over("fakellm"), "story": {"enabled": False}}
    run_stage(jd, make_cfg(pipeline_cfg, jd, stage_over=over))
    assert llm_fake["read_story"] == [] and "story" not in jobfile.load(jd)
    assert translate_stage.story_enabled({"stages": {"translate": {"story": False}}}) is False
    assert translate_stage.story_enabled({"stages": {"translate": {}}}) is True


def test_address_suggest_task_reads_story_with_mock(
    tmp_path: Path, pipeline_cfg: dict[str, Any], load_fixture: Any
) -> None:
    jd = write_job(tmp_path, load_fixture("job_7k2m9qxa_after_diarize"))
    ch = progress.MemoryChannel("translate")
    first = translate_stage.run_task(
        "address_suggest", jd, make_cfg(pipeline_cfg, jd, "address_suggest"), [], ch
    )
    assert first["story"] == "computed"
    messages = [e["message"] for e in ch.of("progress")]
    assert messages[0] == "Đọc hiểu kịch bản" and messages[-1] == "Gợi ý cách xưng hô"
    fractions = [e["progress"] for e in ch.of("progress")]
    assert fractions == sorted(fractions)
    again = translate_stage.run_task(
        "address_suggest", jd, make_cfg(pipeline_cfg, jd, "address_suggest"), [], progress.MemoryChannel()
    )
    assert again["story"] == "reused"
    jobfile.load(jd, validate=True)
