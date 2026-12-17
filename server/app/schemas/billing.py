"""Schema của router billing (Hợp đồng API, Thanh toán).

- GET /billing/packs: `PacksResponse` (công khai).
- POST /billing/orders: `OrderCreateRequest` -> `OrderResponse` (201, Location, Idempotency-Key tuỳ chọn).
- GET /billing/orders/{order_id}, POST /billing/orders/{order_id}/confirm: `OrderResponse` (cùng một dạng với
  đơn vừa tạo, thêm ledger_entry_id, balance_after, invoice_no; ADR 0602).
- GET /billing/orders/{order_id}/invoice: `InvoiceResponse` (format=json) hoặc trang HTML in được.
- POST /billing/webhook: `WebhookEvent` (đọc từ body thô để kiểm chữ ký) -> `WebhookAck`.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator

from app.schemas.common import ApiModel, Credits, RequestModel, UtcDateTime, Vnd

OrderMethodValue = Literal["bank_qr", "e_wallet", "card"]
OrderStatusValue = Literal["pending", "succeeded", "failed", "expired", "refunded"]
PaymentProviderValue = Literal["simulated", "sandbox", "sepay"]
ConfirmOutcome = Literal["succeeded", "failed"]
InvoiceFormat = Literal["json", "html"]
WebhookEventType = Literal["payment.succeeded", "payment.failed"]

INVOICE_NOTE = "Hoá đơn minh hoạ của thanh toán thử, không phải hoá đơn thuế"
"""Câu bắt buộc trên hoá đơn của thanh toán thử và sandbox (JSON và HTML)."""

RECEIPT_NOTE = "Biên nhận nạp credit qua chuyển khoản ngân hàng, không phải hoá đơn thuế"
"""Câu trên biên nhận của đơn trả tiền thật qua SePay (docs/adr/1029)."""


# ---- Gói và giá công khai ----
class PackPublic(ApiModel):
    """Một gói đang bán."""

    id: str = Field(examples=["pack_3p5r7t9v"])
    name: str = Field(examples=["Gói Phổ biến"])
    credits: int = Field(ge=1, le=10000, examples=[100])
    price_vnd: Vnd = Field(examples=[279000])
    badge: str | None = Field(default=None, examples=["Tiết kiệm 15%"])


class PricingPublic(ApiModel):
    """Phần giá công khai: trang /login đọc signup_bonus."""

    credits_per_minute: int = Field(ge=1, examples=[1])
    signup_bonus: int = Field(ge=0, examples=[10])


class PacksResponse(ApiModel):
    """Chỉ gói is_active, sắp theo sort_order."""

    packs: list[PackPublic]
    pricing: PricingPublic
    methods: list[OrderMethodValue] = Field(examples=[["bank_qr", "e_wallet", "card"]])
    simulated: bool = Field(description="true khi PAYMENT_PROVIDER là simulated (thanh toán thử)")
    provider: PaymentProviderValue = Field(
        description="Cổng thanh toán hiện hành (PAYMENT_PROVIDER)", examples=["sepay"]
    )


# ---- Đơn mua ----
class OrderCreateRequest(RequestModel):
    pack_id: str = Field(min_length=1, examples=["pack_3p5r7t9v"])
    method: OrderMethodValue = Field(examples=["bank_qr"])


class OrderConfirmRequest(RequestModel):
    """Nút “Tôi đã thanh toán” (succeeded) hoặc “Giả lập thanh toán thất bại” (failed)."""

    outcome: ConfirmOutcome = Field(examples=["succeeded"])


class OrderPackRef(ApiModel):
    id: str = Field(examples=["pack_3p5r7t9v"])
    name: str = Field(description="Tên gói chụp lúc tạo đơn (orders.pack_name)", examples=["Gói Phổ biến"])


class NextAction(ApiModel):
    """Bước tiếp theo của người mua khi đơn còn pending.

    Thanh toán thử: type qr, qr_payload "LTV-DEMO|GD-10567|279000", transfer_note "GD10567".
    Cổng sandbox (F59) có thể trả type redirect kèm redirect_url.
    SePay (docs/adr/1029): type qr, qr_payload null, qr_image_url là ảnh VietQR thật (vietqr.app) đã điền số
    tiền và nội dung, kèm tài khoản nhận để chuyển khoản tay; kết quả đến qua webhook, trang tự hỏi lại đơn.
    """

    type: Literal["qr", "redirect"] = Field(examples=["qr"])
    qr_payload: str | None = Field(default=None, examples=["LTV-DEMO|GD-10567|279000"])
    transfer_note: str | None = Field(default=None, examples=["GD10567"])
    redirect_url: str | None = Field(default=None, examples=[None])
    qr_image_url: str | None = Field(
        default=None,
        description="Ảnh mã VietQR thật (chỉ SePay)",
        examples=["https://vietqr.app/img?acc=0123456789&bank=MBBank&amount=279000&des=GD10567"],
    )
    bank_name: str | None = Field(default=None, description="Ngân hàng nhận (chỉ SePay)", examples=["MBBank"])
    account_number: str | None = Field(default=None, examples=["0123456789"])
    account_name: str | None = Field(default=None, examples=["NGUYEN VAN A"])


class OrderResponse(ApiModel):
    """Một đơn của chính người gọi (tạo, xem, xác nhận dùng chung dạng này).

    next_action chỉ có khi status là pending (null ở trạng thái khác). ledger_entry_id, balance_after,
    invoice_no có khi đơn succeeded hoặc refunded (balance_after là số dư ngay sau dòng purchase).
    Đọc đơn pending đã quá expires_at thì đơn được chuyển expired ngay trong request.
    """

    id: str = Field(examples=["ord_3x7m2k9q"])
    code: str = Field(examples=["GD-10567"])
    status: OrderStatusValue = Field(examples=["pending"])
    pack: OrderPackRef
    credits: int = Field(ge=1, examples=[100])
    amount_vnd: Vnd = Field(examples=[279000])
    method: OrderMethodValue = Field(examples=["bank_qr"])
    provider: PaymentProviderValue = Field(examples=["simulated"])
    next_action: NextAction | None = None
    created_at: UtcDateTime
    expires_at: UtcDateTime
    paid_at: UtcDateTime | None = None
    ledger_entry_id: str | None = Field(default=None, examples=["led_8r2t4v6x"])
    balance_after: Credits | None = Field(default=None, examples=[112])
    invoice_no: str | None = Field(default=None, examples=["HĐ-10567"])


# ---- Hoá đơn ----
class InvoiceBuyer(ApiModel):
    name: str = Field(examples=["Minh Anh"])
    email: str = Field(examples=["minhanh@example.com"])


class InvoiceResponse(ApiModel):
    """Hoá đơn minh hoạ của đơn succeeded hoặc refunded (refunded_at khác null: trang ghi “Đã hoàn tiền”)."""

    invoice_no: str = Field(examples=["HĐ-10507"])
    order_id: str = Field(examples=["ord_8c4v6b2n"])
    code: str = Field(examples=["GD-10507"])
    buyer: InvoiceBuyer
    pack_name: str = Field(examples=["Gói Dùng thử"])
    credits: int = Field(ge=1, examples=[30])
    amount_vnd: Vnd = Field(examples=[99000])
    method: OrderMethodValue = Field(examples=["bank_qr"])
    paid_at: UtcDateTime
    simulated: bool = Field(description="true khi đơn đi qua thanh toán thử")
    note: str = Field(examples=[INVOICE_NOTE])
    refunded_at: UtcDateTime | None = Field(
        default=None, description="Thời điểm hoàn tiền; null khi chưa hoàn"
    )


# ---- Webhook cổng sandbox ----
class WebhookEvent(ApiModel):
    """Body webhook của cổng sandbox (F59); chữ ký ở header X-Signature: t=<unix>,v1=<hmac-sha256 hex>."""

    event_id: str = Field(min_length=1, examples=["evt_1a2b3c4d"])
    type: WebhookEventType = Field(examples=["payment.succeeded"])
    order_id: str = Field(min_length=1, examples=["ord_3x7m2k9q"])
    provider_ref: str | None = Field(default=None, examples=["SBX-0001"])

    @field_validator("event_id", "order_id")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()


class SepayWebhook(ApiModel):
    """Body webhook SePay (docs.sepay.vn/tich-hop-webhooks.html), mỗi giao dịch ngân hàng một lần gọi.

    id là mã giao dịch trên SePay (chống trùng theo id), code là mã thanh toán SePay nhận ra trong nội dung
    (null khi chưa cấu hình), transferType "in" (tiền vào) hoặc "out". Trường lạ được bỏ qua.
    """

    id: int
    gateway: str | None = None
    transactionDate: str | None = None  # noqa: N815 - tên trường của SePay
    accountNumber: str | None = None  # noqa: N815
    subAccount: str | None = None  # noqa: N815
    code: str | None = None
    content: str | None = None
    transferType: Literal["in", "out"]  # noqa: N815
    transferAmount: int = Field(ge=0)  # noqa: N815
    accumulated: int | None = None
    referenceCode: str | None = None  # noqa: N815
    description: str | None = None


class WebhookAck(ApiModel):
    """received cho cổng sandbox; success: SePay chỉ coi là đã nhận khi body có {"success": true}."""

    received: Literal[True] = True
    success: Literal[True] = True


__all__ = [
    "INVOICE_NOTE",
    "RECEIPT_NOTE",
    "ConfirmOutcome",
    "InvoiceBuyer",
    "InvoiceFormat",
    "InvoiceResponse",
    "NextAction",
    "OrderConfirmRequest",
    "OrderCreateRequest",
    "OrderMethodValue",
    "OrderPackRef",
    "OrderResponse",
    "OrderStatusValue",
    "PackPublic",
    "PacksResponse",
    "PaymentProviderValue",
    "PricingPublic",
    "SepayWebhook",
    "WebhookAck",
    "WebhookEvent",
    "WebhookEventType",
]
