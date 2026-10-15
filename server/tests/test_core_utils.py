"""Thời gian, phân trang, enum dùng chung, schema chung, settings."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Annotated

import pytest
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import timeutil
from app.core.enums import STAGE_ORDER, STAGE_WEIGHTS, StageName, StageStatus, stage_seq, weighted_progress
from app.core.pagination import PageParams, page_dict, page_params, paginate
from app.db.models import Job
from app.main import create_app
from app.schemas.common import MediaTime, Page, UtcDateTime
from app.settings import DEV_SECRET_KEY, Settings
from tests.conftest import Account


# ---- Thời gian ----
def test_iso_utc_format() -> None:
    value = datetime(2026, 10, 7, 17, 35, 2, 123456, tzinfo=timeutil.VN_TZ)
    assert timeutil.iso_utc(value) == "2026-10-07T10:35:02Z"
    assert timeutil.iso_utc(None) is None
    assert timeutil.iso_utc(datetime(2026, 10, 7, 10, 35, 2)) == "2026-10-07T10:35:02Z"
    assert timeutil.parse_iso_utc("2026-10-07T10:35:02Z") == datetime(2026, 10, 7, 10, 35, 2, tzinfo=UTC)


def test_media_time_rounding() -> None:
    assert timeutil.round_media_time(83.4249) == 83.42
    assert timeutil.round_media_time(2.675000001) == 2.68
    assert timeutil.round_media_time(None) is None


def test_vietnam_day_ranges() -> None:
    start, end = timeutil.vn_date_range(date(2026, 10, 1), date(2026, 10, 8))
    assert start == datetime(2026, 9, 30, 17, 0, tzinfo=UTC)
    assert end == datetime(2026, 10, 8, 17, 0, tzinfo=UTC)
    with pytest.raises(ValueError, match="from"):
        timeutil.vn_date_range(date(2026, 10, 9), date(2026, 10, 8))
    assert timeutil.vn_date_range(None, None) == (None, None)


def test_fake_clock_drives_vn_today() -> None:
    clock = timeutil.FakeClock(datetime(2026, 10, 7, 18, 30, tzinfo=UTC))  # 01:30 ngày 08/10 giờ VN
    timeutil.set_clock(clock)
    try:
        assert timeutil.vn_today() == date(2026, 10, 8)
        assert timeutil.vn_last_days(3) == [date(2026, 10, 6), date(2026, 10, 7), date(2026, 10, 8)]
        assert timeutil.vn_month_start_utc() == datetime(2026, 9, 30, 17, 0, tzinfo=UTC)
        assert timeutil.vn_week_start_utc() == datetime(2026, 10, 4, 17, 0, tzinfo=UTC)  # thứ Hai 05/10
        clock.advance(60)
        assert timeutil.now_iso() == "2026-10-07T18:31:00Z"
    finally:
        timeutil.set_clock(None)


# ---- Enum và tiến độ ----
def test_stage_constants() -> None:
    assert [stage.value for stage in STAGE_ORDER] == [
        "extract",
        "separate",
        "asr",
        "diarize",
        "translate",
        "tts",
        "mix",
    ]
    assert round(sum(STAGE_WEIGHTS.values()), 6) == 1.0
    assert stage_seq("extract") == 1 and stage_seq(StageName.MIX) == 7


def test_weighted_progress_examples_from_spec() -> None:
    done = (StageStatus.DONE, 1.0)
    # asr chạy được 0.42 thì job = 0.03 + 0.12 + 0.20 × 0.42.
    running_asr = {
        StageName.EXTRACT: done,
        StageName.SEPARATE: done,
        StageName.ASR: (StageStatus.RUNNING, 0.42),
    }
    assert weighted_progress(running_asr) == pytest.approx(0.234)
    awaiting_speakers = dict.fromkeys(STAGE_ORDER[:4], done)
    assert weighted_progress(awaiting_speakers) == 0.45
    awaiting_review = dict.fromkeys(STAGE_ORDER[:5], done)
    assert weighted_progress(awaiting_review) == 0.6
    imported = {**dict.fromkeys(STAGE_ORDER, done), StageName.ASR: (StageStatus.SKIPPED, 0.0)}
    assert weighted_progress(imported) == 1.0
    assert weighted_progress({}) == 0.0


# ---- Phân trang ----
# Dependency khai báo ở mức module: với `from __future__ import annotations`, chú thích của endpoint chỉ
# tham chiếu được tên ở mức module.
DEFAULT_PAGE = page_params()
SEGMENTS_PAGE = page_params(default_size=1000, max_size=1000)


def test_page_params_dependency() -> None:
    app = create_app()
    router = APIRouter()

    @router.get("/api/v1/_p/default")
    def default(paging: Annotated[PageParams, Depends(DEFAULT_PAGE)]) -> dict[str, int]:
        return {"page": paging.page, "page_size": paging.page_size, "offset": paging.offset}

    @router.get("/api/v1/_p/segments")
    def segments(paging: Annotated[PageParams, Depends(SEGMENTS_PAGE)]) -> dict[str, int]:
        return {"page": paging.page, "page_size": paging.page_size}

    app.include_router(router)
    client = TestClient(app)
    assert client.get("/api/v1/_p/default").json() == {"page": 1, "page_size": 20, "offset": 0}
    assert client.get("/api/v1/_p/default?page=3&page_size=100").json()["offset"] == 200
    for query in ["page=0", "page_size=101", "page_size=0", "page=abc"]:
        response = client.get(f"/api/v1/_p/default?{query}")
        assert response.status_code == 400, query
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert client.get("/api/v1/_p/segments").json() == {"page": 1, "page_size": 1000}
    assert client.get("/api/v1/_p/segments?page_size=1001").status_code == 400
    with pytest.raises(ValueError):
        page_params(default_size=200, max_size=100)


def test_paginate_counts_and_slices(
    db: Session, make_user: Callable[..., Account], make_job: Callable[..., str]
) -> None:
    owner = make_user()
    created = [
        make_job(
            owner, title=f"video_{i}", created_at=datetime(2026, 10, 1, 8, i, tzinfo=UTC), with_files=False
        )
        for i in range(5)
    ]
    stmt = select(Job).where(Job.owner_id == owner.id).order_by(Job.created_at.desc())
    items, total = paginate(db, stmt, PageParams(page=2, page_size=2))
    assert total == 5
    assert [job.id for job in items] == [created[2], created[1]]
    body = page_dict([job.id for job in items], PageParams(page=2, page_size=2), total)
    assert body == {"items": [created[2], created[1]], "page": 2, "page_size": 2, "total": 5}
    empty, total_empty = paginate(db, stmt, PageParams(page=9, page_size=2))
    assert (empty, total_empty) == ([], 5)


# ---- Schema chung ----
class _Sample(BaseModel):
    at: UtcDateTime
    start: MediaTime
    maybe: UtcDateTime | None = None


def test_common_schema_serialization() -> None:
    sample = _Sample(at=datetime(2026, 10, 7, 10, 35, 2, 999000, tzinfo=UTC), start=83.4249)
    assert sample.model_dump(mode="json") == {"at": "2026-10-07T10:35:02Z", "start": 83.42, "maybe": None}
    page = Page[int](items=[1, 2], page=1, page_size=20, total=2)
    assert page.model_dump() == {"items": [1, 2], "page": 1, "page_size": 20, "total": 2}


# ---- Settings ----
def test_settings_defaults_and_secret_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("SECRET_KEY", "API_KEY", "DUB_PROFILE", "COOKIE_SECURE"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings()
    assert settings.DUB_PROFILE == "gpu12"
    assert settings.GPU_MODE == "local"
    assert settings.PAYMENT_PROVIDER == "simulated"
    assert settings.max_upload_bytes == 2048 * 1024 * 1024
    assert settings.MAX_MEDIA_DURATION_SEC == 1800
    assert (settings.MAX_ACTIVE_JOBS, settings.MAX_ACTIVE_JOBS_PER_USER) == (5, 2)
    assert settings.voice_sample_max_bytes == 10 * 1024 * 1024
    assert settings.job_json_max_bytes == 5 * 1024 * 1024
    assert settings.COOKIE_SECURE is None
    assert settings.api_key() is None
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        settings.secret_key()
    monkeypatch.setenv("DUB_PROFILE", "dev")
    assert Settings().secret_key() == DEV_SECRET_KEY
    monkeypatch.setenv("SECRET_KEY", "  ")
    assert Settings().SECRET_KEY is None
    monkeypatch.setenv("COOKIE_SECURE", "auto")
    assert Settings().COOKIE_SECURE is None
    monkeypatch.setenv("GPU_MODE", "remote")
    with pytest.raises(ValueError, match="GPU_MODE"):
        Settings()


def test_migration_url_falls_back_to_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MIGRATION_DATABASE_URL", raising=False)
    settings = Settings()
    assert settings.migration_database_url == settings.DATABASE_URL
