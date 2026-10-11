"""Router outputs: Kết quả.

Endpoint: GET /jobs/{job_id}/outputs, GET /jobs/{job_id}/outputs/{kind} (CurrentUser, OwnedJob).
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["outputs"])
