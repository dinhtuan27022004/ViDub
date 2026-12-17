"""Hợp đồng HTTP của nhóm tài khoản, tiền và quản trị (contract-1, ADR 0600).

Kiểm những gì không đổi khi phần nghiệp vụ được viết xong: phương thức, đường dẫn, mã thành công,
response_model; ví dụ trong Hợp đồng API đọc được bằng schema (đúng tên trường); kiểm tra dữ liệu và quyền
chạy trước handler; NotImplementedError đổi thành 501 NOT_IMPLEMENTED.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.routes import iter_api_routes
from app.main import create_app
from app.schemas.admin import (
    AdminLoginResponse,
    AdminMeResponse,
    AdminPacksResponse,
    AdminStatsResponse,
    AdminUserDetailResponse,
    AdminUserPage,
    BankTransfersResponse,
    CreditAdjustResponse,
    PricingSettingsResponse,
    PricingSettingsUpdate,
    RefundResponse,
    TransactionsResponse,
    UserLockStateResponse,
)
from app.schemas.billing import InvoiceResponse, OrderResponse, PacksResponse
from app.schemas.credits import CreditEstimateResponse, CreditsBalanceResponse, LedgerPage
from app.schemas.me import DashboardResponse

# (method, path) -> (mã thành công, tên response_model hoặc None)
CONTRACT: dict[tuple[str, str], tuple[int, str | None]] = {
    ("GET", "/api/v1/me/dashboard"): (200, "DashboardResponse"),
    ("GET", "/api/v1/credits/balance"): (200, "CreditsBalanceResponse"),
    ("GET", "/api/v1/credits/ledger"): (200, "Page[LedgerItem]"),
    ("GET", "/api/v1/credits/estimate"): (200, "CreditEstimateResponse"),
    ("GET", "/api/v1/billing/packs"): (200, "PacksResponse"),
    ("POST", "/api/v1/billing/orders"): (201, "OrderResponse"),
    ("GET", "/api/v1/billing/orders/{order_id}"): (200, "OrderResponse"),
    ("POST", "/api/v1/billing/orders/{order_id}/confirm"): (200, "OrderResponse"),
    ("GET", "/api/v1/billing/orders/{order_id}/invoice"): (200, "InvoiceResponse"),
    ("POST", "/api/v1/billing/webhook"): (200, "WebhookAck"),
    ("POST", "/api/v1/admin/auth/login"): (200, "AdminLoginResponse"),
    ("POST", "/api/v1/admin/auth/logout"): (204, None),
    ("GET", "/api/v1/admin/auth/me"): (200, "AdminMeResponse"),
    ("GET", "/api/v1/admin/stats"): (200, "AdminStatsResponse"),
    ("GET", "/api/v1/admin/users"): (200, "Page[AdminUserListItem]"),
    ("GET", "/api/v1/admin/users/{user_id}"): (200, "AdminUserDetailResponse"),
    ("GET", "/api/v1/admin/users/{user_id}/ledger"): (200, "Page[AdminLedgerItem]"),
    ("POST", "/api/v1/admin/users/{user_id}/credits"): (201, "CreditAdjustResponse"),
    ("POST", "/api/v1/admin/users/{user_id}/lock"): (200, "UserLockStateResponse"),
    ("POST", "/api/v1/admin/users/{user_id}/unlock"): (200, "UserLockStateResponse"),
    ("GET", "/api/v1/admin/jobs"): (200, "Page[AdminJobItem]"),
    ("GET", "/api/v1/admin/billing/packs"): (200, "AdminPacksResponse"),
    ("POST", "/api/v1/admin/billing/packs"): (201, "AdminPack"),
    ("PATCH", "/api/v1/admin/billing/packs/{pack_id}"): (200, "AdminPack"),
    ("GET", "/api/v1/admin/billing/settings"): (200, "PricingSettingsResponse"),
    ("PUT", "/api/v1/admin/billing/settings"): (200, "PricingSettingsResponse"),
    ("GET", "/api/v1/admin/billing/transactions"): (200, "TransactionsResponse"),
    ("POST", "/api/v1/admin/billing/transactions/{order_id}/refund"): (200, "RefundResponse"),
    ("GET", "/api/v1/admin/billing/bank-transfers"): (200, "BankTransfersResponse"),
    ("POST", "/api/v1/admin/billing/bank-transfers/{event_id}/resolve"): (200, "BankTransferItem"),
}


@pytest.fixture(scope="module")
def real_app() -> FastAPI:
    return create_app()


def test_routes_match_contract(real_app: FastAPI) -> None:
    found: dict[tuple[str, str], tuple[int, str | None]] = {}
    for route in iter_api_routes(real_app):
        for method in route.methods - {"HEAD"}:
            key = (method, route.path)
            if key in CONTRACT:
                model = route.original.response_model
                name = getattr(model, "__name__", None) if model is not None else None
                found[key] = (route.original.status_code or 200, name)
    assert found == CONTRACT


def test_admin_routes_live_in_package(real_app: FastAPI) -> None:
    modules = {
        route.endpoint.__module__
        for route in iter_api_routes(real_app)
        if route.path.startswith("/api/v1/admin/") and not route.path.startswith("/api/v1/admin/eval/")
    }
    assert modules == {"app.routers.admin.auth", "app.routers.admin.users", "app.routers.admin.billing"}


# ---- Ví dụ của Hợp đồng API đọc được bằng schema ----
SPEC_EXAMPLES: list[tuple[type[BaseModel], dict[str, Any]]] = [
    (
        DashboardResponse,
        {
            "balance": 12,
            "held": {"credits": 5, "jobs": 2},
            "usage_by_day": [{"date": "2026-10-01", "credits": 0}, {"date": "2026-10-02", "credits": 2}],
            "usage_total": 2,
            "status_counts": {
                "queued": 0,
                "running": 1,
                "awaiting_speakers": 1,
                "awaiting_review": 0,
                "completed": 4,
                "failed": 1,
                "cancelled": 2,
            },
            "total_jobs": 9,
            "recent_jobs": [
                {
                    "id": "job_5r8t2w6y",
                    "title": "Trailer mới",
                    "status": "failed",
                    "duration": 270.0,
                    "current_stage": None,
                    "error_code": "TTS_FAILED",
                    "thumbnail_url": "/api/v1/jobs/job_5r8t2w6y/outputs/thumbnail",
                    "created_at": "2026-10-06T03:05:00Z",
                }
            ],
        },
    ),
    (
        CreditsBalanceResponse,
        {
            "balance": 12,
            "held": 5,
            "minutes_available": 12,
            "credits_per_minute": 1,
            "low_balance": False,
            "low_balance_threshold": 5,
        },
    ),
    (
        LedgerPage,
        {
            "items": [
                {
                    "id": "led_6c7d8e9f",
                    "category": "refund",
                    "type": "release",
                    "amount": 5,
                    "balance_after": 35,
                    "hold_status": None,
                    "description": "Hoàn credit “Trailer mới” gặp sự cố",
                    "job": {"id": "job_5r8t2w6y", "title": "Trailer mới", "run_no": 1},
                    "order_id": None,
                    "reason": None,
                    "created_at": "2026-10-06T03:19:00Z",
                }
            ],
            "page": 1,
            "page_size": 20,
            "total": 3,
        },
    ),
    (
        CreditEstimateResponse,
        {
            "kind": "new_version",
            "duration": 312.48,
            "minutes": 6,
            "credits_per_minute": 1,
            "credits": 6,
            "free": False,
            "balance": 12,
            "enough": True,
            "shortfall": 0,
            "balance_after": 6,
            "suggested_pack_id": None,
        },
    ),
    (
        PacksResponse,
        {
            "packs": [
                {
                    "id": "pack_2d4f6h8k",
                    "name": "Gói Dùng thử",
                    "credits": 30,
                    "price_vnd": 99000,
                    "badge": None,
                },
                {
                    "id": "pack_3p5r7t9v",
                    "name": "Gói Phổ biến",
                    "credits": 100,
                    "price_vnd": 279000,
                    "badge": "Tiết kiệm 15%",
                },
            ],
            "pricing": {"credits_per_minute": 1, "signup_bonus": 10},
            "methods": ["bank_qr", "e_wallet", "card"],
            "simulated": True,
            "provider": "simulated",
        },
    ),
    (
        OrderResponse,
        {
            "id": "ord_3x7m2k9q",
            "code": "GD-10567",
            "status": "pending",
            "pack": {"id": "pack_3p5r7t9v", "name": "Gói Phổ biến"},
            "credits": 100,
            "amount_vnd": 279000,
            "method": "bank_qr",
            "provider": "simulated",
            "next_action": {
                "type": "qr",
                "qr_payload": "LTV-DEMO|GD-10567|279000",
                "transfer_note": "GD10567",
            },
            "created_at": "2026-10-08T14:35:10Z",
            "expires_at": "2026-10-08T14:50:10Z",
            "paid_at": None,
        },
    ),
    (
        InvoiceResponse,
        {
            "invoice_no": "HĐ-10507",
            "order_id": "ord_8c4v6b2n",
            "code": "GD-10507",
            "buyer": {"name": "Minh Anh", "email": "minhanh@example.com"},
            "pack_name": "Gói Dùng thử",
            "credits": 30,
            "amount_vnd": 99000,
            "method": "bank_qr",
            "paid_at": "2026-10-03T02:15:00Z",
            "simulated": True,
            "note": "Hoá đơn minh hoạ của thanh toán thử, không phải hoá đơn thuế",
        },
    ),
    (
        AdminLoginResponse,
        {
            "user": {
                "id": "usr_9q2w7e4r",
                "email": "quantri@example.com",
                "display_name": "Quản trị viên",
                "role": "admin",
            },
            "expires_at": "2026-10-08T22:32:20Z",
        },
    ),
    (
        AdminMeResponse,
        {
            "user": {"id": "usr_9q2w7e4r", "display_name": "Quản trị viên", "role": "admin"},
            "expires_at": "2026-10-08T22:32:20Z",
        },
    ),
    (
        AdminStatsResponse,
        {
            "timezone": "Asia/Ho_Chi_Minh",
            "generated_at": "2026-10-08T14:32:20Z",
            "tiles": {
                "users_total": 248,
                "users_new_this_week": 31,
                "jobs_today": 42,
                "credits_used_this_month": 3120,
                "revenue_this_month_vnd": 8640000,
                "jobs_failed_24h": 2,
            },
            "credits_used_daily": [{"date": "2026-09-25", "credits": 236}],
            "queue": {
                "running": 1,
                "queued": 3,
                "awaiting_speakers": 3,
                "awaiting_review": 4,
                "summary": "1 video đang xử lý, 3 video đang xếp hàng",
            },
            "recent_orders": [
                {
                    "id": "ord_5h8j2k4m",
                    "user": "Lê Thu Hà",
                    "pack_name": "Gói Dùng thử",
                    "amount_vnd": 99000,
                    "status": "pending",
                }
            ],
            "incidents": [
                {
                    "job_id": "job_9w3e5r7t",
                    "title": "phong_su_bien",
                    "user": "Trần Quốc Bảo",
                    "error_code": "GPU_OUT_OF_MEMORY",
                    "refunded_credits": 4,
                }
            ],
        },
    ),
    (
        AdminUserPage,
        {
            "items": [
                {
                    "id": "usr_4k8m2q7x",
                    "display_name": "Minh Anh",
                    "email": "minhanh@example.com",
                    "role": "user",
                    "status": "active",
                    "balance": 12,
                    "held": 5,
                    "jobs": 9,
                    "created_at": "2026-10-01T02:14:09Z",
                    "last_active_at": "2026-10-08T14:30:12Z",
                }
            ],
            "page": 1,
            "page_size": 20,
            "total": 1,
        },
    ),
    (
        AdminUserDetailResponse,
        {
            "user": {
                "id": "usr_4k8m2q7x",
                "display_name": "Minh Anh",
                "email": "minhanh@example.com",
                "role": "user",
                "status": "active",
                "lock": None,
                "created_at": "2026-10-01T02:14:09Z",
                "last_active_at": None,
            },
            "credits": {"balance": 12, "held": 5, "bonus": 10, "purchased": 30, "adjusted": 0, "charged": 23},
            "jobs": {"total": 9, "completed": 4, "failed": 1, "cancelled": 2, "in_progress": 2},
            "recent_jobs": [
                {
                    "id": "job_4n8w2c5r",
                    "title": "Phim mẫu 01",
                    "status": "completed",
                    "runs": 3,
                    "credits_spent": 18,
                },
                {
                    "id": "job_5r8t2w6y",
                    "title": "Trailer mới",
                    "status": "failed",
                    "runs": 1,
                    "credits_spent": 0,
                    "error_code": "TTS_FAILED",
                },
            ],
        },
    ),
    (
        CreditAdjustResponse,
        {
            "entry": {
                "id": "led_5w7y9a2c",
                "type": "adjust",
                "amount": 10,
                "balance_after": 122,
                "reason": "Bù video phong_su_bien lỗi máy",
                "actor": {"id": "usr_9q2w7e4r", "display_name": "Quản trị viên"},
            },
            "user_id": "usr_2b7q4c9k",
            "balance_before": 112,
            "balance": 122,
        },
    ),
    (
        UserLockStateResponse,
        {
            "id": "usr_8g4k2y6p",
            "status": "locked",
            "lock": {
                "locked_at": "2026-10-08T10:02:11Z",
                "reason": "Kiểm tra giao dịch bất thường",
                "locked_by": {"id": "usr_9q2w7e4r", "display_name": "Quản trị viên"},
            },
            "balance": 3,
        },
    ),
    (
        AdminPacksResponse,
        {
            "packs": [
                {
                    "id": "pack_6k8m2p4r",
                    "name": "Gói Sinh viên",
                    "credits": 50,
                    "price_vnd": 129000,
                    "badge": None,
                    "is_active": False,
                    "sort_order": 4,
                    "orders_succeeded": 0,
                }
            ]
        },
    ),
    (
        PricingSettingsResponse,
        {
            "version": 3,
            "credits_per_minute": 1,
            "signup_bonus": 10,
            "extra_version": "same_as_new",
            "rerun_edited": "free",
            "credit_expiry": "none",
            "auto_refund_failed": True,
            "auto_refund_cancelled": True,
            "low_balance_threshold": 5,
            "order_expiry_minutes": 15,
            "updated_at": "2026-10-01T00:00:00Z",
        },
    ),
    (
        PricingSettingsUpdate,
        {
            "version": 3,
            "credits_per_minute": 2,
            "signup_bonus": 10,
            "extra_version": "half_price",
            "rerun_edited": "free",
            "credit_expiry": "none",
            "auto_refund_failed": True,
            "auto_refund_cancelled": True,
            "low_balance_threshold": 5,
            "order_expiry_minutes": 15,
        },
    ),
    (
        TransactionsResponse,
        {
            "summary": {
                "total": 66,
                "succeeded": 60,
                "pending": 1,
                "failed": 3,
                "expired": 0,
                "refunded": 2,
                "revenue_vnd": 8640000,
                "success_rate": 0.91,
            },
            "items": [
                {
                    "id": "ord_8c4v6b2n",
                    "code": "GD-10507",
                    "invoice_no": "HĐ-10507",
                    "user": {"id": "usr_4k8m2q7x", "display_name": "Minh Anh"},
                    "pack_name": "Gói Dùng thử",
                    "amount_vnd": 99000,
                    "method": "bank_qr",
                    "status": "succeeded",
                    "created_at": "2026-10-03T02:14:31Z",
                    "provider": "sepay",
                    "provider_ref": "SEPAY-92704",
                    "paid_at": "2026-10-03T02:15:00Z",
                }
            ],
            "page": 1,
            "page_size": 20,
            "total": 60,
        },
    ),
    (
        BankTransfersResponse,
        {
            "summary": {
                "count": 12,
                "received_vnd": 3348000,
                "credited_count": 11,
                "credited_vnd": 3069000,
                "unmatched_count": 1,
                "unmatched_vnd": 279000,
            },
            "items": [
                {
                    "id": "pev_4k8m2q7x",
                    "event_id": "92704",
                    "amount_vnd": 279000,
                    "content": "NGUYEN VAN A chuyen tien GD10567",
                    "reference_code": "FT26339123456",
                    "transferred_at": "2026-12-05T04:08:33Z",
                    "created_at": "2026-12-05T04:08:35Z",
                    "result": "credited",
                    "order": {
                        "id": "ord_3x7m2k9q",
                        "code": "GD-10567",
                        "status": "succeeded",
                        "user": {"id": "usr_4k8m2q7x", "display_name": "Minh Anh"},
                    },
                    "resolved_at": None,
                    "resolved_by": None,
                }
            ],
            "page": 1,
            "page_size": 20,
            "total": 12,
        },
    ),
    (
        RefundResponse,
        {
            "id": "ord_9b3d5f7h",
            "status": "refunded",
            "refunded_at": "2026-10-08T11:20:04Z",
            "reversal_entry": {
                "id": "led_7c9e2g4j",
                "type": "purchase_reversal",
                "amount": -300,
                "balance_after": 10,
            },
        },
    ),
]


@pytest.mark.parametrize(
    ("model", "example"), SPEC_EXAMPLES, ids=lambda value: getattr(value, "__name__", "")
)
def test_spec_examples_validate(model: type[BaseModel], example: dict[str, Any]) -> None:
    parsed = model.model_validate(example)
    dumped = parsed.model_dump(mode="json")
    for key, value in example.items():
        if not isinstance(value, (dict, list)):
            assert dumped[key] == value, key


# ---- NotImplementedError -> 501 ----
def test_not_implemented_maps_to_501() -> None:
    app = create_app()
    router = APIRouter()

    @router.get("/api/v1/chua-lam")
    def not_yet() -> dict[str, str]:
        raise NotImplementedError

    app.include_router(router)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        response = test_client.get("/api/v1/chua-lam")
    assert response.status_code == 501
    assert response.json() == {
        "error": {"code": "NOT_IMPLEMENTED", "message": "Chức năng này đang được hoàn thiện.", "details": {}}
    }


# ---- Kiểm tra dữ liệu và quyền chạy trước handler ----
def _fields(response: Any) -> dict[str, str]:
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_ERROR", body
    return {item["field"]: item["issue"] for item in body["error"]["details"]["fields"]}


def test_user_routes_require_session(client: TestClient) -> None:
    for path in ("/api/v1/me/dashboard", "/api/v1/credits/balance", "/api/v1/credits/ledger"):
        response = client.get(path)
        assert response.status_code == 401, path
        assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_user_session_cannot_open_admin(
    client: TestClient, make_user: Callable[..., Any], login_user: Callable[..., str]
) -> None:
    login_user(client, make_user())
    response = client.get("/api/v1/admin/users")
    assert response.status_code == 403
    assert response.json()["error"]["details"] == {"reason": "admin_required"}


def test_admin_adjust_validation(
    client: TestClient, make_admin: Callable[..., Any], login_admin: Callable[..., str]
) -> None:
    login_admin(client, make_admin())
    url = "/api/v1/admin/users/usr_4k8m2q7x/credits"
    missing_key = client.post(url, json={"amount": 10, "reason": "Bù video phong_su_bien lỗi máy"})
    assert missing_key.status_code == 400
    assert "Idempotency-Key" in _fields(missing_key)

    headers = {"Idempotency-Key": "3b9d0c1e-7a2f-4f61-9c55-0e4a8d2b6f10"}
    zero = client.post(url, json={"amount": 0, "reason": "Bù video phong_su_bien lỗi máy"}, headers=headers)
    assert _fields(zero) == {"amount": "Số credit phải khác 0"}
    too_big = client.post(url, json={"amount": -501, "reason": "Bù video lỗi máy"}, headers=headers)
    assert _fields(too_big) == {"amount": "Mỗi lần cộng hoặc trừ tối đa 500 credit"}
    short = client.post(url, json={"amount": 5, "reason": "  ngắn  "}, headers=headers)
    assert _fields(short) == {"reason": "Lý do cần ít nhất 10 ký tự"}


def test_admin_login_and_settings_validation(
    client: TestClient, make_admin: Callable[..., Any], login_admin: Callable[..., str]
) -> None:
    bad_otp = client.post(
        "/api/v1/admin/auth/login",
        json={"email": "quantri@example.com", "password": "x", "otp_code": "12ab56"},
    )
    assert "otp_code" in _fields(bad_otp)

    login_admin(client, make_admin())
    settings = client.put(
        "/api/v1/admin/billing/settings",
        json={
            "version": 3,
            "credits_per_minute": 21,
            "signup_bonus": 10,
            "extra_version": "same",
            "rerun_edited": "free",
            "credit_expiry": "none",
            "auto_refund_failed": True,
            "auto_refund_cancelled": True,
            "low_balance_threshold": 5,
            "order_expiry_minutes": 4,
        },
    )
    assert set(_fields(settings)) == {"credits_per_minute", "extra_version", "order_expiry_minutes"}

    empty_patch = client.patch("/api/v1/admin/billing/packs/pack_2d4f6h8k", json={})
    assert empty_patch.status_code == 400
    bad_stats = client.get("/api/v1/admin/stats", params={"range": "15d"})
    assert "range" in _fields(bad_stats)


def test_user_query_validation(
    client: TestClient, make_user: Callable[..., Any], login_user: Callable[..., str]
) -> None:
    login_user(client, make_user())
    ledger = client.get("/api/v1/credits/ledger", params={"category": "khac", "page_size": 101})
    assert set(_fields(ledger)) == {"category", "page_size"}
    stage = client.get("/api/v1/credits/estimate", params={"job_id": "job_4n8w2c5r", "from_stage": "lam"})
    assert "from_stage" in _fields(stage)
    order = client.post("/api/v1/billing/orders", json={"pack_id": "pack_3p5r7t9v", "method": "tien_mat"})
    assert "method" in _fields(order)
