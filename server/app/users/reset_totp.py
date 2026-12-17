"""Đặt lại mã TOTP của quản trị viên: python -m app.users.reset_totp --email <email> [--no-qr]

Tên gọi mà trang Đăng nhập quản trị nhắc tới; tương đương `python -m app.users.totp reset`.
"""

from __future__ import annotations

import argparse

from app.users._common import normalize_email, run
from app.users.totp import reset_totp


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.users.reset_totp", description="Đặt lại mã TOTP của tài khoản quản trị."
    )
    parser.add_argument("--email", required=True)
    parser.add_argument("--no-qr", action="store_true")
    args = parser.parse_args(argv)
    reset_totp(normalize_email(args.email), show_qr=not args.no_qr)
    return 0


if __name__ == "__main__":
    raise SystemExit(run(main))
