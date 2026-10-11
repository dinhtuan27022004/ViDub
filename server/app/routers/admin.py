"""Router admin: Quản trị.

Endpoint: POST /admin/auth/login (công khai), POST /admin/auth/logout (OptionalAdmin),
GET /admin/auth/me và mọi /admin/* còn lại (AdminUser): stats, users, users/{user_id}, users/{user_id}/ledger,
users/{user_id}/credits, users/{user_id}/lock, users/{user_id}/unlock, jobs, billing/packs, billing/settings,
billing/transactions, billing/transactions/{order_id}/refund, eval/mos/responses/{response_code}.
Mọi endpoint quản trị làm đổi dữ liệu ghi admin_audit_log trong cùng transaction.
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["admin"])
