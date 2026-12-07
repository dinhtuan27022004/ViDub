"""Cấu hình Celery, hàm đẩy task và các hàm thuần của runner (Thiết kế hệ thống, Chạy model trên GPU)."""

from __future__ import annotations

from typing import Any

import pytest

from app.core.enums import CeleryQueue, StageName
from app.worker import celery_app as celery_module
from app.worker import runner, tasks


def test_celery_queues_and_gpu_rules() -> None:
    conf = celery_module.celery_app.conf
    assert {queue.name for queue in conf.task_queues} == {"cpu", "gpu", "gpu_interactive"}
    assert conf.task_acks_late is True
    assert conf.task_reject_on_worker_lost is True
    assert conf.worker_prefetch_multiplier == 1
    assert conf.broker_transport_options["queue_order_strategy"] == "priority"
    # Redis không được giao lại task đang chạy: lâu hơn khâu dài nhất (3 × 600 + 600 giây).
    assert conf.broker_transport_options["visibility_timeout"] > 3 * 600 + 600
    assert conf.task_ignore_result is True
    assert celery_module.GPU_WORKER_QUEUES == (CeleryQueue.GPU_INTERACTIVE, CeleryQueue.GPU)
    assert celery_module.GPU_WORKER_CONCURRENCY == 1
    assert celery_module.CPU_WORKER_CONCURRENCY == 2


@pytest.mark.parametrize(
    ("stage", "queue"),
    [
        ("extract", "cpu"),
        ("separate", "gpu"),
        ("asr", "gpu"),
        ("diarize", "gpu"),
        ("translate", "gpu"),
        ("tts", "gpu"),
        ("mix", "cpu"),
    ],
)
def test_queue_for_stage(stage: str, queue: str) -> None:
    assert celery_module.queue_for_stage(stage).value == queue
    route = celery_module._route_task(celery_module.RUN_STAGE_TASK, (f"job_{'a' * 8}", stage, 0), {}, {})
    assert route == {"queue": queue}


def test_single_tasks_route_to_gpu_interactive() -> None:
    route = celery_module._route_task(celery_module.RUN_SINGLE_TASKS_TASK, (None, ["task_aaaaaaaa"]), {}, {})
    assert route == {"queue": "gpu_interactive"}


def test_worker_kind_from_queues() -> None:
    assert celery_module.worker_kind_from_queues(["gpu_interactive", "gpu"]) == "gpu"
    assert celery_module.worker_kind_from_queues(["cpu"]) == "cpu"


def test_tasks_registered_with_stable_names() -> None:
    registered = celery_module.celery_app.tasks
    assert registered[celery_module.RUN_STAGE_TASK].name == tasks.run_stage.name == "vidub.run_stage"
    assert registered[celery_module.RUN_SINGLE_TASKS_TASK].name == tasks.run_single_tasks.name


class _FakeResult:
    id = "celery-task-1"


def test_enqueue_stage_uses_stage_queue(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []

    def fake_apply_async(**kwargs: Any) -> _FakeResult:
        calls.append(kwargs)
        return _FakeResult()

    monkeypatch.setattr(tasks.run_stage, "apply_async", fake_apply_async)
    assert tasks.enqueue_stage("job_7k2m9qxa", StageName.MIX, 1) == "celery-task-1"
    assert tasks.enqueue_stage("job_7k2m9qxa", "tts", 0) == "celery-task-1"
    assert calls == [
        {"args": ("job_7k2m9qxa", "mix", 1), "queue": "cpu"},
        {"args": ("job_7k2m9qxa", "tts", 0), "queue": "gpu"},
    ]
    with pytest.raises(ValueError):
        tasks.enqueue_stage("../etc", "tts", 0)
    with pytest.raises(ValueError):
        tasks.enqueue_stage("job_7k2m9qxa", "khong_co", 0)
    with pytest.raises(ValueError):
        tasks.enqueue_stage("job_7k2m9qxa", "tts", -1)


def test_enqueue_single_tasks(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []

    def fake_apply_async(**kwargs: Any) -> _FakeResult:
        calls.append(kwargs)
        return _FakeResult()

    monkeypatch.setattr(tasks.run_single_tasks, "apply_async", fake_apply_async)
    tasks.enqueue_single_tasks(None, ["task_9w3c5h7e"])
    tasks.enqueue_single_tasks("job_7k2m9qxa", ("task_k2p9x4mz", "task_r4d8w2nc"))
    assert calls == [
        {"args": (None, ["task_9w3c5h7e"]), "queue": "gpu_interactive"},
        {"args": ("job_7k2m9qxa", ["task_k2p9x4mz", "task_r4d8w2nc"]), "queue": "gpu_interactive"},
    ]
    with pytest.raises(ValueError):
        tasks.enqueue_single_tasks(None, [])
    with pytest.raises(ValueError):
        tasks.enqueue_single_tasks(None, ["seg_00012"])


def test_stage_timeout() -> None:
    assert runner.stage_timeout_sec(312.48) == pytest.approx(3 * 312.48 + 600)
    # Chưa biết độ dài (trước extract): theo độ dài video tối đa 1800 giây (ADR 0999).
    assert runner.stage_timeout_sec(None) == pytest.approx(3 * 1800 + 600)


def test_progress_throttle_two_per_second() -> None:
    now = [100.0]
    throttle = runner.ProgressThrottle(clock=lambda: now[0])
    assert throttle.should_emit(0.1) is True
    now[0] += 0.2
    assert throttle.should_emit(0.2) is False
    now[0] += 0.3
    assert throttle.should_emit(0.3) is True
    now[0] += 0.1
    assert throttle.should_emit(1.0) is True  # sự kiện cuối luôn qua
    with pytest.raises(ValueError):
        runner.ProgressThrottle(max_per_sec=0)
