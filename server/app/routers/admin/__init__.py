"""Router admin: Quản trị (gói router con, ADR 0600).

- `app.routers.admin.auth`: POST /admin/auth/login (công khai), POST /admin/auth/logout (OptionalAdmin),
  GET /admin/auth/me (AdminUser).
- `app.routers.admin.users`: GET /admin/stats, GET /admin/users, GET /admin/users/{user_id},
  GET /admin/users/{user_id}/ledger, POST /admin/users/{user_id}/credits, POST /admin/users/{user_id}/lock,
  POST /admin/users/{user_id}/unlock, GET /admin/jobs (AdminUser).
- `app.routers.admin.billing`: GET|POST /admin/billing/packs, PATCH /admin/billing/packs/{pack_id},
  GET|PUT /admin/billing/settings, GET /admin/billing/transactions,
  POST /admin/billing/transactions/{order_id}/refund (AdminUser).

DELETE /admin/eval/mos/responses/{response_code} thuộc phần đánh giá MOS (router eval), không nằm ở đây.
Mọi endpoint quản trị làm đổi dữ liệu ghi admin_audit_log (app.admin.audit) trong cùng transaction.
`router` gộp ba router con để app/routers/__init__.py gắn như một router.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.routers.admin import auth, billing, users

router = APIRouter()
router.include_router(auth.router)
router.include_router(users.router)
router.include_router(billing.router)

__all__ = ["auth", "billing", "router", "users"]
