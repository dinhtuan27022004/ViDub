"""Kiểm Origin cho request ghi dùng cookie (Hợp đồng API, Xác thực).

API và web cùng origin nên không bật CORS; request ghi (POST, PUT, PATCH, DELETE) xác thực bằng cookie phải
có Origin trùng host của request. Thiếu Origin thì dùng Referer; thiếu cả hai, hoặc khác host, thì
403 FORBIDDEN với details.reason "origin_mismatch". Request dùng X-API-Key (script) không cần Origin.

Host so theo host:port (bỏ cổng mặc định 80/443 theo scheme của Origin); chấp nhận thêm X-Forwarded-Host
vì trình duyệt không gửi được header tuỳ ý khi không có CORS. Vite khi dev phải proxy /api mà giữ nguyên
Host (không bật changeOrigin).
"""

from __future__ import annotations

from urllib.parse import urlsplit

from starlette.requests import HTTPConnection

from app.errors import ApiError

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_DEFAULT_PORTS = {"http": 80, "https": 443}


def _normalize_netloc(scheme: str, netloc: str) -> str:
    """host[:port] viết thường, bỏ userinfo và cổng mặc định của scheme ("[::1]:8000" giữ nguyên dạng)."""
    netloc = netloc.strip().lower().rsplit("@", 1)[-1]
    host, sep, port = netloc.rpartition(":")
    if sep and port.isdigit():
        if _DEFAULT_PORTS.get(scheme) == int(port):
            return host
        return f"{host}:{port}"
    return netloc


def origin_netloc(value: str) -> str | None:
    """ "https://demo.local:443" -> "demo.local"; giá trị lạ hoặc "null" -> None."""
    if not value or value == "null":
        return None
    parts = urlsplit(value)
    if parts.scheme not in _DEFAULT_PORTS or not parts.netloc:
        return None
    return _normalize_netloc(parts.scheme, parts.netloc)


def _request_netlocs(connection: HTTPConnection, scheme: str) -> set[str]:
    hosts: set[str] = set()
    host = connection.headers.get("host")
    if host:
        hosts.add(_normalize_netloc(scheme, host))
    forwarded = connection.headers.get("x-forwarded-host")
    if forwarded:
        hosts.add(_normalize_netloc(scheme, forwarded.split(",")[0]))
    return hosts


def is_same_origin(connection: HTTPConnection) -> bool:
    """Origin (hoặc Referer) cùng host với request."""
    source = connection.headers.get("origin")
    if not source or source == "null":
        source = connection.headers.get("referer")
    if not source:
        return False
    parts = urlsplit(source)
    netloc = origin_netloc(f"{parts.scheme}://{parts.netloc}") if parts.netloc else None
    if netloc is None:
        return False
    return netloc in _request_netlocs(connection, parts.scheme)


def verify_same_origin(connection: HTTPConnection, method: str) -> None:
    """Ném 403 FORBIDDEN (origin_mismatch) khi request ghi không cùng origin."""
    if method.upper() in SAFE_METHODS:
        return
    if not is_same_origin(connection):
        raise ApiError("FORBIDDEN", details={"reason": "origin_mismatch"})
