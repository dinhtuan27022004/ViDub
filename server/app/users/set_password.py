"""Đặt lại mật khẩu: python -m app.users.set_password --email <email> [--password ... | --password-stdin]

Dùng cho mật khẩu quản trị (không đặt lại qua email) và khi người dùng nhờ trưởng nhóm. Tăng
session_version nên mọi phiên đang mở của tài khoản bị thu hồi (401 ở request kế tiếp).
"""

from __future__ import annotations

import argparse

from app.auth.passwords import hash_password, validate_password
from app.db.session import session_scope
from app.users._common import add_password_arguments, normalize_email, read_password, require_user, run


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.users.set_password", description="Đặt mật khẩu mới và thu hồi mọi phiên."
    )
    parser.add_argument("--email", required=True)
    add_password_arguments(parser)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    email = normalize_email(args.email)
    password = read_password(args)
    validate_password(password, email)
    with session_scope() as db:
        user = require_user(db, email)
        user.password_hash = hash_password(password)
        user.session_version = user.session_version + 1
        user_id = user.id
    print(f"Đã đặt mật khẩu mới cho {user_id} ({email}); mọi phiên cũ đã bị thu hồi.")
    return 0


if __name__ == "__main__":
    raise SystemExit(run(main))
