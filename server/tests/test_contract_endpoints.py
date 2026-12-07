"""Đối chiếu bảng route của app với Hợp đồng API (docs/spec/06-hợp-đồng-api--02-endpoint.md).

Test đọc thẳng các tiêu đề `##### ▸ METHOD /đường-dẫn…` của spec (89 endpoint, cộng hai endpoint /internal của
chế độ zip theo lô trong 06-hợp-đồng-api--06) rồi khẳng định:
- mỗi endpoint của spec có đúng một route cùng method và path (không thiếu, không trùng);
- app không có route nào ngoài spec;
- quyền khớp nhãn của spec: "công khai" không đòi phiên, "cần đăng nhập" dùng current_user, "chỉ quản trị
  viên" dùng require_admin (đăng xuất dùng optional_current_user / optional_admin để trả 204 kể cả khi phiên
  đã hết hạn);
- mọi mã 2xx trong mục "Mã trả về" của endpoint đều được route khai báo (status_code hoặc responses=).

Chỗ lệch có chủ đích nằm trong DOCUMENTED_MISSING kèm ADR; thêm lệch mới phải ghi ADR rồi mới thêm vào đây.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import pytest
from fastapi import FastAPI

from app.auth.deps import (
    ADMIN_AUTH_DEPENDENCIES,
    USER_AUTH_DEPENDENCIES,
    optional_admin,
    optional_current_user,
)
from app.core.routes import ApiRouteInfo, dependency_calls, iter_api_routes
from app.main import create_app

SPEC_DIR = Path(__file__).resolve().parents[2] / "docs" / "spec"
ENDPOINT_SPEC = SPEC_DIR / "06-hợp-đồng-api--02-endpoint.md"
INTERNAL_SPEC = SPEC_DIR / "06-hợp-đồng-api--06-giao-diện-nội-bộ-giữa-các-module.md"

Auth = Literal["public", "user", "admin"]
Key = tuple[str, str]

_AUTH_LABELS: dict[str, Auth] = {
    "công khai": "public",
    "cần đăng nhập": "user",
    "chỉ quản trị viên": "admin",
}
_METHODS = "GET|POST|PUT|PATCH|DELETE"
# Đường dẫn chỉ gồm chữ thường, số, /, _, -, {}; phần mô tả dính liền phía sau bắt đầu bằng chữ hoa.
_HEADING = re.compile(
    rf"^##### ▸ (?P<method>{_METHODS}) (?P<path>/api/v1/[a-z0-9_/{{}}\-]*?)"
    rf"(?=[^a-z0-9_/{{}}\-]).*\[(?:Must|Should|Could)\] "
    r"(?P<auth>công khai|cần đăng nhập|chỉ quản trị viên)\s*$"
)
_INTERNAL_HEADING = re.compile(r"^##### ▸ .*?/internal/")
_INTERNAL_ENDPOINT = re.compile(rf"(?P<method>{_METHODS}) (?P<path>/internal/[a-z0-9_/{{}}\-]+)")
_SUCCESS_CODE = re.compile(r"^- (2\d\d)\b")

# Endpoint của spec chưa có route, có ADR ghi lý do.
DOCUMENTED_MISSING: dict[Key, str] = {
    # F57 (Could) "Chỉ có khi bật F57": chưa làm, xem ADR 0213.
    ("POST", "/api/v1/auth/verify-email"): "ADR 0213",
    ("POST", "/api/v1/auth/verify-email/resend"): "ADR 0213",
}

# Đăng xuất: spec ghi "cần đăng nhập"/"chỉ quản trị viên" nhưng route dùng dependency tuỳ chọn để luôn
# trả 204.
LOGOUT_ROUTES: dict[Key, object] = {
    ("POST", "/api/v1/auth/logout"): optional_current_user,
    ("POST", "/api/v1/admin/auth/logout"): optional_admin,
}


@dataclass(frozen=True, slots=True)
class SpecEndpoint:
    method: str
    path: str
    auth: Auth
    success_codes: frozenset[int]


def parse_endpoint_spec(text: str) -> list[SpecEndpoint]:
    """Các endpoint theo thứ tự trong spec, kèm mã 2xx ở mục "Mã trả về" của từng endpoint."""
    endpoints: list[SpecEndpoint] = []
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if line.startswith("##### ▸ ")]
    for n, start in enumerate(starts):
        match = _HEADING.match(lines[start])
        assert match is not None, f"Không đọc được tiêu đề endpoint: {lines[start]!r}"
        end = starts[n + 1] if n + 1 < len(starts) else len(lines)
        codes = frozenset(
            int(m.group(1)) for line in lines[start + 1 : end] if (m := _SUCCESS_CODE.match(line))
        )
        endpoints.append(SpecEndpoint(match["method"], match["path"], _AUTH_LABELS[match["auth"]], codes))
    return endpoints


def parse_internal_spec(text: str) -> list[SpecEndpoint]:
    """Endpoint /internal (gọi bằng X-API-Key, tức require_admin) trong Giao diện nội bộ."""
    endpoints: list[SpecEndpoint] = []
    for line in text.splitlines():
        if _INTERNAL_HEADING.match(line):
            for m in _INTERNAL_ENDPOINT.finditer(line):
                endpoints.append(SpecEndpoint(m["method"], m["path"], "admin", frozenset()))
    return endpoints


@pytest.fixture(scope="module")
def spec_endpoints() -> list[SpecEndpoint]:
    return parse_endpoint_spec(ENDPOINT_SPEC.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def internal_endpoints() -> list[SpecEndpoint]:
    return parse_internal_spec(INTERNAL_SPEC.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def app_routes() -> dict[Key, list[ApiRouteInfo]]:
    app: FastAPI = create_app()
    table: dict[Key, list[ApiRouteInfo]] = {}
    for route in iter_api_routes(app):
        for method in route.methods:
            if method != "HEAD":
                table.setdefault((method, route.path), []).append(route)
    return table


def _declared_codes(route: ApiRouteInfo) -> set[int]:
    codes = {int(route.original.status_code)} if route.original.status_code else {200}
    for key in route.original.responses:
        if str(key).isdigit():
            codes.add(int(key))
    return codes


def test_spec_parser_reads_every_heading(
    spec_endpoints: list[SpecEndpoint], internal_endpoints: list[SpecEndpoint]
) -> None:
    # −speakers/confirm (docs/adr/1010), −jobs/import (docs/adr/1019), +bank-transfers x2 (docs/adr/1029)
    assert len(spec_endpoints) == 89
    assert len({(e.method, e.path) for e in spec_endpoints}) == 89
    assert [(e.method, e.path) for e in internal_endpoints] == [
        ("GET", "/internal/jobs/{job_id}/bundle"),
        ("POST", "/internal/jobs/{job_id}/results"),
    ]
    assert all(e.success_codes for e in spec_endpoints), "endpoint nào cũng có ít nhất một mã 2xx"


def test_every_spec_endpoint_exists_exactly_once(
    spec_endpoints: list[SpecEndpoint],
    internal_endpoints: list[SpecEndpoint],
    app_routes: dict[Key, list[ApiRouteInfo]],
) -> None:
    missing: list[str] = []
    duplicated: list[str] = []
    for endpoint in [*spec_endpoints, *internal_endpoints]:
        key = (endpoint.method, endpoint.path)
        count = len(app_routes.get(key, []))
        if key in DOCUMENTED_MISSING:
            assert count == 0, f"{key} đã có route: bỏ khỏi DOCUMENTED_MISSING ({DOCUMENTED_MISSING[key]})"
        elif count == 0:
            missing.append(f"{endpoint.method} {endpoint.path}")
        elif count > 1:
            duplicated.append(f"{endpoint.method} {endpoint.path} ({count} route)")
    assert missing == []
    assert duplicated == []


def test_no_route_outside_spec(
    spec_endpoints: list[SpecEndpoint],
    internal_endpoints: list[SpecEndpoint],
    app_routes: dict[Key, list[ApiRouteInfo]],
) -> None:
    spec_keys = {(e.method, e.path) for e in [*spec_endpoints, *internal_endpoints]}
    extra = sorted(f"{method} {path}" for method, path in app_routes if (method, path) not in spec_keys)
    assert extra == []


def test_route_auth_matches_spec_label(
    spec_endpoints: list[SpecEndpoint],
    internal_endpoints: list[SpecEndpoint],
    app_routes: dict[Key, list[ApiRouteInfo]],
) -> None:
    user_deps = set(USER_AUTH_DEPENDENCIES)
    admin_deps = set(ADMIN_AUTH_DEPENDENCIES)
    problems: list[str] = []
    for endpoint in [*spec_endpoints, *internal_endpoints]:
        key = (endpoint.method, endpoint.path)
        for route in app_routes.get(key, []):
            calls = set(dependency_calls(route.dependant))
            has_user = bool(calls & user_deps)
            has_admin = bool(calls & admin_deps)
            label = f"{endpoint.method} {endpoint.path}"
            if key in LOGOUT_ROUTES:
                if LOGOUT_ROUTES[key] not in calls or has_user or has_admin:
                    problems.append(f"{label}: đăng xuất phải chỉ dùng dependency phiên tuỳ chọn")
            elif endpoint.auth == "public" and (has_user or has_admin):
                problems.append(f"{label}: spec ghi công khai nhưng route đòi phiên")
            elif endpoint.auth == "user" and (not has_user or has_admin):
                problems.append(f"{label}: spec ghi cần đăng nhập nhưng route không dùng current_user")
            elif endpoint.auth == "admin" and (not has_admin or has_user):
                problems.append(f"{label}: spec ghi chỉ quản trị viên nhưng route không dùng require_admin")
    assert problems == []


def test_success_codes_declared(
    spec_endpoints: list[SpecEndpoint], app_routes: dict[Key, list[ApiRouteInfo]]
) -> None:
    problems: list[str] = []
    for endpoint in spec_endpoints:
        for route in app_routes.get((endpoint.method, endpoint.path), []):
            declared = _declared_codes(route)
            missing = sorted(endpoint.success_codes - declared)
            if missing:
                problems.append(f"{endpoint.method} {endpoint.path}: thiếu mã {missing}")
            main = int(route.original.status_code or 200)
            if main not in endpoint.success_codes:
                problems.append(
                    f"{endpoint.method} {endpoint.path}: status_code {main} không có trong spec "
                    f"{sorted(endpoint.success_codes)}"
                )
    assert problems == []


def test_operation_ids_unique(app_routes: dict[Key, list[ApiRouteInfo]]) -> None:
    """Tên hàm endpoint trùng sẽ làm operationId trùng trong OpenAPI và kiểu TypeScript sinh ra."""
    names = Counter(route.name for routes in app_routes.values() for route in routes)
    assert [name for name, count in names.items() if count > 1] == []


def test_openapi_component_names_unique() -> None:
    """Hai model trùng tên ở hai module làm FastAPI đổi tên thành app__schemas__x__Model trong OpenAPI."""
    schema = create_app().openapi()
    names = schema.get("components", {}).get("schemas", {})
    assert [name for name in names if name.startswith("app__")] == []
