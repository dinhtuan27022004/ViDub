"""Mật khẩu: argon2id (khoảng 100–200 ms mỗi lần trên máy demo), 8–128 ký tự, khác email.

Không bao giờ ghi mật khẩu vào log. Tài khoản không có mật khẩu (tài khoản hệ thống) hoặc email chưa có
tài khoản vẫn chạy một lần verify giả để thời gian trả lời giống nhau.
"""

from __future__ import annotations

import contextlib
from functools import lru_cache

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.errors import ApiError
from app.settings import get_settings


@lru_cache(maxsize=4)
def _hasher_for(time_cost: int, memory_kib: int, parallelism: int) -> PasswordHasher:
    return PasswordHasher(
        time_cost=time_cost,
        memory_cost=memory_kib,
        parallelism=parallelism,
        hash_len=32,
        salt_len=16,
        type=Type.ID,
    )


def _hasher() -> PasswordHasher:
    settings = get_settings()
    return _hasher_for(
        settings.PASSWORD_HASH_TIME_COST,
        settings.PASSWORD_HASH_MEMORY_KIB,
        settings.PASSWORD_HASH_PARALLELISM,
    )


@lru_cache(maxsize=4)
def _dummy_hash(time_cost: int, memory_kib: int, parallelism: int) -> str:
    return _hasher_for(time_cost, memory_kib, parallelism).hash("vidub-mat-khau-gia-de-can-thoi-gian")


def hash_password(password: str) -> str:
    """Chuỗi băm argon2id ($argon2id$v=19$...)."""
    return _hasher().hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    """So mật khẩu với chuỗi băm; password_hash None (không có mật khẩu) luôn sai sau một lần băm giả."""
    if not password_hash:
        dummy_verify(password)
        return False
    try:
        return _hasher().verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def dummy_verify(password: str = "") -> None:
    """Băm giả để email không tồn tại tốn cùng thời gian với email có thật."""
    settings = get_settings()
    params = (
        settings.PASSWORD_HASH_TIME_COST,
        settings.PASSWORD_HASH_MEMORY_KIB,
        settings.PASSWORD_HASH_PARALLELISM,
    )
    with contextlib.suppress(VerifyMismatchError, VerificationError, InvalidHashError):
        _hasher_for(*params).verify(_dummy_hash(*params), password or "x")


def needs_rehash(password_hash: str) -> bool:
    """True khi chuỗi băm dùng tham số cũ (đăng nhập đúng thì băm lại)."""
    try:
        return _hasher().check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def validate_password(password: str, email: str | None = None) -> None:
    """Ném 422 WEAK_PASSWORD khi dưới 8 hoặc trên 128 ký tự, hoặc trùng email (không phân biệt hoa thường)."""
    settings = get_settings()
    details = {"min_length": settings.PASSWORD_MIN_LENGTH, "max_length": settings.PASSWORD_MAX_LENGTH}
    if len(password) < settings.PASSWORD_MIN_LENGTH:
        raise ApiError("WEAK_PASSWORD", details={**details, "reason": "too_short"})
    if len(password) > settings.PASSWORD_MAX_LENGTH:
        raise ApiError("WEAK_PASSWORD", details={**details, "reason": "too_long"})
    if email is not None and password.strip().lower() == email.strip().lower():
        raise ApiError("WEAK_PASSWORD", details={**details, "reason": "same_as_email"})
