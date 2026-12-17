# ruff: noqa: F811
"""POST /api/v1/jobs: tải lên theo luồng, kiểm file, options, giá, hàng đợi."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import storage
from app.db.models import CreditHold, CreditLedgerEntry, Job, User
from app.ids import SYSTEM_USER_ID
from app.settings import get_settings
from tests.conftest import Account
from tests.jobs_support import Infra, jobs_infra, media_files, stream_events, upload  # noqa: F401

pytestmark = pytest.mark.usefixtures("jobs_infra")


@pytest.fixture
def user(make_user: Callable[..., Account], client: TestClient, login_user: Callable[..., str]) -> Account:
    account = make_user("minhanh@example.com", balance=12)
    login_user(client, account)
    return account


def _jobs(db: Session) -> list[Job]:
    return list(db.scalars(select(Job)).all())


def test_create_job_happy_path(
    client: TestClient,
    user: Account,
    media_files: dict[str, Path],
    db: Session,
    jobs_infra: Infra,
    redis_client: Any,
) -> None:
    response = upload(client, media_files["ok"], options={"source_lang": "en"}, expected=1)
    assert response.status_code == 201, response.text
    body = response.json()
    job_id = body["id"]
    assert response.headers["location"] == f"/api/v1/jobs/{job_id}"
    assert body["title"] == "phim_mau_01"
    assert body["owner_id"] == user.id
    assert body["input"]["filename"] == "phim_mau_01.mp4"
    assert body["input"]["size_bytes"] == media_files["ok"].stat().st_size
    assert 2.5 < body["input"]["duration"] < 3.5
    assert body["options"]["source_lang"] == "en"
    assert body["options"]["tts"] == {
        "adapter": "indextts25_vi",
        "duration_mode": 2,
        "default_voice": "clone",
    }
    assert body["options"]["translation"]["adapter"] == "llm_api"
    assert [stage["name"] for stage in body["stages"]] == [
        "extract",
        "separate",
        "asr",
        "diarize",
        "translate",
        "tts",
        "mix",
    ]
    # Pipeline rảnh nên job được chạy ngay: khâu extract vào hàng cpu.
    assert body["status"] == "running"
    assert body["current_stage"] == "extract"
    assert body["queue_position"] == 1
    assert body["billing"]["kind"] == "dub"
    assert body["billing"]["status"] == "held"
    assert body["billing"]["credits"] == 1
    assert body["billing"]["hold_id"].startswith("hld_")
    assert body["credits_spent"] == 0
    assert jobs_infra.stages_sent(job_id) == ["extract"]
    # File đã đổi tên từ .part, job.json ban đầu đã ghi.
    assert storage.input_source_path(job_id, "mp4").is_file()
    assert not storage.input_source_path(job_id, "mp4").with_name("source.mp4.part").exists()
    doc = json.loads(storage.job_json_path(job_id).read_text(encoding="utf-8"))
    assert doc["video"] == "input/source.mp4" and doc["segments"] == [] and doc["speakers"] == {}
    # Credit: 12 - 1, khoản giữ held, dòng sổ hold.
    db.expire_all()
    owner = db.get(User, user.id)
    assert owner is not None and owner.balance == 11
    hold = db.scalars(select(CreditHold).where(CreditHold.job_id == job_id)).one()
    assert hold.status == "held" and hold.amount == 1 and hold.job_title == "phim_mau_01"
    assert (
        db.scalars(select(CreditLedgerEntry).where(CreditLedgerEntry.hold_id == hold.id)).one().amount == -1
    )
    statuses = [
        (data["status"], data["previous"])
        for event, data in stream_events(redis_client, job_id)
        if event == "job.status"
    ]
    assert statuses == [("queued", None), ("running", "queued")]


def test_second_job_waits_in_queue(
    client: TestClient, user: Account, media_files: dict[str, Path], jobs_infra: Infra
) -> None:
    first = upload(client, media_files["ok"]).json()
    second = upload(client, media_files["ok"], filename="clip.mp4").json()
    assert first["status"] == "running"
    assert second["status"] == "queued"
    assert second["queue_position"] == 2
    assert second["title"] == "clip"
    assert jobs_infra.stages_sent(second["id"]) == []


def test_queue_full_per_user_before_body(
    client: TestClient, user: Account, media_files: dict[str, Path], make_job: Callable[..., str]
) -> None:
    make_job(user, status="queued")
    make_job(user, status="running", current_stage="asr")
    response = upload(client, media_files["ok"])
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "QUEUE_FULL"
    assert response.json()["error"]["details"] == {"scope": "user", "limit": 2}


def test_queue_full_system(
    client: TestClient,
    user: Account,
    media_files: dict[str, Path],
    make_job: Callable[..., str],
    make_user: Callable[..., Account],
) -> None:
    for _ in range(5):
        make_job(make_user(), status="queued")
    response = upload(client, media_files["ok"])
    assert response.status_code == 429
    assert response.json()["error"]["details"] == {"scope": "system", "limit": 5}


def test_disk_full(
    client: TestClient, user: Account, media_files: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DISK_MIN_FREE_GB", "100000000")
    get_settings.cache_clear()
    response = upload(client, media_files["ok"])
    assert response.status_code == 507
    assert response.json()["error"]["code"] == "DISK_FULL"


def test_unsupported_extension(
    client: TestClient, user: Account, media_files: dict[str, Path], db: Session
) -> None:
    response = upload(client, media_files["ok"], filename="trailer.avi")
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"
    assert _jobs(db) == []
    assert not any(storage.jobs_dir().glob("job_*")) if storage.jobs_dir().exists() else True


def test_file_too_large(
    client: TestClient,
    user: Account,
    media_files: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
    db: Session,
) -> None:
    monkeypatch.setenv("MAX_UPLOAD_MB", "0")
    get_settings.cache_clear()
    response = upload(client, media_files["ok"])
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "FILE_TOO_LARGE"
    assert _jobs(db) == []


def test_missing_file_and_bad_options(
    client: TestClient, user: Account, media_files: dict[str, Path]
) -> None:
    response = client.post("/api/v1/jobs", data={"options": "{}"}, files={"x": ("a.txt", b"1", "text/plain")})
    assert response.status_code == 400
    assert response.json()["error"]["details"]["fields"][0]["field"] == "file"
    response = upload(client, media_files["ok"], options="{khong phai json")
    assert response.status_code == 400
    assert response.json()["error"]["details"]["fields"][0]["field"] == "options"
    response = upload(client, media_files["ok"], expected="abc")
    assert response.status_code == 400


@pytest.mark.parametrize(
    ("options", "field"),
    [
        ({"source_lang": "ja"}, "source_lang"),
        ({"tts": {"adapter": "indextts2_vi"}}, "tts.adapter"),  # chưa sẵn sàng (jobs_support)
        ({"tts": {"adapter": "khong_co"}}, "tts.adapter"),
        ({"translation": {"adapter": "nllb200"}}, "translation.adapter"),
        ({"tts": {"duration_mode": 3}}, "tts.duration_mode"),
        ({"diarize": {"min_speakers": 4, "max_speakers": 2}}, "diarize"),
    ],
)
def test_invalid_options(
    client: TestClient, user: Account, media_files: dict[str, Path], options: dict[str, Any], field: str
) -> None:
    response = upload(client, media_files["ok"], options=options)
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "INVALID_OPTIONS"
    assert error["details"]["field"].startswith(field)


def test_valid_custom_adapter(client: TestClient, user: Account, media_files: dict[str, Path]) -> None:
    response = upload(
        client,
        media_files["ok"],
        options={
            "tts": {"adapter": "f5tts_vi", "duration_mode": 1},
            "diarize": {"max_speakers": 4},
            "translation": {"glossary": [{"src": "老张", "vi": "Lão Trương"}]},
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["options"]["tts"]["adapter"] == "f5tts_vi"
    assert body["options"]["diarize"] == {"enabled": True, "min_speakers": None, "max_speakers": 4}
    assert body["options"]["translation"]["glossary"] == [{"src": "老张", "vi": "Lão Trương"}]


@pytest.mark.parametrize(("name", "reason"), [("broken", "unreadable"), ("silent", "no_audio_stream")])
def test_probe_failures(
    client: TestClient, user: Account, media_files: dict[str, Path], name: str, reason: str, db: Session
) -> None:
    response = upload(client, media_files[name])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "MEDIA_PROBE_FAILED"
    assert response.json()["error"]["details"]["reason"] == reason
    assert _jobs(db) == []
    db.expire_all()
    assert db.get(User, user.id).balance == 12  # type: ignore[union-attr]


def test_media_too_long(
    client: TestClient, user: Account, media_files: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MAX_MEDIA_DURATION_SEC", "2")
    get_settings.cache_clear()
    response = upload(client, media_files["ok"])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "MEDIA_TOO_LONG"


def test_price_changed(client: TestClient, user: Account, media_files: dict[str, Path], db: Session) -> None:
    response = upload(client, media_files["ok"], expected=0)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PRICE_CHANGED"
    assert response.json()["error"]["details"] == {"expected": 0, "actual": 1}
    assert _jobs(db) == []


def test_insufficient_credits(
    client: TestClient,
    make_user: Callable[..., Account],
    login_user: Callable[..., str],
    media_files: dict[str, Path],
    db: Session,
) -> None:
    poor = make_user("ngheo@example.com", balance=0)
    login_user(client, poor)
    response = upload(client, media_files["ok"])
    assert response.status_code == 402
    details = response.json()["error"]["details"]
    assert details["required"] == 1 and details["balance"] == 0 and details["shortfall"] == 1
    assert "suggested_pack_id" in details
    assert _jobs(db) == []
    assert not any(storage.jobs_dir().glob("job_*"))


def test_api_key_job_is_exempt(
    client: TestClient, media_files: dict[str, Path], api_key_headers: dict[str, str], db: Session
) -> None:
    response = upload(client, media_files["ok"], headers=api_key_headers)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["owner_id"] == SYSTEM_USER_ID
    assert body["billing"] == {
        "kind": "exempt",
        "status": "exempt",
        "credits": 0,
        "run_no": 1,
        "hold_id": None,
    }
    assert db.scalars(select(CreditHold)).all() == []


def test_requires_login(client: TestClient, media_files: dict[str, Path]) -> None:
    assert upload(client, media_files["ok"]).status_code == 401
