"""Nghiệp vụ thanh toán (Hợp đồng API, Thanh toán và Quản trị; Luồng credit mục 4, 11, 12).

Nguyên tắc:
- Hàm chạy trong transaction của người gọi (endpoint tự commit). Thứ tự khoá: users rồi orders
  (lock_user, lock_order); credit chỉ đổi qua CreditService (purchase, reverse_purchase).
- Đơn pending quá expires_at chuyển expired khi được đọc, khi tạo đơn mới, khi mở trang giao dịch và lúc API
  khởi động (expire_stale_orders, việc khởi động "expire_pending_orders"); không dùng Celery beat.
- Mỗi tài khoản tối đa một đơn pending (index một phần uq_orders_user_id_pending): đơn mới làm đơn cũ expired.
- Gói không xoá, chỉ tắt is_active; đơn chụp pack_name, credits, amount_vnd lúc tạo. Gói seed từ
  configs/billing.yaml lúc API khởi động khi bảng credit_packs còn trống (ADR 0800).
- Cài đặt giá chỉ thêm dòng pricing_settings; ánh xạ tên API sang cột: extra_version same_as_new/half_price/
  free = new_voice_policy full/half/free; rerun_edited free/full_price = rerender_free true/false;
  credit_expiry none/12_months/6_months = NULL/12/6.
- Thao tác quản trị đổi dữ liệu ghi admin_audit_log (app.admin.audit.audit) trong cùng transaction.
"""

from __future__ import annotations

import csv
import html
import io
import logging
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, and_, case, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.admin.audit import audit
from app.auth.deps import load_owned_order
from app.auth.ratelimit import ensure_not_limited, orders_user
from app.billing.providers import (
    SIMULATED_FAILURE_REASON,
    PaymentOutcome,
    PaymentProvider,
    SepayProvider,
    order_code_in_text,
    provider_by_name,
    revenue_providers,
)
from app.core.enums import AuditAction, OrderMethod, OrderStatus, PaymentEventResult, PaymentProviderName
from app.core.pagination import PageParams
from app.core.timeutil import VN_TZ, ensure_utc, iso_utc, utcnow, vn_date_range, vn_today
from app.credits import service as credits
from app.db.models import ORDER_CODE_SEQ, CreditPack, Order, PaymentEvent, PricingSettings, User
from app.db.session import get_for_update, lock_order, lock_user, unique_id
from app.errors import ApiError, validation_error
from app.ids import IdPrefix, invoice_no_for_order_code, is_valid_id, order_code
from app.lifecycle import register_startup_task
from app.schemas.admin import (
    TRANSACTIONS_CSV_COLUMNS,
    AdminPack,
    BankTransferItem,
    BankTransferOrder,
    BankTransfersResponse,
    BankTransfersSummary,
    PackCreateRequest,
    PackUpdateRequest,
    PricingSettingsResponse,
    PricingSettingsUpdate,
    RefundResponse,
    ReversalEntry,
    TransactionItem,
    TransactionsResponse,
    TransactionsSummary,
    TransactionUser,
)
from app.schemas.billing import (
    INVOICE_NOTE,
    RECEIPT_NOTE,
    InvoiceBuyer,
    InvoiceResponse,
    OrderPackRef,
    OrderResponse,
    PackPublic,
    PacksResponse,
    PricingPublic,
    SepayWebhook,
)
from app.settings import get_settings

logger = logging.getLogger(__name__)

INVOICE_REFUNDED_LABEL = "Đã hoàn tiền"
PAYMENT_METHODS: tuple[str, ...] = (
    OrderMethod.BANK_QR.value,
    OrderMethod.E_WALLET.value,
    OrderMethod.CARD.value,
)
METHOD_LABELS: dict[str, str] = {
    "bank_qr": "Quét mã QR ngân hàng",
    "e_wallet": "Ví điện tử",
    "card": "Thẻ quốc tế",
}
# Khoá tư vấn tuần tự hoá việc lưu cài đặt giá (PUT /admin/billing/settings).
PRICING_SAVE_LOCK_KEY = 72026100801


@dataclass(frozen=True, slots=True)
class OrderCreateResult:
    """Đơn vừa tạo, hoặc đơn cũ khi gửi lại cùng Idempotency-Key và cùng body (replayed True)."""

    order: Order
    replayed: bool


@dataclass(frozen=True, slots=True)
class TransactionFilters:
    """Bộ lọc của GET /admin/billing/transactions (from_day, to_day: giờ Asia/Ho_Chi_Minh, gồm hai đầu).

    q tìm không phân biệt hoa thường trên mã đơn (GD-...), số hoá đơn, email và tên người mua.
    """

    status: OrderStatus | None = None
    method: OrderMethod | None = None
    pack_id: str | None = None
    from_day: date | None = None
    to_day: date | None = None
    user_id: str | None = None
    q: str | None = None
    provider: PaymentProviderName | None = None


# ---- Gói ----
def _pack_public(pack: CreditPack) -> PackPublic:
    return PackPublic(
        id=pack.id, name=pack.name, credits=pack.credits, price_vnd=pack.price_vnd, badge=pack.badge
    )


def _admin_pack(pack: CreditPack, orders_succeeded: int) -> AdminPack:
    return AdminPack(
        id=pack.id,
        name=pack.name,
        credits=pack.credits,
        price_vnd=pack.price_vnd,
        badge=pack.badge,
        is_active=pack.is_active,
        sort_order=pack.sort_order,
        orders_succeeded=orders_succeeded,
    )


def _succeeded_count(db: Session, pack_id: str | None = None) -> dict[str, int]:
    stmt = (
        select(Order.pack_id, func.count())
        .where(Order.status == OrderStatus.SUCCEEDED.value)
        .group_by(Order.pack_id)
    )
    if pack_id is not None:
        stmt = stmt.where(Order.pack_id == pack_id)
    return {row[0]: int(row[1]) for row in db.execute(stmt).all()}


def packs_response(db: Session) -> PacksResponse:
    """GET /billing/packs: gói is_active sắp theo sort_order (rồi id), pricing {credits_per_minute,
    signup_bonus} của current_pricing, methods theo payment_methods(), simulated = PAYMENT_PROVIDER là
    simulated."""
    packs = db.scalars(
        select(CreditPack)
        .where(CreditPack.is_active.is_(True))
        .order_by(CreditPack.sort_order, CreditPack.id)
    ).all()
    pricing = credits.current_pricing(db)
    return PacksResponse(
        packs=[_pack_public(pack) for pack in packs],
        pricing=PricingPublic(
            credits_per_minute=pricing.credits_per_minute, signup_bonus=pricing.signup_bonus
        ),
        methods=list(payment_methods()),  # type: ignore[arg-type]
        simulated=get_settings().PAYMENT_PROVIDER == "simulated",
        provider=get_settings().PAYMENT_PROVIDER,
    )


def payment_methods() -> tuple[str, ...]:
    """Cách thanh toán mở cho người mua: SePay chỉ nhận chuyển khoản ngân hàng (bank_qr, docs/adr/1029); thanh
    toán thử và sandbox mở cả ba."""
    if PaymentProviderName.SEPAY.value == get_settings().PAYMENT_PROVIDER:
        return (OrderMethod.BANK_QR.value,)
    return PAYMENT_METHODS


def admin_packs(db: Session) -> list[AdminPack]:
    """GET /admin/billing/packs: mọi gói kể cả ngừng bán, sắp theo sort_order, kèm orders_succeeded (số đơn
    status succeeded của gói; đơn refunded không tính)."""
    packs = db.scalars(select(CreditPack).order_by(CreditPack.sort_order, CreditPack.id)).all()
    counts = _succeeded_count(db)
    return [_admin_pack(pack, counts.get(pack.id, 0)) for pack in packs]


def suggest_pack(db: Session, shortfall: int) -> str | None:
    """Gói đang bán nhỏ nhất (credits tăng dần, rồi sort_order) có credits >= shortfall; shortfall <= 0 hoặc
    không gói đang bán nào đủ thì None."""
    if shortfall <= 0:
        return None
    return db.scalars(
        select(CreditPack.id)
        .where(CreditPack.is_active.is_(True), CreditPack.credits >= shortfall)
        .order_by(CreditPack.credits, CreditPack.sort_order, CreditPack.id)
        .limit(1)
    ).first()


def _name_taken(db: Session, name: str, *, exclude_id: str | None = None) -> bool:
    stmt = select(CreditPack.id).where(func.lower(CreditPack.name) == name.lower())
    if exclude_id is not None:
        stmt = stmt.where(CreditPack.id != exclude_id)
    return db.scalars(stmt.limit(1)).first() is not None


_NAME_TAKEN = ("name", "Tên gói đã có")


def _pack_fields(pack: CreditPack) -> dict[str, Any]:
    return {
        "name": pack.name,
        "credits": pack.credits,
        "price_vnd": pack.price_vnd,
        "badge": pack.badge,
        "is_active": pack.is_active,
        "sort_order": pack.sort_order,
    }


def create_pack(db: Session, body: PackCreateRequest, *, admin: User, ip: str | None) -> AdminPack:
    """POST /admin/billing/packs: tên trùng (không phân biệt hoa thường) thì validation_error([("name", "Tên
    gói đã có")]); sort_order = max + 1; audit pack.create (after = gói mới, target = pack_id)."""
    if _name_taken(db, body.name):
        raise validation_error([_NAME_TAKEN])
    max_order = db.scalar(select(func.coalesce(func.max(CreditPack.sort_order), 0)))
    now = utcnow()
    pack = CreditPack(
        id=unique_id(db, CreditPack),
        name=body.name,
        credits=body.credits,
        price_vnd=body.price_vnd,
        badge=body.badge,
        is_active=body.is_active,
        sort_order=int(max_order or 0) + 1,
        created_at=now,
        updated_at=now,
    )
    try:
        with db.begin_nested():
            db.add(pack)
            db.flush()
    except IntegrityError:
        raise validation_error([_NAME_TAKEN]) from None
    audit(db, admin, AuditAction.PACK_CREATE, None, None, _pack_fields(pack), None, target=pack.id, ip=ip)
    return _admin_pack(pack, 0)


def update_pack(
    db: Session, pack_id: str, body: PackUpdateRequest, *, admin: User, ip: str | None
) -> AdminPack:
    """PATCH /admin/billing/packs/{pack_id}: chỉ đổi trường có trong body (model_fields_set). Không có gói thì
    ApiError("PACK_NOT_FOUND"); tên trùng gói khác thì 400 như create_pack. Đơn cũ giữ giá đã chụp.
    Audit pack.update với before/after là các trường bị đổi (không đổi gì thì không ghi audit)."""
    if not is_valid_id(pack_id, IdPrefix.PACK):
        raise ApiError("PACK_NOT_FOUND")
    pack = get_for_update(db, CreditPack, pack_id)
    if pack is None:
        raise ApiError("PACK_NOT_FOUND")
    if (
        "name" in body.model_fields_set
        and body.name is not None
        and _name_taken(db, body.name, exclude_id=pack.id)
    ):
        raise validation_error([_NAME_TAKEN])
    before: dict[str, Any] = {}
    after: dict[str, Any] = {}
    for field in ("name", "credits", "price_vnd", "badge", "is_active", "sort_order"):
        if field not in body.model_fields_set:
            continue
        value = getattr(body, field)
        if field == "sort_order" and value is None:
            continue
        if getattr(pack, field) != value:
            before[field] = getattr(pack, field)
            after[field] = value
            setattr(pack, field, value)
    if after:
        pack.updated_at = utcnow()
        try:
            with db.begin_nested():
                db.flush()
        except IntegrityError:
            raise validation_error([_NAME_TAKEN]) from None
        audit(db, admin, AuditAction.PACK_UPDATE, None, before, after, None, target=pack.id, ip=ip)
    return _admin_pack(pack, _succeeded_count(db, pack.id).get(pack.id, 0))


def pack_by_id(db: Session, pack_id: str) -> CreditPack:
    """Gói theo id; sai dạng hoặc không có thì ApiError("PACK_NOT_FOUND")."""
    if not is_valid_id(pack_id, IdPrefix.PACK):
        raise ApiError("PACK_NOT_FOUND")
    pack = db.get(CreditPack, pack_id)
    if pack is None:
        raise ApiError("PACK_NOT_FOUND")
    return pack


# ---- Seed gói và cài đặt giá (configs/billing.yaml) ----
def _seed_pack_rows() -> list[dict[str, Any]]:
    data = credits.read_billing_config() or {}
    raw = data.get("packs") or []
    rows: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        logger.warning("configs/billing.yaml: packs phải là danh sách")
        return rows
    for index, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            continue
        try:
            row = {
                "id": str(item["id"]),
                "name": str(item["name"]).strip(),
                "credits": int(item["credits"]),
                "price_vnd": int(item["price_vnd"]),
                "badge": (str(item["badge"]).strip() or None) if item.get("badge") else None,
                "is_active": bool(item.get("is_active", True)),
                "sort_order": int(item.get("sort_order", index)),
            }
        except (KeyError, TypeError, ValueError):
            logger.warning("configs/billing.yaml: bỏ qua gói thứ %s không hợp lệ", index)
            continue
        if (
            not is_valid_id(row["id"], IdPrefix.PACK)
            or not 1 <= row["credits"] <= 10000
            or row["price_vnd"] < 1000
        ):
            logger.warning("configs/billing.yaml: bỏ qua gói %s ngoài khoảng cho phép", row["id"])
            continue
        rows.append(row)
    return rows


def seed_packs(db: Session, *, only_if_empty: bool = True) -> int:
    """Thêm gói từ configs/billing.yaml; only_if_empty thì chỉ khi bảng credit_packs còn trống. Gói đã có
    (trùng id hoặc tên) không bị sửa. Trả số gói đã thêm."""
    if only_if_empty and db.scalar(select(func.count()).select_from(CreditPack)):
        return 0
    added = 0
    now = utcnow()
    for row in _seed_pack_rows():
        if db.get(CreditPack, row["id"]) is not None or _name_taken(db, row["name"]):
            continue
        db.add(CreditPack(**row, created_at=now, updated_at=now))
        db.flush()
        added += 1
    return added


def ensure_pricing_settings(db: Session) -> bool:
    """pricing_settings chưa có dòng nào thì thêm một dòng từ configs/billing.yaml (hoặc mặc định). Trả True
    khi đã thêm."""
    if not credits.pricing_table_exists(db) or credits.latest_pricing_row(db) is not None:
        return False
    snapshot = credits.file_or_default_pricing()
    db.add(
        PricingSettings(
            credits_per_minute=snapshot.credits_per_minute,
            signup_bonus=snapshot.signup_bonus,
            low_balance_threshold=snapshot.low_balance_threshold,
            order_expiry_minutes=snapshot.order_expiry_minutes,
            new_voice_policy=snapshot.new_voice_policy,
            rerender_free=snapshot.rerender_free,
            credit_expiry=snapshot.credit_expiry,
            auto_refund_failed=snapshot.auto_refund_failed,
            auto_refund_cancelled=snapshot.auto_refund_cancelled,
            created_by=None,
        )
    )
    db.flush()
    return True


def seed_billing(db: Session) -> None:
    """Việc khởi động: seed gói khi bảng trống và bảo đảm có cài đặt giá."""
    seed_packs(db, only_if_empty=True)
    ensure_pricing_settings(db)


# ---- Đơn mua ----
def _is_stale(order: Order, now: datetime) -> bool:
    return order.status == OrderStatus.PENDING.value and ensure_utc(order.expires_at) <= now


def expire_stale_orders(db: Session, *, user_id: str | None = None, now: datetime | None = None) -> int:
    """Chuyển expired mọi đơn pending có expires_at <= now (mặc định utcnow()), chỉ của user_id nếu truyền.
    Trả số đơn đã đổi. Không ghi sổ."""
    now = now or utcnow()
    stmt = (
        update(Order)
        .where(Order.status == OrderStatus.PENDING.value, Order.expires_at <= now)
        .values(status=OrderStatus.EXPIRED.value)
        .execution_options(synchronize_session="fetch")
    )
    if user_id is not None:
        stmt = stmt.where(Order.user_id == user_id)
    result = db.execute(stmt)
    return int(getattr(result, "rowcount", 0) or 0)


def expire_pending_orders_on_startup(db: Session) -> int:
    """Việc khởi động của API: chuyển expired mọi đơn pending đã quá hạn."""
    return expire_stale_orders(db)


def create_order(
    db: Session,
    user: User,
    *,
    pack_id: str,
    method: OrderMethod | str,
    request_key: str | None,
    provider: PaymentProvider,
) -> OrderCreateResult:
    """POST /billing/orders.

    Khoá users trước (mọi lần tạo đơn của một tài khoản chạy lần lượt), rồi:
    1. request_key khác None và đã có đơn (user_id, request_key): cùng pack_id và method thì trả đơn đó với
       replayed True (endpoint thêm header Idempotent-Replayed: true); khác thì
       ApiError("IDEMPOTENCY_KEY_MISMATCH"). Gửi lại cùng khoá không tính vào giới hạn tần suất.
    2. Gói không có: ApiError("PACK_NOT_FOUND"); is_active false: ApiError("PACK_INACTIVE").
    3. Giới hạn 10 đơn mỗi giờ mỗi tài khoản (ratelimit.orders_user): 429 RATE_LIMITED.
    4. expire_stale_orders(user_id) rồi đơn pending còn lại của tài khoản chuyển expired.
    5. Tạo orders (id ord_, code GD-<order_code_seq>, pack_name/credits/amount_vnd chụp từ gói,
       provider = provider.name, status pending, expires_at = now + order_expiry_minutes, request_key).
    """
    method_value = method.value if isinstance(method, OrderMethod) else str(method)
    locked = lock_user(db, user.id)
    if locked is None:
        raise ApiError("UNAUTHORIZED")
    if request_key is not None:
        existing = db.scalars(
            select(Order).where(Order.user_id == user.id, Order.request_key == request_key)
        ).first()
        if existing is not None:
            if existing.pack_id != pack_id or existing.method != method_value:
                raise ApiError("IDEMPOTENCY_KEY_MISMATCH")
            refresh_order_expiry(db, existing)
            return OrderCreateResult(order=existing, replayed=True)
    pack = pack_by_id(db, pack_id)
    if not pack.is_active:
        raise ApiError("PACK_INACTIVE")
    ensure_not_limited(orders_user(), user.id)
    now = utcnow()
    expire_stale_orders(db, user_id=user.id, now=now)
    db.execute(
        update(Order)
        .where(Order.user_id == user.id, Order.status == OrderStatus.PENDING.value)
        .values(status=OrderStatus.EXPIRED.value)
        .execution_options(synchronize_session="fetch")
    )
    pricing = credits.current_pricing(db)
    number = int(db.scalar(select(ORDER_CODE_SEQ.next_value())))
    order = Order(
        id=unique_id(db, Order),
        code=order_code(number),
        user_id=user.id,
        pack_id=pack.id,
        pack_name=pack.name,
        credits=pack.credits,
        amount_vnd=pack.price_vnd,
        method=method_value,
        provider=str(provider.name),
        status=OrderStatus.PENDING.value,
        request_key=request_key,
        expires_at=now + timedelta(minutes=pricing.order_expiry_minutes),
        created_at=now,
    )
    db.add(order)
    db.flush()
    return OrderCreateResult(order=order, replayed=False)


def refresh_order_expiry(db: Session, order: Order) -> Order:
    """Đơn pending đã quá expires_at thì khoá và chuyển expired ngay (trong transaction của người gọi)."""
    now = utcnow()
    if not _is_stale(order, now):
        return order
    locked = lock_order(db, order.id)
    if locked is not None and _is_stale(locked, now):
        locked.status = OrderStatus.EXPIRED.value
        db.flush()
    return locked or order


def get_order(db: Session, user: User, order_id: str, *, for_update: bool = False) -> Order:
    """Đơn của chính user (không có hoặc của người khác: ApiError("ORDER_NOT_FOUND")); đơn pending quá hạn thì
    chuyển expired ngay trong request trước khi trả."""
    order = load_owned_order(db, user, order_id, for_update=for_update)
    return refresh_order_expiry(db, order)


def order_response(db: Session, order: Order, *, provider: PaymentProvider | None = None) -> OrderResponse:
    """Dựng OrderResponse: next_action do cổng của đơn (orders.provider) dựng khi pending, ngược lại null;
    ledger_entry_id, balance_after lấy từ dòng purchase (khoá order:<ord_id>) khi có; invoice_no của đơn.

    provider truyền vào chỉ dùng khi trùng tên với orders.provider (đơn tạo bằng cổng nào thì dựng bước
    thanh toán bằng cổng đó)."""
    next_action = None
    if order.status == OrderStatus.PENDING.value:
        source = provider if provider is not None and provider.name == order.provider else None
        next_action = (source or provider_by_name(order.provider)).create_payment(order)
    entry = credits.entry_by_key(db, credits.order_key(order.id))
    return OrderResponse(
        id=order.id,
        code=order.code,
        status=order.status,  # type: ignore[arg-type]
        pack=OrderPackRef(id=order.pack_id, name=order.pack_name),
        credits=order.credits,
        amount_vnd=order.amount_vnd,
        method=order.method,  # type: ignore[arg-type]
        provider=order.provider,  # type: ignore[arg-type]
        next_action=next_action,
        created_at=order.created_at,
        expires_at=order.expires_at,
        paid_at=order.paid_at,
        ledger_entry_id=entry.id if entry is not None else None,
        balance_after=entry.balance_after if entry is not None else None,
        invoice_no=order.invoice_no,
    )


def confirm_order(db: Session, order: Order, outcome: PaymentOutcome, *, provider: PaymentProvider) -> Order:
    """POST /billing/orders/{order_id}/confirm (chỉ thanh toán thử).

    provider không phải simulated (hoặc đơn không tạo bằng thanh toán thử): ApiError("SIMULATION_DISABLED").
    Khoá users rồi orders. Đơn đã có đúng kết quả outcome thì trả nguyên (không cộng thêm); đơn ở trạng thái
    khác pending: ApiError("ORDER_NOT_PENDING"); pending quá hạn: chuyển expired rồi ApiError("ORDER_EXPIRED")
    (endpoint commit phần chuyển expired trước khi trả lỗi). Còn lại gọi complete_order với kết quả
    provider.confirm(...)."""
    if (
        provider.name != PaymentProviderName.SIMULATED
        or order.provider != PaymentProviderName.SIMULATED.value
    ):
        raise ApiError("SIMULATION_DISABLED")
    lock_user(db, order.user_id)
    current = lock_order(db, order.id)
    if current is None:
        raise ApiError("ORDER_NOT_FOUND")
    if current.status == outcome:
        return current
    if current.status != OrderStatus.PENDING.value:
        raise ApiError("ORDER_NOT_PENDING", details={"status": current.status})
    if _is_stale(current, utcnow()):
        current.status = OrderStatus.EXPIRED.value
        db.flush()
        raise ApiError("ORDER_EXPIRED")
    result = provider.confirm(current, outcome)
    return complete_order(
        db,
        current.id,
        result.outcome,
        provider_ref=result.provider_ref,
        failure_reason=result.failure_reason,
    )


def complete_order(
    db: Session,
    order_id: str,
    outcome: PaymentOutcome,
    *,
    provider_ref: str | None,
    failure_reason: str | None = None,
    accept_expired: bool = False,
) -> Order:
    """Áp kết quả thanh toán, dùng chung cho confirm và webhook.

    Khoá users của chủ đơn rồi orders (lock_order). Không có đơn: ApiError("ORDER_NOT_FOUND"). Chỉ xử lý đơn
    pending chưa quá hạn; đơn đã có kết quả thì trả nguyên (webhook gửi trùng); pending quá hạn thì chuyển
    expired và trả (không cộng credit). succeeded: credits.service.purchase (khoá order:<ord_id>), status
    succeeded, paid_at = utcnow(), invoice_no = HĐ-<số của mã đơn>, provider_ref. failed: status failed,
    failure_reason, provider_ref.

    accept_expired (chỉ SePay, docs/adr/1029): tiền đã thật sự về tài khoản thì đơn quá hạn hoặc đã expired
    vẫn được cộng credit (người dùng chuyển khoản chậm sau 15 phút, hoặc đã tạo đơn khác rồi mới trả đơn cũ).
    """
    if outcome not in ("succeeded", "failed"):
        raise ValueError(f"outcome lạ: {outcome!r}")
    if not is_valid_id(order_id, IdPrefix.ORDER):
        raise ApiError("ORDER_NOT_FOUND")
    owner_id = db.scalar(select(Order.user_id).where(Order.id == order_id))
    if owner_id is None:
        raise ApiError("ORDER_NOT_FOUND")
    lock_user(db, owner_id)
    order = lock_order(db, order_id)
    if order is None:
        raise ApiError("ORDER_NOT_FOUND")
    late_payment = accept_expired and outcome == "succeeded" and order.status == OrderStatus.EXPIRED.value
    if order.status != OrderStatus.PENDING.value and not late_payment:
        return order
    now = utcnow()
    if not accept_expired and _is_stale(order, now):
        order.status = OrderStatus.EXPIRED.value
        db.flush()
        return order
    if outcome == "succeeded":
        credits.purchase(db, order)
        order.status = OrderStatus.SUCCEEDED.value
        order.paid_at = now
        order.invoice_no = invoice_no_for_order_code(order.code)
        order.provider_ref = provider_ref
        order.failure_reason = None
    else:
        order.status = OrderStatus.FAILED.value
        order.provider_ref = provider_ref
        order.failure_reason = failure_reason or SIMULATED_FAILURE_REASON
    db.flush()
    return order


def handle_webhook(db: Session, *, provider: PaymentProvider, headers: dict[str, str], body: bytes) -> None:
    """POST /billing/webhook (chỉ khi PAYMENT_PROVIDER là sandbox; endpoint trả 404 NOT_FOUND khi khác).

    event = provider.verify_webhook(headers, body) (401 WEBHOOK_SIGNATURE_INVALID, 400 VALIDATION_ERROR), rồi
    complete_order(event.order_id, succeeded|failed, provider_ref=event.provider_ref). Chống trùng dựa vào
    trạng thái đơn và khoá sổ order:<ord_id> (chưa có bảng payment_events, ADR 0802): sự kiện trùng hay đến
    sau khi đơn đã có kết quả đều bỏ qua mà vẫn 200. Đơn không có hoặc không phải đơn sandbox: ghi log, vẫn
    coi là đã nhận.
    """
    if isinstance(provider, SepayProvider):
        handle_sepay_transfer(db, provider, provider.verify_webhook(headers, body))
        return
    event = provider.verify_webhook(headers, body)
    outcome: PaymentOutcome = "succeeded" if event.type == "payment.succeeded" else "failed"
    provider_of_order = db.scalar(select(Order.provider).where(Order.id == event.order_id))
    if provider_of_order is None:
        logger.warning("Webhook %s: không có đơn %s", event.event_id, event.order_id)
        return
    if provider_of_order != str(provider.name):
        logger.warning(
            "Webhook %s: đơn %s không thuộc cổng %s", event.event_id, event.order_id, provider.name
        )
        return
    complete_order(
        db,
        event.order_id,
        outcome,
        provider_ref=event.provider_ref,
        failure_reason=None if outcome == "succeeded" else "Cổng thanh toán báo thất bại",
    )


def _sepay_time(value: str | None) -> datetime | None:
    """transactionDate của SePay ("2026-12-05 11:08:33", giờ Việt Nam) -> datetime có múi giờ; sai dạng thì
    None."""
    if not value:
        return None
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d %H:%M:%S").replace(tzinfo=VN_TZ)
    except ValueError:
        return None


def _match_sepay_transfer(
    db: Session, provider: SepayProvider, transfer: SepayWebhook
) -> tuple[PaymentEventResult, Order | None]:
    """Kết quả dự kiến của một giao dịch tiền vào, chưa ghi gì: (kết quả, đơn khớp nếu có)."""
    ref = f"SEPAY-{transfer.id}"
    expected = (provider.account_number or "").strip()
    received = {(transfer.accountNumber or "").strip(), (transfer.subAccount or "").strip()}
    if expected and expected not in received:
        logger.warning(
            "SePay %s: tài khoản %s không phải tài khoản nhận đã cấu hình", ref, transfer.accountNumber
        )
        return PaymentEventResult.WRONG_ACCOUNT, None
    code = order_code_in_text(transfer.code, transfer.content, transfer.description)
    if code is None:
        logger.warning(
            "SePay %s: tiền vào %s không có mã đơn trong nội dung %r",
            ref,
            transfer.transferAmount,
            transfer.content,
        )
        return PaymentEventResult.NO_CODE, None
    order = db.scalars(select(Order).where(Order.code == code)).first()
    if order is None or order.provider != PaymentProviderName.SEPAY.value:
        logger.warning("SePay %s: mã %s không khớp đơn SePay nào", ref, code)
        return PaymentEventResult.UNKNOWN_ORDER, None
    if transfer.transferAmount < order.amount_vnd:
        logger.warning(
            "SePay %s: đơn %s cần %s, chỉ nhận %s; không cộng credit, cần xử lý tay",
            ref,
            order.code,
            order.amount_vnd,
            transfer.transferAmount,
        )
        return PaymentEventResult.UNDERPAID, order
    if order.status not in (OrderStatus.PENDING.value, OrderStatus.EXPIRED.value):
        logger.warning(
            "SePay %s: đơn %s đã ở trạng thái %s, không cộng lần nữa", ref, order.code, order.status
        )
        return PaymentEventResult.ALREADY_PAID, order
    if transfer.transferAmount > order.amount_vnd:
        logger.warning(
            "SePay %s: đơn %s chuyển thừa %s", ref, order.code, transfer.transferAmount - order.amount_vnd
        )
    return PaymentEventResult.CREDITED, order


def handle_sepay_transfer(
    db: Session, provider: SepayProvider, transfer: SepayWebhook
) -> PaymentEvent | None:
    """Một giao dịch ngân hàng SePay báo về (docs/adr/1029). Trả dòng payment_events vừa ghi; None khi bỏ
    qua (tiền ra) hoặc SePay gửi lại giao dịch đã ghi (cùng id).

    Chỉ ghi tiền vào (transferType "in"). Kết quả (PaymentEventResult):
    - wrong_account: tiền vào tài khoản khác SEPAY_ACCOUNT_NUMBER (so cả subAccount);
    - no_code: không có mã GD (tìm trong code SePay, rồi content, rồi description);
    - unknown_order: mã không phải đơn SePay;
    - underpaid: ít hơn giá đơn;
    - already_paid: đơn đã có kết quả (chuyển hai lần);
    - credited: cộng credit qua complete_order(succeeded, accept_expired=True), provider_ref "SEPAY-<id>".
    Mọi giao dịch tiền vào đều có một dòng để quản trị đối soát; dòng khác credited là tiền đã về mà chưa cộng
    credit. Webhook vẫn trả 200 {"success": true} để SePay không gửi lại.
    """
    if transfer.transferType != "in":
        return None
    result, order = _match_sepay_transfer(db, provider, transfer)
    event_id = unique_id(db, PaymentEvent)
    inserted = db.scalar(
        pg_insert(PaymentEvent)
        .values(
            id=event_id,
            provider=PaymentProviderName.SEPAY.value,
            event_id=str(transfer.id),
            order_id=order.id if order is not None else None,
            amount_vnd=transfer.transferAmount,
            content=transfer.content,
            reference_code=transfer.referenceCode,
            account_number=transfer.accountNumber,
            transferred_at=_sepay_time(transfer.transactionDate),
            result=result.value,
            payload=transfer.model_dump(mode="json"),
        )
        .on_conflict_do_nothing(index_elements=["provider", "event_id"])
        .returning(PaymentEvent.id)
    )
    if inserted is None:
        logger.info("SePay SEPAY-%s: giao dịch đã ghi từ trước, bỏ qua", transfer.id)
        return None
    event = db.get(PaymentEvent, inserted)
    assert event is not None
    if result == PaymentEventResult.CREDITED and order is not None:
        ref = f"SEPAY-{transfer.id}"
        done = complete_order(db, order.id, "succeeded", provider_ref=ref, accept_expired=True)
        if done.status != OrderStatus.SUCCEEDED.value or done.provider_ref != ref:
            # Giao dịch khác của cùng đơn vừa cộng trước (hai lần chuyển đến cùng lúc).
            event.result = PaymentEventResult.ALREADY_PAID.value
    db.flush()
    return event


# ---- Hoá đơn ----
def invoice(db: Session, order: Order) -> InvoiceResponse:
    """Hoá đơn của đơn succeeded hoặc refunded (refunded_at khác null); trạng thái khác thì
    ApiError("INVOICE_NOT_AVAILABLE"). buyer {name: display_name, email} đọc lúc xuất, note = INVOICE_NOTE
    (RECEIPT_NOTE với đơn SePay),
    simulated = order.provider là simulated."""
    if order.status not in (OrderStatus.SUCCEEDED.value, OrderStatus.REFUNDED.value) or order.paid_at is None:
        raise ApiError("INVOICE_NOT_AVAILABLE")
    buyer = db.get(User, order.user_id)
    if buyer is None:
        raise ApiError("ORDER_NOT_FOUND")
    return InvoiceResponse(
        invoice_no=order.invoice_no or invoice_no_for_order_code(order.code),
        order_id=order.id,
        code=order.code,
        buyer=InvoiceBuyer(name=buyer.display_name, email=buyer.email),
        pack_name=order.pack_name,
        credits=order.credits,
        amount_vnd=order.amount_vnd,
        method=order.method,  # type: ignore[arg-type]
        paid_at=order.paid_at,
        simulated=order.provider == PaymentProviderName.SIMULATED.value,
        note=RECEIPT_NOTE if order.provider == PaymentProviderName.SEPAY.value else INVOICE_NOTE,
        refunded_at=order.refunded_at,
    )


def format_vnd(amount: int) -> str:
    """279000 -> "279.000đ"."""
    return f"{amount:,}".replace(",", ".") + "đ"


def _vn_time(value: datetime) -> str:
    return ensure_utc(value).astimezone(VN_TZ).strftime("%H:%M ngày %d/%m/%Y")


def invoice_html(data: InvoiceResponse) -> str:
    """Trang HTML in được (trình duyệt lưu PDF), tiếng Việt, số tiền dạng 99.000đ, thời điểm giờ Việt Nam;
    ghi rõ INVOICE_NOTE và thêm INVOICE_REFUNDED_LABEL khi refunded_at khác null. Escape mọi chuỗi."""
    esc = html.escape
    rows = [
        ("Số hoá đơn", data.invoice_no),
        ("Mã giao dịch", data.code),
        ("Người mua", data.buyer.name),
        ("Email", data.buyer.email),
        ("Gói", data.pack_name),
        ("Số credit", f"{data.credits:,}".replace(",", ".") + " credit"),
        ("Phương thức", METHOD_LABELS.get(data.method, data.method)),
        ("Thanh toán lúc", _vn_time(data.paid_at)),
        ("Số tiền", format_vnd(data.amount_vnd)),
    ]
    if data.refunded_at is not None:
        rows.append(("Hoàn tiền lúc", _vn_time(data.refunded_at)))
    body_rows = "\n".join(
        f"      <tr><th>{esc(label)}</th><td>{esc(value)}</td></tr>" for label, value in rows
    )
    refunded = (
        f'    <p class="refunded">{esc(INVOICE_REFUNDED_LABEL)}</p>\n' if data.refunded_at is not None else ""
    )
    simulated = "    <p>Thanh toán thử: không có tiền thật nào được chuyển.</p>\n" if data.simulated else ""
    return f"""<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Hoá đơn {esc(data.invoice_no)}</title>
  <style>
    body {{ font-family: "Be Vietnam Pro", Arial, sans-serif; color: #1B1F27; background: #fff; margin: 0; }}
    main {{ max-width: 640px; margin: 32px auto; padding: 0 16px; }}
    h1 {{ font-size: 22px; margin: 0 0 4px; color: #2348C9; }}
    table {{ width: 100%; border-collapse: collapse; margin: 16px 0; }}
    th, td {{ text-align: left; padding: 8px 4px; border-bottom: 1px solid #E3E6EC; font-size: 14px; }}
    th {{ width: 40%; color: #4A5160; font-weight: 500; }}
    .note {{ font-size: 13px; color: #4A5160; }}
    .refunded {{ display: inline-block; padding: 4px 10px; border-radius: 6px; background: #EDEFF2;
      color: #4A5160; font-weight: 600; }}
    @media print {{ main {{ margin: 0; }} }}
  </style>
</head>
<body>
  <main>
    <h1>Hoá đơn {esc(data.invoice_no)}</h1>
    <p class="note">{esc(data.note)}</p>
{refunded}    <table>
{body_rows}
    </table>
{simulated}    <p class="note">{esc(data.note)}.</p>
  </main>
</body>
</html>
"""


# ---- Giao dịch (quản trị) ----
def _filter_conditions(filters: TransactionFilters, *, with_status: bool) -> list[ColumnElement[bool]]:
    try:
        start, end = vn_date_range(filters.from_day, filters.to_day)
    except ValueError:
        raise validation_error([("from", "Ngày bắt đầu phải trước hoặc bằng ngày kết thúc")]) from None
    conditions: list[ColumnElement[bool]] = []
    if start is not None:
        conditions.append(Order.created_at >= start)
    if end is not None:
        conditions.append(Order.created_at < end)
    if filters.method is not None:
        conditions.append(Order.method == str(filters.method))
    if filters.pack_id:
        conditions.append(Order.pack_id == filters.pack_id)
    if filters.user_id:
        conditions.append(Order.user_id == filters.user_id)
    if filters.provider is not None:
        conditions.append(Order.provider == str(filters.provider))
    if filters.q and filters.q.strip():
        needle = filters.q.strip().lower()
        escaped = needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        conditions.append(
            or_(
                func.lower(Order.code).like(pattern, escape="\\"),
                func.lower(func.coalesce(Order.invoice_no, "")).like(pattern, escape="\\"),
                func.lower(User.email).like(pattern, escape="\\"),
                func.lower(User.display_name).like(pattern, escape="\\"),
            )
        )
    if with_status and filters.status is not None:
        conditions.append(Order.status == str(filters.status))
    return conditions


def transactions(db: Session, filters: TransactionFilters, paging: PageParams) -> TransactionsResponse:
    """GET /admin/billing/transactions (format=json).

    Gọi expire_stale_orders trước khi đếm. summary tính trên khoảng ngày và mọi bộ lọc trừ status
    (success_rate = succeeded / total làm tròn 2 chữ số, 0 khi total 0; revenue_vnd chỉ đơn succeeded); cổng
    thật đang bật và không lọc provider thì summary bỏ đơn thanh toán thử (revenue_providers).
    items theo mọi bộ lọc, mới nhất trước (created_at DESC, id DESC); total là số đơn khớp mọi bộ lọc.
    from_day sau to_day: 400 VALIDATION_ERROR.
    """
    summary_conditions = _filter_conditions(filters, with_status=False)
    counted = revenue_providers()
    if filters.provider is None and counted is not None:
        summary_conditions.append(Order.provider.in_(counted))
    item_conditions = _filter_conditions(filters, with_status=True)
    expire_stale_orders(db)
    succeeded = OrderStatus.SUCCEEDED.value
    summary_row = db.execute(
        select(
            func.count(),
            *[func.count().filter(Order.status == status.value) for status in OrderStatus],
            func.coalesce(func.sum(case((Order.status == succeeded, Order.amount_vnd), else_=0)), 0),
        )
        .select_from(Order)
        .join(User, User.id == Order.user_id)
        .where(*summary_conditions)
    ).one()
    total_all = int(summary_row[0])
    by_status = {status.value: int(summary_row[index]) for index, status in enumerate(OrderStatus, start=1)}
    revenue = int(summary_row[len(OrderStatus) + 1])
    summary = TransactionsSummary(
        total=total_all,
        succeeded=by_status["succeeded"],
        pending=by_status["pending"],
        failed=by_status["failed"],
        expired=by_status["expired"],
        refunded=by_status["refunded"],
        revenue_vnd=revenue,
        success_rate=round(by_status["succeeded"] / total_all, 2) if total_all else 0.0,
    )
    base = select(Order, User).join(User, User.id == Order.user_id).where(*item_conditions)
    total = int(db.scalar(select(func.count()).select_from(base.subquery())) or 0)
    rows = db.execute(
        base.order_by(Order.created_at.desc(), Order.id.desc()).limit(paging.limit).offset(paging.offset)
    ).all()
    items = [
        TransactionItem(
            id=order.id,
            code=order.code,
            invoice_no=order.invoice_no,
            user=TransactionUser(id=buyer.id, display_name=buyer.display_name),
            pack_name=order.pack_name,
            amount_vnd=order.amount_vnd,
            method=order.method,  # type: ignore[arg-type]
            status=order.status,  # type: ignore[arg-type]
            created_at=order.created_at,
            provider=order.provider,  # type: ignore[arg-type]
            provider_ref=order.provider_ref,
            paid_at=order.paid_at,
        )
        for order, buyer in rows
    ]
    return TransactionsResponse(
        summary=summary, items=items, page=paging.page, page_size=paging.page_size, total=total
    )


# ---- Tiền vào ngân hàng (SePay, quản trị) ----
def _unmatched() -> ColumnElement[bool]:
    return and_(PaymentEvent.result != PaymentEventResult.CREDITED.value, PaymentEvent.resolved_at.is_(None))


def bank_transfers(
    db: Session,
    paging: PageParams,
    *,
    unmatched_only: bool = False,
    from_day: date | None = None,
    to_day: date | None = None,
) -> BankTransfersResponse:
    """GET /admin/billing/bank-transfers: giao dịch tiền vào SePay báo về (payment_events), mới nhất trước.

    Ngày tính theo created_at (lúc ViDub nhận webhook), giờ Việt Nam, gồm hai đầu. summary trên khoảng ngày:
    count, received_vnd (mọi khoản), credited_* (đã cộng credit), unmatched_* (chưa cộng và chưa đánh dấu đã
    xử lý). unmatched_only lọc danh sách (không đổi summary). from_day sau to_day: 400 VALIDATION_ERROR.
    """
    try:
        start, end = vn_date_range(from_day, to_day)
    except ValueError:
        raise validation_error([("from", "Ngày bắt đầu phải trước hoặc bằng ngày kết thúc")]) from None
    conditions: list[ColumnElement[bool]] = []
    if start is not None:
        conditions.append(PaymentEvent.created_at >= start)
    if end is not None:
        conditions.append(PaymentEvent.created_at < end)
    credited = PaymentEvent.result == PaymentEventResult.CREDITED.value
    unmatched = _unmatched()
    row = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(PaymentEvent.amount_vnd), 0),
            func.count().filter(credited),
            func.coalesce(func.sum(PaymentEvent.amount_vnd).filter(credited), 0),
            func.count().filter(unmatched),
            func.coalesce(func.sum(PaymentEvent.amount_vnd).filter(unmatched), 0),
        ).where(*conditions)
    ).one()
    summary = BankTransfersSummary(
        count=int(row[0]),
        received_vnd=int(row[1]),
        credited_count=int(row[2]),
        credited_vnd=int(row[3]),
        unmatched_count=int(row[4]),
        unmatched_vnd=int(row[5]),
    )
    if unmatched_only:
        conditions.append(unmatched)
    total = int(db.scalar(select(func.count()).select_from(PaymentEvent).where(*conditions)) or 0)
    events = db.scalars(
        select(PaymentEvent)
        .where(*conditions)
        .order_by(PaymentEvent.created_at.desc(), PaymentEvent.id.desc())
        .limit(paging.limit)
        .offset(paging.offset)
    ).all()
    order_ids = {e.order_id for e in events if e.order_id}
    orders = (
        {
            order.id: (order, buyer)
            for order, buyer in db.execute(
                select(Order, User).join(User, User.id == Order.user_id).where(Order.id.in_(order_ids))
            ).all()
        }
        if order_ids
        else {}
    )
    resolver_ids = {e.resolved_by for e in events if e.resolved_by}
    resolvers = (
        {
            str(row[0]): str(row[1])
            for row in db.execute(select(User.id, User.display_name).where(User.id.in_(resolver_ids)))
        }
        if resolver_ids
        else {}
    )
    return BankTransfersResponse(
        summary=summary,
        items=[_bank_transfer_item(e, orders.get(e.order_id or ""), resolvers) for e in events],
        page=paging.page,
        page_size=paging.page_size,
        total=total,
    )


def _bank_transfer_item(
    event: PaymentEvent, order_row: tuple[Order, User] | None, resolvers: dict[str, str]
) -> BankTransferItem:
    order = None
    if order_row is not None:
        found, buyer = order_row
        order = BankTransferOrder(
            id=found.id,
            code=found.code,
            status=found.status,  # type: ignore[arg-type]
            user=TransactionUser(id=buyer.id, display_name=buyer.display_name),
        )
    return BankTransferItem(
        id=event.id,
        event_id=event.event_id,
        amount_vnd=event.amount_vnd,
        content=event.content,
        reference_code=event.reference_code,
        transferred_at=event.transferred_at,
        created_at=event.created_at,
        result=event.result,  # type: ignore[arg-type]
        order=order,
        resolved_at=event.resolved_at,
        resolved_by=resolvers.get(event.resolved_by or "") if event.resolved_by else None,
    )


def resolve_bank_transfer(db: Session, event_id: str, *, admin: User, ip: str | None) -> BankTransferItem:
    """POST /admin/billing/bank-transfers/{id}/resolve: đánh dấu đã xử lý tay một khoản tiền vào chưa cộng
    credit (đã cộng tay, đã hoàn tiền...). Khoản đã cộng credit hay đã đánh dấu: trả nguyên, không đổi. Không
    có: ApiError("NOT_FOUND"). Ghi audit payment.resolve."""
    if not is_valid_id(event_id, IdPrefix.PAYMENT_EVENT):
        raise ApiError("NOT_FOUND")
    event = db.scalars(select(PaymentEvent).where(PaymentEvent.id == event_id).with_for_update()).first()
    if event is None:
        raise ApiError("NOT_FOUND")
    if event.result != PaymentEventResult.CREDITED.value and event.resolved_at is None:
        event.resolved_at = utcnow()
        event.resolved_by = admin.id
        target_user = (
            db.scalar(select(Order.user_id).where(Order.id == event.order_id)) if event.order_id else None
        )
        audit(
            db,
            admin,
            AuditAction.PAYMENT_RESOLVE,
            target_user,
            {"resolved_at": None},
            {"resolved_at": event.resolved_at, "result": event.result, "amount_vnd": event.amount_vnd},
            None,
            target=event.id,
            ip=ip,
        )
        db.flush()
    order_row = None
    if event.order_id:
        order_row = db.execute(
            select(Order, User).join(User, User.id == Order.user_id).where(Order.id == event.order_id)
        ).first()
    resolvers = {admin.id: admin.display_name} if event.resolved_by == admin.id else {}
    if event.resolved_by and event.resolved_by not in resolvers:
        name = db.scalar(select(User.display_name).where(User.id == event.resolved_by))
        if name:
            resolvers[event.resolved_by] = name
    return _bank_transfer_item(event, tuple(order_row) if order_row else None, resolvers)  # type: ignore[arg-type]


def _csv_line(values: list[Any]) -> str:
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\r\n").writerow(values)
    return buffer.getvalue()


def transactions_csv(db: Session, filters: TransactionFilters) -> Iterator[str]:
    """CSV toàn bộ đơn theo bộ lọc (không phân trang): dòng đầu là BOM + tiêu đề TRANSACTIONS_CSV_COLUMNS,
    số tiền là số nguyên, created_at ISO UTC; mỗi phần tử là một dòng kết thúc bằng \\r\\n.

    Đọc hết dữ liệu ngay khi gọi (session của request đóng trước khi response được gửi đi)."""
    conditions = _filter_conditions(filters, with_status=True)
    expire_stale_orders(db)
    rows = db.execute(
        select(Order, User.email)
        .join(User, User.id == Order.user_id)
        .where(*conditions)
        .order_by(Order.created_at.desc(), Order.id.desc())
    ).all()
    lines = ["﻿" + _csv_line(list(TRANSACTIONS_CSV_COLUMNS))]
    for order, email in rows:
        lines.append(
            _csv_line(
                [
                    order.code,
                    order.invoice_no or "",
                    email,
                    order.pack_name,
                    int(order.credits),
                    int(order.amount_vnd),
                    order.method,
                    order.status,
                    iso_utc(order.created_at),
                    order.provider,
                    order.provider_ref or "",
                    iso_utc(order.paid_at) if order.paid_at is not None else "",
                ]
            )
        )
    return iter(lines)


def transactions_csv_filename(filters: TransactionFilters, *, today: date | None = None) -> str:
    """Tên file tải về giao-dich-YYYY-MM.csv: tháng của from_day, không có thì tháng hiện tại (giờ Việt
    Nam)."""
    day = filters.from_day or today or vn_today()
    return f"giao-dich-{day.year:04d}-{day.month:02d}.csv"


def refund(db: Session, order_id: str, *, admin: User, ip: str | None) -> RefundResponse:
    """POST /admin/billing/transactions/{order_id}/refund (không có ô lý do).

    Khoá users rồi orders. Không có đơn: ApiError("ORDER_NOT_FOUND"); đã refunded: trả trạng thái hiện tại
    (cùng reversal_entry cũ); khác succeeded: ApiError("ORDER_NOT_REFUNDABLE"). Gọi
    credits.service.reverse_purchase (ADJUSTMENT_EXCEEDS_BALANCE khi số dư nhỏ hơn credits của gói), đặt
    status refunded, refunded_at; audit order.refund (target = order_id, ledger_id, không có reason).
    """
    if not is_valid_id(order_id, IdPrefix.ORDER):
        raise ApiError("ORDER_NOT_FOUND")
    owner_id = db.scalar(select(Order.user_id).where(Order.id == order_id))
    if owner_id is None:
        raise ApiError("ORDER_NOT_FOUND")
    lock_user(db, owner_id)
    order = lock_order(db, order_id)
    if order is None:
        raise ApiError("ORDER_NOT_FOUND")
    if order.status == OrderStatus.REFUNDED.value:
        entry = credits.entry_by_key(db, credits.reversal_key(order.id))
        if entry is None or order.refunded_at is None:
            raise ApiError("ORDER_NOT_REFUNDABLE")
    else:
        if order.status != OrderStatus.SUCCEEDED.value:
            raise ApiError("ORDER_NOT_REFUNDABLE", details={"status": order.status})
        entry = credits.reverse_purchase(db, order, admin_id=admin.id)
        order.status = OrderStatus.REFUNDED.value
        order.refunded_at = utcnow()
        db.flush()
        audit(
            db,
            admin,
            AuditAction.ORDER_REFUND,
            order.user_id,
            {"status": OrderStatus.SUCCEEDED.value, "balance": entry.balance_after - entry.amount},
            {
                "status": OrderStatus.REFUNDED.value,
                "refunded_at": order.refunded_at,
                "balance": entry.balance_after,
            },
            None,
            target=order.id,
            ledger_id=entry.id,
            ip=ip,
        )
    return RefundResponse(
        id=order.id,
        status="refunded",
        refunded_at=order.refunded_at,
        reversal_entry=ReversalEntry(id=entry.id, amount=entry.amount, balance_after=entry.balance_after),
    )


# ---- Cài đặt giá (quản trị) ----
def _settings_response(row: PricingSettings) -> PricingSettingsResponse:
    return PricingSettingsResponse(
        version=row.id,
        credits_per_minute=row.credits_per_minute,
        signup_bonus=row.signup_bonus,
        extra_version=credits.POLICY_TO_EXTRA_VERSION[row.new_voice_policy],  # type: ignore[arg-type]
        rerun_edited="free" if row.rerender_free else "full_price",
        credit_expiry=credits.MONTHS_TO_CREDIT_EXPIRY.get(row.credit_expiry, "none"),  # type: ignore[arg-type]
        auto_refund_failed=row.auto_refund_failed,
        auto_refund_cancelled=row.auto_refund_cancelled,
        low_balance_threshold=row.low_balance_threshold,
        order_expiry_minutes=row.order_expiry_minutes,
        updated_at=row.created_at,
    )


def _latest_settings_row(db: Session) -> PricingSettings:
    row = credits.latest_pricing_row(db)
    if row is None:
        if ensure_pricing_settings(db):
            row = credits.latest_pricing_row(db)
        if row is None:
            raise RuntimeError("Bảng pricing_settings chưa có (CSDL chưa nâng tới migration GĐ3)")
    return row


def pricing_settings(db: Session) -> PricingSettingsResponse:
    """GET /admin/billing/settings: dòng pricing_settings id lớn nhất, đổi tên cột sang tên API; updated_at là
    created_at của dòng đó. Bảng chưa có dòng nào thì thêm dòng từ configs/billing.yaml trước."""
    return _settings_response(_latest_settings_row(db))


_SETTINGS_FIELDS: tuple[str, ...] = (
    "credits_per_minute",
    "signup_bonus",
    "extra_version",
    "rerun_edited",
    "credit_expiry",
    "auto_refund_failed",
    "auto_refund_cancelled",
    "low_balance_threshold",
    "order_expiry_minutes",
)


def save_pricing_settings(
    db: Session, body: PricingSettingsUpdate, *, admin: User, ip: str | None
) -> PricingSettingsResponse:
    """PUT /admin/billing/settings: body.version khác version hiện tại thì ApiError("VERSION_CONFLICT",
    details={"current": <PricingSettingsResponse hiện tại dạng JSON>}). Thêm một dòng pricing_settings
    (created_by = admin.id), không sửa dòng cũ; audit pricing.update với before/after. Áp dụng cho khoản
    giữ và đơn tạo sau lúc lưu. Hai lần lưu cùng lúc chạy lần lượt (khoá tư vấn trong transaction)."""
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": PRICING_SAVE_LOCK_KEY})
    current_row = _latest_settings_row(db)
    current = _settings_response(current_row)
    if body.version != current.version:
        raise ApiError("VERSION_CONFLICT", details={"current": current.model_dump(mode="json")})
    row = PricingSettings(
        credits_per_minute=body.credits_per_minute,
        signup_bonus=body.signup_bonus,
        low_balance_threshold=body.low_balance_threshold,
        order_expiry_minutes=body.order_expiry_minutes,
        new_voice_policy=credits.EXTRA_VERSION_TO_POLICY[body.extra_version],
        rerender_free=body.rerun_edited == "free",
        credit_expiry=credits.CREDIT_EXPIRY_TO_MONTHS[body.credit_expiry],
        auto_refund_failed=body.auto_refund_failed,
        auto_refund_cancelled=body.auto_refund_cancelled,
        created_by=admin.id,
        created_at=utcnow(),
    )
    db.add(row)
    db.flush()
    saved = _settings_response(row)
    before = {name: getattr(current, name) for name in _SETTINGS_FIELDS}
    after = {name: getattr(saved, name) for name in _SETTINGS_FIELDS}
    audit(
        db,
        admin,
        AuditAction.PRICING_UPDATE,
        None,
        {"version": current.version, **before},
        {"version": saved.version, **after},
        None,
        target=str(saved.version),
        ip=ip,
    )
    return saved


# Việc chạy lúc API khởi động (app.lifecycle): seed gói và cài đặt giá, chuyển đơn quá hạn sang expired.
register_startup_task("seed_billing", seed_billing)
register_startup_task("expire_pending_orders", expire_pending_orders_on_startup)


__all__ = [
    "INVOICE_REFUNDED_LABEL",
    "METHOD_LABELS",
    "PAYMENT_METHODS",
    "SIMULATED_FAILURE_REASON",
    "OrderCreateResult",
    "TransactionFilters",
    "admin_packs",
    "complete_order",
    "confirm_order",
    "create_order",
    "create_pack",
    "ensure_pricing_settings",
    "expire_stale_orders",
    "format_vnd",
    "get_order",
    "handle_webhook",
    "invoice",
    "invoice_html",
    "order_response",
    "pack_by_id",
    "packs_response",
    "pricing_settings",
    "refresh_order_expiry",
    "refund",
    "save_pricing_settings",
    "seed_billing",
    "seed_packs",
    "suggest_pack",
    "transactions",
    "transactions_csv",
    "transactions_csv_filename",
    "update_pack",
]
