"""Ngữ cảnh request: request_id (header X-Request-ID, details.request_id của INTERNAL_ERROR), IP người gọi."""

from __future__ import annotations

import re
import secrets
from contextvars import ContextVar

from starlette.requests import HTTPConnection

REQUEST_ID_HEADER = "X-Request-ID"
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{8,64}$")

_request_id: ContextVar[str | None] = ContextVar("vidub_request_id", default=None)


def new_request_id() -> str:
    return "req_" + secrets.token_hex(8)


def accept_request_id(value: str | None) -> str:
    """Dùng X-Request-ID của client nếu đúng dạng an toàn, không thì sinh mới."""
    if value and _REQUEST_ID_RE.fullmatch(value):
        return value
    return new_request_id()


def set_request_id(value: str | None) -> object:
    return _request_id.set(value)


def reset_request_id(token: object) -> None:
    _request_id.reset(token)  # type: ignore[arg-type]


def current_request_id() -> str | None:
    return _request_id.get()


def client_ip(connection: HTTPConnection) -> str:
    """IP người gọi; sau Nginx cần chạy uvicorn --proxy-headers để lấy từ X-Forwarded-For."""
    client = connection.client
    return client.host if client is not None and client.host else "unknown"
