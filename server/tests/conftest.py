"""Hạ tầng test của server.

- CSDL `dub_test` (đổi bằng DUB_TEST_DB_NAME): đầu phiên test xoá schema public rồi `alembic upgrade head`
  bằng role chủ; app kết nối bằng role dub_app như máy thật. Một khoá tư vấn (pg_advisory_lock) giữ suốt phiên
  nên hai lần chạy pytest cùng lúc sẽ chạy lần lượt thay vì phá dữ liệu của nhau.
- Mỗi test dùng CSDL (fixture `db_reset`, kéo theo bởi `db`, `client`, `make_user`...) bắt đầu từ CSDL sạch:
  TRUNCATE mọi bảng rồi nạp lại các dòng do migration tạo (tài khoản hệ thống, cài đặt giá mặc định).
- Redis DB 15 (TEST_REDIS_URL) được FLUSHDB trước mỗi test dùng Redis (`redis_client`, `client`).
- DUB_DATA_DIR là thư mục tạm riêng cho từng test.
- Factory: `make_user`, `make_admin` (có secret TOTP), `make_job` (dòng jobs + 7 khâu + thư mục job),
  `login_user`, `login_admin`, `api_key_headers`, đồng hồ giả `fake_clock`.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

# ---- Môi trường test: đặt trước khi import app ----
_PG_PORT = os.environ.get("DUB_PG_PORT", "15432")
_REDIS_PORT = os.environ.get("DUB_REDIS_PORT", "16379")
TEST_DB_NAME = os.environ.get("DUB_TEST_DB_NAME", "dub_test")
TEST_OWNER_URL = os.environ.get(
    "TEST_MIGRATION_DATABASE_URL",
    f"postgresql+psycopg://dub_owner:dub_owner@127.0.0.1:{_PG_PORT}/{TEST_DB_NAME}",
)
TEST_APP_URL = os.environ.get(
    "TEST_DATABASE_URL",
    f"postgresql+psycopg://dub_app:dub_app@127.0.0.1:{_PG_PORT}/{TEST_DB_NAME}",
)
TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", f"redis://127.0.0.1:{_REDIS_PORT}/15")
TEST_SECRET_KEY = "khoa-bi-mat-chi-dung-cho-test-vidub-0123456789"
TEST_API_KEY = "khoa-api-chi-dung-cho-test-vidub"
TEST_PASSWORD = "matkhau-thu-nghiem-123"
TEST_ORIGIN = "http://testserver"
# Khoá tư vấn giữ suốt phiên test (khác khoá của migration).
TEST_SESSION_LOCK_KEY = 72026100799

if not re.search(r"test", TEST_DB_NAME):
    raise RuntimeError(f"Từ chối chạy test trên CSDL {TEST_DB_NAME!r}: tên phải chứa 'test'")
if not re.search(r"/(1[0-5]|[1-9])$", TEST_REDIS_URL):
    raise RuntimeError(f"Từ chối chạy test trên Redis DB 0: {TEST_REDIS_URL!r}")

os.environ.update(
    {
        "DATABASE_URL": TEST_APP_URL,
        "MIGRATION_DATABASE_URL": TEST_OWNER_URL,
        "REDIS_URL": TEST_REDIS_URL,
        "SECRET_KEY": TEST_SECRET_KEY,
        "API_KEY": TEST_API_KEY,
        "DUB_PROFILE": "dev",
        "DUB_APP_DB_ROLE": "dub_app",
        "COOKIE_SECURE": "false",
        # .env của máy có thể bật SePay thật: test luôn bắt đầu từ thanh toán thử (từng test tự đổi cổng).
        "PAYMENT_PROVIDER": "simulated",
        "PAYMENT_WEBHOOK_SECRET": "",
        "SEPAY_BANK": "",
        "SEPAY_ACCOUNT_NUMBER": "",
        "SEPAY_ACCOUNT_NAME": "",
        # argon2id rẻ cho test (tham số thật đo ở test_passwords).
        "PASSWORD_HASH_TIME_COST": "1",
        "PASSWORD_HASH_MEMORY_KIB": "8",
        "PASSWORD_HASH_PARALLELISM": "1",
    }
)
# .env của máy có thể bật Gmail SMTP thật: test không bao giờ gửi thư thật (các địa chỉ @example.com bị Gmail
# trả thư báo lỗi "Mail Delivery Subsystem" về hộp thư người gửi). Thư ghi vào hộp thư cục bộ; test_mail tự
# dựng máy chủ SMTP giả khi cần.
for _name in [n for n in os.environ if n.startswith("SMTP_")] + ["MAIL_FROM"]:
    os.environ.pop(_name, None)

from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import Engine, create_engine, insert, select, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from alembic import command  # noqa: E402
from app.auth import totp  # noqa: E402
from app.auth.passwords import hash_password  # noqa: E402
from app.auth.sessions import ADMIN_COOKIE, ADMIN_COOKIE_PATH, USER_COOKIE, sign_session  # noqa: E402
from app.core import storage  # noqa: E402
from app.core.enums import (  # noqa: E402
    STAGE_ORDER,
    STAGE_QUEUE,
    SessionKind,
    StageStatus,
    UserRole,
    UserStatus,
)
from app.core.redis import get_redis, reset_redis_clients  # noqa: E402
from app.core.timeutil import FakeClock, set_clock  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.models import ALL_TABLES, APPEND_ONLY_TABLES, Job, JobStage, User  # noqa: E402
from app.db.session import SessionLocal, reset_engines, session_scope, unique_id  # noqa: E402
from app.settings import get_settings  # noqa: E402

SERVER_DIR = Path(__file__).resolve().parents[1]

DEFAULT_JOB_OPTIONS: dict[str, Any] = {
    "source_lang": "auto",
    "diarize": {"enabled": True, "min_speakers": None, "max_speakers": None},
    "translation": {"adapter": "qwen25_hf", "max_chars_per_second": 17, "glossary": []},
    "tts": {"adapter": "indextts25_vi", "duration_mode": 2, "default_voice": "clone"},
    "mix": {"ducking_db": -12, "max_atempo": 1.3, "burn_subtitles": False},
}


def alembic_config(url: str) -> Config:
    """Cấu hình alembic chạy trên URL cho trước (role chủ)."""
    config = Config(str(SERVER_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(SERVER_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", url)
    config.attributes["configure_logger"] = False
    config.attributes["app_db_role"] = "dub_app"
    return config


def recreate_schema(engine: Engine) -> None:
    """Xoá sạch schema public (kể cả alembic_version) để chạy migration từ đầu."""
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL lock_timeout = '60s'"))
        connection.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
        connection.execute(text("GRANT USAGE ON SCHEMA public TO PUBLIC"))


@dataclass
class MigratedDatabase:
    owner_engine: Engine
    baseline: dict[str, list[dict[str, Any]]]
    serial_columns: dict[str, list[str]]
    sequences: dict[str, int]
    superuser: bool

    def reset(self) -> None:
        """Xoá dữ liệu mọi bảng, đặt lại sequence rồi nạp lại các dòng do migration tạo.

        Dùng DELETE thay cho TRUNCATE: TRUNCATE tạo file mới và fsync từng bảng, rất chậm trên ổ HDD.
        Trigger chỉ thêm dòng (và khoá ngoại) được tắt trong transaction dọn dẹp này.
        """
        ordered = [table.name for table in reversed(Base.metadata.sorted_tables)]
        with self.owner_engine.begin() as connection:
            connection.execute(text("SET LOCAL lock_timeout = '20s'"))
            if self.superuser:
                connection.execute(text("SET LOCAL session_replication_role = replica"))
            else:
                for table_name in APPEND_ONLY_TABLES:
                    trigger = f"trg_{table_name}_append_only"
                    connection.execute(text(f"ALTER TABLE {table_name} DISABLE TRIGGER {trigger}"))
            for table_name in ordered:
                connection.execute(text(f"DELETE FROM {table_name}"))
            if not self.superuser:
                for table_name in APPEND_ONLY_TABLES:
                    trigger = f"trg_{table_name}_append_only"
                    connection.execute(text(f"ALTER TABLE {table_name} ENABLE TRIGGER {trigger}"))
            for sequence, start in self.sequences.items():
                connection.execute(
                    text("SELECT setval(:seq, :start, false)"), {"seq": sequence, "start": start}
                )
            for table_name, rows in self.baseline.items():
                if not rows:
                    continue
                connection.execute(insert(Base.metadata.tables[table_name]), rows)
                for column in self.serial_columns.get(table_name, []):
                    connection.execute(
                        text(
                            f"SELECT setval(pg_get_serial_sequence('{table_name}', '{column}'), "
                            f"COALESCE((SELECT MAX({column}) FROM {table_name}), 0) + 1, false)"
                        )
                    )


@pytest.fixture(scope="session")
def migrated_db() -> Iterator[MigratedDatabase]:
    """CSDL test đã nâng tới head; giữ khoá tư vấn suốt phiên test."""
    owner_engine = create_engine(TEST_OWNER_URL, poolclass=NullPool)
    lock_connection = owner_engine.connect()
    lock_connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": TEST_SESSION_LOCK_KEY})
    lock_connection.commit()
    try:
        recreate_schema(owner_engine)
        command.upgrade(alembic_config(TEST_OWNER_URL), "head")
        baseline: dict[str, list[dict[str, Any]]] = {}
        serial_columns: dict[str, list[str]] = {}
        with owner_engine.connect() as connection:
            for table_name in ALL_TABLES:
                table = Base.metadata.tables[table_name]
                rows = [dict(row._mapping) for row in connection.execute(select(table))]
                baseline[table_name] = rows
                serial_columns[table_name] = [
                    row[0]
                    for row in connection.execute(
                        text(
                            "SELECT column_name FROM information_schema.columns "
                            "WHERE table_schema = 'public' AND table_name = :table "
                            "AND column_default LIKE 'nextval(%' AND data_type IN ('integer', 'bigint')"
                        ),
                        {"table": table_name},
                    )
                ]
            sequences = {
                f"public.{name}": int(start)
                for name, start in connection.execute(
                    text("SELECT sequencename, start_value FROM pg_sequences WHERE schemaname = 'public'")
                )
            }
            superuser = bool(
                connection.execute(
                    text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
                ).scalar()
            )
        reset_engines()
        yield MigratedDatabase(owner_engine, baseline, serial_columns, sequences, superuser)
    finally:
        reset_engines()
        lock_connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": TEST_SESSION_LOCK_KEY})
        lock_connection.commit()
        lock_connection.close()
        owner_engine.dispose()


@pytest.fixture(autouse=True)
def _isolated_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Mỗi test có DUB_DATA_DIR riêng và Settings đọc lại từ biến môi trường."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setenv("DUB_DATA_DIR", str(data_dir))
    get_settings.cache_clear()
    yield data_dir
    set_clock(None)
    get_settings.cache_clear()


@pytest.fixture
def data_dir(_isolated_settings: Path) -> Path:
    return _isolated_settings


@pytest.fixture
def db_reset(migrated_db: MigratedDatabase) -> MigratedDatabase:
    """CSDL sạch cho test này."""
    migrated_db.reset()
    return migrated_db


@pytest.fixture
def db(db_reset: MigratedDatabase) -> Iterator[Session]:
    """Session của role ứng dụng dub_app (như API); test tự commit khi cần."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture
def owner_engine(migrated_db: MigratedDatabase) -> Engine:
    """Engine của role chủ (dub_owner) cho test cần quyền cao hơn dub_app."""
    return migrated_db.owner_engine


@pytest.fixture
def redis_client() -> Iterator[Any]:
    """Redis DB test đã FLUSHDB."""
    reset_redis_clients()
    client = get_redis()
    client.flushdb()
    yield client
    reset_redis_clients()


@pytest.fixture
def app(db_reset: MigratedDatabase, redis_client: Any) -> Any:
    from app.main import create_app

    return create_app()


@pytest.fixture
def client(app: Any) -> Iterator[TestClient]:
    """TestClient chạy lifespan; mặc định gửi Origin cùng host để qua kiểm Origin của request ghi."""
    with TestClient(app, base_url=TEST_ORIGIN, headers={"Origin": TEST_ORIGIN}) as test_client:
        yield test_client


@dataclass(frozen=True)
class Account:
    id: str
    email: str
    password: str
    role: str
    display_name: str
    session_version: int = 1
    totp_secret: str | None = None


@pytest.fixture
def make_user(db_reset: MigratedDatabase) -> Callable[..., Account]:
    """Tạo tài khoản trong CSDL test: make_user(email=None, role="user", status="active", balance=0)."""
    counter = {"n": 0}

    def _make(
        email: str | None = None,
        *,
        password: str = TEST_PASSWORD,
        role: str = UserRole.USER.value,
        status: str = UserStatus.ACTIVE.value,
        display_name: str | None = None,
        balance: int = 0,
        session_version: int = 1,
        totp_secret: str | None = None,
    ) -> Account:
        counter["n"] += 1
        email = (email or f"nguoi-dung-{counter['n']}@example.com").lower()
        name = display_name or f"Người dùng {counter['n']}"
        with session_scope() as session:
            user = User(
                id=unique_id(session, User),
                email=email,
                display_name=name,
                password_hash=hash_password(password),
                role=role,
                status=status,
                balance=balance,
                session_version=session_version,
                totp_secret_enc=totp.encrypt_secret(totp_secret) if totp_secret else None,
            )
            session.add(user)
            session.flush()
            user_id = user.id
        return Account(user_id, email, password, role, name, session_version, totp_secret)

    return _make


@pytest.fixture
def make_admin(make_user: Callable[..., Account]) -> Callable[..., Account]:
    """Tạo tài khoản quản trị có secret TOTP (Account.totp_secret là secret gốc để sinh mã)."""

    def _make(email: str | None = None, **kwargs: Any) -> Account:
        secret = kwargs.pop("totp_secret", None) or totp.generate_secret()
        return make_user(
            email or "quantri@example.com",
            role=UserRole.ADMIN.value,
            display_name=kwargs.pop("display_name", "Quản trị viên"),
            totp_secret=secret,
            **kwargs,
        )

    return _make


@pytest.fixture
def login_user() -> Callable[..., str]:
    """Gắn cookie session đã ký cho client (không cần endpoint đăng nhập): login_user(client, account)."""

    def _login(test_client: TestClient, account: Account, *, session_version: int | None = None) -> str:
        token = sign_session(account.id, SessionKind.USER, session_version or account.session_version)
        test_client.cookies.set(USER_COOKIE, token, path="/")
        return token

    return _login


@pytest.fixture
def login_admin() -> Callable[..., str]:
    """Gắn cookie admin_session đã ký cho client: login_admin(client, admin_account)."""

    def _login(test_client: TestClient, account: Account, *, session_version: int | None = None) -> str:
        token = sign_session(account.id, SessionKind.ADMIN, session_version or account.session_version)
        test_client.cookies.set(ADMIN_COOKIE, token, path=ADMIN_COOKIE_PATH)
        return token

    return _login


@pytest.fixture
def api_key_headers() -> dict[str, str]:
    return {"X-API-Key": TEST_API_KEY}


@pytest.fixture
def make_job(db_reset: MigratedDatabase, data_dir: Path) -> Callable[..., str]:
    """Tạo job (dòng jobs + 7 dòng job_stages + thư mục /data/jobs/{job_id}/): trả job_id.

    make_job(owner, status="queued", stages={"extract": "done"}, title="phim_mau_01", ...)
    """

    def _make(
        owner: Account | str,
        *,
        status: str = "queued",
        title: str = "phim_mau_01",
        source_lang: str = "auto",
        input_ext: str = "mp4",
        options: dict[str, Any] | None = None,
        duration: float | None = 312.48,
        run_no: int = 1,
        current_stage: str | None = None,
        is_sample: bool = False,
        archived: bool = False,
        billing_kind: str | None = None,
        stages: dict[str, str] | None = None,
        created_at: datetime | None = None,
        with_files: bool = True,
    ) -> str:
        owner_id = owner if isinstance(owner, str) else owner.id
        job_options = options or {**DEFAULT_JOB_OPTIONS, "source_lang": source_lang}
        with session_scope() as session:
            job = Job(
                id=unique_id(session, Job),
                title=title,
                status=status,
                current_stage=current_stage,
                source_lang=source_lang,
                options=job_options,
                input_filename=f"{title}.{input_ext}",
                input_ext=input_ext,
                duration=duration,
                run_no=run_no,
                is_sample=is_sample,
                archived=archived,
                billing_kind=billing_kind,
                owner_id=owner_id,
            )
            if created_at is not None:
                job.created_at = created_at
            session.add(job)
            session.flush()
            for seq, stage in enumerate(STAGE_ORDER, start=1):
                session.add(
                    JobStage(
                        job_id=job.id,
                        stage=stage.value,
                        seq=seq,
                        status=(stages or {}).get(stage.value, StageStatus.PENDING.value),
                        queue=STAGE_QUEUE[stage].value,
                    )
                )
            job_id = job.id
        if with_files:
            storage.ensure_job_dirs(job_id)
            storage.atomic_write_bytes(storage.input_source_path(job_id, input_ext), b"\x00" * 16)
            storage.atomic_write_json(
                storage.job_json_path(job_id),
                {
                    "schema_version": "1.0",
                    "job_id": job_id,
                    "video": storage.input_source_rel(input_ext),
                    "source_lang": source_lang,
                    "background": "stems/bgm.wav",
                    "options": job_options,
                    "speakers": {},
                    "segments": [],
                },
            )
        return job_id

    return _make


@pytest.fixture
def fake_clock() -> Iterator[FakeClock]:
    """Đồng hồ giả cho app.core.timeutil (cookie, giới hạn tần suất, TOTP, heartbeat)."""
    clock = FakeClock(datetime.now(UTC).replace(microsecond=0))
    set_clock(clock)
    yield clock
    set_clock(None)
