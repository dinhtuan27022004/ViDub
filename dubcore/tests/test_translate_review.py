"""LLM soát lại bản dịch (docs/adr/1012): đọc câu trả lời soát, kiểm từng bản sửa (chữ Hán, chép prompt, độ
dài, xưng hô, thuật ngữ), cửa sổ soát, ChatTranslator.review, adapter mock, và bước soát của khâu
translate (câu sửa tay và câu giữ tiếng gốc không bị đụng, ghi translation.reviewed/review, cờ tính lại,
số liệu, chạy lại không soát lại, tắt bằng cấu hình, adapter lỗi không làm hỏng khâu)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Sequence

import pytest
from test_translate_stage import build_job, make_cfg, stage_over, write_job
from test_translate_story import STORY_JSON, FakeChat, register_llm_fake, run_stage

from dubcore.adapters.mock.translate import MockTranslator
from dubcore.core import jobfile, progress
from dubcore.core.interfaces import AdapterBase, Stage, TranslateCapabilities, TranslateItem
from dubcore.core.registry import register
from dubcore.translate import prompts as P
from dubcore.translate import review as R
from dubcore.translate import stage as translate_stage
from dubcore.translate.address import other_terms_for
from dubcore.translate.api import AddressCtx, TranslateContext, build_address_ctx
from dubcore.translate.budget import count_syllables

# ---- đọc câu trả lời ----


def test_parse_review_forms() -> None:
    text = (
        '```json\n{"corrections": [{"id": 12, "category": "sai xưng hô", "vi": "\\"Ông đi đâu?\\"", '
        '"note": "gọi sai"}, {"id": "seg_00013", "category": "Grammar", "vi": "Đi thôi."}, '
        '{"id": 99, "vi": "x"}, {"id": 12, "vi": "lặp"}, {"id": 14, "vi": "  "}]}\n```'
    )
    assert R.parse_review(text, [12, 13, 14]) == [
        {"id": 12, "vi": "Ông đi đâu?", "category": "address", "note": "gọi sai"},
        {"id": 13, "vi": "Đi thôi.", "category": "naturalness", "note": None},
    ]
    assert R.parse_review('{"corrections": []}', [1]) == []
    assert R.parse_review('[{"id": 1, "vi": "Thôi.", "category": "omission"}]', [1]) == [
        {"id": 1, "vi": "Thôi.", "category": "omission", "note": None}
    ]
    assert R.parse_review('{"1": {"vi": "Thôi.", "category": "sai nghĩa"}, "2": "Đi."}', [1, 2]) == [
        {"id": 1, "vi": "Thôi.", "category": "meaning", "note": None},
        {"id": 2, "vi": "Đi.", "category": "naturalness", "note": None},
    ]


@pytest.mark.parametrize("text", ["không có lỗi", '{"result": "ok"}', '"chuỗi"', ""])
def test_parse_review_malformed_is_none(text: str) -> None:
    assert R.parse_review(text, [1, 2]) is None


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("meaning", "meaning"),
        ("Sai nghĩa", "meaning"),
        ("pronoun", "address"),
        ("xưng hô", "address"),
        ("missing info", "omission"),
        ("sót ý", "omission"),
        ("proper name", "terminology"),
        ("thuật ngữ", "terminology"),
        ("không tự nhiên", "naturalness"),
        ("???", "naturalness"),
        (None, "naturalness"),
    ],
)
def test_normalize_category(raw: Any, code: str) -> None:
    assert R.normalize_category(raw) == code


# ---- kiểm bản sửa ----

SEG = {"id": 3, "text": "Where are you going?", "vi_min_syllables": 4, "vi_max_syllables": 8}
CTX = AddressCtx(speaker="SPK_0", addressee="SPK_1", term="anh", self_term="tôi")
OTHER = other_terms_for({"cells": [{"from": "SPK_1", "to": "SPK_0", "term": "ông"}]})


@pytest.mark.parametrize(
    ("new", "reason"),
    [
        ("", "empty"),
        ("Anh đi đâu 你?", "han"),
        ("<GIỮ>", "keep_marker"),
        ("Người nói: Lão Trương (tự xưng: tôi)", "echo"),
        ("Lời Việt (6 âm tiết): Anh đi đâu vậy?", "echo"),
        ("  Anh định đi  đâu thế? ", "unchanged"),
        ("Anh định đi đâu vào giờ khuya khoắt này thế hả?", "too_long"),
        ("Đi đâu?", "too_short"),
        ("Cậu định đi đâu thế?", "address"),
        ("Anh đi đâu thế, Trương?", "glossary"),
        ("Anh định đi đâu vậy?", None),
    ],
)
def test_validate_correction(new: str, reason: str | None) -> None:
    old = "Anh định đi đâu thế?"
    glossary = [("going", "Lão Trương đi")] if reason == "glossary" else []
    old_g = "Anh định đi đâu thế, Lão Trương đi?" if reason == "glossary" else old
    assert R.validate_correction(SEG, old_g, new, CTX, OTHER, "en", glossary) == reason


def test_validate_correction_not_worse_rules() -> None:
    long_old = "Anh định đi đâu vào giờ khuya khoắt này hả?"  # 10 âm tiết, vượt 8
    assert R.validate_correction(SEG, long_old, "Anh định đi đâu vào giờ này hả?", CTX, OTHER, "en") is None
    assert (
        R.validate_correction(SEG, "Đi đâu?", "Đi đâu thế?", CTX, OTHER, "en") is None
    )  # vẫn ngắn mà dài hơn
    wrong_old = "Cậu đi đâu thế?"  # bản cũ đã lệch: bản sửa lệch vẫn nhận
    assert R.validate_correction(SEG, wrong_old, "Mày đi đâu vậy?", CTX, OTHER, "en") is None
    assert (
        R.validate_correction(
            {"id": 1, "text": "Go."}, "Đi.", "Đi đi mà, đi nhanh lên nào bạn ơi.", None, OTHER, "en"
        )
        is None
    )  # câu chưa có ngân sách: không xét độ dài


def test_review_settings_and_windows() -> None:
    assert R.review_settings({}) == R.ReviewSettings(True, 25, 3)
    assert R.review_settings({"stages": {"translate": {"review": False}}}).enabled is False
    got = R.review_settings(
        {"stages": {"translate": {"review": {"enabled": True, "window": 10, "context_lines": 0}}}}
    )
    assert got == R.ReviewSettings(True, 10, 0)
    segs = [{"id": i, "vi": "Đi." if i not in (3, 4, 5, 6) else None} for i in range(1, 9)]
    segs[0]["vi_edited"] = True
    assert R.review_windows(segs, 2) == [(0, 2), (6, 8)]
    segs[1]["translation"] = {"reviewed": True}
    assert R.review_windows(segs, 2) == [(6, 8)]


# ---- ChatTranslator.review và adapter mock ----


def window_items() -> list[TranslateItem]:
    out = []
    for i in (1, 2, 3):
        it = TranslateItem(
            id=i,
            text=f"Where are you going {i}?",
            max_chars=40,
            speaker="SPK_0",
            addressee="SPK_1",
            address_term="anh",
            self_term="tôi",
        )
        it.min_syllables, it.max_syllables = 4, 9
        out.append(it)
    return out


def test_chat_review_prompt_and_answer() -> None:
    llm = FakeChat(
        [
            "tôi thấy ổn",
            '{"corrections": [{"id": 2, "category": "meaning", "vi": "Anh đi đâu?"},'
            ' {"id": 1, "vi": "Sửa câu khoá."}]}',
        ]
    )
    ctx = TranslateContext(
        names={"SPK_0": "Hùng", "SPK_1": "Mai"},
        story={"summary": "Hai người cãi nhau."},
        glossary=[("going", "đi")],
    )
    got = llm.review(
        window_items(), ["Anh đi đâu thế?", "Anh đi đâu thế nhỉ?", None], "en", context=ctx, fixed={1}
    )
    assert got == [{"id": 2, "vi": "Anh đi đâu?", "category": "meaning", "note": None}]
    system, user = llm.prompts[0][0]["content"], llm.prompts[0][1]["content"]
    assert '"corrections"' in system and "naturalness" in system and "tiếng Anh" in system
    assert "[1] (không sửa) Người nói: Hùng" in user and "[2] Người nói: Hùng (tự xưng: tôi)" in user
    assert "Lời Việt (5 âm tiết): Anh đi đâu thế nhỉ?" in user and "Lời Việt: (giữ tiếng gốc" in user
    assert "Bối cảnh phim" in user and "- going → đi" in user and "Chỉ được sửa các câu: 2, 3." in user
    assert len(llm.prompts) == 2  # JSON sai: hỏi lại một lần
    assert FakeChat(["sai", "vẫn sai"]).review(window_items(), ["a", "b", "c"], "en") == []
    assert FakeChat([]).review(window_items(), ["a", "b", "c"], "en", fixed={1, 2, 3}) == []


def test_mock_review_is_deterministic() -> None:
    mock = MockTranslator()
    mock.load()
    items = [
        TranslateItem(id=i, text=f"Line number {i}.", max_chars=40, speaker="SPK_0") for i in range(1, 13)
    ]
    vi = [f"Chuyện này nói thật đi {i}." for i in range(1, 13)]
    first = mock.review(items, vi, "en", fixed={1})
    assert first == mock.review(items, vi, "en", fixed={1}) and first
    assert all(p["vi"].endswith(" nhé.") and p["category"] == "naturalness" and p["id"] != 1 for p in first)
    story = mock.read_story(items, ["SPK_0"], "en")
    assert story is not None and story["characters"]["SPK_0"]["description"] == "Nói 12 câu trong đoạn phim."


# ---- bước soát của khâu translate ----

MEANING = "Anh định đi đâu vậy hả, nói mau lên đi nào?"  # 11 âm tiết, có "anh"
TOO_LONG = "Ông định đi đâu vào lúc khuya khoắt thế này hả, nói mau cho tôi nghe đi nào?"


def corrections(items: Sequence[TranslateItem], current: Sequence[str | None]) -> list[dict[str, Any]]:
    vi = {it.id: v for it, v in zip(items, current)}
    return [
        {"id": 1, "category": "meaning", "vi": "Sửa câu người dùng."},  # câu sửa tay: không đụng
        {"id": 3, "category": "meaning", "vi": MEANING, "note": "Dịch sai ý câu gốc."},
        {"id": 4, "category": "omission", "vi": TOO_LONG, "note": "Thiếu ý."},
        {"id": 5, "category": "naturalness", "vi": "Anh đi đâu 你?"},
        {"id": 6, "category": "address", "vi": "Cậu đi đâu thế 6, nói mau lên nào?"},
        {"id": 7, "category": "naturalness", "vi": "Người nói: Lão Trương"},
        {"id": 8, "category": "naturalness", "vi": f"  {vi[8]} "},
        {"id": 99, "category": "meaning", "vi": "Câu lạ."},
    ]


def review_job_fixture(tmp_path: Path) -> Path:
    job = build_job(8)
    segs = job["segments"]
    segs[0].update(vi="Mày đi đâu đấy?", vi_edited=True)
    segs[1].update(vi=None, keep_original=True, keep_original_by="user")
    segs[2]["tts"] = {"audio": "tts/3.wav", "duration": 2.0}
    return write_job(tmp_path, job)


def test_stage_review_applies_and_records(
    tmp_path: Path, pipeline_cfg: dict[str, Any], registry_sandbox: Any
) -> None:
    rec: dict[str, Any] = {"story": dict(STORY_JSON), "corrections": corrections}
    register_llm_fake(rec)
    jd = review_job_fixture(tmp_path)
    ch = run_stage(jd, make_cfg(pipeline_cfg, jd, stage_over=stage_over("fakellm")))
    job = jobfile.load(jd, validate=True)
    by_id = jobfile.segment_map(job)
    [call] = rec["review"]
    assert call["ids"] == list(range(1, 9)) and call["fixed"] == {1, 2}
    assert call["context"].story is not None and call["context"].story["summary"] == STORY_JSON["summary"]
    assert [it.address_term for it in call["items"]][2:4] == ["anh", "ông"]
    assert call["items"][2].max_syllables == by_id[3]["vi_max_syllables"]
    # câu sửa tay, câu giữ tiếng gốc: không đổi, không đánh dấu đã soát
    assert by_id[1]["vi"] == "Mày đi đâu đấy?" and "reviewed" not in (by_id[1].get("translation") or {})
    assert by_id[2]["vi"] is None and "reviewed" not in (by_id[2].get("translation") or {})
    # sửa được nhận
    s3 = by_id[3]
    assert s3["vi"] == MEANING and s3["vi_edited"] is False and s3["tts_stale"] is True
    assert s3["translation"]["reviewed"] is True and s3["translation"]["review"] == {
        "category": "meaning",
        "applied": True,
        "previous_vi": "Anh đi đâu thế 3, nói mau lên nào?",
        "suggested_vi": None,
        "reject_reason": None,
        "note": "Dịch sai ý câu gốc.",
    }
    assert s3["flags"]["address_mismatch"] is False
    assert s3["flags"]["too_long"] is (count_syllables(MEANING) > s3["vi_max_syllables"])
    # từ chối có ghi: quá dài, lệch xưng hô
    s4, s6 = by_id[4], by_id[6]
    assert s4["vi"] == "Ông đi đâu thế 4, nói mau lên nào?"
    assert (
        s4["translation"]["review"]["applied"] is False
        and s4["translation"]["review"]["reject_reason"] == "too_long"
        and s4["translation"]["review"]["suggested_vi"] == TOO_LONG
    )
    assert s6["translation"]["review"]["reject_reason"] == "address" and s6["vi"].startswith("Ông")
    # từ chối lặng lẽ: chữ Hán, chép prompt, trùng lời cũ
    for sid in (5, 7, 8):
        assert by_id[sid]["translation"]["reviewed"] is True and "review" not in by_id[sid]["translation"]
    metrics = next(e for e in ch.of("metrics") if "review_applied" in e)
    assert metrics["review_applied"] == 1 and metrics["review_applied_by_category"] == {"meaning": 1}
    assert metrics["review_rejected_by_reason"] == {
        "too_long": 1,
        "han": 1,
        "address": 1,
        "echo": 1,
        "unchanged": 1,
    }
    assert metrics["review_lines"] == 6 and metrics["review_windows"] == 1 and metrics["review_errors"] == 0
    steps = [(e["progress"], e["message"]) for e in ch.of("progress")]
    assert (0.75, "Soát lại bản dịch") in steps and steps[-1] == (1.0, "Soát lại bản dịch")
    assert "Đã soát 6/6 câu" in [m for _, m in steps]
    assert [p for p, _ in steps] == sorted(p for p, _ in steps)
    # chạy lại: không còn câu cần soát, kết quả soát được giữ qua bước áp xưng hô
    run_stage(jd, make_cfg(pipeline_cfg, jd, stage_over=stage_over("fakellm")))
    assert len(rec["review"]) == 1
    again = jobfile.segment_map(jobfile.load(jd, validate=True))
    assert again[3]["translation"] == s3["translation"] and again[4]["translation"] == s4["translation"]


def test_stage_review_window_and_context(
    tmp_path: Path, pipeline_cfg: dict[str, Any], registry_sandbox: Any
) -> None:
    rec: dict[str, Any] = {"story": None}
    register_llm_fake(rec)
    jd = write_job(tmp_path, build_job(7))
    over = {**stage_over("fakellm"), "review": {"enabled": True, "window": 3, "context_lines": 1}}
    run_stage(jd, make_cfg(pipeline_cfg, jd, stage_over=over))
    assert [c["ids"] for c in rec["review"]] == [[1, 2, 3], [4, 5, 6], [7]]
    ctx = rec["review"][1]["context"]
    assert [ln["id"] for ln in ctx.before] == [3] and [ln["id"] for ln in ctx.after] == [7]
    assert ctx.before[0]["vi"] and ctx.story is None
    assert all(s["translation"]["reviewed"] for s in jobfile.load(jd)["segments"])


def test_stage_review_disabled_or_unsupported(
    tmp_path: Path, pipeline_cfg: dict[str, Any], registry_sandbox: Any
) -> None:
    rec: dict[str, Any] = {"story": None}
    register_llm_fake(rec)

    @register(Stage.TRANSLATE, "fake", venv="core")
    class PlainContextFake(AdapterBase):
        """Có ngữ cảnh, không có read_story hay review (như nllb200 về mặt LLM)."""

        def __init__(self) -> None:
            self.capabilities = TranslateCapabilities(
                languages=frozenset({"en", "zh"}),
                uses_context=True,
                uses_address=True,
                respects_max_chars=True,
            )

        def load(self) -> None: ...

        def unload(self) -> None: ...

        def translate(
            self,
            items: Sequence[TranslateItem],
            src_lang: str,
            glossary: Any,
            prog: Any,
            *,
            context: TranslateContext | None = None,
        ) -> list[str]:
            return [
                f"{(it.address_term or 'này').capitalize()} đi đâu thế {it.id}, nói mau lên nào?"
                for it in items
            ]

    jd = write_job(tmp_path, build_job(2))
    over = {**stage_over("fakellm"), "review": {"enabled": False}}
    ch = run_stage(jd, make_cfg(pipeline_cfg, jd, stage_over=over))
    assert rec["review"] == [] and not any(
        "reviewed" in s["translation"] for s in jobfile.load(jd)["segments"]
    )
    steps = [(e["progress"], e["message"]) for e in ch.of("progress")]
    assert (0.8, "Áp cách xưng hô vào từng câu") in steps and steps[-1] == (1.0, "Kiểm tra độ dài câu")
    # adapter không có review (như nllb200): bỏ qua, chặng tiến độ như cũ
    jd2 = write_job(tmp_path, build_job(2), "job_2b7q4c9k")
    ch = run_stage(jd2, make_cfg(pipeline_cfg, jd2, stage_over=stage_over("fake")))
    steps = [(e["progress"], e["message"]) for e in ch.of("progress")]
    assert steps[0] == (0.0, "Dịch lời thoại sang tiếng Việt") and steps[-1] == (1.0, "Kiểm tra độ dài câu")
    out = jobfile.load(jd2, validate=True)
    assert "story" not in out and not any("reviewed" in s["translation"] for s in out["segments"])


def test_stage_review_error_is_not_fatal(
    tmp_path: Path, pipeline_cfg: dict[str, Any], registry_sandbox: Any
) -> None:
    rec: dict[str, Any] = {"story": None, "review_error": True}
    register_llm_fake(rec)
    jd = write_job(tmp_path, build_job(30))
    ch = run_stage(jd, make_cfg(pipeline_cfg, jd, stage_over=stage_over("fakellm")))
    out = jobfile.load(jd, validate=True)
    assert len(rec["review"]) == 1  # dừng ở cửa sổ đầu, không thử tiếp
    assert all(s["vi"] and not s["translation"].get("reviewed") for s in out["segments"])
    metrics = next(e for e in ch.of("metrics") if "review_errors" in e)
    assert metrics["review_errors"] == 1 and ch.of("progress")[-1]["progress"] == 1.0
    assert rec["unloads"] == rec["loads"] == 1
    # lần chạy sau soát lại các câu chưa soát
    rec["review_error"] = False
    run_stage(jd, make_cfg(pipeline_cfg, jd, stage_over=stage_over("fakellm")))
    assert all(s["translation"].get("reviewed") for s in jobfile.load(jd)["segments"])


def test_stage_review_only_reviews_new_lines(
    tmp_path: Path, pipeline_cfg: dict[str, Any], registry_sandbox: Any
) -> None:
    """Câu đã dịch mà chưa soát (job cũ) cũng được soát dù không phải dịch lại câu nào."""
    rec: dict[str, Any] = {"story": None}
    register_llm_fake(rec)
    job = build_job(3)
    for s in job["segments"]:
        s.update(
            vi=f"Anh đi đâu thế {s['id']}, nói mau lên nào?",
            translation={"stale": False, "matrix_version": 1},
        )
    job["segments"][0]["translation"]["reviewed"] = True
    jd = write_job(tmp_path, job)
    run_stage(jd, make_cfg(pipeline_cfg, jd, stage_over=stage_over("fakellm")))
    assert rec["translate"] == [] and rec["loads"] == 1
    [call] = rec["review"]
    assert call["fixed"] == {1}


def test_review_prompt_echo_guard() -> None:
    assert P.looks_like_echo("Lời Việt: Anh đi đâu?") and P.looks_like_echo("[3] (không sửa) Người nói")
    assert not P.looks_like_echo("Anh nói lời Việt hay quá.")


def test_mock_stage_review_end_to_end(
    tmp_path: Path, pipeline_cfg: dict[str, Any], load_fixture: Any
) -> None:
    """Profile dev: mock đọc hiểu kịch bản và soát lại; mọi câu đã soát, bản sửa hợp lệ hay bị từ chối đều có
    dấu vết, job.json hợp lệ."""
    job = load_fixture("job_7k2m9qxa_after_translate")
    for s in job["segments"]:
        s["vi"], s["vi_max_chars"] = None, None
        s.pop("translation"), s.pop("flags")
    jd = write_job(tmp_path, job)
    run_stage(jd, make_cfg(pipeline_cfg, jd))
    out = jobfile.load(jd, validate=True)
    address = build_address_ctx(out)
    for s in out["segments"]:
        assert s["translation"]["reviewed"] is True
        review = s["translation"].get("review")
        if review and review["applied"]:
            assert s["vi"].endswith(" nhé.") and review["previous_vi"] + "" != s["vi"]
            assert count_syllables(s["vi"]) <= s["vi_max_syllables"]
        assert address[s["id"]]
    assert json.dumps(out["story"], ensure_ascii=False)


def test_retranslate_uses_story_and_resets_review(
    tmp_path: Path, pipeline_cfg: dict[str, Any], registry_sandbox: Any
) -> None:
    """retranslate đưa story vào ngữ cảnh; bản dịch mới chưa được soát."""
    rec: dict[str, Any] = {"story": dict(STORY_JSON)}
    register_llm_fake(rec)
    jd = write_job(tmp_path, build_job(3))
    run_stage(jd, make_cfg(pipeline_cfg, jd, stage_over=stage_over("fakellm")))
    assert jobfile.segment_map(jobfile.load(jd))[2]["translation"]["reviewed"] is True
    with jobfile.edit(jd) as j:
        j["task_params"] = {"seg_00002": {"task_id": "task_r4d8w2nc", "hint": None}}
    cfg = make_cfg(pipeline_cfg, jd, "retranslate", stage_over=stage_over("fakellm"))
    translate_stage.run_task("retranslate", jd, cfg, ["seg_00002"], progress.MemoryChannel())
    assert rec["contexts"][-1].story["summary"] == STORY_JSON["summary"]
    s2 = jobfile.segment_map(jobfile.load(jd, validate=True))[2]
    assert "reviewed" not in s2["translation"] and "review" not in s2["translation"]


def test_shorten_drops_stale_review_keeps_reviewed(
    tmp_path: Path, pipeline_cfg: dict[str, Any], load_fixture: Any
) -> None:
    job = load_fixture("job_7k2m9qxa_after_translate")
    seg = job["segments"][0]
    seg["vi"] = "Sao giờ này anh mới chịu tới đây vậy hả, tôi đợi mãi?"
    seg["translation"] = {
        "stale": False,
        "matrix_version": 2,
        "reviewed": True,
        "review": {
            "category": "meaning",
            "applied": True,
            "previous_vi": "Cũ.",
            "suggested_vi": None,
            "reject_reason": None,
            "note": None,
        },
    }
    job["task_params"] = {"seg_00012": {"task_id": "task_s7h2k5qd", "max_syllables": 9}}
    jd = write_job(tmp_path, job)
    out = translate_stage.run_task(
        "shorten", jd, make_cfg(pipeline_cfg, jd, "shorten"), ["seg_00012"], progress.MemoryChannel()
    )
    assert out.done == ["seg_00012"]
    s = jobfile.load(jd, validate=True)["segments"][0]
    assert s["vi"] != seg["vi"] and s["translation"] == {
        "stale": False,
        "matrix_version": 2,
        "reviewed": True,
    }


# ---- bản sửa đúng nghĩa mà quá dài: rút gọn cho vừa (docs/adr/1024) ----


class _Shortener:
    def __init__(self, out: Sequence[str]) -> None:
        self.out = list(out)
        self.calls: list[tuple[list[int], list[str]]] = []

    def shorten(self, items: Sequence[TranslateItem], current: Sequence[str], prog: Any,
                **kw: Any) -> list[str]:
        self.calls.append(([it.id for it in items], list(current)))
        return self.out[: len(items)]


def _fit(tr: Any, proposals: dict[int, Any]) -> int:
    segs = {3: SEG, 4: {**SEG, "id": 4}}
    items = {i: TranslateItem(id=i, text="Where are you going?", max_chars=0, max_syllables=8) for i in segs}
    editable = {3: "Anh định đi đâu thế?", 4: "Anh định đi đâu thế?"}
    return R.fit_long_proposals(tr, proposals, segs, editable, items, {3: CTX, 4: CTX}, OTHER, "en", [],
                                TranslateContext(), True)


def test_fit_long_proposals_shortens_meaning_fixes_only() -> None:
    long_fix = "Anh định đi đâu vào giờ khuya khoắt này thế hả?"
    tr = _Shortener(["Khuya rồi anh đi đâu?"])
    proposals: dict[int, Any] = {3: {"id": 3, "category": "omission", "vi": long_fix, "note": "Thiếu ý."},
                                 4: {"id": 4, "category": "naturalness", "vi": long_fix}}
    assert _fit(tr, proposals) == 1
    assert tr.calls == [([3], [long_fix])]                   # câu "chưa tự nhiên" quá dài: không rút gọn
    assert proposals[3]["vi"] == "Khuya rồi anh đi đâu?" and proposals[3]["note"] == f"Thiếu ý.; {R.FIT_NOTE}"
    assert proposals[4]["vi"] == long_fix


def test_fit_long_proposals_keeps_rejection_when_still_bad() -> None:
    long_fix = "Anh định đi đâu vào giờ khuya khoắt này thế hả?"
    # bản rút gọn vẫn dài; bản rút gọn lệch xưng hô
    for out in (["Anh định đi đâu vào giờ khuya khoắt thế này hả?"], ["Cậu đi đâu?"]):
        proposals: dict[int, Any] = {3: {"id": 3, "category": "meaning", "vi": long_fix}}
        assert _fit(_Shortener(out), proposals) == 0 and proposals[3]["vi"] == long_fix
    # adapter không có shorten
    assert _fit(object(), {3: {"id": 3, "category": "meaning", "vi": long_fix}}) == 0


def test_stage_review_fits_long_omission_fix(
    tmp_path: Path, pipeline_cfg: dict[str, Any], registry_sandbox: Any
) -> None:
    rec: dict[str, Any] = {"story": dict(STORY_JSON), "corrections": corrections, "shorten": []}
    cls = register_llm_fake(rec)

    def shorten(self: Any, items: Sequence[TranslateItem], current: Sequence[str], prog: Any,
                **kw: Any) -> list[str]:
        rec["shorten"].append([it.id for it in items])
        return ["Ông định đi đâu khuya thế, nói mau lên?"]

    cls.shorten = shorten
    jd = review_job_fixture(tmp_path)
    ch = run_stage(jd, make_cfg(pipeline_cfg, jd, stage_over=stage_over("fakellm")))
    s4 = jobfile.segment_map(jobfile.load(jd, validate=True))[4]
    assert rec["shorten"] == [[4]]
    assert s4["vi"] == "Ông định đi đâu khuya thế, nói mau lên?"
    review = s4["translation"]["review"]
    assert review["applied"] is True and review["category"] == "omission"
    assert review["previous_vi"] == "Ông đi đâu thế 4, nói mau lên nào?" and R.FIT_NOTE in review["note"]
    metrics = next(e for e in ch.of("metrics") if "review_applied" in e)
    assert metrics["review_fitted"] == 1 and "too_long" not in metrics["review_rejected_by_reason"]
