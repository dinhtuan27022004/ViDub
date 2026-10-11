"""Router tts: TTS và tác vụ lẻ.

Endpoint: POST /jobs/{job_id}/segments/{seg_id}/synthesize, POST /tts/preview, GET /tasks/{task_id},
GET /tasks/{task_id}/audio (CurrentUser; OwnedTask).
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["tts"])
