"""Router auth: Tài khoản người dùng.

Endpoint (Hợp đồng API, Auth và Tài khoản):
- POST /auth/login (công khai), POST /auth/logout (OptionalUser: 204 kể cả khi phiên hết hạn),
  GET /auth/me (CurrentUser), POST /auth/register (công khai),
  POST /auth/password-reset/request, POST /auth/password-reset/confirm (công khai).
- POST /auth/verify-email (công khai) và POST /auth/verify-email/resend (CurrentUser) thuộc F57 (Could),
  chưa làm.
Đăng nhập dùng app.auth.passwords, app.auth.sessions, app.auth.ratelimit.LoginThrottle, app.auth.attempts.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
import time
from datetime import timedelta

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.attempts import normalize_email, record_login_attempt
from app.auth.deps import CurrentUser, OptionalUser
from app.auth.passwords import (
    dummy_verify,
    hash_password,
    needs_rehash,
    validate_password,
    verify_password,
)
from app.auth.ratelimit import LoginThrottle, ensure_not_limited, password_reset_email, register_ip
from app.auth.sessions import clear_user_session, set_user_session
from app.core.enums import LoginScope, TokenPurpose, UserRole, UserStatus
from app.core.mail import send_mail
from app.core.request_context import client_ip
from app.core.timeutil import utcnow
from app.credits.service import CreditSummary, credit_summary, grant_signup
from app.db.models import AuthToken, User
from app.db.session import DbSession, lock_user, run_after_commit, unique_id
from app.errors import ApiError
from app.schemas.auth import (
    LoginRequest,
    LoginResponse,
    MeResponse,
    MessageResponse,
    PasswordResetConfirm,
    PasswordResetRequest,
    RegisterRequest,
    RegisterResponse,
    UserBrief,
)
from app.schemas.common import CreditsBrief, error_responses
from app.settings import get_settings

logger = logging.getLogger(__name__)

router = APIRouter(tags=["auth"])

RESET_REQUEST_MESSAGE = "Nếu email này có tài khoản, bạn sẽ nhận được thư trong vài phút."
RESET_MAIL_SUBJECT = "Đặt lại mật khẩu ViDub"

# Tách ra để test thay được (sai mật khẩu thì chờ LOGIN_FAIL_DELAY_SEC giây).
_sleep = time.sleep


def _find_user_by_email(db: Session, email: str) -> User | None:
    return db.scalars(select(User).where(func.lower(User.email) == email)).first()


def _credits_brief(summary: CreditSummary) -> CreditsBrief:
    return CreditsBrief(balance=summary.balance, held=summary.held, low_balance=summary.low_balance)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# ---- Đăng nhập, đăng xuất, tài khoản ----
@router.post(
    "/auth/login",
    response_model=LoginResponse,
    summary="Đăng nhập ứng dụng người dùng bằng email và mật khẩu, nhận cookie session",
    responses=error_responses(400, 401, 403, 429),
)
def login(body: LoginRequest, request: Request, response: Response, db: DbSession) -> LoginResponse:
    """Sai email hoặc mật khẩu: chờ 1 giây rồi 401 INVALID_CREDENTIALS cùng một câu. Sai 3 lần liên tiếp với
    cùng email thì tạm dừng 60 giây (429, kể cả mật khẩu đúng); thêm 20 lần sai trong 15 phút theo IP.
    Tài khoản bị khoá: 403 ACCOUNT_LOCKED; tài khoản admin: 403 FORBIDDEN (use_admin_login)."""
    settings = get_settings()
    email = normalize_email(body.email)
    ip = client_ip(request)
    throttle = LoginThrottle()
    throttle.check(LoginScope.USER, email, ip)

    user = _find_user_by_email(db, email)
    if len(body.password) > settings.PASSWORD_MAX_LENGTH:
        # Không mật khẩu nào dài hơn 128 ký tự được đặt: sai chắc chắn, vẫn băm giả để thời gian như nhau.
        dummy_verify(body.password[: settings.PASSWORD_MAX_LENGTH])
        ok = False
    else:
        ok = verify_password(user.password_hash if user is not None else None, body.password)
    if not ok or user is None:
        throttle.record_failure(LoginScope.USER, email, ip)
        record_login_attempt(db, email=email, scope=LoginScope.USER, ip=ip, ok=False)
        db.commit()
        _sleep(settings.LOGIN_FAIL_DELAY_SEC)
        raise ApiError("INVALID_CREDENTIALS")

    # Mật khẩu đúng: chuỗi sai liên tiếp của email về 0.
    throttle.record_success(LoginScope.USER, email)
    if user.status != UserStatus.ACTIVE:
        record_login_attempt(db, email=email, scope=LoginScope.USER, ip=ip, ok=False)
        db.commit()
        raise ApiError("ACCOUNT_LOCKED")
    if user.role != UserRole.USER:
        record_login_attempt(db, email=email, scope=LoginScope.USER, ip=ip, ok=False)
        db.commit()
        raise ApiError(
            "FORBIDDEN",
            message="Đây là tài khoản quản trị, hãy đăng nhập ở trang quản trị.",
            details={"reason": "use_admin_login"},
        )

    if user.password_hash and needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    user.last_active_at = utcnow()
    record_login_attempt(db, email=email, scope=LoginScope.USER, ip=ip, ok=True)
    summary = credit_summary(db, user)
    result = LoginResponse(user=UserBrief.model_validate(user), credits=_credits_brief(summary))
    db.commit()
    set_user_session(
        response,
        request,
        user_id=user.id,
        session_version=user.session_version,
        remember_me=body.remember_me,
    )
    return result


@router.post(
    "/auth/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Đăng xuất ứng dụng người dùng, xoá cookie session trên trình duyệt",
    responses=error_responses(403),
)
def logout(request: Request, user: OptionalUser) -> Response:
    """Luôn 204 và xoá cookie session, kể cả khi phiên đã hết hạn (không có bảng sessions)."""
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_user_session(response, request)
    return response


@router.get(
    "/auth/me",
    response_model=MeResponse,
    summary="Thông tin tài khoản đang đăng nhập và số dư credit",
    responses=error_responses(401),
)
def me(user: CurrentUser, db: DbSession) -> MeResponse:
    """Gọi bằng X-API-Key thì trả tài khoản hệ thống usr_00000001."""
    return MeResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=user.role,  # type: ignore[arg-type]
        status=user.status,  # type: ignore[arg-type]
        email_verified=user.email_verified_at is not None,
        credits=_credits_brief(credit_summary(db, user)),
        created_at=user.created_at,
    )


# ---- Đăng ký ----
@router.post(
    "/auth/register",
    status_code=status.HTTP_201_CREATED,
    response_model=RegisterResponse,
    summary="Tạo tài khoản user bằng email, tặng credit theo cài đặt rồi đăng nhập luôn",
    responses=error_responses(400, 409, 422, 429),
)
def register(body: RegisterRequest, request: Request, response: Response, db: DbSession) -> RegisterResponse:
    """Một transaction: tạo users (role user), CreditService.grant_signup (khoá signup:usr_...), rồi cấp
    cookie phiên như remember_me=false. Quá 5 lần mỗi giờ từ một IP: 429."""
    ensure_not_limited(register_ip(), client_ip(request))
    validate_password(body.password, body.email)
    if _find_user_by_email(db, body.email) is not None:
        raise ApiError("EMAIL_TAKEN")

    now = utcnow()
    user = User(
        id=unique_id(db, User),
        email=body.email,
        display_name=body.display_name,
        password_hash=hash_password(body.password),
        role=UserRole.USER.value,
        status=UserStatus.ACTIVE.value,
        balance=0,
        session_version=1,
        last_active_at=now,
        created_at=now,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        # Hai request đăng ký cùng email chạy song song: UNIQUE(email) chặn request sau.
        db.rollback()
        raise ApiError("EMAIL_TAKEN") from None
    grant_signup(db, user.id)
    summary = credit_summary(db, user)
    result = RegisterResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=UserRole.USER.value,
        status=UserStatus.ACTIVE.value,
        credits=_credits_brief(summary),
        created_at=user.created_at,
    )
    db.commit()
    set_user_session(
        response, request, user_id=user.id, session_version=user.session_version, remember_me=False
    )
    response.headers["Location"] = "/api/v1/auth/me"
    return result


# ---- Quên mật khẩu (F58) ----
@router.post(
    "/auth/password-reset/request",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=MessageResponse,
    summary="Gửi thư đặt lại mật khẩu",
    responses=error_responses(400, 429),
)
def password_reset_request(body: PasswordResetRequest, request: Request, db: DbSession) -> MessageResponse:
    """Luôn cùng một câu dù email có tài khoản hay không. Tài khoản user đang có: token mới (băm trong
    auth_tokens, 30 phút, một lần), token cũ hết hiệu lực, thư gửi qua SMTP (chưa cấu hình thì vào hộp thư cục
    bộ, ADR 1031). Admin và tài khoản hệ thống không nhận thư. Quá 3 lần mỗi giờ cho một email: 429."""
    ensure_not_limited(password_reset_email(), body.email)
    user = _find_user_by_email(db, body.email)
    if user is not None and user.role == UserRole.USER and user.password_hash:
        now = utcnow()
        db.execute(
            update(AuthToken)
            .where(
                AuthToken.user_id == user.id,
                AuthToken.purpose == TokenPurpose.RESET_PASSWORD.value,
                AuthToken.used_at.is_(None),
            )
            .values(used_at=now)
        )
        token = secrets.token_urlsafe(32)
        minutes = get_settings().PASSWORD_RESET_TOKEN_MINUTES
        db.add(
            AuthToken(
                user_id=user.id,
                purpose=TokenPurpose.RESET_PASSWORD.value,
                token_hash=_token_hash(token),
                expires_at=now + timedelta(minutes=minutes),
                created_at=now,
            )
        )
        base_url = get_settings().PUBLIC_BASE_URL or str(request.base_url)
        link = f"{base_url.rstrip('/')}/login?reset={token}"
        mail_body = (
            f"Chào {user.display_name},\n\n"
            "Bạn (hoặc ai đó) vừa yêu cầu đặt lại mật khẩu ViDub cho email này.\n"
            f"Mở liên kết sau để đặt mật khẩu mới (dùng được một lần trong {minutes} phút):\n\n"
            f"{link}\n\n"
            "Nếu bạn không yêu cầu, hãy bỏ qua thư này; mật khẩu hiện tại vẫn giữ nguyên.\n"
        )
        recipient = user.email
        run_after_commit(db, lambda: send_mail(recipient, RESET_MAIL_SUBJECT, mail_body))
        db.commit()
    return MessageResponse(message=RESET_REQUEST_MESSAGE)


@router.post(
    "/auth/password-reset/confirm",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Đặt mật khẩu mới bằng token trong thư",
    responses=error_responses(400, 410, 422),
)
def password_reset_confirm(body: PasswordResetConfirm, db: DbSession) -> Response:
    """Token sai, đã dùng hoặc hết hạn: 410 TOKEN_INVALID. Đặt xong thì tăng session_version (mọi phiên cũ
    bị thu hồi); không tự đăng nhập."""
    row = db.scalars(
        select(AuthToken)
        .where(
            AuthToken.token_hash == _token_hash(body.token),
            AuthToken.purpose == TokenPurpose.RESET_PASSWORD.value,
        )
        .with_for_update()
    ).first()
    now = utcnow()
    if row is None or row.used_at is not None or row.expires_at <= now:
        raise ApiError("TOKEN_INVALID")
    user = lock_user(db, row.user_id)
    if user is None or user.role != UserRole.USER:
        raise ApiError("TOKEN_INVALID")
    validate_password(body.new_password, user.email)
    user.password_hash = hash_password(body.new_password)
    user.session_version += 1
    db.execute(
        update(AuthToken)
        .where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == TokenPurpose.RESET_PASSWORD.value,
            AuthToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
