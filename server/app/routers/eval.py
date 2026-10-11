"""Router eval: Đánh giá MOS.

Endpoint: GET /eval/mos/sets, GET /eval/mos/results (AdminUser); POST /eval/mos/sessions,
GET /eval/mos/sessions/{session_id}, POST /eval/mos/sessions/{session_id}/ratings,
GET /eval/mos/items/{item_id}/audio (công khai).
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["eval"])
