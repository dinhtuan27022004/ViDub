"""POST /auth/login, POST /auth/logout, GET /auth/me (Hợp đồng API, Auth)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.enums import HoldPurpose, HoldStatus
from app.core.timeutil import FakeClock
from app.db.models import CreditHold, LoginAttempt, User
from app.db.session import session_scope, unique_id
from app.ids import SYSTEM_USER_EMAIL, SYSTEM_USER_ID
from app.routers import auth as auth_router
from tests.conftest import TEST_PASSWORD, Account

LOGIN = "/api/v1/auth/login"
LOGOUT = "/api/v1/auth/logout"
ME = "/api/v1/auth/me"
WRONG = "khong-phai-mat-khau"


@pytest.fixture(autouse=True)
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Không chờ thật 1 giây khi sai mật khẩu; ghi lại số giây đã yêu cầu chờ."""
    calls: list[float] = []
    monkeypatch.setattr(auth_router, "_sleep", calls.append)
    return calls


def _code(response: Any) -> str:
    return str(response.json()["error"]["code"])


def _session_cookie(response: Any) -> str:
    cookies = [c for c in response.headers.get_list("set-cookie") if c.startswith("session=")]
    assert len(cookies) == 1, cookies
    return str(cookies[0])


def _login(client: TestClient, email: str, password: str, **extra: Any) -> Any:
    return client.post(LOGIN, json={"email": email, "password": password, **extra})


def _attempts(email: str) -> list[bool]:
    with session_scope() as db:
        rows = db.scalars(select(LoginAttempt).where(LoginAttempt.email == email).order_by(LoginAttempt.id))
        return [row.ok for row in rows]


def _add_hold(user_id: str, amount: int, status: str = HoldStatus.HELD.value) -> None:
    with session_scope() as db:
        db.add(
            CreditHold(
                id=unique_id(db, CreditHold),
                user_id=user_id,
                job_id="job_7k2m9qxa",
                run_no=1 if status == HoldStatus.HELD.value else 2,
                purpose=HoldPurpose.DUB.value,
                voice_key="indextts2_vi_m2",
                job_title="Phỏng vấn tiếng Anh",
                minutes=amount,
                credits_per_minute=1,
                amount=amount,
                status=status,
            )
        )


# ---- Đăng nhập ----
def test_login_remember_me_sets_7_day_cookie(client: TestClient, make_user: Callable[..., Account]) -> None:
    account = make_user("minhanh@example.com", display_name="Minh Anh", balance=12)
    _add_hold(account.id, 5)
    _add_hold(account.id, 6, status=HoldStatus.CHARGED.value)
    response = _login(client, account.email, account.password, remember_me=True)
    assert response.status_code == 200, response.text
    assert response.json() == {
        "user": {
            "id": account.id,
            "email": "minhanh@example.com",
            "display_name": "Minh Anh",
            "role": "user",
            "status": "active",
        },
        "credits": {"balance": 12, "held": 5, "low_balance": False},
    }
    cookie = _session_cookie(response)
    assert "Max-Age=604800" in cookie
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Path=/" in cookie
    assert "Secure" not in cookie  # COOKIE_SECURE=false trong test
    assert client.get(ME).status_code == 200
    assert _attempts(account.email) == [True]
    with session_scope() as db:
        user = db.get(User, account.id)
        assert user is not None and user.last_active_at is not None


@pytest.mark.parametrize("extra", [{}, {"remember_me": False}])
def test_login_without_remember_me_is_session_cookie(
    client: TestClient, make_user: Callable[..., Account], extra: dict[str, Any]
) -> None:
    account = make_user()
    response = _login(client, account.email, account.password, **extra)
    assert response.status_code == 200
    cookie = _session_cookie(response)
    assert "Max-Age" not in cookie and "expires" not in cookie.lower()
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie


def test_login_email_is_case_insensitive(client: TestClient, make_user: Callable[..., Account]) -> None:
    account = make_user("minhanh@example.com")
    response = _login(client, "  MinhAnh@Example.COM ", account.password)
    assert response.status_code == 200
    assert response.json()["user"]["email"] == "minhanh@example.com"


def test_login_low_balance(client: TestClient, make_user: Callable[..., Account]) -> None:
    account = make_user(balance=2)
    response = _login(client, account.email, account.password)
    assert response.json()["credits"] == {"balance": 2, "held": 0, "low_balance": True}


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"password": TEST_PASSWORD}, "email"),
        ({"email": "minhanh@example.com"}, "password"),
        ({"email": "", "password": TEST_PASSWORD}, "email"),
        ({"email": "minhanh@example.com", "password": ""}, "password"),
    ],
)
def test_login_missing_fields_is_400(client: TestClient, body: dict[str, Any], field: str) -> None:
    response = client.post(LOGIN, json=body)
    assert response.status_code == 400
    assert _code(response) == "VALIDATION_ERROR"
    assert field in [item["field"] for item in response.json()["error"]["details"]["fields"]]


def test_wrong_password_and_unknown_email_same_answer(
    client: TestClient, make_user: Callable[..., Account], sleeps: list[float]
) -> None:
    account = make_user()
    wrong = _login(client, account.email, WRONG)
    unknown = _login(client, "chua-co@example.com", account.password)
    for response in (wrong, unknown):
        assert response.status_code == 401
        assert response.json()["error"] == {
            "code": "INVALID_CREDENTIALS",
            "message": "Email hoặc mật khẩu chưa đúng",
            "details": {},
        }
        assert not response.headers.get_list("set-cookie")
    assert sleeps == [1.0, 1.0]
    assert _attempts(account.email) == [False]
    assert _attempts("chua-co@example.com") == [False]


def test_overlong_password_is_invalid_credentials(
    client: TestClient, make_user: Callable[..., Account]
) -> None:
    account = make_user()
    response = _login(client, account.email, "x" * 5000)
    assert response.status_code == 401
    assert _code(response) == "INVALID_CREDENTIALS"


def test_system_account_cannot_log_in(client: TestClient) -> None:
    response = _login(client, SYSTEM_USER_EMAIL, "bat-ky-mat-khau-nao")
    assert response.status_code == 401
    assert _code(response) == "INVALID_CREDENTIALS"


def test_three_failures_lock_email_for_60_seconds(
    client: TestClient, make_user: Callable[..., Account], fake_clock: FakeClock
) -> None:
    account = make_user()
    for _ in range(3):
        assert _code(_login(client, account.email, WRONG)) == "INVALID_CREDENTIALS"
    # Lần thứ tư, kể cả mật khẩu đúng: 429.
    locked = _login(client, account.email, account.password)
    assert locked.status_code == 429
    assert locked.json()["error"]["code"] == "RATE_LIMITED"
    assert locked.json()["error"]["details"] == {"retry_after": 60}
    assert locked.headers["Retry-After"] == "60"
    # Email khác vẫn đăng nhập được (khoá theo email).
    other = make_user()
    assert _login(client, other.email, other.password).status_code == 200

    fake_clock.advance(30)
    still = _login(client, account.email, account.password)
    assert still.status_code == 429 and still.json()["error"]["details"]["retry_after"] == 30
    fake_clock.advance(31)
    assert _login(client, account.email, account.password).status_code == 200


def test_unknown_email_is_also_locked(client: TestClient) -> None:
    for _ in range(3):
        assert _login(client, "chua-co@example.com", WRONG).status_code == 401
    assert _login(client, "chua-co@example.com", WRONG).status_code == 429


def test_success_resets_consecutive_failures(client: TestClient, make_user: Callable[..., Account]) -> None:
    account = make_user()
    for _ in range(2):
        assert _login(client, account.email, WRONG).status_code == 401
    assert _login(client, account.email, account.password).status_code == 200
    for _ in range(2):
        assert _login(client, account.email, WRONG).status_code == 401
    assert _login(client, account.email, account.password).status_code == 200


def test_ip_limit_20_failures_in_15_minutes(
    client: TestClient, make_user: Callable[..., Account], fake_clock: FakeClock
) -> None:
    account = make_user()
    for n in range(20):
        assert _login(client, f"nguoi-la-{n}@example.com", WRONG).status_code == 401
    response = _login(client, account.email, account.password)
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0
    fake_clock.advance(15 * 60 + 1)
    assert _login(client, account.email, account.password).status_code == 200


def test_locked_account_is_403_only_with_right_password(
    client: TestClient, make_user: Callable[..., Account]
) -> None:
    account = make_user(status="locked")
    assert _code(_login(client, account.email, WRONG)) == "INVALID_CREDENTIALS"
    response = _login(client, account.email, account.password)
    assert response.status_code == 403
    assert _code(response) == "ACCOUNT_LOCKED"
    assert not response.headers.get_list("set-cookie")


def test_admin_account_must_use_admin_login(client: TestClient, make_admin: Callable[..., Account]) -> None:
    admin = make_admin()
    response = _login(client, admin.email, admin.password)
    assert response.status_code == 403
    assert _code(response) == "FORBIDDEN"
    assert response.json()["error"]["details"] == {"reason": "use_admin_login"}
    assert not response.headers.get_list("set-cookie")
    assert _attempts(admin.email) == [False]


# ---- Đăng xuất ----
def test_logout_clears_cookie(client: TestClient, make_user: Callable[..., Account]) -> None:
    account = make_user()
    assert _login(client, account.email, account.password, remember_me=True).status_code == 200
    response = client.post(LOGOUT)
    assert response.status_code == 204
    assert response.content == b""
    cookie = _session_cookie(response)
    assert cookie.startswith(('session=""', "session=;"))
    assert "Max-Age=0" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie and "Path=/" in cookie
    assert client.get(ME).status_code == 401


@pytest.mark.parametrize("cookie", [None, "khong-hop-le"])
def test_logout_without_valid_session_is_204(client: TestClient, cookie: str | None) -> None:
    if cookie:
        client.cookies.set("session", cookie, path="/")
    response = client.post(LOGOUT)
    assert response.status_code == 204
    assert "Max-Age=0" in _session_cookie(response)


# ---- /auth/me ----
def test_me_requires_session(client: TestClient) -> None:
    response = client.get(ME)
    assert response.status_code == 401
    assert _code(response) == "UNAUTHORIZED"


def test_me_returns_account_and_credits(
    client: TestClient, make_user: Callable[..., Account], login_user: Callable[..., str]
) -> None:
    account = make_user("minhanh@example.com", display_name="Minh Anh", balance=12)
    _add_hold(account.id, 5)
    login_user(client, account)
    response = client.get(ME)
    assert response.status_code == 200
    body = response.json()
    created_at = body.pop("created_at")
    assert body == {
        "id": account.id,
        "email": "minhanh@example.com",
        "display_name": "Minh Anh",
        "role": "user",
        "status": "active",
        "email_verified": False,
        "credits": {"balance": 12, "held": 5, "low_balance": False},
    }
    assert created_at.endswith("Z") and len(created_at) == 20


def test_me_with_api_key_is_system_account(client: TestClient, api_key_headers: dict[str, str]) -> None:
    response = client.get(ME, headers=api_key_headers)
    assert response.status_code == 200
    assert response.json()["id"] == SYSTEM_USER_ID
    assert response.json()["role"] == "admin"


def test_me_revoked_session_is_401(
    client: TestClient, make_user: Callable[..., Account], login_user: Callable[..., str]
) -> None:
    account = make_user()
    login_user(client, account, session_version=account.session_version + 1)
    assert client.get(ME).status_code == 401


def test_me_admin_session_alone_is_401(
    client: TestClient, make_admin: Callable[..., Account], login_admin: Callable[..., str]
) -> None:
    login_admin(client, make_admin())
    assert client.get(ME).status_code == 401
