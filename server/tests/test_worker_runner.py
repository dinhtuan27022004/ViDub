"""Runner của worker: claim, tiến độ gộp, heartbeat, OOM hạ cấu hình, lỗi, huỷ, timeout, task lẻ, reconcile,
heartbeat worker và capabilities (Thiết kế hệ thống, Chạy model trên GPU; Giao diện nội bộ).

Tiến trình con là script giả tests/worker_fake_child.py (ghi sự kiện lên --progress-fd như dubcore.run);
orchestrator và jobfile_sync được thay bằng hàm ghi lại lời gọi để test chỉ kiểm phần của runner.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from collections.abc import Callable, Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from dubcore.core.config import config_fingerprint
from sqlalchemy import update

from app.core import storage
from app.core.heartbeat import cancel_key, read_gpu_capabilities, read_worker_status
from app.db.models import Job, JobStage, Task, Voice
from app.db.session import session_scope
from app.worker import runner
from tests.conftest import DEFAULT_JOB_OPTIONS

FAKE_CHILD = str(Path(__file__).with_name("worker_fake_child.py"))


class OrchestratorSpy:
    def __init__(self) -> None:
        self.finished: list[dict[str, Any]] = []
        self.cancelled: list[tuple[str, str]] = []
        self.tasks: list[dict[str, Any]] = []
        self.exported: list[tuple[str, Any, dict[str, Any]]] = []


@pytest.fixture
def spy(monkeypatch: pytest.MonkeyPatch) -> OrchestratorSpy:
    from app.core import jobfile_sync, orchestrator

    record = OrchestratorSpy()

    def on_stage_finished(job_id: str, stage: Any, ok: bool, error: Any, *, stats: Any = None) -> None:
        record.finished.append(
            {"job_id": job_id, "stage": str(stage), "ok": ok, "error": error, "stats": stats}
        )

    def on_stage_cancelled(job_id: str, stage: Any) -> None:
        record.cancelled.append((job_id, str(stage)))

    def on_task_finished(task_id: str, ok: bool, result: Any, error: Any, *, segment_ids: Any = ()) -> None:
        record.tasks.append(
            {"task_id": task_id, "ok": ok, "result": result, "error": error, "segment_ids": list(segment_ids)}
        )

    def export_job_json(
        db: Any, job_id: str, stage: Any, *, force: bool = False, task_params: Any = None
    ) -> Path:
        record.exported.append((job_id, stage, dict(task_params or {})))
        return storage.job_json_path(job_id)

    monkeypatch.setattr(orchestrator, "on_stage_finished", on_stage_finished)
    monkeypatch.setattr(orchestrator, "on_stage_cancelled", on_stage_cancelled)
    monkeypatch.setattr(orchestrator, "on_task_finished", on_task_finished)
    monkeypatch.setattr(jobfile_sync, "export_job_json", export_job_json)
    return record


@pytest.fixture
def context() -> Iterator[runner.RunnerContext]:
    runner.reset_context()
    ctx = runner.build_context("gpu", "gpu@test")
    yield ctx
    runner.reset_context()


def test_context_reloads_config_when_file_changes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Sửa pipeline.yaml hoặc file include khi worker đang chạy: lần lấy ngữ cảnh sau dùng cấu hình mới;
    file mới sai cú pháp thì giữ cấu hình cũ."""
    config = tmp_path / "pipeline.yaml"
    config.write_text("includes: [extra.yaml]\nmarker: 1\n", encoding="utf-8")
    base = runner.RunnerContext(
        kind="gpu", worker_id="gpu@test", profile="dev", config_path=config,
        cfg=runner.load_pipeline_config(config), config_fingerprint=config_fingerprint(config),
    )
    monkeypatch.setattr(runner, "_CONTEXT", base)
    assert runner.current_context("gpu") is base

    def edit(path: Path, text: str, tick: int) -> None:
        path.write_text(text, encoding="utf-8")
        os.utime(path, ns=(tick, tick))  # mtime khác hẳn, không phụ thuộc độ phân giải đồng hồ

    edit(config, "includes: [extra.yaml]\nmarker: 2\n", 10**18)
    assert runner.current_context("gpu").cfg["marker"] == 2
    assert runner.current_context("cpu").cfg["marker"] == 2

    edit(tmp_path / "extra.yaml", "marker: 3\n", 10**18 + 1)
    assert runner.current_context("gpu").cfg["marker"] == 3

    edit(config, "stages: [unclosed\n", 10**18 + 2)
    assert runner.current_context("gpu").cfg["marker"] == 3


@pytest.fixture
def running_job(make_user: Callable[..., Any], make_job: Callable[..., str]) -> Callable[..., str]:
    def _make(stage: str = "asr", *, attempt: int = 1, duration: float | None = 30.0, **kwargs: Any) -> str:
        owner = make_user()
        done = {"extract": "done", "separate": "done"} if stage == "asr" else {}
        job_id = make_job(
            owner, status="running", current_stage=stage, stages=done, duration=duration, **kwargs
        )
        with session_scope() as db:
            db.execute(
                update(JobStage)
                .where(JobStage.job_id == job_id, JobStage.stage == stage)
                .values(attempt=attempt)
            )
        return job_id

    return _make


def fake_command(monkeypatch: pytest.MonkeyPatch, *args: str) -> list[int]:
    """StageRunner.build_command chạy script giả; trả danh sách oom_level đã dùng."""
    levels: list[int] = []

    def build(self: runner.StageRunner, oom_level: int = 0) -> list[str]:
        levels.append(oom_level)
        cmd = [sys.executable, FAKE_CHILD, *args]
        if oom_level:
            cmd += ["--oom-level", str(oom_level)]
        return cmd

    monkeypatch.setattr(runner.StageRunner, "build_command", build)
    return levels


def stream_events(redis_client: Any, job_id: str) -> list[tuple[str, dict[str, Any]]]:
    return [
        (fields["event"], json.loads(fields["data"]))
        for _id, fields in redis_client.xrange(f"events:{job_id}")
    ]


def stage_row(job_id: str, stage: str) -> JobStage:
    with session_scope() as db:
        row = db.get(JobStage, (job_id, stage))
        assert row is not None
        db.expunge(row)
        return row


# ---- claim ----
def test_skip_when_attempt_mismatch_or_not_pending(
    running_job: Callable[..., str], context: runner.RunnerContext, spy: OrchestratorSpy, redis_client: Any
) -> None:
    job_id = running_job("asr", attempt=2)
    outcome = runner.StageRunner(job_id, runner.StageName.ASR, 1, context=context).run()
    assert outcome.status == "skipped"
    assert stage_row(job_id, "asr").status == "pending"
    assert spy.finished == [] and stream_events(redis_client, job_id) == []
    outcome = runner.StageRunner(job_id, runner.StageName.EXTRACT, 0, context=context).run()
    assert outcome.status == "skipped"  # extract đã done


def test_skip_when_job_not_running(
    make_user: Callable[..., Any],
    make_job: Callable[..., str],
    context: runner.RunnerContext,
    spy: OrchestratorSpy,
    redis_client: Any,
) -> None:
    job_id = make_job(make_user(), status="queued")
    assert runner.StageRunner(job_id, runner.StageName.EXTRACT, 0, context=context).run().status == "skipped"
    assert stage_row(job_id, "extract").status == "pending"


def test_cancel_requested_before_start_cancels_job(
    running_job: Callable[..., str], context: runner.RunnerContext, spy: OrchestratorSpy, redis_client: Any
) -> None:
    job_id = running_job("asr")
    with session_scope() as db:
        db.execute(update(Job).where(Job.id == job_id).values(cancel_requested=True))
    outcome = runner.StageRunner(job_id, runner.StageName.ASR, 1, context=context).run()
    assert outcome.status == "cancelled"
    assert spy.cancelled == [(job_id, "asr")]
    assert stage_row(job_id, "asr").status == "pending"


# ---- chạy xong ----
def test_done_path_progress_events_and_stats(
    running_job: Callable[..., str],
    context: runner.RunnerContext,
    spy: OrchestratorSpy,
    redis_client: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = running_job("asr")
    fake_command(monkeypatch, "done")
    outcome = runner.StageRunner(job_id, runner.StageName.ASR, 1, context=context).run()
    assert outcome.status == "done" and outcome.returncode == 0
    assert outcome.adapter == "fake_adapter" and outcome.oom_level == 0 and not outcome.degraded
    assert outcome.torch_reserved_peak_mb == 1300
    # Runner giao cho orchestrator với số đo; khâu vẫn running (orchestrator đặt done).
    assert len(spy.finished) == 1
    call = spy.finished[0]
    assert call["ok"] is True and call["error"] is None and call["stage"] == "asr"
    stats = call["stats"]
    assert stats.adapter == "fake_adapter" and stats.profile == context.profile
    assert stats.metrics["load_s"] == 1.5 and stats.metrics["degraded"] is False
    # Tên số đo theo Bộ metric (stages[].metrics): vram_reserved_mb, compute_s, downgraded.
    assert stats.metrics["vram_reserved_mb"] == 1300 and stats.metrics["torch_reserved_peak_mb"] == 1300
    assert stats.metrics["compute_s"] == 0.0 and stats.metrics["downgraded"] is False
    assert stats.metrics.get("vram_peak_mb") == stats.gpu_peak_mb
    assert spy.exported and spy.exported[0][0] == job_id
    row = stage_row(job_id, "asr")
    assert row.status == "running" and row.worker_id == "gpu@test" and row.heartbeat_at is not None
    assert row.config == {"adapter": "fake_adapter", "oom_level": 0, "degraded": False}
    assert row.progress > 0
    events = stream_events(redis_client, job_id)
    kinds = [k for k, _ in events]
    assert kinds[0] == "stage.started", events
    assert events[0][1]["message"] == "Đang nạp model, khoảng 30 giây" and events[0][1]["run_no"] == 1
    progress = [d for k, d in events if k == "stage.progress"]
    # 40 dòng tiến độ liên tiếp được gộp còn rất ít sự kiện (tối đa 2 mỗi giây, dòng cuối luôn qua).
    assert 1 <= len(progress) <= 4
    assert progress[-1]["progress"] == 1.0
    assert 0 < progress[-1]["job_progress"] <= 1
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job is not None and job.progress > 0.15
    log = storage.stage_log_path(job_id, "asr").read_text(encoding="utf-8")
    assert "log stderr của khâu" in log and "dòng stdout của thư viện" in log
    # Worker trở về rảnh sau khi xong.
    status = read_worker_status("gpu")
    assert status.data["worker_id"] == "gpu@test" and status.data["current_job_id"] is None


def test_cpu_stage_has_no_model_message(
    running_job: Callable[..., str], spy: OrchestratorSpy, redis_client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = running_job("extract", attempt=1)
    fake_command(monkeypatch, "done")
    runner.reset_context()
    outcome = runner.execute_stage(job_id, runner.StageName.EXTRACT, 1)
    assert outcome.status == "done"
    started = [d for k, d in stream_events(redis_client, job_id) if k == "stage.started"]
    assert started[0]["message"] is None
    assert read_worker_status("cpu").data.get("worker_id")


# ---- OOM ----
def test_oom_once_degrades_and_succeeds(
    running_job: Callable[..., str],
    context: runner.RunnerContext,
    spy: OrchestratorSpy,
    redis_client: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = running_job("asr")
    levels = fake_command(monkeypatch, "oom_once")
    outcome = runner.StageRunner(job_id, runner.StageName.ASR, 1, context=context).run()
    assert levels == [0, 1]
    assert outcome.status == "done" and outcome.oom_level == 1 and outcome.degraded is True
    assert spy.finished[0]["ok"] is True
    assert stage_row(job_id, "asr").config["degraded"] is True


def test_oom_twice_fails_with_gpu_out_of_memory(
    running_job: Callable[..., str],
    context: runner.RunnerContext,
    spy: OrchestratorSpy,
    redis_client: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = running_job("asr")
    levels = fake_command(monkeypatch, "oom_always")
    outcome = runner.StageRunner(job_id, runner.StageName.ASR, 1, context=context).run()
    assert levels == [0, 1]
    assert outcome.status == "failed"
    error = spy.finished[0]["error"]
    assert spy.finished[0]["ok"] is False
    assert error["code"] == "GPU_OUT_OF_MEMORY"
    details = error["details"]
    assert details["stage"] == "asr" and details["downgraded"] is True
    assert [t["oom_level"] for t in details["tried"]] == [0, 1]
    assert "vram_total_mb" in details and details["profile"] == context.profile


def test_oom_at_build_command_level_uses_registry(
    running_job: Callable[..., str], context: runner.RunnerContext
) -> None:
    """build_command thật: venv theo adapter của profile, --oom-level 1 khi hạ cấu hình."""
    job_id = running_job("asr")
    stage_runner = runner.StageRunner(job_id, runner.StageName.ASR, 1, context=context)
    stage_runner.job_options = {"diarize": {"enabled": True}}
    cmd = stage_runner.build_command(1)
    assert cmd[1:4] == ["-m", "dubcore.run", "asr"]
    assert cmd[cmd.index("--profile") + 1] == context.profile
    assert "--oom-level" in cmd and cmd[cmd.index("--oom-level") + 1] == "1"
    assert cmd[cmd.index("--job-dir") + 1] == str(storage.job_dir(job_id))


def test_dub_trace_wraps_with_viztracer(
    running_job: Callable[..., str], context: runner.RunnerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.settings import get_settings

    job_id = running_job("asr")
    monkeypatch.setenv("DUB_TRACE", "1")
    get_settings.cache_clear()
    stage_runner = runner.StageRunner(job_id, runner.StageName.ASR, 1, context=context)
    cmd = stage_runner.build_command(0)
    if runner._python_has_viztracer(cmd[0]):
        assert cmd[1:4] == ["-m", "viztracer", "-o"]
        assert cmd[4] == str(storage.trace_job_stage_path(job_id, "asr"))
        assert "--max_stack_depth" in cmd and "--ignore_c_function" in cmd
        assert cmd[cmd.index("dubcore.run") - 1] == "-m"
        # Chỉ ghi vết mã của dubcore và server (--include_files dubcore server).
        include = cmd.index("--include_files")
        assert Path(cmd[include + 1]).name == "dubcore" and Path(cmd[include + 2]).name == "app"
    else:
        assert cmd[1:3] == ["-m", "dubcore.run"]


# ---- lỗi ----
@pytest.mark.parametrize(
    ("args", "code", "adapter_code"),
    [
        (("error", "TTS_FAILED"), "TTS_FAILED", "EMPTY_AUDIO"),
        (("error", "ADDRESS_MATRIX_NOT_APPROVED"), "STAGE_FAILED", "EMPTY_AUDIO"),
        (("exit", "14"), "FFMPEG_FAILED", "EXIT_14"),
        (("exit", "3"), "STAGE_FAILED", "EXIT_3"),
    ],
)
def test_stage_errors_are_mapped(
    running_job: Callable[..., str],
    context: runner.RunnerContext,
    spy: OrchestratorSpy,
    redis_client: Any,
    monkeypatch: pytest.MonkeyPatch,
    args: tuple[str, ...],
    code: str,
    adapter_code: str,
) -> None:
    job_id = running_job("asr")
    fake_command(monkeypatch, *args)
    outcome = runner.StageRunner(job_id, runner.StageName.ASR, 1, context=context).run()
    assert outcome.status == "failed"
    error = spy.finished[0]["error"]
    assert error["code"] == code
    assert error["details"]["adapter_code"] == adapter_code
    assert error["details"]["stage"] == "asr"
    assert isinstance(error["message"], str) and error["message"]


def test_missing_venv_is_model_load_failed(
    running_job: Callable[..., str],
    context: runner.RunnerContext,
    spy: OrchestratorSpy,
    redis_client: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = running_job("asr")
    monkeypatch.setattr(
        runner.StageRunner,
        "build_command",
        lambda self, oom_level=0: ["/khong/co/python", "-m", "dubcore.run"],
    )
    outcome = runner.StageRunner(job_id, runner.StageName.ASR, 1, context=context).run()
    assert outcome.status == "failed"
    assert spy.finished[0]["error"]["code"] == "MODEL_LOAD_FAILED"
    assert spy.finished[0]["error"]["details"]["adapter_code"] == "VENV_NOT_FOUND"


def test_export_failure_fails_stage(
    running_job: Callable[..., str],
    context: runner.RunnerContext,
    spy: OrchestratorSpy,
    redis_client: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core import jobfile_sync

    job_id = running_job("asr")

    def broken(*args: Any, **kwargs: Any) -> Path:
        raise ValueError("schema sai")

    monkeypatch.setattr(jobfile_sync, "export_job_json", broken)
    outcome = runner.StageRunner(job_id, runner.StageName.ASR, 1, context=context).run()
    assert outcome.status == "failed"
    assert spy.finished[0]["error"]["code"] == "STAGE_FAILED"


# ---- huỷ, timeout ----
def test_cancel_flag_terminates_child(
    running_job: Callable[..., str],
    context: runner.RunnerContext,
    spy: OrchestratorSpy,
    redis_client: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = running_job("asr")
    fake_command(monkeypatch, "sleep", "60")
    timer = threading.Timer(1.0, lambda: redis_client.set(cancel_key(job_id), "1"))
    timer.start()
    started = time.monotonic()
    outcome = runner.StageRunner(job_id, runner.StageName.ASR, 1, context=context).run()
    elapsed = time.monotonic() - started
    timer.cancel()
    assert outcome.status == "cancelled"
    assert elapsed < 8  # cờ kiểm mỗi giây, SIGTERM rồi tối đa 3 giây mới SIGKILL
    assert spy.cancelled == [(job_id, "asr")] and spy.finished == []


def test_timeout_kills_child_with_stage_timeout(
    running_job: Callable[..., str],
    context: runner.RunnerContext,
    spy: OrchestratorSpy,
    redis_client: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = running_job("asr")
    fake_command(monkeypatch, "sleep", "60")
    seen: list[Any] = []

    def fake_timeout(duration: Any, configured: Any = None) -> float:
        seen.append((duration, configured))
        return 1.0

    monkeypatch.setattr(runner, "stage_timeout_sec", fake_timeout)
    outcome = runner.StageRunner(job_id, runner.StageName.ASR, 1, context=context).run()
    assert outcome.status == "failed"
    error = spy.finished[0]["error"]
    assert error["code"] == "STAGE_TIMEOUT" and error["details"]["timeout_sec"] == 1.0
    # Runner truyền độ dài video của job và timeout_s của cấu hình khâu asr (configs/pipeline.yaml).
    from dubcore.core.registry import resolve_stage

    asr_cfg = resolve_stage(context.cfg, "asr", context.profile, 0, None, dict(DEFAULT_JOB_OPTIONS))
    assert seen[0] == (30.0, asr_cfg.get("timeout_s"))


def test_stage_timeout_formula() -> None:
    assert runner.stage_timeout_sec(100) == 3 * 100 + 600
    assert runner.stage_timeout_sec(None) == 3 * 1800 + 600  # chưa biết độ dài: theo MAX_MEDIA_DURATION_SEC
    # timeout_s của khâu (code khung) và công thức 3 lần độ dài + 10 phút: lấy giới hạn nhỏ hơn.
    assert runner.stage_timeout_sec(600, 3600) == 3 * 600 + 600
    assert runner.stage_timeout_sec(600, 300) == 300
    assert runner.stage_timeout_sec(10, 1800) == 3 * 10 + 600
    assert runner.stage_timeout_sec(10, None) == runner.stage_timeout_sec(10, 0) == 630
    assert runner.stage_timeout_sec(10, True) == 630  # giá trị lạ trong cấu hình thì bỏ qua


def test_task_timeout_uses_stage_config(
    make_user: Callable[..., Any], make_job: Callable[..., str], context: runner.RunnerContext
) -> None:
    owner = make_user()
    job_id = make_job(owner, status="awaiting_review", duration=20.0)
    from dubcore.core.registry import resolve_stage

    single = runner.SingleTaskRunner(job_id, [], context=context)
    adapter = str(context.cfg["stages"]["translate"]["adapter"])
    limit = resolve_stage(context.cfg, "translate", context.profile, preset=adapter).get("timeout_s")
    assert limit is not None
    assert single.task_timeout_sec("retranslate", adapter) == runner.stage_timeout_sec(20.0, limit)
    assert single.task_timeout_sec("synthesize", "adapter_khong_co") == runner.stage_timeout_sec(20.0)
    preview = runner.SingleTaskRunner(None, [], context=context)
    assert preview.task_timeout_sec("preview", "khong_co") == runner.stage_timeout_sec(None)


# ---- task lẻ ----
def _make_task(job_id: str | None, owner_id: str, action: str, **kwargs: Any) -> str:
    from app.db.session import unique_id

    with session_scope() as db:
        task = Task(
            id=unique_id(db, Task),
            job_id=job_id,
            owner_id=owner_id,
            action=action,
            status=kwargs.pop("status", "queued"),
            params=kwargs.pop("params", {}),
            segment_idx=kwargs.pop("segment_idx", None),
        )
        db.add(task)
        db.flush()
        return task.id


def test_preview_by_voice_writes_task_file_and_result(
    make_user: Callable[..., Any],
    context: runner.RunnerContext,
    spy: OrchestratorSpy,
    redis_client: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = make_user()
    with session_scope() as db:
        db.add(
            Voice(
                id="voice_3h8d1x7k",
                owner_id=owner.id,
                name="Giọng thử",
                audio_path="voices/voice_3h8d1x7k.wav",
                duration=8.0,
                ref_text="Xin chào",
                source_type="upload",
                consent_note="Giọng của tôi",
            )
        )
    t1 = _make_task(
        None,
        owner.id,
        "preview",
        params={
            "text": "Sao giờ anh mới tới?",
            "voice_id": "voice_3h8d1x7k",
            "adapter": "indextts2_vi",
            "seed": 42,
        },
    )
    captured: dict[str, Any] = {}

    def build(self: runner.SingleTaskRunner, action: str, adapter: str, task_ids: Any) -> list[str]:
        captured["file"] = json.loads(self._preview_task_file(task_ids[0]).read_text(encoding="utf-8"))
        captured["adapter"] = adapter
        return [sys.executable, FAKE_CHILD, "tasks", ",".join(task_ids)]

    monkeypatch.setattr(runner.SingleTaskRunner, "build_command", build)
    outcome = runner.SingleTaskRunner(None, [t1], context=context).run()
    assert outcome.done == (t1,) and outcome.failed == ()
    assert captured["adapter"] == "indextts2_vi"
    item = captured["file"]["items"][0]
    assert captured["file"]["adapter"] == "indextts2_vi"
    assert item["task_id"] == t1 and item["ref_text"] == "Xin chào" and item["seed"] == 42
    assert item["ref_audio"].endswith("voices/voice_3h8d1x7k.wav")
    assert item["out"] == str(storage.voice_preview_path(t1))
    assert spy.tasks == [
        {
            "task_id": t1,
            "ok": True,
            "result": {"audio_url": f"/api/v1/tasks/{t1}/audio", "duration": 2.41, "adapter": "fake_adapter"},
            "error": None,
            "segment_ids": [],
        }
    ]
    with session_scope() as db:
        task = db.get(Task, t1)
        assert task is not None and task.status == "running"  # orchestrator (giả) không đổi tiếp


def test_synthesize_batches_tasks_of_same_job(
    make_user: Callable[..., Any],
    make_job: Callable[..., str],
    context: runner.RunnerContext,
    spy: OrchestratorSpy,
    redis_client: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = make_user()
    job_id = make_job(owner, status="awaiting_review")
    t1 = _make_task(
        job_id,
        owner.id,
        "synthesize",
        segment_idx=12,
        params={"seed": 42, "duration_mode": 2, "target_duration": 2.68},
    )
    t2 = _make_task(
        job_id,
        owner.id,
        "synthesize",
        segment_idx=15,
        params={"seed": 7, "duration_mode": 2, "target_duration": 1.5},
    )
    t3 = _make_task(job_id, owner.id, "retranslate", segment_idx=3, params={"hint": None})
    doc = {
        "video": "input/source.mp4",
        "segments": [
            {
                "id": 12,
                "start": 1,
                "end": 3,
                "tts": {"audio": "tts/12.wav", "duration": 2.66, "adapter": "mock"},
            },
            {
                "id": 15,
                "start": 4,
                "end": 5,
                "tts": {"audio": "tts/15.wav", "duration": 1.49, "adapter": "mock"},
            },
        ],
    }
    storage.atomic_write_json(storage.job_json_path(job_id), doc)
    commands: list[list[str]] = []

    def build(self: runner.SingleTaskRunner, action: str, adapter: str, task_ids: Any) -> list[str]:
        segs = self._segment_ids_for(task_ids)
        commands.append([action, adapter, *segs])
        pairs = ",".join(f"{seg}:{tid}" for seg, tid in zip(segs, task_ids, strict=True))
        return [sys.executable, FAKE_CHILD, "segments", pairs, "seg_00015"]

    monkeypatch.setattr(runner.SingleTaskRunner, "build_command", build)
    # Celery chỉ gửi t1; runner gom thêm t2 (cùng job, cùng action), không lấy t3 (action khác).
    outcome = runner.SingleTaskRunner(job_id, [t1], context=context).run()
    assert commands == [["synthesize", "indextts25_vi", "seg_00012", "seg_00015"]]
    assert set(outcome.done) == {t1} and set(outcome.failed) == {t2}
    exported = spy.exported[0]
    assert exported[2] == {
        "seg_00012": {"task_id": t1, "seed": 42, "duration_mode": 2, "target_duration": 2.68},
        "seg_00015": {"task_id": t2, "seed": 7, "duration_mode": 2, "target_duration": 1.5},
    }
    by_id = {c["task_id"]: c for c in spy.tasks}
    assert by_id[t1]["ok"] is True and by_id[t1]["segment_ids"] == [12]
    assert by_id[t1]["result"] == {
        "audio_url": f"/api/v1/jobs/{job_id}/segments/seg_00012/audio?kind=tts",
        "duration": 2.66,
        "adapter": "mock",
    }
    assert by_id[t2]["ok"] is False and by_id[t2]["error"]["code"] == "TTS_FAILED"
    assert by_id[t2]["error"]["details"]["adapter_code"] == "EMPTY_AUDIO"
    with session_scope() as db:
        assert db.get(Task, t3).status == "queued"  # type: ignore[union-attr]
    running = [d for k, d in stream_events(redis_client, job_id) if k == "task.updated"]
    assert {d["task_id"] for d in running} == {t1, t2} and all(d["status"] == "running" for d in running)


def test_single_tasks_skip_non_queued(
    make_user: Callable[..., Any],
    make_job: Callable[..., str],
    context: runner.RunnerContext,
    spy: OrchestratorSpy,
    redis_client: Any,
) -> None:
    owner = make_user()
    job_id = make_job(owner, status="awaiting_review")
    t1 = _make_task(job_id, owner.id, "retranslate", segment_idx=3, status="done")
    outcome = runner.SingleTaskRunner(job_id, [t1], context=context).run()
    assert outcome.skipped == (t1,) and spy.tasks == []


def test_shorten_result_items(
    make_user: Callable[..., Any],
    make_job: Callable[..., str],
    context: runner.RunnerContext,
    spy: OrchestratorSpy,
    redis_client: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = make_user()
    job_id = make_job(owner, status="awaiting_review")
    # dạng params của router segments: ngân sách theo câu (ADR 0993)
    params = {
        "segments": [31, 32],
        "max_chars": {"seg_00031": 10, "seg_00032": 12},
        "max_syllables": {"seg_00031": 3, "seg_00032": 4},
    }
    t1 = _make_task(job_id, owner.id, "shorten", params=params)
    before = {
        "video": "input/source.mp4",
        "segments": [
            {"id": 31, "start": 1, "end": 2, "vi": "Sao giờ này anh mới chịu tới?"},
            {"id": 32, "start": 3, "end": 4, "vi": "Một câu rất là dài dòng"},
        ],
    }
    after = {
        "video": "input/source.mp4",
        "segments": [
            {"id": 31, "start": 1, "end": 2, "vi": "Sao giờ mới tới?", "flags": {"too_long": True}},
            {"id": 32, "start": 3, "end": 4, "vi": "Câu ngắn", "flags": {"too_long": False}},
        ],
    }
    storage.atomic_write_json(storage.job_json_path(job_id), before)

    def build(self: runner.SingleTaskRunner, action: str, adapter: str, task_ids: Any) -> list[str]:
        storage.atomic_write_json(storage.job_json_path(job_id), after)
        return [sys.executable, FAKE_CHILD, "segments", f"seg_00031:{t1},seg_00032:{t1}"]

    monkeypatch.setattr(runner.SingleTaskRunner, "build_command", build)
    runner.SingleTaskRunner(job_id, [t1], context=context).run()
    assert spy.exported[0][2] == {  # job.json nhận số của từng câu (schemas taskParams)
        "seg_00031": {"task_id": t1, "max_chars": 10, "max_syllables": 3},
        "seg_00032": {"task_id": t1, "max_chars": 12, "max_syllables": 4},
    }
    result = spy.tasks[0]["result"]
    assert result == {
        "items": [
            {
                "segment_id": "seg_00031",
                "vi": "Sao giờ mới tới?",
                "previous_vi": "Sao giờ này anh mới chịu tới?",
                "still_too_long": True,
            },
            {
                "segment_id": "seg_00032",
                "vi": "Câu ngắn",
                "previous_vi": "Một câu rất là dài dòng",
                "still_too_long": False,
            },
        ]
    }
    assert spy.tasks[0]["segment_ids"] == [31, 32]


def test_task_process_failure_marks_all_failed(
    make_user: Callable[..., Any],
    make_job: Callable[..., str],
    context: runner.RunnerContext,
    spy: OrchestratorSpy,
    redis_client: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = make_user()
    job_id = make_job(owner, status="awaiting_review")
    t1 = _make_task(job_id, owner.id, "address_suggest")
    monkeypatch.setattr(
        runner.SingleTaskRunner,
        "build_command",
        lambda self, action, adapter, ids: [sys.executable, FAKE_CHILD, "error", "MODEL_LOAD_FAILED"],
    )
    outcome = runner.SingleTaskRunner(job_id, [t1], context=context).run()
    assert outcome.failed == (t1,)
    assert spy.tasks[0]["error"]["code"] == "MODEL_LOAD_FAILED"


# ---- reconcile, heartbeat, capabilities ----
def test_reconcile_on_startup_reports_orchestrator_changes(
    running_job: Callable[..., str], monkeypatch: pytest.MonkeyPatch, fake_clock: Any
) -> None:
    from app.core import orchestrator

    lost = running_job("asr")
    other = running_job("asr")
    with session_scope() as db:
        db.execute(
            update(JobStage)
            .where(JobStage.job_id.in_([lost, other]), JobStage.stage == "asr")
            .values(status="running", heartbeat_at=fake_clock() - timedelta(minutes=5))
        )
    calls: list[str] = []

    def fake_reconcile(db: Any, *, worker_kind: str) -> list[str]:
        calls.append(worker_kind)
        db.execute(
            update(JobStage).where(JobStage.job_id == lost, JobStage.stage == "asr").values(status="failed")
        )
        db.execute(
            update(JobStage).where(JobStage.job_id == other, JobStage.stage == "asr").values(status="pending")
        )
        return [lost, other]

    monkeypatch.setattr(orchestrator, "reconcile", fake_reconcile)
    report = runner.reconcile_on_startup("gpu")
    assert calls == ["gpu"]
    assert report.failed == ((lost, "asr"),) and report.requeued == ((other, "asr"),)
    # Worker CPU không đụng khâu của hàng GPU.
    monkeypatch.setattr(orchestrator, "reconcile", lambda db, *, worker_kind: [])
    assert runner.reconcile_on_startup("cpu") == runner.ReconcileReport()


def test_heartbeat_thread_keeps_current_job(redis_client: Any) -> None:
    runner.publish_worker_status(
        "gpu",
        worker_id="gpu@test",
        current_job_id="job_7k2m9qxa",
        current_stage="tts",
        current_adapter="mock",
    )
    thread = runner.HeartbeatThread("gpu", "gpu@test", interval=10)
    thread.beat()
    data = read_worker_status("gpu").data
    assert data["current_job_id"] == "job_7k2m9qxa" and data["current_stage"] == "tts"
    runner.publish_worker_status("gpu", worker_id="gpu@test")
    thread.beat()
    assert read_worker_status("gpu").data["current_job_id"] is None
    thread.start()
    thread.stop()
    thread.join(timeout=5)
    assert not thread.is_alive()


def test_publish_capabilities_writes_redis(
    context: runner.RunnerContext, redis_client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "_venv_importable", lambda python: "core" in python)
    written = runner.publish_capabilities()
    stored = read_gpu_capabilities()
    assert stored == json.loads(json.dumps(written))
    names = {item["name"] for item in stored["tts"]}
    assert {"indextts25_vi", "indextts2_vi"} <= names
    translate = {item["name"]: item for item in stored["translate"]}
    assert all("uses_context" in item for item in translate.values() if "adapter" in item)
    by_name = {item["name"]: item for item in stored["tts"]}
    # profile dev: adapter mặc định chạy mock ở venv core nên available; adapter ở venv khác thì không.
    if context.profile == "dev":
        assert by_name["indextts25_vi"]["available"] is True
        assert by_name["f5tts_vi"]["available"] is False
        assert by_name["indextts2_vi"]["available"] is False  # preset thật ở venv indextts (ADR 0992)


def test_model_label() -> None:
    assert runner.model_label({"adapter": "ffmpeg_mix", "params": {"ducking": "x"}}) is None
    label = runner.model_label(
        {
            "adapter": "faster_whisper",
            "params": {
                "model": "/data/models/faster-whisper-large-v3",
                "compute_type": "int8_float16",
                "batch_size": 8,
            },
            "align": {"adapter": "whisperx_align"},
        }
    )
    assert label == "faster-whisper-large-v3 int8_float16 batch 8, căn mốc bằng whisperx_align"


# ---- thử lại khi CSDL lỗi tạm thời, khởi động lại nhanh, heartbeat ----
def test_call_with_db_retry_retries_transient_errors() -> None:
    from sqlalchemy.exc import IntegrityError, OperationalError

    calls: list[tuple[int, int]] = []
    slept: list[float] = []

    def flaky(x: int, *, y: int) -> str:
        calls.append((x, y))
        if len(calls) < 3:
            raise OperationalError("UPDATE job_stages", {}, Exception("deadlock detected"))
        return "xong"

    assert runner.call_with_db_retry(flaky, 1, y=2, what="thử", sleep=slept.append) == "xong"
    assert calls == [(1, 2)] * 3 and slept == [0.5, 1.0]

    def broken() -> None:
        raise IntegrityError("INSERT INTO tasks", {}, Exception("trùng khoá"))

    with pytest.raises(IntegrityError):
        runner.call_with_db_retry(broken, what="thử", sleep=slept.append)
    assert slept == [0.5, 1.0]  # lỗi không tạm thời: không thử lại

    def always() -> None:
        raise OperationalError("SELECT 1", {}, Exception("mất kết nối"))

    slept.clear()
    with pytest.raises(OperationalError):
        runner.call_with_db_retry(always, what="thử", sleep=slept.append)
    assert slept == [0.5, 1.0, 2.0]


def test_orchestrator_error_after_success_reports_runner_error(
    running_job: Callable[..., str],
    context: runner.RunnerContext,
    spy: OrchestratorSpy,
    redis_client: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nhập kết quả khâu thành công mà orchestrator ném lỗi lạ: báo khâu lỗi để job không kẹt ở running."""
    from app.core import orchestrator

    job_id = running_job("asr")
    fake_command(monkeypatch, "done")
    calls: list[tuple[bool, Any]] = []

    def on_stage_finished(job_id: str, stage: Any, ok: bool, error: Any, *, stats: Any = None) -> None:
        calls.append((ok, error))
        if ok:
            raise RuntimeError("lỗi nhập không lường trước")

    monkeypatch.setattr(orchestrator, "on_stage_finished", on_stage_finished)
    outcome = runner.StageRunner(job_id, runner.StageName.ASR, 1, context=context).run()
    assert outcome.status == "done"
    assert [ok for ok, _ in calls] == [True, False]
    error = calls[1][1]
    assert error["code"] == "STAGE_FAILED"
    assert error["details"]["adapter_code"] == "RUNNER_ERROR" and error["details"]["stage"] == "asr"


def test_reconcile_after_restart_waits_for_fresh_heartbeat(
    running_job: Callable[..., str],
    redis_client: Any,
    monkeypatch: pytest.MonkeyPatch,
    fake_clock: Any,
) -> None:
    """Worker khởi động lại 12 giây sau heartbeat cuối của khâu đang chạy: reconcile lúc khởi động bỏ qua
    (heartbeat còn mới), reconcile_after_restart chờ tới khi quá hạn rồi đưa khâu về pending và đẩy lại."""
    from app.core import orchestrator

    sent: list[tuple[str, str, int]] = []
    monkeypatch.setattr(
        orchestrator,
        "_send_stage",
        lambda job_id, stage, attempt: sent.append((job_id, str(stage), attempt)) or "celery-thu",
    )
    job_id = running_job("asr")
    with session_scope() as db:
        db.execute(
            update(JobStage)
            .where(JobStage.job_id == job_id, JobStage.stage == "asr")
            .values(
                status="running",
                started_at=fake_clock() - timedelta(minutes=2),
                heartbeat_at=fake_clock() - timedelta(seconds=12),
                worker_id="gpu@test",
            )
        )
    assert runner.reconcile_on_startup("gpu").requeued == ()
    assert [(j, s) for j, s, _at in runner.fresh_running_stages("gpu")] == [(job_id, "asr")]
    assert runner.fresh_running_stages("cpu") == []
    waited: list[float] = []

    def wait(seconds: float) -> bool:
        waited.append(seconds)
        fake_clock.advance(seconds)
        return False

    reports = runner.reconcile_after_restart(["gpu", "cpu"], wait=wait)
    assert len(waited) == 1 and 18.5 <= waited[0] <= 19.5  # 30 + 1 - 12 giây
    assert [report.requeued for report in reports] == [((job_id, "asr"),)]
    row = stage_row(job_id, "asr")
    assert row.status == "pending" and row.attempt == 2 and (row.metrics or {})["worker_lost"] == 1
    assert sent == [(job_id, "asr", 2)]
    # Không còn khâu nào chờ: không chờ, không reconcile.
    assert runner.reconcile_after_restart(["gpu"], wait=wait) == [] and len(waited) == 1


def test_reconcile_after_restart_stops_when_worker_shuts_down(
    running_job: Callable[..., str], monkeypatch: pytest.MonkeyPatch, fake_clock: Any
) -> None:
    job_id = running_job("asr")
    with session_scope() as db:
        db.execute(
            update(JobStage)
            .where(JobStage.job_id == job_id, JobStage.stage == "asr")
            .values(status="running", started_at=fake_clock(), heartbeat_at=fake_clock())
        )
    called: list[str] = []
    monkeypatch.setattr(runner, "reconcile_on_startup", lambda kind: called.append(kind))
    assert runner.reconcile_after_restart(["gpu"], wait=lambda seconds: True) == []
    assert called == []


def test_heartbeat_thread_drops_current_job_of_previous_boot(
    redis_client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(runner.WORKER_BOOT_ENV, "lan-truoc")
    runner.publish_worker_status(
        "gpu",
        worker_id="gpu@test",
        current_job_id="job_7k2m9qxa",
        current_stage="tts",
        current_adapter="mock",
    )
    monkeypatch.setenv(runner.WORKER_BOOT_ENV, "lan-nay")
    runner.HeartbeatThread("gpu", "gpu@test").beat()
    data = read_worker_status("gpu").data
    assert data["current_job_id"] is None and data["current_stage"] is None
    assert data["boot_id"] == "lan-nay"


def test_task_run_reports_current_job_in_heartbeat(
    make_user: Callable[..., Any],
    make_job: Callable[..., str],
    context: runner.RunnerContext,
    spy: OrchestratorSpy,
    redis_client: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = make_user()
    job_id = make_job(owner, status="awaiting_review")
    t1 = _make_task(job_id, owner.id, "retranslate", segment_idx=3, params={"hint": None})
    seen: list[tuple[str, Any, Any]] = []
    original = runner.publish_worker_status

    def record(kind: Any, **kwargs: Any) -> dict[str, Any]:
        seen.append((kind, kwargs.get("current_job_id"), kwargs.get("current_adapter")))
        return original(kind, **kwargs)

    monkeypatch.setattr(runner, "publish_worker_status", record)
    monkeypatch.setattr(
        runner.SingleTaskRunner,
        "build_command",
        lambda self, action, adapter, ids: [sys.executable, FAKE_CHILD, "segments", f"seg_00003:{t1}"],
    )
    outcome = runner.SingleTaskRunner(job_id, [t1], context=context).run()
    assert outcome.done == (t1,)
    assert ("gpu", job_id, "qwen25_hf") in seen
    assert read_worker_status("gpu").data["current_job_id"] is None  # xong thì về rảnh


def test_jobless_previews_batched_by_adapter(
    make_user: Callable[..., Any],
    context: runner.RunnerContext,
    spy: OrchestratorSpy,
    redis_client: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Preview theo voice_id: mọi preview không gắn job đang chờ cùng adapter vào một file task."""
    owner = make_user()
    other = make_user()
    with session_scope() as db:
        for voice_id, user in (("voice_3h8d1x7k", owner), ("voice_4j9e2y8m", other)):
            db.add(
                Voice(
                    id=voice_id,
                    owner_id=user.id,
                    name=f"Giọng {voice_id}",
                    audio_path=f"voices/{voice_id}.wav",
                    duration=8.0,
                    ref_text=None,
                    source_type="upload",
                    consent_note="Giọng của tôi",
                )
            )
    t1 = _make_task(
        None,
        owner.id,
        "preview",
        params={"text": "Câu một", "voice_id": "voice_3h8d1x7k", "adapter": "indextts2_vi", "seed": 1},
    )
    t2 = _make_task(
        None,
        other.id,
        "preview",
        params={"text": "Câu hai", "voice_id": "voice_4j9e2y8m", "adapter": "indextts2_vi", "seed": 2},
    )
    t3 = _make_task(
        None,
        owner.id,
        "preview",
        params={"text": "Câu ba", "voice_id": "voice_3h8d1x7k", "adapter": "f5tts_vi", "seed": 3},
    )
    files: list[tuple[str, dict[str, Any]]] = []

    def build(self: runner.SingleTaskRunner, action: str, adapter: str, task_ids: Any) -> list[str]:
        files.append((adapter, json.loads(self._preview_task_file(task_ids[0]).read_text(encoding="utf-8"))))
        return [sys.executable, FAKE_CHILD, "tasks", ",".join(task_ids)]

    monkeypatch.setattr(runner.SingleTaskRunner, "build_command", build)
    outcome = runner.SingleTaskRunner(None, [t1], context=context).run()
    assert set(outcome.done) == {t1, t2}
    assert [adapter for adapter, _ in files] == ["indextts2_vi"]
    items = files[0][1]["items"]
    assert [item["task_id"] for item in items] == [t1, t2]
    assert items[1]["out"] == str(storage.voice_preview_path(t2))
    assert {call["task_id"] for call in spy.tasks} == {t1, t2}
    with session_scope() as db:
        assert db.get(Task, t3).status == "queued"  # type: ignore[union-attr]


def test_progress_skipped_when_job_no_longer_running(
    running_job: Callable[..., str], context: runner.RunnerContext, redis_client: Any
) -> None:
    """Tiến độ chỉ ghi khi job còn running (khoá jobs trước rồi mới tới job_stages)."""
    job_id = running_job("asr")
    with session_scope() as db:
        db.execute(
            update(JobStage)
            .where(JobStage.job_id == job_id, JobStage.stage == "asr")
            .values(status="running", progress=0.0)
        )
    stage_runner = runner.StageRunner(job_id, runner.StageName.ASR, 1, context=context)
    stage_runner.handle_event({"event": "progress", "progress": 0.5, "message": "Đã nhận dạng 5/10 giây"})
    assert stage_row(job_id, "asr").progress == 0.5
    assert [kind for kind, _ in stream_events(redis_client, job_id)] == ["stage.progress"]
    with session_scope() as db:
        db.execute(update(Job).where(Job.id == job_id).values(status="cancelled"))
    stage_runner.throttle = runner.ProgressThrottle()
    stage_runner.handle_event({"event": "progress", "progress": 0.9, "message": None})
    assert stage_row(job_id, "asr").progress == 0.5
    assert len(stream_events(redis_client, job_id)) == 1


def test_stage_metrics_names_follow_metric_spec() -> None:
    attempt = runner._Attempt(oom_level=1, adapter="faster_whisper")
    attempt.metrics = {"load_s": 12.5}
    attempt.done = {"event": "done", "elapsed_sec": 40.0}
    outcome = runner.StageOutcome(
        status="done", gpu_peak_mb=5300, torch_reserved_peak_mb=5120, oom_level=1, degraded=True
    )
    metrics = runner.stage_metrics(attempt, outcome)
    assert metrics == {
        "load_s": 12.5,
        "compute_s": 27.5,
        "vram_peak_mb": 5300,
        "vram_reserved_mb": 5120,
        "torch_reserved_peak_mb": 5120,
        "oom_level": 1,
        "degraded": True,
        "downgraded": True,
    }
    # Tiến trình con tự báo compute_s thì giữ nguyên; không có số đo GPU thì không thêm khoá.
    attempt.metrics = {"load_s": 1.0, "compute_s": 3.0}
    plain = runner.stage_metrics(attempt, runner.StageOutcome(status="done"))
    assert plain["compute_s"] == 3.0 and "vram_peak_mb" not in plain and "vram_reserved_mb" not in plain
    assert runner.stage_metrics(None, runner.StageOutcome(status="failed"))["downgraded"] is False


def test_venv_selfcheck_outcomes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess

    monkeypatch.setattr(runner, "SELFCHECK_TIMEOUT_SEC", 900.0)  # máy test có thể rất chậm
    assert runner._venv_importable(sys.executable) is True  # venv core có dubcore
    assert runner._venv_importable(str(tmp_path / "khong-co" / "python")) is False
    assert runner._venv_importable("") is False
    broken = tmp_path / "python-hong"
    broken.write_text("#!/bin/sh\nexit 3\n", encoding="utf-8")
    broken.chmod(0o755)
    assert runner._venv_importable(str(broken)) is False

    def slow(*args: Any, **kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=runner.SELFCHECK_TIMEOUT_SEC)

    monkeypatch.setattr(runner.subprocess, "run", slow)
    assert runner._venv_importable(sys.executable) is None  # máy quá tải: chưa kết luận


def test_selfcheck_timeout_keeps_venv_availability(
    context: runner.RunnerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Selfcheck quá thời gian không làm adapter thành available=false (giữ theo venv đã dựng)."""
    monkeypatch.setattr(runner, "_venv_importable", lambda python: None)
    checked = runner.describe_adapters(context.cfg, context.profile, check_venvs=True)
    plain = runner.describe_adapters(context.cfg, context.profile, check_venvs=False)
    assert checked == plain
    monkeypatch.setattr(runner, "_venv_importable", lambda python: False)
    failed = runner.describe_adapters(context.cfg, context.profile, check_venvs=True)
    assert all(not item["available"] for items in failed.values() for item in items)
