"""Schema của khu quản trị (Hợp đồng API, Quản trị): router app/routers/admin/{auth,users,billing}.py.

Không gồm DELETE /admin/eval/mos/responses/{response_code} (thuộc phần đánh giá MOS).
"""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.schemas.billing import OrderMethodValue, OrderStatusValue, PaymentProviderValue
from app.schemas.common import ApiModel, Credits, Page, RequestModel, UtcDateTime, Vnd
from app.schemas.credits import ActorRef

AdminRoleValue = Literal["user", "admin"]
AdminStatusValue = Literal["active", "locked"]
AdminJobStatus = Literal[
    "queued", "running", "awaiting_speakers", "awaiting_review", "completed", "failed", "cancelled"
]
StatsRange = Literal["7d", "14d", "30d"]
AdminUserSort = Literal["last_active_at", "created_at", "balance", "jobs"]
TransactionsFormat = Literal["json", "csv"]
ExtraVersion = Literal["same_as_new", "half_price", "free"]
RerunEdited = Literal["free", "full_price"]
CreditExpiry = Literal["none", "12_months", "6_months"]

ADJUST_MAX_ABS = 500
REASON_MIN_LENGTH = 10
REASON_MAX_LENGTH = 500
PACK_NAME_MAX_LENGTH = 60
PACK_BADGE_MAX_LENGTH = 40


def _reason(value: str) -> str:
    text = value.strip()
    if len(text) < REASON_MIN_LENGTH:
        raise ValueError(f"Lý do cần ít nhất {REASON_MIN_LENGTH} ký tự")
    if len(text) > REASON_MAX_LENGTH:
        raise ValueError(f"Lý do dài tối đa {REASON_MAX_LENGTH} ký tự")
    return text


# =====================================================================================================
# /admin/auth/*
# =====================================================================================================
class AdminLoginRequest(RequestModel):
    email: str = Field(min_length=1, examples=["quantri@example.com"])
    password: str = Field(min_length=1, examples=["..."])
    otp_code: str = Field(
        pattern=r"^\d{6}$", description="Mã xác thực 6 chữ số của ứng dụng xác thực", examples=["123456"]
    )


class AdminLoginUser(ApiModel):
    id: str = Field(examples=["usr_9q2w7e4r"])
    email: str = Field(examples=["quantri@example.com"])
    display_name: str = Field(examples=["Quản trị viên"])
    role: Literal["admin"] = "admin"


class AdminLoginResponse(ApiModel):
    """Đăng nhập thành công, phiên quản trị 8 giờ (cookie admin_session, SameSite=Strict)."""

    user: AdminLoginUser
    expires_at: UtcDateTime


class AdminMeUser(ApiModel):
    id: str = Field(examples=["usr_9q2w7e4r"])
    display_name: str = Field(examples=["Quản trị viên"])
    role: Literal["admin"] = "admin"


class AdminMeResponse(ApiModel):
    """Phiên quản trị hợp lệ; expires_at là lúc cookie admin_session hết hạn."""

    user: AdminMeUser
    expires_at: UtcDateTime


# =====================================================================================================
# /admin/stats
# =====================================================================================================
class StatsTiles(ApiModel):
    users_total: int = Field(ge=0, examples=[248])
    users_new_this_week: int = Field(ge=0, examples=[31])
    jobs_today: int = Field(ge=0, examples=[42])
    credits_used_this_month: Credits = Field(ge=0, examples=[3120])
    revenue_this_month_vnd: Vnd = Field(examples=[8640000])
    jobs_failed_24h: int = Field(ge=0, examples=[2])


class DailyCredits(ApiModel):
    date: dt.date = Field(examples=["2026-10-08"])
    credits: Credits = Field(ge=0, examples=[252])


class StatsQueue(ApiModel):
    running: int = Field(ge=0, examples=[1])
    queued: int = Field(ge=0, examples=[3])
    awaiting_speakers: int = Field(ge=0, examples=[3])
    awaiting_review: int = Field(ge=0, examples=[4])
    summary: str = Field(examples=["1 video đang xử lý, 3 video đang xếp hàng"])


class StatsRecentOrder(ApiModel):
    id: str = Field(examples=["ord_5h8j2k4m"])
    user: str = Field(description="Tên hiển thị của người mua", examples=["Lê Thu Hà"])
    pack_name: str = Field(examples=["Gói Dùng thử"])
    amount_vnd: Vnd = Field(examples=[99000])
    status: OrderStatusValue = Field(examples=["pending"])


class StatsIncident(ApiModel):
    job_id: str = Field(examples=["job_9w3e5r7t"])
    title: str = Field(examples=["phong_su_bien"])
    user: str = Field(examples=["Trần Quốc Bảo"])
    error_code: str = Field(examples=["GPU_OUT_OF_MEMORY"])
    refunded_credits: Credits = Field(ge=0, examples=[4])


class AdminStatsResponse(ApiModel):
    """Số liệu trang Tổng quan. Tài khoản hệ thống và job exempt không vào số liệu."""

    timezone: Literal["Asia/Ho_Chi_Minh"] = "Asia/Ho_Chi_Minh"
    generated_at: UtcDateTime
    tiles: StatsTiles
    credits_used_daily: list[DailyCredits] = Field(
        description="Mỗi ngày của khoảng range (7, 14 hoặc 30 ngày, kể cả hôm nay), cũ trước mới sau"
    )
    queue: StatsQueue
    recent_orders: list[StatsRecentOrder]
    incidents: list[StatsIncident]


# =====================================================================================================
# /admin/users*
# =====================================================================================================
class AdminUserListItem(ApiModel):
    id: str = Field(examples=["usr_4k8m2q7x"])
    display_name: str = Field(examples=["Minh Anh"])
    email: str = Field(examples=["minhanh@example.com"])
    role: AdminRoleValue
    status: AdminStatusValue
    balance: Credits = Field(examples=[12])
    held: Credits = Field(examples=[5])
    jobs: int = Field(ge=0, examples=[9])
    created_at: UtcDateTime
    last_active_at: UtcDateTime | None = None


AdminUserPage = Page[AdminUserListItem]


class AdminUserLock(ApiModel):
    """Thông tin khoá; locked_by null nếu người khoá không còn xác định được (khoá bằng script)."""

    locked_at: UtcDateTime
    reason: str | None = Field(examples=["Kiểm tra giao dịch bất thường"])
    locked_by: ActorRef | None


class AdminUserProfile(ApiModel):
    id: str = Field(examples=["usr_4k8m2q7x"])
    display_name: str = Field(examples=["Minh Anh"])
    email: str = Field(examples=["minhanh@example.com"])
    role: AdminRoleValue
    status: AdminStatusValue
    lock: AdminUserLock | None = None
    created_at: UtcDateTime
    last_active_at: UtcDateTime | None = None


class AdminUserCredits(ApiModel):
    """bonus + purchased + adjusted − charged − held = balance."""

    balance: Credits = Field(examples=[12])
    held: Credits = Field(examples=[5])
    bonus: Credits = Field(description="Tổng signup_bonus", examples=[10])
    purchased: Credits = Field(description="Tổng purchase", examples=[30])
    adjusted: Credits = Field(
        description="Tổng adjust + purchase_reversal + expire (có thể âm)", examples=[0]
    )
    charged: Credits = Field(description="Tổng credit_holds charged", examples=[23])


class AdminUserJobCounts(ApiModel):
    total: int = Field(ge=0, examples=[9])
    completed: int = Field(ge=0, examples=[4])
    failed: int = Field(ge=0, examples=[1])
    cancelled: int = Field(ge=0, examples=[2])
    in_progress: int = Field(
        ge=0, description="queued, running, awaiting_speakers, awaiting_review", examples=[2]
    )


class AdminJobBilling(ApiModel):
    """Khoản tính credit của lượt hiện tại (cùng dạng billing của GET /jobs/{job_id})."""

    kind: Literal["dub", "new_version", "rerender", "exempt"] = Field(examples=["dub"])
    status: Literal["held", "charged", "released", "free", "exempt"] = Field(examples=["released"])
    credits: Credits = Field(ge=0, examples=[5])
    run_no: int = Field(ge=1, examples=[1])
    hold_id: str | None = Field(default=None, examples=["hld_9p3x7k2m"])


class AdminUserRecentJob(ApiModel):
    id: str = Field(examples=["job_4n8w2c5r"])
    title: str = Field(examples=["Phim mẫu 01"])
    status: AdminJobStatus
    runs: int = Field(ge=1, description="Số lượt chạy (jobs.run_no)", examples=[3])
    credits_spent: Credits = Field(ge=0, description="Tổng credit_holds charged của job", examples=[18])
    error_code: str | None = Field(default=None, examples=[None])
    billing: AdminJobBilling | None = Field(
        default=None, description="Khoản của lượt hiện tại; null với job chưa có khoản nào (ADR 0603)"
    )


class AdminUserDetailResponse(ApiModel):
    user: AdminUserProfile
    credits: AdminUserCredits
    jobs: AdminUserJobCounts
    recent_jobs: list[AdminUserRecentJob] = Field(max_length=5, description="5 job mới nhất, chỉ đọc")


class CreditAdjustRequest(RequestModel):
    """Cộng (amount > 0) hoặc trừ (amount < 0) credit có lý do; |amount| ≤ 500, lý do ≥ 10 ký tự."""

    amount: int = Field(examples=[10])
    reason: str = Field(examples=["Bù video phong_su_bien lỗi máy"])

    @field_validator("amount")
    @classmethod
    def _amount(cls, value: int) -> int:
        if value == 0:
            raise ValueError("Số credit phải khác 0")
        if abs(value) > ADJUST_MAX_ABS:
            raise ValueError(f"Mỗi lần cộng hoặc trừ tối đa {ADJUST_MAX_ABS} credit")
        return value

    @field_validator("reason")
    @classmethod
    def _reason(cls, value: str) -> str:
        return _reason(value)


class AdjustEntry(ApiModel):
    id: str = Field(examples=["led_5w7y9a2c"])
    type: Literal["adjust"] = "adjust"
    amount: Credits = Field(examples=[10])
    balance_after: Credits = Field(examples=[122])
    reason: str = Field(examples=["Bù video phong_su_bien lỗi máy"])
    actor: ActorRef


class CreditAdjustResponse(ApiModel):
    entry: AdjustEntry
    user_id: str = Field(examples=["usr_2b7q4c9k"])
    balance_before: Credits = Field(examples=[112])
    balance: Credits = Field(examples=[122])


class UserLockRequest(RequestModel):
    reason: str = Field(examples=["Kiểm tra giao dịch bất thường"])

    @field_validator("reason")
    @classmethod
    def _reason(cls, value: str) -> str:
        return _reason(value)


class UserUnlockRequest(RequestModel):
    """Body tuỳ chọn; reason tuỳ chọn (ghi vào audit user.unlock)."""

    reason: str | None = Field(
        default=None, max_length=REASON_MAX_LENGTH, examples=["Đã xác minh với người dùng"]
    )

    @field_validator("reason")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        if value is None:
            return None
        text = value.strip()
        return text or None


class UserLockStateResponse(ApiModel):
    """Trạng thái khoá sau khi khoá hoặc mở khoá."""

    id: str = Field(examples=["usr_8g4k2y6p"])
    status: AdminStatusValue
    lock: AdminUserLock | None = None
    balance: Credits = Field(examples=[3])


# =====================================================================================================
# /admin/jobs
# =====================================================================================================
class AdminJobOwner(ApiModel):
    id: str = Field(examples=["usr_4k8m2q7x"])
    display_name: str = Field(examples=["Minh Anh"])


class AdminJobItem(ApiModel):
    """Video của mọi người dùng, chỉ đọc."""

    id: str = Field(examples=["job_5r8t2w6y"])
    title: str = Field(examples=["Trailer mới"])
    owner: AdminJobOwner
    status: AdminJobStatus
    duration: float | None = Field(examples=[270.0])
    billing: AdminJobBilling | None = None
    credits_spent: Credits = Field(ge=0, examples=[0])
    error_code: str | None = Field(default=None, examples=["TTS_FAILED"])
    created_at: UtcDateTime


AdminJobPage = Page[AdminJobItem]


# =====================================================================================================
# /admin/billing/*
# =====================================================================================================
def _pack_name(value: str) -> str:
    text = value.strip()
    if not text:
        raise ValueError("Tên gói không được để trống")
    if len(text) > PACK_NAME_MAX_LENGTH:
        raise ValueError(f"Tên gói dài tối đa {PACK_NAME_MAX_LENGTH} ký tự")
    return text


def _badge(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if len(text) > PACK_BADGE_MAX_LENGTH:
        raise ValueError(f"Nhãn dài tối đa {PACK_BADGE_MAX_LENGTH} ký tự")
    return text or None


class AdminPack(ApiModel):
    id: str = Field(examples=["pack_2d4f6h8k"])
    name: str = Field(examples=["Gói Dùng thử"])
    credits: int = Field(ge=1, le=10000, examples=[30])
    price_vnd: Vnd = Field(examples=[99000])
    badge: str | None = None
    is_active: bool
    sort_order: int = Field(examples=[1])
    orders_succeeded: int = Field(ge=0, description="Số đơn succeeded của gói", examples=[14])


class AdminPacksResponse(ApiModel):
    """Mọi gói, kể cả gói ngừng bán, sắp theo sort_order."""

    packs: list[AdminPack]


class PackCreateRequest(RequestModel):
    """Thêm gói; sort_order tự đặt bằng lớn nhất + 1."""

    name: str = Field(examples=["Gói Sinh viên"])
    credits: int = Field(ge=1, le=10000, examples=[50])
    price_vnd: int = Field(ge=1000, examples=[129000])
    badge: str | None = Field(default=None, examples=[None])
    is_active: bool = Field(default=True, examples=[False])

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return _pack_name(value)

    @field_validator("badge")
    @classmethod
    def _badge(cls, value: str | None) -> str | None:
        return _badge(value)


class PackUpdateRequest(RequestModel):
    """Sửa gói hoặc bật tắt Đang bán; chỉ gửi trường cần đổi (ít nhất một trường)."""

    name: str | None = None
    credits: int | None = Field(default=None, ge=1, le=10000)
    price_vnd: int | None = Field(default=None, ge=1000)
    badge: str | None = None
    is_active: bool | None = Field(default=None, examples=[False])
    sort_order: int | None = Field(default=None, ge=0)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        return None if value is None else _pack_name(value)

    @field_validator("badge")
    @classmethod
    def _badge(cls, value: str | None) -> str | None:
        return _badge(value)

    @model_validator(mode="after")
    def _not_empty(self) -> PackUpdateRequest:
        if not self.model_fields_set:
            raise ValueError("Cần gửi ít nhất một trường cần sửa")
        for field in ("name", "credits", "price_vnd", "is_active"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} không được là null")
        return self


class PricingSettingsFields(ApiModel):
    credits_per_minute: int = Field(ge=1, le=20, examples=[1])
    signup_bonus: int = Field(ge=0, le=500, examples=[10])
    extra_version: ExtraVersion = Field(
        description="Lồng lại bằng giọng khác: same_as_new (Tính như lồng mới), half_price (Giảm một nửa), "
        "free (Miễn phí)",
        examples=["same_as_new"],
    )
    rerun_edited: RerunEdited = Field(
        description="Sửa phụ đề rồi tạo lại video: free (Miễn phí, khuyên dùng) hoặc full_price",
        examples=["free"],
    )
    credit_expiry: CreditExpiry = Field(
        description="Hạn dùng credit, chỉ áp cho credit cộng sau khi lưu", examples=["none"]
    )
    auto_refund_failed: bool = Field(description="Tự hoàn credit khi video gặp sự cố")
    auto_refund_cancelled: bool = Field(description="Tự hoàn credit khi người dùng huỷ trước lúc lồng xong")
    low_balance_threshold: int = Field(ge=0, le=100, examples=[5])
    order_expiry_minutes: int = Field(ge=5, le=60, examples=[15])


class PricingSettingsResponse(PricingSettingsFields):
    """Cài đặt giá hiện hành; version là id dòng pricing_settings mới nhất."""

    version: int = Field(ge=1, examples=[3])
    updated_at: UtcDateTime


class PricingSettingsUpdate(RequestModel):
    """Lưu cài đặt mới (thêm một dòng pricing_settings); version là bản đang sửa, cũ thì 409."""

    version: int = Field(ge=0, examples=[3])
    credits_per_minute: int = Field(ge=1, le=20, examples=[2])
    signup_bonus: int = Field(ge=0, le=500, examples=[10])
    extra_version: ExtraVersion = Field(examples=["half_price"])
    rerun_edited: RerunEdited = Field(examples=["free"])
    credit_expiry: CreditExpiry = Field(examples=["none"])
    auto_refund_failed: bool
    auto_refund_cancelled: bool
    low_balance_threshold: int = Field(ge=0, le=100, examples=[5])
    order_expiry_minutes: int = Field(ge=5, le=60, examples=[15])


class TransactionsSummary(ApiModel):
    """Tính trên khoảng ngày (from, to) và các bộ lọc khác trừ status; revenue chỉ tính succeeded.

    Khi cổng hiện hành là cổng thật (PAYMENT_PROVIDER khác simulated) và không lọc theo provider, summary bỏ
    đơn thanh toán thử để doanh thu chỉ là tiền thật (docs/adr/1029); danh sách vẫn hiện mọi đơn.
    """

    total: int = Field(ge=0, examples=[66])
    succeeded: int = Field(ge=0, examples=[60])
    pending: int = Field(ge=0, examples=[1])
    failed: int = Field(ge=0, examples=[3])
    expired: int = Field(ge=0, examples=[0])
    refunded: int = Field(ge=0, examples=[2])
    revenue_vnd: Vnd = Field(examples=[8640000])
    success_rate: float = Field(
        ge=0, le=1, description="succeeded / total, làm tròn 2 chữ số; 0 khi total 0", examples=[0.91]
    )


class TransactionUser(ApiModel):
    id: str = Field(examples=["usr_4k8m2q7x"])
    display_name: str = Field(examples=["Minh Anh"])


class TransactionItem(ApiModel):
    id: str = Field(examples=["ord_8c4v6b2n"])
    code: str = Field(examples=["GD-10507"])
    invoice_no: str | None = Field(default=None, examples=["HĐ-10507"])
    user: TransactionUser
    pack_name: str = Field(examples=["Gói Dùng thử"])
    amount_vnd: Vnd = Field(examples=[99000])
    method: OrderMethodValue
    status: OrderStatusValue
    created_at: UtcDateTime
    provider: PaymentProviderValue = Field(
        description="Cổng của đơn: simulated (thử, không có tiền thật), sandbox, sepay (chuyển khoản thật)",
        examples=["sepay"],
    )
    provider_ref: str | None = Field(
        default=None, description="Mã giao dịch phía cổng (SEPAY-<id> của SePay)", examples=["SEPAY-92704"]
    )
    paid_at: UtcDateTime | None = None


class TransactionsResponse(ApiModel):
    """Trang giao dịch (format=json): summary cộng danh sách phân trang theo mọi bộ lọc."""

    summary: TransactionsSummary
    items: list[TransactionItem]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total: int = Field(ge=0)


class ReversalEntry(ApiModel):
    id: str = Field(examples=["led_7c9e2g4j"])
    type: Literal["purchase_reversal"] = "purchase_reversal"
    amount: Credits = Field(examples=[-300])
    balance_after: Credits = Field(examples=[10])


class RefundResponse(ApiModel):
    id: str = Field(examples=["ord_9b3d5f7h"])
    status: Literal["refunded"] = "refunded"
    refunded_at: UtcDateTime
    reversal_entry: ReversalEntry


BankTransferResultValue = Literal[
    "credited", "already_paid", "underpaid", "no_code", "unknown_order", "wrong_account"
]


class BankTransferOrder(ApiModel):
    id: str = Field(examples=["ord_3x7m2k9q"])
    code: str = Field(examples=["GD-10567"])
    status: OrderStatusValue
    user: TransactionUser


class BankTransferItem(ApiModel):
    """Một giao dịch tiền vào SePay báo về (payment_events)."""

    id: str = Field(examples=["pev_4k8m2q7x"])
    event_id: str = Field(description="Mã giao dịch trên SePay", examples=["92704"])
    amount_vnd: Vnd = Field(examples=[279000])
    content: str | None = Field(default=None, examples=["NGUYEN VAN A chuyen tien GD10567"])
    reference_code: str | None = Field(
        default=None, description="Mã tham chiếu ngân hàng", examples=["FT2633"]
    )
    transferred_at: UtcDateTime | None = None
    created_at: UtcDateTime
    result: BankTransferResultValue = Field(
        description="credited: đã cộng credit; already_paid: đơn đã trả trước đó; underpaid: thiếu tiền; "
        "no_code: không có mã GD; unknown_order: mã không khớp đơn; wrong_account: sai tài khoản nhận",
        examples=["credited"],
    )
    order: BankTransferOrder | None = None
    resolved_at: UtcDateTime | None = None
    resolved_by: str | None = Field(default=None, description="Tên quản trị viên đã đánh dấu xử lý")


class BankTransfersSummary(ApiModel):
    """Trên khoảng ngày (from, to): tổng tiền vào, phần đã cộng credit, phần chưa khớp chưa xử lý."""

    count: int = Field(ge=0, examples=[12])
    received_vnd: Vnd = Field(examples=[3348000])
    credited_count: int = Field(ge=0, examples=[11])
    credited_vnd: Vnd = Field(examples=[3069000])
    unmatched_count: int = Field(ge=0, description="Chưa cộng credit và chưa đánh dấu xử lý", examples=[1])
    unmatched_vnd: Vnd = Field(examples=[279000])


class BankTransfersResponse(ApiModel):
    summary: BankTransfersSummary
    items: list[BankTransferItem]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total: int = Field(ge=0)


TRANSACTIONS_CSV_COLUMNS: tuple[str, ...] = (
    "code",
    "invoice_no",
    "email",
    "pack",
    "credits",
    "amount_vnd",
    "method",
    "status",
    "created_at",
    "provider",
    "provider_ref",
    "paid_at",
)
"""Cột của file CSV giao dịch (format=csv), đúng thứ tự."""


__all__ = [
    "ADJUST_MAX_ABS",
    "REASON_MIN_LENGTH",
    "TRANSACTIONS_CSV_COLUMNS",
    "AdjustEntry",
    "AdminJobBilling",
    "AdminJobItem",
    "AdminJobOwner",
    "AdminJobPage",
    "AdminJobStatus",
    "AdminLoginRequest",
    "AdminLoginResponse",
    "BankTransferItem",
    "BankTransferOrder",
    "BankTransferResultValue",
    "BankTransfersResponse",
    "BankTransfersSummary",
    "AdminLoginUser",
    "AdminMeResponse",
    "AdminMeUser",
    "AdminPack",
    "AdminPacksResponse",
    "AdminRoleValue",
    "AdminStatsResponse",
    "AdminStatusValue",
    "AdminUserCredits",
    "AdminUserDetailResponse",
    "AdminUserJobCounts",
    "AdminUserListItem",
    "AdminUserLock",
    "AdminUserPage",
    "AdminUserProfile",
    "AdminUserRecentJob",
    "AdminUserSort",
    "CreditAdjustRequest",
    "CreditAdjustResponse",
    "CreditExpiry",
    "DailyCredits",
    "ExtraVersion",
    "PackCreateRequest",
    "PackUpdateRequest",
    "PricingSettingsFields",
    "PricingSettingsResponse",
    "PricingSettingsUpdate",
    "RefundResponse",
    "RerunEdited",
    "ReversalEntry",
    "StatsIncident",
    "StatsQueue",
    "StatsRange",
    "StatsRecentOrder",
    "StatsTiles",
    "TransactionItem",
    "TransactionUser",
    "TransactionsFormat",
    "TransactionsResponse",
    "TransactionsSummary",
    "UserLockRequest",
    "UserLockStateResponse",
    "UserUnlockRequest",
]
