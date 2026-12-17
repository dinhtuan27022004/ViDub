"""Tạo tài khoản: python -m app.users.create --email <email> --role admin|user [--display-name ...]
[--password ... | --password-stdin] [--no-qr]

Đây là cách duy nhất tạo tài khoản quản trị. Tài khoản admin được sinh secret TOTP (mã 6 số bắt buộc khi
đăng nhập khu quản trị), lưu mã hoá ở users.totp_secret_enc và in mã QR để cài ứng dụng xác thực.
Script không cộng credit tặng (credit đi qua CreditService khi đăng ký trên web).
"""

from __future__ import annotations

import argparse

from app.auth import totp
from app.auth.passwords import hash_password, validate_password
from app.core.enums import UserRole, UserStatus
from app.core.timeutil import utcnow
from app.db.models import User
from app.db.session import session_scope, unique_id
from app.users._common import (
    ScriptError,
    add_password_arguments,
    find_user,
    normalize_email,
    print_totp_setup,
    read_password,
    run,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.users.create", description="Tạo tài khoản ViDub.")
    parser.add_argument("--email", required=True, help="Email đăng nhập (lưu chữ thường)")
    parser.add_argument("--role", required=True, choices=[role.value for role in UserRole])
    parser.add_argument("--display-name", help="Tên hiển thị 1–60 ký tự (mặc định phần trước @ của email)")
    parser.add_argument("--no-qr", action="store_true", help="Không in mã QR (vẫn in đường dẫn otpauth)")
    add_password_arguments(parser)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    email = normalize_email(args.email)
    role = UserRole(args.role)
    display_name = (args.display_name or email.split("@", 1)[0]).strip()
    if not 1 <= len(display_name) <= 60:
        raise ScriptError("Tên hiển thị cần dài 1 đến 60 ký tự.")
    password = read_password(args)
    validate_password(password, email)

    secret = totp.generate_secret() if role == UserRole.ADMIN else None
    with session_scope() as db:
        if find_user(db, email) is not None:
            raise ScriptError("Email này đã có tài khoản.")
        user = User(
            id=unique_id(db, User),
            email=email,
            display_name=display_name,
            password_hash=hash_password(password),
            role=role.value,
            status=UserStatus.ACTIVE.value,
            balance=0,
            session_version=1,
            email_verified_at=utcnow(),
            totp_secret_enc=totp.encrypt_secret(secret) if secret else None,
        )
        db.add(user)
        db.flush()
        user_id = user.id

    print(f"Đã tạo tài khoản {user_id} ({email}, vai trò {role.value}).")
    if secret:
        print_totp_setup(email, secret, show_qr=not args.no_qr)
    return 0


if __name__ == "__main__":
    raise SystemExit(run(main))
