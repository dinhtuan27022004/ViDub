"""Router segments: Câu thoại.

Endpoint dưới /jobs/{job_id}/segments: GET danh sách (mặc định và tối đa 1000 câu), GET một câu,
PATCH vi, POST {seg_id}/retranslate, POST {seg_id}/shorten, POST shorten (theo lô), GET {seg_id}/audio
(CurrentUser, OwnedJob kiểm chủ job trước mọi việc khác).
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["segments"])
