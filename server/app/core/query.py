"""Tham số query để trống (Hợp đồng API: “bỏ trống là Tất cả”, ví dụ ?category=&from=&to=).

Ô lọc để trống gửi chuỗi rỗng; coi như không gửi thay vì 400 VALIDATION_ERROR. Dùng làm metadata của
Annotated nên không đổi schema OpenAPI:

    status: Annotated[AdminStatusValue | None, BlankAsNone, Query(...)] = None
    sort: Annotated[AdminUserSort, blank_as("last_active_at"), Query(...)] = "last_active_at"

Giá trị khác rỗng vẫn được kiểm như thường (giá trị lạ là 400). docs/adr/0888-tham-so-loc-de-trong.md.
"""

from __future__ import annotations

import unicodedata
from typing import Any

from pydantic import BeforeValidator
from sqlalchemy import ColumnElement, func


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


def _vi_marks() -> tuple[str, str]:
    """Hai chuỗi cùng độ dài cho translate() của PostgreSQL: chữ Việt có dấu và chữ không dấu tương ứng."""
    tones = ("", "\u0300", "\u0301", "\u0303", "\u0309", "\u0323")
    src, dst = "đĐ", "dD"
    for base in "aăâeêioôơuưy":
        plain = unicodedata.normalize("NFD", base)[0]
        for tone in tones:
            char = unicodedata.normalize("NFC", base + tone)
            if char != plain:
                src += char + char.upper()
                dst += plain + plain.upper()
    return src, dst


_MARKED, _PLAIN = _vi_marks()
_FOLD = str.maketrans(_MARKED, _PLAIN)


def contains_text(column: Any, q: str) -> ColumnElement[bool]:
    """Điều kiện tìm q (không rỗng) trong cột chữ, không phân biệt hoa thường.

    q gõ không dấu thì bỏ dấu cả cột ("phim mau" ra "Phim mẫu 01"); q có dấu thì khớp đúng dấu ("mẫu" không ra
    "mau"). Ký tự %, _ và \\ trong q là chữ thường, không phải ký tự đại diện.
    """
    text = unicodedata.normalize("NFC", q.strip())
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    target = func.normalize(column)
    if text == text.translate(_FOLD):
        target = func.translate(target, _MARKED, _PLAIN)
    return target.ilike(f"%{escaped}%", escape="\\")


__all__ = ["BlankAsNone", "blank_as", "blank_to_none", "contains_text"]
