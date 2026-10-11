"""Router internal: Nội bộ.

Endpoint chế độ zip theo lô (Colab/Kaggle), gắn dưới /internal (không có /api/v1):
GET /internal/jobs/{job_id}/bundle, POST /internal/jobs/{job_id}/results (AdminUser, gọi bằng X-API-Key).
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["internal"])
