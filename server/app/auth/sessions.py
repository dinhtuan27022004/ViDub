"""Cookie phiên ký bằng SECRET_KEY (itsdangerous), không có bảng sessions.

- `session`: ứng dụng người dùng, Path=/, HttpOnly, SameSite=Lax. remember_me thì Max-Age 7 ngày, không thì
  cookie phiên (hết khi đóng trình duyệt); phía server luôn từ chối chữ ký cũ hơn SESSION_MAX_AGE_DAYS.
- `admin_session`: khu quản trị, Path=/api/v1, HttpOnly, SameSite=Strict, Max-Age 8 giờ (cả phía server).
- Nội dung: {"uid": user_id, "kind": "user"|"admin", "sv": session_version}; mỗi loại một salt nên cookie
  user không dùng làm cookie admin được. Mỗi request đọc lại users theo khoá chính: session_version lệch
  (đổi mật khẩu, khoá tài khoản) hoặc status locked thì 401.
- Cờ Secure: COOKIE_SECURE=true/false, hoặc tự động theo scheme của request (sau Nginx dùng
  uvicorn --proxy-headers để scheme là https).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from itsdangerous import BadSignature, SignatureExpired, TimestampSigner, URLSafeTimedSerializer
from starlette.requests import HTTPConnection
from starlette.responses import Response

from app.core.enums import SessionKind
from app.core.timeutil import utcnow
from app.ids import IdPrefix, is_valid_id
from app.settings import get_settings

USER_COOKIE = "session"
ADMIN_COOKIE = "admin_session"
USER_COOKIE_PATH = "/"
ADMIN_COOKIE_PATH = "/api/v1"

_SALTS: dict[SessionKind, str] = {
    SessionKind.USER: "vidub.session.user",
    SessionKind.ADMIN: "vidub.session.admin",
}


class _ClockSigner(TimestampSigner):
    """Dấu thời gian lấy từ app.core.timeutil để test dùng được đồng hồ giả."""

    def get_timestamp(self) -> int:
        return int(utcnow().timestamp())


def _serializer(kind: SessionKind) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().secret_key(), salt=_SALTS[kind], signer=_ClockSigner)


@dataclass(frozen=True, slots=True)
class SessionData:
    user_id: str
    kind: SessionKind
    session_version: int
    issued_at: datetime

    @property
    def expires_at(self) -> datetime:
        return self.issued_at + max_age(self.kind)


def max_age(kind: SessionKind) -> timedelta:
    settings = get_settings()
    if kind == SessionKind.ADMIN:
        return timedelta(hours=settings.ADMIN_SESSION_HOURS)
    return timedelta(days=settings.SESSION_MAX_AGE_DAYS)


def sign_session(user_id: str, kind: SessionKind, session_version: int) -> str:
    """Giá trị cookie đã ký cho một tài khoản."""
    payload = {"uid": user_id, "kind": kind.value, "sv": session_version}
    token = _serializer(kind).dumps(payload)
    return token if isinstance(token, str) else token.decode()


def read_session(token: str | None, kind: SessionKind) -> SessionData | None:
    """Đọc và kiểm chữ ký, hạn, loại phiên; sai thì None (dependency trả 401)."""
    if not token:
        return None
    try:
        payload: Any
        payload, issued = _serializer(kind).loads(
            token, max_age=int(max_age(kind).total_seconds()), return_timestamp=True
        )
    except (SignatureExpired, BadSignature):
        return None
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    user_id = payload.get("uid")
    session_version = payload.get("sv")
    if (
        payload.get("kind") != kind.value
        or not is_valid_id(user_id, IdPrefix.USER)
        or not isinstance(session_version, int)
        or isinstance(session_version, bool)
    ):
        return None
    issued_at = issued if issued.tzinfo is not None else issued.replace(tzinfo=UTC)
    return SessionData(user_id=str(user_id), kind=kind, session_version=session_version, issued_at=issued_at)


def cookie_secure(connection: HTTPConnection) -> bool:
    configured = get_settings().COOKIE_SECURE
    if configured is not None:
        return configured
    return connection.url.scheme == "https"


def set_user_session(
    response: Response,
    connection: HTTPConnection,
    *,
    user_id: str,
    session_version: int,
    remember_me: bool,
) -> SessionData:
    """Đặt cookie session sau khi đăng nhập hoặc đăng ký (đăng ký: remember_me=False)."""
    token = sign_session(user_id, SessionKind.USER, session_version)
    settings = get_settings()
    response.set_cookie(
        USER_COOKIE,
        token,
        max_age=settings.SESSION_REMEMBER_DAYS * 24 * 3600 if remember_me else None,
        path=USER_COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=cookie_secure(connection),
    )
    return SessionData(user_id, SessionKind.USER, session_version, utcnow().replace(microsecond=0))


def set_admin_session(
    response: Response,
    connection: HTTPConnection,
    *,
    user_id: str,
    session_version: int,
) -> SessionData:
    """Đặt cookie admin_session 8 giờ, SameSite=Strict; trả SessionData (expires_at cho response)."""
    token = sign_session(user_id, SessionKind.ADMIN, session_version)
    response.set_cookie(
        ADMIN_COOKIE,
        token,
        max_age=int(max_age(SessionKind.ADMIN).total_seconds()),
        path=ADMIN_COOKIE_PATH,
        httponly=True,
        samesite="strict",
        secure=cookie_secure(connection),
    )
    return SessionData(user_id, SessionKind.ADMIN, session_version, utcnow().replace(microsecond=0))


def clear_user_session(response: Response, connection: HTTPConnection) -> None:
    """Set-Cookie: session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0."""
    response.set_cookie(
        USER_COOKIE,
        "",
        max_age=0,
        path=USER_COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=cookie_secure(connection),
    )


def clear_admin_session(response: Response, connection: HTTPConnection) -> None:
    response.set_cookie(
        ADMIN_COOKIE,
        "",
        max_age=0,
        path=ADMIN_COOKIE_PATH,
        httponly=True,
        samesite="strict",
        secure=cookie_secure(connection),
    )
