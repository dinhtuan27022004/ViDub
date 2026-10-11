"""Dependency quyền: current_user, require_admin, X-API-Key, Origin, kiểm chủ tài nguyên, cookie phiên."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi import APIRouter, FastAPI, Response
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import sessions
from app.auth.deps import (
    AdminUser,
    CurrentUser,
    OptionalAdmin,
    OptionalUser,
    OwnedJob,
    OwnedVoice,
    WritableVoice,
)
from app.auth.sessions import ADMIN_COOKIE, USER_COOKIE, sign_session
from app.core.enums import SessionKind
from app.core.timeutil import FakeClock
from app.db.models import User, Voice
from app.db.session import session_scope
from app.ids import SYSTEM_USER_ID
from app.main import create_app
from tests.conftest import TEST_ORIGIN, Account, MigratedDatabase

LoginFn = Callable[..., str]


def _probe_app() -> FastAPI:
    app = create_app()
    router = APIRouter()

    @router.get("/api/v1/_t/user")
    def user_get(user: CurrentUser) -> dict[str, Any]:
        return {"id": user.id}

    @router.post("/api/v1/_t/user")
    def user_post(user: CurrentUser) -> dict[str, Any]:
        return {"id": user.id}

    @router.get("/api/v1/_t/admin")
    def admin_get(user: AdminUser) -> dict[str, Any]:
        return {"id": user.id}

    @router.post("/api/v1/_t/admin")
    def admin_post(user: AdminUser) -> dict[str, Any]:
        return {"id": user.id}

    @router.post("/api/v1/_t/logout")
    def logout(user: OptionalUser, response: Response) -> dict[str, Any]:
        return {"id": user.id if user else None}

    @router.post("/api/v1/_t/admin-logout")
    def admin_logout(user: OptionalAdmin) -> dict[str, Any]:
        return {"id": user.id if user else None}

    @router.get("/api/v1/jobs/{job_id}/_t")
    def owned_job(job: OwnedJob) -> dict[str, Any]:
        return {"id": job.id}

    @router.get("/api/v1/voices/{voice_id}/_t")
    def owned_voice(voice: OwnedVoice) -> dict[str, Any]:
        return {"id": voice.id}

    @router.patch("/api/v1/voices/{voice_id}/_t")
    def writable_voice(voice: WritableVoice) -> dict[str, Any]:
        return {"id": voice.id}

    app.include_router(router)
    return app


@pytest.fixture
def probe(db_reset: MigratedDatabase, redis_client: Any) -> Iterator[TestClient]:
    with TestClient(_probe_app(), base_url=TEST_ORIGIN, headers={"Origin": TEST_ORIGIN}) as client:
        yield client


def _code(response: Any) -> str:
    return response.json()["error"]["code"]


# ---- Router người dùng ----
def test_user_route_requires_session(probe: TestClient) -> None:
    response = probe.get("/api/v1/_t/user")
    assert response.status_code == 401
    assert _code(response) == "UNAUTHORIZED"


def test_user_session_ok(probe: TestClient, make_user: Callable[..., Account], login_user: LoginFn) -> None:
    account = make_user()
    login_user(probe, account)
    assert probe.get("/api/v1/_t/user").json() == {"id": account.id}
    assert probe.post("/api/v1/_t/user").json() == {"id": account.id}


def test_admin_session_alone_is_401_on_user_router(
    probe: TestClient, make_admin: Callable[..., Account], login_admin: LoginFn
) -> None:
    admin = make_admin()
    login_admin(probe, admin)
    response = probe.get("/api/v1/_t/user")
    assert response.status_code == 401


def test_api_key_is_system_account_on_both_routers(
    probe: TestClient, api_key_headers: dict[str, str]
) -> None:
    assert probe.get("/api/v1/_t/user", headers=api_key_headers).json() == {"id": SYSTEM_USER_ID}
    assert probe.get("/api/v1/_t/admin", headers=api_key_headers).json() == {"id": SYSTEM_USER_ID}
    # Script không gửi Origin: request ghi bằng X-API-Key vẫn được nhận.
    response = probe.post("/api/v1/_t/admin", headers={**api_key_headers, "Origin": ""})
    assert response.status_code == 200


def test_wrong_api_key_is_401_even_with_cookie(
    probe: TestClient, make_user: Callable[..., Account], login_user: LoginFn
) -> None:
    login_user(probe, make_user())
    response = probe.get("/api/v1/_t/user", headers={"X-API-Key": "sai-khoa"})
    assert response.status_code == 401


def test_api_key_not_accepted_in_query(probe: TestClient) -> None:
    from tests.conftest import TEST_API_KEY

    response = probe.get("/api/v1/_t/user", params={"api_key": TEST_API_KEY})
    assert response.status_code == 401


def test_api_key_disabled_when_not_configured(probe: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.settings import get_settings

    monkeypatch.delenv("API_KEY")
    get_settings.cache_clear()
    response = probe.get("/api/v1/_t/user", headers={"X-API-Key": ""})
    assert response.status_code == 401
    response = probe.get("/api/v1/_t/user", headers={"X-API-Key": "bat-ky"})
    assert response.status_code == 401


# ---- Router quản trị ----
def test_admin_route_without_session_is_401(probe: TestClient) -> None:
    response = probe.get("/api/v1/_t/admin")
    assert response.status_code == 401
    assert _code(response) == "UNAUTHORIZED"


def test_user_session_on_admin_route_is_403(
    probe: TestClient, make_user: Callable[..., Account], login_user: LoginFn
) -> None:
    login_user(probe, make_user())
    response = probe.get("/api/v1/_t/admin")
    assert response.status_code == 403
    assert response.json()["error"] == {
        "code": "FORBIDDEN",
        "message": "Bạn không có quyền thực hiện thao tác này.",
        "details": {"reason": "admin_required"},
    }


def test_admin_session_ok(
    probe: TestClient, make_admin: Callable[..., Account], login_admin: LoginFn
) -> None:
    admin = make_admin()
    login_admin(probe, admin)
    assert probe.get("/api/v1/_t/admin").json() == {"id": admin.id}
    assert probe.post("/api/v1/_t/admin").json() == {"id": admin.id}


def test_admin_cookie_of_non_admin_is_403(
    probe: TestClient, make_user: Callable[..., Account], login_admin: LoginFn
) -> None:
    login_admin(probe, make_user())
    response = probe.get("/api/v1/_t/admin")
    assert response.status_code == 403


# ---- Thu hồi phiên ----
def test_session_version_mismatch_is_401(
    probe: TestClient, make_user: Callable[..., Account], login_user: LoginFn, db: Session
) -> None:
    account = make_user()
    login_user(probe, account)
    assert probe.get("/api/v1/_t/user").status_code == 200
    user = db.get(User, account.id)
    assert user is not None
    user.session_version += 1  # đổi mật khẩu hoặc khoá tài khoản
    db.commit()
    assert probe.get("/api/v1/_t/user").status_code == 401


def test_locked_account_is_401(
    probe: TestClient,
    make_user: Callable[..., Account],
    make_admin: Callable[..., Account],
    login_user: LoginFn,
    login_admin: LoginFn,
) -> None:
    locked = make_user(status="locked")
    login_user(probe, locked)
    assert probe.get("/api/v1/_t/user").status_code == 401
    probe.cookies.clear()
    locked_admin = make_admin(status="locked")
    login_admin(probe, locked_admin)
    assert probe.get("/api/v1/_t/admin").status_code == 401


def test_tampered_or_foreign_cookie_is_401(probe: TestClient, make_user: Callable[..., Account]) -> None:
    account = make_user()
    token = sign_session(account.id, SessionKind.USER, 1)
    probe.cookies.set(USER_COOKIE, token[:-2] + ("AA" if not token.endswith("AA") else "BB"))
    assert probe.get("/api/v1/_t/user").status_code == 401
    # Cookie user dán vào admin_session không qua được (salt khác).
    probe.cookies.clear()
    probe.cookies.set(ADMIN_COOKIE, token, path="/api/v1")
    assert probe.get("/api/v1/_t/admin").status_code == 401
    # Ký bằng khoá khác (cùng salt, cùng nội dung).
    from itsdangerous import URLSafeTimedSerializer

    foreign = URLSafeTimedSerializer("mot-khoa-khac-hoan-toan-0123456789", salt="vidub.session.user").dumps(
        {"uid": account.id, "kind": "user", "sv": 1}
    )
    probe.cookies.clear()
    probe.cookies.set(USER_COOKIE, foreign)
    assert probe.get("/api/v1/_t/user").status_code == 401


def test_session_expiry(
    probe: TestClient,
    make_user: Callable[..., Account],
    make_admin: Callable[..., Account],
    login_user: LoginFn,
    login_admin: LoginFn,
    fake_clock: FakeClock,
) -> None:
    account = make_user()
    admin = make_admin()
    login_admin(probe, admin)
    fake_clock.advance(8 * 3600 - 5)
    assert probe.get("/api/v1/_t/admin").status_code == 200
    fake_clock.advance(10)
    assert probe.get("/api/v1/_t/admin").status_code == 401  # admin_session 8 giờ
    probe.cookies.clear()
    login_user(probe, account)
    fake_clock.advance(7 * 24 * 3600 - 5)
    assert probe.get("/api/v1/_t/user").status_code == 200
    fake_clock.advance(10)
    assert probe.get("/api/v1/_t/user").status_code == 401  # session tối đa 7 ngày


# ---- Origin ----
def test_cookie_write_requires_same_origin(
    probe: TestClient, make_user: Callable[..., Account], login_user: LoginFn
) -> None:
    login_user(probe, make_user())
    response = probe.post("/api/v1/_t/user", headers={"Origin": "http://evil.example"})
    assert response.status_code == 403
    assert response.json()["error"]["details"] == {"reason": "origin_mismatch"}
    response = probe.post("/api/v1/_t/user", headers={"Origin": ""})
    assert response.status_code == 403
    response = probe.post("/api/v1/_t/user", headers={"Origin": "", "Referer": f"{TEST_ORIGIN}/jobs/new"})
    assert response.status_code == 200
    # GET không cần Origin.
    assert probe.get("/api/v1/_t/user", headers={"Origin": ""}).status_code == 200


def test_origin_default_port_and_forwarded_host() -> None:
    from starlette.requests import Request

    from app.auth.origin import is_same_origin, origin_netloc

    assert origin_netloc("https://demo.local:443") == "demo.local"
    assert origin_netloc("http://localhost:15173") == "localhost:15173"
    assert origin_netloc("null") is None
    assert origin_netloc("ftp://x") is None

    def request(headers: dict[str, str]) -> Request:
        raw = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
        return Request({"type": "http", "method": "POST", "headers": raw, "path": "/", "query_string": b""})

    assert is_same_origin(request({"Host": "demo.local", "Origin": "https://demo.local"}))
    assert is_same_origin(request({"Host": "localhost:15173", "Origin": "http://localhost:15173"}))
    assert not is_same_origin(request({"Host": "localhost:18000", "Origin": "http://localhost:15173"}))
    assert is_same_origin(
        request({"Host": "api:8000", "X-Forwarded-Host": "demo.local", "Origin": "https://demo.local"})
    )
    assert not is_same_origin(request({"Host": "demo.local"}))


# ---- last_active_at ----
def test_last_active_at_updated_at_most_every_5_minutes(
    probe: TestClient,
    make_user: Callable[..., Account],
    login_user: LoginFn,
    db: Session,
    fake_clock: FakeClock,
) -> None:
    account = make_user()
    login_user(probe, account)

    def last_active() -> Any:
        db.expire_all()
        return db.scalar(select(User.last_active_at).where(User.id == account.id))

    assert last_active() is None
    probe.get("/api/v1/_t/user")
    first = last_active()
    assert first is not None
    fake_clock.advance(240)
    probe.get("/api/v1/_t/user")
    assert last_active() == first
    fake_clock.advance(61)
    probe.get("/api/v1/_t/user")
    later = last_active()
    assert later is not None and later - first >= timedelta(seconds=300)


# ---- Đăng xuất ----
def test_optional_logout_dependencies(
    probe: TestClient,
    make_user: Callable[..., Account],
    make_admin: Callable[..., Account],
    login_user: LoginFn,
    login_admin: LoginFn,
) -> None:
    assert probe.post("/api/v1/_t/logout").json() == {"id": None}
    assert probe.post("/api/v1/_t/admin-logout").json() == {"id": None}
    account = make_user()
    admin = make_admin()
    login_user(probe, account)
    login_admin(probe, admin)
    assert probe.post("/api/v1/_t/logout").json() == {"id": account.id}
    assert probe.post("/api/v1/_t/admin-logout").json() == {"id": admin.id}


# ---- Kiểm chủ tài nguyên ----
def test_owned_job_returns_404_for_others(
    probe: TestClient,
    make_user: Callable[..., Account],
    make_job: Callable[..., str],
    login_user: LoginFn,
    api_key_headers: dict[str, str],
) -> None:
    owner = make_user()
    other = make_user()
    job_id = make_job(owner)
    login_user(probe, owner)
    assert probe.get(f"/api/v1/jobs/{job_id}/_t").json() == {"id": job_id}
    probe.cookies.clear()
    login_user(probe, other)
    response = probe.get(f"/api/v1/jobs/{job_id}/_t")
    assert response.status_code == 404
    assert _code(response) == "JOB_NOT_FOUND"
    assert _code(probe.get("/api/v1/jobs/job_zzzzzzzz/_t")) == "JOB_NOT_FOUND"
    assert _code(probe.get("/api/v1/jobs/..%2F..%2Fetc/_t")) in {"JOB_NOT_FOUND", "NOT_FOUND"}
    probe.cookies.clear()
    # Tài khoản hệ thống chỉ thấy job của chính nó.
    assert probe.get(f"/api/v1/jobs/{job_id}/_t", headers=api_key_headers).status_code == 404


def _add_voice(owner_id: str | None) -> str:
    with session_scope() as session:
        from app.db.session import unique_id

        voice = Voice(
            id=unique_id(session, Voice),
            owner_id=owner_id,
            name="Giọng nam trầm (Minh)",
            audio_path="voices/x.wav",
            duration=8.0,
            source_type="upload",
            consent_note="Đồng ý dùng trong đồ án",
        )
        session.add(voice)
        session.flush()
        return voice.id


def test_voice_ownership(probe: TestClient, make_user: Callable[..., Account], login_user: LoginFn) -> None:
    owner = make_user()
    other = make_user()
    builtin = _add_voice(None)
    own = _add_voice(owner.id)
    login_user(probe, other)
    assert probe.get(f"/api/v1/voices/{builtin}/_t").status_code == 200
    response = probe.patch(f"/api/v1/voices/{builtin}/_t")
    assert response.status_code == 403
    assert response.json()["error"]["details"] == {"reason": "builtin_voice"}
    assert _code(probe.get(f"/api/v1/voices/{own}/_t")) == "VOICE_NOT_FOUND"
    assert _code(probe.patch(f"/api/v1/voices/{own}/_t")) == "VOICE_NOT_FOUND"
    probe.cookies.clear()
    login_user(probe, owner)
    assert probe.patch(f"/api/v1/voices/{own}/_t").json() == {"id": own}


# ---- Thuộc tính cookie ----
def _set_cookie_headers(response: Response) -> list[str]:
    return [value.decode() for key, value in response.raw_headers if key == b"set-cookie"]


def _connection(scheme: str = "http") -> Any:
    from starlette.requests import Request

    return Request(
        {
            "type": "http",
            "scheme": scheme,
            "method": "POST",
            "path": "/",
            "query_string": b"",
            "headers": [(b"host", b"testserver")],
            "server": ("testserver", 80),
        }
    )


def test_cookie_attributes() -> None:
    response = Response()
    sessions.set_user_session(
        response, _connection(), user_id="usr_4k8m2q7x", session_version=1, remember_me=True
    )
    (cookie,) = _set_cookie_headers(response)
    assert cookie.startswith("session=")
    assert "Max-Age=604800" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert "Path=/" in cookie and "Secure" not in cookie

    response = Response()
    sessions.set_user_session(
        response, _connection(), user_id="usr_4k8m2q7x", session_version=1, remember_me=False
    )
    (cookie,) = _set_cookie_headers(response)
    assert "Max-Age" not in cookie and "expires" not in cookie.lower()

    response = Response()
    data = sessions.set_admin_session(
        response, _connection("https"), user_id="usr_9q2w7e4r", session_version=3
    )
    (cookie,) = _set_cookie_headers(response)
    assert cookie.startswith("admin_session=")
    assert "Max-Age=28800" in cookie and "SameSite=strict" in cookie and "Path=/api/v1" in cookie
    assert "HttpOnly" in cookie
    assert data.expires_at - data.issued_at == timedelta(hours=8)

    response = Response()
    sessions.clear_user_session(response, _connection())
    sessions.clear_admin_session(response, _connection())
    cleared = _set_cookie_headers(response)
    assert any(c.startswith(('session=""', "session=;")) for c in cleared)
    assert all("Max-Age=0" in c for c in cleared)


def test_cookie_secure_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.settings import get_settings

    monkeypatch.setenv("COOKIE_SECURE", "auto")
    get_settings.cache_clear()
    assert sessions.cookie_secure(_connection("https")) is True
    assert sessions.cookie_secure(_connection("http")) is False
    monkeypatch.setenv("COOKIE_SECURE", "true")
    get_settings.cache_clear()
    assert sessions.cookie_secure(_connection("http")) is True


def test_read_session_payload() -> None:
    token = sign_session("usr_4k8m2q7x", SessionKind.USER, 2)
    data = sessions.read_session(token, SessionKind.USER)
    assert data is not None
    assert (data.user_id, data.kind, data.session_version) == ("usr_4k8m2q7x", SessionKind.USER, 2)
    assert sessions.read_session(token, SessionKind.ADMIN) is None
    assert sessions.read_session("", SessionKind.USER) is None
    assert sessions.read_session("rac", SessionKind.USER) is None
    assert sessions.read_session(sign_session("khong-phai-id", SessionKind.USER, 1), SessionKind.USER) is None
