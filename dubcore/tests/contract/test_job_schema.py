"""Contract: schemas/job.schema.json và fixture job_7k2m9qxa (06-hợp-đồng-api, "Định dạng dữ liệu chung"
và "Ánh xạ sang job.json"). Runner kiểm job.json theo schema này sau mỗi khâu; API dùng khi import."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Callable

import pytest
from jsonschema import Draft202012Validator

from dubcore.core import jobfile

SCHEMA_PATH = Path(__file__).resolve().parents[3] / "schemas" / "job.schema.json"
FIXTURE_NAMES = [
    "job_7k2m9qxa",
    "job_7k2m9qxa_after_extract",
    "job_7k2m9qxa_after_diarize",
    "job_7k2m9qxa_after_translate",
    "job_7k2m9qxa_completed",
]


@pytest.fixture(scope="module")
def validator() -> Draft202012Validator:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def test_schema_is_draft_2020_12() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["required"] == ["video", "segments"]


@pytest.mark.parametrize("name", FIXTURE_NAMES)
def test_fixtures_validate(
    name: str, load_fixture: Callable[[str], dict[str, Any]], validator: Draft202012Validator
) -> None:
    job = load_fixture(name)
    assert list(validator.iter_errors(job)) == []
    jobfile.validate_job(job)  # cả luật ngữ nghĩa


def test_fixtures_follow_job_json_mapping(load_fixture: Callable[[str], dict[str, Any]]) -> None:
    for name in FIXTURE_NAMES:
        job = load_fixture(name)
        assert job["video"] == "input/source.mp4"
        for seg in job["segments"]:
            assert isinstance(seg["id"], int)  # seg_00012 <-> "id": 12
            assert seg.get("speaker") is None or seg["speaker"].startswith("SPK_")
        assert all(label.startswith("SPK_") for label in job.get("speakers", {}))
    example = load_fixture("job_7k2m9qxa")
    seg = example["segments"][0]
    assert (seg["id"], seg["speaker"], seg["addressee"], seg["vi"]) == (
        12,
        "SPK_0",
        "SPK_1",
        "Sao giờ anh mới tới?",
    )
    assert example["address_matrix"]["approved_version"] == example["address_matrix"]["version"] == 3
    assert len(example["address_matrix"]["cells"]) == 9
    completed = load_fixture("job_7k2m9qxa_completed")
    assert completed["outputs"]["tts_adapter"] == "indextts25_vi"
    assert completed["outputs"]["video"] == jobfile.output_rel(1, jobfile.OUTPUT_VIDEO)
    assert {s["tts"]["audio"] for s in completed["segments"]} == {jobfile.tts_rel(12), jobfile.tts_rel(13)}
    after_translate = load_fixture("job_7k2m9qxa_after_translate")
    assert [s["vi_max_chars"] for s in after_translate["segments"]] == [46, 43]  # round(duration × 17)


def test_fixtures_survive_atomic_roundtrip(
    make_job_dir: Callable[..., Path], load_fixture: Callable[[str], dict[str, Any]]
) -> None:
    for name in FIXTURE_NAMES:
        job_dir = make_job_dir(name, name=name)
        job = jobfile.load(job_dir, validate=True)
        jobfile.save(job_dir, job, validate=True)
        assert jobfile.load(job_dir) == load_fixture(name)


def test_export_example_from_api_validates(validator: Draft202012Validator) -> None:
    """Dạng của GET /jobs/{job_id}/export: address_mismatch ở cấp segment, translation không có
    matrix_version."""
    export = {
        "schema_version": "1.0",
        "job_id": "job_7k2m9qxa",
        "video": "input/source.mp4",
        "source_lang": "zh",
        "background": "stems/bgm.wav",
        "options": {
            "source_lang": "auto",
            "diarize": {"enabled": True, "min_speakers": None, "max_speakers": 4},
        },
        "speakers": {
            "SPK_1": {
                "name": "Nhân vật 2",
                "relation": {"age_group": "younger", "gender": "male", "role": None},
                "ref_audio": "refs/SPK_1.wav",
                "voice_mode": "voice",
                "voice_id": "voice_3h8d1x7k",
            }
        },
        "address_matrix": {
            "version": 4,
            "approved_version": 4,
            "self_terms": {"SPK_1": "tôi"},
            "cells": [
                {
                    "from": "SPK_1",
                    "to": "all",
                    "term": "mọi người",
                    "suggested_term": "mọi người",
                    "edited": False,
                    "line_count": 2,
                }
            ],
        },
        "segments": [
            {
                "id": 13,
                "start": 86.40,
                "end": 88.95,
                "speaker": "SPK_1",
                "addressee": "all",
                "text": "路上堵车了，对不起。",
                "words": [{"w": "路上", "start": 86.40, "end": 86.82}],
                "vi": "Đường kẹt xe quá, xin lỗi nhé.",
                "vi_edited": False,
                "vi_max_chars": 43,
                "address_mismatch": False,
                "translation": {"stale": False},
                "tts_stale": False,
                "tts": {
                    "audio": "tts/13.wav",
                    "duration": 2.47,
                    "target_duration": 2.55,
                    "duration_mode": 2,
                    "speed": 1.0,
                    "hash": "a07c3e9b14d2f68e",
                },
            }
        ],
    }
    assert list(validator.iter_errors(export)) == []
    jobfile.validate_job(export)


def test_unknown_fields_are_allowed(
    load_fixture: Callable[[str], dict[str, Any]], validator: Draft202012Validator
) -> None:
    job = load_fixture("job_7k2m9qxa_completed")
    job["x_new_top"] = 1
    job["options"]["x_new_option"] = {"a": 1}
    job["speakers"]["SPK_0"]["x_new"] = True
    job["segments"][0]["x_new"] = [1]
    job["segments"][0]["tts"]["x_new"] = "giữ"
    job["address_matrix"]["cells"][0]["x_new"] = None
    job["task_params"] = {
        "seg_00012": {
            "task_id": "task_k2p9x4mz",
            "seed": 42,
            "duration_mode": 1,
            "target_duration": 2.68,
            "duration_factor": 1.1,
            "x_new": 0,
        }
    }
    assert list(validator.iter_errors(job)) == []


def _mut(path: list[Any], value: Any) -> Callable[[dict[str, Any]], None]:
    def apply(job: dict[str, Any]) -> None:
        target: Any = job
        for key in path[:-1]:
            target = target[key]
        if value is _DELETE:
            del target[path[-1]]
        else:
            target[path[-1]] = value

    return apply


_DELETE = object()

INVALID_CASES = [
    ("id dạng chuỗi API", ["segments", 0, "id"], "seg_00012"),
    ("id bằng 0", ["segments", 0, "id"], 0),
    ("nhãn nhân vật viết thường", ["segments", 0, "speaker"], "spk_0"),
    ("người nghe lạ", ["segments", 0, "addressee"], "everyone"),
    ("thiếu text", ["segments", 0, "text"], _DELETE),
    ("start âm", ["segments", 0, "start"], -0.5),
    ("đường dẫn tuyệt đối", ["video"], "/data/jobs/job_7k2m9qxa/input/source.mp4"),
    ("đường dẫn thoát ra ngoài", ["background"], "../job_other/stems/bgm.wav"),
    ("đường dẫn có .. ở giữa", ["segments", 0, "tts", "audio"], "tts/../../x.wav"),
    ("trạng thái lạ", ["status"], "done"),
    ("source_lang lạ", ["options", "source_lang"], "ja"),
    ("duration_mode 4", ["options", "tts", "duration_mode"], 4),
    ("max_atempo < 1", ["options", "mix", "max_atempo"], 0.9),
    ("default_voice lạ", ["options", "tts", "default_voice"], "giọng_1"),
    ("voice_mode lạ", ["speakers", "SPK_0", "voice_mode"], "auto"),
    ("voice_id sai dạng", ["speakers", "SPK_1", "voice_id"], "voice_ABC"),
    ("khoá speakers sai dạng", ["speakers", "spk_9"], {"voice_mode": "clone"}),
    ("relation lạ", ["speakers", "SPK_0", "relation", "age_group"], "child"),
    ("ref_source lạ", ["speakers", "SPK_0", "ref_source"], "ai"),
    ("ô ma trận thiếu term", ["address_matrix", "cells", 0, "term"], _DELETE),
    ("ô ma trận gửi tới lạ", ["address_matrix", "cells", 0, "to"], "nhóm"),
    ("version 0", ["address_matrix", "version"], 0),
    ("approved_at sai kiểu", ["address_matrix", "approved_at"], 20261007),
    ("tts thiếu audio", ["segments", 0, "tts", "audio"], _DELETE),
    ("strategy lạ", ["segments", 0, "tts", "strategy"], "magic"),
    ("vi_max_chars âm", ["segments", 0, "vi_max_chars"], -1),
    ("flags không phải bool", ["segments", 0, "flags", "too_long"], "yes"),
    ("outputs thiếu tts_adapter", ["outputs", "tts_adapter"], _DELETE),
    ("job_id sai dạng", ["job_id"], "job_ILOU1234"),
    ("thiếu segments", ["segments"], _DELETE),
    ("task_params khoá sai", ["task_params"], {"12": {"task_id": "task_k2p9x4mz"}}),
    ("duration_factor ngoài khoảng", ["task_params"], {"seg_00012": {"duration_factor": 3.0}}),
]


@pytest.mark.parametrize(("label", "path", "value"), INVALID_CASES, ids=[c[0] for c in INVALID_CASES])
def test_invalid_jobs_are_rejected(
    label: str,
    path: list[Any],
    value: Any,
    load_fixture: Callable[[str], dict[str, Any]],
    validator: Draft202012Validator,
) -> None:
    job = copy.deepcopy(load_fixture("job_7k2m9qxa_completed"))
    _mut(path, value)(job)
    errors = list(validator.iter_errors(job))
    assert errors, f"schema phải từ chối: {label}"
