"""Router tts: TTS và tác vụ lẻ (Hợp đồng API, TTS và task lẻ).

Endpoint: POST /tts/preview, GET /tasks/{task_id}, GET /tasks/{task_id}/audio (CurrentUser; OwnedTask).
POST /jobs/{job_id}/segments/{seg_id}/synthesize thuộc router segments (ADR 0642); response 202 của mọi
endpoint tạo task là `TaskAccepted` (app.schemas.tasks).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request, Response, status

from app.auth.deps import CurrentUser, OwnedTask, load_owned_job, load_voice
from app.auth.ratelimit import ensure_not_limited, tts_preview_user
from app.core import job_options, storage
from app.core import tasks as task_service
from app.core.enums import TaskAction, TaskStatus
from app.core.media import MIME_WAV, media_file_response
from app.db.models import Job, Speaker, Task, Voice
from app.db.session import DbSession
from app.errors import ApiError
from app.ids import parse_speaker_id, segment_id
from app.schemas.common import error_responses
from app.schemas.tasks import TaskAccepted, TaskError, TaskOut
from app.schemas.tts import TtsPreviewRequest
from app.schemas.voices import file_responses

logger = logging.getLogger(__name__)

router = APIRouter(tags=["tts"])

# Dùng khi configs/pipeline.yaml không đọc được (adapter TTS mặc định, docs/adr/0992).
FALLBACK_TTS_ADAPTER = "indextts25_vi"


@router.post(
    "/tts/preview",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=TaskAccepted,
    summary="Nghe thử một giọng đọc câu tiếng Việt tự nhập bằng một adapter TTS (task lẻ trên GPU)",
    responses=error_responses(400, 401, 404, 422, 429, 503),
)
def create_preview(body: TtsPreviewRequest, user: CurrentUser, db: DbSession) -> TaskAccepted:
    """Thứ tự kiểm: body (400); giới hạn 30 lần mỗi giờ mỗi tài khoản (429 RATE_LIMITED, Retry-After);
    voice_id không có hoặc của người khác (404 VOICE_NOT_FOUND); job_id không phải của mình
    (404 JOB_NOT_FOUND); speaker_id không có trong job (404 SPEAKER_NOT_FOUND); adapter không có trong
    capabilities, available=false, hoặc needs_ref_text=true mà giọng theo voice_id chưa có ref_text
    (422 INVALID_OPTIONS, details.field "adapter"); worker GPU mất heartbeat (503 GPU_UNAVAILABLE, không tạo
    task). Adapter mặc định: options.tts.adapter của job (dạng nhân vật) hoặc tts.adapter của
    configs/pipeline.yaml (dạng giọng). Tạo dòng tasks action preview, status queued, owner_id người gọi,
    job_id (dạng nhân vật) hoặc NULL, params {text, voice_id|speaker_id, seed, adapter}; sau commit đẩy
    app.worker.tasks.enqueue_single_tasks và (dạng nhân vật) phát task.updated. Miễn phí, không ghi sổ credit.
    202 {task_id, status: queued, queue_position} (từ 1)."""
    ensure_not_limited(tts_preview_user(), user.id)
    job: Job | None = None
    voice: Voice | None = None
    params: dict[str, Any] = {"text": body.text}
    if body.voice_id is not None:
        voice = load_voice(db, user, body.voice_id)
        params["voice_id"] = voice.id
    else:
        # TtsPreviewRequest đã bảo đảm dạng thứ hai có đủ job_id và speaker_id.
        job = load_owned_job(db, user, body.job_id or "")
        label = parse_speaker_id(body.speaker_id or "")
        if label is None or db.get(Speaker, (job.id, label)) is None:
            raise ApiError("SPEAKER_NOT_FOUND")
        params["speaker_id"] = body.speaker_id
    adapter = body.adapter or _job_tts_adapter(job) or default_tts_adapter()
    _check_adapter(adapter, voice)
    params["seed"] = body.seed
    params["adapter"] = adapter
    queued = task_service.create_task(db, job, TaskAction.PREVIEW, [], params, user)
    task_id = queued.task.id
    db.commit()
    return TaskAccepted(task_id=task_id, queue_position=queued.queue_position or 1)


@router.get(
    "/tasks/{task_id}",
    response_model=TaskOut,
    summary="Xem trạng thái và kết quả của một task lẻ",
    responses=error_responses(401, 404),
)
def get_task(task: OwnedTask, db: DbSession) -> TaskOut:
    """retranslate, shorten, synthesize, preview, address_suggest. segment_id suy từ tasks.segment_idx
    (seg_xxxxx). eta_hint khi queued, ví dụ “Chờ khâu tts của job_7k2m9qxa xong rồi nạp model, khoảng 30
    giây”, khi running “Đang nạp model, khoảng 30 giây”; done hoặc failed thì null. Task của người khác:
    404 TASK_NOT_FOUND."""
    pending = task.status in (TaskStatus.QUEUED, TaskStatus.RUNNING)
    eta = task_service.eta_hint(db, task) if pending else None
    return TaskOut(
        task_id=task.id,
        action=task.action,  # type: ignore[arg-type]
        status=task.status,  # type: ignore[arg-type]
        job_id=task.job_id,
        segment_id=segment_id(task.segment_idx) if task.segment_idx is not None else None,
        result=task.result if task.status == TaskStatus.DONE else None,
        error=TaskError.model_validate(task.error) if task.error else None,
        eta_hint=eta,
        created_at=task.created_at,
        finished_at=task.finished_at,
    )


@router.get(
    "/tasks/{task_id}/audio",
    response_class=Response,
    summary="Phát file audio do task preview sinh ra",
    responses={**file_responses(MIME_WAV), **error_responses(401, 404)},
)
def get_task_audio(task: OwnedTask, request: Request) -> Response:
    """Chỉ task preview đã done: preview theo voice_id đọc /data/voices/tmp/{task_id}.wav, theo nhân vật đọc
    /data/jobs/{job_id}/tts/tmp/{task_id}.wav (mono 24 kHz), Content-Disposition inline;
    filename="{task_id}.wav", Range 206. Task chưa done, không phải preview hoặc file đã bị dọn sau 24 giờ:
    404 OUTPUT_NOT_FOUND."""
    if task.action != TaskAction.PREVIEW or task.status != TaskStatus.DONE:
        raise ApiError("OUTPUT_NOT_FOUND")
    path = preview_audio_path(task)
    return media_file_response(
        request, path, media_type=MIME_WAV, filename=f"{task.id}.wav", disposition="inline"
    )


# ---- Trợ giúp ----
def preview_audio_path(task: Task) -> Path:
    """Preview theo voice_id: /data/voices/tmp/{task_id}.wav; theo nhân vật: /data/jobs/{job_id}/tts/tmp/."""
    if task.job_id is None:
        return storage.voice_preview_path(task.id)
    return storage.job_preview_path(task.job_id, task.id)


def default_tts_adapter() -> str:
    """Adapter TTS mặc định: stages.tts.adapter của configs/pipeline.yaml (DUB_CONFIG)."""
    try:
        adapter = job_options.default_options()["tts"]["adapter"]
    except Exception:
        logger.warning("Không đọc được adapter TTS mặc định từ DUB_CONFIG", exc_info=True)
        return FALLBACK_TTS_ADAPTER
    return adapter if isinstance(adapter, str) and adapter else FALLBACK_TTS_ADAPTER


def _job_tts_adapter(job: Job | None) -> str | None:
    if job is None:
        return None
    tts = (job.options or {}).get("tts") or {}
    adapter = tts.get("adapter") if isinstance(tts, dict) else None
    return adapter if isinstance(adapter, str) and adapter else None


def _check_adapter(adapter: str, voice: Voice | None) -> None:
    """422 INVALID_OPTIONS (field adapter): không có trong capabilities (app.core.job_options, cùng nguồn với
    GET /system/capabilities), available=false, hoặc cần ref_text mà giọng theo voice_id chưa có."""
    capability = job_options.tts_capability(adapter)
    if capability is None:
        raise ApiError(
            "INVALID_OPTIONS",
            f"Không có adapter TTS {adapter}.",
            {"field": "adapter", "reason": "unknown_adapter"},
        )
    if not capability.available:
        raise ApiError(
            "INVALID_OPTIONS",
            f"Adapter TTS {adapter} chưa sẵn sàng trên máy xử lý.",
            {"field": "adapter", "reason": "adapter_unavailable"},
        )
    if voice is not None and capability.needs_ref_text and not voice.ref_text:
        raise ApiError(
            "INVALID_OPTIONS",
            "Giọng này chưa dùng được với bản nhanh vì thiếu lời của đoạn mẫu.",
            {"field": "adapter", "reason": "ref_text_required"},
        )
