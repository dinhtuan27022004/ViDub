"""Khu quản trị: /admin/stats, /admin/users*, /admin/jobs (Hợp đồng API, Quản trị)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.timeutil import FakeClock
from app.db.models import AdminAuditLog, CreditHold, CreditLedgerEntry, CreditPack, Job, Order, User
from app.db.session import session_scope, unique_id
from app.ids import SYSTEM_USER_ID
from tests.conftest import Account

STATS = "/api/v1/admin/stats"
USERS = "/api/v1/admin/users"
JOBS = "/api/v1/admin/jobs"
# 14:32:20 ngày 08/10/2026 giờ Việt Nam (thứ Năm).
NOW = datetime(2026, 10, 8, 7, 32, 20, tzinfo=UTC)


@pytest.fixture
def clock(fake_clock: FakeClock) -> FakeClock:
    fake_clock.set(NOW)
    return fake_clock


@pytest.fixture
def admin_client(
    client: TestClient, make_admin: Callable[..., Account], login_admin: Callable[..., str]
) -> tuple[TestClient, Account]:
    admin = make_admin()
    login_admin(client, admin)
    return client, admin


def _code(response: Any) -> str:
    return str(response.json()["error"]["code"])


def add_hold(
    user_id: str,
    job_id: str,
    amount: int,
    status: str,
    *,
    run_no: int = 1,
    settled_at: datetime | None = None,
    settled_reason: str | None = None,
    title: str = "Phim mẫu 01",
) -> str:
    with session_scope() as db:
        hold_id = unique_id(db, CreditHold)
        db.add(
            CreditHold(
                id=hold_id,
                user_id=user_id,
                job_id=job_id,
                run_no=run_no,
                purpose="dub",
                voice_key="indextts2_vi_m2",
                job_title=title,
                minutes=amount,
                credits_per_minute=1,
                amount=amount,
                status=status,
                settled_reason=settled_reason,
                settled_at=settled_at,
            )
        )
    return hold_id


def add_ledger(
    user_id: str,
    type_: str,
    amount: int,
    balance_after: int,
    *,
    hold_id: str | None = None,
    admin_id: str | None = None,
    reason: str | None = None,
    memo: str = "Ghi chú",
) -> str:
    with session_scope() as db:
        entry_id = unique_id(db, CreditLedgerEntry)
        db.add(
            CreditLedgerEntry(
                id=entry_id,
                user_id=user_id,
                type=type_,
                amount=amount,
                balance_after=balance_after,
                hold_id=hold_id,
                admin_id=admin_id,
                reason=reason,
                memo=memo,
                idempotency_key=f"test:{entry_id}",
            )
        )
    return entry_id


def set_job(job_id: str, **values: Any) -> None:
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job is not None
        for key, value in values.items():
            setattr(job, key, value)


def add_order(
    user_id: str, status: str, amount: int, *, created_at: datetime, paid_at: datetime | None
) -> str:
    with session_scope() as db:
        pack = db.scalars(select(CreditPack).where(CreditPack.name == "Gói Dùng thử")).first()
        if pack is None:
            pack = CreditPack(
                id=unique_id(db, CreditPack),
                name="Gói Dùng thử",
                credits=30,
                price_vnd=99000,
                badge=None,
                is_active=True,
                sort_order=1,
            )
            db.add(pack)
            db.flush()
        order_id = unique_id(db, Order)
        db.add(
            Order(
                id=order_id,
                user_id=user_id,
                pack_id=pack.id,
                pack_name=pack.name,
                credits=pack.credits,
                amount_vnd=amount,
                method="bank_qr",
                provider="simulated",
                status=status,
                expires_at=created_at + timedelta(minutes=15),
                paid_at=paid_at,
                created_at=created_at,
            )
        )
    return order_id


# ---- Quyền ----
@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("get", STATS),
        ("get", USERS),
        ("get", f"{USERS}/usr_00000002"),
        ("get", f"{USERS}/usr_00000002/ledger"),
        ("post", f"{USERS}/usr_00000002/lock"),
        ("post", f"{USERS}/usr_00000002/unlock"),
        ("get", JOBS),
    ],
)
def test_admin_routes_require_admin(
    client: TestClient,
    make_user: Callable[..., Account],
    login_user: Callable[..., str],
    method: str,
    url: str,
) -> None:
    assert getattr(client, method)(url).status_code == 401
    login_user(client, make_user())
    response = getattr(client, method)(url)
    assert response.status_code == 403
    assert _code(response) == "FORBIDDEN"


# ---- GET /admin/stats ----
def test_stats(
    clock: FakeClock,
    admin_client: tuple[TestClient, Account],
    make_user: Callable[..., Account],
    make_job: Callable[..., str],
) -> None:
    client, _admin = admin_client
    week_start = datetime(2026, 10, 4, 17, 0, tzinfo=UTC)  # thứ Hai 05/10 00:00 giờ Việt Nam
    old = make_user("cu@example.com", display_name="Lê Thu Hà")
    new = make_user("moi@example.com", display_name="Trần Quốc Bảo")
    with session_scope() as db:
        old_user = db.get(User, old.id)
        new_user = db.get(User, new.id)
        assert old_user is not None and new_user is not None
        old_user.created_at = week_start - timedelta(days=3)
        new_user.created_at = week_start + timedelta(hours=1)

    today_job = make_job(new, status="running", created_at=NOW - timedelta(hours=1))
    make_job(new, status="queued", created_at=NOW - timedelta(minutes=5))
    make_job(new, status="awaiting_review", created_at=NOW - timedelta(days=3))
    make_job(SYSTEM_USER_ID, status="queued", created_at=NOW - timedelta(minutes=1))
    exempt = make_job(new, status="queued", created_at=NOW - timedelta(minutes=2), billing_kind="exempt")
    failed = make_job(old, title="phong_su_bien", status="failed", created_at=NOW - timedelta(days=1))
    set_job(
        failed,
        finished_at=NOW - timedelta(hours=2),
        error={"code": "GPU_OUT_OF_MEMORY", "message": "x", "details": {}},
    )
    old_failed = make_job(old, status="failed", created_at=NOW - timedelta(days=5))
    set_job(old_failed, finished_at=NOW - timedelta(days=4))
    add_hold(old.id, failed, 4, "released", settled_at=NOW - timedelta(hours=2), settled_reason="failed")
    add_hold(new.id, today_job, 3, "charged", settled_at=NOW - timedelta(hours=1), settled_reason="completed")
    add_hold(new.id, "job_aaaaaaaa", 2, "charged", settled_at=NOW - timedelta(days=3))
    add_hold(new.id, "job_bbbbbbbb", 7, "charged", settled_at=datetime(2026, 9, 29, 3, 0, tzinfo=UTC))
    add_hold(SYSTEM_USER_ID, "job_cccccccc", 50, "charged", settled_at=NOW - timedelta(hours=1))
    add_hold(new.id, exempt, 1, "held")

    add_order(old.id, "succeeded", 99000, created_at=NOW - timedelta(days=2), paid_at=NOW - timedelta(days=2))
    add_order(new.id, "refunded", 279000, created_at=NOW - timedelta(days=1), paid_at=NOW - timedelta(days=1))
    add_order(new.id, "pending", 99000, created_at=NOW - timedelta(minutes=3), paid_at=None)

    response = client.get(STATS)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["timezone"] == "Asia/Ho_Chi_Minh"
    assert body["generated_at"] == "2026-10-08T07:32:20Z"
    assert body["tiles"] == {
        "users_total": 2,
        "users_new_this_week": 1,
        "jobs_today": 2,
        "credits_used_this_month": 5,
        "revenue_this_month_vnd": 99000,
        "jobs_failed_24h": 1,
    }
    daily = body["credits_used_daily"]
    assert len(daily) == 14
    assert daily[0]["date"] == "2026-09-25"
    assert daily[-1] == {"date": "2026-10-08", "credits": 3}
    assert {item["date"]: item["credits"] for item in daily}["2026-10-05"] == 2
    assert {item["date"]: item["credits"] for item in daily}["2026-09-29"] == 7
    assert body["queue"] == {
        "running": 1,
        "queued": 1,
        "awaiting_speakers": 0,
        "awaiting_review": 1,
        "summary": "1 video đang xử lý, 1 video đang xếp hàng",
    }
    assert [order["status"] for order in body["recent_orders"]] == ["pending", "refunded", "succeeded"]
    assert body["recent_orders"][2] == {
        "id": body["recent_orders"][2]["id"],
        "user": "Lê Thu Hà",
        "pack_name": "Gói Dùng thử",
        "amount_vnd": 99000,
        "status": "succeeded",
    }
    assert body["incidents"] == [
        {
            "job_id": failed,
            "title": "phong_su_bien",
            "user": "Lê Thu Hà",
            "error_code": "GPU_OUT_OF_MEMORY",
            "refunded_credits": 4,
        }
    ]

    week = client.get(STATS, params={"range": "7d"}).json()
    assert len(week["credits_used_daily"]) == 7
    assert len(client.get(STATS, params={"range": "30d"}).json()["credits_used_daily"]) == 30
    assert client.get(STATS, params={"range": "90d"}).status_code == 400


# ---- GET /admin/users ----
def test_list_users(
    clock: FakeClock,
    admin_client: tuple[TestClient, Account],
    make_user: Callable[..., Account],
    make_job: Callable[..., str],
) -> None:
    client, admin = admin_client
    minh = make_user("minhanh@example.com", display_name="Minh Anh", balance=12)
    lan = make_user("lan@example.com", display_name="Trần Lan", balance=40, status="locked")
    make_job(minh)
    make_job(minh)
    add_hold(minh.id, "job_aaaaaaaa", 5, "held")
    with session_scope() as db:
        user = db.get(User, lan.id)
        assert user is not None
        user.last_active_at = NOW

    response = client.get(USERS)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert SYSTEM_USER_ID not in {item["id"] for item in body["items"]}
    assert body["items"][0]["id"] == lan.id  # last_active_at mới nhất trước, null xếp cuối
    item = next(item for item in body["items"] if item["id"] == minh.id)
    assert item == {
        "id": minh.id,
        "display_name": "Minh Anh",
        "email": "minhanh@example.com",
        "role": "user",
        "status": "active",
        "balance": 12,
        "held": 5,
        "jobs": 2,
        "created_at": item["created_at"],
        "last_active_at": None,
    }

    found = client.get(USERS, params={"q": "MINH"}).json()
    assert [row["id"] for row in found["items"]] == [minh.id]
    found = client.get(USERS, params={"q": "trần"}).json()
    assert [row["id"] for row in found["items"]] == [lan.id]
    locked = client.get(USERS, params={"status": "locked"}).json()
    assert [row["id"] for row in locked["items"]] == [lan.id]
    admins = client.get(USERS, params={"role": "admin"}).json()
    assert [row["id"] for row in admins["items"]] == [admin.id]
    by_balance = client.get(USERS, params={"sort": "balance", "role": "user"}).json()
    assert [row["id"] for row in by_balance["items"]] == [lan.id, minh.id]
    by_jobs = client.get(USERS, params={"sort": "jobs", "role": "user"}).json()
    assert by_jobs["items"][0]["id"] == minh.id
    paged = client.get(USERS, params={"page_size": 1, "page": 2}).json()
    assert len(paged["items"]) == 1
    assert paged["total"] == 3
    for params in ({"status": "x"}, {"role": "x"}, {"sort": "x"}, {"page_size": 101}):
        assert client.get(USERS, params=params).status_code == 400


# ---- GET /admin/users/{user_id} ----
def test_user_detail(
    clock: FakeClock,
    admin_client: tuple[TestClient, Account],
    make_user: Callable[..., Account],
    make_job: Callable[..., str],
) -> None:
    client, admin = admin_client
    minh = make_user("minhanh@example.com", display_name="Minh Anh", balance=29)
    completed = make_job(minh, title="Phim mẫu 01", status="completed", run_no=2, billing_kind="dub",
                         created_at=NOW - timedelta(days=2))  # fmt: skip
    failed = make_job(minh, title="Trailer mới", status="failed", billing_kind="dub",
                      created_at=NOW - timedelta(days=1))  # fmt: skip
    set_job(failed, error={"code": "TTS_FAILED", "message": "x", "details": {}})
    running = make_job(minh, title="Clip", status="running", billing_kind="dub", created_at=NOW)
    make_job(minh, status="cancelled", created_at=NOW - timedelta(days=3))
    add_ledger(minh.id, "signup_bonus", 10, 10)
    add_ledger(minh.id, "adjust", 30, 40, admin_id=admin.id, reason="Bù video lỗi máy")
    charged_old = add_hold(minh.id, completed, 6, "charged", run_no=1, settled_at=NOW - timedelta(days=2))
    add_ledger(minh.id, "hold", -6, 34, hold_id=charged_old)
    current = add_hold(minh.id, completed, 0 + 3, "charged", run_no=2, settled_at=NOW - timedelta(days=1))
    add_ledger(minh.id, "hold", -3, 31, hold_id=current)
    released = add_hold(minh.id, failed, 4, "released", settled_reason="failed", settled_at=NOW)
    add_ledger(minh.id, "hold", -4, 27, hold_id=released)
    add_ledger(minh.id, "release", 4, 31, hold_id=released)
    held = add_hold(minh.id, running, 2, "held")
    add_ledger(minh.id, "hold", -2, 29, hold_id=held)

    response = client.get(f"{USERS}/{minh.id}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["user"]["lock"] is None
    assert body["user"]["email"] == "minhanh@example.com"
    credits = body["credits"]
    assert credits == {"balance": 29, "held": 2, "bonus": 10, "purchased": 0, "adjusted": 30, "charged": 9}
    assert (
        credits["bonus"] + credits["purchased"] + credits["adjusted"] - credits["charged"] - credits["held"]
        == credits["balance"]
    )
    assert body["jobs"] == {"total": 4, "completed": 1, "failed": 1, "cancelled": 1, "in_progress": 1}
    recent = {job["id"]: job for job in body["recent_jobs"]}
    assert len(body["recent_jobs"]) == 4
    assert body["recent_jobs"][0]["id"] == running
    assert recent[completed]["runs"] == 2
    assert recent[completed]["credits_spent"] == 9
    assert recent[completed]["billing"] == {
        "kind": "dub",
        "status": "charged",
        "credits": 3,
        "run_no": 2,
        "hold_id": current,
    }
    assert recent[failed]["error_code"] == "TTS_FAILED"
    assert recent[failed]["billing"]["status"] == "released"
    assert recent[failed]["credits_spent"] == 0

    assert _code(client.get(f"{USERS}/usr_khongcoo")) == "USER_NOT_FOUND"
    assert _code(client.get(f"{USERS}/{SYSTEM_USER_ID}")) == "USER_NOT_FOUND"
    assert _code(client.get(f"{USERS}/sai-dang")) == "USER_NOT_FOUND"

    ledger = client.get(f"{USERS}/{minh.id}/ledger")
    assert ledger.status_code == 200, ledger.text
    items = ledger.json()["items"]
    adjust_rows = [row for row in items if row["type"] == "adjust"]
    assert adjust_rows[0]["actor"] == {"id": admin.id, "display_name": "Quản trị viên"}
    assert adjust_rows[0]["reason"] == "Bù video lỗi máy"
    assert all(row["actor"] is None for row in items if row["type"] != "adjust")
    adjustments = client.get(f"{USERS}/{minh.id}/ledger", params={"category": "adjustment"}).json()
    assert [row["type"] for row in adjustments["items"]] == ["adjust"]
    assert _code(client.get(f"{USERS}/usr_khongcoo/ledger")) == "USER_NOT_FOUND"
    bad_range = client.get(f"{USERS}/{minh.id}/ledger", params={"from": "2026-10-08", "to": "2026-10-01"})
    assert bad_range.status_code == 400


def test_user_detail_shows_lock(
    admin_client: tuple[TestClient, Account], make_user: Callable[..., Account]
) -> None:
    client, admin = admin_client
    user = make_user()
    response = client.post(f"{USERS}/{user.id}/lock", json={"reason": "Kiểm tra giao dịch bất thường"})
    assert response.status_code == 200
    lock = client.get(f"{USERS}/{user.id}").json()["user"]["lock"]
    assert lock["reason"] == "Kiểm tra giao dịch bất thường"
    assert lock["locked_by"] == {"id": admin.id, "display_name": "Quản trị viên"}
    assert lock["locked_at"] is not None


# ---- POST /admin/users/{user_id}/credits ----
def test_adjust_credits(
    admin_client: tuple[TestClient, Account],
    make_user: Callable[..., Account],
    make_admin: Callable[..., Account],
) -> None:
    client, admin = admin_client
    user = make_user(balance=112)
    url = f"{USERS}/{user.id}/credits"
    headers = {"Idempotency-Key": "3b9d0c1e-7a2f-4f61-9c55-0e4a8d2b6f10"}
    body = {"amount": 10, "reason": "Bù video phong_su_bien lỗi máy"}
    response = client.post(url, json=body, headers=headers)
    assert response.status_code == 201, response.text
    result = response.json()
    assert result == {
        "entry": {
            "id": result["entry"]["id"],
            "type": "adjust",
            "amount": 10,
            "balance_after": 122,
            "reason": "Bù video phong_su_bien lỗi máy",
            "actor": {"id": admin.id, "display_name": "Quản trị viên"},
        },
        "user_id": user.id,
        "balance_before": 112,
        "balance": 122,
    }
    assert "idempotent-replayed" not in response.headers
    replay = client.post(url, json=body, headers=headers)
    assert replay.status_code == 201
    assert replay.json() == result
    assert replay.headers["idempotent-replayed"] == "true"
    mismatch = client.post(url, json={**body, "amount": 11}, headers=headers)
    assert mismatch.status_code == 422
    assert _code(mismatch) == "IDEMPOTENCY_KEY_MISMATCH"
    with session_scope() as db:
        logs = db.scalars(select(AdminAuditLog).where(AdminAuditLog.action == "credit.adjust")).all()
        assert len(logs) == 1
        assert logs[0].before == {"balance": 112}
        assert logs[0].after == {"balance": 122, "amount": 10}
        assert logs[0].reason == "Bù video phong_su_bien lỗi máy"
        assert logs[0].ledger_id == result["entry"]["id"]
        assert logs[0].target_user_id == user.id
        refreshed = db.get(User, user.id)
        assert refreshed is not None
        assert refreshed.balance == 122

    exceeds = client.post(
        url, json={"amount": -200, "reason": "Trừ thử quá số dư"}, headers={"Idempotency-Key": "k" * 8}
    )
    assert exceeds.status_code == 422
    assert _code(exceeds) == "ADJUSTMENT_EXCEEDS_BALANCE"
    other_admin = make_admin("quantri2@example.com")
    for target in (other_admin.id, SYSTEM_USER_ID, admin.id):
        forbidden = client.post(f"{USERS}/{target}/credits", json=body, headers={"Idempotency-Key": "x" * 10})
        assert forbidden.status_code == 403
    missing = client.post(f"{USERS}/usr_khongcoo/credits", json=body, headers={"Idempotency-Key": "y" * 10})
    assert _code(missing) == "USER_NOT_FOUND"
    assert client.post(url, json=body).status_code == 400
    assert client.post(url, json={"amount": 0, "reason": body["reason"]}, headers=headers).status_code == 400
    assert client.post(url, json={"amount": 5, "reason": "ngắn"}, headers=headers).status_code == 400


def test_adjust_locked_user_allowed(
    admin_client: tuple[TestClient, Account], make_user: Callable[..., Account]
) -> None:
    client, _ = admin_client
    user = make_user(status="locked", balance=3)
    response = client.post(
        f"{USERS}/{user.id}/credits",
        json={"amount": -3, "reason": "Thu hồi credit tặng nhầm"},
        headers={"Idempotency-Key": "khoa-dieu-chinh-1"},
    )
    assert response.status_code == 201, response.text
    assert response.json()["balance"] == 0


# ---- Khoá, mở khoá ----
def test_lock_and_unlock(
    client: TestClient,
    make_user: Callable[..., Account],
    make_admin: Callable[..., Account],
    login_admin: Callable[..., str],
    login_user: Callable[..., str],
) -> None:
    admin = make_admin()
    user = make_user(balance=3)
    # Phiên của người dùng còn hiệu lực trước khi khoá.
    login_user(client, user)
    assert client.get("/api/v1/auth/me").status_code == 200
    login_admin(client, admin)

    url = f"{USERS}/{user.id}/lock"
    response = client.post(url, json={"reason": "  Kiểm tra giao dịch bất thường "})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] == user.id
    assert body["status"] == "locked"
    assert body["balance"] == 3
    assert body["lock"]["reason"] == "Kiểm tra giao dịch bất thường"
    assert body["lock"]["locked_by"] == {"id": admin.id, "display_name": "Quản trị viên"}
    with session_scope() as db:
        locked = db.get(User, user.id)
        assert locked is not None
        assert locked.session_version == 2
    assert client.get("/api/v1/auth/me").status_code == 401

    again = client.post(url, json={"reason": "Khoá lần hai cho chắc"})
    assert again.status_code == 200
    assert again.json()["lock"]["reason"] == "Kiểm tra giao dịch bất thường"

    unlock = client.post(f"{USERS}/{user.id}/unlock")
    assert unlock.status_code == 200, unlock.text
    assert unlock.json() == {"id": user.id, "status": "active", "lock": None, "balance": 3}
    assert client.post(f"{USERS}/{user.id}/unlock", json={"reason": "Mở lại lần nữa"}).status_code == 200
    with session_scope() as db:
        rows = db.scalars(select(AdminAuditLog).order_by(AdminAuditLog.created_at, AdminAuditLog.id)).all()
        actions = [row.action for row in rows]
        assert actions.count("user.lock") == 1
        assert actions.count("user.unlock") == 1
        lock_row = next(row for row in rows if row.action == "user.lock")
        assert lock_row.reason == "Kiểm tra giao dịch bất thường"
        assert lock_row.before == {"status": "active", "session_version": 1}
        assert lock_row.after == {"status": "locked", "session_version": 2}
        unlocked = db.get(User, user.id)
        assert unlocked is not None
        assert unlocked.locked_at is None and unlocked.locked_by is None and unlocked.locked_reason is None


def test_lock_rules(
    admin_client: tuple[TestClient, Account],
    make_user: Callable[..., Account],
    make_admin: Callable[..., Account],
) -> None:
    client, admin = admin_client
    other_admin = make_admin("quantri2@example.com")
    user = make_user()
    reason = {"reason": "Kiểm tra giao dịch bất thường"}
    for target in (admin.id, other_admin.id, SYSTEM_USER_ID):
        response = client.post(f"{USERS}/{target}/lock", json=reason)
        assert response.status_code == 403
    assert client.post(f"{USERS}/{SYSTEM_USER_ID}/unlock").status_code == 403
    assert _code(client.post(f"{USERS}/usr_khongcoo/lock", json=reason)) == "USER_NOT_FOUND"
    assert _code(client.post(f"{USERS}/usr_khongcoo/unlock")) == "USER_NOT_FOUND"
    assert client.post(f"{USERS}/{user.id}/lock", json={"reason": "ngắn"}).status_code == 400
    assert client.post(f"{USERS}/{user.id}/lock", json={}).status_code == 400


# ---- GET /admin/jobs ----
def test_admin_jobs(
    clock: FakeClock,
    admin_client: tuple[TestClient, Account],
    make_user: Callable[..., Account],
    make_job: Callable[..., str],
) -> None:
    client, _ = admin_client
    minh = make_user(display_name="Minh Anh")
    lan = make_user(display_name="Trần Lan")
    failed = make_job(minh, title="Trailer mới", status="failed", duration=270.0, billing_kind="dub",
                      created_at=datetime(2026, 10, 6, 15, 58, 10, tzinfo=UTC))  # fmt: skip
    set_job(failed, error={"code": "TTS_FAILED", "message": "x", "details": {}})
    hold_id = add_hold(minh.id, failed, 5, "released", settled_reason="failed", settled_at=NOW)
    done = make_job(lan, status="completed", created_at=datetime(2026, 10, 1, 2, 0, tzinfo=UTC))
    queued = make_job(lan, status="queued", created_at=NOW)

    response = client.get(JOBS)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert [item["id"] for item in body["items"]] == [queued, failed, done]
    assert body["items"][1] == {
        "id": failed,
        "title": "Trailer mới",
        "owner": {"id": minh.id, "display_name": "Minh Anh"},
        "status": "failed",
        "duration": 270.0,
        "billing": {"kind": "dub", "status": "released", "credits": 5, "run_no": 1, "hold_id": hold_id},
        "credits_spent": 0,
        "error_code": "TTS_FAILED",
        "created_at": "2026-10-06T15:58:10Z",
    }
    assert body["items"][0]["billing"] is None

    by_user = client.get(JOBS, params={"user_id": lan.id}).json()
    assert [item["id"] for item in by_user["items"]] == [queued, done]
    by_status = client.get(JOBS, params={"status": "failed"}).json()
    assert [item["id"] for item in by_status["items"]] == [failed]
    # 06/10 15:58 UTC là 06/10 22:58 giờ Việt Nam.
    ranged = client.get(JOBS, params={"from": "2026-10-02", "to": "2026-10-06"}).json()
    assert [item["id"] for item in ranged["items"]] == [failed]
    assert client.get(JOBS, params={"status": "deleted"}).status_code == 400
    assert client.get(JOBS, params={"from": "2026-10-08", "to": "2026-10-01"}).status_code == 400


def test_blank_filters_mean_all(
    clock: FakeClock,
    admin_client: tuple[TestClient, Account],
    make_user: Callable[..., Account],
    make_job: Callable[..., str],
) -> None:
    """Ô lọc để trống (?status=&from=&to=, như ví dụ của hợp đồng) nghĩa là không lọc."""
    client, _ = admin_client
    user = make_user()
    make_job(user, status="failed")
    users = client.get(USERS, params={"q": "", "status": "", "role": "", "sort": ""})
    assert users.status_code == 200, users.text
    assert users.json()["total"] == 2  # quản trị viên và người dùng
    add_ledger(user.id, "signup_bonus", 10, 10)
    ledger = client.get(f"{USERS}/{user.id}/ledger", params={"category": "", "from": "", "to": ""})
    assert ledger.status_code == 200, ledger.text
    assert ledger.json()["total"] == 1
    jobs = client.get(JOBS, params={"user_id": "", "status": "", "from": "", "to": ""})
    assert jobs.status_code == 200, jobs.text
    assert jobs.json()["total"] == 1
    assert client.get(JOBS, params={"status": "x"}).status_code == 400
