"""Router me: Trang chủ.

Endpoint: GET /me/dashboard (CurrentUser).
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["me"])
