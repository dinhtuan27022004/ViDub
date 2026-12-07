"""Router billing: Thanh toán.

Endpoint: GET /billing/packs (công khai), POST /billing/orders, GET /billing/orders/{order_id},
POST /billing/orders/{order_id}/confirm, GET /billing/orders/{order_id}/invoice (CurrentUser, OwnedOrder),
POST /billing/webhook (công khai, chỉ khi PAYMENT_PROVIDER là sandbox hoặc sepay).
Nghiệp vụ ở app.billing.service; cổng thanh toán ở app.billing.providers.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Header, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.auth.deps import CurrentUser, OwnedOrder
from app.billing import service as billing
from app.billing.providers import get_provider
from app.db.session import DbSession
from app.errors import ApiError
from app.schemas.billing import (
    InvoiceFormat,
    InvoiceResponse,
    OrderConfirmRequest,
    OrderCreateRequest,
    OrderResponse,
    PacksResponse,
    WebhookAck,
    WebhookEvent,
)
from app.schemas.common import error_responses
from app.settings import get_settings

router = APIRouter(tags=["billing"])

IdempotencyKeyOptional = Annotated[
    str | None,
    Header(
        alias="Idempotency-Key",
        min_length=8,
        max_length=64,
        description="Tuỳ chọn, 8–64 ký tự. Gửi lại cùng khoá và cùng body nhận lại đơn cũ "
        "(Idempotent-Replayed: true); cùng khoá khác body: 422 IDEMPOTENCY_KEY_MISMATCH.",
    ),
]
SignatureHeader = Annotated[
    str | None,
    Header(alias="X-Signature", description="t=<unix>,v1=<hmac-sha256 hex> của cổng sandbox"),
]

_HTML_INVOICE: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "Hoá đơn (JSON mặc định; format=html trả trang in được text/html; charset=utf-8)",
        "content": {"text/html": {"schema": {"type": "string"}}},
    }
}
_WEBHOOK_BODY: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "content": {"application/json": {"schema": WebhookEvent.model_json_schema()}},
    }
}


@router.get(
    "/billing/packs",
    response_model=PacksResponse,
    summary="Các gói đang bán và thông tin giá công khai",
)
def packs(db: DbSession) -> PacksResponse:
    """Chỉ trả gói is_active, sắp theo sort_order (billing.service.packs_response). Gói ngừng bán (ví dụ Gói
    Sinh viên pack_6k8m2p4r) không có ở đây. Trang /login đọc pricing.signup_bonus."""
    return billing.packs_response(db)


@router.post(
    "/billing/orders",
    status_code=status.HTTP_201_CREATED,
    response_model=OrderResponse,
    summary="Tạo đơn mua gói ở trạng thái pending",
    responses={
        201: {
            "description": "Đã tạo; header Location: /api/v1/billing/orders/{id}. Gửi lại cùng "
            "Idempotency-Key và cùng body nhận lại response này kèm Idempotent-Replayed: true",
        },
        **error_responses(400, 401, 404, 409, 422, 429),
    },
)
def create_order(
    body: OrderCreateRequest,
    request: Request,
    response: Response,
    user: CurrentUser,
    db: DbSession,
    idempotency_key: IdempotencyKeyOptional = None,
) -> OrderResponse:
    """Chụp tên gói, credit, giá vào orders (billing.service.create_order). Mỗi tài khoản tối đa 1 đơn
    pending: đơn mới làm đơn cũ thành expired. Hạn bằng order_expiry_minutes (mặc định 15). Lỗi: 404
    PACK_NOT_FOUND, 409 PACK_INACTIVE, 422 IDEMPOTENCY_KEY_MISMATCH, 429 RATE_LIMITED (quá 10 đơn mỗi giờ).
    Đặt header Location và, khi gửi lại, Idempotent-Replayed: true."""
    provider = get_provider()
    result = billing.create_order(
        db,
        user,
        pack_id=body.pack_id,
        method=body.method,
        request_key=idempotency_key,
        provider=provider,
    )
    db.commit()
    order = result.order
    response.headers["Location"] = f"/api/v1/billing/orders/{order.id}"
    if result.replayed:
        response.headers["Idempotent-Replayed"] = "true"
    return billing.order_response(db, order, provider=provider)


@router.get(
    "/billing/orders/{order_id}",
    response_model=OrderResponse,
    summary="Trạng thái một đơn của chính mình",
    responses=error_responses(401, 404),
)
def get_order(order: OwnedOrder, db: DbSession) -> OrderResponse:
    """Đơn pending đã quá expires_at thì chuyển expired ngay trong request. status nhận pending, succeeded,
    failed, expired, refunded. Đơn của người khác: 404 ORDER_NOT_FOUND."""
    current = billing.refresh_order_expiry(db, order)
    db.commit()
    return billing.order_response(db, current)


@router.post(
    "/billing/orders/{order_id}/confirm",
    response_model=OrderResponse,
    summary="Nút “Tôi đã thanh toán” hoặc “Giả lập thanh toán thất bại” của thanh toán thử",
    responses=error_responses(400, 401, 404, 409, 410),
)
def confirm_order(body: OrderConfirmRequest, order: OwnedOrder, db: DbSession) -> OrderResponse:
    """Gọi complete_order (dùng chung với webhook): khoá orders, ghi dòng purchase khoá order:<ord_id>, cập
    nhật users.balance, cấp invoice_no, provider_ref SIM-.... Gọi lại cùng outcome trả kết quả cũ. Lỗi: 404
    SIMULATION_DISABLED (PAYMENT_PROVIDER không phải simulated), 409 ORDER_NOT_PENDING, 410 ORDER_EXPIRED."""
    provider = get_provider()
    try:
        current = billing.confirm_order(db, order, body.outcome, provider=provider)
    except ApiError as error:
        if error.code == "ORDER_EXPIRED":
            db.commit()  # giữ việc chuyển expired rồi mới trả lỗi
        raise
    db.commit()
    return billing.order_response(db, current, provider=provider)


@router.get(
    "/billing/orders/{order_id}/invoice",
    response_model=InvoiceResponse,
    summary="Hoá đơn của đơn thành công (nút “Tải hoá đơn”)",
    responses={**_HTML_INVOICE, **error_responses(400, 401, 404, 409)},
)
def invoice(
    order: OwnedOrder,
    db: DbSession,
    format: Annotated[  # noqa: A002 - tên tham số query theo hợp đồng
        InvoiceFormat, Query(description="json (mặc định) hoặc html (trang in được, lưu PDF)")
    ] = "json",
) -> Any:
    """Hoá đơn minh hoạ của thanh toán thử, không phải hoá đơn thuế (ghi rõ trên trang). Đơn đã hoàn tiền vẫn
    có hoá đơn, ghi thêm “Đã hoàn tiền”. Đơn chưa thành công: 409 INVOICE_NOT_AVAILABLE. format=html trả
    HTMLResponse(billing.service.invoice_html(...))."""
    data = billing.invoice(db, order)
    if format == "html":
        return HTMLResponse(billing.invoice_html(data), media_type="text/html; charset=utf-8")
    return data


@router.post(
    "/billing/webhook",
    response_model=WebhookAck,
    summary="Nhận kết quả từ cổng sandbox hoặc giao dịch ngân hàng từ SePay",
    responses=error_responses(400, 401),
    openapi_extra=_WEBHOOK_BODY,
)
async def webhook(request: Request, db: DbSession, x_signature: SignatureHeader = None) -> WebhookAck:
    """Đọc body thô (await request.body()) để kiểm chữ ký rồi đọc thành WebhookEvent. 200 kể cả sự kiện trùng;
    400 VALIDATION_ERROR khi body không đọc được; 401 WEBHOOK_SIGNATURE_INVALID khi sai chữ ký, timestamp lệch
    quá 5 phút hoặc chưa cấu hình PAYMENT_WEBHOOK_SECRET. Chỉ khi PAYMENT_PROVIDER là sandbox hoặc sepay
    (khác thì 404 NOT_FOUND). SePay (docs/adr/1029): body là SepayWebhook, xác thực bằng
    "Authorization: Apikey <PAYMENT_WEBHOOK_SECRET>", trả {"received": true, "success": true} kể cả giao dịch
    bỏ qua (tiền ra, không có mã đơn, thiếu tiền) để SePay không gửi lại. Phần CSDL chạy trong threadpool
    (billing.service.handle_webhook)."""
    if get_settings().PAYMENT_PROVIDER not in ("sandbox", "sepay"):
        raise ApiError("NOT_FOUND")
    body = await request.body()
    headers = dict(request.headers)
    await run_in_threadpool(_handle_webhook, db, headers, body)
    return WebhookAck()


def _handle_webhook(db: Session, headers: dict[str, str], body: bytes) -> None:
    billing.handle_webhook(db, provider=get_provider(), headers=headers, body=body)
    db.commit()
