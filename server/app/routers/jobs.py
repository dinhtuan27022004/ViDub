"""Router jobs: Job.

Endpoint: POST /jobs, GET /jobs, GET /jobs/{job_id}, POST /jobs/{job_id}/cancel, POST /jobs/{job_id}/rerun,
POST /jobs/{job_id}/approve, DELETE /jobs/{job_id}, GET /jobs/{job_id}/export, GET /jobs/{job_id}/metrics
(CurrentUser, OwnedJob); POST /jobs/import (AdminUser).
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["jobs"])
