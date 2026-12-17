"""Bảng login_attempts: ghi mọi lần đăng nhập (đúng hoặc sai) ở khu user hoặc admin để lưu vết.

Khoá tạm và giới hạn theo IP dùng bộ đếm Redis (app.auth.ratelimit.LoginThrottle); bảng này giữ lịch sử,
ghi cả email chưa có tài khoản, dòng cũ hơn 30 ngày bị xoá khi API khởi động.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.enums import LoginScope
from app.core.timeutil import utcnow
from app.db.models import LoginAttempt

RETENTION_DAYS = 30


def normalize_email(email: str) -> str:
    """Email lưu chữ thường, bỏ khoảng trắng hai đầu."""
    return email.strip().lower()


def record_login_attempt(
    db: Session, *, email: str, scope: LoginScope | str, ip: str, ok: bool
) -> LoginAttempt:
    """Thêm một dòng login_attempts trong transaction của người gọi (người gọi commit)."""
    attempt = LoginAttempt(
        email=normalize_email(email),
        scope=LoginScope(scope).value,
        ip=ip or "unknown",
        ok=ok,
        created_at=utcnow(),
    )
    db.add(attempt)
    return attempt


def purge_old_login_attempts(db: Session, *, days: int = RETENTION_DAYS) -> int:
    """Xoá dòng cũ hơn `days` ngày; trả số dòng đã xoá. Chạy lúc API khởi động."""
    cutoff = utcnow() - timedelta(days=days)
    result = db.execute(delete(LoginAttempt).where(LoginAttempt.created_at < cutoff))
    return int(getattr(result, "rowcount", 0) or 0)
