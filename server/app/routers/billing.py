"""Router billing: Thanh toán.

Endpoint: GET /billing/packs (công khai), POST /billing/orders, GET /billing/orders/{order_id},
POST /billing/orders/{order_id}/confirm, GET /billing/orders/{order_id}/invoice (CurrentUser, OwnedOrder),
POST /billing/webhook (công khai, chỉ khi PAYMENT_PROVIDER là sandbox).
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["billing"])
