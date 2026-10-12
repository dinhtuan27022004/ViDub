"""Tham số query để trống (Hợp đồng API: “bỏ trống là Tất cả”, ví dụ ?category=&from=&to=).

Ô lọc để trống gửi chuỗi rỗng; coi như không gửi thay vì 400 VALIDATION_ERROR. Dùng làm metadata của
Annotated nên không đổi schema OpenAPI:

    status: Annotated[AdminStatusValue | None, BlankAsNone, Query(...)] = None
    sort: Annotated[AdminUserSort, blank_as("last_active_at"), Query(...)] = "last_active_at"

Giá trị khác rỗng vẫn được kiểm như thường (giá trị lạ là 400). docs/adr/0888-tham-so-loc-de-trong.md.
"""

from __future__ import annotations

from typing import Any

from pydantic import BeforeValidator


def blank_to_none(value: Any) -> Any:
    """Chuỗi rỗng hoặc chỉ có khoảng trắng -> None; giá trị khác giữ nguyên."""
    if isinstance(value, str) and not value.strip():
        return None
    return value


def blank_as(default: Any) -> BeforeValidator:
    """Validator đổi chuỗi rỗng thành giá trị mặc định của tham số (tham số không nhận null)."""

    def _validate(value: Any) -> Any:
        return default if blank_to_none(value) is None else value

    return BeforeValidator(_validate)


BlankAsNone = BeforeValidator(blank_to_none)

__all__ = ["BlankAsNone", "blank_as", "blank_to_none"]
