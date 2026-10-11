"""Phần dùng chung của các script tài khoản: đọc mật khẩu, kiểm email, in hướng dẫn TOTP, mã thoát."""

from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Callable

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import totp
from app.db.models import User
from app.errors import ApiError
from app.ids import SYSTEM_USER_EMAIL, SYSTEM_USER_ID


class ScriptError(Exception):
    """Lỗi có thông điệp tiếng Việt cho người chạy script (mã thoát 1)."""


def normalize_email(raw: str) -> str:
    """Email chữ thường, đúng định dạng; tài khoản hệ thống không dùng được qua script."""
    email = raw.strip().lower()
    try:
        validate_email(email, check_deliverability=False)
    except EmailNotValidError as exc:
        raise ScriptError(f"Email không hợp lệ: {raw!r} ({exc})") from None
    if email == SYSTEM_USER_EMAIL:
        raise ScriptError("Không thao tác trên tài khoản hệ thống bằng script này.")
    return email


def add_password_arguments(parser: argparse.ArgumentParser) -> None:
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--password", help="Mật khẩu (lộ trong lịch sử shell; nên dùng --password-stdin)")
    group.add_argument(
        "--password-stdin", action="store_true", help="Đọc mật khẩu từ dòng đầu tiên của stdin"
    )


def read_password(args: argparse.Namespace) -> str:
    """Mật khẩu từ --password, --password-stdin, hoặc hỏi hai lần trên terminal."""
    if args.password is not None:
        return str(args.password)
    if args.password_stdin:
        line = sys.stdin.readline()
        if not line:
            raise ScriptError("Không đọc được mật khẩu từ stdin.")
        return line.rstrip("\r\n")
    if not sys.stdin.isatty():
        raise ScriptError("Cần --password hoặc --password-stdin khi không chạy trên terminal.")
    first = getpass.getpass("Mật khẩu: ")
    second = getpass.getpass("Nhập lại mật khẩu: ")
    if first != second:
        raise ScriptError("Hai lần nhập mật khẩu không khớp.")
    return first


def find_user(db: Session, email: str) -> User | None:
    return db.scalars(select(User).where(func.lower(User.email) == email.lower())).first()


def require_user(db: Session, email: str) -> User:
    user = find_user(db, email)
    if user is None:
        raise ScriptError(f"Không có tài khoản với email {email}.")
    if user.id == SYSTEM_USER_ID:
        raise ScriptError("Không thao tác trên tài khoản hệ thống bằng script này.")
    return user


def print_totp_setup(email: str, secret: str, *, show_qr: bool = True) -> None:
    """In hướng dẫn cài ứng dụng xác thực: mã QR, đường dẫn otpauth và secret."""
    uri = totp.provisioning_uri(secret, email)
    print("Cài ứng dụng xác thực (Google Authenticator, Microsoft Authenticator...) bằng mã QR dưới đây:")
    if show_qr:
        print(totp.qr_ascii(uri))
    print(f"Đường dẫn: {uri}")
    print(f"Hoặc nhập tay secret: {secret}")


def run(main: Callable[[list[str] | None], int], argv: list[str] | None = None) -> int:
    """Chạy hàm main của script, đổi lỗi thành thông điệp và mã thoát 1."""
    try:
        return main(argv)
    except ScriptError as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
        return 1
    except ApiError as exc:
        print(f"Lỗi: {exc.message} ({exc.code})", file=sys.stderr)
        return 1
