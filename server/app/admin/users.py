"""Truy vấn và thao tác của khu quản trị cho tài khoản người dùng (router app/routers/admin/users.py).

- `stats(db, range_days)`: số liệu trang Tổng quan (GET /admin/stats). Ngày theo giờ Asia/Ho_Chi_Minh; tài
  khoản hệ thống usr_00000001 và job exempt (billing_kind exempt) không vào số liệu.
- `list_users`, `user_detail`: danh sách và chi tiết người dùng (bonus + purchased + adjusted − charged − held
  = balance, ADR 0603).
- `job_billing(job, hold)`: khoản tính credit của lượt hiện tại theo dạng billing của GET /jobs/{job_id}.
- `lock_account`, `unlock_account`: khoá, mở khoá kèm admin_audit_log (người gọi commit).
- `list_jobs`: video của mọi người dùng (GET /admin/jobs), chỉ đọc.
Hàm không commit; endpoint commit.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import Select, and_, func, or_, select, tuple_
from sqlalchemy.orm import Session, aliased

from app.admin.audit import audit
from app.billing.providers import revenue_providers
from app.core.enums import (
    AuditAction,
    BillingKind,
    BillingStatus,
    HoldStatus,
    JobStatus,
    LedgerType,
    OrderStatus,
    SettledReason,
    UserRole,
    UserStatus,
)
from app.core.pagination import PageParams, paginate
from app.core.timeutil import (
    VN_TZ,
    utcnow,
    vn_date_range,
    vn_last_days,
    vn_month_start_utc,
    vn_today,
    vn_week_start_utc,
)
from app.db.models import CreditHold, CreditLedgerEntry, Job, Order, User
from app.db.session import lock_user
from app.errors import ApiError, validation_error
from app.ids import SYSTEM_USER_ID, IdPrefix, is_valid_id
from app.schemas.admin import (
    AdminJobBilling,
    AdminJobItem,
    AdminJobOwner,
    AdminStatsResponse,
    AdminUserCredits,
    AdminUserDetailResponse,
    AdminUserJobCounts,
    AdminUserListItem,
    AdminUserLock,
    AdminUserProfile,
    AdminUserRecentJob,
    DailyCredits,
    StatsIncident,
    StatsQueue,
    StatsRecentOrder,
    StatsTiles,
    UserLockStateResponse,
)
from app.schemas.credits import ActorRef

STATS_RANGE_DAYS: dict[str, int] = {"7d": 7, "14d": 14, "30d": 30}
RECENT_ORDERS_LIMIT = 5
INCIDENTS_LIMIT = 20
RECENT_JOBS_LIMIT = 5
IN_PROGRESS_STATUSES: tuple[str, ...] = (
    JobStatus.QUEUED.value,
    JobStatus.RUNNING.value,
    JobStatus.AWAITING_SPEAKERS.value,
    JobStatus.AWAITING_REVIEW.value,
)
ADJUSTED_TYPES: tuple[str, ...] = (
    LedgerType.ADJUST.value,
    LedgerType.PURCHASE_REVERSAL.value,
    LedgerType.EXPIRE.value,
)


# ---- Trợ giúp chung ----
def _counted_job() -> Any:
    """Điều kiện job tính vào số liệu: không thuộc tài khoản hệ thống, không exempt."""
    return and_(
        Job.owner_id != SYSTEM_USER_ID,
        or_(Job.billing_kind.is_(None), Job.billing_kind != BillingKind.EXEMPT.value),
    )


def check_day_range(from_day: date | None, to_day: date | None) -> tuple[Any, Any]:
    """[from 00:00, to+1 00:00) giờ Việt Nam; from sau to là 400 VALIDATION_ERROR (field from)."""
    try:
        return vn_date_range(from_day, to_day)
    except ValueError:
        raise validation_error([("from", "from phải trước hoặc bằng to")]) from None


def load_target_user(db: Session, user_id: str, *, for_update: bool = False) -> User:
    """Tài khoản đích của thao tác quản trị; không có hoặc sai dạng: 404 USER_NOT_FOUND.

    Tài khoản hệ thống trả về như mọi tài khoản; người gọi tự quyết 404 (xem) hay 403 (thao tác).
    """
    if not is_valid_id(user_id, IdPrefix.USER):
        raise ApiError("USER_NOT_FOUND")
    user = lock_user(db, user_id) if for_update else db.get(User, user_id)
    if user is None:
        raise ApiError("USER_NOT_FOUND")
    return user


def actor_ref(db: Session, user_id: str | None) -> ActorRef | None:
    """{id, display_name} của người thực hiện; None khi không có."""
    if user_id is None:
        return None
    actor = db.get(User, user_id)
    if actor is None:
        return None
    return ActorRef(id=actor.id, display_name=actor.display_name)


def user_lock(db: Session, user: User) -> AdminUserLock | None:
    """Thông tin khoá khi status locked; locked_by null khi khoá bằng script (ADR 0603)."""
    if user.status != UserStatus.LOCKED:
        return None
    return AdminUserLock(
        # Khoá bằng script cũ có thể thiếu locked_at: dùng created_at để luôn có mốc thời gian.
        locked_at=user.locked_at or user.created_at,
        reason=user.locked_reason,
        locked_by=actor_ref(db, user.locked_by),
    )


def held_by_user(db: Session, user_ids: Sequence[str]) -> dict[str, int]:
    if not user_ids:
        return {}
    rows = db.execute(
        select(CreditHold.user_id, func.coalesce(func.sum(CreditHold.amount), 0))
        .where(CreditHold.user_id.in_(user_ids), CreditHold.status == HoldStatus.HELD.value)
        .group_by(CreditHold.user_id)
    ).all()
    return {user_id: int(total) for user_id, total in rows}


# ---- Billing của một job ----
def current_holds(db: Session, jobs: Sequence[Job]) -> dict[str, CreditHold]:
    """Khoản giữ của lượt hiện tại (job_id, run_no) cho mỗi job; nhiều khoản thì lấy khoản mới nhất."""
    if not jobs:
        return {}
    keys = [(job.id, job.run_no) for job in jobs]
    rows = db.scalars(
        select(CreditHold)
        .where(tuple_(CreditHold.job_id, CreditHold.run_no).in_(keys))
        .order_by(CreditHold.created_at)
    ).all()
    return {hold.job_id: hold for hold in rows}


def credits_spent(db: Session, job_ids: Sequence[str]) -> dict[str, int]:
    """Tổng credit_holds charged theo job (mọi lượt)."""
    if not job_ids:
        return {}
    rows = db.execute(
        select(CreditHold.job_id, func.coalesce(func.sum(CreditHold.amount), 0))
        .where(CreditHold.job_id.in_(job_ids), CreditHold.status == HoldStatus.CHARGED.value)
        .group_by(CreditHold.job_id)
    ).all()
    return {job_id: int(total) for job_id, total in rows}


def job_billing(job: Job, hold: CreditHold | None) -> AdminJobBilling | None:
    """billing của lượt hiện tại: exempt; khoản giữ (held, charged, released); lượt miễn phí (free); job chưa
    có cách tính credit thì None."""
    if job.billing_kind == BillingKind.EXEMPT:
        return AdminJobBilling(kind="exempt", status="exempt", credits=0, run_no=job.run_no, hold_id=None)
    if hold is not None:
        kind = job.billing_kind or (
            BillingKind.NEW_VERSION.value
            if hold.purpose == BillingKind.NEW_VERSION
            else BillingKind.DUB.value
        )
        return AdminJobBilling(
            kind=kind,  # type: ignore[arg-type]
            status=hold.status,  # type: ignore[arg-type]
            credits=hold.amount,
            run_no=hold.run_no,
            hold_id=hold.id,
        )
    if job.billing_kind is None:
        return None
    return AdminJobBilling(
        kind=job.billing_kind,  # type: ignore[arg-type]
        status=BillingStatus.FREE.value,  # type: ignore[arg-type]
        credits=0,
        run_no=job.run_no,
        hold_id=None,
    )


def _error_code(job: Job) -> str | None:
    error = job.error if isinstance(job.error, dict) else None
    code = error.get("code") if error else None
    return code if isinstance(code, str) else None


# ---- GET /admin/stats ----
def queue_summary(running: int, queued: int) -> str:
    """Câu tóm tắt hàng đợi, ví dụ “1 video đang xử lý, 3 video đang xếp hàng”."""
    if running == 0 and queued == 0:
        return "Không có video nào đang xử lý hoặc xếp hàng"
    return f"{running} video đang xử lý, {queued} video đang xếp hàng"


def stats(db: Session, range_key: str) -> AdminStatsResponse:
    now = utcnow()
    today = vn_today()
    month_start = vn_month_start_utc(today)
    week_start = vn_week_start_utc(today)
    today_start = vn_date_range(today, None)[0]
    day_ago = now - timedelta(hours=24)
    counted_user = and_(User.id != SYSTEM_USER_ID, User.role == UserRole.USER.value)

    users_total = int(db.scalar(select(func.count()).select_from(User).where(counted_user)) or 0)
    users_new = int(
        db.scalar(select(func.count()).select_from(User).where(counted_user, User.created_at >= week_start))
        or 0
    )
    jobs_today = int(
        db.scalar(select(func.count()).select_from(Job).where(_counted_job(), Job.created_at >= today_start))
        or 0
    )
    charged = and_(
        CreditHold.status == HoldStatus.CHARGED.value,
        CreditHold.user_id != SYSTEM_USER_ID,
        CreditHold.settled_at.is_not(None),
    )
    credits_month = int(
        db.scalar(
            select(func.coalesce(func.sum(CreditHold.amount), 0)).where(
                charged, CreditHold.settled_at >= month_start
            )
        )
        or 0
    )
    # Cổng thật đang bật: doanh thu chỉ là tiền thật, bỏ đơn thanh toán thử (docs/adr/1029).
    counted = revenue_providers()
    revenue_scope = [Order.provider.in_(counted)] if counted is not None else []
    revenue_month = int(
        db.scalar(
            select(func.coalesce(func.sum(Order.amount_vnd), 0)).where(
                Order.status == OrderStatus.SUCCEEDED.value,
                Order.user_id != SYSTEM_USER_ID,
                func.coalesce(Order.paid_at, Order.created_at) >= month_start,
                *revenue_scope,
            )
        )
        or 0
    )
    failed_at = func.coalesce(Job.finished_at, Job.updated_at)
    failed_24h_filter = and_(_counted_job(), Job.status == JobStatus.FAILED.value, failed_at >= day_ago)
    jobs_failed = int(db.scalar(select(func.count()).select_from(Job).where(failed_24h_filter)) or 0)

    # Biểu đồ credit đã dùng theo ngày (giờ Việt Nam), cũ trước mới sau.
    days = vn_last_days(STATS_RANGE_DAYS[range_key], today)
    range_start = vn_date_range(days[0], None)[0]
    local_day = func.date(func.timezone(str(VN_TZ), CreditHold.settled_at))
    daily_rows = db.execute(
        select(local_day, func.coalesce(func.sum(CreditHold.amount), 0))
        .where(charged, CreditHold.settled_at >= range_start)
        .group_by(local_day)
    ).all()
    daily = {row[0]: int(row[1]) for row in daily_rows}
    credits_daily = [DailyCredits(date=day, credits=daily.get(day, 0)) for day in days]

    queue_rows = db.execute(
        select(Job.status, func.count())
        .where(_counted_job(), Job.status.in_(IN_PROGRESS_STATUSES))
        .group_by(Job.status)
    ).all()
    queue_counts = {status: int(count) for status, count in queue_rows}
    running = queue_counts.get(JobStatus.RUNNING.value, 0)
    queued = queue_counts.get(JobStatus.QUEUED.value, 0)
    queue = StatsQueue(
        running=running,
        queued=queued,
        awaiting_speakers=queue_counts.get(JobStatus.AWAITING_SPEAKERS.value, 0),
        awaiting_review=queue_counts.get(JobStatus.AWAITING_REVIEW.value, 0),
        summary=queue_summary(running, queued),
    )

    order_rows = db.execute(
        select(Order, User.display_name)
        .join(User, User.id == Order.user_id)
        .where(Order.user_id != SYSTEM_USER_ID)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .limit(RECENT_ORDERS_LIMIT)
    ).all()
    recent_orders = [
        StatsRecentOrder(
            id=order.id,
            user=name,
            pack_name=order.pack_name,
            amount_vnd=order.amount_vnd,
            status=order.status,  # type: ignore[arg-type]
        )
        for order, name in order_rows
    ]

    refunded = (
        select(func.coalesce(func.sum(CreditHold.amount), 0))
        .where(
            CreditHold.job_id == Job.id,
            CreditHold.run_no == Job.run_no,
            CreditHold.status == HoldStatus.RELEASED.value,
            CreditHold.settled_reason == SettledReason.FAILED.value,
        )
        .scalar_subquery()
    )
    incident_rows = db.execute(
        select(Job, User.display_name, refunded)
        .join(User, User.id == Job.owner_id)
        .where(failed_24h_filter)
        .order_by(failed_at.desc(), Job.id.desc())
        .limit(INCIDENTS_LIMIT)
    ).all()
    incidents = [
        StatsIncident(
            job_id=job.id,
            title=job.title,
            user=name,
            error_code=_error_code(job) or "STAGE_FAILED",
            refunded_credits=int(refunded_credits or 0),
        )
        for job, name, refunded_credits in incident_rows
    ]

    return AdminStatsResponse(
        generated_at=now,
        tiles=StatsTiles(
            users_total=users_total,
            users_new_this_week=users_new,
            jobs_today=jobs_today,
            credits_used_this_month=credits_month,
            revenue_this_month_vnd=revenue_month,
            jobs_failed_24h=jobs_failed,
        ),
        credits_used_daily=credits_daily,
        queue=queue,
        recent_orders=recent_orders,
        incidents=incidents,
    )


# ---- GET /admin/users ----
@dataclass(frozen=True, slots=True)
class UserFilters:
    q: str | None
    status: str | None
    role: str | None
    sort: str


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_users(db: Session, filters: UserFilters, paging: PageParams) -> tuple[list[AdminUserListItem], int]:
    """Tài khoản (trừ tài khoản hệ thống) có lọc; sort luôn giảm dần, null xếp cuối (ADR 0605)."""
    held_sub = (
        select(func.coalesce(func.sum(CreditHold.amount), 0))
        .where(CreditHold.user_id == User.id, CreditHold.status == HoldStatus.HELD.value)
        .scalar_subquery()
    )
    jobs_sub = select(func.count()).select_from(Job).where(Job.owner_id == User.id).scalar_subquery()
    stmt: Select[Any] = select(User, held_sub.label("held"), jobs_sub.label("jobs")).where(
        User.id != SYSTEM_USER_ID
    )
    if filters.q is not None and filters.q.strip():
        pattern = "%" + _escape_like(filters.q.strip().lower()) + "%"
        stmt = stmt.where(
            or_(
                func.lower(User.email).like(pattern, escape="\\"),
                func.lower(User.display_name).like(pattern, escape="\\"),
            )
        )
    if filters.status is not None:
        stmt = stmt.where(User.status == filters.status)
    if filters.role is not None:
        stmt = stmt.where(User.role == filters.role)
    primary = {
        "last_active_at": User.last_active_at.desc().nulls_last(),
        "created_at": User.created_at.desc(),
        "balance": User.balance.desc(),
        "jobs": jobs_sub.desc(),
    }[filters.sort]
    stmt = stmt.order_by(primary, User.created_at.desc(), User.id.desc())
    rows, total = paginate(db, stmt, paging, scalars=False)
    items = [
        AdminUserListItem(
            id=user.id,
            display_name=user.display_name,
            email=user.email,
            role=user.role,  # type: ignore[arg-type]
            status=user.status,  # type: ignore[arg-type]
            balance=user.balance,
            held=int(held or 0),
            jobs=int(jobs or 0),
            created_at=user.created_at,
            last_active_at=user.last_active_at,
        )
        for user, held, jobs in rows
    ]
    return items, total


# ---- GET /admin/users/{user_id} ----
def user_detail(db: Session, user_id: str) -> AdminUserDetailResponse:
    """Hồ sơ, tổng hợp credit, đếm job và 5 job gần nhất; tài khoản hệ thống là 404 USER_NOT_FOUND."""
    user = load_target_user(db, user_id)
    if user.id == SYSTEM_USER_ID:
        raise ApiError("USER_NOT_FOUND")

    ledger_rows = db.execute(
        select(CreditLedgerEntry.type, func.coalesce(func.sum(CreditLedgerEntry.amount), 0))
        .where(CreditLedgerEntry.user_id == user.id)
        .group_by(CreditLedgerEntry.type)
    ).all()
    by_type = {kind: int(total) for kind, total in ledger_rows}
    hold_rows = db.execute(
        select(CreditHold.status, func.coalesce(func.sum(CreditHold.amount), 0))
        .where(CreditHold.user_id == user.id)
        .group_by(CreditHold.status)
    ).all()
    by_hold = {status: int(total) for status, total in hold_rows}
    credits = AdminUserCredits(
        balance=user.balance,
        held=by_hold.get(HoldStatus.HELD.value, 0),
        bonus=by_type.get(LedgerType.SIGNUP_BONUS.value, 0),
        purchased=by_type.get(LedgerType.PURCHASE.value, 0),
        adjusted=sum(by_type.get(kind, 0) for kind in ADJUSTED_TYPES),
        charged=by_hold.get(HoldStatus.CHARGED.value, 0),
    )

    count_rows = db.execute(
        select(Job.status, func.count()).where(Job.owner_id == user.id).group_by(Job.status)
    ).all()
    counts = {status: int(count) for status, count in count_rows}
    jobs = AdminUserJobCounts(
        total=sum(counts.values()),
        completed=counts.get(JobStatus.COMPLETED.value, 0),
        failed=counts.get(JobStatus.FAILED.value, 0),
        cancelled=counts.get(JobStatus.CANCELLED.value, 0),
        in_progress=sum(counts.get(status, 0) for status in IN_PROGRESS_STATUSES),
    )

    recent = list(
        db.scalars(
            select(Job)
            .where(Job.owner_id == user.id)
            .order_by(Job.created_at.desc(), Job.id.desc())
            .limit(RECENT_JOBS_LIMIT)
        ).all()
    )
    holds = current_holds(db, recent)
    spent = credits_spent(db, [job.id for job in recent])
    recent_jobs = [
        AdminUserRecentJob(
            id=job.id,
            title=job.title,
            status=job.status,  # type: ignore[arg-type]
            runs=job.run_no,
            credits_spent=spent.get(job.id, 0),
            error_code=_error_code(job),
            billing=job_billing(job, holds.get(job.id)),
        )
        for job in recent
    ]

    profile = AdminUserProfile(
        id=user.id,
        display_name=user.display_name,
        email=user.email,
        role=user.role,  # type: ignore[arg-type]
        status=user.status,  # type: ignore[arg-type]
        lock=user_lock(db, user),
        created_at=user.created_at,
        last_active_at=user.last_active_at,
    )
    return AdminUserDetailResponse(user=profile, credits=credits, jobs=jobs, recent_jobs=recent_jobs)


# ---- Khoá, mở khoá ----
def lock_state(db: Session, user: User) -> UserLockStateResponse:
    return UserLockStateResponse(
        id=user.id,
        status=user.status,  # type: ignore[arg-type]
        lock=user_lock(db, user),
        balance=user.balance,
    )


def lock_account(
    db: Session, admin: User, user_id: str, reason: str, *, ip: str | None
) -> UserLockStateResponse:
    """Khoá tài khoản user: status locked, locked_at, locked_reason, locked_by, tăng session_version (phiên
    đang mở nhận 401 ở lần gọi sau) và ghi audit user.lock. Đã khoá thì trả trạng thái hiện tại, không ghi
    audit. Tài khoản admin (kể cả chính mình) hoặc tài khoản hệ thống: 403 FORBIDDEN."""
    user = load_target_user(db, user_id, for_update=True)
    if user.id == SYSTEM_USER_ID or user.role == UserRole.ADMIN:
        raise ApiError(
            "FORBIDDEN",
            "Không khoá được tài khoản quản trị hoặc tài khoản hệ thống.",
            {"reason": "target_is_admin" if user.id != SYSTEM_USER_ID else "system_account"},
        )
    if user.status == UserStatus.LOCKED:
        return lock_state(db, user)
    before = {"status": user.status, "session_version": user.session_version}
    user.status = UserStatus.LOCKED.value
    user.locked_at = utcnow()
    user.locked_reason = reason
    user.locked_by = admin.id
    user.session_version = user.session_version + 1
    db.flush()
    after = {"status": user.status, "session_version": user.session_version}
    audit(db, admin, AuditAction.USER_LOCK, user, before, after, reason, ip=ip)
    return lock_state(db, user)


def unlock_account(
    db: Session, admin: User, user_id: str, reason: str | None, *, ip: str | None
) -> UserLockStateResponse:
    """Mở khoá: status active, xoá locked_at, locked_reason, locked_by; ghi audit user.unlock. Đang active
    thì trả trạng thái hiện tại. Tài khoản hệ thống: 403 FORBIDDEN."""
    user = load_target_user(db, user_id, for_update=True)
    if user.id == SYSTEM_USER_ID:
        raise ApiError(
            "FORBIDDEN", "Không thao tác được trên tài khoản hệ thống.", {"reason": "system_account"}
        )
    if user.status == UserStatus.ACTIVE:
        return lock_state(db, user)
    before = {
        "status": user.status,
        "locked_reason": user.locked_reason,
        "locked_by": user.locked_by,
    }
    user.status = UserStatus.ACTIVE.value
    user.locked_at = None
    user.locked_reason = None
    user.locked_by = None
    db.flush()
    audit(db, admin, AuditAction.USER_UNLOCK, user, before, {"status": user.status}, reason, ip=ip)
    return lock_state(db, user)


# ---- GET /admin/jobs ----
@dataclass(frozen=True, slots=True)
class JobFilters:
    user_id: str | None
    status: str | None
    from_day: date | None
    to_day: date | None


def list_jobs(db: Session, filters: JobFilters, paging: PageParams) -> tuple[list[AdminJobItem], int]:
    """Video của mọi người dùng, mới nhất trước; from/to lọc created_at theo ngày giờ Việt Nam."""
    start, end = check_day_range(filters.from_day, filters.to_day)
    owner = aliased(User)
    stmt: Select[Any] = select(Job, owner.display_name).join(owner, owner.id == Job.owner_id)
    if filters.user_id is not None:
        stmt = stmt.where(Job.owner_id == filters.user_id)
    if filters.status is not None:
        stmt = stmt.where(Job.status == filters.status)
    if start is not None:
        stmt = stmt.where(Job.created_at >= start)
    if end is not None:
        stmt = stmt.where(Job.created_at < end)
    stmt = stmt.order_by(Job.created_at.desc(), Job.id.desc())
    rows, total = paginate(db, stmt, paging, scalars=False)
    jobs = [job for job, _ in rows]
    holds = current_holds(db, jobs)
    spent = credits_spent(db, [job.id for job in jobs])
    items = [
        AdminJobItem(
            id=job.id,
            title=job.title,
            owner=AdminJobOwner(id=job.owner_id, display_name=name),
            status=job.status,  # type: ignore[arg-type]
            duration=job.duration,
            billing=job_billing(job, holds.get(job.id)),
            credits_spent=spent.get(job.id, 0),
            error_code=_error_code(job),
            created_at=job.created_at,
        )
        for job, name in rows
    ]
    return items, total


__all__ = [
    "JobFilters",
    "actor_ref",
    "UserFilters",
    "check_day_range",
    "current_holds",
    "credits_spent",
    "job_billing",
    "list_jobs",
    "list_users",
    "load_target_user",
    "lock_account",
    "queue_summary",
    "stats",
    "unlock_account",
    "user_detail",
    "user_lock",
]
