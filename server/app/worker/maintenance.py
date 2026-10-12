"""Việc nền của worker ngoài khâu và task lẻ (ADR 0869).

- `check_credit_ledger()`: đối soát sổ credit lúc worker khởi động (Luồng credit mục 13: `python -m
  app.billing.reconcile --check` chạy lúc worker khởi động). Chỉ đọc, mỗi sai lệch ghi một dòng log cảnh báo;
  sửa vẫn bằng tay qua `--fix` (khu quản trị không có màn đối soát).
- `PreviewSweepThread`: worker GPU xoá file nghe thử quá 24 giờ (app.core.cleanup.sweep_preview_files) lúc
  khởi động rồi mỗi giờ; không dùng Celery beat.
"""

from __future__ import annotations

import logging
import threading

from app.core.cleanup import PREVIEW_TTL_SEC, PreviewSweepReport, sweep_preview_files
from app.credits.reconcile import Problem, check
from app.db.session import session_scope

logger = logging.getLogger(__name__)

PREVIEW_SWEEP_INTERVAL_SEC = 3600.0


def check_credit_ledger() -> list[Problem]:
    """Đối soát chỉ đọc (app.credits.reconcile.check); trả danh sách sai lệch và ghi log từng dòng."""
    with session_scope() as db:
        problems = check(db)
    for problem in problems:
        hint = "" if problem.fixable else " (cần xử lý tay)"
        logger.warning(
            "Đối soát credit lệch [%s] %s: %s%s", problem.kind, problem.subject, problem.detail, hint
        )
    if problems:
        logger.warning(
            "Đối soát credit: %d sai lệch, chạy `python -m app.billing.reconcile --fix` để sửa", len(problems)
        )
    else:
        logger.info("Đối soát credit: sổ credit khớp")
    return problems


class PreviewSweepThread(threading.Thread):
    """Luồng nền xoá file nghe thử quá hạn mỗi `interval` giây (lần đầu chạy ngay) tới khi stop()."""

    def __init__(
        self, interval: float = PREVIEW_SWEEP_INTERVAL_SEC, max_age_sec: float = PREVIEW_TTL_SEC
    ) -> None:
        super().__init__(name="preview-sweep", daemon=True)
        self.interval = interval
        self.max_age_sec = max_age_sec
        self._stop_event = threading.Event()

    def sweep(self) -> PreviewSweepReport | None:
        try:
            return sweep_preview_files(self.max_age_sec)
        except Exception:
            logger.warning("Không dọn được file nghe thử quá hạn", exc_info=True)
            return None

    def run(self) -> None:
        while not self._stop_event.is_set():
            self.sweep()
            self._stop_event.wait(self.interval)

    def stop(self) -> None:
        self._stop_event.set()


__all__ = ["PREVIEW_SWEEP_INTERVAL_SEC", "PreviewSweepThread", "check_credit_ledger"]
