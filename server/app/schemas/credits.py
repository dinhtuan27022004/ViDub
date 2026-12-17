"""Schema của router credits (Hợp đồng API, Credit) và các mảnh dùng lại ở khu quản trị.

- GET /credits/balance: `CreditsBalanceResponse`.
- GET /credits/ledger: `LedgerPage` (Page[LedgerItem]); GET /admin/users/{user_id}/ledger dùng
  `AdminLedgerPage` (thêm actor ở dòng adjust và purchase_reversal).
- GET /credits/estimate: `CreditEstimateResponse`.

Ánh xạ loại dòng sổ sang nhóm lọc (category) của trang Credit:
topup = signup_bonus, purchase; usage = hold (kèm hold_status held, charged, released);
refund = release;
adjustment = adjust, purchase_reversal, expire (ADR 0601). Dòng charge (amount 0) không hiện riêng mà đổi
hold_status của dòng hold tương ứng.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from app.schemas.common import ApiModel, Credits, Page, UtcDateTime

LedgerCategory = Literal["topup", "usage", "refund", "adjustment"]
LedgerItemType = Literal[
    "signup_bonus", "purchase", "hold", "release", "adjust", "purchase_reversal", "expire"
]
LedgerHoldStatus = Literal["held", "charged", "released"]
EstimateKind = Literal["dub", "new_version", "rerender", "reuse_hold"]
EstimateFromStage = Literal["extract", "separate", "asr", "diarize", "translate", "tts", "mix"]

LEDGER_CATEGORY_TYPES: dict[str, tuple[str, ...]] = {
    "topup": ("signup_bonus", "purchase"),
    "usage": ("hold",),
    "refund": ("release",),
    "adjustment": ("adjust", "purchase_reversal", "expire"),
}
"""Nhóm lọc -> các loại dòng sổ thuộc nhóm đó (dòng charge không bao giờ trả ra)."""


# ---- Số dư ----
class CreditsBalanceResponse(ApiModel):
    """Chip số dư trên thanh trên cùng (cập nhật thêm bằng sự kiện credit.updated)."""

    balance: Credits = Field(
        description="Số dư khả dụng, đọc từ users.balance (đã trừ phần giữ)", examples=[12]
    )
    held: Credits = Field(description="Tổng credit_holds đang held", examples=[5])
    minutes_available: int = Field(
        ge=0,
        description="Số phút video lồng được với số dư khả dụng: balance // credits_per_minute",
        examples=[12],
    )
    credits_per_minute: int = Field(
        ge=1, description="Giá hiện hành, credit cho mỗi phút video", examples=[1]
    )
    low_balance: bool = Field(description="balance < low_balance_threshold (ngưỡng 0 thì luôn false)")
    low_balance_threshold: int = Field(ge=0, examples=[5])


# ---- Lịch sử credit ----
class ActorRef(ApiModel):
    """Người thực hiện (quản trị viên) ở dòng điều chỉnh, khoá tài khoản..."""

    id: str = Field(examples=["usr_9q2w7e4r"])
    display_name: str = Field(examples=["Quản trị viên"])


class LedgerJobRef(ApiModel):
    """Job của dòng sổ; title lấy từ credit_holds.job_title (job có thể đã bị xoá)."""

    id: str = Field(examples=["job_5r8t2w6y"])
    title: str = Field(examples=["Trailer mới"])
    run_no: int = Field(ge=1, examples=[1])


class LedgerItem(ApiModel):
    """Một dòng lịch sử credit của người dùng."""

    id: str = Field(examples=["led_6c7d8e9f"])
    category: LedgerCategory = Field(examples=["refund"])
    type: LedgerItemType = Field(examples=["release"])
    amount: Credits = Field(description="Thay đổi số dư khả dụng (+ cộng, − trừ)", examples=[5])
    balance_after: Credits = Field(examples=[35])
    hold_status: LedgerHoldStatus | None = Field(
        default=None, description="Chỉ có ở dòng hold: held, charged hoặc released; dòng khác là null"
    )
    description: str = Field(
        description="Câu hiển thị tiếng Việt (credit_ledger.memo)",
        examples=["Hoàn credit “Trailer mới” gặp sự cố"],
    )
    job: LedgerJobRef | None = None
    order_id: str | None = Field(default=None, examples=[None])
    reason: str | None = Field(default=None, description="Lý do quản trị viên ghi ở dòng adjust")
    created_at: UtcDateTime


class AdminLedgerItem(LedgerItem):
    """Dòng lịch sử ở khu quản trị: thêm actor ở dòng adjust và purchase_reversal (null ở dòng khác)."""

    actor: ActorRef | None = None


LedgerPage = Page[LedgerItem]
AdminLedgerPage = Page[AdminLedgerItem]


# ---- Báo giá ----
class CreditEstimateResponse(ApiModel):
    """Báo trước số credit; không ghi gì vào CSDL.

    kind: dub (lồng mới, đủ giá), new_version (lồng lại bằng giọng khác, theo extra_version), rerender (sửa
    phụ đề rồi tạo lại video, theo rerun_edited; free true khi miễn phí) hoặc reuse_hold (job đang chờ duyệt
    còn khoản giữ mở, credits 0).
    """

    kind: EstimateKind = Field(examples=["new_version"])
    duration: float = Field(ge=0, description="Độ dài video tính bằng giây", examples=[312.48])
    minutes: int = Field(ge=0, description="ceil(duration / 60)", examples=[6])
    credits_per_minute: int = Field(ge=1, examples=[1])
    credits: Credits = Field(ge=0, description="Số credit sẽ giữ tạm", examples=[6])
    free: bool = Field(description="true khi lần chạy này không tốn credit theo cài đặt giá")
    balance: Credits = Field(description="Số dư khả dụng hiện tại", examples=[12])
    enough: bool = Field(description="balance >= credits")
    shortfall: Credits = Field(ge=0, description="max(0, credits − balance)", examples=[0])
    balance_after: Credits = Field(
        description="balance − credits khi đủ, ngược lại bằng balance", examples=[6]
    )
    suggested_pack_id: str | None = Field(
        default=None,
        description="Gói đang bán nhỏ nhất có credits >= shortfall; null khi đủ credit",
        examples=[None],
    )


__all__ = [
    "LEDGER_CATEGORY_TYPES",
    "ActorRef",
    "AdminLedgerItem",
    "AdminLedgerPage",
    "CreditEstimateResponse",
    "CreditsBalanceResponse",
    "EstimateFromStage",
    "EstimateKind",
    "LedgerCategory",
    "LedgerHoldStatus",
    "LedgerItem",
    "LedgerItemType",
    "LedgerJobRef",
    "LedgerPage",
]
