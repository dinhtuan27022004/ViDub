"""Router admin.auth: đăng nhập khu quản trị.

Endpoint: POST /admin/auth/login (công khai), POST /admin/auth/logout (OptionalAdmin: 204 kể cả khi phiên đã
hết hạn), GET /admin/auth/me (AdminUser).
Dùng app.auth.passwords, app.auth.totp (verify_code_once), app.auth.sessions (set_admin_session,
clear_admin_session, read_session), app.auth.ratelimit.LoginThrottle (scope admin), app.auth.attempts.
"""

from __future__ import annotations

import logging
import time
from datetime import timedelta

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.admin.audit import audit
from app.auth import totp
from app.auth.attempts import normalize_email, record_login_attempt
from app.auth.deps import AdminUser, OptionalAdmin
from app.auth.passwords import dummy_verify, hash_password, needs_rehash, verify_password
from app.auth.ratelimit import LoginThrottle
from app.auth.sessions import ADMIN_COOKIE, clear_admin_session, read_session, set_admin_session
from app.core.enums import AuditAction, LoginScope, SessionKind, UserRole, UserStatus
from app.core.request_context import client_ip
from app.core.timeutil import utcnow
from app.db.models import User
from app.db.session import DbSession
from app.errors import ApiError
from app.ids import SYSTEM_USER_ID
from app.schemas.admin import (
    AdminLoginRequest,
    AdminLoginResponse,
    AdminLoginUser,
    AdminMeResponse,
    AdminMeUser,
)
from app.schemas.common import error_responses
from app.settings import get_settings

logger = logging.getLogger(__name__)

router = APIRouter(tags=["admin"])

NOT_ADMIN_MESSAGE = "Email này là tài khoản người dùng, chưa có quyền vào khu quản trị."

# Tách ra để test thay được (sai mật khẩu thì chờ LOGIN_FAIL_DELAY_SEC giây).
_sleep = time.sleep


def _find_user_by_email(db: Session, email: str) -> User | None:
    return db.scalars(select(User).where(func.lower(User.email) == email)).first()


@router.post(
    "/admin/auth/login",
    response_model=AdminLoginResponse,
    summary="Đăng nhập khu quản trị bằng email, mật khẩu và mã xác thực 6 số, cấp cookie admin_session riêng",
    responses=error_responses(400, 401, 403, 429),
)
def admin_login(
    body: AdminLoginRequest, request: Request, response: Response, db: DbSession
) -> AdminLoginResponse:
    """Thứ tự kiểm: mật khẩu, rồi vai trò, rồi mã.

    - Sai email hoặc mật khẩu: chờ 1 giây rồi 401 INVALID_CREDENTIALS (“Email hoặc mật khẩu chưa đúng”).
    - Mật khẩu đúng nhưng là tài khoản user: 403 FORBIDDEN, details.reason not_admin, message “Email này
      là tài khoản người dùng, chưa có quyền vào khu quản trị.” (chỉ khi mật khẩu đúng nên không lộ email).
    - Tài khoản bị khoá: 403 ACCOUNT_LOCKED. Admin chưa có totp_secret_enc: 401 TOTP_REQUIRED.
    - Mã sai hoặc quá chu kỳ 30 giây (hoặc đã dùng): 401 TOTP_INVALID.
    - Sai 3 lần liên tiếp (mật khẩu hoặc mã) cùng email ở scope admin: 429 RATE_LIMITED retry_after 60, header
      Retry-After; hoặc 20 lần sai trong 15 phút theo IP.
    Thành công: Set-Cookie admin_session (Path=/api/v1, HttpOnly, SameSite=Strict, Max-Age 8 giờ), không cấp
    cookie session của ứng dụng người dùng; ghi login_attempts và admin_audit_log action admin.login (chỉ lần
    thành công). expires_at = lúc cookie hết hạn.
    """
    settings = get_settings()
    email = normalize_email(body.email)
    ip = client_ip(request)
    throttle = LoginThrottle()
    throttle.check(LoginScope.ADMIN, email, ip)

    user = _find_user_by_email(db, email)
    if user is not None and user.id == SYSTEM_USER_ID:
        user = None  # tài khoản hệ thống không đăng nhập bằng mật khẩu
    if len(body.password) > settings.PASSWORD_MAX_LENGTH:
        dummy_verify(body.password[: settings.PASSWORD_MAX_LENGTH])
        ok = False
    else:
        ok = verify_password(user.password_hash if user is not None else None, body.password)
    if not ok or user is None:
        throttle.record_failure(LoginScope.ADMIN, email, ip)
        record_login_attempt(db, email=email, scope=LoginScope.ADMIN, ip=ip, ok=False)
        db.commit()
        _sleep(settings.LOGIN_FAIL_DELAY_SEC)
        raise ApiError("INVALID_CREDENTIALS")

    # Mật khẩu đúng: kiểm vai trò, trạng thái, rồi mã (chuỗi sai liên tiếp chỉ về 0 khi đăng nhập trọn vẹn).
    if user.role != UserRole.ADMIN:
        record_login_attempt(db, email=email, scope=LoginScope.ADMIN, ip=ip, ok=False)
        db.commit()
        raise ApiError("FORBIDDEN", message=NOT_ADMIN_MESSAGE, details={"reason": "not_admin"})
    if user.status != UserStatus.ACTIVE:
        record_login_attempt(db, email=email, scope=LoginScope.ADMIN, ip=ip, ok=False)
        db.commit()
        raise ApiError("ACCOUNT_LOCKED")
    if not user.totp_secret_enc:
        record_login_attempt(db, email=email, scope=LoginScope.ADMIN, ip=ip, ok=False)
        db.commit()
        raise ApiError("TOTP_REQUIRED")
    try:
        secret = totp.decrypt_secret(user.totp_secret_enc)
    except ValueError:
        logger.error("Không giải mã được totp_secret_enc của %s; cần đặt lại TOTP bằng script", user.id)
        record_login_attempt(db, email=email, scope=LoginScope.ADMIN, ip=ip, ok=False)
        db.commit()
        raise ApiError("TOTP_REQUIRED") from None
    if not totp.verify_code_once(user.id, secret, body.otp_code):
        throttle.record_failure(LoginScope.ADMIN, email, ip)
        record_login_attempt(db, email=email, scope=LoginScope.ADMIN, ip=ip, ok=False)
        db.commit()
        raise ApiError("TOTP_INVALID")

    throttle.record_success(LoginScope.ADMIN, email)
    if user.password_hash and needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    user.last_active_at = utcnow()
    record_login_attempt(db, email=email, scope=LoginScope.ADMIN, ip=ip, ok=True)
    audit(db, user, AuditAction.ADMIN_LOGIN, user, None, None, None, ip=ip)
    login_user = AdminLoginUser(id=user.id, email=user.email, display_name=user.display_name)
    session_version = user.session_version
    db.commit()
    session = set_admin_session(response, request, user_id=login_user.id, session_version=session_version)
    return AdminLoginResponse(user=login_user, expires_at=session.expires_at)


@router.post(
    "/admin/auth/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Xoá cookie admin_session",
    responses=error_responses(403),
)
def admin_logout(request: Request, admin: OptionalAdmin) -> Response:
    """Luôn 204 và xoá cookie admin_session (clear_admin_session), kể cả khi phiên đã hết hạn. Chỉ xoá
    cookie; muốn thu hồi mọi phiên thì đổi mật khẩu."""
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_admin_session(response, request)
    return response


@router.get(
    "/admin/auth/me",
    response_model=AdminMeResponse,
    summary="Kiểm phiên quản trị khi mở /admin",
    responses=error_responses(401, 403),
)
def admin_me(request: Request, admin: AdminUser) -> AdminMeResponse:
    """Frontend khu quản trị gọi khi khởi động; 401 (không có admin_session hoặc hết hạn) thì chuyển sang
    /admin/login; 403 FORBIDDEN khi có phiên user nhưng không phải admin. expires_at đọc từ cookie
    admin_session (SessionData.expires_at); gọi bằng X-API-Key thì là now + ADMIN_SESSION_HOURS."""
    expires_at = utcnow().replace(microsecond=0) + timedelta(hours=get_settings().ADMIN_SESSION_HOURS)
    if getattr(request.state, "auth_method", None) == "admin_session":
        session = read_session(request.cookies.get(ADMIN_COOKIE), SessionKind.ADMIN)
        if session is not None:
            expires_at = session.expires_at
    return AdminMeResponse(
        user=AdminMeUser(id=admin.id, display_name=admin.display_name), expires_at=expires_at
    )
