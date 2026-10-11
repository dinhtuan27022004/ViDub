"""Chạy ffmpeg có báo tiến độ, và chạy ffmpeg lấy log mức info (loudnorm, ebur128).

Bổ sung cho dubcore.core.ffmpeg.run_ffmpeg (chạy với -loglevel error, chờ xong mới trả):
- run_ffmpeg_progress: ffmpeg ghi tiến độ ra ``-progress pipe:1``; hàm đọc ``out_time_us`` và gọi
  progress(tỉ lệ, thông điệp) theo số giây đã xử lý, để khâu extract, separate, mix báo phần trăm thật.
- run_ffmpeg_log: chạy ở mức log info và trả stderr, cho các filter in kết quả đo ra log (loudnorm
  print_format=json, ebur128).
Mọi lỗi (mã thoát khác 0, thiếu chương trình, quá thời gian) thành AdapterError("FFMPEG_FAILED") với
details.stderr_tail là phần cuối stderr, giống run_ffmpeg (06-hợp-đồng-api, Mã lỗi).
"""

from __future__ import annotations

import contextlib
import logging
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Callable, Sequence

from dubcore.core.ffmpeg import STDERR_TAIL_CHARS, ffmpeg_bin
from dubcore.core.interfaces import AdapterError

log = logging.getLogger(__name__)

ProgressCallback = Callable[[float, str | None], None]


def _tail(text: str) -> str:
    return text[-STDERR_TAIL_CHARS:]


def _fail(stderr: str, returncode: int | None, timed_out: bool, timeout: float | None) -> AdapterError:
    tail = _tail(stderr)
    if timed_out:
        return AdapterError("FFMPEG_FAILED", f"ffmpeg quá {timeout} giây", stderr_tail=tail)
    return AdapterError("FFMPEG_FAILED", tail[-400:] or f"ffmpeg thoát mã {returncode}",
                        stderr_tail=tail, returncode=returncode)


def _format_message(message: str | None, done_s: float, total_s: float) -> str | None:
    if message is None:
        return None
    try:
        return message.format(done=int(done_s), total=int(round(total_s)))
    except (KeyError, IndexError, ValueError):
        return message


def run_ffmpeg_progress(args: Sequence[str | Path], *, total_s: float | None,
                        progress: ProgressCallback | None = None, message: str | None = None,
                        timeout: float | None = None, ffmpeg: str | None = None,
                        cwd: str | Path | None = None, loglevel: str = "error") -> str:
    """Chạy ffmpeg -y -hide_banner -nostdin -loglevel <loglevel> -nostats -progress pipe:1 <args>; trả stderr
    (loglevel "info" khi cần đọc kết quả đo của filter như ebur128).

    total_s là độ dài (giây) mà ffmpeg sẽ xử lý; có total_s và progress thì gọi progress(tỉ lệ 0..1,
    thông điệp) mỗi khi ffmpeg báo out_time. message có thể chứa {done} và {total} (giây), ví dụ
    "Đã lấy âm thanh {done}/{total} giây". cwd là thư mục làm việc của ffmpeg (filter subtitles đọc tên
    file tương đối để khỏi thoát ký tự đặc biệt). Lỗi thì AdapterError FFMPEG_FAILED."""
    exe = ffmpeg or ffmpeg_bin()
    cmd = [exe, "-y", "-hide_banner", "-nostdin", "-loglevel", loglevel, "-nostats", "-progress", "pipe:1",
           *map(str, args)]
    with tempfile.TemporaryFile() as err:
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, text=True, bufsize=1,
                                    cwd=str(cwd) if cwd is not None else None)
        except FileNotFoundError as e:
            raise AdapterError("FFMPEG_FAILED", f"không tìm thấy {exe}", stderr_tail="") from e
        timed_out = threading.Event()

        def _kill() -> None:
            timed_out.set()
            with contextlib.suppress(OSError):
                proc.kill()

        timer = threading.Timer(timeout, _kill) if timeout else None
        if timer is not None:
            timer.daemon = True
            timer.start()
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                key, _, value = line.strip().partition("=")
                if key not in ("out_time_us", "out_time_ms") or not (progress and total_s):
                    continue
                try:
                    done_s = int(value) / 1e6   # cả hai khoá đều tính bằng micro giây
                except ValueError:
                    continue                    # "N/A" lúc mới bắt đầu
                done_s = min(max(done_s, 0.0), total_s)
                progress(done_s / total_s, _format_message(message, done_s, total_s))
            returncode = proc.wait()
        finally:
            if timer is not None:
                timer.cancel()
            if proc.poll() is None:   # SIGTERM của runner hoặc lỗi giữa chừng: không để ffmpeg chạy mồ côi
                with contextlib.suppress(OSError):
                    proc.kill()
                proc.wait()
        err.seek(0)
        stderr = err.read().decode("utf-8", errors="replace")
    if returncode != 0 or timed_out.is_set():
        raise _fail(stderr, returncode, timed_out.is_set(), timeout)
    if stderr.strip() and loglevel == "error":
        log.debug("ffmpeg: %s", _tail(stderr))
    return stderr


def run_ffmpeg_log(args: Sequence[str | Path], *, timeout: float | None = None,
                   ffmpeg: str | None = None) -> str:
    """Chạy ffmpeg ở mức log info và trả toàn bộ stderr (nơi loudnorm, ebur128 in kết quả đo)."""
    exe = ffmpeg or ffmpeg_bin()
    cmd = [exe, "-y", "-hide_banner", "-nostdin", "-nostats", "-loglevel", "info", *map(str, args)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=timeout,
                              errors="replace")
    except FileNotFoundError as e:
        raise AdapterError("FFMPEG_FAILED", f"không tìm thấy {exe}", stderr_tail="") from e
    except subprocess.TimeoutExpired as e:
        stderr = e.stderr.decode(errors="replace") if isinstance(e.stderr, bytes) else (e.stderr or "")
        raise _fail(stderr, None, True, timeout) from e
    if proc.returncode != 0:
        raise _fail(proc.stderr, proc.returncode, False, timeout)
    return proc.stderr


__all__ = ["run_ffmpeg_log", "run_ffmpeg_progress"]
