"""Tiến trình con giả cho test runner: ghi sự kiện lên kênh tiến độ (--progress-fd N) như dubcore.run.

Dùng: python worker_fake_child.py <kịch bản> [tham số...] --progress-fd N [--oom-level L]
Kịch bản:
- done: 40 dòng progress liên tiếp, một dòng hỏng, metrics, rồi done; in ra stdout/stderr (vào log).
- oom_once: oom-level 0 thì error GPU_OUT_OF_MEMORY thoát 10; oom-level 1 thì như done.
- oom_always: luôn error GPU_OUT_OF_MEMORY thoát 10.
- error <MÃ>: dòng error với mã cho trước, thoát 15.
- exit <mã>: thoát với mã cho trước, không dòng error.
- sleep <giây>: progress 0.1 rồi ngủ (để test huỷ, timeout).
- tasks <task_id,...>: task_done cho từng task (preview), rồi done.
- segments <seg_id:task_id,...> [fail_seg]: segment_done cho từng câu (câu fail_seg thì segment_failed).
"""

from __future__ import annotations

import json
import os
import sys
import time


def main(argv: list[str]) -> int:
    fd = int(argv[argv.index("--progress-fd") + 1])
    oom_level = int(argv[argv.index("--oom-level") + 1]) if "--oom-level" in argv else 0
    cleaned: list[str] = []
    skip = False
    for a in argv:
        if skip:
            skip = False
            continue
        if a in ("--progress-fd", "--oom-level"):
            skip = True
            continue
        cleaned.append(a)
    args = cleaned
    mode = args[0]

    def emit(event: str, **fields: object) -> None:
        os.write(fd, (json.dumps({"event": event, **fields}) + "\n").encode())

    print("dòng stdout của thư viện")
    sys.stderr.write("log stderr của khâu\n")
    sys.stderr.flush()
    emit("started", adapter="fake_adapter", oom_level=oom_level)
    if mode == "done" or (mode == "oom_once" and oom_level >= 1):
        for i in range(40):
            emit("progress", progress=(i + 1) / 40, message=f"Đã xử lý {i + 1}/40")
        os.write(fd, b"khong phai json\n")
        emit("metrics", load_s=1.5, torch_reserved_peak_mb=1234)
        emit("done", adapter="fake_adapter", elapsed_sec=0.1, torch_reserved_peak_mb=1300)
        return 0
    if mode in ("oom_once", "oom_always"):
        emit(
            "error",
            code="GPU_OUT_OF_MEMORY",
            message="CUDA out of memory",
            details={"oom_level": oom_level},
            exit_code=10,
        )
        return 10
    if mode == "error":
        emit(
            "error",
            code=args[1],
            message="Lỗi giả lập",
            details={"adapter_code": "EMPTY_AUDIO"},
            exit_code=15,
        )
        return 15
    if mode == "exit":
        return int(args[1])
    if mode == "sleep":
        emit("progress", progress=0.1, message="Đang chạy")
        time.sleep(float(args[1]))
        emit("done", adapter="fake_adapter")
        return 0
    if mode == "tasks":
        for task_id in args[1].split(","):
            emit("task_done", task_id=task_id, duration=2.41, adapter="fake_adapter")
        emit("done", adapter="fake_adapter")
        return 0
    if mode == "segments":
        fail = args[2] if len(args) > 2 else None
        for pair in args[1].split(","):
            seg, task_id = pair.split(":")
            if seg == fail:
                emit(
                    "segment_failed",
                    segment_id=seg,
                    task_id=task_id,
                    error={
                        "code": "TTS_FAILED",
                        "message": "rỗng",
                        "details": {"adapter_code": "EMPTY_AUDIO"},
                    },
                )
            else:
                emit("segment_done", segment_id=seg, task_id=task_id)
        emit("done", adapter="fake_adapter")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
