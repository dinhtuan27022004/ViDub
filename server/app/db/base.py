"""Base khai báo của SQLAlchemy 2 với quy ước đặt tên ràng buộc và ánh xạ kiểu PostgreSQL.

Kiểu mặc định theo chú thích Mapped[...]: str -> TEXT, int -> INTEGER, float -> DOUBLE PRECISION (FLOAT8),
datetime -> TIMESTAMPTZ, dict/list -> JSONB. SMALLINT, BIGINT ghi rõ ở từng cột.
Enum lưu dạng TEXT + CHECK có tên (`check_in`), xem docs/adr/0200-enum-text-check.md.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from enum import Enum
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Double, Integer, MetaData, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase

# Tên ràng buộc ổn định để migration và test tra được: pk_jobs, fk_jobs_owner_id_users,
# uq_users_email, ix_jobs_status_created_at, ck_jobs_status.
NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = {
        str: Text(),
        int: Integer(),
        float: Double(),
        datetime: DateTime(timezone=True),
        dict[str, Any]: JSONB(),
        list[dict[str, Any]]: JSONB(),
        list[Any]: JSONB(),
        dict[str, str]: JSONB(),
    }


def enum_values(values: type[Enum] | Iterable[Any]) -> list[Any]:
    """Danh sách giá trị của một Enum (hoặc một dãy giá trị); chuỗi giữ chuỗi, số nguyên giữ số."""
    if isinstance(values, type) and issubclass(values, Enum):
        return [member.value for member in values]
    return list(values)


def _render_literal(value: Any) -> str:
    if isinstance(value, bool):
        raise TypeError("CHECK IN không dùng cho giá trị bool")
    if isinstance(value, int):
        return str(value)
    text = str(value)
    if "'" in text:
        raise ValueError(f"giá trị enum không được chứa dấu nháy: {text!r}")
    return f"'{text}'"


def check_in(column: str, values: type[Enum] | Iterable[Any], name: str) -> CheckConstraint:
    """CHECK (column IN ('a', 'b')) đặt tên ck_<bảng>_<name>; cột NULL vẫn qua (theo SQL)."""
    rendered = ", ".join(_render_literal(value) for value in enum_values(values))
    return CheckConstraint(f"{column} IN ({rendered})", name=name)
