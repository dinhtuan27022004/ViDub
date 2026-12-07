"""Khu quản trị, trang Credit và giao dịch: gói, cài đặt giá, giao dịch (JSON, CSV), hoàn tiền."""

from __future__ import annotations

import csv
import io
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.timeutil import FakeClock
from app.db.models import AdminAuditLog, Order
from app.db.session import session_scope
from tests.billing_support import balance_of, entries_of, fund

Factory = Callable[..., Any]
ADMIN = "/api/v1/admin/billing"
ORDERS = "/api/v1/billing/orders"
TRIAL = "pack_2d4f6h8k"
POPULAR = "pack_3p5r7t9v"
LARGE = "pack_4w6x8y0z"
STUDENT = "pack_6k8m2p4r"


def _error(response: Any) -> str:
    return str(response.json()["error"]["code"])


def _audits(action: str) -> list[AdminAuditLog]:
    with session_scope() as db:
        rows = db.scalars(select(AdminAuditLog).where(AdminAuditLog.action == action)).all()
        for row in rows:
            db.expunge(row)
        return list(rows)


@pytest.fixture
def admin_account(make_admin: Factory) -> Any:
    return make_admin()


@pytest.fixture
def admin_client(client: TestClient, admin_account: Any, login_admin: Factory) -> TestClient:
    login_admin(client, admin_account)
    client.headers["X-Test-Admin"] = admin_account.id
    return client


def _buy(
    client: TestClient,
    login_user: Factory,
    account: Any,
    pack_id: str = TRIAL,
    outcome: str | None = "succeeded",
    method: str = "bank_qr",
) -> dict[str, Any]:
    """Người dùng mua gói qua API (đăng nhập bằng cookie người dùng, cookie quản trị giữ nguyên)."""
    login_user(client, account)
    order = client.post(ORDERS, json={"pack_id": pack_id, "method": method}).json()
    if outcome is not None:
        order = client.post(f"{ORDERS}/{order['id']}/confirm", json={"outcome": outcome}).json()
    return order


# ---- Gói ----
def test_list_packs(admin_client: TestClient, make_user: Factory, login_user: Factory) -> None:
    buyer = make_user()
    _buy(admin_client, login_user, buyer)
    _buy(admin_client, login_user, buyer, outcome="failed")
    response = admin_client.get(f"{ADMIN}/packs")
    assert response.status_code == 200
    packs = response.json()["packs"]
    assert [pack["id"] for pack in packs] == [TRIAL, POPULAR, LARGE, STUDENT]
    assert packs[0] == {
        "id": TRIAL,
        "name": "Gói Dùng thử",
        "credits": 30,
        "price_vnd": 99000,
        "badge": None,
        "is_active": True,
        "sort_order": 1,
        "orders_succeeded": 1,
    }
    assert packs[3]["is_active"] is False and packs[3]["orders_succeeded"] == 0


def test_create_pack(admin_client: TestClient) -> None:
    body = {"name": "Gói Gia đình", "credits": 500, "price_vnd": 1190000, "badge": "Mới", "is_active": False}
    response = admin_client.post(f"{ADMIN}/packs", json=body)
    assert response.status_code == 201
    created = response.json()
    assert created["id"].startswith("pack_") and created["sort_order"] == 5
    assert {key: created[key] for key in body} == body and created["orders_succeeded"] == 0
    audits = _audits("pack.create")
    assert len(audits) == 1 and audits[0].target == created["id"]
    assert audits[0].after is not None and audits[0].after["name"] == "Gói Gia đình"
    assert audits[0].actor_id == admin_client.headers["X-Test-Admin"]
    # Gói ngừng bán không lên trang công khai.
    public = admin_client.get("/api/v1/billing/packs").json()["packs"]
    assert created["id"] not in [pack["id"] for pack in public]


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"name": "gói dùng THỬ", "credits": 10, "price_vnd": 10000}, "name"),
        ({"name": "   ", "credits": 10, "price_vnd": 10000}, "name"),
        ({"name": "Gói X", "credits": 0, "price_vnd": 10000}, "credits"),
        ({"name": "Gói X", "credits": 10001, "price_vnd": 10000}, "credits"),
        ({"name": "Gói X", "credits": 10, "price_vnd": 999}, "price_vnd"),
    ],
)
def test_create_pack_validation(admin_client: TestClient, body: dict[str, Any], field: str) -> None:
    response = admin_client.post(f"{ADMIN}/packs", json=body)
    assert response.status_code == 400
    assert field in {item["field"] for item in response.json()["error"]["details"]["fields"]}


def test_update_pack(admin_client: TestClient, make_user: Factory, login_user: Factory) -> None:
    buyer = make_user()
    order = _buy(admin_client, login_user, buyer, POPULAR, outcome=None)
    response = admin_client.patch(f"{ADMIN}/packs/{POPULAR}", json={"is_active": False, "price_vnd": 299000})
    assert response.status_code == 200
    body = response.json()
    assert (body["is_active"], body["price_vnd"], body["name"]) == (False, 299000, "Gói Phổ biến")
    audits = _audits("pack.update")
    assert len(audits) == 1 and audits[0].target == POPULAR
    assert audits[0].before == {"is_active": True, "price_vnd": 279000}
    assert audits[0].after == {"is_active": False, "price_vnd": 299000}
    # Đơn đã tạo giữ giá đã chụp.
    with session_scope() as db:
        saved = db.get(Order, order["id"])
        assert saved is not None and saved.amount_vnd == 279000
    login_user(admin_client, buyer)
    assert _error(admin_client.post(ORDERS, json={"pack_id": POPULAR, "method": "card"})) == "PACK_INACTIVE"
    # Không đổi gì thì không ghi audit.
    same = admin_client.patch(f"{ADMIN}/packs/{POPULAR}", json={"is_active": False})
    assert same.status_code == 200 and len(_audits("pack.update")) == 1


def test_update_pack_errors(admin_client: TestClient) -> None:
    missing = admin_client.patch(f"{ADMIN}/packs/pack_zzzzzzzz", json={"is_active": False})
    assert missing.status_code == 404 and _error(missing) == "PACK_NOT_FOUND"
    assert _error(admin_client.patch(f"{ADMIN}/packs/khong-co", json={"is_active": True})) == "PACK_NOT_FOUND"
    duplicate = admin_client.patch(f"{ADMIN}/packs/{POPULAR}", json={"name": "GÓI LỚN"})
    assert duplicate.status_code == 400
    assert admin_client.patch(f"{ADMIN}/packs/{POPULAR}", json={}).status_code == 400
    assert admin_client.patch(f"{ADMIN}/packs/{POPULAR}", json={"credits": None}).status_code == 400
    renamed = admin_client.patch(f"{ADMIN}/packs/{POPULAR}", json={"name": "Gói phổ biến"})
    assert renamed.status_code == 200 and renamed.json()["name"] == "Gói phổ biến"


# ---- Cài đặt giá ----
def test_settings_get_and_put(admin_client: TestClient, make_user: Factory, login_user: Factory) -> None:
    response = admin_client.get(f"{ADMIN}/settings")
    assert response.status_code == 200
    current = response.json()
    assert {key: value for key, value in current.items() if key not in ("version", "updated_at")} == {
        "credits_per_minute": 1,
        "signup_bonus": 10,
        "extra_version": "half_price",
        "rerun_edited": "free",
        "credit_expiry": "none",
        "auto_refund_failed": True,
        "auto_refund_cancelled": True,
        "low_balance_threshold": 5,
        "order_expiry_minutes": 15,
    }
    update = {
        **{key: value for key, value in current.items() if key != "updated_at"},
        "credits_per_minute": 2,
        "extra_version": "same_as_new",
        "rerun_edited": "full_price",
        "credit_expiry": "12_months",
        "order_expiry_minutes": 30,
    }
    saved = admin_client.put(f"{ADMIN}/settings", json=update)
    assert saved.status_code == 200
    body = saved.json()
    assert body["version"] == current["version"] + 1
    assert (
        body["credits_per_minute"],
        body["extra_version"],
        body["rerun_edited"],
        body["credit_expiry"],
    ) == (
        2,
        "same_as_new",
        "full_price",
        "12_months",
    )
    assert admin_client.get(f"{ADMIN}/settings").json() == body
    audits = _audits("pricing.update")
    assert len(audits) == 1
    assert audits[0].before is not None and audits[0].before["credits_per_minute"] == 1
    assert audits[0].after is not None and audits[0].after["version"] == body["version"]
    # Giá mới áp cho báo giá và đơn tạo sau đó.
    buyer = make_user()
    login_user(admin_client, buyer)
    assert admin_client.get("/api/v1/credits/estimate", params={"duration": 312.48}).json()["credits"] == 12
    assert admin_client.get("/api/v1/billing/packs").json()["pricing"]["credits_per_minute"] == 2

    stale = admin_client.put(f"{ADMIN}/settings", json=update)
    assert stale.status_code == 409 and _error(stale) == "VERSION_CONFLICT"
    assert stale.json()["error"]["details"]["current"] == body


@pytest.mark.parametrize(
    "change",
    [
        {"credits_per_minute": 0},
        {"credits_per_minute": 21},
        {"signup_bonus": 501},
        {"low_balance_threshold": 101},
        {"order_expiry_minutes": 4},
        {"order_expiry_minutes": 61},
        {"extra_version": "double"},
        {"rerun_edited": "half"},
        {"credit_expiry": "3_months"},
    ],
)
def test_settings_validation(admin_client: TestClient, change: dict[str, Any]) -> None:
    current = admin_client.get(f"{ADMIN}/settings").json()
    body = {**{key: value for key, value in current.items() if key != "updated_at"}, **change}
    response = admin_client.put(f"{ADMIN}/settings", json=body)
    assert response.status_code == 400 and _error(response) == "VALIDATION_ERROR"


def test_order_expiry_follows_settings(
    admin_client: TestClient, make_user: Factory, login_user: Factory, fake_clock: FakeClock
) -> None:
    current = admin_client.get(f"{ADMIN}/settings").json()
    body = {
        **{key: value for key, value in current.items() if key != "updated_at"},
        "order_expiry_minutes": 5,
    }
    assert admin_client.put(f"{ADMIN}/settings", json=body).status_code == 200
    order = _buy(admin_client, login_user, make_user(), outcome=None)
    fake_clock.advance(5 * 60)
    assert admin_client.get(f"{ORDERS}/{order['id']}").json()["status"] == "expired"


# ---- Giao dịch ----
@pytest.fixture
def october(
    admin_client: TestClient,
    admin_account: Any,
    make_user: Factory,
    login_user: Factory,
    login_admin: Factory,
    fake_clock: FakeClock,
) -> dict[str, Any]:
    """Vài đơn trong tháng 10 và một đơn tháng 9 (giờ Việt Nam)."""
    minh_anh = make_user("minhanh@example.com", display_name="Minh Anh")
    thu_ha = make_user("thuha@example.com", display_name="Lê Thu Hà")
    fake_clock.set(datetime(2026, 9, 30, 16, 30, tzinfo=UTC))  # 23:30 ngày 30/09 giờ Việt Nam
    september = _buy(admin_client, login_user, minh_anh)
    fake_clock.set(datetime(2026, 10, 3, 2, 14, 31, tzinfo=UTC))
    trial = _buy(admin_client, login_user, minh_anh)
    fake_clock.set(datetime(2026, 10, 4, 2, 0, tzinfo=UTC))
    popular = _buy(admin_client, login_user, thu_ha, POPULAR, method="card")
    fake_clock.set(datetime(2026, 10, 5, 2, 0, tzinfo=UTC))
    failed = _buy(admin_client, login_user, thu_ha, outcome="failed", method="e_wallet")
    fake_clock.set(datetime(2026, 10, 8, 14, 35, 10, tzinfo=UTC))
    pending = _buy(admin_client, login_user, minh_anh, LARGE, outcome=None)
    login_admin(admin_client, admin_account)  # phiên quản trị ký theo đồng hồ giả
    return {
        "september": september,
        "trial": trial,
        "popular": popular,
        "failed": failed,
        "pending": pending,
        "minh_anh": minh_anh,
        "thu_ha": thu_ha,
    }


def test_transactions_summary_and_filters(admin_client: TestClient, october: dict[str, Any]) -> None:
    response = admin_client.get(f"{ADMIN}/transactions", params={"from": "2026-10-01", "to": "2026-10-31"})
    assert response.status_code == 200
    body = response.json()
    assert body["summary"] == {
        "total": 4,
        "succeeded": 2,
        "pending": 1,
        "failed": 1,
        "expired": 0,
        "refunded": 0,
        "revenue_vnd": 99000 + 279000,
        "success_rate": 0.5,
    }
    assert [item["id"] for item in body["items"]] == [
        october["pending"]["id"],
        october["failed"]["id"],
        october["popular"]["id"],
        october["trial"]["id"],
    ]
    assert body["total"] == 4 and (body["page"], body["page_size"]) == (1, 20)
    trial = body["items"][3]
    assert trial == {
        "id": october["trial"]["id"],
        "code": october["trial"]["code"],
        "invoice_no": october["trial"]["invoice_no"],
        "user": {"id": october["minh_anh"].id, "display_name": "Minh Anh"},
        "pack_name": "Gói Dùng thử",
        "amount_vnd": 99000,
        "method": "bank_qr",
        "status": "succeeded",
        "created_at": "2026-10-03T02:14:31Z",
        "provider": "simulated",
        "provider_ref": trial["provider_ref"],
        "paid_at": "2026-10-03T02:14:31Z",
    }
    assert trial["provider_ref"].startswith("SIM-")
    # summary không theo status, items và total thì có.
    only_ok = admin_client.get(
        f"{ADMIN}/transactions", params={"from": "2026-10-01", "to": "2026-10-31", "status": "succeeded"}
    ).json()
    assert only_ok["summary"]["total"] == 4 and only_ok["total"] == 2
    by_method = admin_client.get(f"{ADMIN}/transactions", params={"method": "card"}).json()
    assert [item["id"] for item in by_method["items"]] == [october["popular"]["id"]]
    by_user = admin_client.get(f"{ADMIN}/transactions", params={"user_id": october["thu_ha"].id}).json()
    assert by_user["summary"]["total"] == 2
    by_pack = admin_client.get(f"{ADMIN}/transactions", params={"pack_id": TRIAL}).json()
    assert by_pack["total"] == 3
    september = admin_client.get(
        f"{ADMIN}/transactions", params={"from": "2026-09-30", "to": "2026-09-30"}
    ).json()
    assert [item["id"] for item in september["items"]] == [october["september"]["id"]]
    paged = admin_client.get(f"{ADMIN}/transactions", params={"page": 2, "page_size": 2}).json()
    assert paged["total"] == 5 and len(paged["items"]) == 2


@pytest.mark.parametrize(
    ("q", "key"),
    [("thuha@EXAMPLE", "thu_ha"), ("minh anh", "minh_anh"), ("gd-", "all")],
)
def test_transactions_search(admin_client: TestClient, october: dict[str, Any], q: str, key: str) -> None:
    body = admin_client.get(f"{ADMIN}/transactions", params={"q": q}).json()
    if key == "all":
        assert body["total"] == 5
    else:
        assert {item["user"]["id"] for item in body["items"]} == {october[key].id}
    code = october["popular"]["code"]
    by_code = admin_client.get(f"{ADMIN}/transactions", params={"q": code.lower()}).json()
    assert [item["id"] for item in by_code["items"]] == [october["popular"]["id"]]
    invoice = admin_client.get(f"{ADMIN}/transactions", params={"q": october["trial"]["invoice_no"]}).json()
    assert [item["id"] for item in invoice["items"]] == [october["trial"]["id"]]
    assert admin_client.get(f"{ADMIN}/transactions", params={"q": "100%_"}).json()["total"] == 0


def test_transactions_expire_stale_orders(
    admin_client: TestClient, october: dict[str, Any], fake_clock: FakeClock
) -> None:
    fake_clock.advance(16 * 60)
    summary = admin_client.get(f"{ADMIN}/transactions").json()["summary"]
    assert (summary["pending"], summary["expired"]) == (0, 1)


def test_transactions_csv(admin_client: TestClient, october: dict[str, Any]) -> None:
    response = admin_client.get(
        f"{ADMIN}/transactions", params={"format": "csv", "from": "2026-10-01", "to": "2026-10-31"}
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["content-disposition"] == "attachment; filename=giao-dich-2026-10.csv"
    raw = response.content.decode("utf-8")
    assert raw.startswith("﻿")
    rows = list(csv.reader(io.StringIO(raw.removeprefix("﻿"))))
    assert rows[0] == [
        "code",
        "invoice_no",
        "email",
        "pack",
        "credits",
        "amount_vnd",
        "method",
        "status",
        "created_at",
        "provider",
        "provider_ref",
        "paid_at",
    ]
    assert len(rows) == 5
    trial = rows[4]
    assert trial == [
        october["trial"]["code"],
        october["trial"]["invoice_no"],
        "minhanh@example.com",
        "Gói Dùng thử",
        "30",
        "99000",
        "bank_qr",
        "succeeded",
        "2026-10-03T02:14:31Z",
        "simulated",
        trial[10],
        "2026-10-03T02:14:31Z",
    ]
    assert trial[10].startswith("SIM-")
    assert "\r\n" in raw


def test_transactions_validation(admin_client: TestClient) -> None:
    for params in (
        {"status": "paid"},
        {"method": "cash"},
        {"format": "xlsx"},
        {"from": "2026-10-09", "to": "2026-10-01"},
    ):
        response = admin_client.get(f"{ADMIN}/transactions", params=params)
        assert response.status_code == 400, params


# ---- Hoàn tiền ----
def test_refund(admin_client: TestClient, make_user: Factory, login_user: Factory) -> None:
    buyer = make_user(display_name="Nguyễn Hoàng Nam")
    fund(buyer.id, 10)
    order = _buy(admin_client, login_user, buyer, LARGE)
    assert balance_of(buyer.id) == 310
    response = admin_client.post(f"{ADMIN}/transactions/{order['id']}/refund")
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == order["id"] and body["status"] == "refunded" and body["refunded_at"].endswith("Z")
    entry = body["reversal_entry"]
    assert (entry["type"], entry["amount"], entry["balance_after"]) == ("purchase_reversal", -300, 10)
    assert balance_of(buyer.id) == 10
    last = entries_of(buyer.id)[-1]
    assert (
        last["key"] == f"reversal:{order['id']}" and last["admin_id"] == admin_client.headers["X-Test-Admin"]
    )
    audits = _audits("order.refund")
    assert len(audits) == 1 and audits[0].target == order["id"] and audits[0].ledger_id == entry["id"]
    assert audits[0].reason is None and audits[0].target_user_id == buyer.id
    again = admin_client.post(f"{ADMIN}/transactions/{order['id']}/refund")
    assert again.status_code == 200 and again.json() == body
    assert balance_of(buyer.id) == 10 and len(_audits("order.refund")) == 1
    # Hoá đơn vẫn xuất được, ghi thêm "Đã hoàn tiền".
    login_user(admin_client, buyer)
    invoice = admin_client.get(f"{ORDERS}/{order['id']}/invoice").json()
    assert invoice["refunded_at"] == body["refunded_at"]
    page = admin_client.get(f"{ORDERS}/{order['id']}/invoice", params={"format": "html"}).text
    assert "Đã hoàn tiền" in page
    order_view = admin_client.get(f"{ORDERS}/{order['id']}").json()
    assert order_view["status"] == "refunded"
    ledger = admin_client.get("/api/v1/credits/ledger", params={"category": "adjustment"}).json()
    assert (
        ledger["items"][0]["type"] == "purchase_reversal"
        and ledger["items"][0]["description"] == "Hoàn tiền Gói Lớn"
    )


def test_refund_errors(admin_client: TestClient, make_user: Factory, login_user: Factory) -> None:
    buyer = make_user()
    pending = _buy(admin_client, login_user, buyer, outcome=None)
    not_ok = admin_client.post(f"{ADMIN}/transactions/{pending['id']}/refund")
    assert not_ok.status_code == 409 and _error(not_ok) == "ORDER_NOT_REFUNDABLE"
    for order_id in ("ord_zzzzzzzz", "khong-co"):
        missing = admin_client.post(f"{ADMIN}/transactions/{order_id}/refund")
        assert missing.status_code == 404 and _error(missing) == "ORDER_NOT_FOUND"
    spender = make_user()
    order = _buy(admin_client, login_user, spender)  # 30 credit
    with session_scope() as db:
        from app.credits import service as credits
        from app.ids import SYSTEM_USER_ID

        credits.adjust(
            db,
            user_id=spender.id,
            admin_id=SYSTEM_USER_ID,
            amount=-25,
            reason="Đã dùng gần hết",
            idempotency_key="k1",
        )
    short = admin_client.post(f"{ADMIN}/transactions/{order['id']}/refund")
    assert short.status_code == 422 and _error(short) == "ADJUSTMENT_EXCEEDS_BALANCE"
    with session_scope() as db:
        saved = db.get(Order, order["id"])
        assert saved is not None and saved.status == "succeeded"


def test_admin_billing_requires_admin(client: TestClient, make_user: Factory, login_user: Factory) -> None:
    assert client.get(f"{ADMIN}/packs").status_code == 401
    login_user(client, make_user())
    for method, path in (
        ("GET", f"{ADMIN}/packs"),
        ("GET", f"{ADMIN}/settings"),
        ("GET", f"{ADMIN}/transactions"),
        ("POST", f"{ADMIN}/transactions/ord_3x7m2k9q/refund"),
    ):
        response = client.request(method, path)
        assert response.status_code == 403, path
