"""Script tài khoản: python -m app.users.create | set_password | totp | reset_totp."""

from __future__ import annotations

import io
import os
import re
import subprocess
import sys
from collections.abc import Callable

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import totp
from app.auth.passwords import verify_password
from app.db.models import User
from app.users import create, reset_totp, set_password
from app.users import totp as totp_script
from app.users._common import run
from tests.conftest import SERVER_DIR, Account, MigratedDatabase

STRONG_PASSWORD = "mat-khau-du-manh-2026"
SECRET_RE = re.compile(r"Hoặc nhập tay secret: ([A-Z2-7]{32})")


def _run_module(module: str, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", module, *args],
        input=stdin,
        capture_output=True,
        text=True,
        cwd=SERVER_DIR,
        env=os.environ.copy(),
        timeout=120,
        check=False,
    )


def _user(db: Session, email: str) -> User:
    db.expire_all()
    return db.scalars(select(User).where(User.email == email)).one()


def _invoke(
    main: Callable[[list[str] | None], int],
    argv: list[str],
    monkeypatch: pytest.MonkeyPatch,
    stdin: str = "",
) -> int:
    monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
    return run(main, argv)


def test_create_user_via_module(db: Session) -> None:
    result = _run_module(
        "app.users.create",
        "--email",
        "MinhAnh@Example.com",
        "--role",
        "user",
        "--display-name",
        "Minh Anh",
        "--password-stdin",
        stdin=STRONG_PASSWORD + "\n",
    )
    assert result.returncode == 0, result.stderr
    match = re.search(
        r"Đã tạo tài khoản (usr_[0-9a-z]{8}) \(minhanh@example.com, vai trò user\)", result.stdout
    )
    assert match, result.stdout
    user = _user(db, "minhanh@example.com")
    assert user.id == match.group(1)
    assert user.role == "user"
    assert user.status == "active"
    assert user.display_name == "Minh Anh"
    assert user.balance == 0
    assert user.session_version == 1
    assert user.totp_secret_enc is None
    assert user.email_verified_at is not None
    assert user.password_hash is not None and user.password_hash.startswith("$argon2id$")
    assert verify_password(user.password_hash, STRONG_PASSWORD)
    assert STRONG_PASSWORD not in result.stdout + result.stderr


def test_create_admin_prints_totp_setup(db: Session) -> None:
    result = _run_module(
        "app.users.create",
        "--email",
        "quantri@example.com",
        "--role",
        "admin",
        "--password-stdin",
        stdin=STRONG_PASSWORD + "\n",
    )
    assert result.returncode == 0, result.stderr
    assert "otpauth://totp/" in result.stdout
    assert "issuer=L%E1%BB%93ng%20Ti%E1%BA%BFng%20Vi%E1%BB%87t" in result.stdout
    secret_match = SECRET_RE.search(result.stdout)
    assert secret_match, result.stdout
    user = _user(db, "quantri@example.com")
    assert user.role == "admin"
    assert user.totp_secret_enc is not None
    secret = totp.decrypt_secret(user.totp_secret_enc)
    assert secret == secret_match.group(1)
    assert totp.verify_code(secret, totp.current_code(secret))


def test_create_rejects_duplicate_email_case_insensitive(
    make_user: Callable[..., Account], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    make_user("trung@example.com")
    code = _invoke(
        create.main,
        ["--email", "TRUNG@example.com", "--role", "user", "--password-stdin"],
        monkeypatch,
        STRONG_PASSWORD + "\n",
    )
    assert code == 1
    assert "Email này đã có tài khoản." in capsys.readouterr().err


@pytest.mark.parametrize(
    ("email", "password", "message"),
    [
        ("ngan@example.com", "ngan", "Mật khẩu cần dài từ 8 đến 128 ký tự"),
        ("ngan@example.com", "x" * 129, "Mật khẩu cần dài từ 8 đến 128 ký tự"),
        ("trungemail@example.com", "TrungEmail@example.com", "Mật khẩu cần dài từ 8 đến 128 ký tự"),
        ("khong-phai-email", STRONG_PASSWORD, "Email không hợp lệ"),
        ("service@localhost", STRONG_PASSWORD, "Email không hợp lệ"),
    ],
)
def test_create_rejects_bad_input(
    db_reset: MigratedDatabase,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    email: str,
    password: str,
    message: str,
) -> None:
    code = _invoke(
        create.main, ["--email", email, "--role", "user", "--password-stdin"], monkeypatch, password
    )
    assert code == 1
    assert message in capsys.readouterr().err


def test_create_without_password_source_is_error(
    db_reset: MigratedDatabase, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    code = _invoke(create.main, ["--email", "a@example.com", "--role", "user"], monkeypatch)
    assert code == 1
    assert "--password-stdin" in capsys.readouterr().err


def test_set_password_revokes_sessions(
    db: Session,
    make_user: Callable[..., Account],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    account = make_user("doimatkhau@example.com")
    code = _invoke(
        set_password.main,
        ["--email", account.email, "--password-stdin"],
        monkeypatch,
        STRONG_PASSWORD + "\n",
    )
    assert code == 0, capsys.readouterr().err
    assert "mọi phiên cũ đã bị thu hồi" in capsys.readouterr().out
    user = _user(db, account.email)
    assert user.session_version == account.session_version + 1
    assert verify_password(user.password_hash, STRONG_PASSWORD)
    assert not verify_password(user.password_hash, account.password)


def test_set_password_unknown_email(
    db_reset: MigratedDatabase, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    code = _invoke(
        set_password.main, ["--email", "khongco@example.com", "--password", STRONG_PASSWORD], monkeypatch
    )
    assert code == 1
    assert "Không có tài khoản với email khongco@example.com." in capsys.readouterr().err


def test_totp_reset_show_verify(
    db: Session,
    make_admin: Callable[..., Account],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    admin = make_admin()
    assert _invoke(totp_script.main, ["reset", "--email", admin.email, "--no-qr"], monkeypatch) == 0
    out = capsys.readouterr().out
    new_secret = SECRET_RE.search(out)
    assert new_secret and new_secret.group(1) != admin.totp_secret
    user = _user(db, admin.email)
    assert user.session_version == admin.session_version + 1
    assert totp.decrypt_secret(user.totp_secret_enc or "") == new_secret.group(1)

    assert _invoke(totp_script.main, ["show", "--email", admin.email, "--no-qr"], monkeypatch) == 0
    assert new_secret.group(1) in capsys.readouterr().out

    good = totp.current_code(new_secret.group(1))
    assert _invoke(totp_script.main, ["verify", "--email", admin.email, "--code", good], monkeypatch) == 0
    assert "Mã đúng." in capsys.readouterr().out
    bad = f"{(int(good) + 1) % 1000000:06d}"
    assert _invoke(totp_script.main, ["verify", "--email", admin.email, "--code", bad], monkeypatch) == 1


def test_totp_only_for_admin(
    make_user: Callable[..., Account], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    account = make_user("nguoidung@example.com")
    assert _invoke(totp_script.main, ["reset", "--email", account.email], monkeypatch) == 1
    assert "Chỉ tài khoản quản trị có mã TOTP." in capsys.readouterr().err


def test_reset_totp_alias_module(db: Session, make_admin: Callable[..., Account]) -> None:
    admin = make_admin("admin2@example.com")
    result = _run_module("app.users.reset_totp", "--email", admin.email)
    assert result.returncode == 0, result.stderr
    assert "Đã đặt lại mã TOTP" in result.stdout
    # Có mã QR dạng chữ khi không truyền --no-qr.
    assert "█" in result.stdout or "▀" in result.stdout or "▄" in result.stdout
    user = _user(db, admin.email)
    assert totp.decrypt_secret(user.totp_secret_enc or "") != admin.totp_secret


def test_scripts_refuse_system_account(
    db_reset: MigratedDatabase, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    code = _invoke(reset_totp.main, ["--email", "service@localhost"], monkeypatch)
    assert code == 1
    assert "Email không hợp lệ" in capsys.readouterr().err
