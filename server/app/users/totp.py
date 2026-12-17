"""Mã TOTP của tài khoản quản trị:

    python -m app.users.totp reset --email <email> [--no-qr]    # secret mới, in mã QR, thu hồi mọi phiên
    python -m app.users.totp show --email <email> [--no-qr]     # in lại mã QR của secret hiện có
    python -m app.users.totp verify --email <email> --code 123456

Quản trị viên mất mã thì nhờ trưởng nhóm chạy `reset` (trang đăng nhập quản trị có mục "Không lấy được mã?").
"""

from __future__ import annotations

import argparse

from app.auth import totp
from app.core.enums import UserRole
from app.db.models import User
from app.db.session import session_scope
from app.users._common import ScriptError, normalize_email, print_totp_setup, require_user, run


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.users.totp", description="Quản lý mã TOTP của admin."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    reset = sub.add_parser("reset", help="Sinh secret mới và thu hồi mọi phiên")
    reset.add_argument("--email", required=True)
    reset.add_argument("--no-qr", action="store_true")
    show = sub.add_parser("show", help="In lại mã QR của secret hiện có")
    show.add_argument("--email", required=True)
    show.add_argument("--no-qr", action="store_true")
    verify = sub.add_parser("verify", help="Kiểm một mã 6 số")
    verify.add_argument("--email", required=True)
    verify.add_argument("--code", required=True)
    return parser


def _require_admin(user: User) -> None:
    if user.role != UserRole.ADMIN:
        raise ScriptError("Chỉ tài khoản quản trị có mã TOTP.")


def reset_totp(email: str, *, show_qr: bool = True) -> str:
    """Sinh secret mới cho admin, tăng session_version; trả secret (để in)."""
    secret = totp.generate_secret()
    with session_scope() as db:
        user = require_user(db, email)
        _require_admin(user)
        user.totp_secret_enc = totp.encrypt_secret(secret)
        user.session_version = user.session_version + 1
        user_id = user.id
    print(f"Đã đặt lại mã TOTP cho {user_id} ({email}); mọi phiên cũ đã bị thu hồi.")
    print_totp_setup(email, secret, show_qr=show_qr)
    return secret


def _load_secret(email: str) -> str:
    with session_scope() as db:
        user = require_user(db, email)
        _require_admin(user)
        if not user.totp_secret_enc:
            raise ScriptError("Tài khoản chưa có mã TOTP; chạy `python -m app.users.totp reset` trước.")
        encrypted = user.totp_secret_enc
    try:
        return totp.decrypt_secret(encrypted)
    except ValueError as exc:
        raise ScriptError(f"{exc}. Chạy `python -m app.users.totp reset` để tạo mã mới.") from None


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    email = normalize_email(args.email)
    if args.command == "reset":
        reset_totp(email, show_qr=not args.no_qr)
        return 0
    secret = _load_secret(email)
    if args.command == "show":
        print_totp_setup(email, secret, show_qr=not args.no_qr)
        return 0
    if totp.verify_code(secret, args.code.strip()):
        print("Mã đúng.")
        return 0
    print("Mã sai hoặc đã hết hạn.")
    return 1


if __name__ == "__main__":
    raise SystemExit(run(main))
