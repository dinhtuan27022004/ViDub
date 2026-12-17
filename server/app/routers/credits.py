"""Router credits: Credit.

Endpoint: GET /credits/balance, GET /credits/ledger, GET /credits/estimate (CurrentUser).
Mọi thay đổi credit đi qua CreditService (app/credits); router này chỉ đọc.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.auth.deps import CurrentUser, load_owned_job
from app.billing.service import suggest_pack
from app.core.enums import BillingKind, StageName
from app.core.pagination import PageParams, default_page
from app.credits import service as credits
from app.credits.adapters import tts_duration_modes
from app.db.session import DbSession
from app.errors import ApiError, validation_error
from app.schemas.common import error_responses
from app.schemas.credits import (
    CreditEstimateResponse,
    CreditsBalanceResponse,
    EstimateFromStage,
    LedgerCategory,
    LedgerItem,
    LedgerPage,
)
from app.settings import get_settings

router = APIRouter(tags=["credits"])

DefaultPage = Annotated[PageParams, Depends(default_page)]


@router.get(
    "/credits/balance",
    response_model=CreditsBalanceResponse,
    summary="Số dư khả dụng và số đang giữ tạm",
    responses=error_responses(401),
)
def balance(user: CurrentUser, db: DbSession) -> CreditsBalanceResponse:
    """balance đọc từ users.balance (đã trừ phần giữ), held là tổng credit_holds đang held (credit_summary);
    minutes_available = balance // credits_per_minute của current_pricing; low_balance_threshold của cài đặt
    hiện hành. Chip trên thanh trên cùng dùng endpoint này và sự kiện credit.updated."""
    pricing = credits.current_pricing(db)
    summary = credits.credit_summary(db, user, pricing=pricing)
    return CreditsBalanceResponse(
        balance=summary.balance,
        held=summary.held,
        minutes_available=max(0, summary.balance) // pricing.credits_per_minute,
        credits_per_minute=pricing.credits_per_minute,
        low_balance=summary.low_balance,
        low_balance_threshold=pricing.low_balance_threshold,
    )


@router.get(
    "/credits/ledger",
    response_model=LedgerPage,
    summary="Lịch sử credit có phân trang và lọc Nạp, Sử dụng, Hoàn",
    responses=error_responses(400, 401),
)
def ledger(
    user: CurrentUser,
    db: DbSession,
    paging: DefaultPage,
    category: Annotated[
        LedgerCategory | None,
        Query(description="topup (Nạp), usage (Sử dụng), refund (Hoàn), adjustment; bỏ trống là Tất cả"),
    ] = None,
    from_: Annotated[
        date | None, Query(alias="from", description="Từ ngày (YYYY-MM-DD, giờ Việt Nam, gồm ngày này)")
    ] = None,
    to: Annotated[date | None, Query(description="Đến ngày (YYYY-MM-DD, giờ Việt Nam, gồm ngày này)")] = None,
) -> LedgerPage:
    """Sắp theo seq giảm dần (credits.service.ledger_page). from sau to: validation_error([("from", ...)]).
    page_size lớn hơn 100 hoặc category lạ: 400 VALIDATION_ERROR."""
    if from_ is not None and to is not None and from_ > to:
        raise validation_error([("from", "Ngày bắt đầu phải trước hoặc bằng ngày kết thúc")])
    items, total = credits.ledger_page(
        db, user.id, category=category, from_day=from_, to_day=to, paging=paging, include_actor=False
    )
    return LedgerPage(
        items=[item for item in items if isinstance(item, LedgerItem)],
        page=paging.page,
        page_size=paging.page_size,
        total=total,
    )


@router.get(
    "/credits/estimate",
    response_model=CreditEstimateResponse,
    summary="Báo trước số credit cho video mới, lần chạy lại hoặc bản giọng khác",
    responses=error_responses(400, 401, 404, 422),
)
def estimate(
    user: CurrentUser,
    db: DbSession,
    duration: Annotated[
        float | None,
        Query(gt=0, description="Độ dài video mới (giây); không gửi cùng job_id", examples=[312.48]),
    ] = None,
    job_id: Annotated[
        str | None, Query(description="Job cần chạy lại; không gửi cùng duration", examples=["job_4n8w2c5r"])
    ] = None,
    from_stage: Annotated[
        EstimateFromStage | None,
        Query(description="Khâu chạy lại từ đó (chỉ đi cùng job_id)", examples=["tts"]),
    ] = None,
    tts_adapter: Annotated[
        str | None,
        Query(
            description="Adapter TTS của lần chạy (mặc định options.tts.adapter của job)",
            examples=["mms_tts_vie"],
        ),
    ] = None,
    duration_mode: Annotated[
        int | None,
        Query(description="Mức điều khiển thời lượng 1, 2 hoặc 3 (mặc định của job)", examples=[1]),
    ] = None,
) -> CreditEstimateResponse:
    """Không ghi gì. Đúng một trong hai: duration hoặc job_id (thiếu cả hai hoặc có cả hai: 400
    VALIDATION_ERROR). job_id kiểm chủ bằng load_owned_job (404 JOB_NOT_FOUND). duration lớn hơn 1800 giây:
    422 MEDIA_TOO_LONG. tts_adapter không có trong capabilities hoặc duration_mode adapter không hỗ trợ: 422
    INVALID_OPTIONS. Dùng chung credits.service.quote(job, from_stage, voice_key) với POST /jobs và rerun;
    suggested_pack_id = billing.service.suggest_pack(shortfall)."""
    if (duration is None) == (job_id is None):
        issue = "Gửi đúng một trong hai: duration hoặc job_id"
        raise validation_error([("duration", issue), ("job_id", issue)])
    if job_id is None and from_stage is not None:
        raise validation_error([("from_stage", "from_stage chỉ đi cùng job_id")])
    if duration is not None and duration > get_settings().MAX_MEDIA_DURATION_SEC:
        raise ApiError("MEDIA_TOO_LONG", details={"duration": duration})

    job = load_owned_job(db, user, job_id) if job_id is not None else None
    tts_options = ((job.options or {}).get("tts") or {}) if job is not None else {}
    adapter = tts_adapter if tts_adapter is not None else tts_options.get("adapter")
    mode = duration_mode if duration_mode is not None else tts_options.get("duration_mode")
    if tts_adapter is not None or duration_mode is not None:
        _check_tts_choice(adapter, mode)

    pricing = credits.current_pricing(db)
    if job is not None and job.billing_kind == BillingKind.EXEMPT.value:
        # Job miễn tính (tài khoản hệ thống, job trước GĐ2): không ghi sổ nên không tốn credit.
        job_duration = float(job.duration or 0.0)
        quote = credits.Quote(
            kind="dub",
            duration=job_duration,
            minutes=credits.minutes_for(job_duration),
            credits_per_minute=pricing.credits_per_minute,
            credits=0,
            free=True,
            voice_key=None,
            hold_purpose=None,
            pricing_version=pricing.version,
        )
    else:
        key = (
            credits.voice_key(adapter, mode)
            if isinstance(adapter, str) and isinstance(mode, int) and not isinstance(mode, bool)
            else None
        )
        quote = credits.quote(
            db,
            job,
            StageName(from_stage) if from_stage is not None else None,
            key,
            duration=duration,
            pricing=pricing,
        )
    balance = user.balance
    enough = balance >= quote.credits
    shortfall = max(0, quote.credits - balance)
    return CreditEstimateResponse(
        kind=quote.kind,
        duration=round(quote.duration, 2),
        minutes=quote.minutes,
        credits_per_minute=quote.credits_per_minute,
        credits=quote.credits,
        free=quote.free,
        balance=balance,
        enough=enough,
        shortfall=shortfall,
        balance_after=balance - quote.credits if enough else balance,
        suggested_pack_id=suggest_pack(db, shortfall) if shortfall > 0 else None,
    )


def _check_tts_choice(adapter: object, mode: object) -> None:
    """422 INVALID_OPTIONS khi adapter TTS không có hoặc duration_mode adapter không hỗ trợ."""
    modes = tts_duration_modes()
    if not isinstance(adapter, str) or adapter not in modes:
        raise ApiError("INVALID_OPTIONS", details={"field": "tts.adapter", "value": adapter})
    if mode is not None and (
        isinstance(mode, bool) or not isinstance(mode, int) or mode not in modes[adapter]
    ):
        raise ApiError(
            "INVALID_OPTIONS",
            details={"field": "tts.duration_mode", "value": mode, "allowed": list(modes[adapter])},
        )
