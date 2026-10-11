"""Kênh tiến độ của tiến trình con dubcore.run (canon mục 18; docs/adr/0101).

Việc đầu tiên của dubcore.run là open_channel(): sys.stdout.flush(); kênh = os.dup(1) (pipe stdout của
runner); os.dup2(2, 1). Từ đó mọi print của thư viện (kể cả từ code C) sang stderr, tức logs/{khâu}.log.
Runner muốn dùng fd riêng thì truyền --progress-fd N (hoặc biến DUB_PROGRESS_FD=N) cho fd đã kế thừa;
stdout vẫn được chuyển sang stderr.

Kênh chỉ chứa JSON lines, mỗi sự kiện một dòng, khoá "event" cho biết loại (theo mục "Giao diện nội bộ
giữa các module"):
  {"event": "started", "stage": "tts", "command": "synthesize", "adapter": "f5tts_vi", ...}
  {"event": "progress", "stage": "asr", "progress": 0.42, "message": "Đã nhận dạng 131/312 giây âm thanh"}
  {"event": "metrics", "stage": "tts", "load_s": 12.3, "torch_reserved_peak_mb": 5120}
  {"event": "segment_done", "segment_id": "seg_00012", "task_id": "task_k2p9x4mz"}
  {"event": "segment_failed", "segment_id": "seg_00040", "task_id": "...", "error": {code, message, details}}
  {"event": "task_done", "task_id": "task_9w3c5h7e", "duration": 2.41}
  {"event": "task_failed", "task_id": "task_9w3c5h7e", "error": {code, message, details}}
  {"event": "done", "stage": "asr", "adapter": "faster_whisper", "elapsed_sec": 149.0, ...}     (dòng cuối)
  {"event": "error", "stage": "tts", "code": "TTS_FAILED", "message": "...", "details": {...},
   "exit_code": 15}                                                                              (dòng cuối)
Không giới hạn tần suất ở đây: runner gộp còn tối đa 2 sự kiện stage.progress mỗi giây.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import logging
import math
import os
import sys
import threading
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Mapping

from dubcore.core.interfaces import ProgressFn

log = logging.getLogger(__name__)

PROGRESS_FD_ENV = "DUB_PROGRESS_FD"
EVENT_STARTED = "started"
EVENT_PROGRESS = "progress"
EVENT_METRICS = "metrics"
EVENT_SEGMENT_DONE = "segment_done"
EVENT_SEGMENT_FAILED = "segment_failed"
EVENT_TASK_DONE = "task_done"
EVENT_TASK_FAILED = "task_failed"
EVENT_DONE = "done"
EVENT_ERROR = "error"
EVENTS = (EVENT_STARTED, EVENT_PROGRESS, EVENT_METRICS, EVENT_SEGMENT_DONE, EVENT_SEGMENT_FAILED,
          EVENT_TASK_DONE, EVENT_TASK_FAILED, EVENT_DONE, EVENT_ERROR)
TERMINAL_EVENTS = (EVENT_DONE, EVENT_ERROR)


def _json_default(obj: Any) -> Any:
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, Enum):
        return obj.value
    if isinstance(obj, (set, frozenset, tuple)):
        return list(obj)
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return dataclasses.asdict(obj)
    item = getattr(obj, "item", None)   # số vô hướng numpy
    if callable(item):
        return item()
    return str(obj)


def _clamp01(x: float) -> float:
    x = float(x)
    if math.isnan(x):
        return 0.0
    return min(1.0, max(0.0, x))


def encode_event(event: str, fields: Mapping[str, Any]) -> str:
    """Một dòng JSON (không xuống dòng bên trong) cho sự kiện."""
    payload = {"event": event, **{k: v for k, v in fields.items() if k != "event"}}
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=_json_default) + "\n"


class ProgressChannel:
    """Ghi sự kiện lên kênh tiến độ. Gọi như ProgressFn: channel(0.42, "Đã sinh 50/142 câu").

    Dùng cho cả khâu (đưa vào run(job_dir, cfg, progress)) và tác vụ lẻ (TaskProgress)."""

    def __init__(self, stage: str | None = None) -> None:
        self.stage = stage
        self._lock = threading.Lock()
        self._broken = False

    # -- ghi thô --
    def _write(self, line: str) -> None:
        raise NotImplementedError

    def emit(self, event: str, **fields: Any) -> None:
        line = encode_event(event, fields)
        with self._lock:
            if self._broken:
                return
            try:
                self._write(line)
            except OSError as e:  # runner đã đóng pipe: bỏ kênh, khâu vẫn chạy tiếp
                self._broken = True
                log.warning("kênh tiến độ hỏng (%s), bỏ các sự kiện tiếp theo", e)

    def _with_stage(self, fields: dict[str, Any]) -> dict[str, Any]:
        if self.stage is not None:
            fields.setdefault("stage", self.stage)
        return fields

    # -- sự kiện --
    def __call__(self, fraction: float, message: str | None = None) -> None:
        self.emit(EVENT_PROGRESS, **self._with_stage({"progress": round(_clamp01(fraction), 4),
                                                      "message": message}))

    def progress(self, fraction: float, message: str | None = None) -> None:
        self(fraction, message)

    def started(self, **fields: Any) -> None:
        self.emit(EVENT_STARTED, **self._with_stage(dict(fields)))

    def metrics(self, **values: Any) -> None:
        self.emit(EVENT_METRICS, **self._with_stage(dict(values)))

    def segment_done(self, segment_id: str, task_id: str | None = None, **extra: Any) -> None:
        self.emit(EVENT_SEGMENT_DONE, segment_id=segment_id, task_id=task_id, **extra)

    def segment_failed(self, segment_id: str, error: Mapping[str, Any], task_id: str | None = None) -> None:
        self.emit(EVENT_SEGMENT_FAILED, segment_id=segment_id, task_id=task_id, error=dict(error))

    def task_done(self, task_id: str, **extra: Any) -> None:
        self.emit(EVENT_TASK_DONE, task_id=task_id, **extra)

    def task_failed(self, task_id: str, error: Mapping[str, Any]) -> None:
        self.emit(EVENT_TASK_FAILED, task_id=task_id, error=dict(error))

    def done(self, **fields: Any) -> None:
        self.emit(EVENT_DONE, **self._with_stage(dict(fields)))

    def error(self, error: Mapping[str, Any], **fields: Any) -> None:
        """Dòng error cuối: code, message, details ở cấp trên cùng (định dạng của mục Giao diện nội bộ)."""
        payload = self._with_stage(dict(fields))
        payload.update(code=error.get("code"), message=error.get("message", ""),
                       details=dict(error.get("details") or {}))
        self.emit(EVENT_ERROR, **payload)

    def close(self) -> None:
        """Đóng kênh (mặc định không làm gì)."""


class FdChannel(ProgressChannel):
    """Kênh trên một file descriptor (pipe của runner)."""

    def __init__(self, fd: int, stage: str | None = None, *, close_fd: bool = True) -> None:
        super().__init__(stage)
        self.fd = fd
        self._close_fd = close_fd

    def _write(self, line: str) -> None:
        data = line.encode("utf-8")
        view = memoryview(data)
        while view:
            n = os.write(self.fd, view)
            view = view[n:]

    def close(self) -> None:
        if self._close_fd and self.fd >= 0:
            with contextlib.suppress(OSError):
                os.close(self.fd)
            self.fd = -1


class MemoryChannel(ProgressChannel):
    """Kênh trong bộ nhớ cho test, notebook và gọi khâu trực tiếp: events là list dict đã parse."""

    def __init__(self, stage: str | None = None) -> None:
        super().__init__(stage)
        self.lines: list[str] = []
        self.events: list[dict[str, Any]] = []

    def _write(self, line: str) -> None:
        self.lines.append(line)
        self.events.append(json.loads(line))

    def of(self, event: str) -> list[dict[str, Any]]:
        return [e for e in self.events if e.get("event") == event]


class StreamChannel(ProgressChannel):
    """Kênh trên một stream văn bản đã mở (ví dụ sys.stderr khi chạy thử bằng tay)."""

    def __init__(self, stream: Any, stage: str | None = None) -> None:
        super().__init__(stage)
        self.stream = stream

    def _write(self, line: str) -> None:
        self.stream.write(line)
        self.stream.flush()


def null_progress(fraction: float, message: str | None = None) -> None:
    """ProgressFn không làm gì."""


def scaled(progress: ProgressFn | Callable[..., None], lo: float, hi: float) -> Callable[..., None]:
    """Đổi tiến độ 0..1 của một chặng con sang [lo, hi] của khâu, ví dụ translate: dịch 0..0,8,
    áp xưng hô 0,8..0,9, kiểm độ dài 0,9..1."""
    def fn(fraction: float, message: str | None = None) -> None:
        progress(lo + (hi - lo) * _clamp01(fraction), message)  # type: ignore[arg-type]
    return fn


def progress_fd_from_env() -> int | None:
    raw = os.environ.get(PROGRESS_FD_ENV, "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        raise ValueError(f"{PROGRESS_FD_ENV} phải là số fd: {raw!r}") from None


def redirect_stdout_to_stderr() -> int:
    """sys.stdout.flush(); fd mới = os.dup(1); os.dup2(2, 1). Trả fd giữ stdout gốc."""
    with contextlib.suppress(Exception):
        sys.stdout.flush()
    saved = os.dup(1)
    os.dup2(2, 1)
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(line_buffering=True)  # type: ignore[union-attr]
    return saved


def open_channel(fd: int | None = None, stage: str | None = None) -> FdChannel:
    """Mở kênh tiến độ cho tiến trình dubcore.run và chuyển stdout sang stderr.

    fd=None: kênh là stdout gốc (pipe của runner). fd là số: dùng fd kế thừa đó, stdout gốc bị đóng
    sau khi chuyển (mọi print vẫn sang stderr)."""
    if fd == 1:
        fd = None
    if fd is not None:
        if fd in (0, 2):
            raise ValueError(f"fd kênh tiến độ không được là {fd} (stdin/stderr)")
        os.fstat(fd)  # fd sai thì OSError ngay
    saved = redirect_stdout_to_stderr()
    if fd is None:
        return FdChannel(saved, stage)
    os.close(saved)
    return FdChannel(fd, stage)


_CURRENT: ProgressChannel | None = None


def set_current(channel: ProgressChannel | None) -> None:
    """dubcore.run đặt kênh của tiến trình để thư viện gửi số đo bằng emit_metrics()."""
    global _CURRENT
    _CURRENT = channel


def current() -> ProgressChannel | None:
    return _CURRENT


def emit_metrics(**values: Any) -> None:
    """Gửi dòng metrics (load_s, rtf, torch_reserved_peak_mb...) lên kênh của tiến trình nếu có."""
    if _CURRENT is not None:
        _CURRENT.metrics(**values)


def parse_event(line: str | bytes) -> dict[str, Any] | None:
    """Phía runner: một dòng của kênh -> dict sự kiện, hoặc None nếu không phải JSON object có "event"
    (runner ghi cảnh báo vào log rồi bỏ qua, không làm hỏng khâu)."""
    if isinstance(line, bytes):
        line = line.decode("utf-8", errors="replace")
    line = line.strip()
    if not line:
        return None
    try:
        obj = json.loads(line)
    except json.JSONDecodeError:
        return None
    if not isinstance(obj, dict) or not isinstance(obj.get("event"), str):
        return None
    return obj


def event_error(event: Mapping[str, Any]) -> dict[str, Any] | None:
    """error {code, message, details} của sự kiện error, segment_failed hoặc task_failed."""
    kind = event.get("event")
    if kind == EVENT_ERROR:
        return {"code": event.get("code"), "message": event.get("message", ""),
                "details": dict(event.get("details") or {})}
    if kind in (EVENT_SEGMENT_FAILED, EVENT_TASK_FAILED) and isinstance(event.get("error"), Mapping):
        err = event["error"]
        return {"code": err.get("code"), "message": err.get("message", ""),
                "details": dict(err.get("details") or {})}
    return None


__all__ = [
    "EVENTS", "EVENT_DONE", "EVENT_ERROR", "EVENT_METRICS", "EVENT_PROGRESS", "EVENT_SEGMENT_DONE",
    "EVENT_SEGMENT_FAILED", "EVENT_STARTED", "EVENT_TASK_DONE", "EVENT_TASK_FAILED", "PROGRESS_FD_ENV",
    "TERMINAL_EVENTS", "FdChannel", "MemoryChannel", "ProgressChannel", "StreamChannel", "current",
    "emit_metrics", "encode_event", "event_error", "null_progress", "open_channel", "parse_event",
    "progress_fd_from_env", "redirect_stdout_to_stderr", "scaled", "set_current",
]
