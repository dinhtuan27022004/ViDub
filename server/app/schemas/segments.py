"""Schema của router segments (Hợp đồng API, mục Segments và Schema Segment) và response 202 của tác vụ lẻ.

- `Segment`: id (seg_00012), idx, start, end, duration (= end - start), speaker, addressee, text, words, vi,
  vi_max_chars, asr_confidence, flags, vi_edited, timing_edited, translation {stale}, version, tts.
- flags không lưu thành cột (trừ address_mismatch) mà tính khi đọc: too_long (len(vi) > vi_max_chars, hoặc
  giọng vẫn dài hơn khe sau khi dùng hết ngân sách tăng tốc), overlap (chồng thời gian với câu kề),
  low_confidence (asr_confidence < 0.6).
- vi_max_chars = round(duration × options.translation.max_chars_per_second), backend tính.
- PATCH chỉ nhận vi và version (khoá lạc quan); lệch version thì 409 VERSION_CONFLICT với details.current là
  Segment hiện tại.
- Tác vụ lẻ (retranslate, shorten, synthesize) trả 202 `SegmentTaskAccepted`; shorten theo lô trả
  `BatchTaskAccepted`. Khác `app.schemas.tasks.TaskAccepted` (202 của /tts/preview, chỉ task_id, status,
  queue_position) nên đặt tên riêng để OpenAPI không có hai model trùng tên (ADR 0660).
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from app.core.enums import TaskAction, TaskStatus, TtsStatus
from app.schemas.common import ApiModel, MediaTime, RequestModel

SegmentApiId = Annotated[
    str,
    Field(pattern=r"^seg_[0-9]{5}$", description="seg_ + idx đủ 5 chữ số", examples=["seg_00012"]),
]
SegmentFlagName = Literal["too_long", "overlap", "low_confidence", "address_mismatch"]
SegmentAudioKind = Literal["tts", "source", "vocals"]

# Giới hạn số câu của một lô shorten (Hợp đồng API: hơn 200 câu thì 400).
SHORTEN_BATCH_MAX = 200


class Word(ApiModel):
    """Một từ (hoặc cụm chữ Hán) kèm mốc thời gian do khâu asr căn."""

    w: str = Field(examples=["你"])
    start: MediaTime
    end: MediaTime


class SegmentFlags(ApiModel):
    too_long: bool
    overlap: bool
    low_confidence: bool
    address_mismatch: bool = Field(
        description="Hậu kiểm xưng hô sau dịch báo lệch; trang hiện “Cần kiểm tra”"
    )


class SegmentTranslation(ApiModel):
    stale: bool = Field(description="true khi từ gọi hoặc tự xưng của cặp đổi sau khi dịch")


class SegmentTts(ApiModel):
    """Giọng Việt của câu; null ở cấp Segment khi câu chưa từng sinh giọng."""

    status: TtsStatus
    stale: bool = Field(description="true khi vi, giọng nhân vật hoặc mẫu đổi sau lần sinh gần nhất")
    audio_url: str | None = Field(
        examples=["/api/v1/jobs/job_7k2m9qxa/segments/seg_00012/audio?kind=tts"],
        description="null khi chưa có file tts/{idx}.wav",
    )
    duration: MediaTime | None = Field(description="Độ dài tiếng nói của file đã sinh (speech_span)")
    target_duration: MediaTime | None = Field(description="Thời lượng đích của lần sinh gần nhất")
    duration_mode: Literal[1, 2, 3] | None
    speed: float | None = Field(description="Hệ số atempo ở mix", examples=[1.0])


class Segment(ApiModel):
    """Một câu thoại."""

    id: SegmentApiId
    idx: int = Field(ge=1, examples=[12])
    start: MediaTime = Field(ge=0)
    end: MediaTime
    duration: MediaTime = Field(description="end - start")
    speaker: str | None = Field(description="ID nhân vật, null trước diarize", examples=["spk_0"])
    addressee: str | None = Field(
        description='Người nghe: speaker_id hoặc "all", null trước speakers/confirm', examples=["spk_1"]
    )
    text: str = Field(examples=["你怎么现在才来？"])
    words: list[Word]
    vi: str | None = Field(
        description="Lời tiếng Việt, null trước translate", examples=["Sao giờ anh mới tới?"]
    )
    vi_max_chars: int = Field(ge=0, description="round(duration × max_chars_per_second)", examples=[46])
    asr_confidence: float | None = Field(ge=0, le=1, examples=[0.87])
    flags: SegmentFlags
    vi_edited: bool = Field(description="true khi người dùng đã sửa vi")
    timing_edited: bool = Field(description="Luôn false: không có endpoint sửa mốc thời gian")
    translation: SegmentTranslation
    version: int = Field(ge=1, description="Khoá lạc quan, tăng ở mọi lần ghi", examples=[3])
    tts: SegmentTts | None


class SegmentList(ApiModel):
    """GET /jobs/{job_id}/segments: sắp theo start tăng dần, mặc định trả hết tới 1000 câu."""

    items: list[Segment]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total: int = Field(ge=0)


class SegmentPatch(RequestModel):
    """PATCH chỉ nhận vi và version; gửi trường khác (text, start, end, speaker, words) là 400."""

    vi: Annotated[str, StringConstraints(max_length=1000)] = Field(examples=["Sao giờ này anh mới tới?"])
    version: int = Field(ge=1, description="Version đã đọc", examples=[3])


class ShortenBatchRequest(RequestModel):
    segment_ids: list[SegmentApiId] = Field(min_length=1, max_length=SHORTEN_BATCH_MAX)

    @model_validator(mode="after")
    def _unique(self) -> ShortenBatchRequest:
        if len(set(self.segment_ids)) != len(self.segment_ids):
            raise ValueError("segment_ids có id trùng")
        return self


class SegmentTaskAccepted(ApiModel):
    """202 của retranslate, shorten (một câu) và synthesize."""

    task_id: str = Field(examples=["task_m7c3v8wq"])
    action: Literal[TaskAction.RETRANSLATE, TaskAction.SHORTEN, TaskAction.SYNTHESIZE]
    status: TaskStatus
    job_id: str = Field(examples=["job_7k2m9qxa"])
    segment_id: SegmentApiId
    queue_position: int | None = Field(ge=1, description="Thứ tự trong hàng, từ 1", examples=[1])
    eta_hint: str | None = Field(examples=["Đang nạp model, khoảng 30 giây"])


# Tên cũ, giữ cho code đã import từ module này; model trong OpenAPI là SegmentTaskAccepted.
TaskAccepted = SegmentTaskAccepted


class BatchTaskAccepted(ApiModel):
    """202 của shorten theo lô: một task cho cả lô."""

    task_id: str = Field(examples=["task_4h7k2m9q"])
    action: Literal[TaskAction.SHORTEN] = TaskAction.SHORTEN
    status: TaskStatus
    job_id: str = Field(examples=["job_7k2m9qxa"])
    segment_ids: list[SegmentApiId]
    queue_position: int | None = Field(ge=1, examples=[1])
    eta_hint: str | None = Field(examples=["Đang nạp model, khoảng 30 giây"])
