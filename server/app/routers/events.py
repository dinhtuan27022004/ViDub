"""Router events: Sự kiện.

Endpoint: GET /jobs/{job_id}/events (SSE, CurrentUser, OwnedJob); đọc Redis Stream qua app.core.events.
Không giữ session CSDL trong lúc stream (DbSession đóng khi hàm endpoint trả về).
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["events"])
