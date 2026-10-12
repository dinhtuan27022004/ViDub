"""Cổng thanh toán (Hợp đồng API, Thanh toán; Luồng credit mục 4).

`PaymentProvider` là giao diện chung; `get_provider()` chọn theo PAYMENT_PROVIDER:
- simulated (mặc định): `SimulatedProvider`, thanh toán thử. Mã QR "LTV-DEMO|<code>|<amount_vnd>", nội
  dung chuyển khoản là code bỏ gạch ngang (GD10567), provider_ref SIM-<8 ký tự hoa của id đơn>
  (ids.simulated_provider_ref).
  Kết quả do người dùng bấm “Tôi đã thanh toán” hoặc “Giả lập thanh toán thất bại” (POST .../confirm).
- sandbox (F59, Could): `SandboxProvider`, kết quả đến qua POST /billing/webhook có chữ ký
  X-Signature: t=<unix>,v1=<hex hmac-sha256(PAYMENT_WEBHOOK_SECRET, "<t>.<body>")>, lệch quá 5 phút là sai
  (ADR 0802).

Provider không ghi CSDL: chỉ dựng bước thanh toán và kiểm kết quả; complete_order mới đổi đơn và ghi sổ.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, Protocol, runtime_checkable

from pydantic import ValidationError

from app.core.enums import PaymentProviderName
from app.core.timeutil import utcnow
from app.db.models import Order
from app.errors import ApiError, validation_error
from app.ids import simulated_provider_ref
from app.schemas.billing import NextAction, WebhookEvent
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


def provider_by_name(name: str, settings: Settings | None = None) -> PaymentProvider:
    """Provider theo tên lưu ở orders.provider (đơn tạo bằng cổng nào thì dựng bước thanh toán bằng cổng
    đó)."""
    settings = settings or get_settings()
    if name == PaymentProviderName.SIMULATED.value:
        return SimulatedProvider()
    if name == PaymentProviderName.SANDBOX.value:
        secret = settings.PAYMENT_WEBHOOK_SECRET
        return SandboxProvider(secret.get_secret_value() if secret is not None else None)
    raise ValueError(f"Cổng thanh toán lạ: {name!r}")


def get_provider(settings: Settings | None = None) -> PaymentProvider:
    """Provider theo settings.PAYMENT_PROVIDER (mặc định get_settings()): simulated -> SimulatedProvider(),
    sandbox -> SandboxProvider(PAYMENT_WEBHOOK_SECRET)."""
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
    "SimulatedProvider",
    "get_provider",
    "provider_by_name",
    "sign_webhook",
]
