"""Hợp đồng của voices, tts, tasks, eval, system, internal: schema request/response và route đã khai báo.

Phần nghiệp vụ do bước triển khai làm; ở đây chỉ kiểm phần đã chốt trong code hợp đồng: kiểm tra dữ liệu,
quyền, mã trạng thái khai báo và hình dạng JSON theo ví dụ của Hợp đồng API.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.routes import iter_api_routes
from app.main import create_app
from app.schemas.eval import (
    DEFAULT_MOS_CRITERIA,
    MosRatingsRequest,
    MosSessionCreateRequest,
)
from app.schemas.system import CleanupRequest
from app.schemas.tasks import TaskOut
from app.schemas.tts import TtsPreviewRequest
from app.schemas.voices import VoiceOut, VoiceUpdateRequest

EXPECTED_STATUS: dict[tuple[str, str], int] = {
    ("POST", "/api/v1/voices"): 201,
    ("GET", "/api/v1/voices"): 200,
    ("PATCH", "/api/v1/voices/{voice_id}"): 200,
    ("GET", "/api/v1/voices/{voice_id}/audio"): 200,
    ("DELETE", "/api/v1/voices/{voice_id}"): 204,
    ("POST", "/api/v1/tts/preview"): 202,
    ("GET", "/api/v1/tasks/{task_id}"): 200,
    ("GET", "/api/v1/tasks/{task_id}/audio"): 200,
    ("GET", "/api/v1/system/status"): 200,
    ("GET", "/api/v1/system/capabilities"): 200,
    ("POST", "/api/v1/system/cleanup"): 200,
    ("GET", "/api/v1/eval/mos/sets"): 200,
    ("GET", "/api/v1/eval/mos/sets/{set_id}/status"): 200,
    ("POST", "/api/v1/eval/mos/sessions"): 201,
    ("GET", "/api/v1/eval/mos/sessions/{session_id}"): 200,
    ("POST", "/api/v1/eval/mos/sessions/{session_id}/ratings"): 200,
    ("GET", "/api/v1/eval/mos/items/{item_id}/audio"): 200,
    ("GET", "/api/v1/eval/mos/results"): 200,
    ("DELETE", "/api/v1/admin/eval/mos/responses/{response_code}"): 204,
    ("GET", "/internal/jobs/{job_id}/bundle"): 200,
    ("POST", "/internal/jobs/{job_id}/results"): 200,
}


def test_routes_declared_with_spec_status() -> None:
    found: dict[tuple[str, str], int] = {}
    for route in iter_api_routes(create_app()):
        for method in route.methods:
            found[(method, route.path)] = route.original.status_code or 200
    for key, status in EXPECTED_STATUS.items():
        assert key in found, f"thiếu route {key}"
        assert found[key] == status, key


# ---- Schema ----
def test_preview_request_forms() -> None:
    by_voice = TtsPreviewRequest.model_validate(
        {"text": "  Sao giờ anh mới tới?  ", "voice_id": "voice_3h8d1x7k"}
    )
    assert by_voice.text == "Sao giờ anh mới tới?"
    by_speaker = TtsPreviewRequest.model_validate(
        {"text": "Chào", "job_id": "job_7k2m9qxa", "speaker_id": "spk_0", "seed": 42, "adapter": "f5tts_vi"}
    )
    assert by_speaker.adapter == "f5tts_vi"
    invalid: list[dict[str, Any]] = [
        {"text": "", "voice_id": "voice_3h8d1x7k"},
        {"text": "a" * 201, "voice_id": "voice_3h8d1x7k"},
        {"text": "Chào", "voice_id": "voice_3h8d1x7k", "job_id": "job_7k2m9qxa", "speaker_id": "spk_0"},
        {"text": "Chào"},
        {"text": "Chào", "job_id": "job_7k2m9qxa"},
        {"text": "Chào", "voice_id": "voice_3h8d1x7k", "speaker_id": "spk_0"},
        {"text": "Chào", "voice_id": "voice_3h8d1x7k", "la": 1},
    ]
    for body in invalid:
        with pytest.raises(ValidationError):
            TtsPreviewRequest.model_validate(body)


def test_voice_update_request() -> None:
    assert VoiceUpdateRequest.model_validate({"gender": None}).model_fields_set == {"gender"}
    assert VoiceUpdateRequest.model_validate({"name": " Minh, nam trầm "}).name == "Minh, nam trầm"
    for body in ({}, {"name": ""}, {"name": None}, {"gender": "other"}):
        with pytest.raises(ValidationError):
            VoiceUpdateRequest.model_validate(body)


def test_voice_out_matches_spec_example() -> None:
    created = datetime(2026, 10, 7, 11, 25, 3, tzinfo=UTC)
    voice = VoiceOut(
        id="voice_9t4w6p2c",
        is_builtin=False,
        name="Lão Trương (Phim mẫu 01)",
        gender="male",
        duration=8.384,
        ref_text=None,
        source={"type": "speaker", "job_id": "job_7k2m9qxa", "speaker_id": "spk_0"},  # type: ignore[arg-type]
        consent_note="Lưu từ Phim mẫu 01",
        created_at=created,
    )
    data = voice.model_dump(mode="json")
    assert data["duration"] == 8.38
    assert data["created_at"] == "2026-10-07T11:25:03Z"
    assert data["source"] == {"type": "speaker", "job_id": "job_7k2m9qxa", "speaker_id": "spk_0"}
    upload = VoiceOut.model_validate({**voice.model_dump(), "source": {"type": "upload"}})
    assert upload.model_dump(mode="json")["source"] == {"type": "upload"}


def test_task_out_shape() -> None:
    task = TaskOut(
        task_id="task_9w3c5h7e",
        action="preview",
        status="done",
        job_id=None,
        segment_id=None,
        result={
            "audio_url": "/api/v1/tasks/task_9w3c5h7e/audio",
            "duration": 2.41,
            "adapter": "indextts25_vi",
        },
        error=None,
        eta_hint=None,
        created_at=datetime(2026, 10, 7, 11, 30, 4, tzinfo=UTC),
        finished_at=datetime(2026, 10, 7, 11, 30, 41, tzinfo=UTC),
    )
    assert list(task.model_dump(mode="json")) == [
        "task_id",
        "action",
        "status",
        "job_id",
        "segment_id",
        "result",
        "error",
        "eta_hint",
        "created_at",
        "finished_at",
    ]


def test_mos_criteria_only_with_video_on_sync() -> None:
    dumped = [criterion.model_dump(mode="json") for criterion in DEFAULT_MOS_CRITERIA]
    assert dumped[0] == {"key": "naturalness", "label": "Giọng nghe có tự nhiên không?", "min": 1, "max": 5}
    assert dumped[2]["only_with_video"] is True
    assert "only_with_video" not in dumped[1]


def test_mos_requests() -> None:
    assert (
        MosSessionCreateRequest.model_validate({"set_id": "set_4m8q2x7c", "rater_name": "  "}).rater_name
        is None
    )
    with pytest.raises(ValidationError):
        MosSessionCreateRequest.model_validate({"set_id": "set_4m8q2x7c", "rater_name": "a" * 41})
    with pytest.raises(ValidationError):
        MosSessionCreateRequest.model_validate({"rater_name": "Hội đồng 1"})
    ok = MosRatingsRequest.model_validate(
        {
            "ratings": [
                {"item_id": "mi_q7w2k9ze", "naturalness": 4, "similarity": 3, "sync": None, "comment": None}
            ]
        }
    )
    assert ok.ratings[0].sync is None
    bad: list[dict[str, Any]] = [
        {"ratings": []},
        {"ratings": [{"item_id": "mi_q7w2k9ze", "naturalness": 6}]},
        {"ratings": [{"item_id": "mi_q7w2k9ze", "naturalness": 4, "sync": 0}]},
        {"ratings": [{"item_id": "mi_q7w2k9ze", "naturalness": 4, "comment": "x" * 501}]},
        {
            "ratings": [
                {"item_id": "mi_q7w2k9ze", "naturalness": 4},
                {"item_id": "mi_q7w2k9ze", "naturalness": 3},
            ]
        },
    ]
    for body in bad:
        with pytest.raises(ValidationError):
            MosRatingsRequest.model_validate(body)


def test_cleanup_request_defaults_and_strict_bool() -> None:
    default = CleanupRequest.model_validate({})
    assert (default.older_than_days, default.dry_run, default.archive) == (30, True, False)
    for body in (
        {"older_than_days": 0},
        {"archive": "true"},
        {"dry_run": 1},
        {"older_than_days": 30, "x": 1},
    ):
        with pytest.raises(ValidationError):
            CleanupRequest.model_validate(body)


# ---- HTTP: quyền và kiểm tra dữ liệu chạy trước thân endpoint ----
def test_auth_and_validation_over_http(
    client: TestClient,
    make_user: Callable[..., Any],
    make_admin: Callable[..., Any],
    login_user: Callable[..., str],
    login_admin: Callable[..., str],
) -> None:
    assert client.get("/api/v1/voices").status_code == 401
    assert client.get("/api/v1/system/capabilities").status_code == 401
    assert client.post("/api/v1/system/cleanup", json={}).status_code == 401
    assert client.get("/internal/jobs/job_7k2m9qxa/bundle").status_code == 401

    # Công khai: lỗi kiểm tra là 400 VALIDATION_ERROR, không cần phiên.
    response = client.post(
        "/api/v1/eval/mos/sessions", json={"set_id": "set_4m8q2x7c", "rater_name": "a" * 41}
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    response = client.get("/api/v1/eval/mos/items/mi_q7w2k9ze/audio?kind=video")
    assert response.status_code == 400
    assert response.json()["error"]["details"]["fields"][0]["field"] == "session"

    user = make_user()
    login_user(client, user)
    response = client.post("/api/v1/tts/preview", json={"text": "Chào"})
    assert response.status_code == 400
    response = client.get("/api/v1/voices?page_size=201")
    assert response.status_code == 400
    response = client.get("/api/v1/voices?gender=other")
    assert response.status_code == 400
    # Router người dùng không mở cho admin_session và ngược lại.
    assert client.get("/api/v1/system/status").status_code in (401, 403)

    admin = make_admin()
    login_admin(client, admin)
    response = client.post("/api/v1/system/cleanup", json={"archive": "yes"})
    assert response.status_code == 400
    assert response.json()["error"]["details"]["fields"][0]["field"] == "archive"
    response = client.get("/api/v1/eval/mos/results?set_id=set_4m8q2x7c&format=xlsx")
    assert response.status_code == 400
