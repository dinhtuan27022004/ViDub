"""Session CSDL (khoá hàng, ID không trùng, việc khởi động), mật khẩu argon2id, TOTP, OpenAPI."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import pytest
from fastapi import APIRouter, Query
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.auth import passwords, totp
from app.auth.attempts import purge_old_login_attempts, record_login_attempt
from app.db.models import Job, LoginAttempt, User
from app.db.session import SessionLocal, lock_job, lock_user, session_scope, unique_id
from app.errors import ApiError
from app.ids import SYSTEM_USER_ID, IdPrefix, is_valid_id
from app.lifecycle import STARTUP_TASKS, register_startup_task, run_startup_tasks
from app.main import create_app
from tests.conftest import SERVER_DIR, Account


# ---- Session và khoá ----
def test_unique_id_uses_model_prefix(db: Session) -> None:
    assert is_valid_id(unique_id(db, Job), IdPrefix.JOB)
    assert is_valid_id(unique_id(db, User), IdPrefix.USER)
    with pytest.raises(TypeError, match="__id_prefix__"):
        unique_id(db, LoginAttempt)


def test_lock_job_blocks_concurrent_writer(
    make_user: Callable[..., Account], make_job: Callable[..., str]
) -> None:
    job_id = make_job(make_user(), with_files=False)
    order: list[str] = []
    first_locked = threading.Event()

    def holder() -> None:
        with session_scope() as session:
            job = lock_job(session, job_id)
            assert job is not None
            first_locked.set()
            time.sleep(0.5)
            job.title = "giữ khoá trước"
            order.append("holder")

    thread = threading.Thread(target=holder)
    thread.start()
    first_locked.wait(5)
    with session_scope() as session:
        job = lock_job(session, job_id)  # chờ holder commit
        assert job is not None
        order.append("waiter")
        assert job.title == "giữ khoá trước"  # populate_existing: đọc bản mới nhất
    thread.join(5)
    assert order == ["holder", "waiter"]


def test_lock_job_uses_no_key_update(
    make_user: Callable[..., Account], make_job: Callable[..., str], owner_engine: Any
) -> None:
    """Khoá job không chặn transaction khác thêm dòng con (khoá ngoại cần FOR KEY SHARE)."""
    owner = make_user()
    job_id = make_job(owner, with_files=False)
    with session_scope() as session:
        assert lock_job(session, job_id) is not None
        with owner_engine.begin() as other:
            other.execute(text("SET LOCAL lock_timeout = '1s'"))
            other.execute(
                text(
                    "INSERT INTO tasks (id, job_id, owner_id, action, status) "
                    "VALUES ('task_00000001', :job, :owner, 'address_suggest', 'queued')"
                ),
                {"job": job_id, "owner": owner.id},
            )
            # Hai transaction cùng khoá một job thì vẫn phải chờ nhau.
            with pytest.raises(OperationalError):
                other.execute(text("SELECT id FROM jobs WHERE id = :job FOR NO KEY UPDATE"), {"job": job_id})


def test_lock_helpers_return_none_when_missing(db: Session) -> None:
    assert lock_job(db, "job_zzzzzzzz") is None
    user = lock_user(db, SYSTEM_USER_ID)
    assert user is not None and user.email == "service@localhost"


def test_session_scope_rolls_back_on_error(db_reset: Any) -> None:
    with pytest.raises(RuntimeError), session_scope() as session:
        session.add(LoginAttempt(email="a@example.com", scope="user", ip="1.1.1.1", ok=False))
        session.flush()
        raise RuntimeError("lỗi giữa chừng")
    with SessionLocal() as session:
        assert session.scalar(select(LoginAttempt.id)) is None


def test_session_timezone_is_utc(db: Session) -> None:
    assert db.scalar(text("SHOW timezone")) == "UTC"
    now = db.scalar(text("SELECT now()"))
    assert now.tzinfo is not None and now.utcoffset() == timedelta(0)


# ---- login_attempts và việc khởi động ----
def test_record_and_purge_login_attempts(db: Session) -> None:
    record_login_attempt(db, email=" MinhAnh@Example.com ", scope="user", ip="1.2.3.4", ok=False)
    old = record_login_attempt(db, email="cu@example.com", scope="admin", ip="1.2.3.4", ok=True)
    db.flush()
    old.created_at = datetime.now(UTC) - timedelta(days=31)
    db.commit()
    assert purge_old_login_attempts(db) == 1
    db.commit()
    rows = db.scalars(select(LoginAttempt)).all()
    assert [(row.email, row.scope, row.ok) for row in rows] == [("minhanh@example.com", "user", False)]


def test_startup_tasks_isolated_failures(db_reset: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    # Chỉ giữ việc gốc: module khác (billing) đăng ký thêm việc khởi động khi được import, tuỳ thứ tự test.
    monkeypatch.setattr(
        "app.lifecycle.STARTUP_TASKS", {"purge_old_login_attempts": STARTUP_TASKS["purge_old_login_attempts"]}
    )

    def broken(_db: Session) -> None:
        raise RuntimeError("hỏng")

    register_startup_task("hong", broken)
    results = run_startup_tasks()
    assert results == {"purge_old_login_attempts": True, "hong": False}


# ---- Mật khẩu ----
def test_password_hash_and_verify() -> None:
    hashed = passwords.hash_password("matkhau-cua-minh-anh")
    assert hashed.startswith("$argon2id$")
    assert passwords.verify_password(hashed, "matkhau-cua-minh-anh")
    assert not passwords.verify_password(hashed, "sai-mat-khau")
    assert not passwords.verify_password(None, "bat-ky")
    assert not passwords.verify_password("khong-phai-argon2", "x")
    assert passwords.needs_rehash("khong-phai-argon2")


def test_password_policy() -> None:
    passwords.validate_password("12345678", "a@example.com")
    for bad, reason in [
        ("1234567", "too_short"),
        ("x" * 129, "too_long"),
        ("A@Example.com", "same_as_email"),
    ]:
        with pytest.raises(ApiError) as info:
            passwords.validate_password(bad, "a@example.com")
        assert info.value.code == "WEAK_PASSWORD"
        assert info.value.status_code == 422
        assert info.value.details["reason"] == reason


def test_production_password_parameters(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.settings import get_settings

    for name in ("PASSWORD_HASH_TIME_COST", "PASSWORD_HASH_MEMORY_KIB", "PASSWORD_HASH_PARALLELISM"):
        monkeypatch.delenv(name)
    get_settings.cache_clear()
    hashed = passwords.hash_password("mat-khau-that")
    assert "$argon2id$v=19$m=65536,t=6,p=4$" in hashed
    assert passwords.verify_password(hashed, "mat-khau-that")


# ---- TOTP ----
def test_totp_secret_encryption_round_trip() -> None:
    secret = totp.generate_secret()
    assert len(secret) == 32
    encrypted = totp.encrypt_secret(secret)
    assert secret not in encrypted
    assert totp.decrypt_secret(encrypted) == secret
    with pytest.raises(ValueError, match="SECRET_KEY"):
        totp.decrypt_secret("hong-" + encrypted)


def test_totp_verify_window_and_replay(redis_client: Any) -> None:
    secret = totp.generate_secret()
    at = datetime(2026, 10, 8, 14, 32, 20, tzinfo=UTC)
    code = totp.current_code(secret, at)
    assert totp.verify_code(secret, code, at)
    assert totp.verify_code(secret, code, at + timedelta(seconds=30))  # lệch một chu kỳ
    assert not totp.verify_code(secret, code, at + timedelta(seconds=90))
    assert not totp.verify_code(secret, "12345", at)
    assert not totp.verify_code(secret, "abcdef", at)
    now_code = totp.current_code(secret)
    assert totp.verify_code_once("usr_9q2w7e4r", secret, now_code)
    assert not totp.verify_code_once("usr_9q2w7e4r", secret, now_code)  # không dùng lại
    assert totp.verify_code_once("usr_4k8m2q7x", secret, now_code)  # tài khoản khác


def test_totp_provisioning_and_qr() -> None:
    secret = totp.generate_secret()
    uri = totp.provisioning_uri(secret, "quantri@example.com")
    assert uri.startswith("otpauth://totp/")
    assert "quantri%40example.com" in uri and f"secret={secret}" in uri
    qr = totp.qr_ascii(uri)
    assert len(qr.splitlines()) > 10


# ---- OpenAPI ----
def test_openapi_module_prints_json() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "app.openapi"],
        capture_output=True,
        text=True,
        cwd=SERVER_DIR,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    document = json.loads(result.stdout)
    assert document["openapi"].startswith("3.")
    assert document["info"]["title"] == "ViDub API"
    assert "/api/v1/health" in document["paths"]
    assert "HTTPValidationError" not in document["components"]["schemas"]
    assert "ErrorResponse" in document["components"]["schemas"]


def test_openapi_replaces_422_with_400_error_envelope() -> None:
    app = create_app()
    router = APIRouter()

    @router.get("/api/v1/_o/items")
    def items(page: Annotated[int, Query(ge=1)] = 1) -> dict[str, int]:
        return {"page": page}

    app.include_router(router)
    operation = app.openapi()["paths"]["/api/v1/_o/items"]["get"]
    assert "422" not in operation["responses"]
    assert operation["responses"]["400"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/ErrorResponse"
    }
    assert app.openapi_url == "/api/v1/openapi.json"
    assert app.docs_url == "/api/v1/docs"
