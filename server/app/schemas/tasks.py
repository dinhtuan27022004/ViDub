"""Schema của task lẻ (Hợp đồng API, TTS và task lẻ): GET /tasks/{task_id} và response 202 khi tạo task.

- `TaskAccepted` ({task_id, status: "queued", queue_position}) là response 202 chung của mọi endpoint tạo
  task: POST /tts/preview, retranslate, shorten, synthesize (router segments) dùng lại.
- `TaskOut.result` lưu nguyên tasks.result; dạng theo action được mô tả bằng các model `*Result` dưới đây
  (ADR 0641). task.updated trên SSE mang cùng result.
- `TaskError` dùng mã lỗi khâu (TTS_FAILED, GPU_OUT_OF_MEMORY...), mã riêng của adapter ở
  details.adapter_code.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.common import ApiModel, MediaTime, UtcDateTime

TaskActionName = Literal["retranslate", "shorten", "synthesize", "preview", "address_suggest"]
TaskStatusName = Literal["queued", "running", "done", "failed"]


class TaskAccepted(BaseModel):
    """202 Accepted: task đã vào hàng đợi gpu_interactive."""

    task_id: str = Field(examples=["task_9w3c5h7e"])
    status: Literal["queued"] = "queued"
    queue_position: int = Field(ge=1, description="Thứ tự trong hàng task lẻ, bắt đầu từ 1", examples=[1])


class TaskError(BaseModel):
    """Lỗi của task: mã lỗi khâu, câu tiếng Việt, details (adapter, adapter_code...)."""

    code: str = Field(examples=["TTS_FAILED"])
    message: str = Field(examples=["Adapter f5tts_vi trả về audio rỗng"])
    details: dict[str, Any] = Field(
        default_factory=dict, examples=[{"adapter": "f5tts_vi", "adapter_code": "EMPTY_AUDIO"}]
    )


# ---- Dạng result theo action (tài liệu và kiểm tra ở worker; API trả nguyên tasks.result) ----
class AudioTaskResult(BaseModel):
    """result của preview và synthesize. audio_url của preview là /api/v1/tasks/{task_id}/audio; của
    synthesize là /api/v1/jobs/{job_id}/segments/{seg_id}/audio?kind=tts."""

    audio_url: str = Field(examples=["/api/v1/tasks/task_9w3c5h7e/audio"])
    duration: MediaTime = Field(examples=[2.41])
    adapter: str = Field(description="Adapter TTS đã sinh audio", examples=["indextts25_vi"])


class RetranslateTaskResult(BaseModel):
    vi: str = Field(examples=["Sao giờ này anh mới tới?"])


class ShortenTaskItem(BaseModel):
    segment_id: str = Field(examples=["seg_00031"])
    vi: str = Field(examples=["Sao giờ mới tới?"])
    previous_vi: str = Field(examples=["Sao giờ này anh mới chịu tới đây vậy hả?"])
    still_too_long: bool = False


class ShortenTaskResult(BaseModel):
    items: list[ShortenTaskItem]


class AddressSuggestTaskResult(BaseModel):
    version: int = Field(description="Phiên bản ma trận vừa ghi", examples=[1])
    cells: int = Field(description="Số ô (cặp người nói, người nghe) có từ gọi gợi ý", examples=[9])
    segments_with_addressee: int = Field(examples=[142])


TASK_RESULT_MODELS: dict[str, type[BaseModel]] = {
    "preview": AudioTaskResult,
    "synthesize": AudioTaskResult,
    "retranslate": RetranslateTaskResult,
    "shorten": ShortenTaskResult,
    "address_suggest": AddressSuggestTaskResult,
}


class TaskOut(ApiModel):
    """GET /tasks/{task_id}. Chỉ chủ task đọc được (tasks.owner_id), kể cả preview có job_id null."""

    task_id: str = Field(examples=["task_9w3c5h7e"])
    action: TaskActionName
    status: TaskStatusName
    job_id: str | None = Field(examples=[None])
    segment_id: str | None = Field(description="seg_xxxxx khi task gắn một câu", examples=[None])
    result: dict[str, Any] | None = Field(
        description="Theo action: preview, synthesize {audio_url, duration, adapter}; retranslate {vi}; "
        "shorten {items: [{segment_id, vi, previous_vi, still_too_long}]}; address_suggest {version, cells, "
        "segments_with_addressee}. null khi chưa done.",
        examples=[
            {"audio_url": "/api/v1/tasks/task_9w3c5h7e/audio", "duration": 2.41, "adapter": "indextts25_vi"}
        ],
    )
    error: TaskError | None = None
    eta_hint: str | None = Field(
        description="Gợi ý thời gian chờ khi queued hoặc running, ví dụ “Đang nạp model, khoảng 30 giây”",
        examples=[None],
    )
    created_at: UtcDateTime
    finished_at: UtcDateTime | None
