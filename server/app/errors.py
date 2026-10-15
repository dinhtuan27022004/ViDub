"""Định dạng lỗi chung của API: {"error": {"code", "message", "details"}}.

- `ERROR_CODES` là bảng mã lỗi chốt của Hợp đồng API (mục Mã lỗi) kèm mã HTTP và câu tiếng Việt mặc định.
  Mã HTTP luôn suy từ bảng này, không truyền tay, để mỗi mã chỉ có một mã HTTP.
- `FRAMEWORK_ERROR_CODES` là hai mã kỹ thuật cho lỗi định tuyến của framework (đường dẫn hoặc phương thức
  không tồn tại), xem docs/adr/0203-ma-loi-ky-thuat.md.
- `STAGE_ERROR_CODES` là mã lỗi của khâu, chỉ nằm trong job.error, stage.failed và task.error, không bao
  giờ là mã HTTP.

Dùng: `raise ApiError("JOB_NOT_FOUND")`,
`raise ApiError("INVALID_OPTIONS", details={"field": "tts.adapter"})`,
`raise validation_error([("version", "bắt buộc phải có")])`, `raise rate_limited(60)`,
`job.error = stage_error_payload("TTS_FAILED", details={"adapter_code": "EMPTY_AUDIO"})`.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any


@dataclass(frozen=True, slots=True)
class ErrorSpec:
    status: int
    message: str


class ErrorCode(StrEnum):
    """Mọi mã lỗi trả qua HTTP (bảng Mã lỗi của Hợp đồng API, cộng hai mã kỹ thuật)."""

    VALIDATION_ERROR = "VALIDATION_ERROR"
    UNAUTHORIZED = "UNAUTHORIZED"
    JOB_NOT_FOUND = "JOB_NOT_FOUND"
    SEGMENT_NOT_FOUND = "SEGMENT_NOT_FOUND"
    SPEAKER_NOT_FOUND = "SPEAKER_NOT_FOUND"
    VOICE_NOT_FOUND = "VOICE_NOT_FOUND"
    TASK_NOT_FOUND = "TASK_NOT_FOUND"
    OUTPUT_NOT_FOUND = "OUTPUT_NOT_FOUND"
    MOS_SESSION_NOT_FOUND = "MOS_SESSION_NOT_FOUND"
    INVALID_OUTPUT_KIND = "INVALID_OUTPUT_KIND"
    JOB_NOT_REVIEWABLE = "JOB_NOT_REVIEWABLE"
    JOB_BUSY = "JOB_BUSY"
    JOB_NOT_CANCELLABLE = "JOB_NOT_CANCELLABLE"
    TASK_ALREADY_PENDING = "TASK_ALREADY_PENDING"
    VERSION_CONFLICT = "VERSION_CONFLICT"
    JOB_NOT_AWAITING_SPEAKERS = "JOB_NOT_AWAITING_SPEAKERS"
    ADDRESS_MATRIX_NOT_FOUND = "ADDRESS_MATRIX_NOT_FOUND"
    ADDRESS_MATRIX_NOT_APPROVED = "ADDRESS_MATRIX_NOT_APPROVED"
    VOICE_IN_USE = "VOICE_IN_USE"
    JOB_ARCHIVED = "JOB_ARCHIVED"
    SAMPLE_JOB_PROTECTED = "SAMPLE_JOB_PROTECTED"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    UNSUPPORTED_MEDIA_TYPE = "UNSUPPORTED_MEDIA_TYPE"
    INVALID_OPTIONS = "INVALID_OPTIONS"
    REVIEW_INCOMPLETE = "REVIEW_INCOMPLETE"
    SPEAKER_VOICE_MISSING = "SPEAKER_VOICE_MISSING"
    MEDIA_TOO_LONG = "MEDIA_TOO_LONG"
    MEDIA_PROBE_FAILED = "MEDIA_PROBE_FAILED"
    CONSENT_REQUIRED = "CONSENT_REQUIRED"
    MOS_SET_CLOSED = "MOS_SET_CLOSED"
    INVOICE_NOT_AVAILABLE = "INVOICE_NOT_AVAILABLE"
    VOICE_SAMPLE_INVALID = "VOICE_SAMPLE_INVALID"
    QUEUE_FULL = "QUEUE_FULL"
    GPU_UNAVAILABLE = "GPU_UNAVAILABLE"
    DISK_FULL = "DISK_FULL"
    FORBIDDEN = "FORBIDDEN"
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    ACCOUNT_LOCKED = "ACCOUNT_LOCKED"
    EMAIL_TAKEN = "EMAIL_TAKEN"
    WEAK_PASSWORD = "WEAK_PASSWORD"
    TOKEN_INVALID = "TOKEN_INVALID"
    TOTP_REQUIRED = "TOTP_REQUIRED"
    TOTP_INVALID = "TOTP_INVALID"
    RATE_LIMITED = "RATE_LIMITED"
    USER_NOT_FOUND = "USER_NOT_FOUND"
    INSUFFICIENT_CREDITS = "INSUFFICIENT_CREDITS"
    PRICE_CHANGED = "PRICE_CHANGED"
    PACK_NOT_FOUND = "PACK_NOT_FOUND"
    PACK_INACTIVE = "PACK_INACTIVE"
    ORDER_NOT_FOUND = "ORDER_NOT_FOUND"
    ORDER_NOT_PENDING = "ORDER_NOT_PENDING"
    ORDER_EXPIRED = "ORDER_EXPIRED"
    ORDER_NOT_REFUNDABLE = "ORDER_NOT_REFUNDABLE"
    RECEIPT_NOT_AVAILABLE = "RECEIPT_NOT_AVAILABLE"
    SIMULATION_DISABLED = "SIMULATION_DISABLED"
    WEBHOOK_SIGNATURE_INVALID = "WEBHOOK_SIGNATURE_INVALID"
    ADJUSTMENT_EXCEEDS_BALANCE = "ADJUSTMENT_EXCEEDS_BALANCE"
    IDEMPOTENCY_KEY_MISMATCH = "IDEMPOTENCY_KEY_MISMATCH"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    # Mã kỹ thuật cho lỗi định tuyến (ADR 0203), không thuộc bảng mã nghiệp vụ.
    NOT_FOUND = "NOT_FOUND"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"


# Bảng mã lỗi chốt: mã -> (HTTP, câu mặc định). Câu do endpoint truyền vào được ưu tiên hơn câu mặc định.
ERROR_CODES: dict[str, ErrorSpec] = {
    "VALIDATION_ERROR": ErrorSpec(400, "Dữ liệu gửi lên không hợp lệ."),
    "UNAUTHORIZED": ErrorSpec(401, "Bạn chưa đăng nhập hoặc phiên đăng nhập đã hết hạn."),
    "JOB_NOT_FOUND": ErrorSpec(404, "Không tìm thấy video này."),
    "SEGMENT_NOT_FOUND": ErrorSpec(404, "Không tìm thấy câu thoại này."),
    "SPEAKER_NOT_FOUND": ErrorSpec(404, "Không tìm thấy nhân vật này."),
    "VOICE_NOT_FOUND": ErrorSpec(404, "Không tìm thấy giọng đọc này."),
    "TASK_NOT_FOUND": ErrorSpec(404, "Không tìm thấy tác vụ này."),
    "OUTPUT_NOT_FOUND": ErrorSpec(404, "File kết quả chưa có hoặc đã bị dọn."),
    "MOS_SESSION_NOT_FOUND": ErrorSpec(404, "Không tìm thấy phần bạn làm dở."),
    "INVALID_OUTPUT_KIND": ErrorSpec(404, "Loại file kết quả không hợp lệ."),
    "JOB_NOT_REVIEWABLE": ErrorSpec(409, "Video đang được xử lý nên chưa sửa được."),
    "JOB_BUSY": ErrorSpec(409, "Video đang được xử lý, bạn đợi xử lý xong rồi thử lại nhé."),
    "JOB_NOT_CANCELLABLE": ErrorSpec(409, "Video đã kết thúc nên không huỷ được."),
    "TASK_ALREADY_PENDING": ErrorSpec(
        409, "Đang có một việc khác chạy cho video này, bạn đợi xong rồi thử lại nhé."
    ),
    "VERSION_CONFLICT": ErrorSpec(
        409, "Dữ liệu vừa được thay đổi ở nơi khác. Bạn xem bản mới nhất rồi lưu lại nhé."
    ),
    "JOB_NOT_AWAITING_SPEAKERS": ErrorSpec(409, "Video không còn ở bước Thông tin nhân vật."),
    "ADDRESS_MATRIX_NOT_FOUND": ErrorSpec(404, "Video chưa có ma trận xưng hô."),
    "ADDRESS_MATRIX_NOT_APPROVED": ErrorSpec(409, "Ma trận xưng hô chưa được duyệt."),
    "VOICE_IN_USE": ErrorSpec(409, "Giọng này đang được nhân vật sử dụng."),
    "JOB_ARCHIVED": ErrorSpec(409, "Video đã được lưu trữ nên không sửa hay chạy lại được nữa."),
    "SAMPLE_JOB_PROTECTED": ErrorSpec(409, "Video mẫu không xoá được."),
    "FILE_TOO_LARGE": ErrorSpec(413, "File vượt quá dung lượng cho phép."),
    "UNSUPPORTED_MEDIA_TYPE": ErrorSpec(415, "Định dạng file chưa được hỗ trợ."),
    "INVALID_OPTIONS": ErrorSpec(422, "Tuỳ chọn không hợp lệ."),
    "REVIEW_INCOMPLETE": ErrorSpec(422, "Chưa đủ điều kiện để lồng tiếng."),
    "SPEAKER_VOICE_MISSING": ErrorSpec(422, "Còn nhân vật chưa có giọng nên chưa lưu được."),
    "MEDIA_TOO_LONG": ErrorSpec(422, "Video dài hơn 30 phút."),
    "MEDIA_PROBE_FAILED": ErrorSpec(422, "Hệ thống không đọc được video này."),
    "CONSENT_REQUIRED": ErrorSpec(422, "Cần xác nhận quyền dùng giọng."),
    "MOS_SET_CLOSED": ErrorSpec(409, "Bộ khảo sát đã đóng, chưa nhận thêm người nghe."),
    "INVOICE_NOT_AVAILABLE": ErrorSpec(409, "Đơn chưa thanh toán thành công nên chưa có hoá đơn."),
    "VOICE_SAMPLE_INVALID": ErrorSpec(422, "Mẫu giọng chưa dùng được."),
    "QUEUE_FULL": ErrorSpec(429, "Hệ thống đang bận, chưa nhận thêm video."),
    "GPU_UNAVAILABLE": ErrorSpec(503, "Máy xử lý giọng đang tạm ngừng, bạn thử lại sau ít phút nhé."),
    "DISK_FULL": ErrorSpec(507, "Ổ lưu trữ không còn đủ chỗ trống."),
    "FORBIDDEN": ErrorSpec(403, "Bạn không có quyền thực hiện thao tác này."),
    "INVALID_CREDENTIALS": ErrorSpec(401, "Email hoặc mật khẩu chưa đúng"),
    "ACCOUNT_LOCKED": ErrorSpec(403, "Tài khoản đang bị khoá."),
    "EMAIL_TAKEN": ErrorSpec(409, "Email này đã có tài khoản."),
    "WEAK_PASSWORD": ErrorSpec(422, "Mật khẩu cần dài từ 8 đến 128 ký tự và khác email."),
    "TOKEN_INVALID": ErrorSpec(410, "Link đã hết hạn hoặc đã được dùng."),
    "TOTP_REQUIRED": ErrorSpec(401, "Bạn cần nhập mã xác thực 6 số."),
    "TOTP_INVALID": ErrorSpec(401, "Mã xác thực chưa đúng hoặc đã hết hạn."),
    "RATE_LIMITED": ErrorSpec(429, "Bạn đợi một chút rồi thử lại nhé."),
    "USER_NOT_FOUND": ErrorSpec(404, "Không tìm thấy tài khoản này."),
    "INSUFFICIENT_CREDITS": ErrorSpec(402, "Bạn không đủ credit."),
    "PRICE_CHANGED": ErrorSpec(409, "Số credit cần dùng đã thay đổi, bạn xem lại nhé."),
    "PACK_NOT_FOUND": ErrorSpec(404, "Không tìm thấy gói credit này."),
    "PACK_INACTIVE": ErrorSpec(409, "Gói này đã ngừng bán."),
    "ORDER_NOT_FOUND": ErrorSpec(404, "Không tìm thấy đơn này."),
    "ORDER_NOT_PENDING": ErrorSpec(409, "Đơn đã có kết quả khác."),
    "ORDER_EXPIRED": ErrorSpec(410, "Đơn đã quá hạn thanh toán, bạn chọn gói lại nhé."),
    "ORDER_NOT_REFUNDABLE": ErrorSpec(409, "Chỉ hoàn tiền được đơn đã thanh toán thành công."),
    "RECEIPT_NOT_AVAILABLE": ErrorSpec(409, "Đơn chưa thanh toán thành công nên chưa có hoá đơn."),
    "SIMULATION_DISABLED": ErrorSpec(404, "Thanh toán thử đang tắt."),
    "WEBHOOK_SIGNATURE_INVALID": ErrorSpec(401, "Chữ ký webhook không hợp lệ."),
    "ADJUSTMENT_EXCEEDS_BALANCE": ErrorSpec(422, "Số credit cần trừ lớn hơn số dư khả dụng."),
    "IDEMPOTENCY_KEY_MISMATCH": ErrorSpec(422, "Idempotency-Key này đã dùng cho một yêu cầu khác."),
    "INTERNAL_ERROR": ErrorSpec(500, "Hệ thống gặp lỗi không mong muốn. Bạn thử lại sau nhé."),
}

# Mã kỹ thuật cho lỗi định tuyến của framework (ADR 0203).
FRAMEWORK_ERROR_CODES: dict[str, ErrorSpec] = {
    "NOT_FOUND": ErrorSpec(404, "Không tìm thấy đường dẫn này."),
    "METHOD_NOT_ALLOWED": ErrorSpec(405, "Phương thức này không dùng được cho đường dẫn này."),
}

_ALL_HTTP_CODES: dict[str, ErrorSpec] = {**ERROR_CODES, **FRAMEWORK_ERROR_CODES}


class StageErrorCode(StrEnum):
    """Mã lỗi khâu (dòng "khâu" trong bảng Mã lỗi) cộng STAGE_FAILED của code khung."""

    GPU_OUT_OF_MEMORY = "GPU_OUT_OF_MEMORY"
    MODEL_LOAD_FAILED = "MODEL_LOAD_FAILED"
    NO_SPEECH_DETECTED = "NO_SPEECH_DETECTED"
    LANGUAGE_NOT_SUPPORTED = "LANGUAGE_NOT_SUPPORTED"
    WORKER_LOST = "WORKER_LOST"
    STAGE_TIMEOUT = "STAGE_TIMEOUT"
    FFMPEG_FAILED = "FFMPEG_FAILED"
    TTS_FAILED = "TTS_FAILED"
    STAGE_FAILED = "STAGE_FAILED"


STAGE_ERROR_CODES: dict[str, str] = {
    "GPU_OUT_OF_MEMORY": "Hết bộ nhớ GPU, kể cả sau khi hạ cấu hình.",
    "MODEL_LOAD_FAILED": "Không nạp được model.",
    "NO_SPEECH_DETECTED": "Không tìm thấy lời thoại trong video.",
    "LANGUAGE_NOT_SUPPORTED": (
        "Ngôn ngữ trong video chưa được hỗ trợ. Bạn chọn ngôn ngữ thủ công rồi chạy lại."
    ),
    "WORKER_LOST": "Máy xử lý mất kết nối giữa chừng.",
    "STAGE_TIMEOUT": "Khâu xử lý chạy quá thời gian cho phép.",
    "FFMPEG_FAILED": "ffmpeg báo lỗi khi xử lý âm thanh hoặc video.",
    "TTS_FAILED": "Không sinh được giọng đọc.",
    "STAGE_FAILED": "Khâu xử lý gặp lỗi không lường trước.",
}


def error_spec(code: str) -> ErrorSpec:
    """Tra mã lỗi HTTP; mã lạ là lỗi lập trình nên ném KeyError ngay."""
    try:
        return _ALL_HTTP_CODES[code]
    except KeyError:
        raise KeyError(f"Mã lỗi không có trong bảng mã lỗi chốt: {code!r}") from None


def http_status_for(code: str) -> int:
    return error_spec(code).status


class ApiError(Exception):
    """Lỗi nghiệp vụ trả về client theo định dạng chung.

    status lấy từ bảng mã lỗi; message mặc định là câu tiếng Việt của mã; details luôn là object.
    headers dùng cho Retry-After (RATE_LIMITED) hay WWW-Authenticate nếu cần.
    """

    def __init__(
        self,
        code: str,
        message: str | None = None,
        details: Mapping[str, Any] | None = None,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        spec = error_spec(str(code))
        self.code: str = str(code)
        self.status_code: int = spec.status
        self.message: str = message if message is not None else spec.message
        self.details: dict[str, Any] = dict(details) if details else {}
        self.headers: dict[str, str] = dict(headers) if headers else {}
        super().__init__(f"{self.code}: {self.message}")

    def to_body(self) -> dict[str, Any]:
        return error_body(self.code, self.message, self.details)


def error_body(code: str, message: str, details: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Body lỗi đúng định dạng chung."""
    return {"error": {"code": code, "message": message, "details": dict(details) if details else {}}}


def validation_error(
    fields: Iterable[tuple[str, str] | Mapping[str, str]],
    message: str | None = None,
) -> ApiError:
    """400 VALIDATION_ERROR với details.fields = [{field, issue}]."""
    items: list[dict[str, str]] = []
    for entry in fields:
        if isinstance(entry, Mapping):
            items.append({"field": str(entry["field"]), "issue": str(entry["issue"])})
        else:
            field, issue = entry
            items.append({"field": field, "issue": issue})
    return ApiError("VALIDATION_ERROR", message, {"fields": items})


def rate_limited(retry_after: float, message: str | None = None) -> ApiError:
    """429 RATE_LIMITED kèm header Retry-After và details.retry_after (giây, làm tròn lên, tối thiểu 1)."""
    seconds = max(1, math.ceil(retry_after))
    return ApiError(
        "RATE_LIMITED",
        message,
        {"retry_after": seconds},
        headers={"Retry-After": str(seconds)},
    )


def stage_error_payload(
    code: str, message: str | None = None, details: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """Giá trị error của khâu (job.error, job_stages.error, stage.failed, task.error).

    Không phải lỗi HTTP: chỉ là dict {code, message, details}. Mã phải là mã lỗi khâu chốt
    (lỗi riêng của adapter đã được dubcore ánh xạ, mã gốc nằm ở details.adapter_code).
    """
    if code not in STAGE_ERROR_CODES:
        raise KeyError(f"Mã lỗi khâu không có trong danh sách chốt: {code!r}")
    return {
        "code": code,
        "message": message if message is not None else STAGE_ERROR_CODES[code],
        "details": dict(details) if details else {},
    }
