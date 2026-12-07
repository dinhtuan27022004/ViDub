"""Models SQLAlchemy của đủ 23 bảng (Thiết kế hệ thống, mục Cơ sở dữ liệu).

Bảng: jobs, job_stages, segments, speakers, job_address_matrix, voices, outputs, tasks, job_events,
job_metrics, mos_sets, mos_items, mos_sessions, mos_ratings, users, login_attempts, auth_tokens,
credit_ledger, credit_holds, credit_packs, pricing_settings, orders, admin_audit_log.

Quy ước:
- Lược đồ do alembic tạo (server/alembic/versions); models phải khớp migration, test_migrations kiểm bằng
  alembic compare_metadata và so CHECK trong CSDL với app.core.enums.
- Enum là TEXT + CHECK có tên (ADR 0200). Cột bổ sung so với kế hoạch ghi trong ADR 0201.
- Cột JSONB không tự theo dõi sửa tại chỗ: gán lại cả giá trị (job.options = {...}) hoặc gọi
  sqlalchemy.orm.attributes.flag_modified(obj, "options").
- Chỉ orchestrator đổi jobs.status; chỉ CreditService ghi credit_ledger, credit_holds, users.balance.
- credit_ledger, admin_audit_log, pricing_settings chỉ thêm dòng (role dub_app không có UPDATE, DELETE,
  cộng trigger chặn).
- Đường dẫn file trong cột luôn tương đối (với thư mục job, hoặc với DUB_DATA_DIR), xem app.core.storage.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, ClassVar

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Sequence,
    SmallInteger,
    UniqueConstraint,
    false,
    func,
    true,
)
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, MappedColumn, mapped_column, relationship

from app.core.enums import (
    PERSISTED_EVENT_TYPES,
    BillingKind,
    Gender,
    HoldPurpose,
    HoldStatus,
    InputExt,
    JobStatus,
    KeepOriginalBy,
    LedgerType,
    LoginScope,
    MatrixStatus,
    MosSetStatus,
    NewVoicePolicy,
    OrderMethod,
    OrderStatus,
    OutputKind,
    PaymentEventResult,
    PaymentProviderName,
    RefSource,
    SettledReason,
    SourceLang,
    SpeakerSource,
    StageName,
    StageQueue,
    StageStatus,
    TaskAction,
    TaskStatus,
    TokenPurpose,
    TtsStatus,
    UserRole,
    UserStatus,
    VoiceMode,
    VoiceSourceType,
)
from app.db.base import Base, check_in
from app.ids import IdPrefix

# Sequence không gắn với cột khoá chính (tạo trong migration GĐ2).
CREDIT_LEDGER_SEQ = Sequence("credit_ledger_seq_seq", metadata=Base.metadata)
ORDER_CODE_SEQ = Sequence("order_code_seq", start=10001, metadata=Base.metadata)

_EMPTY_JSON_ARRAY = sql_text("'[]'::jsonb")
_EMPTY_JSON_OBJECT = sql_text("'{}'::jsonb")


def _created_at() -> MappedColumn[datetime]:
    return mapped_column(server_default=func.now())


def _updated_at() -> MappedColumn[datetime]:
    return mapped_column(server_default=func.now(), onupdate=func.now())


# =====================================================================================================
# Tài khoản (GĐ1)
# =====================================================================================================
class User(Base):
    """Tài khoản: role user hoặc admin, status active hoặc locked. Không xoá dòng (sổ và đơn tham chiếu)."""

    __tablename__ = "users"
    __id_prefix__: ClassVar[IdPrefix] = IdPrefix.USER

    id: Mapped[str] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    display_name: Mapped[str]
    password_hash: Mapped[str | None]
    role: Mapped[str]
    status: Mapped[str]
    balance: Mapped[int] = mapped_column(server_default=sql_text("0"))
    session_version: Mapped[int] = mapped_column(server_default=sql_text("1"))
    email_verified_at: Mapped[datetime | None]
    locked_at: Mapped[datetime | None]
    locked_reason: Mapped[str | None]
    locked_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    totp_secret_enc: Mapped[str | None]
    last_active_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        check_in("role", UserRole, "role"),
        check_in("status", UserStatus, "status"),
        CheckConstraint("balance >= 0", name="balance_non_negative"),
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        CheckConstraint("char_length(display_name) BETWEEN 1 AND 60", name="display_name_length"),
    )

    @property
    def is_admin(self) -> bool:
        return self.role == UserRole.ADMIN

    @property
    def is_locked(self) -> bool:
        return self.status == UserStatus.LOCKED


class LoginAttempt(Base):
    """Mỗi lần đăng nhập (đúng hoặc sai) ở khu user hoặc admin; dòng cũ hơn 30 ngày xoá khi API khởi động."""

    __tablename__ = "login_attempts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    email: Mapped[str]
    scope: Mapped[str]
    ip: Mapped[str]
    ok: Mapped[bool]
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (check_in("scope", LoginScope, "scope"),)


Index(
    "ix_login_attempts_email_scope_created_at",
    LoginAttempt.email,
    LoginAttempt.scope,
    LoginAttempt.created_at.desc(),
)


class AuthToken(Base):
    """Token đặt lại mật khẩu (30 phút) hoặc xác minh email (24 giờ), lưu dạng băm (GĐ3)."""

    __tablename__ = "auth_tokens"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    purpose: Mapped[str]
    token_hash: Mapped[str] = mapped_column(unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        check_in("purpose", TokenPurpose, "purpose"),
        Index("ix_auth_tokens_user_id_purpose", "user_id", "purpose"),
    )


# =====================================================================================================
# Job và pipeline
# =====================================================================================================
class Job(Base):
    """Một video lồng tiếng. Chỉ orchestrator đổi status (SELECT ... FOR UPDATE)."""

    __tablename__ = "jobs"
    __id_prefix__: ClassVar[IdPrefix] = IdPrefix.JOB

    id: Mapped[str] = mapped_column(primary_key=True)
    title: Mapped[str]
    status: Mapped[str]
    current_stage: Mapped[str | None]
    source_lang: Mapped[str]
    detected_lang: Mapped[str | None]
    detected_lang_prob: Mapped[float | None]
    options: Mapped[dict[str, Any]]
    input_filename: Mapped[str]
    input_ext: Mapped[str]
    sample_id: Mapped[str | None]
    duration: Mapped[float | None]
    has_video: Mapped[bool] = mapped_column(server_default=true())
    media_info: Mapped[dict[str, Any] | None]
    progress: Mapped[float] = mapped_column(server_default=sql_text("0"))
    error: Mapped[dict[str, Any] | None]
    cancel_requested: Mapped[bool] = mapped_column(server_default=false())
    data_version: Mapped[int] = mapped_column(server_default=sql_text("0"))
    json_version: Mapped[int] = mapped_column(server_default=sql_text("0"))
    run_no: Mapped[int] = mapped_column(server_default=sql_text("1"))
    # Khối "run" của lượt hiện tại (from_stage, only_stale, keep_manual_edits) để runner ghi ra job.json.
    run_params: Mapped[dict[str, Any] | None]
    # Đọc hiểu kịch bản và vai vế do khâu translate ghi (docs/adr/1011); None khi chưa đọc.
    story: Mapped[dict[str, Any] | None]
    # Đoạn có tiếng người mà asr chưa chép được câu nào, [{start, end}] (docs/adr/1013).
    uncovered_speech: Mapped[list[dict[str, Any]]] = mapped_column(server_default=_EMPTY_JSON_ARRAY)
    outputs_stale: Mapped[bool] = mapped_column(server_default=false())
    is_sample: Mapped[bool] = mapped_column(server_default=false())
    archived: Mapped[bool] = mapped_column(server_default=false())
    created_at: Mapped[datetime] = _created_at()
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = _updated_at()
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    billing_kind: Mapped[str | None]

    stages: Mapped[list[JobStage]] = relationship(
        order_by="JobStage.seq",
        cascade="all, delete-orphan",
        passive_deletes=True,
        back_populates="job",
    )
    address_matrix: Mapped[JobAddressMatrix | None] = relationship(
        cascade="all, delete-orphan",
        passive_deletes=True,
        back_populates="job",
    )

    __table_args__ = (
        check_in("status", JobStatus, "status"),
        check_in("current_stage", StageName, "current_stage"),
        check_in("source_lang", SourceLang, "source_lang"),
        check_in("input_ext", InputExt, "input_ext"),
        check_in("billing_kind", BillingKind, "billing_kind"),
        CheckConstraint("run_no >= 1", name="run_no_positive"),
        Index("ix_jobs_status_created_at", "status", "created_at"),
        Index("ix_jobs_owner_id_created_at", "owner_id", "created_at"),
    )


class JobStage(Base):
    """Một trong 7 khâu của job; log nằm cố định ở logs/{stage}.log."""

    __tablename__ = "job_stages"

    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True)
    stage: Mapped[str] = mapped_column(primary_key=True)
    seq: Mapped[int] = mapped_column(SmallInteger)
    status: Mapped[str]
    queue: Mapped[str]
    adapter: Mapped[str | None]
    model: Mapped[str | None]
    profile: Mapped[str | None]
    config: Mapped[dict[str, Any] | None]
    celery_task_id: Mapped[str | None]
    attempt: Mapped[int] = mapped_column(SmallInteger, server_default=sql_text("0"))
    worker_id: Mapped[str | None]
    heartbeat_at: Mapped[datetime | None]
    progress: Mapped[float] = mapped_column(server_default=sql_text("0"))
    message: Mapped[str | None]
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    elapsed_sec: Mapped[float | None]
    gpu_peak_mb: Mapped[int | None]
    metrics: Mapped[dict[str, Any] | None]
    error: Mapped[dict[str, Any] | None]

    job: Mapped[Job] = relationship(back_populates="stages")

    __table_args__ = (
        check_in("stage", StageName, "stage"),
        check_in("status", StageStatus, "status"),
        check_in("queue", StageQueue, "queue"),
        CheckConstraint("seq BETWEEN 1 AND 7", name="seq_range"),
    )


class Speaker(Base):
    """Nhân vật của job, khoá (job_id, label); id API là label viết thường (spk_0)."""

    __tablename__ = "speakers"

    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True)
    label: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str | None]
    relation: Mapped[dict[str, Any] | None]
    # Giới tính đoán theo cao độ do diarize ghi, chỉ làm gợi ý cho address_suggest; API không trả.
    gender: Mapped[str | None]
    voice_mode: Mapped[str] = mapped_column(server_default=sql_text("'clone'"))
    voice_id: Mapped[str | None] = mapped_column(ForeignKey("voices.id", ondelete="RESTRICT"))
    ref_audio: Mapped[str]
    ref_spans: Mapped[list[dict[str, Any]]]
    ref_duration: Mapped[float]
    # Lời gốc trong các span của mẫu và ngôn ngữ của nó (adapter TTS needs_ref_text, ví dụ f5tts_vi).
    ref_text: Mapped[str | None]
    ref_lang: Mapped[str | None]
    ref_source: Mapped[str]
    segment_count: Mapped[int] = mapped_column(server_default=sql_text("0"))
    total_speech: Mapped[float] = mapped_column(server_default=sql_text("0"))
    updated_at: Mapped[datetime] = _updated_at()

    __table_args__ = (
        check_in("voice_mode", VoiceMode, "voice_mode"),
        check_in("ref_source", RefSource, "ref_source"),
        check_in("gender", Gender, "gender"),
        CheckConstraint("label ~ '^SPK_[0-9]+$'", name="label_format"),
    )


class Segment(Base):
    """Câu thoại, khoá (job_id, idx); id API là seg_ + idx 5 chữ số. flags tính lúc đọc, không lưu cột."""

    __tablename__ = "segments"

    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True)
    idx: Mapped[int] = mapped_column(primary_key=True)
    start_sec: Mapped[float]
    end_sec: Mapped[float]
    speaker_label: Mapped[str | None]
    # Ai quyết người nói của câu (docs/adr/1017): acoustic | llm | user, NULL khi chưa biết (job cũ, diarize
    # không có bước LLM); speaker_confidence là độ tin 0..1; speaker_conflict: âm học chắc nhưng LLM đọc kịch
    # bản cho là người khác (giữ âm học, cần người dùng duyệt); speaker_reason là lý do ngắn của LLM.
    speaker_source: Mapped[str | None]
    speaker_confidence: Mapped[float | None]
    speaker_conflict: Mapped[bool] = mapped_column(server_default=false())
    speaker_reason: Mapped[str | None]
    addressee: Mapped[str | None]
    text: Mapped[str]
    words: Mapped[list[dict[str, Any]]] = mapped_column(server_default=_EMPTY_JSON_ARRAY)
    asr_confidence: Mapped[float | None]
    vi: Mapped[str | None]
    vi_max_chars: Mapped[int | None]
    # Ngân sách âm tiết do khâu translate ghi (docs/adr/0993); NULL thì API tính từ mốc thời gian khi đọc.
    vi_max_syllables: Mapped[int | None]
    vi_min_syllables: Mapped[int | None]
    # Câu Việt chia theo cụm lời gốc (chỗ diễn viên ngừng), nối bằng dấu cách đúng bằng vi (docs/adr/1016);
    # NULL khi câu chỉ có một cụm hoặc người dùng đã sửa vi (khâu tts tự chia lại theo tỉ lệ thời lượng).
    vi_phrases: Mapped[list[Any] | None]
    vi_edited: Mapped[bool] = mapped_column(server_default=false())
    vi_stale: Mapped[bool] = mapped_column(server_default=false())
    # translation.matrix_version của job.json: version ma trận xưng hô dùng khi dịch câu này.
    vi_matrix_version: Mapped[int | None]
    address_mismatch: Mapped[bool] = mapped_column(server_default=false())
    # LLM đã soát câu này (docs/adr/1012) và đề nghị sửa gì: {category, applied, previous_vi, suggested_vi,
    # reject_reason, note}; None khi không có đề nghị.
    translation_reviewed: Mapped[bool] = mapped_column(server_default=false())
    translation_review: Mapped[dict[str, Any] | None]
    timing_edited: Mapped[bool] = mapped_column(server_default=false())
    version: Mapped[int] = mapped_column(server_default=sql_text("1"))
    tts_status: Mapped[str | None]
    tts_stale: Mapped[bool] = mapped_column(server_default=false())
    tts_audio: Mapped[str | None]
    tts_duration: Mapped[float | None]
    tts_target_duration: Mapped[float | None]
    tts_duration_mode: Mapped[int | None] = mapped_column(SmallInteger)
    tts_speed: Mapped[float | None]
    tts_seed: Mapped[int | None]
    tts_hash: Mapped[str | None]
    # Các trường còn lại của khối tts trong job.json mà mix và flags.too_long cần.
    tts_adapter: Mapped[str | None]
    tts_pre_speed: Mapped[float | None]
    tts_overflow_sec: Mapped[float | None]
    tts_meta: Mapped[dict[str, Any] | None]
    # Câu không lời (tiếng hét, tiếng cười, cảm thán): không dịch, không lồng tiếng, mix phát lại giọng gốc
    # (ADR 0997). keep_original_by: rule | llm | user, NULL khi chưa ai quyết định.
    keep_original: Mapped[bool] = mapped_column(server_default=false())
    keep_original_by: Mapped[str | None]
    updated_at: Mapped[datetime] = _updated_at()

    __table_args__ = (
        ForeignKeyConstraint(["job_id", "speaker_label"], ["speakers.job_id", "speakers.label"]),
        CheckConstraint("start_sec < end_sec", name="start_before_end"),
        CheckConstraint("idx >= 1", name="idx_positive"),
        check_in("tts_status", TtsStatus, "tts_status"),
        check_in("keep_original_by", KeepOriginalBy, "keep_original_by"),
        check_in("speaker_source", SpeakerSource, "speaker_source"),
        check_in("tts_duration_mode", (1, 2, 3), "tts_duration_mode"),
        Index("ix_segments_job_id_start_sec", "job_id", "start_sec"),
    )


class JobAddressMatrix(Base):
    """Ma trận xưng hô, một dòng mỗi job; tạo với status suggesting khi POST speakers/confirm."""

    __tablename__ = "job_address_matrix"

    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True)
    status: Mapped[str]
    version: Mapped[int] = mapped_column(server_default=sql_text("1"))
    self_terms: Mapped[dict[str, Any]]
    # Từ tự xưng gợi ý gần nhất (GET address-matrix trả suggested_self_terms).
    suggested_self_terms: Mapped[dict[str, Any]] = mapped_column(server_default=_EMPTY_JSON_OBJECT)
    cells: Mapped[list[dict[str, Any]]]
    suggest_task_id: Mapped[str | None]
    approved_version: Mapped[int | None]
    approved_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = _updated_at()

    job: Mapped[Job] = relationship(back_populates="address_matrix")

    __table_args__ = (check_in("status", MatrixStatus, "status"),)

    @property
    def is_approved(self) -> bool:
        return self.approved_version is not None and self.approved_version == self.version


class Voice(Base):
    """Giọng thư viện; owner_id NULL là giọng có sẵn dùng chung (is_builtin suy ra, không lưu cột)."""

    __tablename__ = "voices"
    __id_prefix__: ClassVar[IdPrefix] = IdPrefix.VOICE

    id: Mapped[str] = mapped_column(primary_key=True)
    owner_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str]
    gender: Mapped[str | None]
    audio_path: Mapped[str]
    duration: Mapped[float]
    # "Lời của đoạn mẫu": cần cho adapter needs_ref_text (f5tts_vi).
    ref_text: Mapped[str | None]
    source_type: Mapped[str]
    source_job_id: Mapped[str | None]
    source_speaker_label: Mapped[str | None]
    consent_note: Mapped[str]
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        check_in("gender", Gender, "gender"),
        check_in("source_type", VoiceSourceType, "source_type"),
        Index("ix_voices_owner_id", "owner_id"),
    )

    @property
    def is_builtin(self) -> bool:
        return self.owner_id is None


class Output(Base):
    """File do mix tạo (video, dubbed_audio) của từng lượt r{run_no}, kèm adapter TTS đã sinh giọng."""

    __tablename__ = "outputs"

    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True)
    run_no: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(primary_key=True)
    path: Mapped[str]
    tts_adapter: Mapped[str]
    mime: Mapped[str]
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    duration: Mapped[float | None]
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (check_in("kind", OutputKind, "kind"),)


class Task(Base):
    """Tác vụ lẻ ở hàng gpu_interactive: retranslate, shorten, address_suggest, synthesize, preview."""

    __tablename__ = "tasks"
    __id_prefix__: ClassVar[IdPrefix] = IdPrefix.TASK

    id: Mapped[str] = mapped_column(primary_key=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    segment_idx: Mapped[int | None]
    action: Mapped[str]
    status: Mapped[str]
    params: Mapped[dict[str, Any]] = mapped_column(server_default=_EMPTY_JSON_OBJECT)
    result: Mapped[dict[str, Any] | None]
    error: Mapped[dict[str, Any] | None]
    created_at: Mapped[datetime] = _created_at()
    finished_at: Mapped[datetime | None]

    __table_args__ = (
        check_in("action", TaskAction, "action"),
        check_in("status", TaskStatus, "status"),
        Index("ix_tasks_job_id_status", "job_id", "status"),
        Index("ix_tasks_owner_id", "owner_id"),
        Index("ix_tasks_status_created_at", "status", "created_at"),
    )


class JobEvent(Base):
    """Lưu vết job.status, stage.started, stage.completed, stage.failed.

    SSE gửi bù từ Redis Stream, không đọc bảng này.
    """

    __tablename__ = "job_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    stream_id: Mapped[str]
    type: Mapped[str]
    stage: Mapped[str | None]
    data: Mapped[dict[str, Any]]
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        check_in("type", sorted(PERSISTED_EVENT_TYPES), "type"),
        check_in("stage", StageName, "stage"),
        Index("ix_job_events_job_id_id", "job_id", "id"),
    )


class JobMetrics(Base):
    """Chỉ số tự động của một lượt chạy (job_id, run_no) kèm tts_adapter."""

    __tablename__ = "job_metrics"

    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True)
    run_no: Mapped[int] = mapped_column(primary_key=True)
    tts_adapter: Mapped[str]
    data: Mapped[dict[str, Any]]
    computed_at: Mapped[datetime] = _created_at()


# =====================================================================================================
# Đánh giá MOS
# =====================================================================================================
class MosSet(Base):
    """Bộ khảo sát MOS (tạo bằng python -m app.eval.build_mos_set)."""

    __tablename__ = "mos_sets"
    __id_prefix__: ClassVar[IdPrefix] = IdPrefix.MOS_SET

    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    status: Mapped[str] = mapped_column(server_default=sql_text("'open'"))
    # Bộ chính dùng cho báo cáo (API trả main); bộ thử nghiệm để false.
    main: Mapped[bool] = mapped_column(server_default=false())
    min_respondents: Mapped[int | None]
    target_respondents: Mapped[int | None]
    closed_at: Mapped[datetime | None]
    criteria: Mapped[list[dict[str, Any]]]
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (check_in("status", MosSetStatus, "status"),)


class MosItem(Base):
    """Bài nghe trong bộ MOS; audio đã chép vào eval/mos/{set_id}/ nên xoá job không ảnh hưởng."""

    __tablename__ = "mos_items"
    __id_prefix__: ClassVar[IdPrefix] = IdPrefix.MOS_ITEM

    id: Mapped[str] = mapped_column(primary_key=True)
    set_id: Mapped[str] = mapped_column(ForeignKey("mos_sets.id", ondelete="CASCADE"))
    system: Mapped[str]
    audio_path: Mapped[str]
    reference_path: Mapped[str]
    video_path: Mapped[str | None]
    text_vi: Mapped[str]
    src_job_id: Mapped[str | None]
    src_seg_idx: Mapped[int | None]

    __table_args__ = (Index("ix_mos_items_set_id", "set_id"),)


class MosSession(Base):
    """Một phiên chấm công khai; response_code là 8 ký tự sau mos_ viết hoa tách đôi."""

    __tablename__ = "mos_sessions"
    __id_prefix__: ClassVar[IdPrefix] = IdPrefix.MOS_SESSION

    id: Mapped[str] = mapped_column(primary_key=True)
    set_id: Mapped[str] = mapped_column(ForeignKey("mos_sets.id"))
    response_code: Mapped[str] = mapped_column(unique=True)
    rater_name: Mapped[str | None]
    item_order: Mapped[list[Any]]
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        CheckConstraint("rater_name IS NULL OR char_length(rater_name) <= 40", name="rater_name_length"),
        Index("ix_mos_sessions_set_id", "set_id"),
    )


class MosRating(Base):
    """Điểm của một bài trong một phiên; chấm lại ghi đè theo khoá chính."""

    __tablename__ = "mos_ratings"

    session_id: Mapped[str] = mapped_column(
        ForeignKey("mos_sessions.id", ondelete="CASCADE"), primary_key=True
    )
    item_id: Mapped[str] = mapped_column(ForeignKey("mos_items.id", ondelete="CASCADE"), primary_key=True)
    naturalness: Mapped[int] = mapped_column(SmallInteger)
    similarity: Mapped[int | None] = mapped_column(SmallInteger)
    sync: Mapped[int | None] = mapped_column(SmallInteger)
    comment: Mapped[str | None]
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        CheckConstraint("naturalness BETWEEN 1 AND 5", name="naturalness_range"),
        CheckConstraint("similarity BETWEEN 1 AND 5", name="similarity_range"),
        CheckConstraint("sync BETWEEN 1 AND 5", name="sync_range"),
        Index("ix_mos_ratings_item_id", "item_id"),
    )


# =====================================================================================================
# Credit và thanh toán (GĐ2, GĐ3)
# =====================================================================================================
class CreditPack(Base):
    """Gói credit; không xoá, chỉ tắt is_active. Seed từ configs/billing.yaml."""

    __tablename__ = "credit_packs"
    __id_prefix__: ClassVar[IdPrefix] = IdPrefix.PACK

    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    credits: Mapped[int]
    price_vnd: Mapped[int]
    badge: Mapped[str | None]
    is_active: Mapped[bool]
    sort_order: Mapped[int]
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()

    __table_args__ = (
        CheckConstraint("credits BETWEEN 1 AND 10000", name="credits_range"),
        CheckConstraint("price_vnd >= 1000", name="price_vnd_min"),
    )


class Order(Base):
    """Đơn mua gói (thanh toán thử); mỗi tài khoản tối đa một đơn pending."""

    __tablename__ = "orders"
    __id_prefix__: ClassVar[IdPrefix] = IdPrefix.ORDER

    id: Mapped[str] = mapped_column(primary_key=True)
    # Mã hiện cho người dùng, ví dụ GD-10567; số lấy từ order_code_seq, hoá đơn dùng cùng số (HĐ-10567).
    code: Mapped[str] = mapped_column(
        unique=True, server_default=sql_text("('GD-' || nextval('order_code_seq'::regclass))")
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    pack_id: Mapped[str] = mapped_column(ForeignKey("credit_packs.id"))
    pack_name: Mapped[str]
    credits: Mapped[int]
    amount_vnd: Mapped[int]
    method: Mapped[str]
    provider: Mapped[str]
    provider_ref: Mapped[str | None]
    status: Mapped[str]
    request_key: Mapped[str | None]
    invoice_no: Mapped[str | None] = mapped_column(unique=True)
    expires_at: Mapped[datetime]
    paid_at: Mapped[datetime | None]
    refunded_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created_at()
    failure_reason: Mapped[str | None]

    __table_args__ = (
        check_in("method", OrderMethod, "method"),
        check_in("provider", PaymentProviderName, "provider"),
        check_in("status", OrderStatus, "status"),
        UniqueConstraint("user_id", "request_key"),
        Index(
            "uq_orders_user_id_pending",
            "user_id",
            unique=True,
            postgresql_where=sql_text("status = 'pending'"),
        ),
        Index("ix_orders_user_id_created_at", "user_id", "created_at"),
        Index("ix_orders_created_at", "created_at"),
    )


class CreditHold(Base):
    """Khoản giữ tạm credit của một lượt chạy.

    held -> charged khi completed, -> released khi failed, cancelled hoặc xoá job.
    """

    __tablename__ = "credit_holds"
    __id_prefix__: ClassVar[IdPrefix] = IdPrefix.HOLD

    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    # Không có khoá ngoại: lịch sử vẫn đọc được khi job bị xoá (job_title chụp lúc giữ).
    job_id: Mapped[str]
    run_no: Mapped[int]
    purpose: Mapped[str]
    voice_key: Mapped[str]
    job_title: Mapped[str]
    minutes: Mapped[int]
    credits_per_minute: Mapped[int]
    amount: Mapped[int]
    status: Mapped[str]
    settled_reason: Mapped[str | None]
    created_at: Mapped[datetime] = _created_at()
    settled_at: Mapped[datetime | None]

    __table_args__ = (
        check_in("purpose", HoldPurpose, "purpose"),
        check_in("status", HoldStatus, "status"),
        check_in("settled_reason", SettledReason, "settled_reason"),
        CheckConstraint("amount > 0", name="amount_positive"),
        UniqueConstraint("job_id", "run_no"),
        Index(
            "uq_credit_holds_job_id_held",
            "job_id",
            unique=True,
            postgresql_where=sql_text("status = 'held'"),
        ),
        Index("ix_credit_holds_user_id_status", "user_id", "status"),
    )


class CreditLedgerEntry(Base):
    """Sổ credit chỉ thêm dòng; SUM(amount) theo user bằng users.balance. Chỉ CreditService ghi."""

    __tablename__ = "credit_ledger"
    __id_prefix__: ClassVar[IdPrefix] = IdPrefix.LEDGER

    id: Mapped[str] = mapped_column(primary_key=True)
    seq: Mapped[int] = mapped_column(
        BigInteger,
        CREDIT_LEDGER_SEQ,
        server_default=CREDIT_LEDGER_SEQ.next_value(),
        unique=True,
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    type: Mapped[str]
    amount: Mapped[int]
    balance_after: Mapped[int]
    hold_id: Mapped[str | None] = mapped_column(ForeignKey("credit_holds.id"))
    # Không có khoá ngoại tới jobs (job có thể bị xoá).
    job_id: Mapped[str | None]
    order_id: Mapped[str | None] = mapped_column(ForeignKey("orders.id"))
    admin_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str | None]
    memo: Mapped[str | None]
    idempotency_key: Mapped[str] = mapped_column(unique=True)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        check_in("type", LedgerType, "type"),
        CheckConstraint("balance_after >= 0", name="balance_after_non_negative"),
    )


Index("ix_credit_ledger_user_id_seq", CreditLedgerEntry.user_id, CreditLedgerEntry.seq.desc())


class PricingSettings(Base):
    """Cài đặt giá, chỉ thêm dòng; dòng có id lớn nhất là hiện hành (id là version)."""

    __tablename__ = "pricing_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    credits_per_minute: Mapped[int] = mapped_column(server_default=sql_text("1"))
    signup_bonus: Mapped[int] = mapped_column(server_default=sql_text("10"))
    low_balance_threshold: Mapped[int] = mapped_column(server_default=sql_text("5"))
    order_expiry_minutes: Mapped[int] = mapped_column(server_default=sql_text("15"))
    new_voice_policy: Mapped[str] = mapped_column(server_default=sql_text("'half'"))
    rerender_free: Mapped[bool] = mapped_column(server_default=true())
    credit_expiry: Mapped[int | None] = mapped_column(SmallInteger)
    auto_refund_failed: Mapped[bool] = mapped_column(server_default=true())
    auto_refund_cancelled: Mapped[bool] = mapped_column(server_default=true())
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        CheckConstraint("credits_per_minute BETWEEN 1 AND 20", name="credits_per_minute_range"),
        CheckConstraint("signup_bonus BETWEEN 0 AND 500", name="signup_bonus_range"),
        CheckConstraint("low_balance_threshold BETWEEN 0 AND 100", name="low_balance_threshold_range"),
        CheckConstraint("order_expiry_minutes BETWEEN 5 AND 60", name="order_expiry_minutes_range"),
        check_in("new_voice_policy", NewVoicePolicy, "new_voice_policy"),
        check_in("credit_expiry", (6, 12), "credit_expiry"),
    )


class AdminAuditLog(Base):
    """Nhật ký thao tác quản trị, chỉ thêm dòng; không có trang xem trên web."""

    __tablename__ = "admin_audit_log"
    __id_prefix__: ClassVar[IdPrefix] = IdPrefix.AUDIT

    id: Mapped[str] = mapped_column(primary_key=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str]
    target_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    target: Mapped[str | None]
    before: Mapped[dict[str, Any] | None]
    after: Mapped[dict[str, Any] | None]
    reason: Mapped[str | None]
    ledger_id: Mapped[str | None]
    ip: Mapped[str | None]
    created_at: Mapped[datetime] = _created_at()


class PaymentEvent(Base):
    """Mỗi giao dịch tiền vào cổng thanh toán báo về (SePay, docs/adr/1029), kể cả giao dịch không cộng được
    credit, để quản trị viên đối soát. UNIQUE(provider, event_id) chống xử lý trùng khi SePay gửi lại."""

    __tablename__ = "payment_events"
    __id_prefix__: ClassVar[IdPrefix] = IdPrefix.PAYMENT_EVENT

    id: Mapped[str] = mapped_column(primary_key=True)
    provider: Mapped[str]
    event_id: Mapped[str]
    order_id: Mapped[str | None] = mapped_column(ForeignKey("orders.id"))
    amount_vnd: Mapped[int]
    content: Mapped[str | None]
    reference_code: Mapped[str | None]
    account_number: Mapped[str | None]
    # Thời điểm ngân hàng ghi nhận (transactionDate của SePay, giờ Việt Nam); NULL khi không đọc được.
    transferred_at: Mapped[datetime | None]
    result: Mapped[str]
    payload: Mapped[dict[str, Any]]
    resolved_at: Mapped[datetime | None]
    resolved_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        check_in("provider", PaymentProviderName, "provider"),
        check_in("result", PaymentEventResult, "result"),
        UniqueConstraint("provider", "event_id"),
        Index("ix_payment_events_created_at", "created_at"),
        Index("ix_payment_events_order_id", "order_id"),
    )


# Bảng chỉ thêm dòng: dub_app chỉ có SELECT, INSERT, kèm trigger chặn UPDATE và DELETE.
APPEND_ONLY_TABLES: tuple[str, ...] = ("credit_ledger", "admin_audit_log", "pricing_settings")

ALL_TABLES: tuple[str, ...] = (
    "jobs",
    "job_stages",
    "segments",
    "speakers",
    "job_address_matrix",
    "voices",
    "outputs",
    "tasks",
    "job_events",
    "job_metrics",
    "mos_sets",
    "mos_items",
    "mos_sessions",
    "mos_ratings",
    "users",
    "login_attempts",
    "auth_tokens",
    "credit_ledger",
    "credit_holds",
    "credit_packs",
    "pricing_settings",
    "orders",
    "admin_audit_log",
    "payment_events",
)
