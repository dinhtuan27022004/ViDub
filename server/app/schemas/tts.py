"""Schema của router tts: POST /tts/preview (Hợp đồng API, TTS và task lẻ).

Hai dạng body:
- nghe giọng thư viện: {"text", "voice_id", "seed"?, "adapter"?};
- nghe mẫu clone của nhân vật: {"text", "job_id", "speaker_id", "seed"?, "adapter"?}.
Gửi cả voice_id lẫn job_id, hoặc thiếu cả hai, là 400 VALIDATION_ERROR. Response 202 là `TaskAccepted`
(app.schemas.tasks).
"""

from __future__ import annotations

from pydantic import Field, field_validator, model_validator

from app.schemas.common import RequestModel

PREVIEW_MAX_CHARS = 200  # trùng Settings.PREVIEW_MAX_CHARS và limits.preview_max_chars của capabilities
SEED_MAX = 2**31 - 1


class TtsPreviewRequest(RequestModel):
    text: str = Field(
        description=f"Câu tiếng Việt tự nhập, 1 đến {PREVIEW_MAX_CHARS} ký tự (bỏ khoảng trắng đầu cuối)",
        examples=["Sao giờ anh mới tới?"],
    )
    voice_id: str | None = Field(
        default=None,
        description="Giọng có sẵn hoặc giọng của mình (dạng thứ nhất)",
        examples=["voice_3h8d1x7k"],
    )
    job_id: str | None = Field(
        default=None, description="Job của mình (dạng thứ hai, đi cùng speaker_id)", examples=[None]
    )
    speaker_id: str | None = Field(
        default=None, description="Nhân vật trong job, dùng mẫu refs/SPK_n.wav", examples=[None]
    )
    seed: int | None = Field(default=None, ge=0, le=SEED_MAX, examples=[42])
    adapter: str | None = Field(
        default=None,
        description="Adapter TTS trong GET /system/capabilities; mặc định options.tts.adapter của job (dạng "
        "thứ hai) hoặc adapter TTS mặc định của configs/pipeline.yaml (dạng thứ nhất)",
        examples=["indextts25_vi"],
    )

    @field_validator("text")
    @classmethod
    def _text(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("Câu nghe thử không được để trống")
        if len(text) > PREVIEW_MAX_CHARS:
            raise ValueError(f"Câu nghe thử dài tối đa {PREVIEW_MAX_CHARS} ký tự")
        return text

    @model_validator(mode="after")
    def _one_target(self) -> TtsPreviewRequest:
        if self.voice_id is not None and self.job_id is not None:
            raise ValueError("Chỉ gửi voice_id hoặc job_id cùng speaker_id, không gửi cả hai")
        if self.voice_id is None and self.job_id is None:
            raise ValueError("Cần voice_id, hoặc job_id cùng speaker_id")
        if self.job_id is not None and self.speaker_id is None:
            raise ValueError("Nghe thử theo nhân vật cần speaker_id")
        if self.voice_id is not None and self.speaker_id is not None:
            raise ValueError("speaker_id chỉ đi cùng job_id")
        return self
