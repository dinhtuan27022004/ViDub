"""Nối tín hiệu vòng đời worker Celery với runner (ADR 0861, 0869).

- celeryd_init (tiến trình chính, trước khi tạo pool): xác định loại worker theo hàng đợi đang nghe
  (gpu_interactive, gpu -> "gpu"; cpu -> "cpu"; máy dev một tiến trình nghe cả ba hàng là cả hai loại), dựng
  RunnerContext và ghi VIDUB_WORKER_KIND, VIDUB_WORKER_QUEUES, VIDUB_WORKER_ID, VIDUB_WORKER_BOOT (mã của lần
  khởi động này) vào môi trường để tiến trình con của pool dùng cùng ngữ cảnh.
- worker_process_init (mỗi tiến trình con của pool): bỏ pool kết nối CSDL và client Redis kế thừa qua fork.
- worker_ready (chạy trước khi worker lấy task đầu tiên), theo thứ tự:
  1. HeartbeatThread cho từng loại worker (worker:gpu:status, worker:cpu:status) để worker hiện online ngay;
  2. runner.reconcile_on_startup(kind) cho từng loại;
  3. đối soát sổ credit chỉ đọc (app.worker.maintenance.check_credit_ledger, ghi log nếu lệch);
  4. worker GPU: runner.publish_capabilities() và luồng xoá file nghe thử quá 24 giờ;
  5. runner.reconcile_after_restart: khâu running có heartbeat còn mới của lần chạy trước (worker vừa khởi
     động lại nhanh) thì chờ heartbeat quá hạn (tối đa 32 giây) rồi reconcile lại.
  Lỗi ở bước nào cũng chỉ ghi log để worker vẫn nhận việc.
- worker_shutting_down: dừng các luồng nền và bỏ bước chờ reconcile nếu đang chờ.
"""

from __future__ import annotations

import logging
import os
import socket
import threading
import uuid
from collections.abc import Iterable
from typing import Any

from celery import signals

from app.core.enums import CeleryQueue
from app.core.heartbeat import WorkerKind
from app.worker import maintenance, runner
from app.worker.celery_app import worker_kind_from_queues

logger = logging.getLogger(__name__)

WORKER_KIND_ENV = "VIDUB_WORKER_KIND"
WORKER_QUEUES_ENV = "VIDUB_WORKER_QUEUES"
WORKER_ID_ENV = "VIDUB_WORKER_ID"
WORKER_BOOT_ENV = runner.WORKER_BOOT_ENV

_GPU_QUEUES = frozenset({CeleryQueue.GPU.value, CeleryQueue.GPU_INTERACTIVE.value})

_state: dict[str, Any] = {"heartbeat": None, "heartbeats": [], "sweeper": None}
_stop = threading.Event()


def _queue_names(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        return [q.strip() for q in raw.split(",") if q.strip()]
    if isinstance(raw, Iterable):
        return [str(q).strip() for q in raw if str(q).strip()]
    return []


def worker_kind() -> WorkerKind:
    """Loại worker chính đã xác định lúc khởi động (mặc định gpu khi chạy ngoài CLI)."""
    kind = os.environ.get(WORKER_KIND_ENV, "gpu")
    return "cpu" if kind == "cpu" else "gpu"


def worker_kinds() -> tuple[WorkerKind, ...]:
    """Mọi loại worker mà tiến trình này đảm nhận theo hàng đợi đang nghe: ("gpu",), ("cpu",), hoặc
    ("gpu", "cpu") khi một tiến trình nghe cả ba hàng (máy dev, test tích hợp). Chưa biết hàng đợi thì theo
    worker_kind()."""
    queues = set(_queue_names(os.environ.get(WORKER_QUEUES_ENV)))
    kinds: list[WorkerKind] = []
    if queues & _GPU_QUEUES:
        kinds.append("gpu")
    if CeleryQueue.CPU.value in queues:
        kinds.append("cpu")
    return tuple(kinds) or (worker_kind(),)


def worker_id() -> str:
    return os.environ.get(WORKER_ID_ENV) or f"{worker_kind()}@{socket.gethostname()}"


def on_celeryd_init(sender: Any = None, instance: Any = None, options: Any = None, **kwargs: Any) -> None:
    """sender là tên node (gpu@máy); options["queues"] là danh sách -Q."""
    queues = _queue_names((options or {}).get("queues"))
    if not queues and instance is not None:
        try:
            queues = list(instance.app.amqp.queues.consume_from or [])
        except Exception:
            queues = []
    kind = worker_kind_from_queues(queues) if queues else worker_kind()
    os.environ[WORKER_KIND_ENV] = kind
    if queues:
        os.environ[WORKER_QUEUES_ENV] = ",".join(queues)
    os.environ[WORKER_BOOT_ENV] = uuid.uuid4().hex
    if sender:
        os.environ[WORKER_ID_ENV] = str(sender)
    try:
        runner.configure_context(kind, worker_id())
    except Exception:
        logger.exception("Không dựng được ngữ cảnh runner (cấu hình pipeline lỗi?)")


def on_worker_process_init(**kwargs: Any) -> None:
    """Tiến trình con của pool không dùng lại kết nối CSDL hay Redis của tiến trình cha."""
    from app.core.redis import reset_redis_clients
    from app.db.session import reset_engines

    reset_engines()
    reset_redis_clients()
    runner.reset_context()


def on_worker_ready(sender: Any = None, **kwargs: Any) -> None:
    """Xử lý worker_ready (sender là Consumer của worker): xem docstring đầu module."""
    kinds = worker_kinds()
    wid = worker_id()
    _stop.clear()
    if not os.environ.get(WORKER_BOOT_ENV):
        os.environ[WORKER_BOOT_ENV] = uuid.uuid4().hex
    heartbeats = []
    for kind in kinds:
        thread = runner.HeartbeatThread(kind, wid)
        thread.start()
        heartbeats.append(thread)
    _state["heartbeats"] = heartbeats
    _state["heartbeat"] = heartbeats[0] if heartbeats else None
    for kind in kinds:
        try:
            report = runner.reconcile_on_startup(kind)
            logger.info("Reconcile worker %s xong: %s", kind, report)
        except Exception:
            logger.exception("Reconcile lúc khởi động worker %s lỗi", kind)
    try:
        maintenance.check_credit_ledger()
    except Exception:
        logger.exception("Không đối soát được sổ credit lúc khởi động worker")
    if "gpu" in kinds:
        try:
            runner.publish_capabilities()
        except Exception:
            logger.exception("Không ghi được capabilities của worker GPU")
        sweeper = maintenance.PreviewSweepThread()
        sweeper.start()
        _state["sweeper"] = sweeper
    try:
        for report in runner.reconcile_after_restart(kinds, wait=_stop.wait):
            logger.info("Reconcile lại sau khi heartbeat cũ quá hạn: %s", report)
    except Exception:
        logger.exception("Reconcile lại sau khi khởi động lỗi")


def on_worker_shutdown(sender: Any = None, **kwargs: Any) -> None:
    """Xử lý worker_shutting_down: dừng heartbeat và luồng dọn file nghe thử, bỏ bước chờ reconcile."""
    _stop.set()
    for thread in [*(_state.get("heartbeats") or []), _state.get("sweeper")]:
        stop = getattr(thread, "stop", None)
        if callable(stop):
            stop()
    _state["heartbeat"] = None
    _state["heartbeats"] = []
    _state["sweeper"] = None


signals.celeryd_init.connect(on_celeryd_init, weak=False)
signals.worker_process_init.connect(on_worker_process_init, weak=False)
signals.worker_ready.connect(on_worker_ready, weak=False)
signals.worker_shutting_down.connect(on_worker_shutdown, weak=False)
