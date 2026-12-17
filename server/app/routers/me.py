"""Router me: Trang chủ.

Endpoint: GET /me/dashboard (CurrentUser).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from fastapi import APIRouter
from sqlalchemy import func, select

from app.auth.deps import CurrentUser
from app.core.enums import HoldStatus, JobStatus
from app.core.job_views import status_counts, thumbnail_url
from app.core.timeutil import VN_TZ, ensure_utc, vn_day_bounds, vn_day_start_utc, vn_last_days
from app.db.models import CreditHold, Job, User
from app.db.session import DbSession
from app.schemas.common import error_responses
from app.schemas.me import (
    DashboardHeld,
    DashboardRecentJob,
    DashboardResponse,
    DashboardStatusCounts,
    DashboardUsageDay,
)

router = APIRouter(tags=["me"])

USAGE_DAYS = 10
RECENT_JOBS = 4


@router.get(
    "/me/dashboard",
    response_model=DashboardResponse,
    summary="Số liệu cho Trang chủ: số dư, credit đang giữ, credit đã dùng 10 ngày qua, "
    "dự án theo trạng thái và 4 dự án gần đây",
    responses=error_responses(401),
)
def dashboard(user: CurrentUser, db: DbSession) -> DashboardResponse:
    """Một lần gọi đủ cho Trang chủ (F77).

    - balance: users.balance; held: {credits: tổng credit_holds held, jobs: số job có khoản held}.
    - usage_by_day: 10 ngày gần nhất theo giờ Asia/Ho_Chi_Minh, kể cả hôm nay (timeutil.vn_last_days(10)), mỗi
      ngày là tổng amount của credit_holds charged theo settled_at; usage_total là tổng 10 ngày. Khoản
      đang giữ không tính vào biểu đồ.
    - status_counts: mọi job của người gọi theo 7 trạng thái (như GET /jobs); total_jobs là tổng.
    - recent_jobs: 4 job mới nhất theo created_at; thumbnail_url /api/v1/jobs/{id}/outputs/thumbnail khi có
      ảnh (null khi chưa có), error_code = job.error.code khi failed.
    Không có trạng thái hệ thống trong response (F39).
    """
    balance = db.scalar(select(User.balance).where(User.id == user.id))
    held_credits, held_jobs = db.execute(
        select(
            func.coalesce(func.sum(CreditHold.amount), 0),
            func.count(func.distinct(CreditHold.job_id)),
        ).where(CreditHold.user_id == user.id, CreditHold.status == HoldStatus.HELD.value)
    ).one()

    days = vn_last_days(USAGE_DAYS)
    start = vn_day_start_utc(days[0])
    end = vn_day_bounds(days[-1])[1]
    usage: dict[date, int] = defaultdict(int)
    for settled_at, amount in db.execute(
        select(CreditHold.settled_at, CreditHold.amount).where(
            CreditHold.user_id == user.id,
            CreditHold.status == HoldStatus.CHARGED.value,
            CreditHold.settled_at >= start,
            CreditHold.settled_at < end,
        )
    ).all():
        if settled_at is not None:
            usage[ensure_utc(settled_at).astimezone(VN_TZ).date()] += int(amount)
    usage_by_day = [DashboardUsageDay(date=day, credits=usage.get(day, 0)) for day in days]

    counts = status_counts(db, user.id)
    recent = db.scalars(
        select(Job)
        .where(Job.owner_id == user.id)
        .order_by(Job.created_at.desc(), Job.id.desc())
        .limit(RECENT_JOBS)
    ).all()
    recent_jobs = [
        DashboardRecentJob(
            id=job.id,
            title=job.title,
            status=job.status,  # type: ignore[arg-type]
            duration=job.duration,
            current_stage=job.current_stage,  # type: ignore[arg-type]
            error_code=(
                str((job.error or {}).get("code"))
                if job.status == JobStatus.FAILED and (job.error or {}).get("code")
                else None
            ),
            thumbnail_url=thumbnail_url(job),
            created_at=job.created_at,
        )
        for job in recent
    ]
    return DashboardResponse(
        balance=int(balance if balance is not None else user.balance),
        held=DashboardHeld(credits=int(held_credits), jobs=int(held_jobs)),
        usage_by_day=usage_by_day,
        usage_total=sum(item.credits for item in usage_by_day),
        status_counts=DashboardStatusCounts(**counts),
        total_jobs=sum(counts.values()),
        recent_jobs=recent_jobs,
    )
