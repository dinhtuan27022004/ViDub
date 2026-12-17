"""Thanh toán phía người dùng: gói, đơn mua, xác nhận thanh toán thử, hoá đơn, webhook sandbox."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.billing.providers import sign_webhook
from app.core.timeutil import FakeClock
from app.db.models import Order
from app.db.session import session_scope
from app.settings import get_settings
from tests.billing_support import balance_of, entries_of, fund

Factory = Callable[..., Any]
PACKS = "/api/v1/billing/packs"
ORDERS = "/api/v1/billing/orders"
POPULAR = "pack_3p5r7t9v"
TRIAL = "pack_2d4f6h8k"
STUDENT = "pack_6k8m2p4r"
SECRET = "bi-mat-webhook-chi-dung-cho-test"


def _error(response: Any) -> str:
    return str(response.json()["error"]["code"])


def _order(client: TestClient, pack_id: str = POPULAR, method: str = "bank_qr", **headers: str) -> Any:
    return client.post(ORDERS, json={"pack_id": pack_id, "method": method}, headers=headers)


def test_packs_public(client: TestClient) -> None:
    response = client.get(PACKS)
    assert response.status_code == 200
    assert response.json() == {
        "packs": [
            {"id": TRIAL, "name": "Gói Dùng thử", "credits": 30, "price_vnd": 99000, "badge": None},
            {
                "id": POPULAR,
                "name": "Gói Phổ biến",
                "credits": 100,
                "price_vnd": 279000,
                "badge": "Tiết kiệm 15%",
            },
            {"id": "pack_4w6x8y0z", "name": "Gói Lớn", "credits": 300, "price_vnd": 749000, "badge": None},
        ],
        "pricing": {"credits_per_minute": 1, "signup_bonus": 10},
        "methods": ["bank_qr", "e_wallet", "card"],
        "simulated": True,
        "provider": "simulated",
    }


def test_create_order(
    client: TestClient, make_user: Factory, login_user: Factory, fake_clock: FakeClock
) -> None:
    owner = make_user()
    login_user(client, owner)
    response = _order(client)
    assert response.status_code == 201
    body = response.json()
    assert re.fullmatch(r"ord_[0-9a-z]{8}", body["id"])
    assert response.headers["location"] == f"/api/v1/billing/orders/{body['id']}"
    assert "idempotent-replayed" not in response.headers
    number = body["code"].removeprefix("GD-")
    assert body["code"] == f"GD-{int(number)}"
    assert body["status"] == "pending"
    assert body["pack"] == {"id": POPULAR, "name": "Gói Phổ biến"}
    assert (body["credits"], body["amount_vnd"], body["method"], body["provider"]) == (
        100,
        279000,
        "bank_qr",
        "simulated",
    )
    assert body["next_action"] == {
        "type": "qr",
        "qr_payload": f"LTV-DEMO|{body['code']}|279000",
        "transfer_note": f"GD{number}",
        "redirect_url": None,
        "qr_image_url": None,
        "bank_name": None,
        "account_number": None,
        "account_name": None,
    }
    created = fake_clock()
    assert body["created_at"] == created.strftime("%Y-%m-%dT%H:%M:%SZ")
    assert (body["paid_at"], body["ledger_entry_id"], body["balance_after"], body["invoice_no"]) == (
        None,
        None,
        None,
        None,
    )
    expires = fake_clock.advance(15 * 60)
    assert body["expires_at"] == expires.strftime("%Y-%m-%dT%H:%M:%SZ")
    assert entries_of(owner.id) == []  # tạo đơn chưa động tới sổ


def test_create_order_idempotency(client: TestClient, make_user: Factory, login_user: Factory) -> None:
    login_user(client, make_user())
    key = "9f1c2a7e-4b3d-4e8a-a1f0-6c2d8b5e7a31"
    first = _order(client, **{"Idempotency-Key": key})
    again = _order(client, **{"Idempotency-Key": key})
    assert again.status_code == 201
    assert again.headers["idempotent-replayed"] == "true"
    assert again.json() == first.json()
    mismatch = _order(client, TRIAL, **{"Idempotency-Key": key})
    assert mismatch.status_code == 422 and _error(mismatch) == "IDEMPOTENCY_KEY_MISMATCH"
    short = _order(client, **{"Idempotency-Key": "ngan"})
    assert short.status_code == 400


def test_create_order_errors(client: TestClient, make_user: Factory, login_user: Factory) -> None:
    login_user(client, make_user())
    missing = _order(client, "pack_zzzzzzzz")
    assert missing.status_code == 404 and _error(missing) == "PACK_NOT_FOUND"
    assert _error(_order(client, "khong-phai-id")) == "PACK_NOT_FOUND"
    inactive = _order(client, STUDENT)
    assert inactive.status_code == 409 and _error(inactive) == "PACK_INACTIVE"
    bad_method = _order(client, POPULAR, "tien_mat")
    assert bad_method.status_code == 400
    no_pack = client.post(ORDERS, json={"method": "bank_qr"})
    assert no_pack.status_code == 400


def test_new_order_expires_previous_pending(
    client: TestClient, make_user: Factory, login_user: Factory
) -> None:
    login_user(client, make_user())
    first = _order(client).json()
    second = _order(client, TRIAL, "card").json()
    assert client.get(f"{ORDERS}/{first['id']}").json()["status"] == "expired"
    current = client.get(f"{ORDERS}/{second['id']}").json()
    assert current["status"] == "pending" and current["next_action"] is not None


def test_order_rate_limit(
    client: TestClient, make_user: Factory, login_user: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ORDERS_USER_PER_HOUR", "2")
    get_settings.cache_clear()
    login_user(client, make_user())
    key = {"Idempotency-Key": "khoa-gioi-han-01"}
    assert _order(client, **key).status_code == 201
    assert _order(client).status_code == 201
    limited = _order(client)
    assert limited.status_code == 429 and _error(limited) == "RATE_LIMITED"
    assert int(limited.headers["retry-after"]) >= 1
    assert _order(client, **key).status_code == 201  # gửi lại cùng khoá không bị tính


def test_confirm_succeeded(client: TestClient, make_user: Factory, login_user: Factory) -> None:
    owner = make_user(display_name="Minh Anh")
    fund(owner.id, 12)
    login_user(client, owner)
    order = _order(client).json()
    response = client.post(f"{ORDERS}/{order['id']}/confirm", json={"outcome": "succeeded"})
    assert response.status_code == 200
    body = response.json()
    number = order["code"].removeprefix("GD-")
    assert body["status"] == "succeeded" and body["next_action"] is None
    assert body["balance_after"] == 112 and body["invoice_no"] == f"HĐ-{number}"
    assert body["ledger_entry_id"].startswith("led_") and body["paid_at"] is not None
    assert balance_of(owner.id) == 112
    purchase = entries_of(owner.id)[-1]
    assert (purchase["type"], purchase["amount"], purchase["key"], purchase["memo"]) == (
        "purchase",
        100,
        f"order:{order['id']}",
        "Mua Gói Phổ biến",
    )
    with session_scope() as db:
        saved = db.get(Order, order["id"])
        assert saved is not None
        assert saved.provider_ref == "SIM-" + order["id"].removeprefix("ord_").upper()
    again = client.post(f"{ORDERS}/{order['id']}/confirm", json={"outcome": "succeeded"})
    assert again.status_code == 200 and again.json() == body
    assert balance_of(owner.id) == 112
    other_outcome = client.post(f"{ORDERS}/{order['id']}/confirm", json={"outcome": "failed"})
    assert other_outcome.status_code == 409 and _error(other_outcome) == "ORDER_NOT_PENDING"
    assert client.get(f"{ORDERS}/{order['id']}").json() == body


def test_confirm_failed(client: TestClient, make_user: Factory, login_user: Factory) -> None:
    owner = make_user()
    login_user(client, owner)
    order = _order(client).json()
    response = client.post(f"{ORDERS}/{order['id']}/confirm", json={"outcome": "failed"})
    assert response.status_code == 200
    assert response.json()["status"] == "failed" and response.json()["ledger_entry_id"] is None
    with session_scope() as db:
        saved = db.get(Order, order["id"])
        assert saved is not None and saved.failure_reason == "Giả lập thanh toán thất bại"
    assert balance_of(owner.id) == 0
    late = client.post(f"{ORDERS}/{order['id']}/confirm", json={"outcome": "succeeded"})
    assert late.status_code == 409 and _error(late) == "ORDER_NOT_PENDING"


def test_confirm_expired(
    client: TestClient, make_user: Factory, login_user: Factory, fake_clock: FakeClock
) -> None:
    owner = make_user()
    login_user(client, owner)
    order = _order(client).json()
    fake_clock.advance(15 * 60 + 1)
    response = client.post(f"{ORDERS}/{order['id']}/confirm", json={"outcome": "succeeded"})
    assert response.status_code == 410 and _error(response) == "ORDER_EXPIRED"
    assert client.get(f"{ORDERS}/{order['id']}").json()["status"] == "expired"
    assert balance_of(owner.id) == 0


def test_get_order_expires_on_read(
    client: TestClient, make_user: Factory, login_user: Factory, fake_clock: FakeClock
) -> None:
    login_user(client, make_user())
    order = _order(client).json()
    fake_clock.advance(14 * 60)
    assert client.get(f"{ORDERS}/{order['id']}").json()["status"] == "pending"
    fake_clock.advance(60)
    body = client.get(f"{ORDERS}/{order['id']}").json()
    assert body["status"] == "expired" and body["next_action"] is None


def test_confirm_validation_and_ownership(
    client: TestClient, make_user: Factory, login_user: Factory
) -> None:
    login_user(client, make_user())
    order = _order(client).json()
    bad = client.post(f"{ORDERS}/{order['id']}/confirm", json={"outcome": "maybe"})
    assert bad.status_code == 400
    login_user(client, make_user())
    for response in (
        client.get(f"{ORDERS}/{order['id']}"),
        client.post(f"{ORDERS}/{order['id']}/confirm", json={"outcome": "succeeded"}),
        client.get(f"{ORDERS}/{order['id']}/invoice"),
        client.get(f"{ORDERS}/ord_zzzzzzzz"),
    ):
        assert response.status_code == 404 and _error(response) == "ORDER_NOT_FOUND"


def test_invoice(client: TestClient, make_user: Factory, login_user: Factory) -> None:
    owner = make_user(email="minhanh@example.com", display_name="Minh Anh")
    login_user(client, owner)
    order = _order(client, TRIAL).json()
    pending = client.get(f"{ORDERS}/{order['id']}/invoice")
    assert pending.status_code == 409 and _error(pending) == "INVOICE_NOT_AVAILABLE"
    confirmed = client.post(f"{ORDERS}/{order['id']}/confirm", json={"outcome": "succeeded"}).json()
    response = client.get(f"{ORDERS}/{order['id']}/invoice")
    assert response.status_code == 200
    body = response.json()
    assert body == {
        "invoice_no": confirmed["invoice_no"],
        "order_id": order["id"],
        "code": order["code"],
        "buyer": {"name": "Minh Anh", "email": "minhanh@example.com"},
        "pack_name": "Gói Dùng thử",
        "credits": 30,
        "amount_vnd": 99000,
        "method": "bank_qr",
        "paid_at": confirmed["paid_at"],
        "simulated": True,
        "note": "Hoá đơn minh hoạ của thanh toán thử, không phải hoá đơn thuế",
        "refunded_at": None,
    }
    page = client.get(f"{ORDERS}/{order['id']}/invoice", params={"format": "html"})
    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    assert "charset=utf-8" in page.headers["content-type"]
    text = page.text
    assert confirmed["invoice_no"] in text and "99.000đ" in text and "Minh Anh" in text
    assert "không phải hoá đơn thuế" in text and "Đã hoàn tiền" not in text
    assert client.get(f"{ORDERS}/{order['id']}/invoice", params={"format": "pdf"}).status_code == 400


def test_invoice_escapes_html(client: TestClient, make_user: Factory, login_user: Factory) -> None:
    owner = make_user(display_name="<script>alert(1)</script>")
    login_user(client, owner)
    order = _order(client, TRIAL).json()
    client.post(f"{ORDERS}/{order['id']}/confirm", json={"outcome": "succeeded"})
    text = client.get(f"{ORDERS}/{order['id']}/invoice", params={"format": "html"}).text
    assert "<script>" not in text and "&lt;script&gt;" in text


def test_webhook_disabled_for_simulated(client: TestClient) -> None:
    response = client.post("/api/v1/billing/webhook", content=b"{}")
    assert response.status_code == 404 and _error(response) == "NOT_FOUND"


# ---- Cổng sandbox ----
@pytest.fixture
def sandbox(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAYMENT_PROVIDER", "sandbox")
    monkeypatch.setenv("PAYMENT_WEBHOOK_SECRET", SECRET)
    get_settings.cache_clear()


def _webhook(
    client: TestClient, payload: dict[str, Any], *, secret: str = SECRET, at: int | None = None
) -> Any:
    body = json.dumps(payload).encode()
    signature = sign_webhook(secret, at if at is not None else int(time.time()), body)
    return client.post(
        "/api/v1/billing/webhook",
        content=body,
        headers={"X-Signature": signature, "Content-Type": "application/json"},
    )


def test_sandbox_webhook_flow(
    client: TestClient, make_user: Factory, login_user: Factory, sandbox: None
) -> None:
    owner = make_user()
    login_user(client, owner)
    assert client.get(PACKS).json()["simulated"] is False
    order = _order(client).json()
    assert order["provider"] == "sandbox" and order["next_action"]["qr_payload"].startswith("LTV-SBX|")
    disabled = client.post(f"{ORDERS}/{order['id']}/confirm", json={"outcome": "succeeded"})
    assert disabled.status_code == 404 and _error(disabled) == "SIMULATION_DISABLED"
    event = {
        "event_id": "evt_1a2b3c4d",
        "type": "payment.succeeded",
        "order_id": order["id"],
        "provider_ref": "SBX-1",
    }
    first = _webhook(client, event)
    assert first.status_code == 200 and first.json() == {"received": True, "success": True}
    duplicate = _webhook(client, event)
    assert duplicate.status_code == 200
    late_failure = _webhook(client, {**event, "event_id": "evt_2", "type": "payment.failed"})
    assert late_failure.status_code == 200
    assert balance_of(owner.id) == 100
    body = client.get(f"{ORDERS}/{order['id']}").json()
    assert body["status"] == "succeeded" and body["balance_after"] == 100
    unknown = _webhook(client, {**event, "event_id": "evt_3", "order_id": "ord_zzzzzzzz"})
    assert unknown.status_code == 200


def test_sandbox_webhook_failed_payment(
    client: TestClient, make_user: Factory, login_user: Factory, sandbox: None
) -> None:
    owner = make_user()
    login_user(client, owner)
    order = _order(client).json()
    response = _webhook(client, {"event_id": "evt_9", "type": "payment.failed", "order_id": order["id"]})
    assert response.status_code == 200
    assert client.get(f"{ORDERS}/{order['id']}").json()["status"] == "failed"
    assert balance_of(owner.id) == 0


def test_sandbox_webhook_rejects_bad_requests(client: TestClient, sandbox: None) -> None:
    event = {"event_id": "evt_1", "type": "payment.succeeded", "order_id": "ord_3x7m2k9q"}
    wrong_secret = _webhook(client, event, secret="sai-bi-mat")
    assert wrong_secret.status_code == 401 and _error(wrong_secret) == "WEBHOOK_SIGNATURE_INVALID"
    stale = _webhook(client, event, at=int(time.time()) - 301)
    assert stale.status_code == 401
    no_header = client.post("/api/v1/billing/webhook", content=json.dumps(event).encode())
    assert no_header.status_code == 401
    garbage = b"khong-phai-json"
    signed = client.post(
        "/api/v1/billing/webhook",
        content=garbage,
        headers={"X-Signature": sign_webhook(SECRET, int(time.time()), garbage)},
    )
    assert signed.status_code == 400 and _error(signed) == "VALIDATION_ERROR"
    wrong_type = _webhook(client, {**event, "type": "payment.unknown"})
    assert wrong_type.status_code == 400


def test_sandbox_webhook_without_secret(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAYMENT_PROVIDER", "sandbox")
    monkeypatch.delenv("PAYMENT_WEBHOOK_SECRET", raising=False)
    get_settings.cache_clear()
    response = _webhook(client, {"event_id": "e", "type": "payment.succeeded", "order_id": "ord_3x7m2k9q"})
    assert response.status_code == 401 and _error(response) == "WEBHOOK_SIGNATURE_INVALID"


def test_billing_routes_require_login(client: TestClient) -> None:
    assert client.post(ORDERS, json={"pack_id": POPULAR, "method": "bank_qr"}).status_code == 401
    assert client.get(f"{ORDERS}/ord_3x7m2k9q").status_code == 401
    assert client.get(PACKS).status_code == 200
