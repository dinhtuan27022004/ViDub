"""Cổng thanh toán (Hợp đồng API, Thanh toán; Luồng credit mục 4).

`PaymentProvider` là giao diện chung; `get_provider()` chọn theo PAYMENT_PROVIDER:
- simulated (mặc định): `SimulatedProvider`, thanh toán thử. Mã QR "LTV-DEMO|<code>|<amount_vnd>", nội
  dung chuyển khoản là code bỏ gạch ngang (GD10567), provider_ref SIM-<8 ký tự hoa của id đơn>
  (ids.simulated_provider_ref).
  Kết quả do người dùng bấm “Tôi đã thanh toán” hoặc “Giả lập thanh toán thất bại” (POST .../confirm).
- sandbox (F59, Could): `SandboxProvider`, kết quả đến qua POST /billing/webhook có chữ ký
  X-Signature: t=<unix>,v1=<hex hmac-sha256(PAYMENT_WEBHOOK_SECRET, "<t>.<body>")>, lệch quá 5 phút là sai
  (ADR 0802).
- sepay: `SepayProvider`, chuyển khoản ngân hàng thật qua SePay (docs/adr/1029). Trang hiện ảnh VietQR thật
  (vietqr.app) có sẵn số tiền và nội dung GD10567; SePay gọi POST /billing/webhook với
  "Authorization: Apikey <PAYMENT_WEBHOOK_SECRET>" cho mỗi giao dịch; service ghép giao dịch với đơn theo mã
  GD trong nội dung.

Provider không ghi CSDL: chỉ dựng bước thanh toán và kiểm kết quả; complete_order mới đổi đơn và ghi sổ.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, Protocol, runtime_checkable
from urllib.parse import urlencode

from pydantic import ValidationError

from app.core.enums import PaymentProviderName
from app.core.timeutil import utcnow
from app.db.models import Order
from app.errors import ApiError, validation_error
from app.ids import simulated_provider_ref
from app.schemas.billing import NextAction, SepayWebhook, WebhookEvent
from app.settings import Settings, get_settings

PaymentOutcome = Literal["succeeded", "failed"]

SIMULATED_QR_PREFIX = "LTV-DEMO"
SANDBOX_QR_PREFIX = "LTV-SBX"
SIMULATED_FAILURE_REASON = "Giả lập thanh toán thất bại"
WEBHOOK_SIGNATURE_HEADER = "X-Signature"
WEBHOOK_TOLERANCE_SEC = 300
"""Timestamp trong X-Signature lệch quá 5 phút so với đồng hồ máy chủ thì từ chối."""


@dataclass(frozen=True, slots=True)
class PaymentResult:
    """Kết quả thanh toán mà provider xác nhận cho một đơn."""

    order_id: str
    outcome: PaymentOutcome
    provider_ref: str | None
    failure_reason: str | None = None


@runtime_checkable
class PaymentProvider(Protocol):
    """Giao diện cổng thanh toán."""

    name: PaymentProviderName

    def create_payment(self, order: Order) -> NextAction:
        """Bước tiếp theo cho đơn pending vừa tạo (mã QR hoặc link chuyển hướng). Không ghi CSDL."""
        ...

    def confirm(self, order: Order, outcome: PaymentOutcome) -> PaymentResult:
        """Kết quả do người dùng tự xác nhận (chỉ thanh toán thử). Cổng thật ném
        ApiError("SIMULATION_DISABLED")."""
        ...

    def verify_webhook(self, headers: Mapping[str, str], body: bytes) -> WebhookEvent:
        """Kiểm chữ ký và đọc body webhook.

        Sai chữ ký, thiếu header, timestamp lệch quá WEBHOOK_TOLERANCE_SEC hoặc chưa cấu hình
        PAYMENT_WEBHOOK_SECRET: ApiError("WEBHOOK_SIGNATURE_INVALID"). Body không đọc được (sau khi chữ ký
        đúng): ApiError("VALIDATION_ERROR"). Thanh toán thử không nhận webhook: ApiError("NOT_FOUND").
        """
        ...


class SimulatedProvider:
    """Thanh toán thử (PAYMENT_PROVIDER=simulated): không có tiền thật nào được chuyển."""

    name: PaymentProviderName = PaymentProviderName.SIMULATED

    def create_payment(self, order: Order) -> NextAction:
        """NextAction(type="qr", qr_payload=f"LTV-DEMO|{order.code}|{order.amount_vnd}",
        transfer_note=order.code.replace("-", ""))."""
        return NextAction(
            type="qr",
            qr_payload=f"{SIMULATED_QR_PREFIX}|{order.code}|{order.amount_vnd}",
            transfer_note=order.code.replace("-", ""),
        )

    def confirm(self, order: Order, outcome: PaymentOutcome) -> PaymentResult:
        """PaymentResult(order.id, outcome, provider_ref=simulated_provider_ref(order.id),
        failure_reason "Giả lập thanh toán thất bại" khi outcome failed)."""
        return PaymentResult(
            order_id=order.id,
            outcome=outcome,
            provider_ref=simulated_provider_ref(order.id),
            failure_reason=SIMULATED_FAILURE_REASON if outcome == "failed" else None,
        )

    def verify_webhook(self, headers: Mapping[str, str], body: bytes) -> WebhookEvent:
        """Thanh toán thử không có webhook: luôn ApiError("NOT_FOUND")."""
        raise ApiError("NOT_FOUND")


def _header(headers: Mapping[str, str], name: str) -> str | None:
    lowered = name.lower()
    for key, value in headers.items():
        if key.lower() == lowered:
            return value
    return None


def sign_webhook(secret: str, timestamp: int, body: bytes) -> str:
    """Giá trị header X-Signature cho body (cổng sandbox ký như vậy; test dùng để giả cổng)."""
    digest = hmac.new(secret.encode("utf-8"), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


class SandboxProvider:
    """Cổng sandbox (F59): kết quả thanh toán đến qua webhook có chữ ký HMAC-SHA256 (ADR 0802).

    Không có trang thanh toán riêng: bước tiếp theo là mã QR chuyển khoản như thanh toán thử nhưng tiền tố
    LTV-SBX; người dùng không tự xác nhận được (confirm: SIMULATION_DISABLED).
    """

    name: PaymentProviderName = PaymentProviderName.SANDBOX

    def __init__(self, secret: str | None) -> None:
        self._secret = secret

    def create_payment(self, order: Order) -> NextAction:
        return NextAction(
            type="qr",
            qr_payload=f"{SANDBOX_QR_PREFIX}|{order.code}|{order.amount_vnd}",
            transfer_note=order.code.replace("-", ""),
        )

    def confirm(self, order: Order, outcome: PaymentOutcome) -> PaymentResult:
        raise ApiError("SIMULATION_DISABLED")

    def verify_webhook(self, headers: Mapping[str, str], body: bytes) -> WebhookEvent:
        if not self._secret:
            raise ApiError("WEBHOOK_SIGNATURE_INVALID")
        raw = _header(headers, WEBHOOK_SIGNATURE_HEADER)
        if not raw:
            raise ApiError("WEBHOOK_SIGNATURE_INVALID")
        parts: dict[str, str] = {}
        for piece in raw.split(","):
            key, sep, value = piece.strip().partition("=")
            if sep:
                parts[key.strip()] = value.strip()
        try:
            timestamp = int(parts["t"])
            signature = parts["v1"]
        except (KeyError, ValueError):
            raise ApiError("WEBHOOK_SIGNATURE_INVALID") from None
        if abs(utcnow().timestamp() - timestamp) > WEBHOOK_TOLERANCE_SEC:
            raise ApiError("WEBHOOK_SIGNATURE_INVALID")
        expected = sign_webhook(self._secret, timestamp, body).split("v1=", 1)[1]
        if not hmac.compare_digest(expected, signature.lower()):
            raise ApiError("WEBHOOK_SIGNATURE_INVALID")
        try:
            payload = json.loads(body.decode("utf-8"))
            return WebhookEvent.model_validate(payload)
        except (UnicodeDecodeError, ValueError) as exc:
            if isinstance(exc, ValidationError):
                raise validation_error(
                    [
                        (".".join(str(part) for part in err["loc"]) or "body", err["msg"])
                        for err in exc.errors()
                    ]
                ) from None
            raise validation_error([("body", "Body không phải JSON hợp lệ")]) from None


VIETQR_IMAGE_URL = "https://vietqr.app/img"
"""Ảnh VietQR động mà SePay hướng dẫn nhúng (docs.sepay.vn/tao-qr-code-vietqr-dong.html)."""

_ORDER_CODE_IN_TEXT = re.compile(r"GD-?\s?(\d{1,12})(?!\d)", re.IGNORECASE)
"""Mã đơn trong nội dung chuyển khoản: GD10567, gd10567, GD-10567, kể cả khi ngân hàng dính liền với chữ khác
(chuyentienGD10567). Khớp nhầm vẫn an toàn: service chỉ cộng khi đúng đơn SePay và đủ số tiền."""


def order_code_in_text(*texts: str | None) -> str | None:
    """Mã đơn "GD-<số>" đầu tiên tìm thấy trong các chuỗi (code SePay trước, rồi content, description)."""
    for text in texts:
        if not text:
            continue
        match = _ORDER_CODE_IN_TEXT.search(text)
        if match:
            return f"GD-{int(match.group(1))}"
    return None


class SepayProvider:
    """Chuyển khoản ngân hàng thật qua SePay (docs/adr/1029).

    create_payment: mã VietQR thật (ảnh vietqr.app) đã điền số tiền và nội dung chuyển khoản, kèm thông tin
    tài khoản nhận. Người dùng không tự xác nhận được (confirm: SIMULATION_DISABLED). verify_webhook kiểm
    "Authorization: Apikey <khoá>" rồi đọc body thành SepayWebhook; ghép với đơn ở billing.service.
    """

    name: PaymentProviderName = PaymentProviderName.SEPAY

    def __init__(
        self,
        api_key: str | None,
        *,
        bank: str | None,
        account_number: str | None,
        account_name: str | None,
    ) -> None:
        self._api_key = api_key
        self.bank = bank
        self.account_number = account_number
        self.account_name = account_name

    def create_payment(self, order: Order) -> NextAction:
        note = order.code.replace("-", "")
        image = None
        if self.bank and self.account_number:
            query = {
                "acc": self.account_number,
                "bank": self.bank,
                "amount": str(order.amount_vnd),
                "des": note,
                "template": "compact",
            }
            if self.account_name:
                query["holder"] = self.account_name
            image = f"{VIETQR_IMAGE_URL}?{urlencode(query)}"
        return NextAction(
            type="qr",
            qr_payload=None,
            transfer_note=note,
            qr_image_url=image,
            bank_name=self.bank,
            account_number=self.account_number,
            account_name=self.account_name,
        )

    def confirm(self, order: Order, outcome: PaymentOutcome) -> PaymentResult:
        raise ApiError("SIMULATION_DISABLED")

    def verify_webhook(self, headers: Mapping[str, str], body: bytes) -> SepayWebhook:  # type: ignore[override]
        """Sai hoặc thiếu "Authorization: Apikey <khoá>", chưa cấu hình khoá: WEBHOOK_SIGNATURE_INVALID (401).
        Body không phải JSON SePay: VALIDATION_ERROR (400)."""
        if not self._api_key:
            raise ApiError("WEBHOOK_SIGNATURE_INVALID")
        raw = (_header(headers, "Authorization") or "").strip()
        scheme, _, key = raw.partition(" ")
        if scheme.lower() != "apikey" or not hmac.compare_digest(
            key.strip().encode("utf-8"), self._api_key.encode("utf-8")
        ):
            raise ApiError("WEBHOOK_SIGNATURE_INVALID")
        try:
            return SepayWebhook.model_validate(json.loads(body.decode("utf-8")))
        except ValidationError as exc:
            raise validation_error(
                [(".".join(str(part) for part in err["loc"]) or "body", err["msg"]) for err in exc.errors()]
            ) from None
        except (UnicodeDecodeError, ValueError):
            raise validation_error([("body", "Body không phải JSON hợp lệ")]) from None


def revenue_providers(settings: Settings | None = None) -> tuple[str, ...] | None:
    """Cổng được tính vào số liệu doanh thu: cổng thật đang bật thì bỏ đơn thanh toán thử (không có tiền thật,
    docs/adr/1029); đang ở thanh toán thử thì tính mọi đơn (None = không lọc)."""
    if PaymentProviderName.SIMULATED.value == (settings or get_settings()).PAYMENT_PROVIDER:
        return None
    return tuple(p.value for p in PaymentProviderName if p != PaymentProviderName.SIMULATED)


def provider_by_name(name: str, settings: Settings | None = None) -> PaymentProvider:
    """Provider theo tên lưu ở orders.provider (đơn tạo bằng cổng nào thì dựng bước thanh toán bằng cổng
    đó)."""
    settings = settings or get_settings()
    if name == PaymentProviderName.SIMULATED.value:
        return SimulatedProvider()
    if name == PaymentProviderName.SANDBOX.value:
        secret = settings.PAYMENT_WEBHOOK_SECRET
        return SandboxProvider(secret.get_secret_value() if secret is not None else None)
    if name == PaymentProviderName.SEPAY.value:
        secret = settings.PAYMENT_WEBHOOK_SECRET
        return SepayProvider(
            secret.get_secret_value() if secret is not None else None,
            bank=settings.SEPAY_BANK,
            account_number=settings.SEPAY_ACCOUNT_NUMBER,
            account_name=settings.SEPAY_ACCOUNT_NAME,
        )
    raise ValueError(f"Cổng thanh toán lạ: {name!r}")


def get_provider(settings: Settings | None = None) -> PaymentProvider:
    """Provider theo settings.PAYMENT_PROVIDER (mặc định get_settings()): simulated -> SimulatedProvider(),
    sandbox -> SandboxProvider(PAYMENT_WEBHOOK_SECRET), sepay -> SepayProvider(PAYMENT_WEBHOOK_SECRET,
    SEPAY_*)."""
    settings = settings or get_settings()
    return provider_by_name(settings.PAYMENT_PROVIDER, settings)


__all__ = [
    "SANDBOX_QR_PREFIX",
    "SIMULATED_FAILURE_REASON",
    "SIMULATED_QR_PREFIX",
    "WEBHOOK_SIGNATURE_HEADER",
    "WEBHOOK_TOLERANCE_SEC",
    "PaymentOutcome",
    "PaymentProvider",
    "PaymentResult",
    "SandboxProvider",
    "SepayProvider",
    "SimulatedProvider",
    "get_provider",
    "provider_by_name",
    "order_code_in_text",
    "revenue_providers",
    "sign_webhook",
]
