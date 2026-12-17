"""Schema của router me (Hợp đồng API, Trang chủ): GET /me/dashboard."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import Field

from app.schemas.common import ApiModel, Credits, UtcDateTime

DashboardJobStatus = Literal[
    "queued", "running", "awaiting_speakers", "awaiting_review", "completed", "failed", "cancelled"
]
DashboardStage = Literal["extract", "separate", "asr", "diarize", "translate", "tts", "mix"]


class DashboardHeld(ApiModel):
    """Khoản đang giữ tạm (không tính vào biểu đồ): tổng credit và số video còn khoản giữ held."""

    credits: Credits = Field(ge=0, examples=[5])
    jobs: int = Field(ge=0, examples=[2])


class DashboardUsageDay(ApiModel):
    """Một ngày của biểu đồ “Credit đã dùng 10 ngày qua” (ngày theo giờ Asia/Ho_Chi_Minh)."""

    date: dt.date = Field(examples=["2026-10-07"])
    credits: Credits = Field(
        ge=0, description="Tổng credit_holds charged có settled_at trong ngày", examples=[6]
    )


class DashboardStatusCounts(ApiModel):
    """Đếm mọi job của người gọi theo 7 trạng thái (như status_counts của GET /jobs)."""

    queued: int = Field(ge=0, examples=[0])
    running: int = Field(ge=0, examples=[1])
    awaiting_speakers: int = Field(ge=0, examples=[1])
    awaiting_review: int = Field(ge=0, examples=[0])
    completed: int = Field(ge=0, examples=[4])
    failed: int = Field(ge=0, examples=[1])
    cancelled: int = Field(ge=0, examples=[2])


class DashboardRecentJob(ApiModel):
    """Một trong 4 job mới nhất theo created_at; nút Mở dẫn theo trạng thái."""

    id: str = Field(examples=["job_3t6w9y2b"])
    title: str = Field(examples=["Clip tiếng Anh 03"])
    status: DashboardJobStatus = Field(examples=["running"])
    duration: float | None = Field(
        description="Giây; null khi job chưa đọc được độ dài (hiếm, ffprobe chạy trước khi tạo job)",
        examples=[95.0],
    )
    current_stage: DashboardStage | None = Field(examples=["asr"])
    error_code: str | None = Field(
        default=None, description="Mã lỗi khâu khi status là failed, ngược lại null", examples=[None]
    )
    thumbnail_url: str | None = Field(examples=["/api/v1/jobs/job_3t6w9y2b/outputs/thumbnail"])
    created_at: UtcDateTime


class DashboardResponse(ApiModel):
    """Một lần gọi đủ cho Trang chủ (F77). Không có trạng thái hệ thống (F39)."""

    balance: Credits = Field(description="Số dư khả dụng", examples=[12])
    held: DashboardHeld
    usage_by_day: list[DashboardUsageDay] = Field(
        description="Đúng 10 ngày gần nhất, cũ trước mới sau, kể cả hôm nay (ngày không dùng là 0)"
    )
    usage_total: Credits = Field(ge=0, description="Tổng credits của usage_by_day", examples=[23])
    status_counts: DashboardStatusCounts
    total_jobs: int = Field(ge=0, examples=[9])
    recent_jobs: list[DashboardRecentJob] = Field(
        max_length=4, description="Tối đa 4 job mới nhất; rỗng với tài khoản chưa có job"
    )


__all__ = [
    "DashboardHeld",
    "DashboardRecentJob",
    "DashboardResponse",
    "DashboardStatusCounts",
    "DashboardUsageDay",
]
