"""Phân trang bằng page (từ 1) và page_size; response gồm items, page, page_size, total.

- Mặc định page_size 20, tối đa 100 (GET /jobs, /credits/ledger, /admin/users, /admin/jobs,
  /admin/billing/transactions); GET /jobs/{job_id}/segments mặc định và tối đa 1000; GET /voices tối đa 200.
- Giá trị ngoài khoảng là lỗi kiểm tra của FastAPI, được đổi thành 400 VALIDATION_ERROR.
- Danh sách mới nhất trước do endpoint tự sắp (ORDER BY ... DESC).

Dùng:

    JobsPage = page_params()                      # dependency mặc định 20 / 100
    SegmentsPage = page_params(default_size=1000, max_size=1000)

    @router.get("/jobs")
    def list_jobs(user: CurrentUser, db: DbSession, paging: Annotated[PageParams, Depends(JobsPage)]):
        stmt = select(Job).where(Job.owner_id == user.id).order_by(Job.created_at.desc())
        items, total = paginate(db, stmt, paging)
"""

from __future__ import annotations

import inspect
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Annotated, Any, TypeVar

from fastapi import Query
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

T = TypeVar("T")

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100


@dataclass(frozen=True, slots=True)
class PageParams:
    page: int
    page_size: int

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size

    @property
    def limit(self) -> int:
        return self.page_size


def page_params(
    *, default_size: int = DEFAULT_PAGE_SIZE, max_size: int = MAX_PAGE_SIZE
) -> Callable[..., PageParams]:
    """Tạo dependency đọc ?page=&page_size= với giới hạn riêng.

    Chữ ký của dependency gán tường minh (__signature__) bằng đối tượng chú thích thật, vì với
    `from __future__ import annotations` FastAPI chỉ giải được chú thích dạng chuỗi theo tên ở mức module,
    không thấy biến cục bộ như max_size.
    """
    if not 1 <= default_size <= max_size:
        raise ValueError("default_size phải nằm trong [1, max_size]")

    def dependency(page: int = 1, page_size: int = default_size) -> PageParams:
        return PageParams(page=page, page_size=page_size)

    page_annotation = Annotated[int, Query(ge=1, description="Trang, bắt đầu từ 1")]
    size_annotation = Annotated[
        int, Query(ge=1, le=max_size, description=f"Số mục mỗi trang, tối đa {max_size}")
    ]
    dependency.__signature__ = inspect.Signature(  # type: ignore[attr-defined]
        parameters=[
            inspect.Parameter("page", inspect.Parameter.KEYWORD_ONLY, default=1, annotation=page_annotation),
            inspect.Parameter(
                "page_size", inspect.Parameter.KEYWORD_ONLY, default=default_size, annotation=size_annotation
            ),
        ],
        return_annotation=PageParams,
    )
    return dependency


# Dependency mặc định (20 / 100).
default_page = page_params()


def paginate(
    db: Session, stmt: Select[Any], params: PageParams, *, scalars: bool = True
) -> tuple[list[Any], int]:
    """Chạy stmt theo trang và đếm tổng (bỏ ORDER BY khi đếm). scalars=False trả Row thay vì đối tượng."""
    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = int(db.scalar(count_stmt) or 0)
    paged = stmt.limit(params.limit).offset(params.offset)
    items = list(db.scalars(paged).all()) if scalars else list(db.execute(paged).all())
    return items, total


def page_dict(items: Sequence[Any], params: PageParams, total: int) -> dict[str, Any]:
    """Body chuẩn {items, page, page_size, total}."""
    return {"items": list(items), "page": params.page, "page_size": params.page_size, "total": total}
