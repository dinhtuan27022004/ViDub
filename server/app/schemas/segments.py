"""Schema của router segments (Hợp đồng API, mục Segments và Schema Segment) và response 202 của tác vụ lẻ.

- `Segment`: id (seg_00012), idx, start, end, duration (= end - start), speaker, speaker_source,
  speaker_confidence, speaker_reason, addressee, text, words, vi, vi_max_chars, vi_max_syllables,
  vi_min_syllables, asr_confidence, flags, vi_edited, timing_edited, translation {stale}, version, tts.
- flags không lưu thành cột (trừ address_mismatch, speaker_conflict) mà tính khi đọc: too_long (số âm tiết
  của vi lớn hơn vi_max_syllables, hoặc giọng vẫn dài hơn khe sau khi dùng hết ngân sách tăng tốc), too_short
  (số âm tiết nhỏ hơn vi_min_syllables), overlap (chồng thời gian với câu kề), low_confidence
  (asr_confidence < 0.6).
- Ngân sách độ dài tính bằng âm tiết (ADR 0993, 0998): vi_max_syllables là số âm tiết giọng TTS đọc hết trong
  thời gian nhân vật nói thật (mốc từng từ, bỏ khoảng lặng dài), theo nhịp nói của câu gốc khi diễn viên nói
  nhanh hơn giọng (tới 1,3 lần), không vượt floor(duration / sec_per_syllable);
  vi_min_syllables = max(1, ceil(options.translation.min_fill × số âm tiết đọc hết thời gian nói)); số âm tiết
  đếm sau khi đọc số, đơn vị, viết tắt thành chữ (dubcore.translate.budget.count_syllables).
  vi_max_chars = round(duration × options.translation.max_chars_per_second) giữ để tương thích.
- PATCH nhận vi và/hoặc keep_original cùng version (khoá lạc quan); lệch version thì 409 VERSION_CONFLICT
  với details.current là Segment hiện tại.
- keep_original (ADR 0997): câu không lời (tiếng hét, tiếng cười, cảm thán) không dịch, không lồng tiếng,
  video phát giọng gốc ở khoảng đó; vi là null, flags độ dài và xưng hô false; keep_original_by: rule | llm |
  user. Lọc `?flag=keep_original` trả các câu này.
- Người nói của câu (ADR 1017): speaker_source acoustic | llm | user (ai quyết), speaker_confidence (độ
  tin 0..1), speaker_reason (lý do ngắn của LLM); flags.speaker_conflict khi model âm học chắc nhưng LLM
  đọc kịch bản cho là người khác (giữ âm học, cần người dùng duyệt); người dùng đổi người nói thì
  speaker_source user và cờ bỏ. Lọc `?flag=speaker_conflict`.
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
SegmentFlagName = Literal[
    "too_long",
    "too_short",
    "overlap",
    "low_confidence",
    "address_mismatch",
    "voice_mismatch",
    "speaker_conflict",
]
# Bộ lọc ?flag= của danh sách câu: các cờ cộng keep_original (câu giữ tiếng gốc).
SegmentFilterName = Literal[
    "too_long",
    "too_short",
    "overlap",
    "low_confidence",
    "address_mismatch",
    "voice_mismatch",
    "speaker_conflict",
    "keep_original",
]
KeepOriginalBy = Literal["rule", "llm", "user"]
SpeakerSource = Literal["acoustic", "llm", "user"]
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
    too_short: bool = Field(
        default=False, description="Lời Việt ít âm tiết hơn vi_min_syllables: ngắn hơn nhiều so với câu gốc"
    )
    overlap: bool
    low_confidence: bool
    address_mismatch: bool = Field(
        description="Hậu kiểm xưng hô sau dịch báo lệch; trang hiện “Cần kiểm tra”"
    )
    voice_mismatch: bool = Field(
        default=False,
        description="Máy nghe lại giọng Việt thấy vẫn đọc chưa khớp lời sau khi sinh lại (tts.verify.ok "
        "false, docs/adr/1014); false khi giọng đã cũ (tts.stale)",
    )
    speaker_conflict: bool = Field(
        default=False,
        description="Model âm học chắc nhưng LLM đọc kịch bản cho là người khác: giữ âm học, cần người dùng "
        "duyệt (docs/adr/1017); false khi người dùng đã chọn người nói hoặc câu giữ tiếng gốc",
    )


ReviewCategory = Literal["meaning", "address", "omission", "terminology", "naturalness"]
ReviewRejectReason = Literal["too_long", "too_short", "address", "glossary"]


class SegmentReview(ApiModel):
    """Đề nghị sửa của lượt LLM soát bản dịch (docs/adr/1012)."""

    category: ReviewCategory = Field(
        description="Sai nghĩa, sai xưng hô, sót ý, tên riêng hay thuật ngữ, chưa tự nhiên"
    )
    applied: bool = Field(description="true: máy đã thay lời Việt; false: chỉ gợi ý vì bản sửa vi phạm luật")
    previous_vi: str | None = Field(default=None, description="Lời Việt trước khi máy sửa (khi applied)")
    suggested_vi: str | None = Field(default=None, description="Bản sửa máy gợi ý (khi không applied)")
    reject_reason: ReviewRejectReason | None = Field(default=None)
    note: str | None = Field(default=None, description="Lý do ngắn của LLM")


class SegmentTranslation(ApiModel):
    stale: bool = Field(description="true khi từ gọi hoặc tự xưng của cặp đổi sau khi dịch")
    reviewed: bool = Field(default=False, description="LLM đã soát câu này sau khi dịch (docs/adr/1012)")
    review: SegmentReview | None = Field(default=None, description="null khi LLM không đề nghị sửa gì")


class SegmentTtsVerify(ApiModel):
    """Kết quả máy nghe lại giọng Việt của lần sinh được giữ (docs/adr/1014)."""

    ok: bool
    cer: float = Field(ge=0, description="Tỉ lệ ký tự sai so với lời Việt đã chuẩn hoá")
    asr_text: str | None = Field(default=None, description="Câu máy nghe được")
    attempts: int = Field(ge=1, description="Số lần sinh đã chấm")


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
    verify: SegmentTtsVerify | None = Field(default=None, description="null khi chưa nghe lại")


class Segment(ApiModel):
    """Một câu thoại."""

    id: SegmentApiId
    idx: int = Field(ge=1, examples=[12])
    start: MediaTime = Field(ge=0)
    end: MediaTime
    duration: MediaTime = Field(description="end - start")
    speaker: str | None = Field(description="ID nhân vật, null trước diarize", examples=["spk_0"])
    speaker_source: SpeakerSource | None = Field(
        default=None,
        description="Ai quyết người nói: acoustic (model âm học), llm (LLM đọc kịch bản), user (người dùng); "
        "null khi chưa biết (docs/adr/1017)",
    )
    speaker_confidence: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="Độ tin của người nói đã gán; null khi chưa biết hoặc người dùng đã chọn",
    )
    speaker_reason: str | None = Field(
        default=None,
        description="Lý do ngắn của LLM khi đổi người nói hoặc khi mâu thuẫn với âm học",
        examples=["Câu đáp lời Lão Trương ở câu trước"],
    )
    addressee: str | None = Field(
        description='Người nghe: speaker_id hoặc "all", null trước speakers/confirm', examples=["spk_1"]
    )
    text: str = Field(examples=["你怎么现在才来？"])
    words: list[Word]
    vi: str | None = Field(
        description="Lời tiếng Việt, null trước translate", examples=["Sao giờ anh mới tới?"]
    )
    vi_max_chars: int = Field(ge=0, description="round(duration × max_chars_per_second)", examples=[46])
    vi_max_syllables: int = Field(
        ge=1,
        description="Số âm tiết tối đa: giọng TTS đọc hết trong thời gian nhân vật nói thật, theo nhịp câu "
        "gốc (ADR 0998), không vượt floor(duration / sec_per_syllable)",
        examples=[11],
    )
    vi_min_syllables: int = Field(
        ge=1,
        description="Số âm tiết nên có tối thiểu: ceil(min_fill × số âm tiết đọc hết thời gian nói thật)",
        examples=[8],
    )
    asr_confidence: float | None = Field(ge=0, le=1, examples=[0.87])
    flags: SegmentFlags
    vi_edited: bool = Field(description="true khi người dùng đã sửa vi")
    timing_edited: bool = Field(description="Luôn false: không có endpoint sửa mốc thời gian")
    translation: SegmentTranslation
    version: int = Field(ge=1, description="Khoá lạc quan, tăng ở mọi lần ghi", examples=[3])
    tts: SegmentTts | None
    keep_original: bool = Field(
        default=False,
        description=(
            "Câu không lời (tiếng hét, tiếng cười, cảm thán): không dịch, không lồng tiếng, video giữ giọng "
            "gốc ở khoảng này; vi là null (ADR 0997)"
        ),
    )
    keep_original_by: KeepOriginalBy | None = Field(
        default=None,
        description="Ai quyết định giữ tiếng gốc: rule (luật), llm (mô hình dịch), user (người dùng); null "
        "khi chưa",
    )


class SegmentList(ApiModel):
    """GET /jobs/{job_id}/segments: sắp theo start tăng dần, mặc định trả hết tới 1000 câu."""

    items: list[Segment]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total: int = Field(ge=0)


class SegmentPatch(RequestModel):
    """PATCH nhận vi và/hoặc keep_original cùng version; gửi trường khác (text, start, end, speaker, words) là
    400. keep_original=true xoá vi (câu không lời giữ tiếng gốc) nên không gửi kèm vi; keep_original=false đưa
    câu về dịch bình thường (kèm vi nếu người dùng đã gõ, không thì vi null và câu cần dịch lại)."""

    vi: Annotated[str, StringConstraints(max_length=1000)] | None = Field(
        default=None, examples=["Sao giờ này anh mới tới?"]
    )
    keep_original: bool | None = Field(
        default=None, description="true: giữ tiếng gốc, không dịch, không lồng tiếng câu này (ADR 0997)"
    )
    version: int = Field(ge=1, description="Version đã đọc", examples=[3])

    @model_validator(mode="after")
    def _one_field(self) -> SegmentPatch:
        if self.vi is None and self.keep_original is None:
            raise ValueError("cần vi hoặc keep_original")
        if self.keep_original is True and self.vi is not None and self.vi.strip():
            raise ValueError("câu giữ tiếng gốc không có lời tiếng Việt")
        return self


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
