"""Nhật ký thao tác quản trị (bảng admin_audit_log, chỉ thêm dòng; không có trang xem trên web).

Mọi endpoint quản trị làm đổi dữ liệu gọi `audit(...)` trong cùng transaction với thay đổi (người gọi commit),
nên thay đổi và nhật ký cùng thành công hoặc cùng bị bỏ. Hành động (AuditAction): credit.adjust,
order.refund, user.lock, user.unlock, pricing.update, pack.create, pack.update, system.cleanup, admin.login,
mos.response_delete.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from enum import Enum
from typing import Any

from sqlalchemy.orm import Session

from app.core.enums import AuditAction
from app.core.timeutil import iso_utc, utcnow
from app.db.models import AdminAuditLog, User
from app.db.session import unique_id


def _jsonable(value: Any) -> Any:
    """Đổi giá trị sang kiểu JSON: datetime thành ISO UTC, date thành YYYY-MM-DD, Enum thành giá trị."""
    if isinstance(value, datetime):
        return iso_utc(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_jsonable(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _snapshot(value: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if value is None:
        return None
    return {str(key): _jsonable(item) for key, item in value.items()}


def audit(
    db: Session,
    actor: User,
    action: AuditAction | str,
    target_user: User | str | None,
    before: Mapping[str, Any] | None,
    after: Mapping[str, Any] | None,
    reason: str | None,
    *,
    target: str | None = None,
    ledger_id: str | None = None,
    ip: str | None = None,
) -> AdminAuditLog:
    """Thêm một dòng admin_audit_log và flush (chưa commit).

    - actor: quản trị viên thực hiện (hoặc tài khoản hệ thống khi gọi bằng X-API-Key) -> actor_id.
    - action: giá trị AuditAction; chuỗi lạ là lỗi lập trình (ValueError).
    - target_user: tài khoản bị tác động (User hoặc id usr_), None khi không có (pack.*, pricing.update).
    - before/after: ảnh chụp các trường bị đổi, đã đổi sang kiểu JSON (datetime thành chuỗi ISO UTC); lưu
      JSONB, None khi không áp dụng (admin.login).
    - reason: lý do người quản trị nhập (credit.adjust, user.lock, user.unlock), None nếu không có.
    - target: đối tượng không phải tài khoản (pack_id, order_id, response_code...).
    - ledger_id: dòng sổ tạo ra cùng thao tác (credit.adjust, order.refund).
    - ip: IP của request (app.core.request_context.client_ip).
    id sinh bằng unique_id(db, AdminAuditLog) (tiền tố aud_). Trả dòng vừa thêm.
    """
    action_value = action.value if isinstance(action, AuditAction) else str(action)
    try:
        AuditAction(action_value)
    except ValueError:
        raise ValueError(f"Hành động audit lạ: {action_value!r}") from None
    target_user_id = target_user.id if isinstance(target_user, User) else target_user
    row = AdminAuditLog(
        id=unique_id(db, AdminAuditLog),
        actor_id=actor.id,
        action=action_value,
        target_user_id=target_user_id,
        target=target,
        before=_snapshot(before),
        after=_snapshot(after),
        reason=reason,
        ledger_id=ledger_id,
        ip=ip,
        created_at=utcnow(),
    )
    db.add(row)
    db.flush()
    return row


__all__ = ["audit"]
