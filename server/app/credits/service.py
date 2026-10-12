"""CreditService (Hợp đồng API, Luồng credit: giữ tạm, trừ, hoàn).

Nguyên tắc:
- Đây là nơi DUY NHẤT ghi credit_ledger, credit_holds và users.balance, luôn trong transaction của nghiệp vụ
  (người gọi commit), sau khi khoá dòng users (`lock_user`). Thứ tự khoá cố định: jobs, users, orders,
  credit_holds; mọi hàm ở đây khoá users trước khi đọc lại khoản giữ hay tra khoá idempotency.
- credit_ledger chỉ thêm dòng; mỗi dòng có balance_after và idempotency_key UNIQUE (signup:usr_...,
  order:ord_..., hold:hld_..., charge:hld_..., release:hld_..., adjust:<khoá>, reversal:ord_...), nên gọi lại
  cùng khoá không ghi hai lần.
- users.balance là số dư khả dụng (đã trừ phần giữ); held là tổng credit_holds đang held.
  SUM(credit_ledger.amount) của một tài khoản luôn bằng users.balance (python -m app.billing.reconcile kiểm).
- Câu hiển thị của dòng sổ (memo, trả ra làm description) lấy theo prototype trang Credit (ADR 0801).
"""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal

import yaml
from sqlalchemy import Row, func, select, text
from sqlalchemy.orm import Session, aliased

from app.core.enums import (
    BillingKind,
    HoldPurpose,
    HoldStatus,
    LedgerType,
    NewVoicePolicy,
    StageName,
    StageStatus,
)
from app.core.events import credit_updated
from app.core.pagination import PageParams
from app.core.timeutil import utcnow, vn_date_range
from app.db.models import CreditHold, CreditLedgerEntry, Job, Order, PricingSettings, User
from app.db.session import get_for_update, lock_user, unique_id
from app.errors import ApiError
from app.schemas.credits import (
    LEDGER_CATEGORY_TYPES,
    ActorRef,
    AdminLedgerItem,
    LedgerCategory,
    LedgerItem,
    LedgerJobRef,
)
from app.settings import get_settings

logger = logging.getLogger(__name__)

SIGNUP_MEMO = "Tặng khi đăng ký"

# Giá trị mặc định của kế hoạch (dòng đầu tiên của pricing_settings ở migration GĐ3).
DEFAULT_SIGNUP_BONUS = 10
DEFAULT_CREDITS_PER_MINUTE = 1
DEFAULT_LOW_BALANCE_THRESHOLD = 5
DEFAULT_ORDER_EXPIRY_MINUTES = 15
DEFAULT_NEW_VOICE_POLICY = NewVoicePolicy.HALF.value
DEFAULT_RERENDER_FREE = True
DEFAULT_AUTO_REFUND_FAILED = True
DEFAULT_AUTO_REFUND_CANCELLED = True

_RANGES: dict[str, tuple[int, int]] = {
    "signup_bonus": (0, 500),
    "credits_per_minute": (1, 20),
    "low_balance_threshold": (0, 100),
    "order_expiry_minutes": (5, 60),
}

# Ánh xạ tên API (configs/billing.yaml, /admin/billing/settings) sang cột pricing_settings.
EXTRA_VERSION_TO_POLICY: dict[str, str] = {
    "same_as_new": NewVoicePolicy.FULL.value,
    "half_price": NewVoicePolicy.HALF.value,
    "free": NewVoicePolicy.FREE.value,
}
POLICY_TO_EXTRA_VERSION: dict[str, str] = {value: key for key, value in EXTRA_VERSION_TO_POLICY.items()}
CREDIT_EXPIRY_TO_MONTHS: dict[str, int | None] = {"none": None, "12_months": 12, "6_months": 6}
MONTHS_TO_CREDIT_EXPIRY: dict[int | None, str] = {
    value: key for key, value in CREDIT_EXPIRY_TO_MONTHS.items()
}


class CreditError(RuntimeError):
    """Lỗi lập trình khi gọi CreditService (không phải lỗi người dùng)."""


@dataclass(frozen=True, slots=True)
class PricingSnapshot:
    """Cài đặt giá đang áp dụng. version là pricing_settings.id (None khi đọc từ file hoặc mặc định).

    Tên trường theo cột pricing_settings: new_voice_policy full/half/free (API: extra_version), rerender_free
    (API: rerun_edited free/full_price), credit_expiry None/12/6 tháng.
    """

    signup_bonus: int
    credits_per_minute: int
    low_balance_threshold: int
    version: int | None
    source: str  # "db" | "file" | "default"
    order_expiry_minutes: int = DEFAULT_ORDER_EXPIRY_MINUTES
    new_voice_policy: str = DEFAULT_NEW_VOICE_POLICY
    rerender_free: bool = DEFAULT_RERENDER_FREE
    credit_expiry: int | None = None
    auto_refund_failed: bool = DEFAULT_AUTO_REFUND_FAILED
    auto_refund_cancelled: bool = DEFAULT_AUTO_REFUND_CANCELLED


@dataclass(frozen=True, slots=True)
class CreditSummary:
    """Số dư cho thanh trên cùng: balance (khả dụng), held (đang giữ tạm), low_balance."""

    balance: int
    held: int
    low_balance: bool


# ---- Cài đặt giá ----
def pricing_table_exists(db: Session) -> bool:
    """pricing_settings chỉ có từ migration GĐ3 (0003); CSDL ở mức thấp hơn thì đọc file hoặc mặc định."""
    return db.scalar(text("SELECT to_regclass('pricing_settings') IS NOT NULL")) is True


def _valid(name: str, value: Any) -> int | None:
    low, high = _RANGES[name]
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        return None
    return value


def read_billing_config(path: Path | None = None) -> dict[str, Any] | None:
    """Đọc configs/billing.yaml (DUB_BILLING_CONFIG); thiếu file hoặc hỏng thì None."""
    path = path or Path(get_settings().DUB_BILLING_CONFIG)
    if not path.is_file():
        return None
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        logger.warning("Không đọc được %s", path, exc_info=True)
        return None
    return data if isinstance(data, dict) else None


def _pricing_from_file(path: Path) -> PricingSnapshot | None:
    """configs/billing.yaml: đọc khoá trong mục `pricing:` (hoặc ở gốc file). Thiếu file thì None.

    Khoá số: signup_bonus, credits_per_minute, low_balance_threshold, order_expiry_minutes (ngoài khoảng CHECK
    của pricing_settings thì dùng mặc định). Khoá chọn theo tên API: extra_version (same_as_new, half_price,
    free), rerun_edited (free, full_price), credit_expiry (none, 12_months, 6_months), auto_refund_failed,
    auto_refund_cancelled.
    """
    data = read_billing_config(path)
    if data is None:
        return None
    section = data.get("pricing", data)
    if not isinstance(section, dict):
        return None
    values: dict[str, Any] = {}
    defaults = {
        "signup_bonus": DEFAULT_SIGNUP_BONUS,
        "credits_per_minute": DEFAULT_CREDITS_PER_MINUTE,
        "low_balance_threshold": DEFAULT_LOW_BALANCE_THRESHOLD,
        "order_expiry_minutes": DEFAULT_ORDER_EXPIRY_MINUTES,
    }
    for name, default in defaults.items():
        raw = section.get(name, default)
        checked = _valid(name, raw)
        if checked is None:
            logger.warning("%s: %s=%r ngoài khoảng cho phép, dùng %s", path, name, raw, default)
            checked = default
        values[name] = checked
    extra = section.get("extra_version", POLICY_TO_EXTRA_VERSION[DEFAULT_NEW_VOICE_POLICY])
    values["new_voice_policy"] = EXTRA_VERSION_TO_POLICY.get(str(extra), DEFAULT_NEW_VOICE_POLICY)
    rerun_edited = section.get("rerun_edited", "free")
    values["rerender_free"] = rerun_edited != "full_price"
    expiry = section.get("credit_expiry", "none")
    values["credit_expiry"] = CREDIT_EXPIRY_TO_MONTHS.get(str(expiry))
    for flag, default_flag in (
        ("auto_refund_failed", DEFAULT_AUTO_REFUND_FAILED),
        ("auto_refund_cancelled", DEFAULT_AUTO_REFUND_CANCELLED),
    ):
        raw_flag = section.get(flag, default_flag)
        values[flag] = raw_flag if isinstance(raw_flag, bool) else default_flag
    return PricingSnapshot(**values, version=None, source="file")


def snapshot_from_row(row: PricingSettings) -> PricingSnapshot:
    return PricingSnapshot(
        signup_bonus=row.signup_bonus,
        credits_per_minute=row.credits_per_minute,
        low_balance_threshold=row.low_balance_threshold,
        version=row.id,
        source="db",
        order_expiry_minutes=row.order_expiry_minutes,
        new_voice_policy=row.new_voice_policy,
        rerender_free=row.rerender_free,
        credit_expiry=row.credit_expiry,
        auto_refund_failed=row.auto_refund_failed,
        auto_refund_cancelled=row.auto_refund_cancelled,
    )


def latest_pricing_row(db: Session) -> PricingSettings | None:
    """Dòng pricing_settings mới nhất (id lớn nhất), None khi bảng chưa có hoặc chưa có dòng."""
    if not pricing_table_exists(db):
        return None
    return db.scalars(select(PricingSettings).order_by(PricingSettings.id.desc()).limit(1)).first()


def file_or_default_pricing() -> PricingSnapshot:
    """Giá từ configs/billing.yaml (DUB_BILLING_CONFIG); không có file thì mặc định của kế hoạch."""
    from_file = _pricing_from_file(Path(get_settings().DUB_BILLING_CONFIG))
    if from_file is not None:
        return from_file
    return PricingSnapshot(
        signup_bonus=DEFAULT_SIGNUP_BONUS,
        credits_per_minute=DEFAULT_CREDITS_PER_MINUTE,
        low_balance_threshold=DEFAULT_LOW_BALANCE_THRESHOLD,
        version=None,
        source="default",
    )


def current_pricing(db: Session) -> PricingSnapshot:
    """Cài đặt giá hiện hành: dòng pricing_settings có id lớn nhất; chưa có bảng hoặc chưa có dòng thì
    configs/billing.yaml (DUB_BILLING_CONFIG); không có file thì mặc định của kế hoạch (ADR 0212)."""
    row = latest_pricing_row(db)
    if row is not None:
        return snapshot_from_row(row)
    return file_or_default_pricing()


# ---- Đọc số dư ----
def held_credits(db: Session, user_id: str) -> int:
    """Tổng amount của credit_holds đang held của tài khoản."""
    total = db.scalar(
        select(func.coalesce(func.sum(CreditHold.amount), 0)).where(
            CreditHold.user_id == user_id, CreditHold.status == HoldStatus.HELD.value
        )
    )
    return int(total or 0)


def is_low_balance(balance: int, threshold: int) -> bool:
    """Số dư thấp khi số dư khả dụng nhỏ hơn ngưỡng (ngưỡng 0 thì không bao giờ thấp), ADR 0212."""
    return balance < threshold


def credit_summary(db: Session, user: User, *, pricing: PricingSnapshot | None = None) -> CreditSummary:
    """balance từ users.balance, held từ credit_holds, low_balance theo low_balance_threshold."""
    pricing = pricing or current_pricing(db)
    return CreditSummary(
        balance=user.balance,
        held=held_credits(db, user.id),
        low_balance=is_low_balance(user.balance, pricing.low_balance_threshold),
    )


# ---- Ghi sổ ----
def signup_key(user_id: str) -> str:
    return f"signup:{user_id}"


def order_key(order_id: str) -> str:
    return f"order:{order_id}"


def hold_key(hold_id: str) -> str:
    return f"hold:{hold_id}"


def charge_key(hold_id: str) -> str:
    return f"charge:{hold_id}"


def release_key(hold_id: str) -> str:
    return f"release:{hold_id}"


def adjust_key(idempotency_key: str) -> str:
    return f"adjust:{idempotency_key}"


def reversal_key(order_id: str) -> str:
    return f"reversal:{order_id}"


def entry_by_key(db: Session, key: str) -> CreditLedgerEntry | None:
    """Dòng sổ theo idempotency_key (None khi chưa ghi)."""
    return db.scalars(select(CreditLedgerEntry).where(CreditLedgerEntry.idempotency_key == key)).first()


# Giữ tên cũ cho code đã dùng.
_entry_by_key = entry_by_key


def _lock_user_or_fail(db: Session, user_id: str) -> User:
    user = lock_user(db, user_id)
    if user is None:
        raise CreditError(f"Không có tài khoản {user_id}")
    return user


def _write_entry(
    db: Session,
    user: User,
    *,
    type_: LedgerType,
    amount: int,
    key: str,
    memo: str,
    hold_id: str | None = None,
    job_id: str | None = None,
    order_id: str | None = None,
    admin_id: str | None = None,
    reason: str | None = None,
) -> CreditLedgerEntry:
    """Ghi một dòng sổ và cập nhật users.balance (user đã khoá). balance âm là lỗi lập trình."""
    new_balance = user.balance + amount
    if new_balance < 0:
        raise CreditError(f"Số dư của {user.id} sẽ âm ({new_balance})")
    entry = CreditLedgerEntry(
        id=unique_id(db, CreditLedgerEntry),
        user_id=user.id,
        type=type_.value,
        amount=amount,
        balance_after=new_balance,
        hold_id=hold_id,
        job_id=job_id,
        order_id=order_id,
        admin_id=admin_id,
        reason=reason,
        memo=memo,
        idempotency_key=key,
        created_at=utcnow(),
    )
    user.balance = new_balance
    db.add(entry)
    db.flush()
    return entry


def grant_signup(db: Session, user_id: str, amount: int | None = None) -> CreditLedgerEntry | None:
    """Tặng credit khi đăng ký (hoặc khi xác minh email nếu bật F57), khoá idempotency signup:usr_....

    Khoá dòng users, kiểm khoá đã ghi chưa (đã ghi thì trả dòng cũ, không cộng thêm), rồi ghi dòng
    signup_bonus (+amount, balance_after) và tăng users.balance trong cùng transaction của người gọi.
    amount mặc định là signup_bonus của cài đặt giá hiện hành; bằng 0 thì không ghi dòng nào (trả None).
    """
    user = _lock_user_or_fail(db, user_id)
    key = signup_key(user_id)
    existing = entry_by_key(db, key)
    if existing is not None:
        return existing
    if amount is None:
        amount = current_pricing(db).signup_bonus
    if amount < 0:
        raise CreditError("Credit tặng không được âm")
    if amount == 0:
        return None
    return _write_entry(db, user, type_=LedgerType.SIGNUP_BONUS, amount=amount, key=key, memo=SIGNUP_MEMO)


# =====================================================================================================
# Báo giá, giữ tạm, chốt, mua gói, điều chỉnh (Luồng credit mục 4 đến 11)
# =====================================================================================================
QuoteKind = Literal["dub", "new_version", "rerender", "reuse_hold"]
SettleOutcome = Literal["completed", "failed", "cancelled", "deleted"]

ADJUST_MAX_ABS = 500
"""Mỗi lần điều chỉnh cộng hoặc trừ tối đa 500 credit."""

# Trạng thái job còn được phép có khoản giữ held (Luồng credit mục 13).
ACTIVE_JOB_STATUSES: tuple[str, ...] = ("queued", "running", "awaiting_speakers", "awaiting_review")
_RERENDER_STAGES: frozenset[str] = frozenset({StageName.TTS.value, StageName.MIX.value})
_RERUNNABLE_STAGE_STATUSES: frozenset[str] = frozenset(
    {StageStatus.FAILED.value, StageStatus.PENDING.value, StageStatus.RUNNING.value}
)


@dataclass(frozen=True, slots=True)
class Quote:
    """Kết quả báo giá dùng chung cho GET /credits/estimate, POST /jobs và rerun.

    credits = minutes × credits_per_minute theo quy tắc của kind; free true khi kind là rerender hoặc
    new_version mà cài đặt cho miễn phí (credits 0); reuse_hold luôn credits 0, free false.
    hold_purpose là purpose của khoản giữ sẽ tạo (dub cho dub, new_version cho new_version và rerender
    full_price), None khi không tạo khoản giữ (credits 0).
    """

    kind: QuoteKind
    duration: float
    minutes: int
    credits_per_minute: int
    credits: int
    free: bool
    voice_key: str | None
    hold_purpose: HoldPurpose | None
    pricing_version: int | None


@dataclass(frozen=True, slots=True)
class AdjustResult:
    """Kết quả điều chỉnh của quản trị viên; replayed true khi cùng khoá và cùng nội dung đã ghi trước đó."""

    entry: CreditLedgerEntry
    balance_before: int
    balance: int
    replayed: bool


def voice_key(tts_adapter: str, duration_mode: int) -> str:
    """Khoá giọng của khoản giữ "<adapter>_m<mức>": voice_key("indextts2_vi", 2) == "indextts2_vi_m2"."""
    return f"{tts_adapter}_m{duration_mode}"


def job_voice_key(job: Job) -> str | None:
    """Khoá giọng theo options.tts của job (adapter, duration_mode); thiếu thì None."""
    tts = (job.options or {}).get("tts") or {}
    adapter = tts.get("adapter")
    mode = tts.get("duration_mode")
    if not isinstance(adapter, str) or not adapter or isinstance(mode, bool) or not isinstance(mode, int):
        return None
    return voice_key(adapter, mode)


def minutes_for(duration: float) -> int:
    """Số phút tính tiền: ceil(duration / 60), tối thiểu 1 khi duration > 0 (5:12 -> 6, 4:48 -> 5).

    Làm tròn duration tới 2 chữ số trước (thời gian media) để 300.0000001 không thành 6 phút.
    """
    if duration is None or duration <= 0:
        return 0
    return max(1, math.ceil(round(float(duration), 2) / 60))


def _effective_from_stage(job: Job) -> str:
    """from_stage null của rerun: khâu failed, đang chạy hoặc pending đầu tiên; mọi khâu đã xong thì mix."""
    for stage in sorted(job.stages, key=lambda item: item.seq):
        if stage.status in _RERUNNABLE_STAGE_STATUSES:
            return stage.stage
    return StageName.MIX.value


def _holds_of_job(db: Session, job_id: str, status: HoldStatus) -> list[CreditHold]:
    return list(
        db.scalars(
            select(CreditHold).where(CreditHold.job_id == job_id, CreditHold.status == status.value)
        ).all()
    )


def quote(
    db: Session,
    job: Job | None,
    from_stage: StageName | None,
    voice_key: str | None,
    *,
    duration: float | None = None,
    pricing: PricingSnapshot | None = None,
) -> Quote:
    """Báo giá theo Luồng credit mục 5 (đọc, không ghi gì).

    - job None: video mới, cần duration (giây) -> kind dub, đủ giá.
    - job khác None, xét theo thứ tự:
      (1) job còn khoản giữ held (awaiting_speakers hoặc awaiting_review) -> reuse_hold, credits 0;
      (2) from_stage là tts, mix hoặc None rơi vào tts/mix (khâu failed, đang chạy hoặc pending đầu tiên)
          và voice_key đã có hold charged trên job -> rerender: rerender_free thì 0 và free true, ngược lại
          đủ giá (purpose new_version);
      (3) from_stage là tts, voice_key chưa có hold charged nhưng job đã có ít nhất một hold charged
          -> new_version: full đủ giá, half ceil(giá / 2), free 0 và free true;
      (4) còn lại -> dub, đủ giá.
    - Giá đủ = minutes_for(duration) × credits_per_minute của cài đặt hiện hành; duration lấy từ job.duration
      khi có job (job chưa có duration tính 0). voice_key None thì lấy theo options.tts của job.
    Ném CreditError khi thiếu cả job lẫn duration.
    """
    pricing = pricing or current_pricing(db)
    cpm = pricing.credits_per_minute
    if job is None:
        if duration is None:
            raise CreditError("quote cần job hoặc duration")
        minutes = minutes_for(duration)
        return Quote(
            kind="dub",
            duration=float(duration),
            minutes=minutes,
            credits_per_minute=cpm,
            credits=minutes * cpm,
            free=False,
            voice_key=voice_key,
            hold_purpose=HoldPurpose.DUB,
            pricing_version=pricing.version,
        )

    job_duration = float(job.duration if job.duration is not None else (duration or 0.0))
    minutes = minutes_for(job_duration)
    full = minutes * cpm
    key = voice_key or job_voice_key(job)

    def make(kind: QuoteKind, credits: int, *, free: bool, purpose: HoldPurpose | None) -> Quote:
        return Quote(
            kind=kind,
            duration=job_duration,
            minutes=minutes,
            credits_per_minute=cpm,
            credits=credits,
            free=free,
            voice_key=key,
            hold_purpose=purpose if credits > 0 else None,
            pricing_version=pricing.version,
        )

    # (1) Khoản giữ đang mở: dùng lại, không tốn thêm.
    if _holds_of_job(db, job.id, HoldStatus.HELD):
        return make("reuse_hold", 0, free=False, purpose=None)

    stage = str(from_stage) if from_stage is not None else _effective_from_stage(job)
    charged_keys = {hold.voice_key for hold in _holds_of_job(db, job.id, HoldStatus.CHARGED)}

    # (2) Sửa phụ đề rồi tạo lại video với giọng đã trả.
    if stage in _RERENDER_STAGES and key is not None and key in charged_keys:
        if pricing.rerender_free:
            return make("rerender", 0, free=True, purpose=None)
        return make("rerender", full, free=False, purpose=HoldPurpose.NEW_VERSION)

    # (3) Lồng lại bằng giọng khác trên video đã trả.
    if stage == StageName.TTS.value and charged_keys:
        policy = pricing.new_voice_policy
        if policy == NewVoicePolicy.FREE.value:
            return make("new_version", 0, free=True, purpose=None)
        credits = math.ceil(full / 2) if policy == NewVoicePolicy.HALF.value else full
        return make("new_version", credits, free=False, purpose=HoldPurpose.NEW_VERSION)

    # (4) Còn lại: đủ giá.
    return make("dub", full, free=False, purpose=HoldPurpose.DUB)


def _hold_memo(purpose: str, title: str) -> str:
    if purpose == HoldPurpose.NEW_VERSION.value:
        return f"Bản giọng khác “{title}”"
    return f"Lồng tiếng “{title}”"


def _release_memo(reason: str, title: str) -> str:
    if reason == "failed":
        return f"Hoàn credit “{title}” gặp sự cố"
    return f"Hoàn credit “{title}”"


def _event_kind(job: Job | None, hold: CreditHold) -> str:
    """kind của credit.updated: billing_kind của lượt hiện tại nếu có, ngược lại purpose của khoản giữ."""
    if job is not None and job.billing_kind in (
        BillingKind.DUB.value,
        BillingKind.NEW_VERSION.value,
        BillingKind.RERENDER.value,
    ):
        return job.billing_kind
    return hold.purpose


def _emit_credit_updated(db: Session, job: Job | None, hold: CreditHold, user: User) -> None:
    credit_updated(
        hold.job_id,
        run_no=hold.run_no,
        kind=_event_kind(job, hold),
        status=hold.status,
        credits=hold.amount,
        hold_id=hold.id,
        balance=user.balance,
        held=held_credits(db, user.id),
        after_commit=db,
    )


def hold(db: Session, *, user_id: str, job: Job, quote: Quote) -> CreditHold | None:
    """Giữ tạm credit cho lượt job.run_no (POST /jobs sau khi ffprobe đọc được video, hoặc rerun có giá).

    quote.credits == 0 thì không tạo gì, trả None. Ngược lại khoá users; balance < credits thì
    ApiError("INSUFFICIENT_CREDITS", details={required, balance, shortfall, suggested_pack_id}); tạo
    credit_holds (status held, purpose, voice_key, job_title, minutes, credits_per_minute, amount) và dòng sổ
    hold (−credits, khoá hold:<hld_id>), giảm users.balance. Job đã có khoản held hoặc đã có khoản cho
    run_no này là lỗi lập trình (CreditError). Phát credit.updated sau commit.
    """
    if quote.credits <= 0:
        return None
    if quote.hold_purpose is None:
        raise CreditError("Báo giá có credits > 0 phải có hold_purpose")
    user = _lock_user_or_fail(db, user_id)
    if user.balance < quote.credits:
        from app.billing.service import suggest_pack  # import muộn: billing dùng CreditService

        shortfall = quote.credits - user.balance
        raise ApiError(
            "INSUFFICIENT_CREDITS",
            details={
                "required": quote.credits,
                "balance": user.balance,
                "shortfall": shortfall,
                "suggested_pack_id": suggest_pack(db, shortfall),
            },
        )
    existing = db.scalars(
        select(CreditHold).where(
            CreditHold.job_id == job.id,
            (CreditHold.status == HoldStatus.HELD.value) | (CreditHold.run_no == job.run_no),
        )
    ).first()
    if existing is not None:
        raise CreditError(f"Job {job.id} đã có khoản giữ {existing.id} (run {existing.run_no})")
    voice = quote.voice_key or job_voice_key(job)
    if voice is None:
        raise CreditError(f"Job {job.id} chưa có options.tts để lập khoá giọng")
    new_hold = CreditHold(
        id=unique_id(db, CreditHold),
        user_id=user.id,
        job_id=job.id,
        run_no=job.run_no,
        purpose=quote.hold_purpose.value,
        voice_key=voice,
        job_title=job.title,
        minutes=quote.minutes,
        credits_per_minute=quote.credits_per_minute,
        amount=quote.credits,
        status=HoldStatus.HELD.value,
        created_at=utcnow(),
    )
    db.add(new_hold)
    db.flush()
    _write_entry(
        db,
        user,
        type_=LedgerType.HOLD,
        amount=-quote.credits,
        key=hold_key(new_hold.id),
        memo=_hold_memo(new_hold.purpose, job.title),
        hold_id=new_hold.id,
        job_id=job.id,
    )
    _emit_credit_updated(db, job, new_hold, user)
    return new_hold


def _should_release(outcome: SettleOutcome, pricing: PricingSnapshot) -> bool:
    if outcome == "deleted":
        return True
    if outcome == "failed":
        return pricing.auto_refund_failed
    if outcome == "cancelled":
        return pricing.auto_refund_cancelled
    return False


def settle_for_job(db: Session, job: Job, outcome: SettleOutcome) -> CreditHold | None:
    """Chốt khoản giữ đang held của job, trong cùng transaction đổi trạng thái job (orchestrator, xoá job).

    Không có khoản held thì trả None (job exempt, rerun miễn phí, đã chốt trước đó). Khoá users, đọc lại khoản
    giữ bằng FOR UPDATE rồi:
    - completed: dòng charge (amount 0, khoá charge:<hld_id>), hold -> charged, settled_reason completed;
    - failed / cancelled: auto_refund_failed / auto_refund_cancelled bật thì dòng release (+amount, khoá
      release:<hld_id>), hold -> released, users.balance tăng; tắt thì như completed nhưng settled_reason
      failed / cancelled;
    - deleted: luôn release, settled_reason deleted.
    Gọi lại không ghi hai lần (trạng thái khoản giữ và khoá idempotency). Phát credit.updated sau commit.
    """
    if outcome not in ("completed", "failed", "cancelled", "deleted"):
        raise CreditError(f"outcome lạ: {outcome!r}")
    candidate = db.scalars(
        select(CreditHold).where(CreditHold.job_id == job.id, CreditHold.status == HoldStatus.HELD.value)
    ).first()
    if candidate is None:
        return None
    return settle_hold(db, candidate.id, outcome, job=job)


def settle_hold(
    db: Session, hold_id: str, outcome: SettleOutcome, *, job: Job | None = None
) -> CreditHold | None:
    """Chốt một khoản giữ theo id (settle_for_job và công cụ đối soát dùng chung). Khoá users của khoản giữ,
    đọc lại khoản giữ bằng FOR UPDATE; không còn held thì trả None. job (nếu còn) chỉ dùng cho kind của
    credit.updated. Người gọi đã khoá jobs trước nếu cần (thứ tự khoá jobs, users, credit_holds)."""
    if outcome not in ("completed", "failed", "cancelled", "deleted"):
        raise CreditError(f"outcome lạ: {outcome!r}")
    owner_id = db.scalar(select(CreditHold.user_id).where(CreditHold.id == hold_id))
    if owner_id is None:
        return None
    user = _lock_user_or_fail(db, owner_id)
    current = get_for_update(db, CreditHold, hold_id)
    if current is None or current.status != HoldStatus.HELD.value:
        return None
    released = _should_release(outcome, current_pricing(db))
    write_settle_entry(db, user, current, released=released, reason=outcome)
    current.status = HoldStatus.RELEASED.value if released else HoldStatus.CHARGED.value
    current.settled_reason = outcome
    current.settled_at = utcnow()
    db.flush()
    _emit_credit_updated(db, job, current, user)
    return current


def write_settle_entry(
    db: Session, user: User, hold: CreditHold, *, released: bool, reason: str | None = None
) -> CreditLedgerEntry:
    """Dòng chốt của khoản giữ (user đã khoá): release (+amount, khoá release:<hld_id>) hoặc charge (0, khoá
    charge:<hld_id>). Đã có dòng với khoá đó thì trả dòng cũ. Không đổi trạng thái khoản giữ."""
    key = release_key(hold.id) if released else charge_key(hold.id)
    existing = entry_by_key(db, key)
    if existing is not None:
        return existing
    if released:
        return _write_entry(
            db,
            user,
            type_=LedgerType.RELEASE,
            amount=hold.amount,
            key=key,
            memo=_release_memo(reason or hold.settled_reason or "", hold.job_title),
            hold_id=hold.id,
            job_id=hold.job_id,
        )
    return _write_entry(
        db,
        user,
        type_=LedgerType.CHARGE,
        amount=0,
        key=key,
        memo=f"Đã trừ credit “{hold.job_title}”",
        hold_id=hold.id,
        job_id=hold.job_id,
    )


def set_balance_from_ledger(db: Session, user: User, total: int) -> None:
    """Chỉ cho công cụ đối soát (--fix): đặt users.balance (đã khoá) bằng tổng sổ; sổ là nguồn sự thật."""
    if total < 0:
        raise CreditError(f"Tổng sổ của {user.id} âm ({total})")
    logger.warning("Đối soát: đặt số dư %s từ %s thành %s theo sổ", user.id, user.balance, total)
    user.balance = total
    db.flush()


def purchase(db: Session, order: Order) -> CreditLedgerEntry:
    """Cộng credit của đơn vừa thanh toán thành công (gọi từ billing.complete_order, đơn đã khoá).

    Khoá users, dòng sổ purchase (+order.credits, order_id, memo “Mua <pack_name>”, khoá order:<ord_id>),
    tăng users.balance. Đã ghi khoá này thì trả dòng cũ, không cộng thêm. Không phát credit.updated.
    """
    user = _lock_user_or_fail(db, order.user_id)
    key = order_key(order.id)
    existing = entry_by_key(db, key)
    if existing is not None:
        return existing
    if order.credits <= 0:
        raise CreditError(f"Đơn {order.id} có credits không dương")
    return _write_entry(
        db,
        user,
        type_=LedgerType.PURCHASE,
        amount=order.credits,
        key=key,
        memo=f"Mua {order.pack_name}",
        order_id=order.id,
    )


def _adjust_memo(amount: int) -> str:
    return "Quản trị viên cộng credit" if amount > 0 else "Quản trị viên trừ credit"


def adjust(
    db: Session,
    *,
    user_id: str,
    admin_id: str,
    amount: int,
    reason: str,
    idempotency_key: str,
) -> AdjustResult:
    """Quản trị viên cộng hoặc trừ credit (POST /admin/users/{user_id}/credits).

    Khoá lưu ở credit_ledger.idempotency_key dạng adjust:<idempotency_key>. Khoá users (không có tài khoản:
    ApiError("USER_NOT_FOUND")) rồi tra khoá: đã có dòng với khoá đó, cùng user_id, amount, reason thì trả
    kết quả cũ với replayed True; khác thì ApiError("IDEMPOTENCY_KEY_MISMATCH"). amount < 0 và
    balance + amount < 0 thì ApiError("ADJUSTMENT_EXCEEDS_BALANCE") (không động tới phần đang giữ); ghi dòng
    adjust (amount, admin_id, reason, memo “Quản trị viên cộng/trừ credit”), cập nhật users.balance.
    amount = 0 hoặc |amount| > ADJUST_MAX_ABS là CreditError (schema đã chặn). Người gọi ghi audit.
    """
    if amount == 0 or abs(amount) > ADJUST_MAX_ABS:
        raise CreditError(f"amount điều chỉnh không hợp lệ: {amount}")
    if not idempotency_key:
        raise CreditError("Thiếu idempotency_key")
    user = lock_user(db, user_id)
    if user is None:
        raise ApiError("USER_NOT_FOUND")
    key = adjust_key(idempotency_key)
    existing = entry_by_key(db, key)
    if existing is not None:
        if (
            existing.user_id != user_id
            or existing.type != LedgerType.ADJUST.value
            or existing.amount != amount
            or existing.reason != reason
        ):
            raise ApiError("IDEMPOTENCY_KEY_MISMATCH")
        return AdjustResult(
            entry=existing,
            balance_before=existing.balance_after - existing.amount,
            balance=existing.balance_after,
            replayed=True,
        )
    if user.balance + amount < 0:
        raise ApiError("ADJUSTMENT_EXCEEDS_BALANCE", details={"balance": user.balance, "amount": amount})
    before = user.balance
    entry = _write_entry(
        db,
        user,
        type_=LedgerType.ADJUST,
        amount=amount,
        key=key,
        memo=_adjust_memo(amount),
        admin_id=admin_id,
        reason=reason,
    )
    return AdjustResult(entry=entry, balance_before=before, balance=entry.balance_after, replayed=False)


def reverse_purchase(db: Session, order: Order, *, admin_id: str) -> CreditLedgerEntry:
    """Thu lại credit của đơn bị hoàn tiền (POST /admin/billing/transactions/{order_id}/refund).

    Khoá users; đã có khoá reversal:<ord_id> thì trả dòng cũ. balance < order.credits thì
    ApiError("ADJUSTMENT_EXCEEDS_BALANCE"). Ghi dòng purchase_reversal (−order.credits, order_id, admin_id,
    memo “Hoàn tiền <pack_name>”), giảm users.balance.
    """
    user = _lock_user_or_fail(db, order.user_id)
    key = reversal_key(order.id)
    existing = entry_by_key(db, key)
    if existing is not None:
        return existing
    if user.balance < order.credits:
        raise ApiError(
            "ADJUSTMENT_EXCEEDS_BALANCE",
            details={"balance": user.balance, "amount": -order.credits},
        )
    return _write_entry(
        db,
        user,
        type_=LedgerType.PURCHASE_REVERSAL,
        amount=-order.credits,
        key=key,
        memo=f"Hoàn tiền {order.pack_name}",
        order_id=order.id,
        admin_id=admin_id,
    )


# ---- Lịch sử credit ----
_TYPE_TO_CATEGORY: dict[str, str] = {
    type_: category for category, types in LEDGER_CATEGORY_TYPES.items() for type_ in types
}


def _ledger_item(row: Row[Any], *, include_actor: bool) -> LedgerItem | AdminLedgerItem:
    entry: CreditLedgerEntry = row[0]
    hold_row: CreditHold | None = row[1]
    actor: User | None = row[2] if include_actor else None
    data: dict[str, Any] = {
        "id": entry.id,
        "category": _TYPE_TO_CATEGORY[entry.type],
        "type": entry.type,
        "amount": entry.amount,
        "balance_after": entry.balance_after,
        "hold_status": hold_row.status if hold_row is not None and entry.type == "hold" else None,
        "description": entry.memo or "",
        "job": (
            LedgerJobRef(id=hold_row.job_id, title=hold_row.job_title, run_no=hold_row.run_no)
            if hold_row is not None
            else None
        ),
        "order_id": entry.order_id,
        "reason": entry.reason,
        "created_at": entry.created_at,
    }
    if not include_actor:
        return LedgerItem(**data)
    actor_ref = (
        ActorRef(id=actor.id, display_name=actor.display_name)
        if actor is not None and entry.type in ("adjust", "purchase_reversal")
        else None
    )
    return AdminLedgerItem(**data, actor=actor_ref)


def ledger_page(
    db: Session,
    user_id: str,
    *,
    category: LedgerCategory | None,
    from_day: date | None,
    to_day: date | None,
    paging: PageParams,
    include_actor: bool = False,
) -> tuple[Sequence[LedgerItem | AdminLedgerItem], int]:
    """Một trang lịch sử credit (GET /credits/ledger và GET /admin/users/{user_id}/ledger), mới nhất trước.

    Sắp theo seq giảm dần; bỏ dòng charge (hold_status của dòng hold lấy từ credit_holds.status). Lọc category
    theo LEDGER_CATEGORY_TYPES; from_day/to_day là ngày theo giờ Asia/Ho_Chi_Minh, gồm cả hai đầu (from sau
    to: ValueError). description lấy từ memo; job {id, title = credit_holds.job_title, run_no} khi dòng có
    hold_id. include_actor True thì trả AdminLedgerItem kèm actor {id, display_name} ở dòng adjust và
    purchase_reversal. Trả (items, total).
    """
    start, end = vn_date_range(from_day, to_day)
    actor_alias = aliased(User)
    columns: list[Any] = [CreditLedgerEntry, CreditHold]
    if include_actor:
        columns.append(actor_alias)
    stmt = (
        select(*columns)
        .outerjoin(CreditHold, CreditHold.id == CreditLedgerEntry.hold_id)
        .where(
            CreditLedgerEntry.user_id == user_id,
            CreditLedgerEntry.type != LedgerType.CHARGE.value,
        )
    )
    if include_actor:
        stmt = stmt.outerjoin(actor_alias, actor_alias.id == CreditLedgerEntry.admin_id)
    if category is not None:
        stmt = stmt.where(CreditLedgerEntry.type.in_(LEDGER_CATEGORY_TYPES[category]))
    if start is not None:
        stmt = stmt.where(CreditLedgerEntry.created_at >= start)
    if end is not None:
        stmt = stmt.where(CreditLedgerEntry.created_at < end)
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = int(db.scalar(count_stmt) or 0)
    rows = db.execute(
        stmt.order_by(CreditLedgerEntry.seq.desc()).limit(paging.limit).offset(paging.offset)
    ).all()
    return [_ledger_item(row, include_actor=include_actor) for row in rows], total


__all__ = [
    "ACTIVE_JOB_STATUSES",
    "ADJUST_MAX_ABS",
    "CREDIT_EXPIRY_TO_MONTHS",
    "EXTRA_VERSION_TO_POLICY",
    "MONTHS_TO_CREDIT_EXPIRY",
    "POLICY_TO_EXTRA_VERSION",
    "AdjustResult",
    "CreditError",
    "CreditSummary",
    "PricingSnapshot",
    "Quote",
    "QuoteKind",
    "SettleOutcome",
    "adjust",
    "adjust_key",
    "charge_key",
    "credit_summary",
    "current_pricing",
    "entry_by_key",
    "file_or_default_pricing",
    "grant_signup",
    "hold",
    "hold_key",
    "held_credits",
    "is_low_balance",
    "job_voice_key",
    "latest_pricing_row",
    "ledger_page",
    "minutes_for",
    "order_key",
    "pricing_table_exists",
    "purchase",
    "quote",
    "read_billing_config",
    "release_key",
    "reverse_purchase",
    "reversal_key",
    "settle_for_job",
    "settle_hold",
    "set_balance_from_ledger",
    "write_settle_entry",
    "signup_key",
    "snapshot_from_row",
    "voice_key",
]
