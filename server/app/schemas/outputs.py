"""Schema của router outputs (Hợp đồng API, mục Outputs).

- kind: video, video_subtitled (video có phụ đề Việt trong hình, docs/adr/1037), dubbed_audio, preview (mỗi
  lần mix một bản, có run_no và tts_adapter), vtt, vocals, background,
  source, source_preview, thumbnail, job_json (không gắn lần mix: run_no và tts_adapter null). Không có srt và
  bundle. preview và source_preview là bản xem trước 480p cho trình phát web, chỉ có mục khi file đã có.
- vtt và job_json sinh khi gọi nên size và created_at là null.
- filename là tên đẹp đặt ở Content-Disposition (phim_mau_01_vi.mp4, bản cũ có hậu tố _r1); file trên đĩa vẫn
  là output/r{run_no}/dubbed.mp4.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from app.core.enums import ApiOutputKind
from app.schemas.common import ApiModel, UtcDateTime

SubtitleField = Literal["vi", "source", "both"]


class OutputItem(ApiModel):
    kind: ApiOutputKind
    run_no: int | None = Field(
        ge=1, description="Lần mix (video, video_subtitled, dubbed_audio, preview), null với kind khác"
    )
    tts_adapter: str | None = Field(
        description="Adapter TTS đã sinh giọng cho lần mix, null với kind không gắn lần mix",
        examples=["indextts25_vi"],
    )
    filename: str = Field(examples=["phim_mau_01_vi.mp4"])
    content_type: str = Field(examples=["video/mp4"])
    size: int | None = Field(ge=0, description="Byte; null với vtt và job_json (sinh khi gọi)")
    url: str = Field(examples=["/api/v1/jobs/job_7k2m9qxa/outputs/video?run_no=2"])
    created_at: UtcDateTime | None


class OutputList(ApiModel):
    """GET /jobs/{job_id}/outputs: chỉ liệt kê file đã có, video và dubbed_audio mới nhất trước."""

    job_id: str = Field(examples=["job_7k2m9qxa"])
    run_no: int = Field(ge=1, description="Lượt hiện tại của job", examples=[2])
    outputs_stale: bool = Field(description="true khi đã sửa câu hoặc nhân vật sau lần mix cuối")
    items: list[OutputItem]
