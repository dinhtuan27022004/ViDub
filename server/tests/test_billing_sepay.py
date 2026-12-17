"""Chuyển khoản thật qua SePay (docs/adr/1029): mã VietQR, webhook Apikey, ghép giao dịch với đơn."""

from __future__ import annotations

import itertools
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.billing.providers import order_code_in_text
from app.core.timeutil import FakeClock
from app.db.models import PaymentEvent
from app.db.session import session_scope
from app.settings import get_settings
from tests.billing_support import balance_of, entries_of

Factory = Callable[..., Any]
PACKS = "/api/v1/billing/packs"
ORDERS = "/api/v1/billing/orders"
WEBHOOK = "/api/v1/billing/webhook"
TRANSFERS = "/api/v1/admin/billing/bank-transfers"
TRANSACTIONS = "/api/v1/admin/billing/transactions"
STATS = "/api/v1/admin/stats"
POPULAR = "pack_3p5r7t9v"
API_KEY = "khoa-apikey-sepay-chi-dung-cho-test"
ACCOUNT = "0363000111"
_ids = itertools.count(92704)


@pytest.fixture
def sepay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAYMENT_PROVIDER", "sepay")
    monkeypatch.setenv("PAYMENT_WEBHOOK_SECRET", API_KEY)
    monkeypatch.setenv("SEPAY_BANK", "MBBank")
    monkeypatch.setenv("SEPAY_ACCOUNT_NUMBER", ACCOUNT)
    monkeypatch.setenv("SEPAY_ACCOUNT_NAME", "NGUYEN VAN A")
    get_settings.cache_clear()


def _error(response: Any) -> str:
    return str(response.json()["error"]["code"])


def _order(client: TestClient) -> dict[str, Any]:
    response = client.post(ORDERS, json={"pack_id": POPULAR, "method": "bank_qr"})
    assert response.status_code == 201, response.text
    return dict(response.json())


def _transfer(**change: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": next(_ids),
        "gateway": "MBBank",
        "transactionDate": "2026-12-05 11:08:33",
        "accountNumber": ACCOUNT,
        "subAccount": None,
        "code": None,
        "content": "NGUYEN VAN A chuyen tien",
        "transferType": "in",
        "transferAmount": 279000,
        "accumulated": 1279000,
        "referenceCode": "FT26339123456",
        "description": "",
    }
    body.update(change)
    return body


def _send(client: TestClient, body: dict[str, Any], *, key: str = API_KEY) -> Any:
    return client.post(WEBHOOK, json=body, headers={"Authorization": f"Apikey {key}"})


def test_order_code_in_text() -> None:
    assert order_code_in_text(None, "MBVCB.123.GD10567.CT tu NGUYEN VAN A") == "GD-10567"
    assert order_code_in_text("", "chuyentiengd10567") == "GD-10567"
    assert order_code_in_text("GD-42", "GD10567") == "GD-42"
    assert order_code_in_text("abc", "khong co ma", "") is None
    assert order_code_in_text("GD105670000000000") is None


def test_sepay_order_has_real_qr(
    client: TestClient, make_user: Factory, login_user: Factory, sepay: None
) -> None:
    login_user(client, make_user())
    packs = client.get(PACKS).json()
    assert packs["simulated"] is False and packs["methods"] == ["bank_qr"]
    order = _order(client)
    note = order["code"].replace("-", "")
    action = order["next_action"]
    assert order["provider"] == "sepay"
    assert action["type"] == "qr" and action["qr_payload"] is None and action["transfer_note"] == note
    assert action["qr_image_url"] == (
        f"https://vietqr.app/img?acc={ACCOUNT}&bank=MBBank&amount=279000&des={note}"
        "&template=compact&holder=NGUYEN+VAN+A"
    )
    assert (action["bank_name"], action["account_number"], action["account_name"]) == (
        "MBBank",
        ACCOUNT,
        "NGUYEN VAN A",
    )
    confirm = client.post(f"{ORDERS}/{order['id']}/confirm", json={"outcome": "succeeded"})
    assert confirm.status_code == 404 and _error(confirm) == "SIMULATION_DISABLED"


def test_sepay_transfer_credits_once(
    client: TestClient, make_user: Factory, login_user: Factory, sepay: None
) -> None:
    owner = make_user()
    login_user(client, owner)
    order = _order(client)
    note = order["code"].replace("-", "")
    body = _transfer(content=f"MBVCB.9.{note}.CT tu NGUYEN VAN A")
    first = _send(client, body)
    assert first.status_code == 200 and first.json() == {"received": True, "success": True}
    assert _send(client, body).status_code == 200  # SePay gửi lại cùng id
    again = _send(client, _transfer(content=note))  # chuyển hai lần cho một đơn
    assert again.status_code == 200
    assert balance_of(owner.id) == 100
    assert [e["type"] for e in entries_of(owner.id)].count("purchase") == 1
    current = client.get(f"{ORDERS}/{order['id']}").json()
    assert current["status"] == "succeeded" and current["balance_after"] == 100
    invoice = client.get(f"{ORDERS}/{order['id']}/invoice").json()
    assert invoice["simulated"] is False and "không phải hoá đơn thuế" in invoice["note"]


def test_sepay_uses_code_field(
    client: TestClient, make_user: Factory, login_user: Factory, sepay: None
) -> None:
    owner = make_user()
    login_user(client, owner)
    order = _order(client)
    _send(client, _transfer(code=order["code"].replace("-", ""), content="noi dung bi ngan hang cat"))
    assert balance_of(owner.id) == 100


def test_sepay_late_payment_still_credits(
    client: TestClient, make_user: Factory, login_user: Factory, sepay: None, fake_clock: FakeClock
) -> None:
    owner = make_user()
    login_user(client, owner)
    order = _order(client)
    fake_clock.advance(40 * 60)
    assert client.get(f"{ORDERS}/{order['id']}").json()["status"] == "expired"
    _send(client, _transfer(content=order["code"].replace("-", "")))
    assert client.get(f"{ORDERS}/{order['id']}").json()["status"] == "succeeded"
    assert balance_of(owner.id) == 100


def test_sepay_ignores_transfers_it_cannot_match(
    client: TestClient, make_user: Factory, login_user: Factory, sepay: None
) -> None:
    owner = make_user()
    login_user(client, owner)
    order = _order(client)
    note = order["code"].replace("-", "")
    ignored = [
        _transfer(content=note, transferAmount=200000),  # thiếu tiền
        _transfer(content=note, transferType="out"),
        _transfer(content=note, accountNumber="9999999999"),  # tài khoản khác
        _transfer(content="khong co ma don"),
        _transfer(content="GD999999999"),  # mã không có đơn
    ]
    for body in ignored:
        response = _send(client, body)
        assert response.status_code == 200 and response.json()["success"] is True
    assert balance_of(owner.id) == 0
    assert client.get(f"{ORDERS}/{order['id']}").json()["status"] == "pending"
    overpaid = _send(client, _transfer(content=note, transferAmount=300000))
    assert overpaid.status_code == 200 and balance_of(owner.id) == 100


def test_sepay_webhook_auth(client: TestClient, sepay: None) -> None:
    wrong = _send(client, _transfer(), key="sai-khoa")
    assert wrong.status_code == 401 and _error(wrong) == "WEBHOOK_SIGNATURE_INVALID"
    missing = client.post(WEBHOOK, json=_transfer())
    assert missing.status_code == 401
    bearer = client.post(WEBHOOK, json=_transfer(), headers={"Authorization": f"Bearer {API_KEY}"})
    assert bearer.status_code == 401
    garbage = client.post(WEBHOOK, content=b"khong-phai-json", headers={"Authorization": f"Apikey {API_KEY}"})
    assert garbage.status_code == 400 and _error(garbage) == "VALIDATION_ERROR"
    bad_body = _send(client, {"id": 1})
    assert bad_body.status_code == 400


def test_sepay_webhook_without_key(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAYMENT_PROVIDER", "sepay")
    monkeypatch.delenv("PAYMENT_WEBHOOK_SECRET", raising=False)
    get_settings.cache_clear()
    response = client.post(WEBHOOK, json=_transfer(), headers={"Authorization": "Apikey "})
    assert response.status_code == 401


def _events() -> list[tuple[str, str, int]]:
    with session_scope() as db:
        rows = db.execute(
            select(PaymentEvent.event_id, PaymentEvent.result, PaymentEvent.amount_vnd).order_by(
                PaymentEvent.created_at, PaymentEvent.id
            )
        ).all()
        return [(str(r[0]), str(r[1]), int(r[2])) for r in rows]


def test_sepay_records_every_incoming_transfer(
    client: TestClient, make_user: Factory, login_user: Factory, sepay: None
) -> None:
    owner = make_user()
    login_user(client, owner)
    order = _order(client)
    note = order["code"].replace("-", "")
    paid = _transfer(content=note)
    _send(client, paid)
    _send(client, paid)  # SePay gửi lại: không thêm dòng
    _send(client, _transfer(content=note))  # chuyển lần hai
    _send(client, _transfer(content="khong co ma", transferAmount=50000))
    _send(client, _transfer(content=note, transferType="out"))  # tiền ra: không ghi
    assert [(r, a) for _, r, a in _events()] == [
        ("credited", 279000),
        ("already_paid", 279000),
        ("no_code", 50000),
    ]
    assert _events()[0][0] == str(paid["id"])
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(PaymentEvent)) == 3
    assert balance_of(owner.id) == 100


def test_admin_bank_transfers_and_resolve(
    client: TestClient,
    make_user: Factory,
    login_user: Factory,
    make_admin: Factory,
    login_admin: Factory,
    sepay: None,
) -> None:
    owner = make_user()
    login_user(client, owner)
    order = _order(client)
    note = order["code"].replace("-", "")
    _send(client, _transfer(content=note, transferAmount=200000))  # thiếu tiền
    _send(client, _transfer(content=note))
    _send(client, _transfer(content="GD999999999", transferAmount=10000))
    login_admin(client, make_admin())
    body = client.get(TRANSFERS).json()
    assert body["summary"] == {
        "count": 3,
        "received_vnd": 489000,
        "credited_count": 1,
        "credited_vnd": 279000,
        "unmatched_count": 2,
        "unmatched_vnd": 210000,
    }
    assert [i["result"] for i in body["items"]] == ["unknown_order", "credited", "underpaid"]
    credited = body["items"][1]
    assert credited["order"]["code"] == order["code"] and credited["order"]["status"] == "succeeded"
    assert credited["order"]["user"]["id"] == owner.id
    unmatched = client.get(TRANSFERS, params={"unmatched": "true"}).json()
    assert [i["result"] for i in unmatched["items"]] == ["unknown_order", "underpaid"]
    target = unmatched["items"][1]["id"]
    resolved = client.post(f"{TRANSFERS}/{target}/resolve")
    assert resolved.status_code == 200
    assert resolved.json()["resolved_at"] is not None and resolved.json()["resolved_by"]
    again = client.post(f"{TRANSFERS}/{target}/resolve")
    assert again.json()["resolved_at"] == resolved.json()["resolved_at"]
    after = client.get(TRANSFERS).json()["summary"]
    assert (after["unmatched_count"], after["unmatched_vnd"]) == (1, 10000)
    assert client.post(f"{TRANSFERS}/pev_zzzzzzzz/resolve").status_code == 404
    bad = client.get(TRANSFERS, params={"from": "2026-12-10", "to": "2026-12-01"})
    assert bad.status_code == 400


def test_admin_revenue_counts_only_real_money(
    client: TestClient,
    make_user: Factory,
    login_user: Factory,
    make_admin: Factory,
    login_admin: Factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = make_user()
    login_user(client, owner)
    trial = client.post(ORDERS, json={"pack_id": "pack_2d4f6h8k", "method": "bank_qr"}).json()
    client.post(f"{ORDERS}/{trial['id']}/confirm", json={"outcome": "succeeded"})  # thanh toán thử 99.000đ
    login_admin(client, make_admin())
    assert client.get(TRANSACTIONS).json()["summary"]["revenue_vnd"] == 99000  # đang ở chế độ thử
    monkeypatch.setenv("PAYMENT_PROVIDER", "sepay")
    monkeypatch.setenv("PAYMENT_WEBHOOK_SECRET", API_KEY)
    monkeypatch.setenv("SEPAY_ACCOUNT_NUMBER", ACCOUNT)
    get_settings.cache_clear()
    order = _order(client)
    _send(client, _transfer(content=order["code"].replace("-", "")))
    listing = client.get(TRANSACTIONS).json()
    assert listing["summary"]["revenue_vnd"] == 279000
    assert listing["summary"]["succeeded"] == 1
    assert {(i["provider"], i["status"]) for i in listing["items"]} == {
        ("simulated", "succeeded"),
        ("sepay", "succeeded"),
    }
    real = next(i for i in listing["items"] if i["provider"] == "sepay")
    assert real["provider_ref"].startswith("SEPAY-") and real["paid_at"]
    only_sim = client.get(TRANSACTIONS, params={"provider": "simulated"}).json()["summary"]
    assert only_sim["revenue_vnd"] == 99000
    assert client.get(STATS).json()["tiles"]["revenue_this_month_vnd"] == 279000
    csv = client.get(TRANSACTIONS, params={"format": "csv"}).text
    assert csv.splitlines()[0].endswith("provider,provider_ref,paid_at")
