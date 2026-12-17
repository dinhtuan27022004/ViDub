"""POST /auth/register và CreditService.grant_signup (Hợp đồng API, Tài khoản; Luồng credit)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.credits import service as credit_service
from app.db.models import CreditLedgerEntry, PricingSettings, User
from app.db.session import session_scope
from tests.conftest import Account

REGISTER = "/api/v1/auth/register"
ME = "/api/v1/auth/me"
PASSWORD = "matkhau-cua-minh-anh"


def _body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "email": "minhanh@example.com",
        "password": PASSWORD,
        "display_name": "Minh Anh",
        "accept_terms": True,
    }
    body.update(overrides)
    return {key: value for key, value in body.items() if value is not None}


def _code(response: Any) -> str:
    return str(response.json()["error"]["code"])


def _ledger(user_id: str) -> list[CreditLedgerEntry]:
    with session_scope() as db:
        return list(
            db.scalars(
                select(CreditLedgerEntry)
                .where(CreditLedgerEntry.user_id == user_id)
                .order_by(CreditLedgerEntry.seq)
            )
        )


def test_register_creates_user_grants_signup_and_logs_in(client: TestClient) -> None:
    response = client.post(REGISTER, json=_body(email="  MinhAnh@Example.com "))
    assert response.status_code == 201, response.text
    body = response.json()
    user_id = body["id"]
    assert user_id.startswith("usr_") and len(user_id) == 12
    assert body["created_at"].endswith("Z")
    assert {k: v for k, v in body.items() if k not in ("id", "created_at")} == {
        "email": "minhanh@example.com",
        "display_name": "Minh Anh",
        "role": "user",
        "status": "active",
        "credits": {"balance": 10, "held": 0, "low_balance": False},
    }
    assert response.headers["Location"] == "/api/v1/auth/me"
    cookies = [c for c in response.headers.get_list("set-cookie") if c.startswith("session=")]
    assert len(cookies) == 1
    # Cookie phiên như remember_me=false.
    assert "Max-Age" not in cookies[0] and "HttpOnly" in cookies[0] and "SameSite=lax" in cookies[0]

    (entry,) = _ledger(user_id)
    assert entry.type == "signup_bonus"
    assert entry.amount == 10 and entry.balance_after == 10
    assert entry.idempotency_key == f"signup:{user_id}"
    assert entry.memo == "Tặng khi đăng ký"
    assert entry.id.startswith("led_")
    with session_scope() as db:
        user = db.get(User, user_id)
        assert user is not None
        assert user.balance == 10 and user.role == "user" and user.email_verified_at is None
        assert user.password_hash and user.password_hash.startswith("$argon2id$")

    me = client.get(ME)
    assert me.status_code == 200
    assert me.json()["id"] == user_id
    assert me.json()["credits"]["balance"] == 10

    # Đăng nhập lại bằng mật khẩu vừa đặt.
    client.cookies.clear()
    login = client.post("/api/v1/auth/login", json={"email": "minhanh@example.com", "password": PASSWORD})
    assert login.status_code == 200


def test_register_duplicate_email_is_409(client: TestClient, make_user: Callable[..., Account]) -> None:
    make_user("minhanh@example.com")
    response = client.post(REGISTER, json=_body(email="MINHANH@example.com"))
    assert response.status_code == 409
    assert _code(response) == "EMAIL_TAKEN"
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(User)) == 2  # tài khoản hệ thống + make_user


def test_register_cannot_take_system_email(client: TestClient) -> None:
    response = client.post(REGISTER, json=_body(email="SERVICE@localhost"))
    # Không bao giờ tạo được tài khoản trùng tài khoản hệ thống (định dạng sai hoặc EMAIL_TAKEN).
    assert response.status_code in (400, 409)


@pytest.mark.parametrize(
    ("password", "email", "reason"),
    [
        ("ngan123", "minhanh@example.com", "too_short"),
        ("x" * 129, "minhanh@example.com", "too_long"),
        ("MinhAnh@Example.com", "minhanh@example.com", "same_as_email"),
    ],
)
def test_register_weak_password_is_422(client: TestClient, password: str, email: str, reason: str) -> None:
    response = client.post(REGISTER, json=_body(email=email, password=password))
    assert response.status_code == 422
    assert _code(response) == "WEAK_PASSWORD"
    assert response.json()["error"]["details"]["reason"] == reason


def test_register_password_boundaries_ok(client: TestClient) -> None:
    assert client.post(REGISTER, json=_body(email="a@example.com", password="x" * 8)).status_code == 201
    client.cookies.clear()
    assert client.post(REGISTER, json=_body(email="b@example.com", password="y" * 128)).status_code == 201


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"email": None}, "email"),
        ({"password": None}, "password"),
        ({"display_name": None}, "display_name"),
        ({"accept_terms": None}, "accept_terms"),
        ({"email": "khong-phai-email"}, "email"),
        ({"display_name": "   "}, "display_name"),
        ({"display_name": "a" * 61}, "display_name"),
        ({"accept_terms": False}, "accept_terms"),
        ({"role": "admin"}, "role"),
    ],
)
def test_register_validation_is_400(client: TestClient, overrides: dict[str, Any], field: str) -> None:
    response = client.post(REGISTER, json=_body(**overrides))
    assert response.status_code == 400, response.text
    assert _code(response) == "VALIDATION_ERROR"
    assert field in [item["field"] for item in response.json()["error"]["details"]["fields"]]


def test_register_display_name_60_chars_ok(client: TestClient) -> None:
    response = client.post(REGISTER, json=_body(display_name="a" * 60))
    assert response.status_code == 201
    assert response.json()["display_name"] == "a" * 60


def test_register_rate_limited_5_per_hour_per_ip(client: TestClient) -> None:
    for n in range(5):
        response = client.post(REGISTER, json=_body(email=f"nguoi-{n}@example.com"))
        assert response.status_code == 201
        client.cookies.clear()
    response = client.post(REGISTER, json=_body(email="nguoi-6@example.com"))
    assert response.status_code == 429
    assert _code(response) == "RATE_LIMITED"
    assert int(response.headers["Retry-After"]) == response.json()["error"]["details"]["retry_after"] > 0


def test_register_uses_latest_pricing_settings(client: TestClient) -> None:
    with session_scope() as db:
        db.add(
            PricingSettings(
                credits_per_minute=1,
                signup_bonus=25,
                low_balance_threshold=30,
                order_expiry_minutes=15,
                new_voice_policy="half",
                rerender_free=True,
                auto_refund_failed=True,
                auto_refund_cancelled=True,
            )
        )
    response = client.post(REGISTER, json=_body())
    assert response.status_code == 201
    assert response.json()["credits"] == {"balance": 25, "held": 0, "low_balance": True}
    (entry,) = _ledger(response.json()["id"])
    assert entry.amount == 25


def test_register_with_zero_bonus_writes_no_ledger_row(client: TestClient) -> None:
    with session_scope() as db:
        db.add(
            PricingSettings(
                credits_per_minute=1,
                signup_bonus=0,
                low_balance_threshold=5,
                order_expiry_minutes=15,
                new_voice_policy="half",
                rerender_free=True,
                auto_refund_failed=True,
                auto_refund_cancelled=True,
            )
        )
    response = client.post(REGISTER, json=_body())
    assert response.status_code == 201
    assert response.json()["credits"]["balance"] == 0
    assert _ledger(response.json()["id"]) == []


# ---- CreditService ----
def test_grant_signup_is_idempotent(db_reset: Any, make_user: Callable[..., Account]) -> None:
    account = make_user(balance=3)
    with session_scope() as db:
        first = credit_service.grant_signup(db, account.id)
        assert first is not None and first.balance_after == 13
    with session_scope() as db:
        again = credit_service.grant_signup(db, account.id, amount=50)
        assert again is not None and again.id == first.id
    with session_scope() as db:
        user = db.get(User, account.id)
        assert user is not None and user.balance == 13
    assert len(_ledger(account.id)) == 1


def test_pricing_fallback_file_then_default(
    db_reset: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.settings import get_settings

    monkeypatch.setattr(credit_service, "pricing_table_exists", lambda db: False)
    billing = tmp_path / "billing.yaml"
    billing.write_text("pricing:\n  signup_bonus: 7\n  low_balance_threshold: 2\n", encoding="utf-8")
    monkeypatch.setenv("DUB_BILLING_CONFIG", str(billing))
    get_settings.cache_clear()
    with session_scope() as db:
        pricing = credit_service.current_pricing(db)
    assert (pricing.signup_bonus, pricing.low_balance_threshold, pricing.source) == (7, 2, "file")

    billing.write_text("signup_bonus: 9999\n", encoding="utf-8")  # ngoài 0–500: dùng mặc định
    with session_scope() as db:
        assert credit_service.current_pricing(db).signup_bonus == 10

    monkeypatch.setenv("DUB_BILLING_CONFIG", str(tmp_path / "khong-co.yaml"))
    get_settings.cache_clear()
    with session_scope() as db:
        pricing = credit_service.current_pricing(db)
    assert (pricing.signup_bonus, pricing.low_balance_threshold, pricing.source) == (10, 5, "default")


def test_pricing_reads_db_row(db_reset: Any) -> None:
    with session_scope() as db:
        assert credit_service.pricing_table_exists(db) is True
        pricing = credit_service.current_pricing(db)
    assert pricing.source == "db" and pricing.signup_bonus == 10 and pricing.version is not None


def test_register_without_pricing_table_uses_default(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from app.settings import get_settings

    monkeypatch.setattr(credit_service, "pricing_table_exists", lambda db: False)
    monkeypatch.setenv("DUB_BILLING_CONFIG", str(tmp_path / "khong-co.yaml"))
    get_settings.cache_clear()
    response = client.post(REGISTER, json=_body())
    assert response.status_code == 201
    assert response.json()["credits"]["balance"] == 10
