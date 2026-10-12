"""Tiện ích dùng chung cho test credit và thanh toán (test_credits_*, test_billing_*)."""

from __future__ import annotations

import dataclasses
import uuid
from typing import Any

from sqlalchemy import func, select

from app.billing import service as billing
from app.credits import service as credits
from app.db.models import CreditHold, CreditLedgerEntry, Job, User
from app.db.session import session_scope
from app.ids import SYSTEM_USER_ID

TOPUP_REASON = "Nạp credit cho kiểm thử tự động"


def fund(user_id: str, amount: int) -> int:
    """Cộng credit qua CreditService (dòng adjust của tài khoản hệ thống) để sổ luôn khớp số dư."""
    remaining = amount
    while remaining > 0:
        step = min(remaining, credits.ADJUST_MAX_ABS)
        with session_scope() as db:
            credits.adjust(
                db,
                user_id=user_id,
                admin_id=SYSTEM_USER_ID,
                amount=step,
                reason=TOPUP_REASON,
                idempotency_key=f"test-{uuid.uuid4()}",
            )
        remaining -= step
    return balance_of(user_id)


def balance_of(user_id: str) -> int:
    with session_scope() as db:
        user = db.get(User, user_id)
        assert user is not None
        return user.balance


def ledger_sum(user_id: str) -> int:
    with session_scope() as db:
        return int(
            db.scalar(
                select(func.coalesce(func.sum(CreditLedgerEntry.amount), 0)).where(
                    CreditLedgerEntry.user_id == user_id
                )
            )
            or 0
        )


def entries_of(user_id: str) -> list[dict[str, Any]]:
    """Dòng sổ của tài khoản theo seq tăng dần (dạng dict để dùng sau khi đóng session)."""
    with session_scope() as db:
        rows = db.scalars(
            select(CreditLedgerEntry)
            .where(CreditLedgerEntry.user_id == user_id)
            .order_by(CreditLedgerEntry.seq)
        ).all()
        return [
            {
                "id": row.id,
                "type": row.type,
                "amount": row.amount,
                "balance_after": row.balance_after,
                "hold_id": row.hold_id,
                "job_id": row.job_id,
                "order_id": row.order_id,
                "admin_id": row.admin_id,
                "reason": row.reason,
                "memo": row.memo,
                "key": row.idempotency_key,
            }
            for row in rows
        ]


def hold_job(job_id: str, *, from_stage: Any = None, voice: str | None = None) -> str | None:
    """Báo giá rồi giữ tạm cho job (như POST /jobs hoặc rerun); trả hold_id hoặc None khi không tốn credit."""
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job is not None
        quote = credits.quote(db, job, from_stage, voice)
        created = credits.hold(db, user_id=job.owner_id, job=job, quote=quote)
        return created.id if created is not None else None


def settle_job(job_id: str, outcome: credits.SettleOutcome) -> CreditHold | None:
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job is not None
        return credits.settle_for_job(db, job, outcome)


def set_job(job_id: str, **values: Any) -> None:
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job is not None
        for key, value in values.items():
            setattr(job, key, value)


def pricing_with(**changes: Any) -> credits.PricingSnapshot:
    with session_scope() as db:
        return dataclasses.replace(credits.current_pricing(db), **changes)


def seed_packs() -> None:
    with session_scope() as db:
        billing.seed_billing(db)
