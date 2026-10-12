"""Ứng dụng FastAPI của ViDub: create_app(), router dưới /api/v1 và /internal, định dạng lỗi chung.

Chạy: `uvicorn app.main:app --port 18000` (máy dev) hoặc `uvicorn app.main:app --workers 2 --proxy-headers`
sau Nginx. OpenAPI ở /api/v1/openapi.json, trang thử ở /api/v1/docs. Không bật CORS (cùng origin với web).

Lỗi luôn có dạng {"error": {"code", "message", "details"}}:
- ApiError -> mã HTTP theo bảng mã lỗi;
- lỗi kiểm tra của Pydantic (FastAPI mặc định 422) -> 400 VALIDATION_ERROR,
  details.fields = [{field, issue}];
- lỗi định tuyến (404, 405) -> NOT_FOUND, METHOD_NOT_ALLOWED; HTTPException khác -> mã tương ứng;
- NotImplementedError (endpoint mới có hợp đồng, chưa có nghiệp vụ) -> 501 NOT_IMPLEMENTED;
- lỗi không lường trước -> 500 INTERNAL_ERROR với details.request_id (ghi log kèm request_id).
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse as StarletteJSONResponse
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import __version__
from app.core.redis import reset_redis_clients
from app.core.request_context import (
    REQUEST_ID_HEADER,
    accept_request_id,
    current_request_id,
    reset_request_id,
    set_request_id,
)
from app.db.session import reset_engines
from app.errors import ApiError, error_body, error_spec
from app.lifecycle import run_startup_tasks
from app.openapi import install_openapi
from app.routers import API_PREFIX, API_ROUTERS, INTERNAL_PREFIX, INTERNAL_ROUTER
from app.settings import get_settings

logger = logging.getLogger("app")

JSON_CONTENT_TYPE = "application/json; charset=utf-8"


class JSONResponse(StarletteJSONResponse):
    """JSON trả về với Content-Type: application/json; charset=utf-8 (OpenAPI vẫn ghi application/json)."""

    def init_headers(self, headers: Mapping[str, str] | None = None) -> None:
        super().init_headers(headers)
        self.raw_headers = [
            (b"content-type", JSON_CONTENT_TYPE.encode("latin-1"))
            if key == b"content-type" and value == b"application/json"
            else (key, value)
            for key, value in self.raw_headers
        ]


# ---- Lỗi kiểm tra dữ liệu (422 của FastAPI -> 400 VALIDATION_ERROR) ----
_LOC_ROOTS = frozenset({"body", "query", "path", "header", "cookie"})


def field_path(loc: Sequence[Any]) -> str:
    """("body", "options", "tts", "adapter") -> "options.tts.adapter"; ("body", "segments", 3, "start")
    -> "segments[3].start"."""
    parts = list(loc)
    root = str(parts[0]) if parts else "body"
    if parts and parts[0] in _LOC_ROOTS:
        parts = parts[1:]
    path = ""
    for part in parts:
        if isinstance(part, int):
            path += f"[{part}]"
        else:
            path += ("." if path else "") + str(part)
    return path or root


def _vi_expected(value: Any) -> str:
    return str(value).replace(" or ", " hoặc ")


def issue_text(error: Mapping[str, Any]) -> str:
    """Câu tiếng Việt cho một lỗi kiểm tra của Pydantic."""
    kind = str(error.get("type", ""))
    ctx: Mapping[str, Any] = error.get("ctx") or {}
    if kind == "missing":
        return "bắt buộc phải có"
    if kind == "extra_forbidden":
        return "trường này không được nhận"
    if kind == "string_too_short":
        minimum = ctx.get("min_length", 1)
        return "không được để trống" if minimum == 1 else f"cần ít nhất {minimum} ký tự"
    if kind == "string_too_long":
        return f"dài tối đa {ctx.get('max_length')} ký tự"
    if kind == "too_short":
        return f"cần ít nhất {ctx.get('min_length')} phần tử"
    if kind == "too_long":
        return f"tối đa {ctx.get('max_length')} phần tử"
    if kind == "greater_than_equal":
        return f"phải lớn hơn hoặc bằng {ctx.get('ge')}"
    if kind == "greater_than":
        return f"phải lớn hơn {ctx.get('gt')}"
    if kind == "less_than_equal":
        return f"phải nhỏ hơn hoặc bằng {ctx.get('le')}"
    if kind == "less_than":
        return f"phải nhỏ hơn {ctx.get('lt')}"
    if kind in {"int_parsing", "int_type", "int_from_float"}:
        return "phải là số nguyên"
    if kind in {"float_parsing", "float_type", "decimal_parsing", "decimal_type"}:
        return "phải là số"
    if kind in {"bool_parsing", "bool_type"}:
        return "phải là true hoặc false"
    if kind in {"string_type", "string_unicode"}:
        return "phải là chuỗi"
    if kind in {"literal_error", "enum"}:
        expected = ctx.get("expected")
        return (
            f"giá trị không hợp lệ, chỉ nhận {_vi_expected(expected)}" if expected else "giá trị không hợp lệ"
        )
    if kind in {"json_invalid", "json_type"}:
        return "JSON không hợp lệ"
    if kind in {"dict_type", "model_type", "model_attributes_type", "mapping_type"}:
        return "phải là object"
    if kind in {"list_type", "tuple_type", "set_type"}:
        return "phải là mảng"
    if kind.startswith("datetime"):
        return "phải là thời điểm ISO 8601"
    if kind.startswith("date"):
        return "phải là ngày dạng YYYY-MM-DD"
    if kind in {"value_error", "assertion_error"}:
        message = str(error.get("msg", ""))
        for prefix in ("Value error, ", "Assertion failed, "):
            if message.startswith(prefix):
                message = message[len(prefix) :]
        return message or "giá trị không hợp lệ"
    if kind in {"uuid_parsing", "url_parsing", "url_type", "value_error.email"}:
        return "sai định dạng"
    return "giá trị không hợp lệ"


def validation_fields(errors: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    fields: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for error in errors:
        item = (field_path(error.get("loc", ())), issue_text(error))
        if item not in seen:
            seen.add(item)
            fields.append({"field": item[0], "issue": item[1]})
    return fields


# ---- Exception handler ----
async def _api_error_handler(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, ApiError)
    return JSONResponse(status_code=exc.status_code, content=exc.to_body(), headers=exc.headers or None)


async def _validation_error_handler(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, RequestValidationError)
    error = ApiError("VALIDATION_ERROR", details={"fields": validation_fields(exc.errors())})
    return JSONResponse(status_code=error.status_code, content=error.to_body())


_HTTP_STATUS_CODES: dict[int, str] = {
    400: "VALIDATION_ERROR",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    413: "FILE_TOO_LARGE",
    415: "UNSUPPORTED_MEDIA_TYPE",
    422: "VALIDATION_ERROR",
    429: "RATE_LIMITED",
}


async def _http_exception_handler(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, StarletteHTTPException)
    code = _HTTP_STATUS_CODES.get(exc.status_code)
    if code is None:
        code = "INTERNAL_ERROR" if exc.status_code >= 500 else "VALIDATION_ERROR"
    spec = error_spec(code)
    details: dict[str, Any] = {}
    if code == "INTERNAL_ERROR":
        details["request_id"] = current_request_id()
    headers = dict(exc.headers) if exc.headers else None
    return JSONResponse(
        status_code=spec.status, content=error_body(code, spec.message, details), headers=headers
    )


# Endpoint đã có hợp đồng (route, schema) nhưng chưa có nghiệp vụ ném NotImplementedError -> 501. Mã kỹ thuật
# tạm thời của giai đoạn hợp đồng, không thuộc bảng mã lỗi chốt (ADR 0600); hết endpoint chưa làm thì không
# còn xuất hiện.
NOT_IMPLEMENTED_CODE = "NOT_IMPLEMENTED"
NOT_IMPLEMENTED_MESSAGE = "Chức năng này đang được hoàn thiện."


async def _not_implemented_handler(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, NotImplementedError)
    logger.info("Endpoint chưa có nghiệp vụ: %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=501, content=error_body(NOT_IMPLEMENTED_CODE, NOT_IMPLEMENTED_MESSAGE, {})
    )


def install_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _api_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    app.add_exception_handler(NotImplementedError, _not_implemented_handler)


class RequestContextMiddleware:
    """Gắn request_id (header X-Request-ID) và đổi lỗi không lường trước thành 500 INTERNAL_ERROR.

    Viết dạng ASGI thuần (không dùng BaseHTTPMiddleware) để không chặn luồng SSE.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = accept_request_id(Headers(scope=scope).get(REQUEST_ID_HEADER))
        token = set_request_id(request_id)
        response_started = False

        async def send_with_request_id(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
                headers = list(message.get("headers", []))
                headers.append((REQUEST_ID_HEADER.lower().encode("latin-1"), request_id.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            logger.exception(
                "Lỗi không lường trước request_id=%s %s %s",
                request_id,
                scope.get("method"),
                scope.get("path"),
            )
            if response_started:
                raise
            error = ApiError("INTERNAL_ERROR", details={"request_id": request_id})
            response = JSONResponse(status_code=error.status_code, content=error.to_body())
            await response(scope, receive, send_with_request_id)
        finally:
            reset_request_id(token)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Thiếu SECRET_KEY ở profile thật thì dừng ngay, không chạy với khoá đoán được.
    get_settings().secret_key()
    await run_in_threadpool(run_startup_tasks)
    try:
        yield
    finally:
        await run_in_threadpool(reset_engines)
        await run_in_threadpool(reset_redis_clients)


def create_app() -> FastAPI:
    """Dựng ứng dụng: router người dùng, quản trị, công khai dưới /api/v1; chế độ theo lô dưới /internal."""
    app = FastAPI(
        title="ViDub API",
        version=__version__,
        summary="API của hệ thống lồng tiếng Việt cho phim tiếng Anh và tiếng Trung",
        description=(
            'Mọi endpoint nằm dưới /api/v1. Lỗi có dạng {"error": {"code", "message", "details"}}; '
            "lỗi kiểm tra dữ liệu trả 400 VALIDATION_ERROR với details.fields."
        ),
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=None,
        swagger_ui_oauth2_redirect_url=f"{API_PREFIX}/docs/oauth2-redirect",
        default_response_class=JSONResponse,
        lifespan=lifespan,
    )
    install_exception_handlers(app)
    app.add_middleware(RequestContextMiddleware)

    api = APIRouter(prefix=API_PREFIX)
    for router in API_ROUTERS:
        api.include_router(router)
    app.include_router(api)
    app.include_router(INTERNAL_ROUTER, prefix=INTERNAL_PREFIX)

    install_openapi(app)
    return app


app = create_app()
