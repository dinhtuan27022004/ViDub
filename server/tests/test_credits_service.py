"""CreditService: báo giá, giữ tạm, chốt, mua gói, điều chỉnh, thu hồi, lịch sử, nhật ký quản trị."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select

from app.admin.audit import audit
from app.billing import service as billing
from app.core.enums import AuditAction, HoldStatus, StageName
from app.core.pagination import PageParams
from app.core.timeutil import FakeClock
from app.credits import service as credits
from app.db.models import ORDER_CODE_SEQ, AdminAuditLog, CreditHold, Job, JobStage, Order, User
from app.db.session import session_scope, unique_id
from app.errors import ApiError
from app.ids import SYSTEM_USER_ID, order_code
from app.schemas.admin import PricingSettingsUpdate
from tests.billing_support import (
    balance_of,
    entries_of,
    fund,
    hold_job,
    ledger_sum,
    pricing_with,
    seed_packs,
    set_job,
    settle_job,
)

Factory = Callable[..., Any]


# ---- Số phút và báo giá video mới ----
@pytest.mark.parametrize(
    ("duration", "minutes"),
    [(312.48, 6), (312.0, 6), (288.0, 5), (300.0000001, 5), (60.0, 1), (0.5, 1), (0.0, 0), (-3.0, 0)],
)
def test_minutes_for(duration: float, minutes: int) -> None:
    assert credits.minutes_for(duration) == minutes


def test_voice_key() -> None:
    assert credits.voice_key("indextts2_vi", 2) == "indextts2_vi_m2"


def test_quote_new_video(db: Any) -> None:
    quote = credits.quote(db, None, None, None, duration=312.48)
    assert (quote.kind, quote.minutes, quote.credits, quote.free) == ("dub", 6, 6, False)
    assert quote.hold_purpose is not None and quote.hold_purpose.value == "dub"
    assert quote.pricing_version is not None
    doubled = credits.quote(db, None, None, None, duration=288.0, pricing=pricing_with(credits_per_minute=2))
    assert (doubled.minutes, doubled.credits) == (5, 10)
    with pytest.raises(credits.CreditError):
        credits.quote(db, None, None, None)


# ---- Báo giá theo thứ tự quy tắc của Luồng credit mục 5 ----
@pytest.fixture
def charged_job(make_user: Factory, make_job: Factory) -> tuple[str, str]:
    """Job 312 giây đã có một lượt indextts25_vi_m2 được trừ (Phim mẫu 01 lượt 1)."""
    owner = make_user()
    fund(owner.id, 24)
    job_id = make_job(owner, status="running")
    assert hold_job(job_id) is not None
    set_job(job_id, status="completed")
    settled = settle_job(job_id, "completed")
    assert settled is not None and settled.status == "charged"
    return owner.id, job_id


def _quote(job_id: str, from_stage: StageName | None, voice: str | None, **pricing: Any) -> credits.Quote:
    with session_scope() as db:
        job = db.get(Job, job_id)
        snapshot = pricing_with(**pricing) if pricing else None
        return credits.quote(db, job, from_stage, voice, pricing=snapshot)


def test_quote_reuse_hold_while_open(make_user: Factory, make_job: Factory) -> None:
    owner = make_user()
    fund(owner.id, 10)
    job_id = make_job(owner, status="awaiting_review")
    hold_job(job_id)
    quote = _quote(job_id, StageName.TTS, "f5tts_vi_m1")
    assert (quote.kind, quote.credits, quote.free, quote.hold_purpose) == ("reuse_hold", 0, False, None)


def test_quote_rerender_same_voice(charged_job: tuple[str, str]) -> None:
    _, job_id = charged_job
    free = _quote(job_id, StageName.TTS, "indextts25_vi_m2")
    assert (free.kind, free.credits, free.free, free.hold_purpose) == ("rerender", 0, True, None)
    from_mix = _quote(job_id, StageName.MIX, None)  # khoá giọng lấy từ options của job
    assert (from_mix.kind, from_mix.credits) == ("rerender", 0)
    paid = _quote(job_id, StageName.TTS, "indextts25_vi_m2", rerender_free=False)
    assert (paid.kind, paid.credits, paid.free) == ("rerender", 6, False)
    assert paid.hold_purpose is not None and paid.hold_purpose.value == "new_version"


@pytest.mark.parametrize(
    ("policy", "credits_", "free"), [("full", 6, False), ("half", 3, False), ("free", 0, True)]
)
def test_quote_new_version_policy(
    charged_job: tuple[str, str], policy: str, credits_: int, free: bool
) -> None:
    _, job_id = charged_job
    quote = _quote(job_id, StageName.TTS, "f5tts_vi_m1", new_voice_policy=policy)
    assert (quote.kind, quote.credits, quote.free) == ("new_version", credits_, free)


def test_quote_falls_back_to_dub(charged_job: tuple[str, str]) -> None:
    _, job_id = charged_job
    assert _quote(job_id, StageName.MIX, "f5tts_vi_m1").kind == "dub"  # giọng mới mà chỉ chạy mix
    assert _quote(job_id, StageName.TRANSLATE, "indextts25_vi_m2").credits == 6


def test_quote_null_from_stage_follows_stages(charged_job: tuple[str, str]) -> None:
    _, job_id = charged_job
    # Mọi khâu pending (fixture): rơi vào extract -> dub.
    assert _quote(job_id, None, None).kind == "dub"
    with session_scope() as db:
        for stage in db.scalars(select(JobStage).where(JobStage.job_id == job_id)):
            stage.status = "done" if stage.stage not in ("tts", "mix") else "pending"
    assert _quote(job_id, None, None).kind == "rerender"
    with session_scope() as db:
        for stage in db.scalars(select(JobStage).where(JobStage.job_id == job_id)):
            stage.status = "done"
    assert _quote(job_id, None, None).kind == "rerender"  # mọi khâu xong: coi như mix


def test_quote_after_refunded_run_is_dub(make_user: Factory, make_job: Factory) -> None:
    """trailer_moi: lượt trước gặp sự cố đã hoàn, "Lồng lại bằng giọng khác" vẫn là dub đủ giá."""
    owner = make_user()
    fund(owner.id, 24)
    job_id = make_job(owner, status="running", title="trailer_moi", duration=312.0)
    hold_job(job_id)
    set_job(job_id, status="failed")
    settle_job(job_id, "failed")
    quote = _quote(job_id, StageName.TTS, "f5tts_vi_m1")
    assert (quote.kind, quote.credits) == ("dub", 6)


# ---- Giữ tạm ----
def test_hold_creates_hold_and_ledger(make_user: Factory, make_job: Factory) -> None:
    owner = make_user()
    fund(owner.id, 24)
    job_id = make_job(owner, title="Phim mẫu 01")
    hold_id = hold_job(job_id)
    assert hold_id is not None and hold_id.startswith("hld_")
    with session_scope() as db:
        hold = db.get(CreditHold, hold_id)
        assert hold is not None
        assert (hold.status, hold.purpose, hold.voice_key, hold.amount) == (
            "held",
            "dub",
            "indextts25_vi_m2",
            6,
        )
        assert (hold.minutes, hold.credits_per_minute, hold.run_no, hold.job_title) == (
            6,
            1,
            1,
            "Phim mẫu 01",
        )
        assert credits.held_credits(db, owner.id) == 6
    assert balance_of(owner.id) == 18
    last = entries_of(owner.id)[-1]
    assert (last["type"], last["amount"], last["balance_after"]) == ("hold", -6, 18)
    assert (last["hold_id"], last["job_id"], last["key"]) == (hold_id, job_id, f"hold:{hold_id}")
    assert last["memo"] == "Lồng tiếng “Phim mẫu 01”"


def test_hold_zero_credits_creates_nothing(make_user: Factory, make_job: Factory) -> None:
    owner = make_user()
    job_id = make_job(owner, duration=0.0)
    assert hold_job(job_id) is None
    assert entries_of(owner.id) == []


def test_hold_insufficient_credits(make_user: Factory, make_job: Factory) -> None:
    seed_packs()
    owner = make_user()
    fund(owner.id, 2)
    job_id = make_job(owner)
    with pytest.raises(ApiError) as caught:
        hold_job(job_id)
    assert caught.value.code == "INSUFFICIENT_CREDITS" and caught.value.status_code == 402
    assert caught.value.details == {
        "required": 6,
        "balance": 2,
        "shortfall": 4,
        "suggested_pack_id": "pack_2d4f6h8k",
    }
    assert balance_of(owner.id) == 2
    with session_scope() as db:
        assert db.scalars(select(CreditHold).where(CreditHold.job_id == job_id)).first() is None


def test_hold_twice_for_same_job_is_programming_error(make_user: Factory, make_job: Factory) -> None:
    owner = make_user()
    fund(owner.id, 30)
    job_id = make_job(owner)
    hold_job(job_id)
    with session_scope() as db, pytest.raises(credits.CreditError):
        job = db.get(Job, job_id)
        assert job is not None
        quote = credits.quote(db, None, None, "indextts2_vi_m2", duration=60)
        credits.hold(db, user_id=owner.id, job=job, quote=quote)


def test_hold_emits_credit_updated(
    make_user: Factory, make_job: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[tuple[str, dict[str, Any]]] = []

    def capture(job_id: str, **data: Any) -> None:
        sent.append((job_id, data))

    monkeypatch.setattr(credits, "credit_updated", capture)
    owner = make_user()
    fund(owner.id, 10)
    job_id = make_job(owner)
    hold_id = hold_job(job_id)
    set_job(job_id, status="failed")
    settle_job(job_id, "failed")
    assert [item[0] for item in sent] == [job_id, job_id]
    held, released = (item[1] for item in sent)
    assert {k: held[k] for k in ("run_no", "kind", "status", "credits", "hold_id", "balance", "held")} == {
        "run_no": 1,
        "kind": "dub",
        "status": "held",
        "credits": 6,
        "hold_id": hold_id,
        "balance": 4,
        "held": 6,
    }
    assert (released["status"], released["balance"], released["held"]) == ("released", 10, 0)


# ---- Chốt ----
def test_settle_completed_charges(make_user: Factory, make_job: Factory) -> None:
    owner = make_user()
    fund(owner.id, 10)
    job_id = make_job(owner, title="Tập 2 cắt")
    hold_id = hold_job(job_id)
    held = settle_job(job_id, "completed")
    assert held is not None and (held.status, held.settled_reason) == ("charged", "completed")
    assert held.settled_at is not None
    assert balance_of(owner.id) == 4
    last = entries_of(owner.id)[-1]
    assert (last["type"], last["amount"], last["balance_after"], last["key"]) == (
        "charge",
        0,
        4,
        f"charge:{hold_id}",
    )
    assert settle_job(job_id, "completed") is None
    assert settle_job(job_id, "failed") is None
    assert len(entries_of(owner.id)) == 3


@pytest.mark.parametrize(
    ("outcome", "memo"),
    [("failed", "Hoàn credit “trailer_moi” gặp sự cố"), ("cancelled", "Hoàn credit “trailer_moi”")],
)
def test_settle_failed_or_cancelled_releases(
    make_user: Factory, make_job: Factory, outcome: credits.SettleOutcome, memo: str
) -> None:
    owner = make_user()
    fund(owner.id, 24)
    job_id = make_job(owner, title="trailer_moi", duration=312.0)
    hold_id = hold_job(job_id)
    assert balance_of(owner.id) == 18
    settled = settle_job(job_id, outcome)
    assert settled is not None and (settled.status, settled.settled_reason) == ("released", outcome)
    assert balance_of(owner.id) == 24
    last = entries_of(owner.id)[-1]
    assert (last["type"], last["amount"], last["balance_after"]) == ("release", 6, 24)
    assert (last["key"], last["memo"]) == (f"release:{hold_id}", memo)


def _save_switches(failed: bool, cancelled: bool) -> None:
    with session_scope() as db:
        admin = db.get(User, SYSTEM_USER_ID)
        assert admin is not None
        current = billing.pricing_settings(db)
        body = PricingSettingsUpdate(
            **{
                **current.model_dump(exclude={"updated_at"}),
                "auto_refund_failed": failed,
                "auto_refund_cancelled": cancelled,
            }
        )
        billing.save_pricing_settings(db, body, admin=admin, ip=None)


def test_settle_with_refund_switches_off(make_user: Factory, make_job: Factory) -> None:
    _save_switches(False, False)
    owner = make_user()
    fund(owner.id, 20)
    failed_job = make_job(owner)
    cancelled_job = make_job(owner)
    deleted_job = make_job(owner)
    for job_id in (failed_job, cancelled_job, deleted_job):
        hold_job(job_id)
    assert balance_of(owner.id) == 2
    failed = settle_job(failed_job, "failed")
    cancelled = settle_job(cancelled_job, "cancelled")
    deleted = settle_job(deleted_job, "deleted")
    assert failed is not None and (failed.status, failed.settled_reason) == ("charged", "failed")
    assert cancelled is not None and (cancelled.status, cancelled.settled_reason) == ("charged", "cancelled")
    assert deleted is not None and (deleted.status, deleted.settled_reason) == ("released", "deleted")
    assert balance_of(owner.id) == 8


def test_settle_without_hold_returns_none(make_user: Factory, make_job: Factory) -> None:
    owner = make_user()
    job_id = make_job(owner, billing_kind="exempt")
    assert settle_job(job_id, "completed") is None


# ---- Mua gói, điều chỉnh, thu hồi ----
def _order(user_id: str, credits_: int = 30, status: str = "succeeded") -> str:
    seed_packs()
    with session_scope() as db:
        order = Order(
            id=unique_id(db, Order),
            code=order_code(int(db.scalar(select(ORDER_CODE_SEQ.next_value())))),
            user_id=user_id,
            pack_id="pack_2d4f6h8k",
            pack_name="Gói Dùng thử",
            credits=credits_,
            amount_vnd=99000,
            method="bank_qr",
            provider="simulated",
            status=status,
            expires_at=datetime(2030, 1, 1, tzinfo=UTC),
        )
        db.add(order)
        db.flush()
        return order.id


def test_purchase_is_idempotent(make_user: Factory) -> None:
    owner = make_user()
    fund(owner.id, 12)
    order_id = _order(owner.id, 100)
    with session_scope() as db:
        order = db.get(Order, order_id)
        assert order is not None
        first = credits.purchase(db, order)
        again = credits.purchase(db, order)
        assert first.id == again.id
        assert (first.type, first.amount, first.balance_after, first.memo) == (
            "purchase",
            100,
            112,
            "Mua Gói Dùng thử",
        )
        assert first.idempotency_key == f"order:{order_id}"
    assert balance_of(owner.id) == 112


def test_adjust_replay_mismatch_and_limits(make_user: Factory, make_admin: Factory) -> None:
    owner = make_user()
    admin = make_admin()
    fund(owner.id, 112)
    reason = "Bù video phong_su_bien lỗi máy"
    with session_scope() as db:
        result = credits.adjust(
            db, user_id=owner.id, admin_id=admin.id, amount=10, reason=reason, idempotency_key="khoa-1"
        )
        assert (result.balance_before, result.balance, result.replayed) == (112, 122, False)
        assert (result.entry.type, result.entry.reason, result.entry.admin_id) == ("adjust", reason, admin.id)
        assert result.entry.memo == "Quản trị viên cộng credit"
        assert result.entry.idempotency_key == "adjust:khoa-1"
    with session_scope() as db:
        replay = credits.adjust(
            db, user_id=owner.id, admin_id=admin.id, amount=10, reason=reason, idempotency_key="khoa-1"
        )
        assert (replay.balance_before, replay.balance, replay.replayed) == (112, 122, True)
    for changed in ({"amount": 11}, {"reason": "Lý do khác hẳn lần đầu"}):
        params: dict[str, Any] = {"amount": 10, "reason": reason, **changed}
        with session_scope() as db, pytest.raises(ApiError) as caught:
            credits.adjust(db, user_id=owner.id, admin_id=admin.id, idempotency_key="khoa-1", **params)
        assert caught.value.code == "IDEMPOTENCY_KEY_MISMATCH"
    with session_scope() as db, pytest.raises(ApiError) as caught:
        credits.adjust(
            db, user_id=owner.id, admin_id=admin.id, amount=-123, reason=reason, idempotency_key="khoa-2"
        )
    assert caught.value.code == "ADJUSTMENT_EXCEEDS_BALANCE"
    with session_scope() as db:
        taken = credits.adjust(
            db, user_id=owner.id, admin_id=admin.id, amount=-122, reason=reason, idempotency_key="khoa-3"
        )
        assert taken.balance == 0 and taken.entry.memo == "Quản trị viên trừ credit"
    with session_scope() as db, pytest.raises(ApiError) as caught:
        credits.adjust(
            db, user_id="usr_zzzzzzzz", admin_id=admin.id, amount=5, reason=reason, idempotency_key="khoa-4"
        )
    assert caught.value.code == "USER_NOT_FOUND"
    for amount in (0, 501):
        with session_scope() as db, pytest.raises(credits.CreditError):
            credits.adjust(
                db, user_id=owner.id, admin_id=admin.id, amount=amount, reason=reason, idempotency_key="k5"
            )


def test_adjust_does_not_touch_held(make_user: Factory, make_admin: Factory, make_job: Factory) -> None:
    owner = make_user()
    admin = make_admin()
    fund(owner.id, 10)
    hold_job(make_job(owner))
    with session_scope() as db, pytest.raises(ApiError) as caught:
        credits.adjust(
            db,
            user_id=owner.id,
            admin_id=admin.id,
            amount=-5,
            reason="Thu lại credit tặng nhầm",
            idempotency_key="k",
        )
    assert caught.value.code == "ADJUSTMENT_EXCEEDS_BALANCE"


def test_reverse_purchase(make_user: Factory, make_admin: Factory) -> None:
    owner = make_user()
    admin = make_admin()
    order_id = _order(owner.id, 300)
    with session_scope() as db:
        order = db.get(Order, order_id)
        assert order is not None
        credits.purchase(db, order)
    fund(owner.id, 10)
    with session_scope() as db:
        order = db.get(Order, order_id)
        assert order is not None
        entry = credits.reverse_purchase(db, order, admin_id=admin.id)
        again = credits.reverse_purchase(db, order, admin_id=admin.id)
        assert entry.id == again.id
        assert (entry.type, entry.amount, entry.balance_after) == ("purchase_reversal", -300, 10)
        assert entry.memo == "Hoàn tiền Gói Dùng thử" and entry.idempotency_key == f"reversal:{order_id}"
    other = make_user()
    other_order = _order(other.id, 30)
    with session_scope() as db:
        order = db.get(Order, other_order)
        assert order is not None
        credits.purchase(db, order)
    with session_scope() as db:
        credits.adjust(
            db,
            user_id=other.id,
            admin_id=admin.id,
            amount=-25,
            reason="Thu lại phần đã dùng",
            idempotency_key="x1",
        )
    with session_scope() as db, pytest.raises(ApiError) as caught:
        order = db.get(Order, other_order)
        assert order is not None
        credits.reverse_purchase(db, order, admin_id=admin.id)
    assert caught.value.code == "ADJUSTMENT_EXCEEDS_BALANCE"


def test_grant_signup_still_idempotent(make_user: Factory) -> None:
    owner = make_user()
    with session_scope() as db:
        first = credits.grant_signup(db, owner.id)
        again = credits.grant_signup(db, owner.id, amount=50)
        assert first is not None and again is not None and first.id == again.id
    assert balance_of(owner.id) == 10 == ledger_sum(owner.id)


# ---- Lịch sử ----
def test_ledger_page_categories_and_hold_status(
    make_user: Factory, make_admin: Factory, make_job: Factory
) -> None:
    owner = make_user()
    admin = make_admin()
    with session_scope() as db:
        credits.grant_signup(db, owner.id)
    order_id = _order(owner.id, 30)
    with session_scope() as db:
        order = db.get(Order, order_id)
        assert order is not None
        credits.purchase(db, order)
    charged = make_job(owner, title="Tập 2 cắt", duration=288.0)
    released = make_job(owner, title="Trailer mới", duration=270.0)
    open_job = make_job(owner, title="Phỏng vấn tiếng Anh", duration=146.0)
    for job_id in (charged, released, open_job):
        hold_job(job_id)
    settle_job(charged, "completed")
    settle_job(released, "failed")
    with session_scope() as db:
        credits.adjust(
            db,
            user_id=owner.id,
            admin_id=admin.id,
            amount=5,
            reason="Tặng thêm vì tham gia khảo sát",
            idempotency_key="a1",
        )
    paging = PageParams(page=1, page_size=20)
    with session_scope() as db:
        items, total = credits.ledger_page(
            db, owner.id, category=None, from_day=None, to_day=None, paging=paging
        )
        assert total == 7  # dòng charge không hiện
        types = [item.type for item in items]
        assert types == ["adjust", "release", "hold", "hold", "hold", "purchase", "signup_bonus"]
        by_job = {item.job.title: item for item in items if item.type == "hold" and item.job is not None}
        assert by_job["Tập 2 cắt"].hold_status == "charged"
        assert by_job["Trailer mới"].hold_status == "released"
        assert by_job["Phỏng vấn tiếng Anh"].hold_status == "held"
        assert by_job["Tập 2 cắt"].category == "usage" and by_job["Tập 2 cắt"].job.run_no == 1  # type: ignore[union-attr]
        assert items[0].balance_after == balance_of(owner.id)
        assert not hasattr(items[0], "actor")
        refunds, refund_total = credits.ledger_page(
            db, owner.id, category="refund", from_day=None, to_day=None, paging=paging
        )
        assert refund_total == 1 and refunds[0].description == "Hoàn credit “Trailer mới” gặp sự cố"
        assert refunds[0].hold_status is None and refunds[0].job is not None
        topups, _ = credits.ledger_page(
            db, owner.id, category="topup", from_day=None, to_day=None, paging=paging
        )
        assert [item.type for item in topups] == ["purchase", "signup_bonus"]
        assert topups[0].order_id == order_id
        admin_items, _ = credits.ledger_page(
            db, owner.id, category="adjustment", from_day=None, to_day=None, paging=paging, include_actor=True
        )
        assert len(admin_items) == 1
        adjust_item = admin_items[0]
        assert isinstance(adjust_item, credits.AdminLedgerItem)
        assert adjust_item.actor is not None and adjust_item.actor.id == admin.id
        assert adjust_item.reason == "Tặng thêm vì tham gia khảo sát"
        page2, total2 = credits.ledger_page(
            db, owner.id, category=None, from_day=None, to_day=None, paging=PageParams(page=2, page_size=3)
        )
        assert total2 == 7 and [item.type for item in page2] == ["hold", "hold", "purchase"]


def test_ledger_page_date_filter(make_user: Factory, fake_clock: FakeClock) -> None:
    owner = make_user()
    fake_clock.set(datetime(2026, 10, 1, 16, 30, tzinfo=UTC))  # 23:30 ngày 01/10 giờ Việt Nam
    with session_scope() as db:
        credits.grant_signup(db, owner.id)
    fake_clock.set(datetime(2026, 10, 1, 17, 30, tzinfo=UTC))  # 00:30 ngày 02/10 giờ Việt Nam
    fund(owner.id, 5)
    paging = PageParams(page=1, page_size=20)
    with session_scope() as db:
        day1, _ = credits.ledger_page(
            db,
            owner.id,
            category=None,
            from_day=datetime(2026, 10, 1).date(),
            to_day=datetime(2026, 10, 1).date(),
            paging=paging,
        )
        assert [item.type for item in day1] == ["signup_bonus"]
        day2, _ = credits.ledger_page(
            db, owner.id, category=None, from_day=datetime(2026, 10, 2).date(), to_day=None, paging=paging
        )
        assert [item.type for item in day2] == ["adjust"]
        with pytest.raises(ValueError):
            credits.ledger_page(
                db,
                owner.id,
                category=None,
                from_day=datetime(2026, 10, 3).date(),
                to_day=datetime(2026, 10, 2).date(),
                paging=paging,
            )


# ---- Nhật ký quản trị ----
def test_audit_writes_row(make_user: Factory, make_admin: Factory) -> None:
    owner = make_user()
    admin = make_admin()
    with session_scope() as db:
        actor = db.get(User, admin.id)
        assert actor is not None
        row = audit(
            db,
            actor,
            AuditAction.CREDIT_ADJUST,
            owner.id,
            {"balance": 112},
            {"balance": 122, "at": datetime(2026, 10, 8, 11, 20, 4, tzinfo=UTC), "status": HoldStatus.HELD},
            "Bù video phong_su_bien lỗi máy",
            ledger_id="led_5w7y9a2c",
            ip="127.0.0.1",
        )
        row_id = row.id
    with session_scope() as db:
        saved = db.get(AdminAuditLog, row_id)
        assert saved is not None and saved.id.startswith("aud_")
        assert (saved.actor_id, saved.action, saved.target_user_id) == (admin.id, "credit.adjust", owner.id)
        assert saved.before == {"balance": 112}
        assert saved.after == {"balance": 122, "at": "2026-10-08T11:20:04Z", "status": "held"}
        assert (saved.ledger_id, saved.ip, saved.reason) == (
            "led_5w7y9a2c",
            "127.0.0.1",
            "Bù video phong_su_bien lỗi máy",
        )
        actor = db.get(User, admin.id)
        assert actor is not None
        with pytest.raises(ValueError):
            audit(db, actor, "credit.unknown", None, None, None, None)
