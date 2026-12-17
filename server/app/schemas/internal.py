"""Schema của router internal: chế độ zip theo lô cho Colab/Kaggle (Giao diện nội bộ, ADR 0644).

- GET /internal/jobs/{job_id}/bundle trả application/zip (không có schema JSON).
- POST /internal/jobs/{job_id}/results nhận multipart `file` (zip gồm job.json và stems/, refs/, tts/ mới),
  trả `BatchResultsResponse`.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.system import StageNameLiteral

MIME_ZIP = "application/zip"
BUNDLE_ALLOWED_DIRS: tuple[str, ...] = ("audio", "stems", "refs", "voices")
RESULTS_ALLOWED_DIRS: tuple[str, ...] = ("stems", "refs", "tts")


class BatchResultsResponse(BaseModel):
    """Kết quả nhập zip: các khâu vừa đặt done và trạng thái job sau khi gọi orchestrator.advance_job."""

    job_id: str = Field(examples=["job_7k2m9qxa"])
    imported_stages: list[StageNameLiteral] = Field(
        description="Khâu GPU được đánh dấu done từ job.json gửi lên",
        examples=[["separate", "asr", "diarize"]],
    )
    status: Literal[
        "queued", "running", "awaiting_speakers", "awaiting_review", "completed", "failed", "cancelled"
    ] = Field(description="Trạng thái job sau khi orchestrator chạy tiếp", examples=["awaiting_speakers"])
    next_stage: StageNameLiteral | None = Field(
        description="Khâu kế tiếp sẽ chạy (null khi job dừng chờ người dùng hoặc đã xong)", examples=[None]
    )
