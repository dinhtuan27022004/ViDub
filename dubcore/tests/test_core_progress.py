"""Kênh tiến độ: JSON lines một dòng mỗi sự kiện, fd riêng, stdout của thư viện sang stderr."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from enum import Enum
from pathlib import Path

import numpy as np
import pytest

from dubcore.core import progress
from dubcore.core.interfaces import ProgressFn, TaskProgress


def test_memory_channel_progress_events() -> None:
    ch = progress.MemoryChannel(stage="asr")
    ch(0.42, "Đã nhận dạng 131/312 giây âm thanh")
    ch(1.7)
    ch(-3, None)
    ch(float("nan"), "x")
    assert ch.events == [
        {
            "event": "progress",
            "stage": "asr",
            "progress": 0.42,
            "message": "Đã nhận dạng 131/312 giây âm thanh",
        },
        {"event": "progress", "stage": "asr", "progress": 1.0, "message": None},
        {"event": "progress", "stage": "asr", "progress": 0.0, "message": None},
        {"event": "progress", "stage": "asr", "progress": 0.0, "message": "x"},
    ]
    assert all(line.endswith("\n") and line.count("\n") == 1 for line in ch.lines)
    assert "Đã nhận dạng" in ch.lines[0]  # không escape Unicode


def test_channel_satisfies_progress_protocols() -> None:
    ch = progress.MemoryChannel()
    fn: ProgressFn = ch
    fn(0.5, "nửa")
    assert isinstance(ch, TaskProgress)


def test_task_events_and_terminal_lines() -> None:
    ch = progress.MemoryChannel(stage="tts")
    ch.started(command="synthesize", adapter="f5tts_vi")
    ch.metrics(load_s=12.3, torch_reserved_peak_mb=5120)
    ch.segment_done("seg_00012", task_id="task_k2p9x4mz", duration=2.61)
    err = {"code": "TTS_FAILED", "message": "m", "details": {"adapter_code": "REF_TEXT_REQUIRED"}}
    ch.segment_failed("seg_00040", err, task_id="task_x")
    ch.task_done("task_9w3c5h7e", duration=2.41)
    ch.task_failed("task_y", err)
    ch.done(adapter="f5tts_vi", elapsed_sec=3.2)
    ch.error(err, exit_code=15)
    kinds = [e["event"] for e in ch.events]
    assert kinds == [
        "started",
        "metrics",
        "segment_done",
        "segment_failed",
        "task_done",
        "task_failed",
        "done",
        "error",
    ]
    assert ch.of("segment_done")[0] == {
        "event": "segment_done",
        "segment_id": "seg_00012",
        "task_id": "task_k2p9x4mz",
        "duration": 2.61,
    }
    assert ch.of("error")[0] == {
        "event": "error",
        "stage": "tts",
        "exit_code": 15,
        "code": "TTS_FAILED",
        "message": "m",
        "details": {"adapter_code": "REF_TEXT_REQUIRED"},
    }
    assert progress.event_error(ch.of("error")[0]) == err
    assert progress.event_error(ch.of("segment_failed")[0]) == err
    assert progress.event_error(ch.of("task_failed")[0]) == err
    assert progress.event_error(ch.of("done")[0]) is None


def test_encode_handles_paths_enums_numpy_sets() -> None:
    class Color(str, Enum):
        RED = "red"

    line = progress.encode_event(
        "metrics",
        {
            "path": Path("/data/x.wav"),
            "c": Color.RED,
            "n": np.float32(1.5),
            "i": np.int64(3),
            "s": {1},
            "event": "x",
        },
    )
    assert json.loads(line) == {
        "event": "metrics",
        "path": "/data/x.wav",
        "c": "red",
        "n": 1.5,
        "i": 3,
        "s": [1],
    }


def test_fd_channel_over_pipe() -> None:
    r, w = os.pipe()
    ch = progress.FdChannel(w, stage="mix")
    ch(0.25, "a" * 10_000)  # dòng dài hơn PIPE_BUF vẫn ghi đủ
    ch.done(elapsed_sec=1.0)
    ch.close()
    with os.fdopen(r, "rb") as f:
        lines = f.read().decode("utf-8").splitlines()
    events = [progress.parse_event(line) for line in lines]
    assert [e["event"] for e in events if e] == ["progress", "done"]
    assert len(events[0]["message"]) == 10_000  # type: ignore[index]


def test_fd_channel_survives_closed_reader() -> None:
    r, w = os.pipe()
    os.close(r)
    ch = progress.FdChannel(w)
    ch(0.1)  # EPIPE: kênh tự tắt, không làm hỏng khâu
    ch(0.2)
    ch.close()


def test_parse_event_rejects_garbage() -> None:
    assert progress.parse_event("in rác của thư viện") is None
    assert progress.parse_event("[1,2]") is None
    assert progress.parse_event('{"progress": 0.4}') is None
    assert progress.parse_event("") is None
    assert progress.parse_event(b'{"event":"progress","progress":0.5}\n') == {
        "event": "progress",
        "progress": 0.5,
    }


def test_scaled_progress() -> None:
    ch = progress.MemoryChannel()
    sub = progress.scaled(ch, 0.8, 0.9)
    sub(0.5, "áp xưng hô")
    sub(2.0)
    assert [e["progress"] for e in ch.events] == [0.85, 0.9]


def test_emit_metrics_goes_to_current_channel() -> None:
    ch = progress.MemoryChannel(stage="translate")
    progress.emit_metrics(load_s=1.0)  # chưa có kênh: không làm gì
    progress.set_current(ch)
    try:
        assert progress.current() is ch
        progress.emit_metrics(load_s=2.5, rtf=0.3)
    finally:
        progress.set_current(None)
    assert ch.events == [{"event": "metrics", "stage": "translate", "load_s": 2.5, "rtf": 0.3}]


def test_stream_channel() -> None:
    import io

    buf = io.StringIO()
    progress.StreamChannel(buf, stage="extract")(0.5)
    assert json.loads(buf.getvalue()) == {
        "event": "progress",
        "stage": "extract",
        "progress": 0.5,
        "message": None,
    }


def test_progress_fd_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(progress.PROGRESS_FD_ENV, raising=False)
    assert progress.progress_fd_from_env() is None
    monkeypatch.setenv(progress.PROGRESS_FD_ENV, "5")
    assert progress.progress_fd_from_env() == 5
    monkeypatch.setenv(progress.PROGRESS_FD_ENV, "x")
    with pytest.raises(ValueError):
        progress.progress_fd_from_env()


_CHILD = textwrap.dedent("""
    import os, sys, ctypes
    from dubcore.core import progress
    print("trước khi mở kênh")          # vẫn ra stdout gốc
    fd = int(sys.argv[1]) if len(sys.argv) > 1 else None
    ch = progress.open_channel(fd, stage="tts")
    print("print của thư viện")
    os.write(1, b"ghi thang fd 1 nhu code C\\n")
    ctypes.CDLL(None).puts(b"puts cua libc")
    ch(0.5, "nửa")
    ch.done(elapsed_sec=0.1)
""")


def test_open_channel_redirects_stdout_to_stderr(tmp_path: Path) -> None:
    script = tmp_path / "child.py"
    script.write_text(_CHILD, encoding="utf-8")
    proc = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    assert lines[0] == "trước khi mở kênh"
    assert [progress.parse_event(x)["event"] for x in lines[1:]] == ["progress", "done"]  # type: ignore[index]
    for text in ("print của thư viện", "ghi thang fd 1 nhu code C", "puts cua libc"):
        assert text in proc.stderr


def test_open_channel_with_inherited_fd(tmp_path: Path) -> None:
    script = tmp_path / "child.py"
    script.write_text(_CHILD, encoding="utf-8")
    r, w = os.pipe()
    try:
        proc = subprocess.run(
            [sys.executable, str(script), str(w)], capture_output=True, text=True, timeout=60, pass_fds=(w,)
        )
    finally:
        os.close(w)
    with os.fdopen(r, "rb") as f:
        lines = f.read().decode("utf-8").splitlines()
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.splitlines() == ["trước khi mở kênh"]  # stdout gốc không nhận gì thêm
    assert [progress.parse_event(x)["event"] for x in lines] == ["progress", "done"]  # type: ignore[index]
    assert "print của thư viện" in proc.stderr


def test_open_channel_rejects_reserved_fds() -> None:
    with pytest.raises(ValueError):
        progress.open_channel(2)
    with pytest.raises(OSError):
        progress.open_channel(987)
