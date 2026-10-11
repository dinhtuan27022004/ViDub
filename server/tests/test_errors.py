"""Định dạng lỗi chung và bảng mã lỗi (Hợp đồng API, Mã lỗi)."""

from __future__ import annotations

from typing import Annotated, Any

import pytest
from fastapi import APIRouter, FastAPI, Query
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from app.errors import (
    ERROR_CODES,
    FRAMEWORK_ERROR_CODES,
    STAGE_ERROR_CODES,
    ApiError,
    ErrorCode,
    StageErrorCode,
    error_body,
    http_status_for,
    rate_limited,
    stage_error_payload,
    validation_error,
)
from app.main import create_app, field_path, issue_text

# Bảng chép nguyên từ docs/spec/06-hợp-đồng-api--04-mã-lỗi.md (mã -> HTTP).
SPEC_HTTP_CODES: dict[str, int] = {
    "VALIDATION_ERROR": 400,
    "UNAUTHORIZED": 401,
    "JOB_NOT_FOUND": 404,
    "SEGMENT_NOT_FOUND": 404,
    "SPEAKER_NOT_FOUND": 404,
    "VOICE_NOT_FOUND": 404,
    "TASK_NOT_FOUND": 404,
    "OUTPUT_NOT_FOUND": 404,
    "MOS_SESSION_NOT_FOUND": 404,
    "INVALID_OUTPUT_KIND": 404,
    "JOB_NOT_REVIEWABLE": 409,
    "JOB_BUSY": 409,
    "JOB_NOT_CANCELLABLE": 409,
    "TASK_ALREADY_PENDING": 409,
    "VERSION_CONFLICT": 409,
    "JOB_NOT_AWAITING_SPEAKERS": 409,
    "ADDRESS_MATRIX_NOT_FOUND": 404,
    "ADDRESS_MATRIX_NOT_APPROVED": 409,
    "VOICE_IN_USE": 409,
    "JOB_ARCHIVED": 409,
    "SAMPLE_JOB_PROTECTED": 409,
    "FILE_TOO_LARGE": 413,
    "UNSUPPORTED_MEDIA_TYPE": 415,
    "INVALID_OPTIONS": 422,
    "REVIEW_INCOMPLETE": 422,
    "SPEAKER_VOICE_MISSING": 422,
    "MEDIA_TOO_LONG": 422,
    "MEDIA_PROBE_FAILED": 422,
    "CONSENT_REQUIRED": 422,
    "MOS_SET_CLOSED": 409,
    "INVOICE_NOT_AVAILABLE": 409,
    "VOICE_SAMPLE_INVALID": 422,
    "QUEUE_FULL": 429,
    "GPU_UNAVAILABLE": 503,
    "DISK_FULL": 507,
    "FORBIDDEN": 403,
    "INVALID_CREDENTIALS": 401,
    "ACCOUNT_LOCKED": 403,
    "EMAIL_TAKEN": 409,
    "WEAK_PASSWORD": 422,
    "TOKEN_INVALID": 410,
    "TOTP_REQUIRED": 401,
    "TOTP_INVALID": 401,
    "RATE_LIMITED": 429,
    "USER_NOT_FOUND": 404,
    "INSUFFICIENT_CREDITS": 402,
    "PRICE_CHANGED": 409,
    "PACK_NOT_FOUND": 404,
    "PACK_INACTIVE": 409,
    "ORDER_NOT_FOUND": 404,
    "ORDER_NOT_PENDING": 409,
    "ORDER_EXPIRED": 410,
    "ORDER_NOT_REFUNDABLE": 409,
    "RECEIPT_NOT_AVAILABLE": 409,
    "SIMULATION_DISABLED": 404,
    "WEBHOOK_SIGNATURE_INVALID": 401,
    "ADJUSTMENT_EXCEEDS_BALANCE": 422,
    "IDEMPOTENCY_KEY_MISMATCH": 422,
    "INTERNAL_ERROR": 500,
}
SPEC_STAGE_CODES = {
    "GPU_OUT_OF_MEMORY",
    "MODEL_LOAD_FAILED",
    "NO_SPEECH_DETECTED",
    "LANGUAGE_NOT_SUPPORTED",
    "WORKER_LOST",
    "STAGE_TIMEOUT",
    "FFMPEG_FAILED",
    "TTS_FAILED",
}


def test_error_table_matches_spec_exactly() -> None:
    assert {code: spec.status for code, spec in ERROR_CODES.items()} == SPEC_HTTP_CODES


def test_framework_codes_are_separate() -> None:
    assert {code: spec.status for code, spec in FRAMEWORK_ERROR_CODES.items()} == {
        "NOT_FOUND": 404,
        "METHOD_NOT_ALLOWED": 405,
    }
    assert set(ERROR_CODES).isdisjoint(FRAMEWORK_ERROR_CODES)
    assert {code.value for code in ErrorCode} == set(ERROR_CODES) | set(FRAMEWORK_ERROR_CODES)


def test_every_message_is_vietnamese_text() -> None:
    for code, spec in {**ERROR_CODES, **FRAMEWORK_ERROR_CODES}.items():
        assert spec.message.strip(), code
        assert spec.message[0].isupper(), code
    assert ERROR_CODES["INVALID_CREDENTIALS"].message == "Email hoặc mật khẩu chưa đúng"
    assert ERROR_CODES["VALIDATION_ERROR"].message == "Dữ liệu gửi lên không hợp lệ."


def test_stage_codes() -> None:
    assert set(STAGE_ERROR_CODES) >= SPEC_STAGE_CODES
    assert set(STAGE_ERROR_CODES) - SPEC_STAGE_CODES == {"STAGE_FAILED"}  # đề xuất của code khung
    assert {code.value for code in StageErrorCode} == set(STAGE_ERROR_CODES)
    assert set(STAGE_ERROR_CODES).isdisjoint(ERROR_CODES)
    payload = stage_error_payload(
        "TTS_FAILED", details={"adapter": "f5tts_vi", "adapter_code": "EMPTY_AUDIO"}
    )
    assert payload == {
        "code": "TTS_FAILED",
        "message": STAGE_ERROR_CODES["TTS_FAILED"],
        "details": {"adapter": "f5tts_vi", "adapter_code": "EMPTY_AUDIO"},
    }
    with pytest.raises(KeyError):
        stage_error_payload("JOB_NOT_FOUND")


def test_api_error_status_from_table() -> None:
    error = ApiError("JOB_NOT_FOUND")
    assert error.status_code == 404
    assert error.to_body() == {
        "error": {"code": "JOB_NOT_FOUND", "message": "Không tìm thấy video này.", "details": {}}
    }
    custom = ApiError(ErrorCode.QUEUE_FULL, "Hàng đợi đầy", {"scope": "user", "limit": 2})
    assert custom.status_code == 429
    assert custom.to_body()["error"] == {
        "code": "QUEUE_FULL",
        "message": "Hàng đợi đầy",
        "details": {"scope": "user", "limit": 2},
    }
    assert http_status_for("INSUFFICIENT_CREDITS") == 402
    with pytest.raises(KeyError, match="không có trong bảng"):
        ApiError("KHONG_CO_MA_NAY")


def test_helpers() -> None:
    error = validation_error([("version", "bắt buộc phải có"), {"field": "page", "issue": "phải là số"}])
    assert error.status_code == 400
    assert error.details == {
        "fields": [
            {"field": "version", "issue": "bắt buộc phải có"},
            {"field": "page", "issue": "phải là số"},
        ]
    }
    limited = rate_limited(59.2)
    assert limited.status_code == 429
    assert limited.details == {"retry_after": 60}
    assert limited.headers == {"Retry-After": "60"}
    assert rate_limited(0).details == {"retry_after": 1}
    assert error_body("X", "y") == {"error": {"code": "X", "message": "y", "details": {}}}


@pytest.mark.parametrize(
    ("loc", "expected"),
    [
        (("body", "options", "tts", "adapter"), "options.tts.adapter"),
        (("body", "segments", 3, "start"), "segments[3].start"),
        (("query", "page"), "page"),
        (("body",), "body"),
        (("path", "job_id"), "job_id"),
        ((), "body"),
    ],
)
def test_field_path(loc: tuple[Any, ...], expected: str) -> None:
    assert field_path(loc) == expected


def test_issue_text() -> None:
    assert issue_text({"type": "missing"}) == "bắt buộc phải có"
    assert issue_text({"type": "string_too_long", "ctx": {"max_length": 40}}) == "dài tối đa 40 ký tự"
    assert issue_text({"type": "string_too_short", "ctx": {"min_length": 1}}) == "không được để trống"
    assert (
        issue_text({"type": "literal_error", "ctx": {"expected": "'auto', 'en' or 'zh'"}})
        == "giá trị không hợp lệ, chỉ nhận 'auto', 'en' hoặc 'zh'"
    )
    assert (
        issue_text({"type": "value_error", "msg": "Value error, from phải trước to"}) == "from phải trước to"
    )
    assert issue_text({"type": "something_new"}) == "giá trị không hợp lệ"


class _Body(BaseModel):
    version: int
    name: Annotated[str, Field(min_length=1, max_length=40)]
    source_lang: str = "auto"


def _probe_app() -> FastAPI:
    app = create_app()
    router = APIRouter()

    @router.post("/api/v1/_probe/body")
    def probe_body(body: _Body) -> dict[str, Any]:
        return body.model_dump()

    @router.get("/api/v1/_probe/query")
    def probe_query(page: Annotated[int, Query(ge=1)] = 1) -> dict[str, int]:
        return {"page": page}

    @router.get("/api/v1/_probe/api-error")
    def probe_api_error() -> None:
        raise ApiError("JOB_BUSY", details={"status": "running"})

    @router.get("/api/v1/_probe/rate-limited")
    def probe_rate_limited() -> None:
        raise rate_limited(42)

    @router.get("/api/v1/_probe/crash")
    def probe_crash() -> None:
        raise RuntimeError("lỗi giả để test")

    app.include_router(router)
    return app


@pytest.fixture
def probe_client() -> TestClient:
    return TestClient(_probe_app(), raise_server_exceptions=False)


def test_validation_error_mapped_to_400(probe_client: TestClient) -> None:
    response = probe_client.post("/api/v1/_probe/body", json={"name": "x" * 41})
    assert response.status_code == 400
    assert response.headers["content-type"] == "application/json; charset=utf-8"
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert body["error"]["message"] == "Dữ liệu gửi lên không hợp lệ."
    assert {"field": "version", "issue": "bắt buộc phải có"} in body["error"]["details"]["fields"]
    assert {"field": "name", "issue": "dài tối đa 40 ký tự"} in body["error"]["details"]["fields"]


def test_malformed_json_is_validation_error(probe_client: TestClient) -> None:
    response = probe_client.post(
        "/api/v1/_probe/body", content=b"{not json", headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_query_out_of_range_is_400(probe_client: TestClient) -> None:
    response = probe_client.get("/api/v1/_probe/query", params={"page": 0})
    assert response.status_code == 400
    assert response.json()["error"]["details"]["fields"] == [
        {"field": "page", "issue": "phải lớn hơn hoặc bằng 1"}
    ]


def test_api_error_envelope(probe_client: TestClient) -> None:
    response = probe_client.get("/api/v1/_probe/api-error")
    assert response.status_code == 409
    assert response.json() == {
        "error": {
            "code": "JOB_BUSY",
            "message": ERROR_CODES["JOB_BUSY"].message,
            "details": {"status": "running"},
        }
    }
    assert response.headers["x-request-id"].startswith("req_")


def test_rate_limited_has_retry_after(probe_client: TestClient) -> None:
    response = probe_client.get("/api/v1/_probe/rate-limited")
    assert response.status_code == 429
    assert response.headers["retry-after"] == "42"
    assert response.json()["error"]["details"] == {"retry_after": 42}


def test_unknown_route_and_method(probe_client: TestClient) -> None:
    response = probe_client.get("/api/v1/khong-co")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
    response = probe_client.delete("/api/v1/health/live")
    assert response.status_code == 405
    assert response.json()["error"]["code"] == "METHOD_NOT_ALLOWED"


def test_unexpected_error_is_internal_error_with_request_id(probe_client: TestClient) -> None:
    response = probe_client.get("/api/v1/_probe/crash", headers={"X-Request-ID": "req_test_12345678"})
    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "INTERNAL_ERROR"
    assert body["error"]["details"] == {"request_id": "req_test_12345678"}
    assert response.headers["x-request-id"] == "req_test_12345678"
    assert "lỗi giả" not in response.text


def test_unsafe_request_id_is_replaced(probe_client: TestClient) -> None:
    response = probe_client.get("/api/v1/_probe/api-error", headers={"X-Request-ID": "bad id\nx"})
    assert response.headers["x-request-id"].startswith("req_")
