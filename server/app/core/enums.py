"""Giá trị enum chốt của hệ thống (Hợp đồng API và Thiết kế hệ thống, mục Cơ sở dữ liệu).

Mọi enum lưu trong PostgreSQL dạng TEXT + CHECK (xem docs/adr/0200-enum-text-check.md); các lớp
StrEnum ở đây là nguồn duy nhất cho code Python: models.py sinh CHECK từ chúng, schema Pydantic dùng
chúng làm kiểu. Migration ghi cứng giá trị (migration không được đổi theo code), test_migrations so
CHECK trong CSDL với các enum này.
"""

from __future__ import annotations

from enum import StrEnum


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    AWAITING_SPEAKERS = "awaiting_speakers"
    AWAITING_REVIEW = "awaiting_review"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


# Job tính vào giới hạn hàng đợi (QUEUE_FULL); awaiting_speakers và awaiting_review không tính.
ACTIVE_JOB_STATUSES: frozenset[JobStatus] = frozenset({JobStatus.QUEUED, JobStatus.RUNNING})
# Trạng thái kết thúc của một lượt chạy (khoản giữ credit được chốt).
FINISHED_JOB_STATUSES: frozenset[JobStatus] = frozenset(
    {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED}
)
# Sửa nhân vật, ref-audio, merge, ma trận xưng hô (Quy ước chung, Trạng thái cho phép sửa).
SPEAKER_EDITABLE_STATUSES: frozenset[JobStatus] = frozenset(
    {
        JobStatus.AWAITING_SPEAKERS,
        JobStatus.AWAITING_REVIEW,
        JobStatus.COMPLETED,
        JobStatus.FAILED,
        JobStatus.CANCELLED,
    }
)
# PATCH segment, retranslate, shorten, synthesize (cần job đã qua translate).
SEGMENT_EDITABLE_STATUSES: frozenset[JobStatus] = frozenset(
    {JobStatus.AWAITING_REVIEW, JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED}
)


class StageName(StrEnum):
    EXTRACT = "extract"
    SEPARATE = "separate"
    ASR = "asr"
    DIARIZE = "diarize"
    TRANSLATE = "translate"
    TTS = "tts"
    MIX = "mix"


# Thứ tự khâu cố định; seq trong job_stages bắt đầu từ 1 theo thứ tự này.
STAGE_ORDER: tuple[StageName, ...] = tuple(StageName)

# Trọng số tiến độ (Quy ước chung, Tiến độ).
STAGE_WEIGHTS: dict[StageName, float] = {
    StageName.EXTRACT: 0.03,
    StageName.SEPARATE: 0.12,
    StageName.ASR: 0.20,
    StageName.DIARIZE: 0.10,
    StageName.TRANSLATE: 0.15,
    StageName.TTS: 0.30,
    StageName.MIX: 0.10,
}


class StageStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    SKIPPED = "skipped"


class StageQueue(StrEnum):
    """Cột job_stages.queue: loại hàng đợi của khâu."""

    CPU = "cpu"
    GPU = "gpu"


class CeleryQueue(StrEnum):
    """Ba hàng đợi Celery trên Redis."""

    CPU = "cpu"
    GPU = "gpu"
    GPU_INTERACTIVE = "gpu_interactive"


# extract và mix chạy ở worker CPU, các khâu còn lại ở worker GPU.
STAGE_QUEUE: dict[StageName, StageQueue] = {
    StageName.EXTRACT: StageQueue.CPU,
    StageName.SEPARATE: StageQueue.GPU,
    StageName.ASR: StageQueue.GPU,
    StageName.DIARIZE: StageQueue.GPU,
    StageName.TRANSLATE: StageQueue.GPU,
    StageName.TTS: StageQueue.GPU,
    StageName.MIX: StageQueue.CPU,
}


class SourceLang(StrEnum):
    AUTO = "auto"
    EN = "en"
    ZH = "zh"


class InputExt(StrEnum):
    MP4 = "mp4"
    MKV = "mkv"
    MOV = "mov"
    WEBM = "webm"


class VoiceMode(StrEnum):
    CLONE = "clone"
    CLONE_PER_LINE = "clone_per_line"
    VOICE = "voice"


class RefSource(StrEnum):
    AUTO = "auto"
    MANUAL = "manual"
    UPLOAD = "upload"


class Gender(StrEnum):
    MALE = "male"
    FEMALE = "female"


class TtsStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class KeepOriginalBy(StrEnum):
    """Ai quyết định giữ tiếng gốc cho câu không lời (ADR 0997): luật, LLM ("<GIỮ>") hay người dùng."""

    RULE = "rule"
    LLM = "llm"
    USER = "user"


class SpeakerSource(StrEnum):
    """Ai quyết người nói của câu (ADR 1017): model âm học, LLM đọc kịch bản hay người dùng."""

    ACOUSTIC = "acoustic"
    LLM = "llm"
    USER = "user"


class MatrixStatus(StrEnum):
    SUGGESTING = "suggesting"
    READY = "ready"


class VoiceSourceType(StrEnum):
    UPLOAD = "upload"
    SPEAKER = "speaker"


class OutputKind(StrEnum):
    """Cột outputs.kind: chỉ file do mix tạo (preview là bản xem trước 480p của video cho trình phát web,
    video_subtitled là video có phụ đề Việt trong hình để chọn lúc tải về, docs/adr/1037)."""

    VIDEO = "video"
    DUBBED_AUDIO = "dubbed_audio"
    PREVIEW = "preview"
    VIDEO_SUBTITLED = "video_subtitled"


class ApiOutputKind(StrEnum):
    """kind của GET /jobs/{job_id}/outputs/{kind}; kind khác trả 404 INVALID_OUTPUT_KIND."""

    VIDEO = "video"
    VIDEO_SUBTITLED = "video_subtitled"
    DUBBED_AUDIO = "dubbed_audio"
    PREVIEW = "preview"
    VTT = "vtt"
    VOCALS = "vocals"
    BACKGROUND = "background"
    SOURCE = "source"
    SOURCE_PREVIEW = "source_preview"
    THUMBNAIL = "thumbnail"
    JOB_JSON = "job_json"


class TaskAction(StrEnum):
    RETRANSLATE = "retranslate"
    SHORTEN = "shorten"
    ADDRESS_SUGGEST = "address_suggest"
    SYNTHESIZE = "synthesize"
    PREVIEW = "preview"


class TaskStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class EventType(StrEnum):
    """Loại sự kiện trên luồng SSE events:{job_id}."""

    JOB_STATUS = "job.status"
    STAGE_STARTED = "stage.started"
    STAGE_PROGRESS = "stage.progress"
    STAGE_COMPLETED = "stage.completed"
    STAGE_FAILED = "stage.failed"
    SEGMENT_UPDATED = "segment.updated"
    SPEAKER_UPDATED = "speaker.updated"
    TASK_UPDATED = "task.updated"
    ADDRESS_MATRIX_UPDATED = "address_matrix.updated"
    CREDIT_UPDATED = "credit.updated"
    PING = "ping"


# Bảng job_events chỉ lưu vết các lần chuyển trạng thái (Thiết kế hệ thống, job_events).
PERSISTED_EVENT_TYPES: frozenset[EventType] = frozenset(
    {
        EventType.JOB_STATUS,
        EventType.STAGE_STARTED,
        EventType.STAGE_COMPLETED,
        EventType.STAGE_FAILED,
    }
)


class MosSetStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"


class UserRole(StrEnum):
    USER = "user"
    ADMIN = "admin"


class UserStatus(StrEnum):
    ACTIVE = "active"
    LOCKED = "locked"


class LoginScope(StrEnum):
    """Khu đăng nhập: ứng dụng người dùng hoặc khu quản trị."""

    USER = "user"
    ADMIN = "admin"


class SessionKind(StrEnum):
    """Loại phiên trong cookie ký: session (user) và admin_session (admin)."""

    USER = "user"
    ADMIN = "admin"


class LedgerType(StrEnum):
    SIGNUP_BONUS = "signup_bonus"
    PURCHASE = "purchase"
    HOLD = "hold"
    CHARGE = "charge"
    RELEASE = "release"
    ADJUST = "adjust"
    PURCHASE_REVERSAL = "purchase_reversal"
    EXPIRE = "expire"


class HoldPurpose(StrEnum):
    DUB = "dub"
    NEW_VERSION = "new_version"


class HoldStatus(StrEnum):
    HELD = "held"
    CHARGED = "charged"
    RELEASED = "released"


class SettledReason(StrEnum):
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    DELETED = "deleted"


class BillingKind(StrEnum):
    """jobs.billing_kind: cách tính credit của lượt hiện tại."""

    DUB = "dub"
    NEW_VERSION = "new_version"
    RERENDER = "rerender"
    EXEMPT = "exempt"


class BillingStatus(StrEnum):
    """billing.status trong response job (suy ra từ khoản giữ và billing_kind)."""

    HELD = "held"
    CHARGED = "charged"
    RELEASED = "released"
    FREE = "free"
    EXEMPT = "exempt"


class NewVoicePolicy(StrEnum):
    """pricing_settings.new_voice_policy; API gọi là extra_version (same_as_new, half_price, free)."""

    FULL = "full"
    HALF = "half"
    FREE = "free"


class OrderMethod(StrEnum):
    BANK_QR = "bank_qr"
    E_WALLET = "e_wallet"
    CARD = "card"


class OrderStatus(StrEnum):
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    EXPIRED = "expired"
    REFUNDED = "refunded"


class PaymentProviderName(StrEnum):
    SIMULATED = "simulated"
    SANDBOX = "sandbox"
    SEPAY = "sepay"  # chuyển khoản ngân hàng thật qua SePay (docs/adr/1029)


class PaymentEventResult(StrEnum):
    """payment_events.result: giao dịch tiền vào SePay báo về đã được xử lý ra sao (docs/adr/1029)."""

    CREDITED = "credited"  # khớp đơn, đã cộng credit
    ALREADY_PAID = "already_paid"  # đơn đã có kết quả từ trước (chuyển hai lần cho một đơn)
    UNDERPAID = "underpaid"  # đúng đơn nhưng thiếu tiền
    NO_CODE = "no_code"  # nội dung không có mã GD
    UNKNOWN_ORDER = "unknown_order"  # có mã GD nhưng không phải đơn SePay nào
    WRONG_ACCOUNT = "wrong_account"  # tiền vào tài khoản khác SEPAY_ACCOUNT_NUMBER


class TokenPurpose(StrEnum):
    VERIFY_EMAIL = "verify_email"
    RESET_PASSWORD = "reset_password"


class AuditAction(StrEnum):
    """admin_audit_log.action (danh sách mở, không CHECK trong CSDL)."""

    CREDIT_ADJUST = "credit.adjust"
    ORDER_REFUND = "order.refund"
    PAYMENT_RESOLVE = "payment.resolve"
    USER_LOCK = "user.lock"
    USER_UNLOCK = "user.unlock"
    PRICING_UPDATE = "pricing.update"
    PACK_CREATE = "pack.create"
    PACK_UPDATE = "pack.update"
    SYSTEM_CLEANUP = "system.cleanup"
    ADMIN_LOGIN = "admin.login"
    MOS_RESPONSE_DELETE = "mos.response_delete"


class GpuMode(StrEnum):
    LOCAL = "local"
    BATCH = "batch"


def stage_seq(stage: StageName | str) -> int:
    """Số thứ tự 1..7 của khâu theo STAGE_ORDER."""
    return STAGE_ORDER.index(StageName(stage)) + 1


def weighted_progress(stages: dict[StageName, tuple[StageStatus, float]]) -> float:
    """Tiến độ job = tổng (trọng số × tiến độ khâu); khâu done hoặc skipped tính 1.

    stages ánh xạ tên khâu sang (trạng thái, tiến độ 0..1 của khâu). Kết quả kẹp trong [0, 1] và làm
    tròn 4 chữ số để tránh 0.30000000000000004.
    """
    total = 0.0
    for stage, weight in STAGE_WEIGHTS.items():
        status, progress = stages.get(stage, (StageStatus.PENDING, 0.0))
        if status in (StageStatus.DONE, StageStatus.SKIPPED):
            total += weight
        elif status == StageStatus.RUNNING:
            total += weight * min(max(progress, 0.0), 1.0)
    return round(min(max(total, 0.0), 1.0), 4)
