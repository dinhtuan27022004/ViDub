"""Chạy worker Celery trên máy dev: `python -m app.worker --queues cpu|gpu_interactive,gpu`.

Bọc `celery -A app.worker.celery_app worker` với đúng tham số của kế hoạch (ADR 0646, 0861):
- `--queues gpu_interactive,gpu` (mặc định): worker GPU, concurrency 1, prefetch 1, tên node gpu@<máy>;
- `--queues cpu`: worker CPU, concurrency 2, prefetch 1, tên node cpu@<máy>;
- máy dev chỉ một tiến trình: `--queues cpu,gpu_interactive,gpu` (worker GPU nhận cả khâu CPU).
Tuỳ chọn: --concurrency, --loglevel, --pool (prefork mặc định; solo cho gỡ lỗi), --hostname, --parent-pid
(worker tự tắt khi tiến trình cha đó chết; dùng cho test và script tự khởi worker, ADR 0868).

Ví dụ (sau `source scripts/dev-env.sh`, trong thư mục server):
    python -m app.worker --queues gpu_interactive,gpu
    python -m app.worker --queues cpu
"""

from __future__ import annotations

import argparse
import os
import signal
import sys
import threading
import time
from collections.abc import Callable, Sequence

from app.core.enums import CeleryQueue
from app.worker.celery_app import (
    CPU_WORKER_CONCURRENCY,
    GPU_WORKER_CONCURRENCY,
    GPU_WORKER_QUEUES,
    worker_kind_from_queues,
)

DEFAULT_QUEUES = ",".join(q.value for q in GPU_WORKER_QUEUES)
_VALID = {q.value for q in CeleryQueue}
# Watchdog tiến trình cha: chu kỳ kiểm tra và thời gian chờ warm shutdown trước khi SIGKILL chính mình.
PARENT_POLL_SEC = 1.0
PARENT_GRACE_SEC = 30.0


def parse_queues(raw: str) -> list[str]:
    """`gpu_interactive,gpu` -> danh sách; gpu_interactive luôn đứng trước gpu (thứ tự ưu tiên của kombu)."""
    names = [q.strip() for q in raw.split(",") if q.strip()]
    if not names:
        raise ValueError("--queues không được rỗng")
    bad = [q for q in names if q not in _VALID]
    if bad:
        raise ValueError(f"hàng đợi không hợp lệ: {', '.join(bad)} (chỉ có cpu, gpu, gpu_interactive)")
    order = [CeleryQueue.GPU_INTERACTIVE.value, CeleryQueue.GPU.value, CeleryQueue.CPU.value]
    return sorted(dict.fromkeys(names), key=order.index)


def build_argv(args: argparse.Namespace) -> list[str]:
    """Tham số cho celery_app.worker_main."""
    queues = parse_queues(args.queues)
    kind = worker_kind_from_queues(queues)
    concurrency = args.concurrency or (GPU_WORKER_CONCURRENCY if kind == "gpu" else CPU_WORKER_CONCURRENCY)
    hostname = args.hostname or f"{kind}@%h"
    return [
        "worker",
        "-Q",
        ",".join(queues),
        "-c",
        str(concurrency),
        "--prefetch-multiplier",
        "1",
        "-n",
        hostname,
        "--loglevel",
        args.loglevel,
        "-P",
        args.pool,
        "--without-gossip",
        "--without-mingle",
    ]


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.worker", description="Chạy worker Celery của ViDub (cpu hoặc gpu)."
    )
    parser.add_argument(
        "--queues",
        default=DEFAULT_QUEUES,
        help="cpu | gpu_interactive,gpu (mặc định) | cpu,gpu_interactive,gpu (máy dev một tiến trình)",
    )
    parser.add_argument("--concurrency", type=int, default=None, help="mặc định 1 (gpu) hoặc 2 (cpu)")
    parser.add_argument("--loglevel", default="INFO")
    parser.add_argument("--pool", default="prefork", choices=["prefork", "solo", "threads"])
    parser.add_argument("--hostname", default=None, help="tên node, mặc định <loại>@%%h")
    parser.add_argument(
        "--parent-pid",
        type=int,
        default=None,
        help="tự tắt (SIGTERM, rồi SIGKILL sau 30 giây) khi tiến trình cha có PID này không còn là cha",
    )
    return parser


def _parent_alive(parent_pid: int) -> bool:
    """Cha còn sống khi vẫn là cha trực tiếp (bị nhận nuôi bởi init/subreaper nghĩa là cha đã chết)."""
    return os.getppid() == parent_pid


def watch_parent(
    parent_pid: int,
    *,
    poll_sec: float = PARENT_POLL_SEC,
    grace_sec: float = PARENT_GRACE_SEC,
    alive: Callable[[int], bool] = _parent_alive,
    kill: Callable[[int, int], None] = os.kill,
    sleep: Callable[[float], None] = time.sleep,
) -> threading.Thread:
    """Luồng nền: cha chết -> SIGTERM chính mình (Celery warm shutdown, runner dừng tiến trình con của
    khâu); quá grace_sec vẫn còn sống -> SIGKILL. Tránh worker mồ côi tiếp tục nhận task của phiên sau."""

    def loop() -> None:
        while alive(parent_pid):
            sleep(poll_sec)
        me = os.getpid()
        kill(me, signal.SIGTERM)
        sleep(grace_sec)
        kill(me, signal.SIGKILL)

    thread = threading.Thread(target=loop, name="vidub-parent-watchdog", daemon=True)
    thread.start()
    return thread


def main(argv: Sequence[str] | None = None) -> int:
    parser = make_parser()
    args = parser.parse_args(argv)
    try:
        celery_argv = build_argv(args)
    except ValueError as exc:
        parser.error(str(exc))
    queues = parse_queues(args.queues)
    os.environ["VIDUB_WORKER_KIND"] = worker_kind_from_queues(queues)
    os.environ["VIDUB_WORKER_QUEUES"] = ",".join(queues)
    if args.parent_pid is not None:
        watch_parent(args.parent_pid)
    from app.worker.celery_app import celery_app

    celery_app.worker_main(celery_argv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
