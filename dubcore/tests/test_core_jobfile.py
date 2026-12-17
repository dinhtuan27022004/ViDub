"""job.json: ghi nguyên tử, khoá đọc-sửa-ghi, id câu và nhân vật, đường dẫn, kiểm schema và ngữ nghĩa."""

from __future__ import annotations

import json
import multiprocessing
import os
from pathlib import Path
from typing import Any, Callable

import pytest

from dubcore.core import jobfile

# ---- ID ----


def test_seg_id_roundtrip() -> None:
    assert jobfile.seg_id(12) == "seg_00012"
    assert jobfile.seg_idx("seg_00012") == 12
    assert jobfile.seg_idx(7) == 7
    assert jobfile.seg_id(99_999) == "seg_99999"
    for idx in range(1, 200, 37):
        assert jobfile.seg_idx(jobfile.seg_id(idx)) == idx
    assert jobfile.is_seg_id("seg_00001") and not jobfile.is_seg_id("seg_1") and not jobfile.is_seg_id(1)


@pytest.mark.parametrize("bad", ["12", "seg_12", "seg_000012", "SEG_00012", "seg_00000", "", " seg_00012"])
def test_seg_idx_rejects_bad_ids(bad: str) -> None:
    with pytest.raises(ValueError):
        jobfile.seg_idx(bad)


@pytest.mark.parametrize("bad", [0, -1, 100_000, True, 1.5])
def test_seg_id_rejects_bad_idx(bad: Any) -> None:
    with pytest.raises(ValueError):
        jobfile.seg_id(bad)


def test_speaker_ids() -> None:
    assert jobfile.speaker_id("SPK_0") == "spk_0"
    assert jobfile.speaker_label("spk_12") == "SPK_12"
    assert jobfile.speaker_label("SPK_3") == "SPK_3"
    with pytest.raises(ValueError):
        jobfile.speaker_label("speaker_1")
    with pytest.raises(ValueError):
        jobfile.speaker_id("spk_0")


# ---- Đường dẫn ----


def test_standard_relative_paths() -> None:
    assert jobfile.tts_rel("seg_00012") == "tts/12.wav" == jobfile.tts_rel(12)
    assert jobfile.ref_rel("spk_1") == "refs/SPK_1.wav"
    assert jobfile.line_ref_rel(12) == "refs/lines/12.wav"
    assert jobfile.output_rel(2, jobfile.OUTPUT_VIDEO) == "output/r2/dubbed.mp4"
    assert jobfile.output_rel(1, jobfile.OUTPUT_AUDIO) == "output/r1/vi_audio.wav"
    assert jobfile.input_rel(".MKV") == "input/source.mkv"
    assert jobfile.log_rel("tts") == "logs/tts.log"
    assert (jobfile.AUDIO_16K, jobfile.VOCALS, jobfile.BACKGROUND) == (
        "audio/source_16k.wav",
        "stems/vocals.wav",
        "stems/bgm.wav",
    )
    with pytest.raises(ValueError):
        jobfile.output_rel(0, "x")


def test_abs_and_rel_path(tmp_path: Path) -> None:
    assert jobfile.abs_path(tmp_path, "tts/12.wav") == tmp_path / "tts" / "12.wav"
    for bad in ("/etc/passwd", "../other/job.json", "tts/../../x", ""):
        with pytest.raises(jobfile.JobFileError):
            jobfile.abs_path(tmp_path, bad)
    assert jobfile.rel_path(tmp_path, tmp_path / "stems" / "bgm.wav") == "stems/bgm.wav"
    assert jobfile.rel_path(tmp_path, "refs/SPK_0.wav") == "refs/SPK_0.wav"
    with pytest.raises(jobfile.JobFileError):
        jobfile.rel_path(tmp_path, tmp_path.parent / "x.wav")


# ---- Đọc, ghi ----


def test_load_errors(tmp_path: Path) -> None:
    with pytest.raises(jobfile.JobFileError, match="không có job.json"):
        jobfile.load(tmp_path)
    (tmp_path / "job.json").write_text("{hỏng", encoding="utf-8")
    with pytest.raises(jobfile.JobFileError, match="hỏng"):
        jobfile.load(tmp_path)
    (tmp_path / "job.json").write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(jobfile.JobFileError):
        jobfile.load(tmp_path)


def test_save_roundtrip_keeps_unknown_fields_and_unicode(make_job_dir: Callable[..., Path]) -> None:
    job_dir = make_job_dir("job_7k2m9qxa_after_translate")
    job = jobfile.load(job_dir, validate=True)
    job["x_future_field"] = {"nested": [1, 2]}
    job["segments"][0]["x_extra"] = "giữ nguyên"
    jobfile.save(job_dir, job, validate=True)
    text = (job_dir / "job.json").read_text(encoding="utf-8")
    assert "Sao giờ anh mới tới?" in text  # ensure_ascii=False
    again = jobfile.load(job_dir)
    assert again == job
    assert not list(job_dir.glob("*.part"))


def test_save_is_atomic_when_replace_fails(
    make_job_dir: Callable[..., Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    job_dir = make_job_dir("job_7k2m9qxa_after_extract")
    before = (job_dir / "job.json").read_bytes()
    job = jobfile.load(job_dir)
    job["status"] = "failed"

    def boom(src: str, dst: str) -> None:
        raise OSError("đĩa đầy giả lập")

    monkeypatch.setattr(jobfile.os, "replace", boom)
    with pytest.raises(OSError):
        jobfile.save(job_dir, job)
    monkeypatch.undo()
    assert (job_dir / "job.json").read_bytes() == before
    assert not list(job_dir.glob("*.part"))


def test_save_validation_blocks_invalid_job(make_job_dir: Callable[..., Path]) -> None:
    job_dir = make_job_dir("job_7k2m9qxa_after_extract")
    job = jobfile.load(job_dir)
    job["segments"] = [{"id": "seg_00001", "start": 0, "end": 1, "text": "x"}]
    with pytest.raises(jobfile.JobSchemaError) as ei:
        jobfile.save(job_dir, job, validate=True)
    assert ei.value.errors[0]["field"] == "segments[0].id"
    assert jobfile.load(job_dir)["segments"] == []


def test_save_requires_existing_job_dir(tmp_path: Path) -> None:
    with pytest.raises(jobfile.JobFileError):
        jobfile.save(tmp_path / "khong_co", {"video": "input/source.mp4", "segments": []})


def test_save_keeps_file_mode(make_job_dir: Callable[..., Path]) -> None:
    job_dir = make_job_dir()
    os.chmod(job_dir / "job.json", 0o640)
    jobfile.save(job_dir, jobfile.load(job_dir))
    assert (job_dir / "job.json").stat().st_mode & 0o777 == 0o640


def test_edit_context_manager(make_job_dir: Callable[..., Path]) -> None:
    job_dir = make_job_dir()
    with jobfile.edit(job_dir) as job:
        job["vocals"] = jobfile.VOCALS
    assert jobfile.load(job_dir)["vocals"] == "stems/vocals.wav"
    with pytest.raises(RuntimeError), jobfile.edit(job_dir) as job:
        job["vocals"] = "khác"
        raise RuntimeError("khâu lỗi giữa chừng")
    assert jobfile.load(job_dir)["vocals"] == "stems/vocals.wav"  # không ghi khi khối with lỗi


# ---- Cập nhật một nhóm câu ----


def test_update_segments_merges_flags_and_replaces_blocks(make_job_dir: Callable[..., Path]) -> None:
    job_dir = make_job_dir("job_7k2m9qxa_completed")
    job = jobfile.update_segments(
        job_dir,
        {
            "seg_00012": {
                "vi": "Sao giờ này anh mới tới?",
                "vi_edited": False,
                "tts_stale": True,
                "flags": {"address_mismatch": True},
            },
            13: {"tts": {"audio": "tts/13.wav", "duration": 2.4, "adapter": "f5tts_vi"}},
        },
        validate=True,
    )
    s12, s13 = jobfile.find_segments(job, ["seg_00012", "seg_00013"])
    assert s12["vi"] == "Sao giờ này anh mới tới?" and s12["tts_stale"] is True
    assert s12["flags"] == {
        "too_long": False,
        "too_short": True,  # cờ có sẵn trong fixture được giữ (chỉ gộp address_mismatch)
        "overlap": False,
        "low_confidence": False,
        "address_mismatch": True,
    }
    assert s12["tts"]["hash"] == "5d41a9c27e3b8f06"  # khoá không có trong patch giữ nguyên
    assert s13["tts"] == {"audio": "tts/13.wav", "duration": 2.4, "adapter": "f5tts_vi"}  # thay cả khối
    assert jobfile.load(job_dir) == job


def test_update_segments_missing_segment_writes_nothing(make_job_dir: Callable[..., Path]) -> None:
    job_dir = make_job_dir("job_7k2m9qxa_after_translate")
    before = (job_dir / "job.json").read_bytes()
    with pytest.raises(jobfile.SegmentNotFoundError, match="seg_00099"):
        jobfile.update_segments(job_dir, {"seg_00012": {"vi": "x"}, "seg_00099": {"vi": "y"}})
    assert (job_dir / "job.json").read_bytes() == before
    with pytest.raises(ValueError):
        jobfile.update_segments(job_dir, {"seg_00012": {"id": 13}})


def test_find_segments_and_task_params(load_fixture: Callable[[str], dict[str, Any]]) -> None:
    job = load_fixture("job_7k2m9qxa_after_translate")
    segs = jobfile.find_segments(job, ["seg_00013", 12])
    assert [s["id"] for s in segs] == [13, 12]
    with pytest.raises(jobfile.SegmentNotFoundError) as ei:
        jobfile.find_segments(job, ["seg_00001"])
    assert str(ei.value) == "job.json không có câu seg_00001"
    job["task_params"] = {
        "seg_00012": {"task_id": "task_k2p9x4mz", "seed": 42, "duration_mode": 2, "target_duration": 2.68}
    }
    assert jobfile.task_params_for(job, 12)["seed"] == 42
    assert jobfile.task_params_for(job, "seg_00013") == {}
    assert set(jobfile.segment_map(job)) == {12, 13}


def test_flags_helpers() -> None:
    seg: dict[str, Any] = {"id": 1, "address_mismatch": True}
    assert jobfile.get_flag(seg, "address_mismatch") is True  # dạng export: cờ ở cấp segment
    assert jobfile.get_flag(seg, "too_long") is False
    jobfile.set_flag(seg, "address_mismatch", False)
    assert seg == {"id": 1, "address_mismatch": False, "flags": {"address_mismatch": False}}
    jobfile.set_flag(seg, "too_long", True)
    assert jobfile.get_flag(seg, "too_long") is True
    with pytest.raises(ValueError):
        jobfile.set_flag(seg, "loud", True)


def _worker(job_dir: str, worker: int, n: int) -> None:
    for i in range(n):
        jobfile.update_segments(job_dir, {12: {f"wk{worker}_{i}": i}})


def test_concurrent_updates_are_serialized(
    fast_tmp_path: Path, load_fixture: Callable[[str], dict[str, Any]]
) -> None:
    job_dir = fast_tmp_path / "job_7k2m9qxa"
    job_dir.mkdir()
    jobfile.save(job_dir, load_fixture("job_7k2m9qxa_after_translate"))
    ctx = multiprocessing.get_context("fork")
    procs = [ctx.Process(target=_worker, args=(str(job_dir), w, 15)) for w in range(4)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(60)
        assert p.exitcode == 0
    seg = jobfile.segment_map(jobfile.load(job_dir, validate=True))[12]
    assert {k for k in seg if k.startswith("wk")} == {f"wk{w}_{i}" for w in range(4) for i in range(15)}
    assert not list(job_dir.glob("*.part"))


# ---- Kiểm schema và luật ngữ nghĩa ----


def test_fixtures_are_valid(load_fixture: Callable[[str], dict[str, Any]], fixtures_dir: Path) -> None:
    for path in sorted(fixtures_dir.glob("*.json")):
        jobfile.validate_job(load_fixture(path.stem))


def _errors(job: dict[str, Any]) -> list[str]:
    return [e["field"] for e in jobfile.validation_errors(job)]


def test_semantic_errors(load_fixture: Callable[[str], dict[str, Any]]) -> None:
    base = load_fixture("job_7k2m9qxa_after_translate")

    job = json.loads(json.dumps(base))
    job["segments"][1]["id"] = 12
    assert _errors(job) == ["segments[1].id"]

    job = json.loads(json.dumps(base))
    job["segments"][0]["end"] = job["segments"][0]["start"]
    assert "segments[0].end" in _errors(job)

    job = json.loads(json.dumps(base))
    job["segments"][0]["end"] = 400.0
    assert "segments[0].end" in _errors(job)  # vượt độ dài media 312.48

    job = json.loads(json.dumps(base))
    job["segments"][0]["speaker"] = "SPK_7"
    job["segments"][0]["addressee"] = "SPK_9"
    assert _errors(job) == ["segments[0].speaker", "segments[0].addressee"]

    job = json.loads(json.dumps(base))
    job["segments"][0]["words"][0]["end"] = 90.0
    assert "segments[0].words[0]" in _errors(job)

    job = json.loads(json.dumps(base))
    job["address_matrix"]["cells"][0]["to"] = "SPK_5"
    job["address_matrix"]["self_terms"]["SPK_6"] = "tôi"
    assert set(_errors(job)) == {"address_matrix.cells[0].to", "address_matrix.self_terms.SPK_6"}

    job = json.loads(json.dumps(base))
    job["task_params"] = {"seg_00077": {"task_id": "task_k2p9x4mz"}}
    assert _errors(job) == ["task_params.seg_00077"]
    assert jobfile.validation_errors(job, semantic=False) == []


def test_schema_error_format(load_fixture: Callable[[str], dict[str, Any]]) -> None:
    job = load_fixture("job_7k2m9qxa_after_diarize")
    job["segments"][1]["start"] = "83.4"
    errors = jobfile.validation_errors(job)
    assert errors[0]["field"] == "segments[1].start" and errors[0]["issue"]
    with pytest.raises(jobfile.JobSchemaError, match="segments\\[1\\].start"):
        jobfile.validate_job(job)
    assert jobfile.format_field([]) == "$"
    assert jobfile.format_field(["speakers", "SPK_0", "ref_spans", 0]) == "speakers.SPK_0.ref_spans[0]"


def test_schema_path_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, repo_root: Path) -> None:
    monkeypatch.delenv("DUB_JOB_SCHEMA", raising=False)
    monkeypatch.delenv("DUB_ROOT", raising=False)
    assert jobfile.schema_path() == repo_root / "schemas" / "job.schema.json"
    assert jobfile.load_schema()["$schema"].endswith("2020-12/schema")
    monkeypatch.setenv("DUB_JOB_SCHEMA", str(tmp_path / "x.json"))
    assert jobfile.schema_path() == tmp_path / "x.json"
    with pytest.raises(jobfile.JobFileError):
        jobfile.load_schema()
