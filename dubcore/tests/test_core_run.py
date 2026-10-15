"""CLI python -m dubcore.run: dựng cfg, gọi hàm khâu/tác vụ/nghe thử, ánh xạ lỗi, mã thoát, kênh tiến độ.

Phần đầu gọi dubcore.core.run.execute() trong tiến trình test với MemoryChannel và module khâu giả; phần sau
chạy tiến trình con thật (fixture run_cli) để kiểm mã thoát, stdout chỉ có JSON, --progress-fd và SIGTERM.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import subprocess
import sys
import time
import types
from pathlib import Path
from typing import Any, Callable

import pytest

from dubcore.core import jobfile, progress, stage_api
from dubcore.core.interfaces import AdapterError, Stage, StageError
from dubcore.core.run import execute

REPO = Path(__file__).resolve().parents[2]


class OutOfMemoryError(RuntimeError):
    pass


class Fake:
    """Module khâu giả: ghi lại lời gọi, báo tiến độ, ném lỗi theo cấu hình."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.raise_exc: BaseException | None = None
        self.fail_segments: dict[str, BaseException] = {}
        self.write_job: dict[str, Any] | None = None
        self.module = types.ModuleType("dubcore_test_fake_stage")
        self.module.run = self.run  # type: ignore[attr-defined]
        self.module.run_task = self.run_task  # type: ignore[attr-defined]
        self.module.run_preview = self.run_preview  # type: ignore[attr-defined]

    def run(self, job_dir: Path, cfg: dict[str, Any], prog: Any) -> None:
        self.calls.append({"kind": "stage", "job_dir": job_dir, "cfg": cfg})
        prog(0.5, "nửa đường")
        if self.raise_exc is not None:
            raise self.raise_exc
        if self.write_job is not None:
            with jobfile.edit(job_dir) as job:
                job.update(self.write_job)
        prog(1.0, "xong")

    def run_task(
        self, task: str, job_dir: Path, cfg: dict[str, Any], segment_ids: list[str], prog: Any
    ) -> Any:
        self.calls.append(
            {"kind": "task", "task": task, "job_dir": job_dir, "cfg": cfg, "segments": segment_ids}
        )
        if self.raise_exc is not None:
            raise self.raise_exc

        def one(sid: str) -> dict[str, Any]:
            if sid in self.fail_segments:
                raise self.fail_segments[sid]
            return {"duration": 2.5}

        return stage_api.run_segments(task, segment_ids, one, prog, cfg.get("task_params"))

    def run_preview(self, task_file: Path, cfg: dict[str, Any], prog: Any) -> Any:
        self.calls.append({"kind": "preview", "task_file": task_file, "cfg": cfg})
        items = json.loads(task_file.read_text(encoding="utf-8"))["items"]

        def one(item: Any) -> dict[str, Any]:
            if item.get("text") == "lỗi":
                raise AdapterError("EMPTY_AUDIO", "không ra tiếng")
            return {"duration": 2.41, "out": item["out"]}

        return stage_api.run_items(items, one, prog)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Fake:
    f = Fake()
    monkeypatch.setitem(sys.modules, f.module.__name__, f.module)
    for st in list(stage_api.STAGE_ENTRYPOINTS):
        monkeypatch.setitem(stage_api.STAGE_ENTRYPOINTS, st, (f.module.__name__, "run"))
    for task in list(stage_api.TASK_ENTRYPOINTS):
        monkeypatch.setitem(stage_api.TASK_ENTRYPOINTS, task, (f.module.__name__, "run_task"))
    monkeypatch.setattr(stage_api, "PREVIEW_ENTRYPOINT", (f.module.__name__, "run_preview"))
    monkeypatch.setenv("DUB_CONFIG", str(REPO / "configs" / "pipeline.yaml"))
    monkeypatch.setenv("DUB_PROFILE", "dev")
    monkeypatch.delenv("DUBCORE_FAKE_OOM", raising=False)
    monkeypatch.delenv("DUB_VALIDATE_JOB", raising=False)
    return f


def run(args: list[str]) -> tuple[int, progress.MemoryChannel]:
    ch = progress.MemoryChannel()
    code = execute(args, ch)
    return code, ch


# ---- Khâu: dựng cfg ----


def test_stage_success_builds_cfg(
    fake: Fake, make_job_dir: Callable[..., Path], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="dubcore")  # main() đặt mức INFO; execute() trong test thì không
    job_dir = make_job_dir("job_7k2m9qxa_after_extract")
    code, ch = run(["extract", "--job-dir", str(job_dir), "--profile", "dev"])
    assert code == 0
    assert [e["event"] for e in ch.events] == ["started", "progress", "progress", "done"]
    assert all(e.get("stage") == "extract" for e in ch.events)
    started, done = ch.events[0], ch.events[-1]
    assert (
        started["adapter"] == "ffmpeg_extract" and started["profile"] == "dev" and started["oom_level"] == 0
    )
    assert done["adapter"] == "ffmpeg_extract" and done["elapsed_sec"] >= 0 and "summary" not in done
    cfg = fake.calls[0]["cfg"]
    assert fake.calls[0]["job_dir"] == job_dir.resolve()
    assert cfg["stage"] == "extract" and cfg["command"] == "extract" and cfg["interface_version"] == "1.0"
    assert cfg["profile"] == "dev" and cfg["device"] == "cpu" and cfg["degrade"] == 0 == cfg["oom_level"]
    assert list(cfg["stages"]) == ["extract"]
    assert cfg["stages"]["extract"]["params"] == {"asr_sr": 16000, "sep_sr": 44100, "thumbnail_at": 0.1,
                                                  "preview": True}
    assert cfg["run"] == {"run_no": 1, "from_stage": None, "only_stale": False, "keep_manual_edits": True}
    assert cfg["options"]["translation"]["glossary"] == [{"src": "老张", "vi": "Lão Trương"}]
    assert cfg["options"]["tts"]["duration_mode"] == 2
    assert set(cfg["paths"]) == {"data_dir", "jobs_dir", "voices_dir", "models_dir"}
    assert "task_params" not in cfg
    log = (job_dir / "logs" / "extract.log").read_text(encoding="utf-8")
    assert "bắt đầu extract" in log and "xong extract" in log


def test_tts_preset_resolution(fake: Fake, make_job_dir: Callable[..., Path]) -> None:
    job_dir = make_job_dir("job_7k2m9qxa_after_translate")
    assert run(["tts", "--job-dir", str(job_dir), "--profile", "dev"])[0] == 0
    cfg = fake.calls[-1]["cfg"]
    assert (cfg["adapter"], cfg["preset"]) == ("mock", "mock")  # options.tts.adapter mặc định -> mock ở dev
    assert cfg["stages_default"]["tts"]["adapter"] == "mock"

    assert (
        run(
            [
                "tts",
                "--job-dir",
                str(job_dir),
                "--profile",
                "gpu12",
                "--preset",
                "f5tts_vi",
                "--oom-level",
                "1",
            ]
        )[0]
        == 0
    )
    cfg = fake.calls[-1]["cfg"]
    assert (cfg["adapter"], cfg["preset"], cfg["degrade"], cfg["device"]) == (
        "f5tts_vi",
        "f5tts_vi",
        1,
        "cuda",
    )
    assert cfg["stages"]["tts"]["params"]["nfe_step"] == 16
    assert cfg["stages_default"]["tts"]["adapter"] == "indextts25_vi"

    assert run(["tts", "--job-dir", str(job_dir), "--profile", "gpu12", "--degrade", "1"])[0] == 0
    cfg = fake.calls[-1]["cfg"]
    assert (
        cfg["preset"] == "indextts25_vi"
        and cfg["stages"]["tts"]["params"]["max_text_tokens_per_segment"] == 60
    )

    assert run(["tts", "--job-dir", str(job_dir), "--profile", "gpu12", "--adapter", "mms_tts_vie"])[0] == 0
    cfg = fake.calls[-1]["cfg"]
    assert (cfg["adapter"], cfg["preset"]) == ("mms_tts_vie", "mms_tts_vie")
    assert cfg["stages"]["tts"]["params"] == {} and cfg["stages"]["tts"]["seed"] == 1234


def test_job_options_select_adapter(fake: Fake, make_job_dir: Callable[..., Path]) -> None:
    def opts(job: dict[str, Any]) -> None:
        job["options"]["tts"]["adapter"] = "vixtts"
        job["options"]["diarize"]["enabled"] = False
        job["run"] = {"run_no": 3, "from_stage": "tts", "only_stale": True}

    job_dir = make_job_dir("job_7k2m9qxa_after_translate", mutate=opts)
    assert run(["tts", "--job-dir", str(job_dir), "--profile", "gpu12"])[0] == 0
    cfg = fake.calls[-1]["cfg"]
    assert cfg["preset"] == "vixtts" and cfg["stages"]["tts"]["params"]["language"] == "vi"
    assert cfg["run"] == {"run_no": 3, "from_stage": "tts", "only_stale": True, "keep_manual_edits": True}
    assert run(["diarize", "--job-dir", str(job_dir), "--profile", "gpu12"])[0] == 0
    assert fake.calls[-1]["cfg"]["adapter"] == "single_speaker"
    assert "tts_sec_per_syllable" not in fake.calls[-1]["cfg"]
    assert run(["translate", "--job-dir", str(job_dir), "--profile", "gpu12"])[0] == 0
    assert fake.calls[-1]["cfg"]["tts_sec_per_syllable"] == 0.22  # preset vixtts ghim 0,22


# ---- Ánh xạ lỗi và mã thoát ----


@pytest.mark.parametrize(
    ("command", "exc", "code", "exit_code", "adapter_code"),
    [
        (
            "tts",
            OutOfMemoryError("CUDA out of memory. Tried to allocate 2.00 GiB"),
            "GPU_OUT_OF_MEMORY",
            10,
            "GPU_OUT_OF_MEMORY",
        ),
        (
            "asr",
            RuntimeError("CUDA failed with error out of memory; CUDA out of memory"),
            "GPU_OUT_OF_MEMORY",
            10,
            "GPU_OUT_OF_MEMORY",
        ),
        (
            "separate",
            AdapterError("MODEL_LOAD_FAILED", "thiếu checkpoint"),
            "MODEL_LOAD_FAILED",
            11,
            "MODEL_LOAD_FAILED",
        ),
        ("asr", AdapterError("NO_SPEECH_DETECTED"), "NO_SPEECH_DETECTED", 12, "NO_SPEECH_DETECTED"),
        (
            "asr",
            AdapterError("LANGUAGE_NOT_SUPPORTED", detected_lang="ja"),
            "LANGUAGE_NOT_SUPPORTED",
            13,
            "LANGUAGE_NOT_SUPPORTED",
        ),
        (
            "extract",
            AdapterError("FFMPEG_FAILED", "ffmpeg lỗi", stderr_tail="..."),
            "FFMPEG_FAILED",
            14,
            "FFMPEG_FAILED",
        ),
        ("tts", AdapterError("REF_TEXT_REQUIRED"), "TTS_FAILED", 15, "REF_TEXT_REQUIRED"),
        ("tts", AdapterError("LANGUAGE_NOT_SUPPORTED"), "TTS_FAILED", 15, "LANGUAGE_NOT_SUPPORTED"),
        ("tts", KeyError("x"), "TTS_FAILED", 15, "KeyError"),
        ("separate", KeyError("x"), "STAGE_FAILED", 1, "KeyError"),
        (
            "translate",
            StageError("ADDRESS_MATRIX_NOT_APPROVED", "ma trận chưa duyệt", {"version": 3}),
            "ADDRESS_MATRIX_NOT_APPROVED",
            1,
            "ADDRESS_MATRIX_NOT_APPROVED",
        ),
        (
            "mix",
            AdapterError("INVALID_ADAPTER_PARAMS", "sai tham số"),
            "MODEL_LOAD_FAILED",
            11,
            "INVALID_ADAPTER_PARAMS",
        ),
    ],
)
def test_stage_errors_are_mapped(
    fake: Fake,
    make_job_dir: Callable[..., Path],
    command: str,
    exc: BaseException,
    code: str,
    exit_code: int,
    adapter_code: str,
) -> None:
    fake.raise_exc = exc
    job_dir = make_job_dir("job_7k2m9qxa_after_translate")
    rc, ch = run([command, "--job-dir", str(job_dir), "--profile", "dev"])
    assert rc == exit_code
    last = ch.events[-1]
    assert last["event"] == "error" and last["code"] == code and last["exit_code"] == exit_code
    assert last["details"]["adapter_code"] == adapter_code
    assert last["stage"] == command and last["command"] == command
    assert "adapter" in last["details"]
    if code == "GPU_OUT_OF_MEMORY":
        assert last["details"]["profile"] == "dev" and last["details"]["oom_level"] == 0
    assert "lỗi" in (job_dir / "logs" / f"{command}.log").read_text(encoding="utf-8")


def test_missing_stage_module_is_model_load_failed(
    fake: Fake, make_job_dir: Callable[..., Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    job_dir = make_job_dir()
    monkeypatch.setitem(stage_api.STAGE_ENTRYPOINTS, Stage.MIX, ("dubcore_test_khong_co_module", "run"))
    rc, ch = run(["mix", "--job-dir", str(job_dir), "--profile", "dev"])
    assert rc == 11
    err = ch.events[-1]
    assert err["code"] == "MODEL_LOAD_FAILED"
    assert err["details"]["adapter_code"] == "STAGE_MODULE_NOT_FOUND"
    assert err["details"]["module"] == "dubcore_test_khong_co_module"
    monkeypatch.setitem(stage_api.STAGE_ENTRYPOINTS, Stage.MIX, ("json", "run"))  # module có, hàm không
    rc, ch = run(["mix", "--job-dir", str(job_dir), "--profile", "dev"])
    assert rc == 11 and ch.events[-1]["details"]["function"] == "run"
    monkeypatch.setitem(
        stage_api.TASK_ENTRYPOINTS, "synthesize", ("dubcore_test_khong_co_module", "run_task")
    )
    rc, ch = run(
        [
            "synthesize",
            "--job-dir",
            str(make_job_dir("job_7k2m9qxa_completed", name="j2")),
            "--profile",
            "dev",
            "--segments",
            "seg_00012",
        ]
    )
    assert rc == 11 and ch.events[-1]["code"] == "MODEL_LOAD_FAILED"


def test_missing_job_json(fake: Fake, tmp_path: Path) -> None:
    (tmp_path / "job_x").mkdir()
    rc, ch = run(["extract", "--job-dir", str(tmp_path / "job_x"), "--profile", "dev"])
    assert rc == 1 and ch.events[-1]["details"]["adapter_code"] == "JobFileError"
    rc, ch = run(["tts", "--job-dir", str(tmp_path / "job_x"), "--profile", "dev"])
    assert rc == 15 and ch.events[-1]["code"] == "TTS_FAILED"
    assert not fake.calls


def test_unknown_profile_and_preset(fake: Fake, make_job_dir: Callable[..., Path]) -> None:
    job_dir = make_job_dir()
    for args in (["--profile", "gpu99"], ["--profile", "gpu12", "--preset", "khong_co"]):
        rc, ch = run(["tts", "--job-dir", str(job_dir), *args])
        assert rc == 11
        assert ch.events[-1]["details"]["adapter_code"] == "INVALID_ADAPTER_PARAMS"


def test_fake_oom_respects_oom_level(
    fake: Fake, make_job_dir: Callable[..., Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    job_dir = make_job_dir()
    monkeypatch.setenv("DUBCORE_FAKE_OOM", "1")
    rc, ch = run(["separate", "--job-dir", str(job_dir), "--profile", "dev"])
    assert rc == 10 and ch.events[-1]["code"] == "GPU_OUT_OF_MEMORY" and not fake.calls
    assert run(["separate", "--job-dir", str(job_dir), "--profile", "dev", "--oom-level", "1"])[0] == 0
    monkeypatch.setenv("DUBCORE_FAKE_OOM", "2")
    assert run(["separate", "--job-dir", str(job_dir), "--profile", "dev", "--degrade", "1"])[0] == 10
    monkeypatch.setenv("DUBCORE_FAKE_OOM", "0")
    assert run(["separate", "--job-dir", str(job_dir), "--profile", "dev"])[0] == 0


def test_validate_job_after_stage(
    fake: Fake, make_job_dir: Callable[..., Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    job_dir = make_job_dir()
    monkeypatch.setenv("DUB_VALIDATE_JOB", "1")
    fake.write_job = {"vocals": "stems/vocals.wav"}
    assert run(["separate", "--job-dir", str(job_dir), "--profile", "dev"])[0] == 0
    fake.write_job = {"vocals": "/tuyet/doi.wav"}
    rc, ch = run(["separate", "--job-dir", str(job_dir), "--profile", "dev"])
    assert rc == 1 and ch.events[-1]["details"]["adapter_code"] == "JobSchemaError"


# ---- Tác vụ lẻ ----


def test_synthesize_reports_each_segment(fake: Fake, make_job_dir: Callable[..., Path]) -> None:
    def params(job: dict[str, Any]) -> None:
        job["task_params"] = {
            "seg_00012": {
                "task_id": "task_k2p9x4mz",
                "seed": 42,
                "duration_mode": 2,
                "target_duration": 2.68,
            },
            "seg_00013": {"task_id": "task_r4d8w2nc", "seed": 7},
        }

    job_dir = make_job_dir("job_7k2m9qxa_completed", mutate=params)
    fake.fail_segments = {"seg_00013": AdapterError("REF_TEXT_REQUIRED", "thiếu văn bản mẫu")}
    rc, ch = run(
        [
            "synthesize",
            "--job-dir",
            str(job_dir),
            "--profile",
            "dev",
            "--segments",
            "seg_00012,seg_00013,seg_00012",
        ]
    )
    assert rc == 0
    call = fake.calls[-1]
    assert call["task"] == "synthesize" and call["segments"] == ["seg_00012", "seg_00013"]
    assert call["cfg"]["stage"] == "tts" and call["cfg"]["command"] == "synthesize"
    assert call["cfg"]["task_params"]["seg_00012"]["seed"] == 42
    assert ch.of("segment_done") == [
        {"event": "segment_done", "segment_id": "seg_00012", "task_id": "task_k2p9x4mz", "duration": 2.5}
    ]
    failed = ch.of("segment_failed")[0]
    assert failed["task_id"] == "task_r4d8w2nc" and failed["error"]["code"] == "TTS_FAILED"
    assert failed["error"]["details"] == {"adapter_code": "REF_TEXT_REQUIRED", "segment_id": "seg_00013"}
    assert ch.events[-1]["event"] == "done"
    assert ch.events[-1]["summary"] == {"done": ["seg_00012"], "failed": ["seg_00013"]}


def test_oom_in_one_segment_stops_the_batch(fake: Fake, make_job_dir: Callable[..., Path]) -> None:
    job_dir = make_job_dir("job_7k2m9qxa_completed")
    fake.fail_segments = {"seg_00012": OutOfMemoryError("CUDA out of memory")}
    rc, ch = run(
        ["synthesize", "--job-dir", str(job_dir), "--profile", "dev", "--segments", "seg_00012,seg_00013"]
    )
    assert rc == 10 and not ch.of("segment_done") and ch.events[-1]["code"] == "GPU_OUT_OF_MEMORY"


def test_translate_tasks(fake: Fake, make_job_dir: Callable[..., Path]) -> None:
    job_dir = make_job_dir("job_7k2m9qxa_after_diarize")
    rc, ch = run(["address_suggest", "--job-dir", str(job_dir), "--profile", "dev"])
    assert rc == 0 and fake.calls[-1]["task"] == "address_suggest" and fake.calls[-1]["segments"] == []
    assert fake.calls[-1]["cfg"]["stage"] == "translate"
    # ngân sách âm tiết: tốc độ nói của giọng TTS job sẽ dùng (profile dev: mock 0,22 s/âm tiết; ADR 0993)
    assert fake.calls[-1]["cfg"]["tts_sec_per_syllable"] == 0.22
    fake.fail_segments = {"seg_00012": KeyError("x")}
    rc, ch = run(["shorten", "--job-dir", str(job_dir), "--profile", "dev", "--segments", "seg_00012"])
    assert rc == 0 and ch.of("segment_failed")[0]["error"]["code"] == "STAGE_FAILED"
    rc, ch = run(["retranslate", "--job-dir", str(job_dir), "--profile", "dev", "--segments", "seg_00099"])
    assert rc == 1 and ch.events[-1]["details"]["adapter_code"] == "SegmentNotFoundError"
    rc, ch = run(["synthesize", "--job-dir", str(job_dir), "--profile", "dev", "--segments", "seg_00099"])
    assert rc == 15 and ch.events[-1]["code"] == "TTS_FAILED"


@pytest.mark.parametrize(
    "args",
    [
        ["synthesize"],
        ["retranslate", "--segments", ""],
        ["tts", "--segments", "seg_00012"],
        ["shorten", "--segments", "12"],
    ],
)
def test_task_segment_validation(fake: Fake, make_job_dir: Callable[..., Path], args: list[str]) -> None:
    rc, ch = run([*args, "--job-dir", str(make_job_dir()), "--profile", "dev"])
    assert rc == 11
    assert ch.events[-1]["code"] == "MODEL_LOAD_FAILED"
    assert ch.events[-1]["details"]["adapter_code"] == "INVALID_ADAPTER_PARAMS"
    assert not fake.calls


# ---- Nghe thử ----


def test_preview(fake: Fake, tmp_path: Path) -> None:
    task_file = tmp_path / "task_9w3c5h7e.json"
    task_file.write_text(
        json.dumps(
            {
                "adapter": "f5tts_vi",
                "items": [
                    {
                        "task_id": "task_9w3c5h7e",
                        "text": "Sao giờ anh mới tới?",
                        "ref_audio": "/data/voices/voice_3h8d1x7k.wav",
                        "ref_text": None,
                        "seed": 42,
                        "out": "/data/voices/tmp/task_9w3c5h7e.wav",
                    },
                    {"task_id": "task_aaaaaaaa", "text": "lỗi", "out": "/data/voices/tmp/task_aaaaaaaa.wav"},
                ],
            }
        ),
        encoding="utf-8",
    )
    rc, ch = run(["preview", "--task-file", str(task_file), "--profile", "gpu12"])
    assert rc == 0
    cfg = fake.calls[-1]["cfg"]
    assert cfg["command"] == "preview" and cfg["stage"] == "tts" and cfg["task_file"] == str(task_file)
    assert (cfg["adapter"], cfg["preset"]) == ("f5tts_vi", "f5tts_vi")
    assert ch.of("task_done") == [
        {
            "event": "task_done",
            "task_id": "task_9w3c5h7e",
            "duration": 2.41,
            "out": "/data/voices/tmp/task_9w3c5h7e.wav",
        }
    ]
    assert ch.of("task_failed")[0]["error"]["code"] == "TTS_FAILED"
    assert ch.events[-1]["summary"] == {"done": ["task_9w3c5h7e"], "failed": ["task_aaaaaaaa"]}
    rc, ch = run(["preview", "--task-file", str(task_file), "--profile", "dev"])
    assert rc == 0 and fake.calls[-1]["cfg"]["adapter"] == "f5tts_vi"  # preset rõ ràng thắng profile
    task_file.write_text(json.dumps({"adapter": "indextts25_vi", "items": []}), encoding="utf-8")
    assert run(["preview", "--task-file", str(task_file), "--profile", "dev"])[0] == 0
    assert fake.calls[-1]["cfg"]["adapter"] == "mock"


def test_preview_bad_task_file(fake: Fake, tmp_path: Path) -> None:
    rc, ch = run(["preview", "--task-file", str(tmp_path / "khong_co.json"), "--profile", "dev"])
    assert rc == 15 and ch.events[-1]["details"]["adapter_code"] == "TaskFileError"
    bad = tmp_path / "bad.json"
    bad.write_text('{"adapter": "x"}', encoding="utf-8")
    assert run(["preview", "--task-file", str(bad), "--profile", "dev"])[0] == 15


# ---- Sai cú pháp ----


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["bogus", "--job-dir", "/tmp/x"],
        ["tts"],
        ["tts", "--job-dir", "/tmp/x", "--task-file", "/tmp/t.json"],
        ["tts", "--job-dir", "/tmp/x", "thừa"],
        ["tts", "--job-dir", "/tmp/x", "--oom-level", "-1"],
        ["tts", "--job-dir", "/tmp/x", "--oom-level", "một"],
        ["tts", "--job-dir", "/tmp/x", "--strict"],
        ["preview", "--profile", "dev"],
        ["preview", "--task-file", "/tmp/t.json", "--job-dir", "/tmp/x"],
        ["selfcheck", "--job-dir", "/tmp/x"],
    ],
)
def test_usage_errors_exit_2(fake: Fake, args: list[str]) -> None:
    rc, ch = run(args)
    assert rc == 2
    assert ch.events == [
        {
            "event": "error",
            "exit_code": 2,
            "code": "STAGE_FAILED",
            "message": ch.events[0]["message"],
            "details": {"adapter_code": "USAGE_ERROR"},
        }
    ]
    assert ch.events[0]["message"].startswith("sai cú pháp lệnh")
    assert not fake.calls


# ---- selfcheck (trong tiến trình) ----


def test_selfcheck_in_process(fake: Fake, registry_sandbox: Any) -> None:
    from dubcore.core.interfaces import AdapterBase, Capabilities

    class Loadable(AdapterBase):
        loads = 0

        def __init__(self) -> None:
            self.capabilities = Capabilities(languages=frozenset({"vi"}), license="test")

        def load(self) -> None:
            type(self).loads += 1

    registry_sandbox.register("tts", "fakeload", venv="core")(Loadable)
    rc, ch = run(["selfcheck", "--profile", "dev", "tts.fakeload", "tts.khong_co", "--load"])
    assert rc == 0
    report = ch.events[-1]["selfcheck"]
    targets = {t["target"]: t for t in report["targets"]}
    assert targets["tts.fakeload"]["ok"] is True and targets["tts.fakeload"]["load"]["ok"] is True
    assert Loadable.loads == 1
    assert targets["tts.khong_co"]["error"]["code"] == "ADAPTER_NOT_FOUND"
    stages = {s["stage"]: s for s in report["stages"]}
    assert list(stages) == ["extract", "separate", "asr", "diarize", "translate", "tts", "mix"]
    assert stages["tts"]["entrypoint"]["ok"] is True  # module giả của fixture fake
    assert stages["asr"]["sub_stages"][0]["stage"] == "align"
    assert stages["diarize"]["disabled_mode"]["adapter"] == "single_speaker"
    assert {t["task"] for t in report["tasks"]} == {
        "retranslate",
        "shorten",
        "address_suggest",
        "synthesize",
        "preview",
    }
    assert any("tts.khong_co" in p for p in report["problems"])
    rc, ch = run(["selfcheck", "--profile", "dev", "--strict"])
    assert rc == 1
    rc, ch = run(["selfcheck", "--profile", "khong_co"])
    assert rc == 0 and ch.events[-1]["selfcheck"]["problems"] == ["không có profile khong_co trong cấu hình"]


# ---- Tiến trình con thật ----

FAKE_MODULE = """
import os, sys, time
from dubcore.core import jobfile
from dubcore.core.interfaces import AdapterError

class OutOfMemoryError(RuntimeError):
    pass

def run(job_dir, cfg, progress):
    print("print của thư viện")
    os.write(1, b"ghi thang fd 1\\n")
    progress(0.5, "nửa đường")
    mode = os.environ.get("FAKE_MODE", "ok")
    if mode == "oom":
        raise OutOfMemoryError("CUDA out of memory. Tried to allocate 2.00 GiB")
    if mode == "adapter":
        raise AdapterError(os.environ["FAKE_CODE"], "lỗi giả")
    if mode == "sleep":
        time.sleep(60)
    with jobfile.edit(job_dir) as job:
        job["fake_stage"] = {"stage": cfg["stage"], "adapter": cfg["adapter"]}
    progress(1.0, "xong")
"""


def test_subprocess_success_keeps_stdout_clean(
    run_cli: Callable[..., Any], make_job_dir: Callable[..., Path]
) -> None:
    job_dir = make_job_dir()
    res = run_cli(
        ["extract", "--job-dir", str(job_dir), "--profile", "dev"],
        entrypoints={"extract": "fake_mod:run"},
        modules={"fake_mod": FAKE_MODULE},
    )
    assert res.returncode == 0, res.stderr
    assert not res.bad_lines  # stdout chỉ có JSON lines
    assert [e["event"] for e in res.events] == ["started", "progress", "progress", "done"]
    assert "print của thư viện" in res.stderr and "ghi thang fd 1" in res.stderr
    assert jobfile.load(job_dir)["fake_stage"] == {"stage": "extract", "adapter": "ffmpeg_extract"}
    assert "bắt đầu extract" in (job_dir / "logs" / "extract.log").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("command", "env", "exit_code", "code"),
    [
        ("tts", {"FAKE_MODE": "oom"}, 10, "GPU_OUT_OF_MEMORY"),
        ("tts", {"FAKE_MODE": "adapter", "FAKE_CODE": "REF_TEXT_REQUIRED"}, 15, "TTS_FAILED"),
        (
            "asr",
            {"FAKE_MODE": "adapter", "FAKE_CODE": "LANGUAGE_NOT_SUPPORTED"},
            13,
            "LANGUAGE_NOT_SUPPORTED",
        ),
        ("separate", {"FAKE_MODE": "adapter", "FAKE_CODE": "WEIRD"}, 1, "STAGE_FAILED"),
    ],
)
def test_subprocess_exit_codes(
    run_cli: Callable[..., Any],
    make_job_dir: Callable[..., Path],
    command: str,
    env: dict[str, str],
    exit_code: int,
    code: str,
) -> None:
    res = run_cli(
        [command, "--job-dir", str(make_job_dir()), "--profile", "dev"],
        entrypoints={command: "fake_mod:run"},
        modules={"fake_mod": FAKE_MODULE},
        env=env,
    )
    assert res.returncode == exit_code, res.stderr
    assert not res.bad_lines
    assert res.last["event"] == "error" and res.last["code"] == code and res.last["exit_code"] == exit_code
    assert "Traceback" in res.stderr


def test_subprocess_missing_module_and_fake_oom(
    run_cli: Callable[..., Any], make_job_dir: Callable[..., Path]
) -> None:
    job_dir = make_job_dir()
    res = run_cli(
        ["mix", "--job-dir", str(job_dir), "--profile", "dev"],
        entrypoints={"mix": "dubcore_test_khong_co_module:run"},
    )
    assert res.returncode == 11 and res.last["details"]["adapter_code"] == "STAGE_MODULE_NOT_FOUND"
    mods = {"fake_mod": FAKE_MODULE}
    res = run_cli(
        ["tts", "--job-dir", str(job_dir), "--profile", "dev"],
        entrypoints={"tts": "fake_mod:run"},
        modules=mods,
        env={"DUBCORE_FAKE_OOM": "1"},
    )
    assert res.returncode == 10 and res.last["code"] == "GPU_OUT_OF_MEMORY"
    res = run_cli(
        ["tts", "--job-dir", str(job_dir), "--profile", "dev", "--oom-level", "1"],
        entrypoints={"tts": "fake_mod:run"},
        modules=mods,
        env={"DUBCORE_FAKE_OOM": "1"},
    )
    assert res.returncode == 0, res.stderr


def test_subprocess_progress_fd(run_cli: Callable[..., Any], make_job_dir: Callable[..., Path]) -> None:
    r, w = os.pipe()
    try:
        res = run_cli(
            ["extract", "--job-dir", str(make_job_dir()), "--profile", "dev", "--progress-fd", str(w)],
            entrypoints={"extract": "fake_mod:run"},
            modules={"fake_mod": FAKE_MODULE},
            pass_fds=(w,),
        )
    finally:
        os.close(w)
    with os.fdopen(r, "rb") as f:
        events = [progress.parse_event(line) for line in f.read().decode("utf-8").splitlines()]
    assert res.returncode == 0, res.stderr
    assert res.stdout == ""  # stdout gốc không nhận gì
    assert [e["event"] for e in events if e] == ["started", "progress", "progress", "done"]
    assert "print của thư viện" in res.stderr


def test_subprocess_usage_error(run_cli: Callable[..., Any]) -> None:
    res = run_cli(["khong_co_lenh"])
    assert res.returncode == 2
    assert res.events == [res.last] and res.last["details"]["adapter_code"] == "USAGE_ERROR"
    assert "usage" in res.stderr.lower()


def test_subprocess_sigterm_exits_quickly(tmp_path: Path, make_job_dir: Callable[..., Path]) -> None:
    mod_dir = tmp_path / "mods"
    mod_dir.mkdir()
    (mod_dir / "fake_mod.py").write_text(FAKE_MODULE, encoding="utf-8")
    launcher = mod_dir / "launch.py"
    launcher.write_text(
        "import sys\nfrom dubcore.core import stage_api\nfrom dubcore.core.interfaces import Stage\n"
        "stage_api.STAGE_ENTRYPOINTS[Stage.SEPARATE] = ('fake_mod', 'run')\n"
        "from dubcore.core.run import main\nraise SystemExit(main(sys.argv[1:]))\n",
        encoding="utf-8",
    )
    env = {
        **os.environ,
        "PYTHONPATH": str(mod_dir),
        "FAKE_MODE": "sleep",
        "DUB_CONFIG": str(REPO / "configs" / "pipeline.yaml"),
    }
    proc = subprocess.Popen(
        [sys.executable, str(launcher), "separate", "--job-dir", str(make_job_dir()), "--profile", "dev"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        start_new_session=True,
    )
    assert proc.stdout is not None
    seen = []
    for line in proc.stdout:  # chờ tới khi khâu đã chạy
        seen.append(json.loads(line)["event"])
        if seen[-1] == "progress":
            break
    t0 = time.monotonic()
    os.killpg(proc.pid, signal.SIGTERM)
    rc = proc.wait(timeout=5)
    assert time.monotonic() - t0 < 5
    assert rc == 128 + signal.SIGTERM
    assert b"SIGTERM" in proc.stderr.read()  # type: ignore[union-attr]


def test_subprocess_selfcheck_dev(run_cli: Callable[..., Any]) -> None:
    res = run_cli(["selfcheck", "--profile", "dev"])
    assert res.returncode == 0, res.stderr
    assert [e["event"] for e in res.events] == ["done"]
    report = res.last["selfcheck"]
    assert report["profile"] == "dev" and len(report["stages"]) == 7
    assert "dubcore selfcheck · profile dev" in res.stderr


def test_subprocess_selfcheck_strict_fails_on_broken_profile(
    run_cli: Callable[..., Any], tmp_path: Path
) -> None:
    cfg_text = (REPO / "configs" / "pipeline.yaml").read_text(encoding="utf-8")
    # Khối tts của profile dev có thể kèm duration...: chỉ đổi tên adapter, và chắc chắn đã đổi được.
    assert cfg_text.count("      tts: {adapter: mock,") == 1
    cfg_text = cfg_text.replace("      tts: {adapter: mock,", "      tts: {adapter: khong_co,")
    (tmp_path / "pipeline.yaml").write_text(cfg_text, encoding="utf-8")
    res = run_cli(
        ["selfcheck", "--profile", "dev", "--strict"], env={"DUB_CONFIG": str(tmp_path / "pipeline.yaml")}
    )
    assert res.returncode == 1
    assert any("tts: adapter khong_co" in p for p in res.last["selfcheck"]["problems"])


def test_python_m_dubcore_run_entrypoint(tmp_path: Path) -> None:
    """python -m dubcore.run chạy được từ thư mục bất kỳ (kể cả gốc repo, nơi có thư mục dubcore/ dự án)."""
    for cwd in (REPO, tmp_path):
        proc = subprocess.run(
            [sys.executable, "-m", "dubcore.run", "selfcheck", "--profile", "dev"],
            capture_output=True,
            text=True,
            cwd=str(cwd),
            timeout=120,
            env={**os.environ, "DUB_CONFIG": str(REPO / "configs" / "pipeline.yaml")},
        )
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout.splitlines()[-1])["event"] == "done"
