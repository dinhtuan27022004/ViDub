"""Session SQLAlchemy 2 đồng bộ, dependency FastAPI, transaction và khoá hàng.

Mẫu dùng trong endpoint (xem server/README.md):

    @router.post("/jobs/{job_id}/cancel")
    def cancel_job(job: OwnedJob, db: DbSession) -> ...:
        job = lock_job(db, job.id)            # SELECT ... FOR NO KEY UPDATE, thứ tự khoá: jobs rồi users
        ...                                   # đổi dữ liệu
        events.job_status(..., after_commit=db)  # sự kiện chỉ phát sau khi commit thành công
        db.commit()                           # endpoint tự commit; không commit thì rollback khi đóng

- `DbSession` là cách DUY NHẤT lấy session trong endpoint và dependency (scope="function": session đóng
  ngay khi hàm endpoint xong, trước khi gửi response, nên luồng SSE không giữ kết nối CSDL).
- Script và worker dùng `session_scope()` (tự commit khi thoát êm, rollback khi lỗi).
- `run_after_commit(db, fn)` chạy fn sau khi transaction hiện tại commit (phát sự kiện, đẩy Celery).
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Annotated, Any, TypeVar

from fastapi import Depends
from sqlalchemy import Engine, create_engine, event, inspect, literal, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Job, Order, User
from app.ids import new_unique_id
from app.settings import get_settings

logger = logging.getLogger(__name__)

T = TypeVar("T")

_engines: dict[str, Engine] = {}
_sessionmakers: dict[str, sessionmaker[Session]] = {}
_lock = threading.RLock()

_AFTER_COMMIT_KEY = "vidub_after_commit"


def _make_engine(url: str) -> Engine:
    settings = get_settings()
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        connect_args={
            "connect_timeout": settings.DB_CONNECT_TIMEOUT_SEC,
            "application_name": "vidub-server",
            # Giá trị TIMESTAMPTZ trả về theo UTC.
            "options": "-c timezone=UTC",
        },
    )


def get_engine(url: str | None = None) -> Engine:
    """Engine dùng chung theo URL (mặc định DATABASE_URL của role ứng dụng dub_app)."""
    url = url or get_settings().DATABASE_URL
    engine = _engines.get(url)
    if engine is None:
        with _lock:
            engine = _engines.get(url)
            if engine is None:
                engine = _make_engine(url)
                _engines[url] = engine
    return engine


def get_sessionmaker(url: str | None = None) -> sessionmaker[Session]:
    url = url or get_settings().DATABASE_URL
    factory = _sessionmakers.get(url)
    if factory is None:
        with _lock:
            factory = _sessionmakers.get(url)
            if factory is None:
                factory = sessionmaker(
                    bind=get_engine(url),
                    expire_on_commit=False,
                    autoflush=True,
                )
                _sessionmakers[url] = factory
    return factory


def SessionLocal() -> Session:  # noqa: N802 - giữ tên quen thuộc của SQLAlchemy
    """Session mới theo DATABASE_URL hiện hành; người gọi tự đóng (`with SessionLocal() as db:`)."""
    return get_sessionmaker()()


def reset_engines() -> None:
    """Đóng mọi pool kết nối (test, hoặc sau khi fork tiến trình)."""
    with _lock:
        for engine in _engines.values():
            engine.dispose()
        _engines.clear()
        _sessionmakers.clear()


def get_db() -> Iterator[Session]:
    """Dependency FastAPI: một session cho cả request; lỗi thì rollback; luôn đóng.

    Không dùng trực tiếp `Depends(get_db)`: luôn dùng alias `DbSession` để mọi dependency trong một request
    dùng chung một session (khoá cache của FastAPI gồm cả scope).
    """
    db = SessionLocal()
    try:
        yield db
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


DbSession = Annotated[Session, Depends(get_db, scope="function")]


@contextmanager
def session_scope() -> Iterator[Session]:
    """Transaction ngắn cho script và worker: commit khi thoát êm, rollback khi lỗi, luôn đóng."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


# ---- Hành động sau commit ----
def run_after_commit(db: Session, callback: Callable[[], None]) -> None:
    """Chạy callback sau khi transaction hiện tại của db commit; rollback thì bỏ.

    Session chưa mở transaction (dữ liệu đã commit) thì chạy ngay. Callback không được dùng lại db;
    lỗi trong callback chỉ ghi log, không làm hỏng request đã commit.
    """
    if not db.in_transaction():
        _safe_call(callback)
        return
    db.info.setdefault(_AFTER_COMMIT_KEY, []).append(callback)


def _safe_call(callback: Callable[[], None]) -> None:
    try:
        callback()
    except Exception:
        logger.exception("Lỗi khi chạy hành động sau commit")


@event.listens_for(Session, "after_commit")
def _after_commit(db: Session) -> None:
    callbacks: list[Callable[[], None]] = db.info.pop(_AFTER_COMMIT_KEY, [])
    for callback in callbacks:
        _safe_call(callback)


@event.listens_for(Session, "after_rollback")
def _after_rollback(db: Session) -> None:
    db.info.pop(_AFTER_COMMIT_KEY, None)


# ---- Khoá hàng (SELECT ... FOR UPDATE) ----
def _pk_filter(model: type[Any], pk: Any) -> list[Any]:
    columns = inspect(model).primary_key
    values = pk if isinstance(pk, tuple) else (pk,)
    if len(values) != len(columns):
        raise ValueError(f"{model.__name__} cần {len(columns)} giá trị khoá chính")
    return [column == value for column, value in zip(columns, values, strict=True)]


def get_for_update(
    db: Session,
    model: type[T],
    pk: Any,
    *,
    nowait: bool = False,
    skip_locked: bool = False,
    key_update: bool = False,
) -> T | None:
    """Khoá dòng theo khoá chính và đọc lại dữ liệu mới nhất (populate_existing).

    Mặc định là SELECT ... FOR NO KEY UPDATE: vẫn tuần tự hoá mọi transaction cùng khoá dòng này (đổi
    trạng thái job, đổi số dư), nhưng không chặn transaction khác thêm dòng con trỏ tới nó bằng khoá ngoại
    (job_events, segments, tasks, credit_ledger cần FOR KEY SHARE). Chỉ dùng key_update=True (FOR UPDATE)
    khi sắp xoá dòng hoặc đổi khoá chính. Thứ tự khoá cố định để tránh deadlock: jobs rồi users (rồi orders,
    credit_holds).
    """
    stmt = (
        select(model)
        .where(*_pk_filter(model, pk))
        .with_for_update(nowait=nowait, skip_locked=skip_locked, key_share=not key_update)
        .execution_options(populate_existing=True)
    )
    return db.scalars(stmt).first()


def lock_job(db: Session, job_id: str) -> Job | None:
    """Khoá dòng jobs (orchestrator, cancel, rerun, approve...). Trả None nếu không có."""
    return get_for_update(db, Job, job_id)


def lock_user(db: Session, user_id: str) -> User | None:
    """Khoá dòng users (CreditService đổi balance). Gọi sau lock_job nếu cần cả hai."""
    return get_for_update(db, User, user_id)


def lock_order(db: Session, order_id: str) -> Order | None:
    """Khoá dòng orders (complete_order, hoàn tiền)."""
    return get_for_update(db, Order, order_id)


# ---- ID không trùng ----
def unique_id(db: Session, model: type[Any]) -> str:
    """ID mới theo `__id_prefix__` của model, kiểm trùng bằng khoá chính trong CSDL."""
    prefix = getattr(model, "__id_prefix__", None)
    if prefix is None:
        raise TypeError(f"{model.__name__} không có __id_prefix__")
    pk_column = inspect(model).primary_key[0]

    def exists(candidate: str) -> bool:
        return db.scalar(select(literal(1)).where(pk_column == candidate)) is not None

    return new_unique_id(prefix, exists)
