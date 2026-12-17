"""Khâu translate và tác vụ retranslate, shorten, address_suggest (dubcore.translate.stage): khâu tự gợi ý và
tự duyệt ma trận xưng hô, lô 8/4 câu, ghi job.json sau mỗi lô và chạy tiếp bỏ qua câu đã dịch,
keep_manual_edits, hậu kiểm xưng hô, kiểm độ dài, các chặng tiến độ (đọc hiểu kịch bản và soát lại bản dịch
với adapter mock: docs/adr/1011, 1012; thử kỹ ở test_translate_story.py, test_translate_review.py); chạy cả
qua python -m dubcore.run với profile dev."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Sequence

import pytest

from dubcore.core import jobfile, progress
from dubcore.core.config import default_paths, with_default_options, with_default_run
from dubcore.core.interfaces import (
    AdapterBase,
    AddressSuggestion,
    Stage,
    StageError,
    TranslateCapabilities,
    TranslateItem,
)
from dubcore.core.registry import register, resolve_stage
from dubcore.translate import stage as translate_stage
from dubcore.translate.api import TranslateContext
from dubcore.translate.budget import count_syllables


def make_cfg(
    cfg: dict[str, Any],
    job_dir: Path,
    command: str = "translate",
    *,
    profile: str = "dev",
    oom_level: int = 0,
    stage_over: dict[str, Any] | None = None,
    default_over: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """cfg như dubcore.run dựng (dubcore.core.run._job_cfg) cho khâu translate hoặc tác vụ của nó."""
    job = jobfile.load(job_dir)
    st = stage_over or resolve_stage(cfg, Stage.TRANSLATE, profile, oom_level, None, job.get("options"))
    return {
        "interface_version": "1.0",
        "command": command,
        "stage": "translate",
        "profile": profile,
        "device": "cpu",
        "degrade": oom_level,
        "oom_level": oom_level,
        "adapter": st["adapter"],
        "preset": st["adapter"],
        "job_dir": str(job_dir),
        "run": with_default_run(job.get("run"), job.get("run_no")),
        "options": with_default_options(cfg, job.get("options")),
        "stages": {"translate": st},
        "stages_default": {
            "translate": default_over or resolve_stage(cfg, Stage.TRANSLATE, profile, oom_level)
        },
        "paths": default_paths(cfg),
        "task_params": dict(job.get("task_params") or {}),
    }


def build_job(n: int, *, version: int = 1, approved: int | None = 1) -> dict[str, Any]:
    """Job hợp lệ n câu xen kẽ SPK_0/SPK_1, ma trận đã duyệt: SPK_0 gọi SPK_1 "anh", SPK_1 gọi SPK_0 "ông"."""
    segments = []
    for i in range(n):
        start = round(5.0 + 3.0 * i, 2)
        spk = "SPK_0" if i % 2 == 0 else "SPK_1"
        segments.append(
            {
                "id": i + 1,
                "start": start,
                "end": round(start + 2.68, 2),
                "speaker": spk,
                "addressee": "SPK_1" if spk == "SPK_0" else "SPK_0",
                "text": f"Where are you going {i + 1}?",
                "words": [],
                "vi": None,
                "vi_edited": False,
                "vi_max_chars": None,
                "tts_stale": False,
                "tts": None,
            }
        )
    return {
        "job_id": "job_7k2m9qxa",
        "video": "input/source.mp4",
        "status": "running",
        "source_lang": "en",
        "duration": 5.0 + 3.0 * n + 5,
        "options": {"translation": {"adapter": "llm_api", "glossary": []}},
        "run_no": 1,
        "run": {"run_no": 1, "from_stage": None, "only_stale": False, "keep_manual_edits": True},
        "speakers": {
            "SPK_0": {"name": "Lão Trương", "voice_mode": "clone", "ref_audio": "refs/SPK_0.wav"},
            "SPK_1": {"name": "Nhân vật 2", "voice_mode": "clone", "ref_audio": "refs/SPK_1.wav"},
        },
        "address_matrix": {
            "version": version,
            "status": "ready",
            "self_terms": {"SPK_0": "tôi", "SPK_1": "tôi"},
            "cells": [
                {
                    "from": "SPK_0",
                    "to": "SPK_1",
                    "term": "anh",
                    "suggested_term": "anh",
                    "edited": False,
                    "line_count": n // 2,
                },
                {
                    "from": "SPK_1",
                    "to": "SPK_0",
                    "term": "ông",
                    "suggested_term": "ông",
                    "edited": False,
                    "line_count": n // 2,
                },
            ],
            "approved_version": approved,
            "approved_at": None,
        },
        "segments": segments,
    }


def write_job(tmp: Path, job: dict[str, Any], name: str = "job_7k2m9qxa") -> Path:
    d = tmp / "jobs" / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "job.json").write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
    return d


@pytest.fixture
def fake_translator(registry_sandbox: Any) -> dict[str, Any]:
    """Đăng ký adapter dịch giả "fake" (có ngữ cảnh, xưng hô, theo ngân sách độ dài) ghi lại mọi lời gọi."""
    rec: dict[str, Any] = {
        "calls": [],
        "contexts": [],
        "loads": 0,
        "unloads": 0,
        "fail_on": None,
        "wrong": False,
    }

    @register(Stage.TRANSLATE, "fake", venv="core")
    class Fake(AdapterBase):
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
            rec["calls"].append([it.id for it in items])
            rec["contexts"].append(context)
            if rec["fail_on"] is not None and len(rec["calls"]) == rec["fail_on"]:
                raise RuntimeError("model hỏng giữa chừng")
            term = "cậu" if rec["wrong"] else None
            # 9–10 âm tiết: vừa khoảng 8–11 âm tiết của khe 2,68 giây (0,24 s/âm tiết)
            return [f"{(term or it.address_term or 'này').capitalize()} đi đâu thế {it.id}, nói mau lên nào?"
                    for it in items]

    rec["cls"] = Fake
    return rec


def stage_over(adapter: str = "fake") -> dict[str, Any]:
    return {"adapter": adapter, "params": {}, "timeout_s": 60}


# ---- khâu translate ----


def test_run_on_fixture_with_mock(tmp_path: Path, pipeline_cfg: dict[str, Any], load_fixture: Any) -> None:
    job = load_fixture("job_7k2m9qxa_after_translate")
    for s in job["segments"]:
        s["vi"], s["vi_max_chars"] = None, None
        s.pop("translation"), s.pop("flags")
    jd = write_job(tmp_path, job)
    ch = progress.MemoryChannel("translate")
    translate_stage.run(jd, make_cfg(pipeline_cfg, jd), ch)
    out = jobfile.load(jd, validate=True)
    s12, s13 = out["segments"]
    assert (
        s12["vi"] and "anh" in s12["vi"].lower() and s12["vi_max_chars"] == 46 and s13["vi_max_chars"] == 43
    )
    # 2,68 và 2,55 giây ở 0,24 s/âm tiết: tối đa 11 và 10, tối thiểu 8 và 7 (options.translation.min_fill 0,7)
    assert (s12["vi_min_syllables"], s12["vi_max_syllables"]) == (8, 11)
    assert (s13["vi_min_syllables"], s13["vi_max_syllables"]) == (7, 10)
    for s in out["segments"]:
        assert {k: s["translation"][k] for k in ("stale", "matrix_version")} == {"stale": False,
                                                                               "matrix_version": 2}
        assert s["translation"]["reviewed"] is True        # mock soát lại mọi câu (docs/adr/1012)
        assert s["flags"]["address_mismatch"] is False and s["flags"]["too_long"] is False
        assert s["flags"]["too_short"] is False
        assert s["vi_min_syllables"] <= count_syllables(s["vi"]) <= s["vi_max_syllables"]
        assert s["vi_edited"] is False
    assert out["story"]["adapter"] == "mock" and set(out["story"]["characters"]) == {"SPK_0", "SPK_1"}
    steps = [(e["progress"], e["message"]) for e in ch.of("progress")]
    # ma trận đã duyệt, chưa có story: đọc hiểu kịch bản 0–0,04, dịch tới 0,65, áp xưng hô, kiểm độ dài, soát
    assert steps[0] == (0.0, "Đọc hiểu kịch bản") and (0.04, "Dịch lời thoại sang tiếng Việt") in steps
    assert (0.65, "Áp cách xưng hô vào từng câu") in steps and (0.7, "Kiểm tra độ dài câu") in steps
    assert (0.75, "Soát lại bản dịch") in steps and steps[-1] == (1.0, "Soát lại bản dịch")
    assert any(m == "Đã dịch 2/2 câu" for _, m in steps)
    fractions = [p for p, _ in steps]
    assert fractions == sorted(fractions)


@pytest.mark.parametrize(
    "matrix",
    [None, {"version": 1, "status": "suggesting", "self_terms": {}, "cells": [], "approved_version": 1}],
)
def test_run_suggests_matrix_when_missing(tmp_path: Path, pipeline_cfg: dict[str, Any], matrix: Any) -> None:
    """Chưa có ma trận (job mới, vừa nhận lại nhân vật) hoặc gợi ý dở: khâu tự gợi ý, tự duyệt rồi dịch theo
    ma trận đó (docs/adr/1010)."""
    job = build_job(2)
    job["address_matrix"] = matrix
    for seg in job["segments"]:
        seg["addressee"] = None
    jd = write_job(tmp_path, job)
    ch = progress.MemoryChannel()
    translate_stage.run(jd, make_cfg(pipeline_cfg, jd), ch)
    done = jobfile.load(jd, validate=True)
    m = done["address_matrix"]
    assert m["status"] == "ready" and m["approved_version"] == m["version"] and m["approved_at"]
    assert m["cells"] and {c["from"] for c in m["cells"]} == {"SPK_0", "SPK_1"}
    assert all(s["vi"] for s in done["segments"])
    assert all(s["translation"]["matrix_version"] == m["version"] for s in done["segments"])
    assert done["story"]["fingerprint"] and done["story"]["summary"]
    steps = [(e["progress"], e["message"]) for e in ch.of("progress")]
    assert steps[0] == (0.0, "Chọn cách các nhân vật xưng hô") and steps[1] == (0.0, "Đọc hiểu kịch bản")
    assert (0.15, "Dịch lời thoại sang tiếng Việt") in steps
    fractions = [p for p, _ in steps]
    assert fractions == sorted(fractions)


@pytest.mark.parametrize(("version", "approved"), [(1, None), (3, 2)])
def test_run_approves_edited_matrix(
    tmp_path: Path, pipeline_cfg: dict[str, Any], version: int, approved: int | None
) -> None:
    """Ma trận ready mà chưa duyệt bản hiện tại (người dùng sửa ô sau khi đã có video): duyệt nguyên bản đó, không
    gợi ý lại, ô đã sửa được giữ và dùng khi dịch."""
    job = build_job(2, version=version, approved=approved)
    job["address_matrix"]["cells"][0].update(term="cậu", edited=True)
    jd = write_job(tmp_path, job)
    ch = progress.MemoryChannel()
    translate_stage.run(jd, make_cfg(pipeline_cfg, jd), ch)
    done = jobfile.load(jd, validate=True)
    m = done["address_matrix"]
    assert m["version"] == version and m["approved_version"] == version and m["approved_at"]
    assert m["cells"][0]["term"] == "cậu" and m["cells"][0]["edited"] is True
    assert all(s["translation"]["matrix_version"] == version for s in done["segments"])
    steps = [(e["progress"], e["message"]) for e in ch.of("progress")]
    assert steps[0] == (0.0, "Đọc hiểu kịch bản")   # không gợi ý lại, chỉ đọc hiểu kịch bản rồi dịch
    assert "Chọn cách các nhân vật xưng hô" not in [m for _, m in steps]


@pytest.mark.parametrize(
    ("oom", "batch", "sizes"), [(0, None, [8, 8, 4]), (1, None, [4, 4, 4, 4, 4]), (0, 5, [5, 5, 5, 5])]
)
def test_batch_sizes(
    tmp_path: Path,
    pipeline_cfg: dict[str, Any],
    fake_translator: dict[str, Any],
    oom: int,
    batch: int | None,
    sizes: list[int],
) -> None:
    jd = write_job(tmp_path, build_job(20))
    over = stage_over()
    if batch:
        over["batch_size"] = batch
    translate_stage.run(
        jd, make_cfg(pipeline_cfg, jd, oom_level=oom, stage_over=over), progress.MemoryChannel()
    )
    assert [len(c) for c in fake_translator["calls"]] == sizes
    assert fake_translator["loads"] == 1 and fake_translator["unloads"] == 1
    ctx = fake_translator["contexts"][1]
    assert len(ctx.before) == 3 and ctx.names == {"SPK_0": "Lão Trương", "SPK_1": "Nhân vật 2"}


def test_saves_after_each_batch_and_resumes(
    tmp_path: Path, pipeline_cfg: dict[str, Any], fake_translator: dict[str, Any]
) -> None:
    jd = write_job(tmp_path, build_job(20))
    cfg = make_cfg(pipeline_cfg, jd, stage_over=stage_over())
    fake_translator["fail_on"] = 2
    with pytest.raises(RuntimeError):
        translate_stage.run(jd, cfg, progress.MemoryChannel())
    mid = jobfile.load(jd)
    assert [s["id"] for s in mid["segments"] if s["vi"]] == list(range(1, 9))  # lô 1 đã ghi
    fake_translator["fail_on"], fake_translator["calls"] = None, []
    translate_stage.run(jd, cfg, progress.MemoryChannel())
    assert fake_translator["calls"] == [list(range(9, 17)), list(range(17, 21))]
    out = jobfile.load(jd, validate=True)
    assert all(s["vi"] and s["translation"] == {"stale": False, "matrix_version": 1} for s in out["segments"])


def test_keep_manual_edits_stale_and_old_matrix(
    tmp_path: Path, pipeline_cfg: dict[str, Any], fake_translator: dict[str, Any]
) -> None:
    job = build_job(6, version=3, approved=3)
    segs = job["segments"]
    segs[0].update(vi="Mày đi đâu đấy?", vi_edited=True)  # sửa tay, lệch xưng hô
    segs[1].update(vi="Ông đi đâu thế?", translation={"stale": False, "matrix_version": 3})  # đã dịch: giữ
    segs[2].update(vi="Anh đi đâu thế?", translation={"stale": True, "matrix_version": 3})  # stale: dịch lại
    segs[3].update(vi="Ông đi đâu thế?", translation={"stale": False, "matrix_version": 2})  # ma trận cũ
    segs[4].update(
        vi="Anh đi đâu thế?",
        tts={"audio": "tts/5.wav", "duration": 1.0},
        translation={"stale": True, "matrix_version": 3},
    )
    jd = write_job(tmp_path, job)
    translate_stage.run(jd, make_cfg(pipeline_cfg, jd, stage_over=stage_over()), progress.MemoryChannel())
    assert fake_translator["calls"] == [[3, 4, 5, 6]]
    out = jobfile.segment_map(jobfile.load(jd, validate=True))
    assert out[1]["vi"] == "Mày đi đâu đấy?" and out[1]["vi_edited"] is True
    assert out[1]["flags"]["address_mismatch"] is True  # chỉ gắn cờ, không dịch lại
    assert out[2]["vi"] == "Ông đi đâu thế?"
    assert out[3]["vi"] == "Anh đi đâu thế 3, nói mau lên nào?" and out[3]["translation"] == {
        "stale": False,
        "matrix_version": 3,
    }
    assert out[5]["tts_stale"] is True  # vi đổi trên câu đã có giọng
    assert all(s["translation"]["matrix_version"] == 3 for s in out.values())
    assert out[2]["flags"]["too_short"] is True  # câu giữ nguyên: chỉ gắn cờ
    assert out[3]["flags"]["too_short"] is False
    # keep_manual_edits=false: câu sửa tay cũng được dịch lại và vi_edited về false.
    job2 = build_job(2)
    job2["segments"][0].update(vi="Mày đi đâu đấy?", vi_edited=True)
    job2["run"]["keep_manual_edits"] = False
    jd2 = write_job(tmp_path, job2, "job_2b7q4c9k")
    fake_translator["calls"] = []
    translate_stage.run(jd2, make_cfg(pipeline_cfg, jd2, stage_over=stage_over()), progress.MemoryChannel())
    assert fake_translator["calls"] == [[1, 2]]
    s1 = jobfile.load(jd2)["segments"][0]
    assert s1["vi"] == "Anh đi đâu thế 1, nói mau lên nào?" and s1["vi_edited"] is False


def test_mismatch_and_too_long_flags(
    tmp_path: Path, pipeline_cfg: dict[str, Any], fake_translator: dict[str, Any]
) -> None:
    job = build_job(2)
    job["segments"][1]["end"] = round(job["segments"][1]["start"] + 0.45, 2)  # 0,45 / 0,24 × 1,3 = 2 âm tiết
    jd = write_job(tmp_path, job)
    fake_translator["wrong"] = True
    translate_stage.run(jd, make_cfg(pipeline_cfg, jd, stage_over=stage_over()), progress.MemoryChannel())
    out = jobfile.load(jd, validate=True)["segments"]
    assert [len(c) for c in fake_translator["calls"]] == [2, 2, 1, 1]  # dịch, dịch lại, rút gọn 2 lần
    assert fake_translator["contexts"][1].strict_address is True
    assert all(s["flags"]["address_mismatch"] is True for s in out)
    assert out[1]["vi_max_chars"] == 8 and out[1]["flags"]["too_long"] is True
    assert (out[1]["vi_min_syllables"], out[1]["vi_max_syllables"]) == (2, 2)
    assert out[0]["flags"]["too_long"] is False and out[0]["flags"]["too_short"] is False


def test_language_not_supported(tmp_path: Path, pipeline_cfg: dict[str, Any]) -> None:
    job = build_job(1)
    job.update(source_lang="auto", detected_lang="ja", detected_lang_prob=0.91)
    jd = write_job(tmp_path, job)
    with pytest.raises(StageError) as ei:
        translate_stage.run(jd, make_cfg(pipeline_cfg, jd), progress.MemoryChannel())
    assert ei.value.code == "LANGUAGE_NOT_SUPPORTED" and ei.value.details["detected_lang"] == "ja"


def test_nothing_to_translate_does_not_load_model(
    tmp_path: Path, pipeline_cfg: dict[str, Any], fake_translator: dict[str, Any]
) -> None:
    job = build_job(2)
    for s in job["segments"]:
        s.update(vi="Anh đi đâu thế?", translation={"stale": False, "matrix_version": 1})
    jd = write_job(tmp_path, job)
    translate_stage.run(jd, make_cfg(pipeline_cfg, jd, stage_over=stage_over()), progress.MemoryChannel())
    assert fake_translator["loads"] == 0 and fake_translator["calls"] == []
    first = jobfile.load(jd)["segments"][0]
    assert first["vi_max_chars"] == 46 and (first["vi_min_syllables"], first["vi_max_syllables"]) == (8, 11)
    assert first["flags"]["too_short"] is True  # "Anh đi đâu thế?" 4 âm tiết: chỉ gắn cờ, không dịch lại


def test_batch_settings_reads_config() -> None:
    assert translate_stage.batch_settings({"stages": {"translate": {}}}) == (8, 3)
    assert translate_stage.batch_settings({"degrade": 1, "stages": {"translate": {}}}) == (4, 3)
    assert translate_stage.batch_settings({"stages": {"translate": {"params": {"context_lines": 5}}}}) == (
        8,
        5,
    )
    assert translate_stage.batch_settings(
        {
            "oom_level": 1,
            "stages": {"translate": {"batch_size": 12, "degraded_batch_size": 6, "context_lines": 2}},
        }
    ) == (6, 2)


def test_length_settings(tmp_path: Path, pipeline_cfg: dict[str, Any]) -> None:
    """sec_per_syllable lấy từ cfg do dubcore.run ghi, rồi stages.tts, rồi file cấu hình theo profile và
    preset TTS của job; min_fill theo options.translation.min_fill (mặc định 0,85, docs/adr/1008)."""
    assert translate_stage.length_settings({"tts_sec_per_syllable": 0.27}) == (0.27, 0.85)
    own = {"stages": {"tts": {"duration": {"sec_per_syllable": 0.22}}},
           "options": {"translation": {"min_fill": 0.5}}}
    assert translate_stage.length_settings(own) == (0.22, 0.5)
    assert translate_stage.length_settings({}) == (0.24, 0.85)
    from dubcore.core.config import default_config_path

    cfg = {"config_path": str(default_config_path()), "profile": "gpu12",
           "options": {"tts": {"adapter": "indextts2_vi"}}}
    assert translate_stage.length_settings(cfg) == (0.27, 0.85)


def test_run_uses_tts_pace_and_min_fill(
    tmp_path: Path, pipeline_cfg: dict[str, Any], fake_translator: dict[str, Any]
) -> None:
    job = build_job(2)
    job["options"]["translation"]["min_fill"] = 0.5
    jd = write_job(tmp_path, job)
    cfg = make_cfg(pipeline_cfg, jd, stage_over=stage_over())
    cfg["tts_sec_per_syllable"] = 0.27   # indextts2_vi: 2,68 giây là 9 âm tiết
    translate_stage.run(jd, cfg, progress.MemoryChannel())
    seg = jobfile.load(jd, validate=True)["segments"][0]
    assert (seg["vi_min_syllables"], seg["vi_max_syllables"]) == (5, 9)


# ---- tác vụ lẻ ----


def task_job(
    tmp_path: Path, load_fixture: Any, mutate: Callable[[dict[str, Any]], None] | None = None
) -> Path:
    job = load_fixture("job_7k2m9qxa_after_translate")
    if mutate:
        mutate(job)
    return write_job(tmp_path, job)


def test_retranslate_task(
    tmp_path: Path, pipeline_cfg: dict[str, Any], load_fixture: Any, fake_translator: dict[str, Any]
) -> None:
    def mutate(job: dict[str, Any]) -> None:
        job["segments"][0].update(
            vi="Mày đến muộn thế?", vi_edited=True, translation={"stale": True, "matrix_version": 1}
        )
        job["task_params"] = {"seg_00012": {"task_id": "task_r4d8w2nc", "hint": "nhẹ nhàng hơn"}}

    jd = task_job(tmp_path, load_fixture, mutate)
    ch = progress.MemoryChannel("translate")
    out = translate_stage.run_task(
        "retranslate",
        jd,
        make_cfg(pipeline_cfg, jd, "retranslate", stage_over=stage_over()),
        ["seg_00012"],
        ch,
    )
    assert out.done == ["seg_00012"] and out.failed == []
    seg = jobfile.load(jd, validate=True)["segments"][0]
    assert seg["vi"] == "Anh đi đâu thế 12, nói mau lên nào?" and seg["vi_edited"] is False
    assert seg["tts_stale"] is True and seg["translation"] == {"stale": False, "matrix_version": 2}
    assert seg["flags"]["address_mismatch"] is False and seg["vi_max_chars"] == 46
    assert (seg["vi_min_syllables"], seg["vi_max_syllables"]) == (8, 11)
    assert seg["flags"]["too_long"] is False and seg["flags"]["too_short"] is False
    done = ch.of("segment_done")[0]
    assert done["segment_id"] == "seg_00012" and done["task_id"] == "task_r4d8w2nc"
    assert done["vi"] == "Anh đi đâu thế 12, nói mau lên nào?" and done["address_mismatch"] is False
    assert done["syllables"] == 10 and done["too_short"] is False
    ctx = fake_translator["contexts"][0]
    assert ctx.hint == "nhẹ nhàng hơn" and [ln["id"] for ln in ctx.after] == [13] and ctx.before == []


def test_retranslate_readdress_keeps_manual_edit(
    tmp_path: Path, pipeline_cfg: dict[str, Any], load_fixture: Any, fake_translator: dict[str, Any]
) -> None:
    """Câu đã sửa tay trong lô approve ma trận chỉ đổi từ gọi, giữ lời người dùng và vi_edited (ADR 1033)."""
    def mutate(job: dict[str, Any]) -> None:
        job["segments"][0].update(
            vi="Sao giờ này anh mới tới, tôi đợi mãi?", vi_edited=True, tts={"audio": "tts/12.wav"},
            translation={"stale": True, "matrix_version": 1},
        )
        job["address_matrix"]["cells"][0]["term"] = "cô"
        job["task_params"] = {"seg_00012": {"task_id": "task_r4d8w2nc", "readdress": True}}

    jd = task_job(tmp_path, load_fixture, mutate)
    ch = progress.MemoryChannel("translate")
    out = translate_stage.run_task(
        "retranslate", jd, make_cfg(pipeline_cfg, jd, "retranslate", stage_over=stage_over()),
        ["seg_00012"], ch,
    )
    assert out.done == ["seg_00012"]
    seg = jobfile.load(jd, validate=True)["segments"][0]
    assert seg["vi"] == "Sao giờ này cô mới tới, tôi đợi mãi?" and seg["vi_edited"] is True
    assert seg["tts_stale"] is True and seg["translation"] == {"stale": False, "matrix_version": 2}
    assert seg["flags"]["address_mismatch"] is False
    assert fake_translator["contexts"] == []          # không dịch lại
    done = ch.of("segment_done")[0]
    assert done["readdressed"] is True and done["previous_vi"] == "Sao giờ này anh mới tới, tôi đợi mãi?"


def test_retranslate_unknown_segment_fails_alone(
    tmp_path: Path, pipeline_cfg: dict[str, Any], load_fixture: Any
) -> None:
    jd = task_job(tmp_path, load_fixture)
    ch = progress.MemoryChannel()
    out = translate_stage.run_task(
        "retranslate", jd, make_cfg(pipeline_cfg, jd, "retranslate"), ["seg_00099", "seg_00013"], ch
    )
    assert out.failed == ["seg_00099"] and out.done == ["seg_00013"]
    assert ch.of("segment_failed")[0]["error"]["code"] == "STAGE_FAILED"


def test_shorten_task(tmp_path: Path, pipeline_cfg: dict[str, Any], load_fixture: Any) -> None:
    long_vi = "Sao giờ này anh mới chịu tới đây vậy hả, tôi đợi mãi?"

    def mutate(job: dict[str, Any]) -> None:
        job["segments"][0].update(vi=long_vi, vi_edited=True, tts={"audio": "tts/12.wav"})
        job["segments"][1]["vi"] = ""
        job["task_params"] = {"seg_00012": {"task_id": "task_s7h2k5qd", "max_chars": 38, "max_syllables": 9}}

    jd = task_job(tmp_path, load_fixture, mutate)
    ch = progress.MemoryChannel()
    out = translate_stage.run_task(
        "shorten", jd, make_cfg(pipeline_cfg, jd, "shorten"), ["seg_00012", "seg_00013"], ch
    )
    assert out.done == ["seg_00012"] and out.failed == ["seg_00013"]
    seg = jobfile.load(jd, validate=True)["segments"][0]
    assert (
        count_syllables(seg["vi"]) <= 9 and "anh" in seg["vi"] and seg["vi_edited"] is True
        and seg["tts_stale"] is True
    )
    assert (seg["vi_min_syllables"], seg["vi_max_syllables"]) == (8, 9)
    assert seg["flags"]["too_long"] is False and seg["flags"]["address_mismatch"] is False
    done = ch.of("segment_done")[0]
    assert done["previous_vi"] == long_vi and done["vi"] == seg["vi"] and done["still_too_long"] is False
    failed = ch.of("segment_failed")[0]["error"]
    assert failed["details"]["adapter_code"] == "NO_VI" and failed["details"]["segment_id"] == "seg_00013"


def test_shorten_uses_default_adapter_when_job_adapter_cannot(
    tmp_path: Path, pipeline_cfg: dict[str, Any], load_fixture: Any, registry_sandbox: Any
) -> None:
    used: list[str] = []

    @register(Stage.TRANSLATE, "plainfake", venv="llm")
    class PlainFake(AdapterBase):
        def __init__(self) -> None:
            self.capabilities = TranslateCapabilities(languages=frozenset({"en", "zh"}))

        def load(self) -> None:
            used.append("plain.load")

        def translate(self, items: Any, src_lang: str, glossary: Any, prog: Any) -> list[str]:
            return ["x" for _ in items]

    @register(Stage.TRANSLATE, "sugfake", venv="llm")
    class SugFake(PlainFake):
        def load(self) -> None:
            used.append("sug.load")

        def shorten(self, items: Any, current: Any, prog: Any) -> list[str]:
            used.append("shorten")
            return ["Anh tới muộn?" for _ in items]

        def suggest_address(self, *a: Any) -> AddressSuggestion:
            raise AssertionError("không gọi")

    jd = task_job(
        tmp_path,
        load_fixture,
        lambda j: j["segments"][0].update(vi="Sao giờ này anh mới chịu tới đây vậy hả, tôi đợi mãi?"),
    )
    cfg = make_cfg(
        pipeline_cfg, jd, "shorten", stage_over=stage_over("plainfake"), default_over=stage_over("sugfake")
    )
    out = translate_stage.run_task("shorten", jd, cfg, ["seg_00012"], progress.MemoryChannel())
    assert out.done == ["seg_00012"] and used == ["sug.load", "shorten"]
    assert jobfile.load(jd)["segments"][0]["vi"] == "Anh tới muộn?"


def test_address_suggest_task(tmp_path: Path, pipeline_cfg: dict[str, Any], load_fixture: Any) -> None:
    jd = write_job(tmp_path, load_fixture("job_7k2m9qxa_after_diarize"))
    ch = progress.MemoryChannel("translate")
    summary = translate_stage.run_task(
        "address_suggest", jd, make_cfg(pipeline_cfg, jd, "address_suggest"), [], ch
    )
    job = jobfile.load(jd, validate=True)
    assert summary == {
        "segments": 2,
        "speakers": 2,
        "cells": 4,
        "version": 1,
        "adapter": "mock",
        "rules_only": False,
        "story": "computed",
    }
    assert job["story"]["fingerprint"] and job["story"]["relations"][0]["a"] == "SPK_0"
    assert [s["addressee"] for s in job["segments"]] == ["SPK_1", "SPK_0"]
    assert job["speakers"]["SPK_0"]["relation"] == {"age_group": None, "gender": "male", "role": None}
    m = job["address_matrix"]
    assert m["status"] == "ready" and m["version"] == 1 and m["approved_version"] is None
    cells = {(c["from"], c["to"]): c for c in m["cells"]}
    assert cells[("SPK_0", "SPK_1")]["line_count"] == 1 and cells[("SPK_0", "SPK_1")]["term"]
    assert cells[("SPK_0", "all")] == {
        "from": "SPK_0",
        "to": "all",
        "term": None,
        "suggested_term": None,
        "edited": False,
        "line_count": 0,
    }
    messages = [e["message"] for e in ch.of("progress")]
    assert "Phân tích quan hệ giữa các nhân vật" in messages and messages[-1] == "Gợi ý cách xưng hô"
    # Gọi lại (speakers/confirm lần nữa): ô đã sửa tay và tự xưng đã sửa được giữ, version tăng.
    with jobfile.edit(jd) as j:
        cell = next(c for c in j["address_matrix"]["cells"] if c["from"] == "SPK_1" and c["to"] == "SPK_0")
        cell.update(term="bác", edited=True)
        j["address_matrix"]["self_terms"]["SPK_1"] = "em"
    translate_stage.run_task(
        "address_suggest", jd, make_cfg(pipeline_cfg, jd, "address_suggest"), [], progress.MemoryChannel()
    )
    m2 = jobfile.load(jd, validate=True)["address_matrix"]
    cell2 = next(c for c in m2["cells"] if c["from"] == "SPK_1" and c["to"] == "SPK_0")
    assert m2["version"] == 2 and cell2["term"] == "bác" and cell2["edited"] is True
    assert m2["self_terms"]["SPK_1"] == "em" and m2["suggested_self_terms"]["SPK_1"] == "tôi"


def test_address_suggest_rules_when_no_suggester(
    tmp_path: Path, pipeline_cfg: dict[str, Any], load_fixture: Any, registry_sandbox: Any
) -> None:
    @register(Stage.TRANSLATE, "plainfake", venv="llm")
    class PlainFake(AdapterBase):
        def __init__(self) -> None:
            self.capabilities = TranslateCapabilities(languages=frozenset({"en", "zh"}))

        def load(self) -> None:
            raise AssertionError("không nạp adapter không gợi ý được")

        def translate(self, items: Any, src_lang: str, glossary: Any, prog: Any) -> list[str]:
            return []

    jd = write_job(tmp_path, load_fixture("job_7k2m9qxa_after_diarize"))
    cfg = make_cfg(
        pipeline_cfg,
        jd,
        "address_suggest",
        stage_over=stage_over("plainfake"),
        default_over=stage_over("plainfake"),
    )
    summary = translate_stage.run_task("address_suggest", jd, cfg, [], progress.MemoryChannel())
    assert summary["rules_only"] is True and summary["adapter"] is None
    jobfile.load(jd, validate=True)


def test_unknown_task() -> None:
    with pytest.raises(StageError):
        translate_stage.run_task("synthesize", Path("/nonexistent"), {}, [], progress.MemoryChannel())


# ---- qua dubcore.run (tiến trình con, profile dev, adapter mock) ----


def test_cli_translate_and_tasks(tmp_path: Path, run_cli: Any, load_fixture: Any) -> None:
    job = load_fixture("job_7k2m9qxa_after_diarize")
    jd = write_job(tmp_path, job)
    res = run_cli(["address_suggest", "--job-dir", str(jd)])
    assert res.returncode == 0, res.stderr
    assert res.last["event"] == "done" and res.last["summary"]["version"] == 1
    # ma trận ready chưa duyệt: khâu translate tự duyệt rồi dịch (docs/adr/1010)
    res = run_cli(["translate", "--job-dir", str(jd)], env={"DUB_VALIDATE_JOB": "1"})
    assert res.returncode == 0, res.stderr
    assert not res.bad_lines and res.last["event"] == "done" and res.last["adapter"] == "mock"
    done_job = jobfile.load(jd, validate=True)
    assert all(s["vi"] for s in done_job["segments"])
    with jobfile.edit(jd) as j:
        j["task_params"] = {"seg_00013": {"task_id": "task_r4d8w2nc", "hint": None}}
    res = run_cli(["retranslate", "--job-dir", str(jd), "--segments", "seg_00013"])
    assert res.returncode == 0, res.stderr
    assert res.of("segment_done")[0]["task_id"] == "task_r4d8w2nc"
    assert res.last["summary"] == {"done": ["seg_00013"], "failed": []}
