"""Schema của router voices: thư viện giọng (Hợp đồng API, Giọng đọc).

- `VoiceOut` là đối tượng voice dùng chung cho POST, GET (từng mục), PATCH; `VoicePage` cho GET /voices.
- `source` là {"type": "upload"} hoặc {"type": "speaker", "job_id", "speaker_id"} (lưu từ nhân vật).
- Form tải lên (multipart) khai báo thẳng ở endpoint vì có file; các hằng giới hạn nằm ở đây.
- `file_responses(...)` khai báo response nhị phân (audio, video, zip, CSV) cho `responses=` của endpoint
  trả file; các router voices, tts, eval, internal dùng chung.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field, field_validator, model_validator

from app.schemas.common import ApiModel, MediaTime, Page, RequestModel, UtcDateTime

VoiceGender = Literal["male", "female"]
VoiceSort = Literal["-created_at", "created_at", "name", "-name"]

VOICE_NAME_MAX_CHARS = 80
VOICE_REF_TEXT_MAX_CHARS = 500
VOICE_UPLOAD_EXTENSIONS: tuple[str, ...] = ("wav", "mp3", "flac", "m4a")


def _blank_to_none(value: Any) -> Any:
    """Ô form để trống gửi chuỗi rỗng: coi như không gửi (null)."""
    if isinstance(value, str) and not value.strip():
        return None
    return value


# Dùng cho ô gender của form tải lên: "" -> null, "male"/"female" giữ nguyên, giá trị khác -> 400.
FormGender = Annotated[VoiceGender | None, BeforeValidator(_blank_to_none)]
FormOptionalText = Annotated[str | None, BeforeValidator(_blank_to_none)]


# ---- Nguồn của giọng ----
class VoiceSourceUpload(BaseModel):
    """Giọng tải lên bằng POST /voices (kể cả giọng có sẵn nạp bằng script X-API-Key)."""

    type: Literal["upload"] = "upload"


class VoiceSourceSpeaker(BaseModel):
    """Giọng lưu từ một nhân vật bằng POST /jobs/{job_id}/speakers/{speaker_id}/save-as-voice."""

    type: Literal["speaker"] = "speaker"
    job_id: str | None = Field(
        description="Job gốc; null khi job đã bị xoá (giọng vẫn giữ)", examples=["job_7k2m9qxa"]
    )
    speaker_id: str = Field(examples=["spk_0"])


VoiceSource = Annotated[VoiceSourceUpload | VoiceSourceSpeaker, Field(discriminator="type")]


# ---- Response ----
class VoiceOut(ApiModel):
    """Một giọng trong thư viện. is_builtin suy ra từ owner_id NULL (giọng có sẵn, dùng chung, chỉ đọc)."""

    id: str = Field(examples=["voice_3h8d1x7k"])
    is_builtin: bool = Field(description="true: giọng có sẵn dùng chung (owner_id NULL), không sửa xoá được")
    name: str = Field(examples=["Giọng nam trầm (Minh)"])
    gender: VoiceGender | None = Field(examples=["male"])
    duration: MediaTime = Field(description="Độ dài mẫu sau chuẩn hoá (giây)", examples=[12.4])
    ref_text: str | None = Field(
        description="Lời của đoạn mẫu; null thì không dùng được với adapter needs_ref_text (f5tts_vi)",
        examples=["Hôm nay tôi đọc thử vài câu để nhóm lưu lại giọng của mình."],
    )
    source: VoiceSource
    consent_note: str = Field(
        examples=["Anh Minh đồng ý cho nhóm dùng giọng trong đồ án, có văn bản ký ngày 30/09/2026"]
    )
    created_at: UtcDateTime


VoicePage = Page[VoiceOut]


# ---- Request ----
class VoiceUpdateRequest(RequestModel):
    """PATCH /voices/{voice_id}: đổi name, gender hoặc cả hai. Body rỗng là 400 VALIDATION_ERROR;
    gender null xoá giới tính."""

    name: str | None = Field(default=None, examples=["Minh, nam trầm"])
    gender: VoiceGender | None = Field(default=None, examples=["male"])

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("Tên giọng không được để trống")
        return check_voice_name(value)

    @model_validator(mode="after")
    def _not_empty(self) -> VoiceUpdateRequest:
        if not self.model_fields_set:
            raise ValueError("Cần gửi ít nhất một trong hai trường name, gender")
        return self


def check_voice_name(value: str) -> str:
    """Tên giọng: bỏ khoảng trắng đầu cuối, 1 đến VOICE_NAME_MAX_CHARS ký tự (ADR 0640)."""
    name = value.strip()
    if not name:
        raise ValueError("Tên giọng không được để trống")
    if len(name) > VOICE_NAME_MAX_CHARS:
        raise ValueError(f"Tên giọng dài tối đa {VOICE_NAME_MAX_CHARS} ký tự")
    return name


def check_ref_text(value: str | None) -> str | None:
    """ref_text của form tải lên: rỗng là null, dài hơn 500 ký tự là 400 VALIDATION_ERROR."""
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if len(text) > VOICE_REF_TEXT_MAX_CHARS:
        raise ValueError(f"Lời của đoạn mẫu dài tối đa {VOICE_REF_TEXT_MAX_CHARS} ký tự")
    return text


# ---- Khai báo response nhị phân cho OpenAPI ----
def file_responses(
    *media_types: str, partial: bool = True, description: str = "Trả file"
) -> dict[int | str, dict[str, Any]]:
    """responses= cho endpoint trả file: 200 (và 206 khi hỗ trợ Range) với các Content-Type đã cho."""
    content = {media_type: {"schema": {"type": "string", "format": "binary"}} for media_type in media_types}
    result: dict[int | str, dict[str, Any]] = {200: {"description": description, "content": content}}
    if partial:
        result[206] = {"description": "Trả một phần theo header Range (Content-Range)", "content": content}
    return result
