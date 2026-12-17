"""Schema dùng chung: định dạng lỗi, phân trang, cảnh báo, kiểu thời gian, tiền và credit.

- `UtcDateTime`: thời điểm hệ thống, JSON dạng "2026-10-07T10:35:02Z"; giá trị chưa có trả null.
- `MediaTime`: giây trong media, làm tròn 2 chữ số khi trả JSON (83.42).
- `Credits`, `Vnd`: số nguyên; trường tiền kết thúc bằng `_vnd`, frontend tự hiển thị 279.000đ.
- `Page[T]`: {items, page, page_size, total}; `ItemList[T]`: {items} cho danh sách nhỏ không phân trang.
- `ErrorResponse`: {"error": {code, message, details}}; khai báo trong `responses=` của endpoint bằng
  `error_responses(404, 409)`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

from app.core.timeutil import iso_utc, round_media_time
from app.errors import ERROR_CODES, FRAMEWORK_ERROR_CODES

T = TypeVar("T")


def _serialize_datetime(value: datetime) -> str:
    result = iso_utc(value)
    assert result is not None
    return result


def _serialize_media_time(value: float) -> float:
    result = round_media_time(value)
    assert result is not None
    return result


UtcDateTime = Annotated[
    datetime,
    PlainSerializer(_serialize_datetime, return_type=str, when_used="json"),
    Field(json_schema_extra={"format": "date-time", "examples": ["2026-10-07T10:35:02Z"]}),
]
MediaTime = Annotated[
    float,
    PlainSerializer(_serialize_media_time, return_type=float, when_used="json"),
    Field(description="Giây trong media, làm tròn 2 chữ số", examples=[83.42]),
]
Credits = Annotated[int, Field(description="Số credit (số nguyên)", examples=[6])]
Vnd = Annotated[int, Field(ge=0, description="Số tiền tính bằng đồng (số nguyên)", examples=[279000])]


class ApiModel(BaseModel):
    """Base cho schema response: cho phép tạo từ đối tượng ORM (from_attributes)."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class RequestModel(BaseModel):
    """Base cho body request: từ chối trường lạ (400 VALIDATION_ERROR)."""

    model_config = ConfigDict(extra="forbid")


class FieldIssue(BaseModel):
    field: str = Field(description="Đường dẫn trường lỗi, ví dụ options.tts.adapter hoặc segments[3].start")
    issue: str = Field(description="Mô tả lỗi bằng tiếng Việt")


class ErrorBody(BaseModel):
    code: str = Field(description="Mã lỗi ổn định, viết hoa nối gạch dưới", examples=["JOB_NOT_FOUND"])
    message: str = Field(description="Câu tiếng Việt hiển thị được cho người dùng")
    details: dict[str, Any] = Field(default_factory=dict, description="Thông tin thêm, {} khi không có")


class ErrorResponse(BaseModel):
    """Định dạng lỗi chung của mọi endpoint."""

    error: ErrorBody


class ApiWarning(BaseModel):
    """Cảnh báo trong response thành công (hiện có VI_TOO_LONG kèm segment_id)."""

    model_config = ConfigDict(extra="allow")

    code: str = Field(examples=["VI_TOO_LONG"])
    segment_id: str | None = None
    message: str | None = None


class Page(BaseModel, Generic[T]):
    """Danh sách có phân trang."""

    items: list[T]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total: int = Field(ge=0)


class ItemList(BaseModel, Generic[T]):
    """Danh sách nhỏ không phân trang (ví dụ speakers)."""

    items: list[T]


class CreditsBrief(ApiModel):
    """Số dư dùng ở đăng nhập, /auth/me, đăng ký: balance là số dư khả dụng, held là phần đang giữ."""

    balance: Credits
    held: Credits
    low_balance: bool


def error_responses(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """Khai báo response lỗi cho OpenAPI: responses=error_responses(401, 404)."""
    descriptions: dict[int, list[str]] = {}
    for code, spec in {**ERROR_CODES, **FRAMEWORK_ERROR_CODES}.items():
        descriptions.setdefault(spec.status, []).append(code)
    result: dict[int | str, dict[str, Any]] = {}
    for status in statuses:
        codes = ", ".join(sorted(descriptions.get(status, [])))
        result[status] = {"model": ErrorResponse, "description": f"Lỗi ({codes})" if codes else "Lỗi"}
    return result
