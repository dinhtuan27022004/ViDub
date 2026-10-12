"""Dependency quyền dùng chung cho mọi router.

- `current_user` (alias `CurrentUser`): router người dùng. Nhận cookie `session` hoặc header X-API-Key
  (tài khoản hệ thống usr_00000001). Chỉ có admin_session thì 401. Request ghi dùng cookie phải cùng origin.
- `require_admin` (alias `AdminUser`): router quản trị. Nhận cookie `admin_session` của tài khoản admin hoặc
  X-API-Key. Có phiên user mà không phải admin thì 403 FORBIDDEN; không có phiên thì 401 UNAUTHORIZED.
- `user_or_admin` (alias `UserOrAdmin`): endpoint chỉ đọc dùng chung cho cả hai khu (GET
  /system/capabilities): cookie `session`, X-API-Key, hoặc `admin_session` của tài khoản admin (ADR 0980).
- `optional_current_user`, `optional_admin`: chỉ cho POST /auth/logout và POST /admin/auth/logout (204 kể cả
  khi phiên đã hết hạn).
- `get_owned_job`, `get_owned_voice`, `get_writable_voice`, `get_owned_task`, `get_owned_order`: kiểm chủ
  tài nguyên trước mọi việc khác; của người khác (hoặc ID sai dạng) trả 404 với mã không tìm thấy tương ứng.

Mỗi request đọc lại users theo khoá chính: session_version lệch hoặc status locked thì 401. last_active_at
cập nhật tối đa 5 phút một lần bằng transaction riêng.
"""

from __future__ import annotations

import hmac
import logging
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Path, Request, Security
from fastapi.security import APIKeyCookie, APIKeyHeader
from sqlalchemy import or_, text, update
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from app.auth.origin import verify_same_origin
from app.auth.sessions import ADMIN_COOKIE, USER_COOKIE, SessionData, read_session
from app.core.enums import SessionKind, UserRole, UserStatus
from app.core.timeutil import utcnow
from app.db.models import Job, Order, Task, User, Voice
from app.db.session import DbSession, SessionLocal, get_for_update
from app.errors import ApiError
from app.ids import SYSTEM_USER_ID, IdPrefix, is_valid_id
from app.settings import get_settings

logger = logging.getLogger(__name__)

API_KEY_HEADER = "X-API-Key"

api_key_scheme = APIKeyHeader(
    name=API_KEY_HEADER,
    scheme_name="ApiKey",
    description="Khoá cho script (giá trị API_KEY), ứng với tài khoản hệ thống usr_00000001.",
    auto_error=False,
)
user_session_scheme = APIKeyCookie(
    name=USER_COOKIE,
    scheme_name="UserSession",
    description="Cookie phiên của ứng dụng người dùng (POST /api/v1/auth/login).",
    auto_error=False,
)
admin_session_scheme = APIKeyCookie(
    name=ADMIN_COOKIE,
    scheme_name="AdminSession",
    description="Cookie phiên của khu quản trị (POST /api/v1/admin/auth/login).",
    auto_error=False,
)

ApiKeyValue = Annotated[str | None, Security(api_key_scheme)]
UserSessionToken = Annotated[str | None, Security(user_session_scheme)]
AdminSessionToken = Annotated[str | None, Security(admin_session_scheme)]


# ---- Trợ giúp ----
def api_key_matches(provided: str) -> bool:
    """So X-API-Key với API_KEY bằng so sánh hằng thời gian; API_KEY chưa đặt thì luôn sai."""
    expected = get_settings().api_key()
    if not expected:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def _system_user(db: Session) -> User:
    user = db.get(User, SYSTEM_USER_ID)
    if user is None or user.status != UserStatus.ACTIVE:
        logger.error("Tài khoản hệ thống %s không có hoặc bị khoá", SYSTEM_USER_ID)
        raise ApiError("UNAUTHORIZED")
    return user


def _user_for_session(db: Session, data: SessionData | None) -> User | None:
    """User của phiên nếu còn hiệu lực (tồn tại, active, session_version khớp)."""
    if data is None:
        return None
    user = db.get(User, data.user_id)
    if user is None or user.status != UserStatus.ACTIVE or user.session_version != data.session_version:
        return None
    return user


def touch_last_active(user: User) -> None:
    """Cập nhật users.last_active_at tối đa LAST_ACTIVE_UPDATE_SEC giây (5 phút) một lần.

    Chạy bằng transaction riêng, chờ khoá dòng users tối đa 200 ms; lỗi chỉ ghi log, không làm hỏng request.
    Giá trị mới gán vào đối tượng của request mà không đánh dấu thay đổi (không bị ghi lại khi commit).
    """
    if user.id == SYSTEM_USER_ID:
        return
    interval = timedelta(seconds=get_settings().LAST_ACTIVE_UPDATE_SEC)
    now = utcnow()
    if user.last_active_at is not None and now - user.last_active_at < interval:
        return
    try:
        with SessionLocal() as db:
            db.execute(text("SET LOCAL lock_timeout = '200ms'"))
            db.execute(
                update(User)
                .where(
                    User.id == user.id,
                    or_(User.last_active_at.is_(None), User.last_active_at < now - interval),
                )
                .values(last_active_at=now)
            )
            db.commit()
    except Exception:
        logger.debug("Bỏ qua cập nhật last_active_at cho %s", user.id, exc_info=True)
        return
    set_committed_value(user, "last_active_at", now)


def _remember(request: Request, user: User, method: str) -> None:
    request.state.user_id = user.id
    request.state.auth_method = method


# ---- Router người dùng ----
def current_user(
    request: Request,
    db: DbSession,
    api_key: ApiKeyValue = None,
    session_token: UserSessionToken = None,
) -> User:
    """Tài khoản của router người dùng: cookie session hoặc X-API-Key; thiếu hoặc sai thì 401."""
    if api_key is not None:
        if not api_key_matches(api_key):
            raise ApiError("UNAUTHORIZED")
        user = _system_user(db)
        _remember(request, user, "api_key")
        return user
    session_user = _user_for_session(db, read_session(session_token, SessionKind.USER))
    if session_user is None:
        raise ApiError("UNAUTHORIZED")
    verify_same_origin(request, request.method)
    touch_last_active(session_user)
    _remember(request, session_user, "session")
    return session_user


def optional_current_user(
    request: Request,
    db: DbSession,
    session_token: UserSessionToken = None,
) -> User | None:
    """POST /auth/logout: phiên hợp lệ thì trả user, hết hạn hoặc thiếu thì None (không 401)."""
    if session_token:
        verify_same_origin(request, request.method)
    user = _user_for_session(db, read_session(session_token, SessionKind.USER))
    if user is not None:
        _remember(request, user, "session")
    return user


# ---- Router quản trị ----
def require_admin(
    request: Request,
    db: DbSession,
    api_key: ApiKeyValue = None,
    admin_token: AdminSessionToken = None,
    session_token: UserSessionToken = None,
) -> User:
    """Tài khoản của router quản trị: admin_session của admin hoặc X-API-Key.

    Có phiên (user hoặc admin_session của tài khoản không phải admin) mà không đủ quyền thì 403 FORBIDDEN;
    không có phiên hợp lệ thì 401 UNAUTHORIZED.
    """
    if api_key is not None:
        if not api_key_matches(api_key):
            raise ApiError("UNAUTHORIZED")
        user = _system_user(db)
        _remember(request, user, "api_key")
        return user
    admin = _user_for_session(db, read_session(admin_token, SessionKind.ADMIN))
    if admin is not None:
        if admin.role != UserRole.ADMIN:
            raise ApiError("FORBIDDEN", details={"reason": "admin_required"})
        verify_same_origin(request, request.method)
        touch_last_active(admin)
        _remember(request, admin, "admin_session")
        return admin
    if _user_for_session(db, read_session(session_token, SessionKind.USER)) is not None:
        raise ApiError("FORBIDDEN", details={"reason": "admin_required"})
    raise ApiError("UNAUTHORIZED")


def optional_admin(
    request: Request,
    db: DbSession,
    admin_token: AdminSessionToken = None,
) -> User | None:
    """POST /admin/auth/logout: phiên quản trị hợp lệ thì trả user, không thì None (không 401)."""
    if admin_token:
        verify_same_origin(request, request.method)
    user = _user_for_session(db, read_session(admin_token, SessionKind.ADMIN))
    if user is not None and user.role == UserRole.ADMIN:
        _remember(request, user, "admin_session")
        return user
    return None


def user_or_admin(
    request: Request,
    db: DbSession,
    api_key: ApiKeyValue = None,
    session_token: UserSessionToken = None,
    admin_token: AdminSessionToken = None,
) -> User:
    """Endpoint chỉ đọc mà trang quản trị cũng cần (GET /system/capabilities cho trang Hệ thống, ADR 0980):
    nhận như `current_user`, thêm admin_session của tài khoản admin. Không có phiên hợp lệ nào thì 401."""
    if api_key is not None or session_token is not None:
        try:
            return current_user(request, db, api_key, session_token)
        except ApiError as exc:
            # Cookie session cũ đã hết hạn nhưng còn admin_session hợp lệ thì vẫn cho đọc.
            if exc.code != "UNAUTHORIZED" or api_key is not None or admin_token is None:
                raise
    admin = _user_for_session(db, read_session(admin_token, SessionKind.ADMIN))
    if admin is None or admin.role != UserRole.ADMIN:
        raise ApiError("UNAUTHORIZED")
    verify_same_origin(request, request.method)
    touch_last_active(admin)
    _remember(request, admin, "admin_session")
    return admin


CurrentUser = Annotated[User, Depends(current_user)]
UserOrAdmin = Annotated[User, Depends(user_or_admin)]
AdminUser = Annotated[User, Depends(require_admin)]
OptionalUser = Annotated[User | None, Depends(optional_current_user)]
OptionalAdmin = Annotated[User | None, Depends(optional_admin)]


# ---- Kiểm chủ tài nguyên ----
def load_owned_job(db: Session, user: User, job_id: str, *, for_update: bool = False) -> Job:
    """Job của người gọi; không có, của người khác hoặc sai dạng thì 404 JOB_NOT_FOUND."""
    if not is_valid_id(job_id, IdPrefix.JOB):
        raise ApiError("JOB_NOT_FOUND")
    job = get_for_update(db, Job, job_id) if for_update else db.get(Job, job_id)
    if job is None or job.owner_id != user.id:
        raise ApiError("JOB_NOT_FOUND")
    return job


def load_voice(db: Session, user: User, voice_id: str, *, for_write: bool = False) -> Voice:
    """Giọng có sẵn (owner NULL) ai cũng đọc được, ghi thì 403 FORBIDDEN; giọng của người khác 404."""
    if not is_valid_id(voice_id, IdPrefix.VOICE):
        raise ApiError("VOICE_NOT_FOUND")
    voice = get_for_update(db, Voice, voice_id) if for_write else db.get(Voice, voice_id)
    if voice is None:
        raise ApiError("VOICE_NOT_FOUND")
    if voice.owner_id is None:
        if for_write:
            raise ApiError("FORBIDDEN", details={"reason": "builtin_voice"})
        return voice
    if voice.owner_id != user.id:
        raise ApiError("VOICE_NOT_FOUND")
    return voice


def load_owned_task(db: Session, user: User, task_id: str) -> Task:
    if not is_valid_id(task_id, IdPrefix.TASK):
        raise ApiError("TASK_NOT_FOUND")
    task = db.get(Task, task_id)
    if task is None or task.owner_id != user.id:
        raise ApiError("TASK_NOT_FOUND")
    return task


def load_owned_order(db: Session, user: User, order_id: str, *, for_update: bool = False) -> Order:
    if not is_valid_id(order_id, IdPrefix.ORDER):
        raise ApiError("ORDER_NOT_FOUND")
    order = get_for_update(db, Order, order_id) if for_update else db.get(Order, order_id)
    if order is None or order.user_id != user.id:
        raise ApiError("ORDER_NOT_FOUND")
    return order


def get_owned_job(
    job_id: Annotated[str, Path(description="ID job, ví dụ job_7k2m9qxa")],
    user: CurrentUser,
    db: DbSession,
) -> Job:
    return load_owned_job(db, user, job_id)


def get_owned_voice(
    voice_id: Annotated[str, Path(description="ID giọng, ví dụ voice_3h8d1x7k")],
    user: CurrentUser,
    db: DbSession,
) -> Voice:
    return load_voice(db, user, voice_id)


def get_writable_voice(
    voice_id: Annotated[str, Path(description="ID giọng, ví dụ voice_3h8d1x7k")],
    user: CurrentUser,
    db: DbSession,
) -> Voice:
    return load_voice(db, user, voice_id, for_write=True)


def get_owned_task(
    task_id: Annotated[str, Path(description="ID task, ví dụ task_k2p9x4mz")],
    user: CurrentUser,
    db: DbSession,
) -> Task:
    return load_owned_task(db, user, task_id)


def get_owned_order(
    order_id: Annotated[str, Path(description="ID đơn, ví dụ ord_3x7m2k9q")],
    user: CurrentUser,
    db: DbSession,
) -> Order:
    return load_owned_order(db, user, order_id)


OwnedJob = Annotated[Job, Depends(get_owned_job)]
OwnedVoice = Annotated[Voice, Depends(get_owned_voice)]
WritableVoice = Annotated[Voice, Depends(get_writable_voice)]
OwnedTask = Annotated[Task, Depends(get_owned_task)]
OwnedOrder = Annotated[Order, Depends(get_owned_order)]

# Các hàm mà test_routes_have_auth coi là "có kiểm quyền".
USER_AUTH_DEPENDENCIES = (current_user, user_or_admin)
ADMIN_AUTH_DEPENDENCIES = (require_admin,)
LOGOUT_AUTH_DEPENDENCIES = (optional_current_user, optional_admin)
