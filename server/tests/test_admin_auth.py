"""POST /admin/auth/login, POST /admin/auth/logout, GET /admin/auth/me (Hợp đồng API, Quản trị)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.auth import totp
from app.core.timeutil import FakeClock, iso_utc, parse_iso_utc
from app.db.models import AdminAuditLog, LoginAttempt, User
from app.db.session import session_scope
from app.ids import SYSTEM_USER_ID
from app.routers.admin import auth as admin_auth_router
from tests.conftest import Account

LOGIN = "/api/v1/admin/auth/login"
LOGOUT = "/api/v1/admin/auth/logout"
ME = "/api/v1/admin/auth/me"
USER_LOGIN = "/api/v1/auth/login"
WRONG = "khong-phai-mat-khau"


@pytest.fixture(autouse=True)
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    calls: list[float] = []
    monkeypatch.setattr(admin_auth_router, "_sleep", calls.append)
    monkeypatch.setattr("app.routers.auth._sleep", lambda _seconds: None)
    return calls


def _code(response: Any) -> str:
    return str(response.json()["error"]["code"])


def _login(
    client: TestClient, account: Account, *, password: str | None = None, code: str | None = None
) -> Any:
    otp = code if code is not None else totp.current_code(account.totp_secret or totp.generate_secret())
    return client.post(
        LOGIN, json={"email": account.email, "password": password or account.password, "otp_code": otp}
    )


def _attempts(email: str) -> list[tuple[str, bool]]:
    with session_scope() as db:
        rows = db.scalars(select(LoginAttempt).where(LoginAttempt.email == email).order_by(LoginAttempt.id))
        return [(row.scope, row.ok) for row in rows]


def test_login_success_sets_admin_cookie(
    client: TestClient, make_admin: Callable[..., Account], fake_clock: FakeClock
) -> None:
    admin = make_admin()
    response = _login(client, admin)
    assert response.status_code == 200, response.text
    expires = fake_clock().replace(microsecond=0) + timedelta(hours=8)
    assert response.json() == {
        "user": {"id": admin.id, "email": admin.email, "display_name": "Quản trị viên", "role": "admin"},
        "expires_at": iso_utc(expires),
    }
    cookies = response.headers.get_list("set-cookie")
    assert len(cookies) == 1
    cookie = cookies[0]
    assert cookie.startswith("admin_session=")
    for part in ("Path=/api/v1", "HttpOnly", "SameSite=strict", "Max-Age=28800"):
        assert part.lower() in cookie.lower()
    assert _attempts(admin.email) == [("admin", True)]
    with session_scope() as db:
        rows = db.scalars(select(AdminAuditLog)).all()
        assert [(row.action, row.actor_id) for row in rows] == [("admin.login", admin.id)]
        user = db.get(User, admin.id)
        assert user is not None
        assert user.last_active_at is not None

    me = client.get(ME)
    assert me.status_code == 200
    assert me.json() == {
        "user": {"id": admin.id, "display_name": "Quản trị viên", "role": "admin"},
        "expires_at": iso_utc(expires),
    }
    # Cookie quản trị không mở được router người dùng.
    assert client.get("/api/v1/auth/me").status_code == 401


def test_wrong_password_or_unknown_email(
    client: TestClient, make_admin: Callable[..., Account], sleeps: list[float]
) -> None:
    admin = make_admin()
    response = _login(client, admin, password=WRONG)
    assert response.status_code == 401
    assert _code(response) == "INVALID_CREDENTIALS"
    assert response.json()["error"]["message"] == "Email hoặc mật khẩu chưa đúng"
    unknown = client.post(LOGIN, json={"email": "ai@example.com", "password": WRONG, "otp_code": "123456"})
    assert _code(unknown) == "INVALID_CREDENTIALS"
    assert sleeps == [1.0, 1.0]
    assert "set-cookie" not in response.headers


def test_user_account_is_forbidden_only_with_right_password(
    client: TestClient, make_user: Callable[..., Account]
) -> None:
    user = make_user()
    response = client.post(LOGIN, json={"email": user.email, "password": user.password, "otp_code": "123456"})
    assert response.status_code == 403
    body = response.json()["error"]
    assert body["code"] == "FORBIDDEN"
    assert body["details"] == {"reason": "not_admin"}
    assert body["message"] == "Email này là tài khoản người dùng, chưa có quyền vào khu quản trị."
    wrong = client.post(LOGIN, json={"email": user.email, "password": WRONG, "otp_code": "123456"})
    assert _code(wrong) == "INVALID_CREDENTIALS"


def test_locked_admin_and_missing_totp(
    client: TestClient, make_admin: Callable[..., Account], make_user: Callable[..., Account]
) -> None:
    locked = make_admin("khoa@example.com", status="locked")
    assert _code(_login(client, locked)) == "ACCOUNT_LOCKED"
    no_totp = make_user("khongma@example.com", role="admin")
    response = client.post(
        LOGIN, json={"email": no_totp.email, "password": no_totp.password, "otp_code": "1"}
    )
    assert response.status_code == 400  # otp_code phải 6 chữ số
    response = client.post(
        LOGIN, json={"email": no_totp.email, "password": no_totp.password, "otp_code": "123456"}
    )
    assert response.status_code == 401
    assert _code(response) == "TOTP_REQUIRED"


def test_wrong_and_reused_code(client: TestClient, make_admin: Callable[..., Account]) -> None:
    admin = make_admin()
    assert admin.totp_secret is not None
    good = totp.current_code(admin.totp_secret)
    bad = "000000" if good != "000000" else "111111"
    response = _login(client, admin, code=bad)
    assert response.status_code == 401
    assert _code(response) == "TOTP_INVALID"
    assert _login(client, admin, code=good).status_code == 200
    reused = _login(client, admin, code=good)
    assert _code(reused) == "TOTP_INVALID"


def test_three_failures_pause_one_minute(
    client: TestClient, make_admin: Callable[..., Account], fake_clock: FakeClock
) -> None:
    admin = make_admin()
    assert admin.totp_secret is not None
    good = totp.current_code(admin.totp_secret)
    bad = "000000" if good != "000000" else "111111"
    assert _code(_login(client, admin, password=WRONG)) == "INVALID_CREDENTIALS"
    assert _code(_login(client, admin, code=bad)) == "TOTP_INVALID"
    assert _code(_login(client, admin, password=WRONG)) == "INVALID_CREDENTIALS"
    limited = _login(client, admin)
    assert limited.status_code == 429
    assert limited.json()["error"]["details"] == {"retry_after": 60}
    assert limited.headers["retry-after"] == "60"
    fake_clock.advance(61)
    response = _login(client, admin)
    assert response.status_code == 200, response.text


def test_user_scope_failures_do_not_pause_admin_scope(
    client: TestClient, make_admin: Callable[..., Account]
) -> None:
    admin = make_admin()
    for _ in range(3):
        client.post(USER_LOGIN, json={"email": admin.email, "password": WRONG})
    assert _login(client, admin).status_code == 200


def test_me_permissions(
    client: TestClient,
    make_user: Callable[..., Account],
    login_user: Callable[..., str],
    api_key_headers: dict[str, str],
    fake_clock: FakeClock,
) -> None:
    assert client.get(ME).status_code == 401
    via_key = client.get(ME, headers=api_key_headers)
    assert via_key.status_code == 200
    assert via_key.json()["user"]["id"] == SYSTEM_USER_ID
    assert parse_iso_utc(via_key.json()["expires_at"]) == fake_clock().replace(microsecond=0) + timedelta(
        hours=8
    )
    login_user(client, make_user())
    response = client.get(ME)
    assert response.status_code == 403
    assert _code(response) == "FORBIDDEN"


def test_me_expires_when_session_version_changes(
    client: TestClient, make_admin: Callable[..., Account], login_admin: Callable[..., str]
) -> None:
    admin = make_admin()
    login_admin(client, admin)
    assert client.get(ME).status_code == 200
    with session_scope() as db:
        user = db.get(User, admin.id)
        assert user is not None
        user.session_version += 1
    assert client.get(ME).status_code == 401


def test_logout_always_clears_cookie(
    client: TestClient, make_admin: Callable[..., Account], login_admin: Callable[..., str]
) -> None:
    response = client.post(LOGOUT)
    assert response.status_code == 204
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(('admin_session=""', "admin_session=;"))
    assert "max-age=0" in cookie.lower()
    assert "path=/api/v1" in cookie.lower()
    login_admin(client, make_admin())
    assert client.post(LOGOUT).status_code == 204


def test_ip_failures_shared_with_user_login(
    client: TestClient, make_admin: Callable[..., Account], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Giới hạn lần sai theo IP dùng chung cho /auth/login và /admin/auth/login."""
    from app.settings import get_settings

    monkeypatch.setenv("LOGIN_IP_MAX_FAILURES", "2")
    get_settings.cache_clear()
    admin = make_admin()
    client.post(USER_LOGIN, json={"email": "ai@example.com", "password": WRONG})
    assert _code(client.post(LOGIN, json={"email": "khac@example.com", "password": WRONG,
                                          "otp_code": "123456"})) == "INVALID_CREDENTIALS"  # fmt: skip
    limited = _login(client, admin)
    assert limited.status_code == 429
    assert _code(limited) == "RATE_LIMITED"
    assert int(limited.headers["retry-after"]) > 0
