"""Router admin.billing: gói credit, cài đặt giá và giao dịch (khu quản trị, trang Credit và giao dịch).

Endpoint (AdminUser): GET /admin/billing/packs, POST /admin/billing/packs, PATCH
/admin/billing/packs/{pack_id},
GET /admin/billing/settings, PUT /admin/billing/settings, GET /admin/billing/transactions,
POST /admin/billing/transactions/{order_id}/refund, GET /admin/billing/bank-transfers,
POST /admin/billing/bank-transfers/{event_id}/resolve (tiền vào SePay, docs/adr/1029).
Nghiệp vụ ở app.billing.service; thao tác đổi dữ liệu ghi admin_audit_log trong cùng transaction.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Request, status
from fastapi.responses import StreamingResponse

from app.auth.deps import AdminUser
from app.billing import service as billing
from app.core.enums import OrderMethod, OrderStatus, PaymentProviderName
from app.core.pagination import PageParams, default_page
from app.core.request_context import client_ip
from app.db.session import DbSession
from app.errors import validation_error
from app.schemas.admin import (
    AdminPack,
    AdminPacksResponse,
    BankTransferItem,
    BankTransfersResponse,
    PackCreateRequest,
    PackUpdateRequest,
    PricingSettingsResponse,
    PricingSettingsUpdate,
    RefundResponse,
    TransactionsFormat,
    TransactionsResponse,
)
from app.schemas.billing import OrderMethodValue, OrderStatusValue, PaymentProviderValue
from app.schemas.common import error_responses

router = APIRouter(tags=["admin"])

DefaultPage = Annotated[PageParams, Depends(default_page)]
PackIdPath = Annotated[str, Path(description="ID gói, ví dụ pack_6k8m2p4r")]
OrderIdPath = Annotated[str, Path(description="ID đơn, ví dụ ord_9b3d5f7h")]
EventIdPath = Annotated[str, Path(description="ID giao dịch tiền vào, ví dụ pev_4k8m2q7x")]

_CSV_RESPONSE: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "format=json: TransactionsResponse; format=csv: text/csv; charset=utf-8 có BOM, "
        "Content-Disposition: attachment; filename=giao-dich-YYYY-MM.csv",
        "content": {"text/csv": {"schema": {"type": "string"}}},
    }
}


@router.get(
    "/admin/billing/packs",
    response_model=AdminPacksResponse,
    summary="Mọi gói, kể cả gói ngừng bán",
    responses=error_responses(401, 403),
)
def list_packs(admin: AdminUser, db: DbSession) -> AdminPacksResponse:
    """billing.service.admin_packs: sắp theo sort_order, kèm orders_succeeded."""
    return AdminPacksResponse(packs=billing.admin_packs(db))


@router.post(
    "/admin/billing/packs",
    status_code=status.HTTP_201_CREATED,
    response_model=AdminPack,
    summary="Thêm gói credit",
    responses=error_responses(400, 401, 403),
)
def create_pack(body: PackCreateRequest, request: Request, admin: AdminUser, db: DbSession) -> AdminPack:
    """400 VALIDATION_ERROR: name rỗng hoặc trùng, credits ngoài 1 đến 10000, price_vnd dưới 1000. Ghi audit
    pack.create. orders_succeeded của gói mới là 0."""
    pack = billing.create_pack(db, body, admin=admin, ip=client_ip(request))
    db.commit()
    return pack


@router.patch(
    "/admin/billing/packs/{pack_id}",
    response_model=AdminPack,
    summary="Sửa gói hoặc bật tắt Đang bán",
    responses=error_responses(400, 401, 403, 404),
)
def update_pack(
    pack_id: PackIdPath, body: PackUpdateRequest, request: Request, admin: AdminUser, db: DbSession
) -> AdminPack:
    """Không có DELETE: gói chỉ ngừng bán để đơn và hoá đơn cũ vẫn đúng (đơn đã chụp giá). 404
    PACK_NOT_FOUND. Ghi audit pack.update với trước và sau."""
    pack = billing.update_pack(db, pack_id, body, admin=admin, ip=client_ip(request))
    db.commit()
    return pack


@router.get(
    "/admin/billing/settings",
    response_model=PricingSettingsResponse,
    summary="Cài đặt giá hiện hành",
    responses=error_responses(401, 403),
)
def get_settings_view(admin: AdminUser, db: DbSession) -> PricingSettingsResponse:
    """version là id dòng pricing_settings mới nhất; ánh xạ cột sang tên API theo billing.service."""
    result = billing.pricing_settings(db)
    db.commit()  # lần đầu có thể vừa thêm dòng cài đặt từ configs/billing.yaml
    return result


@router.put(
    "/admin/billing/settings",
    response_model=PricingSettingsResponse,
    summary="Lưu cài đặt giá mới",
    responses=error_responses(400, 401, 403, 409),
)
def put_settings(
    body: PricingSettingsUpdate, request: Request, admin: AdminUser, db: DbSession
) -> PricingSettingsResponse:
    """Thêm một dòng pricing_settings, không sửa dòng cũ; áp dụng cho video bắt đầu từ lúc lưu. Khoản giữ
    đang mở và đơn đang chờ giữ giá đã chụp. 409 VERSION_CONFLICT khi version đã cũ, details.current là cài
    đặt hiện tại. Ghi audit pricing.update."""
    result = billing.save_pricing_settings(db, body, admin=admin, ip=client_ip(request))
    db.commit()
    return result


@router.get(
    "/admin/billing/transactions",
    response_model=TransactionsResponse,
    summary="Danh sách đơn mua có lọc, tóm tắt và xuất CSV",
    responses={**_CSV_RESPONSE, **error_responses(400, 401, 403)},
)
def list_transactions(
    admin: AdminUser,
    db: DbSession,
    paging: DefaultPage,
    status_: Annotated[OrderStatusValue | None, Query(alias="status")] = None,
    method: Annotated[OrderMethodValue | None, Query()] = None,
    pack_id: Annotated[str | None, Query()] = None,
    from_: Annotated[
        date | None, Query(alias="from", description="Từ ngày (YYYY-MM-DD, giờ Việt Nam)")
    ] = None,
    to: Annotated[date | None, Query(description="Đến ngày (YYYY-MM-DD, giờ Việt Nam, gồm ngày này)")] = None,
    user_id: Annotated[str | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=200, description="Mã đơn, số hoá đơn, email hoặc tên")] = None,
    provider: Annotated[
        PaymentProviderValue | None,
        Query(description="Chỉ đơn của cổng này; bỏ trống khi cổng thật đang bật thì summary bỏ đơn thử"),
    ] = None,
    format: Annotated[  # noqa: A002 - tên tham số query theo hợp đồng
        TransactionsFormat, Query(description="json (mặc định) hoặc csv (xuất toàn bộ theo bộ lọc)")
    ] = "json",
) -> Any:
    """summary tính trên khoảng ngày, không theo status: success_rate = succeeded / total; revenue chỉ tính
    succeeded. Mở trang thì đơn pending quá hạn được chuyển expired trước khi đếm. format=csv trả
    StreamingResponse(billing.service.transactions_csv(...)) text/csv; charset=utf-8 có BOM, cột code,
    invoice_no, email, pack, credits, amount_vnd, method, status, created_at. from sau to: 400."""
    if from_ is not None and to is not None and from_ > to:
        raise validation_error([("from", "Ngày bắt đầu phải trước hoặc bằng ngày kết thúc")])
    filters = billing.TransactionFilters(
        status=OrderStatus(status_) if status_ is not None else None,
        method=OrderMethod(method) if method is not None else None,
        pack_id=pack_id or None,
        from_day=from_,
        to_day=to,
        user_id=user_id or None,
        q=q or None,
        provider=PaymentProviderName(provider) if provider is not None else None,
    )
    if format == "csv":
        lines = billing.transactions_csv(db, filters)
        db.commit()  # đơn pending quá hạn vừa chuyển expired
        filename = billing.transactions_csv_filename(filters)
        return StreamingResponse(
            lines,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    result = billing.transactions(db, filters, paging)
    db.commit()
    return result


@router.post(
    "/admin/billing/transactions/{order_id}/refund",
    response_model=RefundResponse,
    summary="Đánh dấu hoàn tiền một đơn và thu lại credit của gói",
    responses=error_responses(401, 403, 404, 409, 422),
)
def refund_order(order_id: OrderIdPath, request: Request, admin: AdminUser, db: DbSession) -> RefundResponse:
    """Không có body, không có ô lý do. Ghi dòng purchase_reversal khoá reversal:<ord_id> nên gọi lặp không
    trừ hai lần; đơn đã refunded thì trả trạng thái hiện tại. 404 ORDER_NOT_FOUND, 409 ORDER_NOT_REFUNDABLE
    (đơn không ở succeeded), 422 ADJUSTMENT_EXCEEDS_BALANCE (số dư nhỏ hơn số credit của gói). Ghi audit
    order.refund không kèm lý do."""
    result = billing.refund(db, order_id, admin=admin, ip=client_ip(request))
    db.commit()
    return result


@router.get(
    "/admin/billing/bank-transfers",
    response_model=BankTransfersResponse,
    summary="Tiền vào ngân hàng SePay báo về, kể cả khoản chưa cộng được credit",
    responses=error_responses(400, 401, 403),
)
def list_bank_transfers(
    admin: AdminUser,
    db: DbSession,
    paging: DefaultPage,
    unmatched: Annotated[
        bool, Query(description="true: chỉ khoản chưa cộng credit và chưa đánh dấu đã xử lý")
    ] = False,
    from_: Annotated[
        date | None, Query(alias="from", description="Từ ngày (YYYY-MM-DD, giờ Việt Nam)")
    ] = None,
    to: Annotated[date | None, Query(description="Đến ngày (YYYY-MM-DD, giờ Việt Nam, gồm ngày này)")] = None,
) -> BankTransfersResponse:
    """Mới nhất trước. summary trên khoảng ngày: tổng tiền vào, phần đã cộng credit, phần chưa khớp chưa xử lý
    (billing.service.bank_transfers). from sau to: 400 VALIDATION_ERROR."""
    if from_ is not None and to is not None and from_ > to:
        raise validation_error([("from", "Ngày bắt đầu phải trước hoặc bằng ngày kết thúc")])
    return billing.bank_transfers(db, paging, unmatched_only=unmatched, from_day=from_, to_day=to)


@router.post(
    "/admin/billing/bank-transfers/{event_id}/resolve",
    response_model=BankTransferItem,
    summary="Đánh dấu đã xử lý tay một khoản tiền vào chưa cộng credit",
    responses=error_responses(401, 403, 404),
)
def resolve_bank_transfer(
    event_id: EventIdPath, request: Request, admin: AdminUser, db: DbSession
) -> BankTransferItem:
    """Dùng sau khi đã cộng credit tay (tab Điều chỉnh credit) hoặc đã chuyển trả tiền. Gọi lặp không đổi gì;
    khoản đã cộng credit trả nguyên. 404 NOT_FOUND. Ghi audit payment.resolve."""
    result = billing.resolve_bank_transfer(db, event_id, admin=admin, ip=client_ip(request))
    db.commit()
    return result
