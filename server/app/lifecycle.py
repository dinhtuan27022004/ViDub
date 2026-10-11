"""Việc chạy lúc API khởi động (lifespan), không dùng Celery beat.

Hiện có: xoá login_attempts cũ hơn 30 ngày. Phần billing đăng ký thêm việc chuyển đơn pending quá hạn sang
expired bằng `register_startup_task("expire_pending_orders", fn)` khi import module của nó, hoặc thêm vào
`STARTUP_TASKS` bên dưới. Mỗi việc chạy trong transaction riêng; lỗi chỉ ghi log để API vẫn khởi động
(health/live phải trả lời được kể cả khi PostgreSQL chết).
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from sqlalchemy.orm import Session

from app.auth.attempts import purge_old_login_attempts
from app.db.session import session_scope

logger = logging.getLogger(__name__)

StartupTask = Callable[[Session], object]

STARTUP_TASKS: dict[str, StartupTask] = {
    "purge_old_login_attempts": purge_old_login_attempts,
}


def register_startup_task(name: str, task: StartupTask) -> None:
    """Đăng ký một việc chạy lúc API khởi động (gọi lại cùng tên thì thay thế)."""
    STARTUP_TASKS[name] = task


def run_startup_tasks() -> dict[str, bool]:
    """Chạy mọi việc khởi động; trả {tên: thành công}."""
    results: dict[str, bool] = {}
    for name, task in list(STARTUP_TASKS.items()):
        try:
            with session_scope() as db:
                task(db)
        except Exception:
            logger.warning("Việc khởi động %s lỗi, bỏ qua", name, exc_info=True)
            results[name] = False
        else:
            results[name] = True
    return results
