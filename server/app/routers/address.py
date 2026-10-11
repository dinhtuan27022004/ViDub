"""Router address: Ma trận xưng hô.

Endpoint dưới /jobs/{job_id}/address-matrix: GET, PUT, POST approve (CurrentUser, OwnedJob).
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["address"])
