"""CLI `python -m app.worker` và tín hiệu khởi động worker (ADR 0861)."""

from __future__ import annotations

import os
from typing import Any

import pytest

from app.worker import __main__ as cli
from app.worker import maintenance, runner, signals


def test_parse_queues_orders_gpu_interactive_first() -> None:
    assert cli.parse_queues("gpu,gpu_interactive") == ["gpu_interactive", "gpu"]
    assert cli.parse_queues("cpu") == ["cpu"]
    assert cli.parse_queues("cpu,gpu_interactive,gpu,gpu") == ["gpu_interactive", "gpu", "cpu"]
    with pytest.raises(ValueError):
        cli.parse_queues("gpu,khac")
    with pytest.raises(ValueError):
        cli.parse_queues(" , ")


def test_build_argv_gpu_and_cpu_defaults() -> None:
    parser = cli.make_parser()
    gpu = cli.build_argv(parser.parse_args([]))
    assert gpu[:3] == ["worker", "-Q", "gpu_interactive,gpu"]
    assert gpu[gpu.index("-c") + 1] == "1" and gpu[gpu.index("--prefetch-multiplier") + 1] == "1"
    assert gpu[gpu.index("-n") + 1] == "gpu@%h" and gpu[gpu.index("-P") + 1] == "prefork"
    cpu = cli.build_argv(parser.parse_args(["--queues", "cpu"]))
    assert cpu[cpu.index("-Q") + 1] == "cpu" and cpu[cpu.index("-c") + 1] == "2"
    assert cpu[cpu.index("-n") + 1] == "cpu@%h"
    custom = cli.build_argv(parser.parse_args(["--queues", "cpu", "--concurrency", "4", "--pool", "solo"]))
    assert custom[custom.index("-c") + 1] == "4" and custom[custom.index("-P") + 1] == "solo"


def test_main_rejects_bad_queue() -> None:
    with pytest.raises(SystemExit):
        cli.main(["--queues", "khong_co"])


def test_main_runs_celery_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.worker.celery_app import celery_app

    seen: list[list[str]] = []
    monkeypatch.setattr(celery_app, "worker_main", lambda argv: seen.append(list(argv)))
    monkeypatch.setenv("VIDUB_WORKER_KIND", "")
    monkeypatch.setenv("VIDUB_WORKER_QUEUES", "")
    assert cli.main(["--queues", "cpu"]) == 0
    assert seen and seen[0][seen[0].index("-Q") + 1] == "cpu"
    assert os.environ["VIDUB_WORKER_KIND"] == "cpu" and os.environ["VIDUB_WORKER_QUEUES"] == "cpu"


def test_celeryd_init_sets_kind_and_context(monkeypatch: pytest.MonkeyPatch) -> None:
    configured: list[tuple[str, str | None]] = []
    monkeypatch.setattr(runner, "configure_context", lambda kind, wid=None: configured.append((kind, wid)))
    for name in (
        signals.WORKER_KIND_ENV,
        signals.WORKER_ID_ENV,
        signals.WORKER_QUEUES_ENV,
        signals.WORKER_BOOT_ENV,
    ):
        monkeypatch.setenv(name, "")  # monkeypatch khôi phục giá trị gốc sau test
    signals.on_celeryd_init(sender="cpu@may", instance=None, options={"queues": "cpu"})
    assert signals.worker_kind() == "cpu" and signals.worker_id() == "cpu@may"
    assert signals.worker_kinds() == ("cpu",)
    assert configured == [("cpu", "cpu@may")]
    first_boot = os.environ[signals.WORKER_BOOT_ENV]
    assert len(first_boot) == 32
    signals.on_celeryd_init(sender="gpu@may", instance=None, options={"queues": ["gpu_interactive", "gpu"]})
    assert signals.worker_kind() == "gpu" and signals.worker_kinds() == ("gpu",)
    assert os.environ[signals.WORKER_BOOT_ENV] != first_boot  # mỗi lần khởi động một mã mới
    # Máy dev một tiến trình nghe cả ba hàng: vừa là worker GPU vừa là worker CPU.
    signals.on_celeryd_init(sender="gpu@may", instance=None, options={"queues": "gpu_interactive,gpu,cpu"})
    assert signals.worker_kind() == "gpu" and signals.worker_kinds() == ("gpu", "cpu")


class _Recorder:
    """Ghi lại thứ tự các bước của worker_ready (thay runner và maintenance)."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[Any] = []
        calls = self.calls
        monkeypatch.setenv(signals.WORKER_BOOT_ENV, "boot-test")

        class FakeThread:
            def __init__(self, kind: str, wid: str) -> None:
                calls.append(("thread", kind, wid))
                self.stopped = False

            def start(self) -> None:
                calls.append("start")

            def stop(self) -> None:
                self.stopped = True

        class FakeSweeper:
            def __init__(self) -> None:
                self.stopped = False

            def start(self) -> None:
                calls.append("sweeper")

            def stop(self) -> None:
                self.stopped = True

        def after_restart(kinds: Any, *, wait: Any) -> list[Any]:
            calls.append(("after_restart", tuple(kinds)))
            return []

        monkeypatch.setattr(runner, "reconcile_on_startup", lambda kind: calls.append(("reconcile", kind)))
        monkeypatch.setattr(runner, "reconcile_after_restart", after_restart)
        monkeypatch.setattr(runner, "publish_capabilities", lambda: calls.append("capabilities"))
        monkeypatch.setattr(runner, "HeartbeatThread", FakeThread)
        monkeypatch.setattr(maintenance, "check_credit_ledger", lambda: calls.append("credit"))
        monkeypatch.setattr(maintenance, "PreviewSweepThread", FakeSweeper)


def test_worker_ready_runs_reconcile_capabilities_and_heartbeat(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(signals.WORKER_KIND_ENV, "gpu")
    monkeypatch.setenv(signals.WORKER_QUEUES_ENV, "gpu_interactive,gpu")
    monkeypatch.setenv(signals.WORKER_ID_ENV, "gpu@may")
    record = _Recorder(monkeypatch)
    signals.on_worker_ready(sender=None)
    assert record.calls == [
        ("thread", "gpu", "gpu@may"),
        "start",
        ("reconcile", "gpu"),
        "credit",
        "capabilities",
        "sweeper",
        ("after_restart", ("gpu",)),
    ]
    thread = signals._state["heartbeat"]
    sweeper = signals._state["sweeper"]
    signals.on_worker_shutdown()
    assert thread.stopped is True and sweeper.stopped is True
    assert signals._state["heartbeat"] is None and signals._state["heartbeats"] == []
    assert signals._stop.is_set()  # bước chờ reconcile (nếu đang chờ) dừng ngay


def test_worker_ready_combined_worker_handles_both_kinds(monkeypatch: pytest.MonkeyPatch) -> None:
    """Một tiến trình nghe cả ba hàng: heartbeat và reconcile cho cả gpu lẫn cpu."""
    monkeypatch.setenv(signals.WORKER_KIND_ENV, "gpu")
    monkeypatch.setenv(signals.WORKER_QUEUES_ENV, "gpu_interactive,gpu,cpu")
    monkeypatch.setenv(signals.WORKER_ID_ENV, "gpu@laptop")
    record = _Recorder(monkeypatch)
    signals.on_worker_ready(sender=None)
    assert record.calls == [
        ("thread", "gpu", "gpu@laptop"),
        "start",
        ("thread", "cpu", "gpu@laptop"),
        "start",
        ("reconcile", "gpu"),
        ("reconcile", "cpu"),
        "credit",
        "capabilities",
        "sweeper",
        ("after_restart", ("gpu", "cpu")),
    ]
    assert len(signals._state["heartbeats"]) == 2
    signals.on_worker_shutdown()


def test_cpu_worker_does_not_publish_capabilities(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(signals.WORKER_KIND_ENV, "cpu")
    monkeypatch.setenv(signals.WORKER_QUEUES_ENV, "cpu")
    monkeypatch.setenv(signals.WORKER_ID_ENV, "cpu@may")
    record = _Recorder(monkeypatch)
    signals.on_worker_ready(sender=None)
    assert "capabilities" not in record.calls and "sweeper" not in record.calls
    assert ("reconcile", "cpu") in record.calls and "credit" in record.calls
    signals.on_worker_shutdown()


def test_worker_ready_survives_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(signals.WORKER_KIND_ENV, "gpu")
    monkeypatch.setenv(signals.WORKER_QUEUES_ENV, "gpu_interactive,gpu")
    record = _Recorder(monkeypatch)

    def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("CSDL chưa sẵn sàng")

    monkeypatch.setattr(runner, "reconcile_on_startup", boom)
    monkeypatch.setattr(runner, "reconcile_after_restart", boom)
    monkeypatch.setattr(runner, "publish_capabilities", boom)
    monkeypatch.setattr(maintenance, "check_credit_ledger", boom)
    signals.on_worker_ready(sender=None)
    # Heartbeat và luồng dọn file nghe thử vẫn chạy dù các bước khác lỗi.
    assert "start" in record.calls and "sweeper" in record.calls
    signals.on_worker_shutdown()


def test_parent_pid_option_parsed() -> None:
    parser = cli.make_parser()
    assert parser.parse_args([]).parent_pid is None
    assert parser.parse_args(["--parent-pid", "1234"]).parent_pid == 1234
    with pytest.raises(SystemExit):
        parser.parse_args(["--parent-pid", "abc"])


def test_watch_parent_terms_then_kills_when_parent_gone() -> None:
    import os
    import signal

    checks = iter([True, True, False])
    sent: list[tuple[int, int]] = []
    slept: list[float] = []
    thread = cli.watch_parent(
        4321,
        poll_sec=0.5,
        grace_sec=7.0,
        alive=lambda pid: pid == 4321 and next(checks),
        kill=lambda pid, sig: sent.append((pid, sig)),
        sleep=slept.append,
    )
    thread.join(timeout=5)
    assert not thread.is_alive() and thread.daemon
    assert sent == [(os.getpid(), signal.SIGTERM), (os.getpid(), signal.SIGKILL)]
    assert slept == [0.5, 0.5, 7.0]


def test_parent_alive_uses_direct_parent() -> None:
    import os

    assert cli._parent_alive(os.getppid()) is True
    assert cli._parent_alive(os.getppid() + 999_999) is False


def test_main_starts_watchdog_only_with_parent_pid(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.worker.celery_app import celery_app

    watched: list[int] = []
    monkeypatch.setattr(celery_app, "worker_main", lambda argv: None)
    monkeypatch.setattr(cli, "watch_parent", lambda pid: watched.append(pid))
    monkeypatch.setenv("VIDUB_WORKER_KIND", "")
    monkeypatch.setenv("VIDUB_WORKER_QUEUES", "")
    assert cli.main(["--queues", "cpu"]) == 0
    assert watched == []
    assert cli.main(["--queues", "cpu", "--parent-pid", "77"]) == 0
    assert watched == [77]


def test_worker_exits_when_parent_dies(tmp_path: Any) -> None:
    """Tiến trình thật: cha trung gian khởi `python -m app.worker --parent-pid <cha>` rồi chết; worker (không
    kết nối được broker cũng không sao) phải tự tắt trong thời gian ân hạn."""
    import os
    import subprocess
    import sys
    import time
    from pathlib import Path

    server_dir = Path(__file__).resolve().parents[1]
    pid_file = tmp_path / "worker.pid"
    launcher = (
        "import os, subprocess, sys\n"
        "p = subprocess.Popen([sys.executable, '-m', 'app.worker', '--queues', 'cpu', '--pool', 'solo',"
        " '--hostname', 'cpu@watchdog-test', '--parent-pid', str(os.getpid())],"
        " stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)\n"
        f"open({str(pid_file)!r}, 'w').write(str(p.pid))\n"
        "import time; time.sleep(8)\n"
    )
    env = dict(os.environ)
    # Broker không tồn tại: worker chỉ thử kết nối lại, không lấy task của phiên test nào.
    env["REDIS_URL"] = "redis://127.0.0.1:1/0"
    parent = subprocess.Popen([sys.executable, "-c", launcher], cwd=str(server_dir), env=env)  # noqa: S603
    deadline = time.monotonic() + 30
    while not (pid_file.exists() and pid_file.read_text()) and time.monotonic() < deadline:
        time.sleep(0.1)
    worker_pid = int(pid_file.read_text())

    def running() -> bool:
        try:
            os.kill(worker_pid, 0)
        except ProcessLookupError:
            return False
        stat = Path(f"/proc/{worker_pid}/stat")
        return not (stat.exists() and stat.read_text().split(")")[-1].split()[0] == "Z")

    try:
        time.sleep(4)
        assert running(), "worker phải còn chạy khi tiến trình cha còn sống"
        assert parent.wait(timeout=30) == 0
        deadline = time.monotonic() + cli.PARENT_GRACE_SEC + 30
        while running() and time.monotonic() < deadline:
            time.sleep(0.5)
        assert not running(), "worker vẫn chạy sau khi tiến trình cha chết"
    finally:
        if running():
            os.kill(worker_pid, 9)
