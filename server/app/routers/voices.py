"""Router voices: Giọng đọc.

Endpoint: POST /voices, GET /voices, PATCH /voices/{voice_id}, GET /voices/{voice_id}/audio,
DELETE /voices/{voice_id} (CurrentUser; OwnedVoice để đọc, WritableVoice để sửa hoặc xoá).
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["voices"])
