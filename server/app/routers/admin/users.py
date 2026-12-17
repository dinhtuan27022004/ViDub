"""Router admin.users: Tổng quan, người dùng và video của mọi người (khu quản trị).

Endpoint (AdminUser): GET /admin/stats, GET /admin/users, GET /admin/users/{user_id},
GET /admin/users/{user_id}/ledger, POST /admin/users/{user_id}/credits, POST /admin/users/{user_id}/lock,
POST /admin/users/{user_id}/unlock, GET /admin/jobs.
Tài khoản hệ thống usr_00000001 không hiện trong danh sách và không vào số liệu; thao tác lên nó trả 403.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response, status

from app.admin import users as admin_users
from app.admin.audit import audit
from app.auth.deps import AdminUser
from app.core.enums import AuditAction, UserRole
from app.core.pagination import PageParams, default_page
from app.core.query import BlankAsNone, blank_as
from app.core.request_context import client_ip
from app.credits import service as credit_service
from app.db.session import DbSession
from app.errors import ApiError
from app.ids import SYSTEM_USER_ID
from app.schemas.admin import (
    AdjustEntry,
    AdminJobPage,
    AdminJobStatus,
    AdminRoleValue,
    AdminStatsResponse,
    AdminStatusValue,
    AdminUserDetailResponse,
    AdminUserPage,
    AdminUserSort,
    CreditAdjustRequest,
    CreditAdjustResponse,
    StatsRange,
    UserLockRequest,
    UserLockStateResponse,
    UserUnlockRequest,
)
from app.schemas.common import error_responses
from app.schemas.credits import ActorRef, AdminLedgerItem, AdminLedgerPage, LedgerCategory

router = APIRouter(tags=["admin"])

DefaultPage = Annotated[PageParams, Depends(default_page)]
UserIdPath = Annotated[str, Path(description="ID tài khoản, ví dụ usr_4k8m2q7x")]
IdempotencyKeyRequired = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=8,
        max_length=64,
        description="Bắt buộc, 8–64 ký tự; lưu ở credit_ledger.idempotency_key dạng adjust:<key>. "
        "Gửi lại cùng khoá và cùng body nhận lại response cũ (Idempotent-Replayed: true); khác body: 422 "
        "IDEMPOTENCY_KEY_MISMATCH.",
    ),
]
FromDay = Annotated[
    date | None,
    BlankAsNone,
    Query(alias="from", description="Từ ngày (YYYY-MM-DD, giờ Việt Nam); bỏ trống là không giới hạn"),
]
ToDay = Annotated[
    date | None,
    BlankAsNone,
    Query(description="Đến ngày (YYYY-MM-DD, giờ Việt Nam, gồm ngày này); bỏ trống là không giới hạn"),
]


@router.get(
    "/admin/stats",
    response_model=AdminStatsResponse,
    summary="Số liệu trang Tổng quan",
    responses=error_responses(400, 401, 403),
)
def stats(
    admin: AdminUser,
    db: DbSession,
    range: Annotated[StatsRange, Query(description="7d, 14d (mặc định) hoặc 30d")] = "14d",  # noqa: A002
) -> AdminStatsResponse:
    """Ngày theo giờ Asia/Ho_Chi_Minh. credits_used là tổng credit_holds charged theo settled_at;
    credits_used_this_month từ đầu tháng; revenue_this_month_vnd là đơn succeeded trong tháng (refunded không
    tính); users_new_this_week từ thứ Hai; jobs_failed_24h; queue đếm job theo trạng thái kèm câu summary
    (“1 video đang xử lý, 3 video đang xếp hàng”); recent_orders 5 đơn mới nhất; incidents các job
    failed 24 giờ qua kèm refunded_credits. Tài khoản hệ thống và job exempt không vào số liệu."""
    return admin_users.stats(db, range)


@router.get(
    "/admin/users",
    response_model=AdminUserPage,
    summary="Danh sách người dùng có tìm kiếm và lọc",
    responses=error_responses(400, 401, 403),
)
def list_users(
    admin: AdminUser,
    db: DbSession,
    paging: DefaultPage,
    q: Annotated[
        str | None, Query(max_length=200, description="Tìm không phân biệt hoa thường trên email và tên")
    ] = None,
    status_: Annotated[
        AdminStatusValue | None,
        BlankAsNone,
        Query(alias="status", description="active hoặc locked; bỏ trống là tất cả"),
    ] = None,
    role: Annotated[
        AdminRoleValue | None, BlankAsNone, Query(description="user hoặc admin; bỏ trống là tất cả")
    ] = None,
    sort: Annotated[
        AdminUserSort,
        blank_as("last_active_at"),
        Query(
            description="last_active_at (Hoạt động gần đây, mặc định), created_at (Mới tham gia), balance "
            "(Số dư nhiều nhất), jobs (Nhiều video nhất); luôn giảm dần (ADR 0605)"
        ),
    ] = "last_active_at",
) -> AdminUserPage:
    """Tài khoản hệ thống usr_00000001 không hiện. held là tổng credit_holds held, jobs là số job của người
    đó. status, role hoặc sort lạ: 400 VALIDATION_ERROR."""
    items, total = admin_users.list_users(
        db, admin_users.UserFilters(q=q, status=status_, role=role, sort=sort), paging
    )
    return AdminUserPage(items=items, page=paging.page, page_size=paging.page_size, total=total)


@router.get(
    "/admin/users/{user_id}",
    response_model=AdminUserDetailResponse,
    summary="Hồ sơ, số dư, tổng hợp credit và video gần đây của một người",
    responses=error_responses(401, 403, 404),
)
def get_user(user_id: UserIdPath, admin: AdminUser, db: DbSession) -> AdminUserDetailResponse:
    """bonus + purchased + adjusted − charged − held = balance. lock khác null khi bị khoá: {locked_at,
    reason, locked_by}. recent_jobs 5 mục mới nhất, chỉ đọc. Không có hoặc là tài khoản hệ thống: 404
    USER_NOT_FOUND."""
    return admin_users.user_detail(db, user_id)


@router.get(
    "/admin/users/{user_id}/ledger",
    response_model=AdminLedgerPage,
    summary="Lịch sử credit của một người, cùng dạng GET /credits/ledger",
    responses=error_responses(400, 401, 403, 404),
)
def user_ledger(
    user_id: UserIdPath,
    admin: AdminUser,
    db: DbSession,
    paging: DefaultPage,
    category: Annotated[
        LedgerCategory | None, BlankAsNone, Query(description="Như GET /credits/ledger; bỏ trống là Tất cả")
    ] = None,
    from_: FromDay = None,
    to: ToDay = None,
) -> AdminLedgerPage:
    """credits.service.ledger_page(..., include_actor=True): thêm actor {id, display_name} ở dòng adjust và
    purchase_reversal. Không có tài khoản: 404 USER_NOT_FOUND."""
    target = admin_users.load_target_user(db, user_id)
    if target.id == SYSTEM_USER_ID:
        raise ApiError("USER_NOT_FOUND")
    admin_users.check_day_range(from_, to)
    items, total = credit_service.ledger_page(
        db,
        target.id,
        category=category,
        from_day=from_,
        to_day=to,
        paging=paging,
        include_actor=True,
    )
    return AdminLedgerPage(
        items=[AdminLedgerItem.model_validate(item, from_attributes=True) for item in items],
        page=paging.page,
        page_size=paging.page_size,
        total=total,
    )


@router.post(
    "/admin/users/{user_id}/credits",
    status_code=status.HTTP_201_CREATED,
    response_model=CreditAdjustResponse,
    summary="Cộng hoặc trừ credit có lý do",
    responses={
        201: {
            "description": "Đã ghi; gửi lại cùng khoá và body nhận lại response này kèm "
            "Idempotent-Replayed: true"
        },
        **error_responses(400, 401, 403, 404, 422),
    },
)
def adjust_credits(
    user_id: UserIdPath,
    body: CreditAdjustRequest,
    request: Request,
    response: Response,
    admin: AdminUser,
    db: DbSession,
    idempotency_key: IdempotencyKeyRequired,
) -> CreditAdjustResponse:
    """credits.service.adjust (khoá adjust:<key>) rồi audit credit.adjust với số dư trước và sau, cùng
    transaction. Lỗi: 400 VALIDATION_ERROR (thiếu Idempotency-Key, amount 0 hoặc |amount| > 500, reason ngắn
    hơn 10 ký tự), 403 FORBIDDEN (tài khoản đích là admin hoặc tài khoản hệ thống), 404 USER_NOT_FOUND, 422
    ADJUSTMENT_EXCEEDS_BALANCE, 422 IDEMPOTENCY_KEY_MISMATCH. Tài khoản đang khoá vẫn điều chỉnh được.
    Gửi lại: đặt header Idempotent-Replayed: true."""
    target = admin_users.load_target_user(db, user_id)
    if target.id == SYSTEM_USER_ID or target.role == UserRole.ADMIN:
        raise ApiError(
            "FORBIDDEN",
            "Không điều chỉnh credit của tài khoản quản trị hoặc tài khoản hệ thống.",
            {"reason": "target_is_admin" if target.id != SYSTEM_USER_ID else "system_account"},
        )
    result = credit_service.adjust(
        db,
        user_id=target.id,
        admin_id=admin.id,
        amount=body.amount,
        reason=body.reason,
        idempotency_key=idempotency_key,
    )
    entry = result.entry
    if not result.replayed:
        audit(
            db,
            admin,
            AuditAction.CREDIT_ADJUST,
            target.id,
            {"balance": result.balance_before},
            {"balance": result.balance, "amount": entry.amount},
            body.reason,
            ledger_id=entry.id,
            ip=client_ip(request),
        )
    actor = admin_users.actor_ref(db, entry.admin_id) or ActorRef(
        id=admin.id, display_name=admin.display_name
    )
    payload = CreditAdjustResponse(
        entry=AdjustEntry(
            id=entry.id,
            amount=entry.amount,
            balance_after=entry.balance_after,
            reason=entry.reason or body.reason,
            actor=actor,
        ),
        user_id=target.id,
        balance_before=result.balance_before,
        balance=result.balance,
    )
    db.commit()
    if result.replayed:
        response.headers["Idempotent-Replayed"] = "true"
    return payload


@router.post(
    "/admin/users/{user_id}/lock",
    response_model=UserLockStateResponse,
    summary="Khoá tài khoản người dùng",
    responses=error_responses(400, 401, 403, 404),
)
def lock_user_account(
    user_id: UserIdPath, body: UserLockRequest, request: Request, admin: AdminUser, db: DbSession
) -> UserLockStateResponse:
    """Đặt status locked, locked_at, locked_reason, locked_by, tăng session_version nên phiên đang mở nhận 401
    ở lần gọi kế tiếp. Đã khoá từ trước thì trả trạng thái hiện tại (không ghi audit). Job đang chạy vẫn chạy
    xong và chốt credit như thường. Ghi audit user.lock. Tài khoản đích là admin (kể cả chính mình) hoặc
    tài khoản hệ thống: 403 FORBIDDEN."""
    state = admin_users.lock_account(db, admin, user_id, body.reason, ip=client_ip(request))
    db.commit()
    return state


@router.post(
    "/admin/users/{user_id}/unlock",
    response_model=UserLockStateResponse,
    summary="Mở khoá tài khoản",
    responses=error_responses(400, 401, 403, 404),
)
def unlock_user_account(
    user_id: UserIdPath,
    request: Request,
    admin: AdminUser,
    db: DbSession,
    body: UserUnlockRequest | None = None,
) -> UserLockStateResponse:
    """Đặt status active, xoá locked_at, locked_reason, locked_by. Đang active thì trả trạng thái hiện tại.
    reason tuỳ chọn (body có thể bỏ trống). Ghi audit user.unlock. Tài khoản hệ thống: 403 FORBIDDEN."""
    reason = body.reason if body is not None else None
    state = admin_users.unlock_account(db, admin, user_id, reason, ip=client_ip(request))
    db.commit()
    return state


@router.get(
    "/admin/jobs",
    response_model=AdminJobPage,
    summary="Danh sách video của mọi người dùng, chỉ đọc",
    responses=error_responses(400, 401, 403),
)
def admin_list_jobs(
    admin: AdminUser,
    db: DbSession,
    paging: DefaultPage,
    user_id: Annotated[str | None, BlankAsNone, Query(description="Chỉ video của tài khoản này")] = None,
    status_: Annotated[
        AdminJobStatus | None,
        BlankAsNone,
        Query(alias="status", description="Một trong 7 trạng thái; bỏ trống là tất cả"),
    ] = None,
    from_: FromDay = None,
    to: ToDay = None,
) -> AdminJobPage:
    """Mới nhất trước (created_at DESC). Nút 'Xem tất cả video' ở chi tiết người dùng. Không có endpoint sửa;
    admin_session không mở được các endpoint /jobs của người dùng. from sau to: 400 VALIDATION_ERROR."""
    items, total = admin_users.list_jobs(
        db,
        admin_users.JobFilters(user_id=user_id, status=status_, from_day=from_, to_day=to),
        paging,
    )
    return AdminJobPage(items=items, page=paging.page, page_size=paging.page_size, total=total)
