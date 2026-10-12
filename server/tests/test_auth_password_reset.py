"""POST /auth/password-reset/request và /confirm (F58; Hợp đồng API, Tài khoản)."""

from __future__ import annotations

import email
import re
from collections.abc import Callable
from email.message import Message
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.mail import outbox_dir
from app.core.timeutil import FakeClock
from app.db.models import AuthToken, User
from app.db.session import session_scope
from app.routers import auth as auth_router
from tests.conftest import Account

REQUEST = "/api/v1/auth/password-reset/request"
CONFIRM = "/api/v1/auth/password-reset/confirm"
MESSAGE = "Nếu email này có tài khoản, bạn sẽ nhận được thư trong vài phút."
NEW_PASSWORD = "mat-khau-moi-cua-minh-anh"


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(auth_router, "_sleep", lambda seconds: None)


def _code(response: Any) -> str:
    return str(response.json()["error"]["code"])


def _mails() -> list[Message]:
    directory = outbox_dir()
    if not directory.is_dir():
        return []
    return [email.message_from_bytes(path.read_bytes()) for path in sorted(directory.glob("*.eml"))]


def _token(message: Message) -> str:
    body = message.get_payload(decode=True)
    assert isinstance(body, bytes)
    match = re.search(r"/login\?reset=([A-Za-z0-9_\-]+)", body.decode("utf-8"))
    assert match, body
    return match.group(1)


def _request(client: TestClient, address: str) -> Any:
    response = client.post(REQUEST, json={"email": address})
    assert response.status_code == 202, response.text
    assert response.json() == {"message": MESSAGE}
    return response


def test_reset_flow(
    client: TestClient, make_user: Callable[..., Account], login_user: Callable[..., str], data_dir: Path
) -> None:
    account = make_user("minhanh@example.com", display_name="Minh Anh")
    login_user(client, account)
    assert client.get("/api/v1/auth/me").status_code == 200

    _request(client, "MinhAnh@example.com")
    (mail,) = _mails()
    assert mail["To"] == "minhanh@example.com"
    assert str(outbox_dir()).startswith(str(data_dir))
    token = _token(mail)
    with session_scope() as db:
        (row,) = db.scalars(select(AuthToken).where(AuthToken.user_id == account.id))
        assert row.purpose == "reset_password" and row.used_at is None
        assert row.token_hash != token and len(row.token_hash) == 64
        assert 29 * 60 < (row.expires_at - row.created_at).total_seconds() <= 30 * 60

    response = client.post(CONFIRM, json={"token": token, "new_password": NEW_PASSWORD})
    assert response.status_code == 204
    assert response.content == b""
    # Mọi phiên cũ bị thu hồi, không tự đăng nhập.
    assert client.get("/api/v1/auth/me").status_code == 401
    with session_scope() as db:
        user = db.get(User, account.id)
        assert user is not None and user.session_version == account.session_version + 1

    login = client.post("/api/v1/auth/login", json={"email": account.email, "password": NEW_PASSWORD})
    assert login.status_code == 200
    old = client.post("/api/v1/auth/login", json={"email": account.email, "password": account.password})
    assert old.status_code == 401

    # Dùng lại link lần hai: 410.
    again = client.post(CONFIRM, json={"token": token, "new_password": "mat-khau-khac-nua"})
    assert again.status_code == 410
    assert _code(again) == "TOKEN_INVALID"


def test_unknown_email_and_admin_get_same_answer_without_mail(
    client: TestClient, make_admin: Callable[..., Account]
) -> None:
    admin = make_admin()
    _request(client, "chua-co@example.com")
    _request(client, admin.email)
    assert _mails() == []
    with session_scope() as db:
        assert list(db.scalars(select(AuthToken))) == []


def test_resend_invalidates_old_link(client: TestClient, make_user: Callable[..., Account]) -> None:
    account = make_user()
    _request(client, account.email)
    _request(client, account.email)
    first, second = (_token(mail) for mail in _mails())
    assert first != second
    response = client.post(CONFIRM, json={"token": first, "new_password": NEW_PASSWORD})
    assert response.status_code == 410
    assert client.post(CONFIRM, json={"token": second, "new_password": NEW_PASSWORD}).status_code == 204


def test_link_expires_after_30_minutes(
    client: TestClient, make_user: Callable[..., Account], fake_clock: FakeClock
) -> None:
    account = make_user()
    _request(client, account.email)
    (mail,) = _mails()
    fake_clock.advance(30 * 60 + 1)
    response = client.post(CONFIRM, json={"token": _token(mail), "new_password": NEW_PASSWORD})
    assert response.status_code == 410
    assert _code(response) == "TOKEN_INVALID"


def test_weak_password_keeps_token_usable(client: TestClient, make_user: Callable[..., Account]) -> None:
    account = make_user()
    _request(client, account.email)
    token = _token(_mails()[0])
    weak = (("ngan", "too_short"), ("z" * 129, "too_long"), (account.email.upper(), "same_as_email"))
    for bad, reason in weak:
        response = client.post(CONFIRM, json={"token": token, "new_password": bad})
        assert response.status_code == 422
        assert _code(response) == "WEAK_PASSWORD"
        assert response.json()["error"]["details"]["reason"] == reason
    assert client.post(CONFIRM, json={"token": token, "new_password": NEW_PASSWORD}).status_code == 204


def test_unknown_token_is_410(client: TestClient) -> None:
    response = client.post(CONFIRM, json={"token": "khong-co-token-nay", "new_password": NEW_PASSWORD})
    assert response.status_code == 410
    assert _code(response) == "TOKEN_INVALID"


@pytest.mark.parametrize(
    ("path", "body"),
    [
        (REQUEST, {}),
        (REQUEST, {"email": "khong-phai-email"}),
        (CONFIRM, {"token": "abc"}),
        (CONFIRM, {"new_password": NEW_PASSWORD}),
        (CONFIRM, {"token": "", "new_password": NEW_PASSWORD}),
    ],
)
def test_validation_is_400(client: TestClient, path: str, body: dict[str, Any]) -> None:
    response = client.post(path, json=body)
    assert response.status_code == 400
    assert _code(response) == "VALIDATION_ERROR"


def test_request_rate_limited_3_per_hour_per_email(
    client: TestClient, make_user: Callable[..., Account]
) -> None:
    account = make_user()
    for _ in range(3):
        _request(client, account.email)
    response = client.post(REQUEST, json={"email": account.email.upper()})
    assert response.status_code == 429
    assert _code(response) == "RATE_LIMITED"
    assert response.headers["Retry-After"] == str(response.json()["error"]["details"]["retry_after"])
    # Email khác không bị ảnh hưởng.
    _request(client, "nguoi-khac@example.com")
    assert len(_mails()) == 3
