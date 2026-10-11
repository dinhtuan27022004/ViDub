"""Môi trường alembic: chạy migration bằng role chủ (MIGRATION_DATABASE_URL), cấp quyền cho role ứng dụng.

Thứ tự chọn URL: `-x url=...` > `sqlalchemy.url` trong cấu hình > MIGRATION_DATABASE_URL > DATABASE_URL.
Role ứng dụng nhận quyền (ghi vào config.attributes["app_db_role"] cho các migration đọc):
biến DUB_APP_DB_ROLE > user trong DATABASE_URL > "dub_app".
Mỗi lần chạy giữ pg_advisory_lock để hai tiến trình không cùng nâng lược đồ.
"""

from __future__ import annotations

import os
import re
from logging.config import fileConfig

from sqlalchemy import Connection, create_engine, pool, text
from sqlalchemy.engine import make_url

from alembic import context
from app.db import models  # noqa: F401  (đăng ký đủ 23 bảng vào metadata)
from app.db.base import Base
from app.settings import get_settings

config = context.config

if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata

# Khoá tư vấn (advisory lock) riêng cho migration của ViDub.
MIGRATION_LOCK_KEY = 72026100701
_ROLE_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def _database_url() -> str:
    x_args = context.get_x_argument(as_dictionary=True)
    if x_args.get("url"):
        return x_args["url"]
    configured = config.get_main_option("sqlalchemy.url")
    if configured:
        return configured
    return get_settings().migration_database_url


def _app_db_role() -> str:
    role = os.environ.get("DUB_APP_DB_ROLE")
    if not role:
        try:
            role = make_url(get_settings().DATABASE_URL).username
        except Exception:
            role = None
    role = role or "dub_app"
    if not _ROLE_RE.fullmatch(role):
        raise ValueError(f"Tên role ứng dụng không hợp lệ: {role!r}")
    return role


config.attributes.setdefault("app_db_role", _app_db_role())


def run_migrations_offline() -> None:
    """Sinh SQL (alembic upgrade --sql) mà không kết nối CSDL."""
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        transaction_per_migration=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _run(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        transaction_per_migration=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    external = config.attributes.get("connection")
    if external is not None:
        _run(external)
        return
    engine = create_engine(_database_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": MIGRATION_LOCK_KEY})
        connection.commit()
        try:
            _run(connection)
        finally:
            connection.rollback()
            connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": MIGRATION_LOCK_KEY})
            connection.commit()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
