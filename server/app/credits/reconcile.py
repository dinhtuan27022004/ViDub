"""Đối soát sổ credit (Luồng credit mục 13): python -m app.billing.reconcile --check|--fix.

Kiểm:
- balance_mismatch: users.balance khác SUM(credit_ledger.amount) của tài khoản (sửa: đặt lại users.balance
  bằng tổng sổ, vì sổ chỉ thêm dòng là nguồn sự thật).
- balance_after_mismatch: balance_after của dòng sổ mới nhất khác users.balance (chỉ báo; thường đi cùng
  balance_mismatch).
- stale_hold: khoản giữ held mà job đã kết thúc (completed, failed, cancelled) hoặc không còn (sửa: chốt theo
  trạng thái job như orchestrator: completed thì trừ, failed/cancelled theo công tắc tự hoàn, mất job
  thì hoàn).
- hold_without_entry: khoản giữ không có dòng hold −amount (chỉ báo).
- settle_entry_missing: khoản giữ charged/released thiếu dòng charge/release tương ứng (sửa: ghi bù dòng còn
  thiếu, release thì cộng lại credit).
- order_entry_missing / order_entry_unexpected: đơn succeeded/refunded thiếu dòng purchase, đơn refunded thiếu
  dòng purchase_reversal, hoặc có dòng purchase của đơn chưa thành công (chỉ báo).
Mọi thay đổi đi qua CreditService và khoá theo thứ tự jobs, users, credit_holds.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.enums import HoldStatus, LedgerType, OrderStatus
from app.credits import service as credits
from app.db.models import CreditHold, CreditLedgerEntry, Job, Order, User
from app.db.session import lock_job, lock_user

TERMINAL_JOB_STATUSES: tuple[str, ...] = ("completed", "failed", "cancelled")


@dataclass(frozen=True, slots=True)
class Problem:
    """Một sai lệch tìm được; fixable cho biết --fix sửa được hay không."""

    kind: str
    subject: str
    detail: str
    fixable: bool


@dataclass(slots=True)
class ReconcileReport:
    problems: list[Problem] = field(default_factory=list)
    fixed: list[Problem] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


# ---- Kiểm ----
def _balance_problems(db: Session) -> Iterable[Problem]:
    ledger_sum = (
        select(CreditLedgerEntry.user_id, func.sum(CreditLedgerEntry.amount).label("total"))
        .group_by(CreditLedgerEntry.user_id)
        .subquery()
    )
    rows = db.execute(
        select(User.id, User.balance, func.coalesce(ledger_sum.c.total, 0))
        .outerjoin(ledger_sum, ledger_sum.c.user_id == User.id)
        .where(User.balance != func.coalesce(ledger_sum.c.total, 0))
        .order_by(User.id)
    ).all()
    for user_id, balance, total in rows:
        yield Problem(
            "balance_mismatch",
            user_id,
            f"users.balance = {balance}, tổng sổ = {int(total)}",
            fixable=int(total) >= 0,
        )
    latest = (
        select(
            CreditLedgerEntry.user_id,
            CreditLedgerEntry.balance_after,
            func.row_number()
            .over(partition_by=CreditLedgerEntry.user_id, order_by=CreditLedgerEntry.seq.desc())
            .label("rn"),
        )
    ).subquery()
    rows = db.execute(
        select(User.id, User.balance, latest.c.balance_after)
        .join(latest, latest.c.user_id == User.id)
        .where(latest.c.rn == 1, latest.c.balance_after != User.balance)
        .order_by(User.id)
    ).all()
    for user_id, balance, balance_after in rows:
        yield Problem(
            "balance_after_mismatch",
            user_id,
            f"balance_after mới nhất = {balance_after}, users.balance = {balance}",
            fixable=False,
        )


def _hold_problems(db: Session) -> Iterable[Problem]:
    rows = db.execute(
        select(CreditHold, Job.status)
        .outerjoin(Job, Job.id == CreditHold.job_id)
        .where(CreditHold.status == HoldStatus.HELD.value)
        .order_by(CreditHold.id)
    ).all()
    for hold, job_status in rows:
        if job_status is None:
            yield Problem("stale_hold", hold.id, f"job {hold.job_id} không còn", fixable=True)
        elif job_status not in credits.ACTIVE_JOB_STATUSES:
            yield Problem("stale_hold", hold.id, f"job {hold.job_id} đã {job_status}", fixable=True)

    entries: dict[tuple[str, str], CreditLedgerEntry] = {}
    for entry in db.scalars(
        select(CreditLedgerEntry).where(
            CreditLedgerEntry.hold_id.is_not(None),
            CreditLedgerEntry.type.in_(
                (LedgerType.HOLD.value, LedgerType.CHARGE.value, LedgerType.RELEASE.value)
            ),
        )
    ):
        entries[(entry.hold_id or "", entry.type)] = entry
    for hold in db.scalars(select(CreditHold).order_by(CreditHold.id)):
        hold_entry = entries.get((hold.id, LedgerType.HOLD.value))
        if hold_entry is None or hold_entry.amount != -hold.amount:
            yield Problem("hold_without_entry", hold.id, f"thiếu dòng hold −{hold.amount}", fixable=False)
        if hold.status == HoldStatus.CHARGED.value and (hold.id, LedgerType.CHARGE.value) not in entries:
            yield Problem("settle_entry_missing", hold.id, "khoản charged thiếu dòng charge", fixable=True)
        if hold.status == HoldStatus.RELEASED.value:
            release = entries.get((hold.id, LedgerType.RELEASE.value))
            if release is None:
                yield Problem(
                    "settle_entry_missing", hold.id, f"khoản released thiếu dòng release +{hold.amount}", True
                )
            elif release.amount != hold.amount:
                yield Problem(
                    "settle_entry_missing",
                    hold.id,
                    f"dòng release +{release.amount} khác khoản giữ {hold.amount}",
                    fixable=False,
                )


def _order_problems(db: Session) -> Iterable[Problem]:
    purchases = {
        entry.order_id: entry
        for entry in db.scalars(
            select(CreditLedgerEntry).where(CreditLedgerEntry.type == LedgerType.PURCHASE.value)
        )
    }
    reversals = {
        entry.order_id
        for entry in db.scalars(
            select(CreditLedgerEntry).where(CreditLedgerEntry.type == LedgerType.PURCHASE_REVERSAL.value)
        )
    }
    for order in db.scalars(select(Order).order_by(Order.id)):
        paid = order.status in (OrderStatus.SUCCEEDED.value, OrderStatus.REFUNDED.value)
        if paid and order.id not in purchases:
            yield Problem("order_entry_missing", order.id, f"đơn {order.status} thiếu dòng purchase", False)
        if not paid and order.id in purchases:
            yield Problem(
                "order_entry_unexpected", order.id, f"đơn {order.status} lại có dòng purchase", False
            )
        if order.status == OrderStatus.REFUNDED.value and order.id not in reversals:
            yield Problem("order_entry_missing", order.id, "đơn refunded thiếu dòng purchase_reversal", False)


def check(db: Session) -> list[Problem]:
    """Mọi sai lệch hiện có (chỉ đọc)."""
    return [*_hold_problems(db), *_balance_problems(db), *_order_problems(db)]


# ---- Sửa ----
def _fix_stale_hold(db: Session, hold_id: str) -> bool:
    job_id = db.scalar(select(CreditHold.job_id).where(CreditHold.id == hold_id))
    if job_id is None:
        return False
    job = lock_job(db, job_id)
    if job is None:
        outcome: credits.SettleOutcome = "deleted"
    elif job.status in TERMINAL_JOB_STATUSES:
        outcome = job.status  # type: ignore[assignment]
    else:
        return False
    return credits.settle_hold(db, hold_id, outcome, job=job) is not None


def _fix_settle_entry(db: Session, hold_id: str) -> bool:
    owner_id = db.scalar(select(CreditHold.user_id).where(CreditHold.id == hold_id))
    if owner_id is None:
        return False
    user = lock_user(db, owner_id)
    hold = db.get(CreditHold, hold_id)
    if user is None or hold is None:
        return False
    if hold.status == HoldStatus.CHARGED.value:
        key = credits.charge_key(hold.id)
        if credits.entry_by_key(db, key) is not None:
            return False
        credits.write_settle_entry(db, user, hold, released=False)
        return True
    if hold.status == HoldStatus.RELEASED.value:
        key = credits.release_key(hold.id)
        if credits.entry_by_key(db, key) is not None:
            return False
        credits.write_settle_entry(db, user, hold, released=True)
        return True
    return False


def _fix_balance(db: Session, user_id: str) -> bool:
    user = lock_user(db, user_id)
    if user is None:
        return False
    total = int(
        db.scalar(
            select(func.coalesce(func.sum(CreditLedgerEntry.amount), 0)).where(
                CreditLedgerEntry.user_id == user_id
            )
        )
        or 0
    )
    if total < 0 or total == user.balance:
        return False
    credits.set_balance_from_ledger(db, user, total)
    return True


def fix(db: Session) -> ReconcileReport:
    """Sửa các sai lệch sửa được (khoản giữ treo trước, rồi dòng chốt thiếu, cuối cùng số dư), rồi kiểm lại.
    Người gọi commit."""
    report = ReconcileReport()
    for problem in check(db):
        if problem.kind == "stale_hold" and _fix_stale_hold(db, problem.subject):
            report.fixed.append(problem)
    for problem in check(db):
        if (
            problem.kind == "settle_entry_missing"
            and problem.fixable
            and _fix_settle_entry(db, problem.subject)
        ):
            report.fixed.append(problem)
    for problem in check(db):
        if problem.kind == "balance_mismatch" and problem.fixable and _fix_balance(db, problem.subject):
            report.fixed.append(problem)
    db.flush()
    report.problems = check(db)
    return report


__all__ = ["Problem", "ReconcileReport", "check", "fix"]
