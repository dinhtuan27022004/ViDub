"""Schema của router speakers (Hợp đồng API, mục Speakers và Schema Speaker).

- `Speaker`: id (spk_0), label (SPK_0), name, relation, segment_count, total_speech, voice_mode, voice_id,
  ref. Speaker không có version: lần ghi sau thắng.
- relation do address_suggest suy ra, chỉ đọc, null trước speakers/confirm. Ngoài older/younger và
  superior/subordinate của kế hoạch còn nhận "peer" vì dubcore ghi giá trị này (docs/adr/0620).
- voice_mode clone ("Giữ giọng gốc của nhân vật"), clone_per_line ("Giọng gốc theo từng câu"), voice ("Chọn
  một giọng có sẵn"); voice mà voice_id null nghĩa là chưa chọn giọng.
- Body request từ chối trường lạ (400 VALIDATION_ERROR), ví dụ gửi gender hay relation vào PATCH.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from app.core.enums import RefSource, TaskAction, TaskStatus, VoiceMode
from app.schemas.common import ApiModel, MediaTime, RequestModel
from app.schemas.voices import VoiceOut, VoiceSourceSpeaker

# ---- Kiểu dùng chung ----
SpeakerName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=40),
    Field(description="Tên nhân vật, 1 đến 40 ký tự", examples=["Lão Trương"]),
]
VoiceId = Annotated[
    str,
    Field(
        pattern=r"^voice_[0-9a-hjkmnp-tv-z]{8}$",
        description="ID giọng trong thư viện (giọng có sẵn hoặc của chính người gọi)",
        examples=["voice_3h8d1x7k"],
    ),
]
SpeakerApiId = Annotated[
    str, Field(description="ID nhân vật trong job (label viết thường)", examples=["spk_0"])
]
SegmentApiId = Annotated[str, Field(description="ID câu, seg_ + idx đủ 5 chữ số", examples=["seg_00012"])]
VoiceModeValue = Literal["clone", "clone_per_line", "voice"]


class SpeakerRelation(ApiModel):
    """Quan hệ do address_suggest suy ra; dùng cho dòng mô tả ở ma trận ("Nam · lớn tuổi") và prompt dịch."""

    age_group: Literal["older", "younger", "peer"] | None = Field(
        description="older (lớn tuổi), younger (trẻ hơn), peer (ngang hàng) hoặc null khi chưa rõ"
    )
    gender: Literal["male", "female"] | None = Field(description="male, female hoặc null khi chưa rõ")
    role: Literal["superior", "subordinate", "peer"] | None = Field(
        description="superior (cấp trên), subordinate (cấp dưới), peer (ngang hàng) hoặc null"
    )


class TimeSpan(ApiModel):
    """Một khoảng thời gian trong media (giây, 2 chữ số thập phân)."""

    start: MediaTime = Field(ge=0)
    end: MediaTime = Field(gt=0)

    @model_validator(mode="after")
    def _check_order(self) -> TimeSpan:
        if self.start >= self.end:
            raise ValueError("start phải nhỏ hơn end")
        return self


class SpeakerRef(ApiModel):
    """Mẫu giọng tham chiếu cắt từ phim (refs/SPK_n.wav) dùng để clone."""

    audio_url: str = Field(examples=["/api/v1/jobs/job_7k2m9qxa/speakers/spk_0/ref-audio"])
    spans: list[TimeSpan] = Field(description="Các đoạn đã ghép thành mẫu; rỗng khi source là upload")
    duration: MediaTime = Field(ge=0, description="Độ dài mẫu (giây)", examples=[8.38])
    source: RefSource = Field(
        description="auto (diarize tự cắt), manual (người dùng chọn spans hoặc câu), upload (tải file lên)"
    )


class Speaker(ApiModel):
    """Một nhân vật của job."""

    id: SpeakerApiId
    label: str = Field(examples=["SPK_0"])
    name: str = Field(description="Mặc định “Nhân vật n+1”", examples=["Lão Trương"])
    relation: SpeakerRelation | None = Field(description="null trước khi address_suggest chạy xong")
    segment_count: int = Field(ge=0, examples=[41])
    total_speech: MediaTime = Field(ge=0, description="Tổng giây lời thoại", examples=[96.4])
    voice_mode: VoiceMode
    voice_id: str | None = Field(description="Chỉ khác null khi voice_mode là voice", examples=[None])
    ref: SpeakerRef


class SpeakerUpdated(Speaker):
    """Response của PATCH speaker và PUT ref-audio: nhân vật sau khi lưu kèm số câu bị tts.stale=true."""

    affected_segments: int = Field(
        ge=0, description="Số câu đã có giọng bị đánh dấu tts.stale", examples=[63]
    )


class SpeakerList(ApiModel):
    """GET /jobs/{job_id}/speakers: không phân trang, rỗng trước khâu diarize."""

    items: list[Speaker]


# ---- PATCH /jobs/{job_id}/speakers/{speaker_id} ----
class SpeakerPatch(RequestModel):
    """Chỉ nhận name, voice_mode, voice_id; trường không gửi giữ nguyên (đọc bằng model_fields_set).

    voice_mode clone hoặc clone_per_line thì voice_id tự về null; {"voice_mode": "voice", "voice_id": null}
    được nhận (chưa chọn giọng).
    """

    name: SpeakerName | None = None
    voice_mode: VoiceModeValue | None = Field(default=None, description="clone, clone_per_line hoặc voice")
    voice_id: VoiceId | None = None

    @model_validator(mode="after")
    def _check_fields(self) -> SpeakerPatch:
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name không được để trống")
        if "voice_mode" in self.model_fields_set and self.voice_mode is None:
            raise ValueError("voice_mode phải là clone, clone_per_line hoặc voice")
        return self


# ---- PUT /jobs/{job_id}/speakers/{speaker_id}/ref-audio (dạng JSON) ----
class RefAudioSelection(RequestModel):
    """Cách 1 (spans) hoặc cách 2 (segment_ids), đúng một cách; cách 3 là multipart file (xem endpoint)."""

    spans: list[TimeSpan] | None = Field(default=None, min_length=1, max_length=20)
    segment_ids: list[SegmentApiId] | None = Field(default=None, min_length=1, max_length=50)

    @model_validator(mode="after")
    def _exactly_one(self) -> RefAudioSelection:
        if (self.spans is None) == (self.segment_ids is None):
            raise ValueError("Gửi đúng một trong hai: spans hoặc segment_ids")
        if self.segment_ids is not None and len(set(self.segment_ids)) != len(self.segment_ids):
            raise ValueError("segment_ids có id trùng")
        return self


# ---- POST /jobs/{job_id}/speakers/merge ----
class SpeakerMergeRequest(RequestModel):
    source_ids: list[SpeakerApiId] = Field(min_length=1, description="Nhân vật bị gộp vào target")
    target_id: SpeakerApiId

    @model_validator(mode="after")
    def _check_ids(self) -> SpeakerMergeRequest:
        if self.target_id in self.source_ids:
            raise ValueError("source_ids không được chứa target_id")
        if len(set(self.source_ids)) != len(self.source_ids):
            raise ValueError("source_ids có id trùng")
        return self


class SpeakerMergeResponse(ApiModel):
    target: Speaker
    removed_ids: list[SpeakerApiId]
    affected_segments: int = Field(ge=0, description="Số câu chuyển sang target", examples=[38])


# ---- POST /jobs/{job_id}/speakers/{speaker_id}/assign và POST /jobs/{job_id}/speakers/split (ADR 1005) ----
SPEAKER_EDIT_MAX_SEGMENTS = 500


def _unique_segments(ids: list[str]) -> None:
    if len(set(ids)) != len(ids):
        raise ValueError("segment_ids có id trùng")


class SpeakerAssignRequest(RequestModel):
    """Chuyển các câu sang nhân vật {speaker_id} (câu đã thuộc nhân vật này được bỏ qua)."""

    segment_ids: list[SegmentApiId] = Field(min_length=1, max_length=SPEAKER_EDIT_MAX_SEGMENTS)

    @model_validator(mode="after")
    def _check_ids(self) -> SpeakerAssignRequest:
        _unique_segments(self.segment_ids)
        return self


class SpeakerSplitRequest(RequestModel):
    """Tách các câu thành một nhân vật mới; name bỏ trống thì đặt “Nhân vật n+1” theo nhãn mới."""

    segment_ids: list[SegmentApiId] = Field(min_length=1, max_length=SPEAKER_EDIT_MAX_SEGMENTS)
    name: SpeakerName | None = None

    @model_validator(mode="after")
    def _check_ids(self) -> SpeakerSplitRequest:
        _unique_segments(self.segment_ids)
        return self


class SpeakerEditResponse(ApiModel):
    speaker: Speaker = Field(description="Nhân vật nhận câu (assign) hoặc nhân vật mới (split)")
    removed_ids: list[SpeakerApiId] = Field(description="Nhân vật không còn câu nào nên bị xoá")
    affected_segments: int = Field(ge=0, description="Số câu đổi người nói", examples=[3])


# ---- POST /jobs/{job_id}/speakers/confirm ----
class SpeakerConfirmItem(RequestModel):
    """Một nhân vật trong nút “Tiếp tục”; trường không gửi giữ giá trị đang lưu."""

    id: SpeakerApiId
    name: SpeakerName | None = None
    voice_mode: VoiceModeValue | None = None
    voice_id: VoiceId | None = None

    @model_validator(mode="after")
    def _check_fields(self) -> SpeakerConfirmItem:
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name không được để trống")
        if "voice_mode" in self.model_fields_set and self.voice_mode is None:
            raise ValueError("voice_mode phải là clone, clone_per_line hoặc voice")
        return self


class SpeakerConfirmRequest(RequestModel):
    """speakers tuỳ chọn; nhân vật không có trong mảng giữ giá trị đang lưu."""

    speakers: list[SpeakerConfirmItem] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_ids(self) -> SpeakerConfirmRequest:
        ids = [item.id for item in self.speakers]
        if len(set(ids)) != len(ids):
            raise ValueError("speakers có id trùng")
        return self


class ConfirmTask(ApiModel):
    """Task address_suggest vừa xếp hàng (hàng gpu_interactive)."""

    task_id: str = Field(examples=["task_3r6t9w2y"])
    action: Literal[TaskAction.ADDRESS_SUGGEST] = TaskAction.ADDRESS_SUGGEST
    status: TaskStatus
    queue_position: int | None = Field(ge=1, description="Thứ tự trong hàng, từ 1", examples=[1])
    eta_hint: str | None = Field(examples=["Đang nạp model dịch, khoảng 30 giây"])


class AddressMatrixBrief(ApiModel):
    """{status, version, approved_version} của ma trận xưng hô (cũng nằm trong chi tiết job)."""

    status: Literal["suggesting", "ready"]
    version: int = Field(ge=1)
    approved_version: int | None = Field(ge=1, description="Version đã duyệt gần nhất, null khi chưa duyệt")


class SpeakerConfirmResponse(ApiModel):
    job_id: str = Field(examples=["job_7k2m9qxa"])
    status: Literal["awaiting_speakers"] = "awaiting_speakers"
    task: ConfirmTask
    address_matrix: AddressMatrixBrief


# ---- POST /jobs/{job_id}/speakers/{speaker_id}/save-as-voice ----
class SaveAsVoiceRequest(RequestModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)] = Field(
        examples=["Lão Trương (Phim mẫu 01)"]
    )


# Response 201 của save-as-voice là đúng đối tượng giọng của thư viện (VoiceOut, is_builtin=false, source
# {"type": "speaker", ...}) để web chỉ có một kiểu Voice (ADR 0640, ADR 0660). Hai tên dưới giữ cho code cũ.
SavedVoice = VoiceOut
SavedVoiceSource = VoiceSourceSpeaker
