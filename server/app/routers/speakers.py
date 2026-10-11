"""Router speakers: Nhân vật.

Endpoint dưới /jobs/{job_id}/speakers: GET danh sách, PATCH {speaker_id}, GET/PUT {speaker_id}/ref-audio,
POST merge, POST confirm, POST {speaker_id}/save-as-voice (CurrentUser, OwnedJob).
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["speakers"])
