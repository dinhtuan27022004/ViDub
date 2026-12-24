"""Mọi route ngoài danh sách công khai phải có dependency quyền (Thiết kế hệ thống, Phân quyền).

Bảng SPEC_ROUTES chép từ docs/spec/06-hợp-đồng-api--02-endpoint.md (87 endpoint, cột auth: công khai, cần
đăng nhập, chỉ quản trị viên) cộng hai endpoint /internal của chế độ theo lô. Test duyệt app.routes:
- route công khai không được đòi phiên (trừ khi spec ghi khác);
- route "user" phải có current_user (không phải require_admin: admin_session không mở được router user);
- route "admin" phải có require_admin;
- POST /auth/logout và POST /admin/auth/logout dùng optional_current_user, optional_admin (204 kể cả khi
  phiên đã hết hạn);
- route không có trong bảng (thêm sau) vẫn bắt buộc có current_user hoặc require_admin;
- mọi dependency lấy session CSDL dùng DbSession (scope="function").
"""

from __future__ import annotations

from typing import Literal

import pytest
from fastapi import APIRouter, FastAPI

from app.auth.deps import (
    ADMIN_AUTH_DEPENDENCIES,
    USER_AUTH_DEPENDENCIES,
    AdminUser,
    CurrentUser,
    OwnedJob,
    optional_admin,
    optional_current_user,
)
from app.core.routes import ApiRouteInfo, dependency_calls, iter_api_routes, iter_dependants
from app.db.session import get_db
from app.main import create_app

Auth = Literal["public", "user", "admin", "logout_user", "logout_admin"]

# (method, path) -> quyền theo Hợp đồng API.
SPEC_ROUTES: dict[tuple[str, str], Auth] = {
    ("POST", "/api/v1/auth/login"): "public",
    ("POST", "/api/v1/auth/logout"): "logout_user",
    ("GET", "/api/v1/auth/me"): "user",
    ("GET", "/api/v1/me/dashboard"): "user",
    ("POST", "/api/v1/jobs"): "user",
    ("GET", "/api/v1/jobs"): "user",
    ("GET", "/api/v1/jobs/{job_id}"): "user",
    ("POST", "/api/v1/jobs/{job_id}/cancel"): "user",
    ("POST", "/api/v1/jobs/{job_id}/rerun"): "user",
    ("POST", "/api/v1/jobs/{job_id}/approve"): "user",
    ("DELETE", "/api/v1/jobs/{job_id}"): "user",
    ("GET", "/api/v1/jobs/{job_id}/events"): "user",
    ("GET", "/api/v1/jobs/{job_id}/export"): "user",
    ("GET", "/api/v1/jobs/{job_id}/metrics"): "user",
    ("GET", "/api/v1/jobs/{job_id}/segments"): "user",
    ("GET", "/api/v1/jobs/{job_id}/segments/{seg_id}"): "user",
    ("PATCH", "/api/v1/jobs/{job_id}/segments/{seg_id}"): "user",
    ("POST", "/api/v1/jobs/{job_id}/segments/{seg_id}/retranslate"): "user",
    ("POST", "/api/v1/jobs/{job_id}/segments/{seg_id}/shorten"): "user",
    ("POST", "/api/v1/jobs/{job_id}/segments/shorten"): "user",
    ("POST", "/api/v1/jobs/{job_id}/segments/{seg_id}/synthesize"): "user",
    ("GET", "/api/v1/jobs/{job_id}/segments/{seg_id}/audio"): "user",
    ("GET", "/api/v1/jobs/{job_id}/speakers"): "user",
    ("PATCH", "/api/v1/jobs/{job_id}/speakers/{speaker_id}"): "user",
    ("GET", "/api/v1/jobs/{job_id}/speakers/{speaker_id}/ref-audio"): "user",
    ("PUT", "/api/v1/jobs/{job_id}/speakers/{speaker_id}/ref-audio"): "user",
    ("POST", "/api/v1/jobs/{job_id}/speakers/merge"): "user",
    ("POST", "/api/v1/jobs/{job_id}/speakers/{speaker_id}/assign"): "user",
    ("POST", "/api/v1/jobs/{job_id}/speakers/split"): "user",
    ("POST", "/api/v1/jobs/{job_id}/speakers/{speaker_id}/save-as-voice"): "user",
    ("GET", "/api/v1/jobs/{job_id}/address-matrix"): "user",
    ("PUT", "/api/v1/jobs/{job_id}/address-matrix"): "user",
    ("POST", "/api/v1/jobs/{job_id}/address-matrix/approve"): "user",
    ("POST", "/api/v1/voices"): "user",
    ("GET", "/api/v1/voices"): "user",
    ("PATCH", "/api/v1/voices/{voice_id}"): "user",
    ("GET", "/api/v1/voices/{voice_id}/audio"): "user",
    ("DELETE", "/api/v1/voices/{voice_id}"): "user",
    ("POST", "/api/v1/tts/preview"): "user",
    ("GET", "/api/v1/tasks/{task_id}"): "user",
    ("GET", "/api/v1/tasks/{task_id}/audio"): "user",
    ("GET", "/api/v1/jobs/{job_id}/outputs"): "user",
    ("GET", "/api/v1/jobs/{job_id}/outputs/{kind}"): "user",
    ("GET", "/api/v1/health/live"): "public",
    ("GET", "/api/v1/health"): "public",
    ("GET", "/api/v1/system/status"): "admin",
    ("GET", "/api/v1/system/capabilities"): "user",
    ("POST", "/api/v1/system/cleanup"): "admin",
    ("GET", "/api/v1/eval/mos/sets"): "admin",
    ("GET", "/api/v1/eval/mos/sets/{set_id}/status"): "public",
    ("POST", "/api/v1/eval/mos/sessions"): "public",
    ("GET", "/api/v1/eval/mos/sessions/{session_id}"): "public",
    ("POST", "/api/v1/eval/mos/sessions/{session_id}/ratings"): "public",
    ("GET", "/api/v1/eval/mos/items/{item_id}/audio"): "public",
    ("GET", "/api/v1/eval/mos/results"): "admin",
    ("DELETE", "/api/v1/admin/eval/mos/responses/{response_code}"): "admin",
    ("POST", "/api/v1/auth/register"): "public",
    ("POST", "/api/v1/auth/password-reset/request"): "public",
    ("POST", "/api/v1/auth/password-reset/confirm"): "public",
    ("POST", "/api/v1/auth/verify-email"): "public",
    ("POST", "/api/v1/auth/verify-email/resend"): "user",
    ("GET", "/api/v1/credits/balance"): "user",
    ("GET", "/api/v1/credits/ledger"): "user",
    ("GET", "/api/v1/credits/estimate"): "user",
    ("GET", "/api/v1/billing/packs"): "public",
    ("POST", "/api/v1/billing/orders"): "user",
    ("GET", "/api/v1/billing/orders/{order_id}"): "user",
    ("POST", "/api/v1/billing/orders/{order_id}/confirm"): "user",
    ("GET", "/api/v1/billing/orders/{order_id}/invoice"): "user",
    ("POST", "/api/v1/billing/webhook"): "public",
    ("POST", "/api/v1/admin/auth/login"): "public",
    ("POST", "/api/v1/admin/auth/logout"): "logout_admin",
    ("GET", "/api/v1/admin/auth/me"): "admin",
    ("GET", "/api/v1/admin/stats"): "admin",
    ("GET", "/api/v1/admin/users"): "admin",
    ("GET", "/api/v1/admin/users/{user_id}"): "admin",
    ("GET", "/api/v1/admin/users/{user_id}/ledger"): "admin",
    ("POST", "/api/v1/admin/users/{user_id}/credits"): "admin",
    ("POST", "/api/v1/admin/users/{user_id}/lock"): "admin",
    ("POST", "/api/v1/admin/users/{user_id}/unlock"): "admin",
    ("GET", "/api/v1/admin/jobs"): "admin",
    ("GET", "/api/v1/admin/billing/packs"): "admin",
    ("POST", "/api/v1/admin/billing/packs"): "admin",
    ("PATCH", "/api/v1/admin/billing/packs/{pack_id}"): "admin",
    ("GET", "/api/v1/admin/billing/settings"): "admin",
    ("PUT", "/api/v1/admin/billing/settings"): "admin",
    ("GET", "/api/v1/admin/billing/transactions"): "admin",
    ("POST", "/api/v1/admin/billing/transactions/{order_id}/refund"): "admin",
    ("GET", "/api/v1/admin/billing/bank-transfers"): "admin",
    ("POST", "/api/v1/admin/billing/bank-transfers/{event_id}/resolve"): "admin",
    # Chế độ zip theo lô (Giao diện nội bộ), gọi bằng X-API-Key.
    ("GET", "/internal/jobs/{job_id}/bundle"): "admin",
    ("POST", "/internal/jobs/{job_id}/results"): "admin",
}

# Danh sách công khai theo Quy ước chung (Xác thực) và Yêu cầu phi chức năng (Bảo mật).
CONVENTION_PUBLIC: set[tuple[str, str]] = {
    ("GET", "/api/v1/health"),
    ("GET", "/api/v1/health/live"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/register"),
    ("POST", "/api/v1/admin/auth/login"),
    ("GET", "/api/v1/billing/packs"),
    ("POST", "/api/v1/billing/webhook"),
    ("POST", "/api/v1/auth/password-reset/request"),
    ("POST", "/api/v1/auth/password-reset/confirm"),
    ("POST", "/api/v1/auth/verify-email"),
    ("GET", "/api/v1/eval/mos/sets/{set_id}/status"),
    ("POST", "/api/v1/eval/mos/sessions"),
    ("GET", "/api/v1/eval/mos/sessions/{session_id}"),
    ("POST", "/api/v1/eval/mos/sessions/{session_id}/ratings"),
    ("GET", "/api/v1/eval/mos/items/{item_id}/audio"),
}


def _route_keys(route: ApiRouteInfo) -> list[tuple[str, str]]:
    return [(method, route.path) for method in sorted(route.methods) if method != "HEAD"]


def check_route_auth(app: FastAPI) -> list[str]:
    """Danh sách vi phạm (rỗng là đạt). Dùng lại được khi thêm router mới."""
    problems: list[str] = []
    user_deps = set(USER_AUTH_DEPENDENCIES)
    admin_deps = set(ADMIN_AUTH_DEPENDENCIES)
    for route in iter_api_routes(app):
        calls = set(dependency_calls(route.dependant))
        has_user = bool(calls & user_deps)
        has_admin = bool(calls & admin_deps)
        for key in _route_keys(route):
            expected = SPEC_ROUTES.get(key)
            label = f"{key[0]} {key[1]}"
            if expected is None:
                if not (has_user or has_admin):
                    problems.append(
                        f"{label}: route ngoài hợp đồng mà không có current_user hoặc require_admin"
                    )
            elif expected == "public":
                if has_user or has_admin:
                    problems.append(f"{label}: route công khai không được đòi phiên")
            elif expected == "user":
                if not has_user or has_admin:
                    problems.append(
                        f"{label}: route người dùng phải dùng current_user (không dùng require_admin)"
                    )
            elif expected == "admin":
                if not has_admin or has_user:
                    problems.append(f"{label}: route quản trị phải dùng require_admin")
            elif expected == "logout_user":
                if optional_current_user not in calls:
                    problems.append(f"{label}: đăng xuất phải dùng optional_current_user")
            elif expected == "logout_admin" and optional_admin not in calls:
                problems.append(f"{label}: đăng xuất quản trị phải dùng optional_admin")
    return problems


def check_db_session_scope(app: FastAPI) -> list[str]:
    problems: list[str] = []
    for route in iter_api_routes(app):
        for dependant in iter_dependants(route.dependant):
            if dependant.call is get_db and dependant.scope != "function":
                problems.append(f"{route.path}: dùng Depends(get_db) thay vì DbSession (scope='function')")
    return problems


@pytest.fixture(scope="module")
def real_app() -> FastAPI:
    return create_app()


def test_spec_table_is_complete() -> None:
    api_routes = [key for key in SPEC_ROUTES if key[1].startswith("/api/v1/")]
    assert (
        len(api_routes) == 90
    )  # +assign, split (docs/adr/1005); −speakers/confirm (docs/adr/1010); −jobs/import (docs/adr/1019);
    # +bank-transfers, bank-transfers/resolve (docs/adr/1029); +eval/mos/sets/{set_id}/status (docs/adr/1041)
    public = {key for key, auth in SPEC_ROUTES.items() if auth == "public"}
    assert public == CONVENTION_PUBLIC


def test_every_route_has_auth_dependency(real_app: FastAPI) -> None:
    assert check_route_auth(real_app) == []


def test_db_session_dependency_scope(real_app: FastAPI) -> None:
    assert check_db_session_scope(real_app) == []


def test_routes_mounted_under_api_v1_or_internal(real_app: FastAPI) -> None:
    paths = [route.path for route in iter_api_routes(real_app)]
    assert "/api/v1/health" in paths
    assert "/api/v1/health/live" in paths
    for path in paths:
        assert path.startswith(("/api/v1/", "/internal/")), path


def test_checker_catches_missing_auth() -> None:
    """Route mới quên kiểm quyền thì test báo lỗi."""
    app = create_app()
    router = APIRouter()

    @router.get("/api/v1/jobs/{job_id}/khong-kiem-quyen")
    def forgot(job_id: str) -> dict[str, str]:
        return {"job_id": job_id}

    @router.get("/api/v1/jobs/{job_id}")
    def wrong_kind(job_id: str, user: AdminUser) -> dict[str, str]:
        return {"job_id": job_id}

    @router.get("/api/v1/billing/packs")
    def public_but_guarded(user: CurrentUser) -> dict[str, str]:
        return {}

    app.include_router(router)
    problems = check_route_auth(app)
    assert any("khong-kiem-quyen" in problem for problem in problems)
    assert any(problem.startswith("GET /api/v1/jobs/{job_id}:") for problem in problems)
    assert any(problem.startswith("GET /api/v1/billing/packs:") for problem in problems)


def test_checker_accepts_owned_job_dependency() -> None:
    app = create_app()
    router = APIRouter()

    @router.get("/api/v1/jobs/{job_id}/metrics")
    def metrics(job: OwnedJob) -> dict[str, str]:
        return {"job_id": job.id}

    app.include_router(router)
    assert check_route_auth(app) == []
    assert check_db_session_scope(app) == []
