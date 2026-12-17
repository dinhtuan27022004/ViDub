"""Schema của router jobs (Hợp đồng API, mục Jobs, Schema Job, Tiến độ, Hàng đợi, Tiền và credit).

- `JobOptions`: schema tuỳ chọn chung cho POST /jobs, cột jobs.options và job.json; luôn đủ trường (API điền
  mặc định, kể cả tts.adapter và translation.adapter lấy từ configs/pipeline.yaml lúc tạo job).
- `JobOptionsInput`: tuỳ chọn gửi lên (POST /jobs, rerun). Mọi trường đều tuỳ chọn; trường
  không gửi lấy mặc định (tạo job) hoặc giữ giá trị cũ (rerun gộp sâu). Phân biệt "không gửi" với null bằng
  `model_dump(exclude_unset=True)` (ví dụ diarize.max_speakers null là bỏ giới hạn).
- `JobDetail`: GET /jobs/{job_id}, POST /jobs (201); stages luôn đủ 7 phần tử theo
  thứ tự extract, separate, asr, diarize, translate, tts, mix.
- `JobListItem`: bản rút gọn không có stages và options.
- `JobFile*`: tài liệu job.json của GET /jobs/{job_id}/export (nhãn SPK_n, id câu là số, đường dẫn tương đối).
- `JobMetrics`: GET /jobs/{job_id}/metrics; nhóm chưa có dữ liệu trả null.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.core.enums import BillingKind, BillingStatus, JobStatus, SourceLang, StageName, StageStatus
from app.schemas.common import ApiModel, ApiWarning, Credits, MediaTime, RequestModel, UtcDateTime
from app.schemas.speakers import AddressMatrixBrief, SpeakerRelation, VoiceModeValue

# ---- Kiểu dùng chung ----
AdapterName = Annotated[
    str,
    Field(
        pattern=r"^[A-Za-z0-9_.-]+$",
        max_length=64,
        description="Tên adapter trong registry (xem GET /system/capabilities)",
    ),
]
DefaultVoice = Annotated[
    str,
    Field(
        pattern=r"^(clone|voice_[0-9a-hjkmnp-tv-z]{8})$",
        description='"clone" hoặc một voice_id: giọng ban đầu của mọi nhân vật',
        examples=["clone"],
    ),
]
DurationMode = Literal[1, 2, 3]
JobSort = Literal["newest", "oldest", "title", "longest"]

# Giá trị mặc định của options (Hợp đồng API, Schema Job). Adapter mặc định không ghi cứng ở đây: API điền
# từ configs/pipeline.yaml lúc tạo job.
DEFAULT_SOURCE_LANG = SourceLang.AUTO
DEFAULT_MAX_CHARS_PER_SECOND = 17.0
DEFAULT_DURATION_MODE: DurationMode = 2
DEFAULT_VOICE = "clone"
DEFAULT_DUCKING_DB = -12.0
DEFAULT_MAX_ATEMPO = 1.3


# ---- options ----
class GlossaryEntry(BaseModel):
    """Một mục bảng thuật ngữ: từ gốc và cách dịch cố định."""

    model_config = ConfigDict(extra="forbid")

    src: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] = Field(
        examples=["老张"]
    )
    vi: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = Field(
        examples=["Lão Trương"]
    )


class DiarizeOptions(ApiModel):
    enabled: bool = Field(description="false: chế độ một người, mọi câu thuộc SPK_0")
    min_speakers: int | None = Field(ge=1)
    max_speakers: int | None = Field(ge=1)


class TranslationOptions(ApiModel):
    adapter: str = Field(examples=["qwen25_hf"])
    max_chars_per_second: float = Field(gt=0, examples=[17])
    min_fill: float = Field(
        default=0.85,
        gt=0,
        le=1,
        description="vi_min_syllables = max(1, ceil(min_fill × vi_max_syllables)): câu dịch nên lấp khoảng "
        "thời gian câu gốc (ADR 0993; mặc định 0,85, ADR 1008)",
        examples=[0.85],
    )
    glossary: list[GlossaryEntry]


class TtsOptions(ApiModel):
    adapter: str = Field(examples=["indextts25_vi"])
    duration_mode: DurationMode = Field(
        description="1 regenerate, 2 điều khiển gốc của adapter (mặc định), 3 embedding thời lượng"
    )
    default_voice: str = Field(examples=["clone"])


class MixOptions(ApiModel):
    ducking_db: float = Field(le=0, examples=[-12])
    max_atempo: float = Field(ge=1.0, le=2.0, examples=[1.3])
    burn_subtitles: bool


class JobOptions(ApiModel):
    """Tuỳ chọn đầy đủ đã lưu của job (lượt hiện tại)."""

    source_lang: SourceLang
    diarize: DiarizeOptions
    translation: TranslationOptions
    tts: TtsOptions
    mix: MixOptions


class DiarizeOptionsInput(RequestModel):
    enabled: bool | None = None
    min_speakers: int | None = Field(default=None, ge=1, le=20)
    max_speakers: int | None = Field(default=None, ge=1, le=20)

    @model_validator(mode="after")
    def _check_range(self) -> DiarizeOptionsInput:
        if "enabled" in self.model_fields_set and self.enabled is None:
            raise ValueError("enabled phải là true hoặc false")
        if (
            self.min_speakers is not None
            and self.max_speakers is not None
            and self.min_speakers > self.max_speakers
        ):
            raise ValueError("min_speakers không được lớn hơn max_speakers")
        return self


class TranslationOptionsInput(RequestModel):
    adapter: AdapterName | None = Field(default=None, examples=["qwen25_hf"])
    max_chars_per_second: float | None = Field(default=None, gt=0, le=50)
    min_fill: float | None = Field(default=None, gt=0, le=1)
    glossary: list[GlossaryEntry] | None = Field(default=None, max_length=500)


class TtsOptionsInput(RequestModel):
    adapter: AdapterName | None = Field(default=None, examples=["f5tts_vi"])
    duration_mode: DurationMode | None = None
    default_voice: DefaultVoice | None = None


class MixOptionsInput(RequestModel):
    ducking_db: float | None = Field(default=None, ge=-60, le=0)
    max_atempo: float | None = Field(default=None, ge=1.0, le=2.0)
    burn_subtitles: bool | None = None


class JobOptionsInput(RequestModel):
    """Tuỳ chọn gửi lên; trường nào thiếu thì lấy mặc định (tạo job) hoặc giữ nguyên (rerun gộp sâu).

    Kiểm ở tầng xử lý (422 INVALID_OPTIONS, details.field): adapter không có trong capabilities.adapters hoặc
    available=false; duration_mode không thuộc duration_modes của adapter TTS đã chọn. Sai kiểu hay giá trị
    ngoài enum (ví dụ source_lang "ja") cũng trả 422 INVALID_OPTIONS vì options là chuỗi JSON trong form.
    """

    source_lang: SourceLang | None = None
    diarize: DiarizeOptionsInput | None = None
    translation: TranslationOptionsInput | None = None
    tts: TtsOptionsInput | None = None
    mix: MixOptionsInput | None = None


# ---- Khâu, billing, ma trận ----
class StageError(ApiModel):
    """Lỗi của khâu (mã lỗi khâu), cũng là jobs.error với details.stage."""

    code: str = Field(examples=["TTS_FAILED"])
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class JobStageOut(ApiModel):
    name: StageName
    status: StageStatus
    progress: float = Field(ge=0, le=1)
    started_at: UtcDateTime | None
    finished_at: UtcDateTime | None
    elapsed_sec: MediaTime | None = Field(description="Khâu đang chạy: thời gian đã chạy tới lúc đọc")
    message: str | None = Field(examples=["Đã nhận dạng 131/312 giây âm thanh"])
    error: StageError | None


class JobBilling(ApiModel):
    """Credit của lượt hiện tại."""

    kind: BillingKind
    status: BillingStatus
    credits: Credits
    run_no: int = Field(ge=1)
    hold_id: str | None = Field(
        description="null khi lượt miễn phí hoặc job miễn tính", examples=["hld_2m7q4w9c"]
    )


class JobInputInfo(ApiModel):
    filename: str = Field(examples=["phim_mau_01.mp4"])
    size_bytes: int = Field(ge=0, examples=[48211967])
    duration: MediaTime | None = Field(examples=[312.48])


class JobCounts(ApiModel):
    segments: int = Field(ge=0)
    speakers: int = Field(ge=0)


class StoryCharacter(ApiModel):
    """Một nhân vật máy hiểu được từ kịch bản (docs/adr/1011)."""

    name: str | None = Field(default=None, description="Tên như được gọi trong lời thoại")
    gender: str | None = Field(default=None, description="male, female; suy từ ngữ cảnh")
    age_group: str | None = Field(
        default=None, description="child, teen, young_adult, adult, middle_aged, elderly"
    )
    role: str | None = None
    description: str | None = None


class StoryRelation(ApiModel):
    """Quan hệ và vai vế giữa hai nhân vật (docs/adr/1011)."""

    a: str = Field(examples=["spk_0"])
    b: str = Field(examples=["spk_1"])
    type: str | None = Field(
        default=None,
        description="family, work, teacher_student, friends, romantic, hostile, strangers, other",
    )
    detail: str | None = None
    senior: str | None = Field(default=None, description="Người vai trên; null là ngang hàng hay chưa rõ")
    formality: str | None = None
    a_calls_b: str | None = None
    b_calls_a: str | None = None
    a_self: str | None = None
    b_self: str | None = None


class JobStory(ApiModel):
    """Máy đọc hiểu kịch bản (docs/adr/1011): tóm tắt, bối cảnh, nhân vật và vai vế."""

    summary: str | None = None
    setting: str | None = None
    genre: str | None = None
    era: str | None = Field(default=None, description="ancient, early_modern, modern, future, fantasy")
    tone: str | None = Field(default=None, description="formal, neutral, informal")
    address_style: str | None = None
    characters: dict[str, StoryCharacter] = Field(default_factory=dict, description="Theo speaker_id")
    relations: list[StoryRelation] = Field(default_factory=list)


class SpeechSpan(ApiModel):
    start: float = Field(ge=0)
    end: float = Field(ge=0)


class JobDetail(ApiModel):
    """Chi tiết job (GET /jobs/{job_id}); POST /jobs trả cùng dạng."""

    id: str = Field(examples=["job_7k2m9qxa"])
    title: str = Field(description="Mặc định là tên file gốc bỏ đuôi", examples=["phim_mau_01"])
    owner_id: str = Field(examples=["usr_4k8m2q7x"])
    status: JobStatus
    current_stage: StageName | None = Field(description="Khâu đang chạy hoặc chờ chạy khi job running")
    progress: float = Field(ge=0, le=1, examples=[0.23])
    queue_position: int | None = Field(ge=1, description="Thứ tự trong các job queued và running, từ 1")
    cancel_requested: bool
    detected_lang: str | None = Field(
        description="Mã ngôn ngữ whisper, null tới khi asr xong", examples=["zh"]
    )
    detected_lang_prob: float | None = Field(ge=0, le=1)
    run_no: int = Field(ge=1)
    outputs_stale: bool
    pause_reason: Literal["tts_unavailable", "segments_bad_time", "speakers_without_voice"] | None = Field(
        description=(
            "Job dừng ở awaiting_review vì chưa lồng tiếng tiếp được (docs/adr/1010): adapter TTS chưa sẵn "
            "sàng, có câu sai thời gian, hoặc nhân vật chưa có giọng. null khi job không dừng vì lý do này"
        )
    )
    has_video: bool
    is_sample: bool
    archived: bool
    options: JobOptions
    input: JobInputInfo
    counts: JobCounts
    address_matrix: AddressMatrixBrief | None = Field(description="null trước khi khâu translate tự gợi ý")
    story: JobStory | None = Field(
        default=None, description="Máy đọc hiểu kịch bản và vai vế (docs/adr/1011); null khi chưa đọc"
    )
    uncovered_speech: list[SpeechSpan] = Field(
        default_factory=list,
        description="Đoạn có tiếng người mà máy chưa nhận ra lời (docs/adr/1013); video phát tiếng gốc ở đó",
    )
    stages: list[JobStageOut] = Field(min_length=7, max_length=7)
    billing: JobBilling | None = Field(description="Credit của lượt hiện tại")
    credits_spent: Credits = Field(description="Tổng các khoản đã trừ của video")
    error: StageError | None = Field(description="Lỗi khâu khi job failed, details.stage là khâu lỗi")
    thumbnail_url: str | None = Field(examples=["/api/v1/jobs/job_7k2m9qxa/outputs/thumbnail"])
    created_at: UtcDateTime
    started_at: UtcDateTime | None
    finished_at: UtcDateTime | None
    updated_at: UtcDateTime


# ---- GET /jobs ----
class JobListItem(ApiModel):
    id: str = Field(examples=["job_7k2m9qxa"])
    title: str
    status: JobStatus
    current_stage: StageName | None
    progress: float = Field(ge=0, le=1)
    queue_position: int | None = Field(ge=1)
    source_lang: SourceLang
    detected_lang: str | None
    duration: MediaTime | None
    has_video: bool
    is_sample: bool
    archived: bool
    outputs_stale: bool
    error_code: str | None = Field(description="jobs.error.code khi job failed")
    billing: JobBilling | None
    credits_spent: Credits
    thumbnail_url: str | None
    created_at: UtcDateTime
    updated_at: UtcDateTime


class JobStatusCounts(ApiModel):
    """Số job của người gọi theo từng trạng thái, không phụ thuộc bộ lọc và trang."""

    queued: int = Field(ge=0)
    running: int = Field(ge=0)
    awaiting_speakers: int = Field(ge=0)
    awaiting_review: int = Field(ge=0)
    completed: int = Field(ge=0)
    failed: int = Field(ge=0)
    cancelled: int = Field(ge=0)


class JobListResponse(ApiModel):
    items: list[JobListItem]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total: int = Field(ge=0)
    status_counts: JobStatusCounts


# ---- POST /jobs/{job_id}/cancel ----
class CancelResponse(ApiModel):
    """200 (huỷ ngay, kèm billing) hoặc 202 (job running, đã ghi cancel_requested, không có billing)."""

    id: str = Field(examples=["job_7k2m9qxa"])
    status: JobStatus
    cancel_requested: bool
    billing: JobBilling | None = Field(default=None, description="Chỉ có khi huỷ ngay (200)")


# ---- POST /jobs/{job_id}/rerun ----
class RerunRequest(RequestModel):
    """Mặc định: from_stage null, only_stale false, keep_manual_edits true, options {}."""

    from_stage: StageName | None = Field(
        default=None, description="null: chạy từ khâu failed hoặc pending đầu tiên"
    )
    only_stale: bool = Field(default=False, description="Chỉ hợp lệ khi from_stage là tts")
    keep_manual_edits: bool = Field(
        default=True, description="Giữ vi của câu vi_edited khi chạy lại translate"
    )
    expected_credits: int | None = Field(
        default=None, ge=0, description="Số credit trang đã báo cho người dùng"
    )
    options: JobOptionsInput = Field(default_factory=JobOptionsInput, description="Gộp sâu vào options cũ")


class RerunResponse(ApiModel):
    id: str = Field(examples=["job_7k2m9qxa"])
    status: Literal[JobStatus.QUEUED] = JobStatus.QUEUED
    from_stage: StageName = Field(description="Khâu chạy lại đầu tiên (đã quy đổi khi gửi null)")
    reset_stages: list[StageName] = Field(examples=[["tts", "mix"]])
    stale_segments: int = Field(
        ge=0, description="Số câu sẽ sinh lại giọng (0 khi from_stage không phải tts)"
    )
    queue_position: int | None = Field(ge=1)
    run_no: int = Field(ge=1)
    tts_adapter: str = Field(examples=["f5tts_vi"])
    billing: JobBilling | None


# ---- POST /jobs/{job_id}/approve ----
class ApproveRequest(RequestModel):
    """Body tuỳ chọn; note chỉ lưu vào job_events để lưu vết (gọi bằng script)."""

    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = Field(
        default=None, examples=["Đã sửa 6 câu dịch, gán giọng thư viện cho Nhân vật 2"]
    )


class ApproveSummary(ApiModel):
    segments: int = Field(ge=0)
    vi_edited_segments: int = Field(ge=0)
    speakers: int = Field(ge=0)
    speakers_using_clone: int = Field(ge=0)
    speakers_using_clone_per_line: int = Field(ge=0)
    speakers_using_voice: int = Field(ge=0)


class ApproveResponse(ApiModel):
    id: str = Field(examples=["job_7k2m9qxa"])
    status: Literal[JobStatus.QUEUED] = JobStatus.QUEUED
    next_stage: Literal[StageName.TTS] = StageName.TTS
    summary: ApproveSummary
    warnings: list[ApiWarning] = Field(description="VI_TOO_LONG cho câu có vi dài hơn vi_max_chars")


# ---- GET /jobs/{job_id}/export (job.json) ----
class JobFileModel(BaseModel):
    """Object của job.json: cho phép trường lạ (khâu đọc file phải bỏ qua trường lạ)."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)


class JobFileSpeaker(JobFileModel):
    name: str | None
    relation: SpeakerRelation | None
    ref_audio: str | None = Field(examples=["refs/SPK_0.wav"])
    voice_mode: VoiceModeValue
    voice_id: str | None


class JobFileAddressCell(JobFileModel):
    from_: str = Field(alias="from", examples=["SPK_0"])
    to: str = Field(examples=["SPK_1"])
    term: str | None
    suggested_term: str | None
    edited: bool
    line_count: int = Field(ge=0)


class JobFileAddressMatrix(JobFileModel):
    version: int = Field(ge=1)
    approved_version: int | None
    self_terms: dict[str, str] = Field(examples=[{"SPK_0": "tôi"}])
    cells: list[JobFileAddressCell]


class JobFileWord(JobFileModel):
    w: str
    start: float
    end: float


class JobFileTranslation(JobFileModel):
    stale: bool


class JobFileSegmentTts(JobFileModel):
    audio: str = Field(examples=["tts/12.wav"])
    duration: float | None
    target_duration: float | None
    duration_mode: DurationMode | None
    speed: float | None
    hash: str | None = Field(examples=["5d41a9c27e3b8f06"])


class JobFileSegment(JobFileModel):
    id: int = Field(ge=1, description="idx của câu (seg_00012 ứng với 12)", examples=[12])
    start: float
    end: float
    speaker: str | None = Field(examples=["SPK_0"])
    addressee: str | None = Field(description='Nhãn SPK_n hoặc "all"', examples=["SPK_1"])
    text: str
    words: list[JobFileWord]
    vi: str | None
    vi_edited: bool
    vi_max_chars: int | None
    vi_max_syllables: int | None = Field(default=None, description="Số âm tiết tối đa (ADR 0993)")
    vi_min_syllables: int | None = Field(default=None, description="Số âm tiết nên có tối thiểu")
    address_mismatch: bool
    translation: JobFileTranslation
    tts_stale: bool
    tts: JobFileSegmentTts | None


class JobFileDocument(JobFileModel):
    """job.json dựng từ CSDL lúc gọi, theo schemas/job.schema.json; mọi đường dẫn tương đối với thư mục
    job."""

    schema_version: str = Field(examples=["1.0"])
    job_id: str = Field(examples=["job_7k2m9qxa"])
    video: str = Field(examples=["input/source.mp4"])
    source_lang: str = Field(examples=["zh"])
    background: str | None = Field(examples=["stems/bgm.wav"])
    options: JobOptions
    speakers: dict[str, JobFileSpeaker] = Field(description="Khoá là nhãn SPK_n")
    address_matrix: JobFileAddressMatrix | None
    segments: list[JobFileSegment]


# ---- GET /jobs/{job_id}/metrics ----
class StageTimes(ApiModel):
    """Giây chạy của từng khâu (elapsed_sec), null khi khâu chưa chạy hoặc bị bỏ qua."""

    extract: float | None
    separate: float | None
    asr: float | None
    diarize: float | None
    translate: float | None
    tts: float | None
    mix: float | None


class DurationMetrics(ApiModel):
    mean_abs_error: float | None
    p95_abs_error: float | None
    within_10_percent: float | None
    max_atempo: float | None
    max_total_speedup: float | None
    atempo_applied: int | None
    over_max_atempo: float | None
    overflow_sec_mean: float | None
    atempo_slowed: int | None = Field(default=None, description="Số câu được đọc chậm lại cho vừa đoạn nói gốc")
    end_error_mean: float | None = Field(
        default=None, description="Trung bình lệch chỗ dứt giọng Việt so với câu gốc (giây, âm là dứt sớm)"
    )
    end_error_abs_mean: float | None = Field(default=None, description="Trung bình trị tuyệt đối lệch chỗ dứt")
    end_within_200ms: float | None = Field(default=None, description="Tỉ lệ câu dứt lệch không quá 0,2 giây")


class SpeedMetrics(ApiModel):
    min: float | None
    max: float | None
    mean: float | None


class LoudnessMetrics(ApiModel):
    target_lufs: float | None
    integrated_lufs: float | None


class MeanMetric(ApiModel):
    mean: float | None


class SpeakerSimilarityMetrics(ApiModel):
    mean: float | None
    by_speaker: dict[str, float] = Field(description="Khoá là speaker_id", examples=[{"spk_0": 0.66}])


class AddressMetrics(ApiModel):
    term_adherence: float | None
    mismatch_segments: int | None


class JobMetrics(ApiModel):
    job_id: str = Field(examples=["job_7k2m9qxa"])
    run_no: int = Field(ge=1)
    tts_adapter: str = Field(examples=["indextts25_vi"])
    system: str = Field(description="Khoá <adapter>_m<mức>", examples=["indextts25_vi_m2"])
    segments: int | None = Field(ge=0)
    stages: StageTimes
    duration: DurationMetrics | None
    speed: SpeedMetrics | None
    loudness: LoudnessMetrics | None
    utmos: MeanMetric | None
    speaker_similarity: SpeakerSimilarityMetrics | None
    cer_vi: MeanMetric | None
    address: AddressMetrics | None
    computed_at: UtcDateTime | None = Field(
        description="Lúc ghi chỉ số, null khi lượt chưa có dòng job_metrics"
    )


# ---- Tài liệu OpenAPI cho body đọc bằng Request (endpoint tự phân tích body, xem router jobs, speakers) ----
def inline_json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """JSON Schema của model với mọi $ref nội bộ ($defs) được thay bằng nội dung, để nhúng vào openapi_extra
    mà không phụ thuộc tên component do FastAPI đặt."""
    schema = model.model_json_schema()
    defs: dict[str, Any] = schema.pop("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/$defs/"):
                rest = {key: value for key, value in node.items() if key != "$ref"}
                return {**resolve(defs[ref.removeprefix("#/$defs/")]), **resolve(rest)}
            return {key: resolve(value) for key, value in node.items()}
        if isinstance(node, list):
            return [resolve(item) for item in node]
        return node

    return resolve(schema)


_OPTIONS_SCHEMA = inline_json_schema(JobOptionsInput)
JOB_CREATE_MULTIPART: dict[str, Any] = {
    "required": True,
    "content": {
        "multipart/form-data": {
            "schema": {
                "type": "object",
                "required": ["file"],
                "properties": {
                    "file": {
                        "type": "string",
                        "format": "binary",
                        "description": "Video mp4, mkv, mov hoặc webm, tối đa 2048 MB và 1800 giây",
                    },
                    "expected_credits": {
                        "type": "integer",
                        "minimum": 0,
                        "description": "Số credit trang đã báo cho người dùng (tuỳ chọn)",
                    },
                    "options": {
                        **_OPTIONS_SCHEMA,
                        "description": "Chuỗi JSON, trường nào thiếu lấy mặc định",
                    },
                },
            },
            "encoding": {"options": {"contentType": "application/json"}},
        }
    },
}
