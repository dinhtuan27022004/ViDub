"""Router credits: Credit.

Endpoint: GET /credits/balance, GET /credits/ledger, GET /credits/estimate (CurrentUser).
Mọi thay đổi credit đi qua CreditService (app/credits).
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["credits"])
