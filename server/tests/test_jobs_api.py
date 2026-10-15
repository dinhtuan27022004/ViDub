# ruff: noqa: F811
"""GET /jobs, GET /jobs/{id}, DELETE /jobs/{id}, GET export, GET metrics, GET outputs, GET /me/dashboard."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import storage
from app.core.timeutil import utcnow
from app.db.models import (
    CreditHold,
    Job,
    JobAddressMatrix,
    JobEvent,
    JobMetrics,
    Output,
    Segment,
    Speaker,
    Task,
    User,
)
from app.db.session import session_scope, unique_id
from tests.conftest import Account
from tests.jobs_support import jobs_infra  # noqa: F401

pytestmark = pytest.mark.usefixtures("jobs_infra")


@pytest.fixture
def user(make_user: Callable[..., Account], client: TestClient, login_user: Callable[..., str]) -> Account:
    account = make_user("minhanh@example.com", balance=12)
    login_user(client, account)
    return account


def _hold(
    job_id: str,
    user_id: str,
    *,
    status: str,
    amount: int = 6,
    run_no: int = 1,
    settled_at: datetime | None = None,
    title: str = "phim",
) -> str:
    with session_scope() as db:
        hold = CreditHold(
            id=unique_id(db, CreditHold),
            user_id=user_id,
            job_id=job_id,
            run_no=run_no,
            purpose="dub",
            voice_key="indextts2_vi_m2",
            job_title=title,
            minutes=amount,
            credits_per_minute=1,
            amount=amount,
            status=status,
            settled_reason="completed" if status == "charged" else None,
            settled_at=settled_at,
        )
        db.add(hold)
        db.flush()
        return hold.id


def _segments(job_id: str) -> None:
    with session_scope() as db:
        db.add(
            Speaker(
                job_id=job_id,
                label="SPK_0",
                name="Lão Trương",
                voice_mode="clone",
                ref_audio="refs/SPK_0.wav",
                ref_spans=[{"start": 1.0, "end": 2.0}],
                ref_duration=1.0,
                ref_source="auto",
                segment_count=2,
                total_speech=3.0,
                relation={"age_group": "older", "gender": "male", "role": None},
            )
        )
        db.flush()
        db.add(
            Segment(
                job_id=job_id,
                idx=12,
                start_sec=83.42,
                end_sec=86.10,
                speaker_label="SPK_0",
                addressee="all",
                text="你怎么现在才来？",
                # nói 1,6 giây (ngân sách âm tiết theo thời gian nói thật, ADR 0998)
                words=[{"w": "你怎么现在才来", "start": 83.42, "end": 85.02}],
                vi="Sao giờ anh mới tới?",
                vi_max_chars=46,
                version=3,
                tts_status="done",
                tts_audio="tts/12.wav",
                tts_duration=2.61,
                tts_target_duration=2.68,
                tts_duration_mode=2,
                tts_speed=1.0,
                tts_hash="5d41a9c27e3b8f06",
                tts_meta={"strategy": "native"},
            )
        )
        db.add(
            Segment(
                job_id=job_id,
                idx=13,
                start_sec=86.40,
                end_sec=88.95,
                speaker_label="SPK_0",
                text="路上堵车了，对不起。",
                vi=None,
                asr_confidence=0.4,
            )
        )


# ---- GET /jobs ----
def test_list_filters_search_sort_and_counts(
    client: TestClient, user: Account, make_job: Callable[..., str], make_user: Callable[..., Account]
) -> None:
    base = datetime(2026, 10, 7, 8, 0, tzinfo=UTC)
    a = make_job(user, status="completed", title="Phim mẫu 01", duration=312.48, created_at=base)
    b = make_job(
        user,
        status="awaiting_speakers",
        title="phim_mau_02",
        duration=95.0,
        created_at=base + timedelta(hours=1),
    )
    c = make_job(
        user, status="failed", title="Trailer mới", duration=270.0, created_at=base + timedelta(hours=2)
    )
    make_job(make_user(), status="completed", title="Phim của người khác")
    with session_scope() as db:
        db.get(Job, c).error = {"code": "TTS_FAILED", "message": "x", "details": {"stage": "tts"}}  # type: ignore[union-attr]
    body = client.get("/api/v1/jobs").json()
    assert [item["id"] for item in body["items"]] == [c, b, a]
    assert body["total"] == 3 and body["page"] == 1 and body["page_size"] == 20
    assert body["status_counts"] == {
        "queued": 0,
        "running": 0,
        "awaiting_speakers": 1,
        "awaiting_review": 0,
        "completed": 1,
        "failed": 1,
        "cancelled": 0,
    }
    item_c = body["items"][0]
    assert item_c["error_code"] == "TTS_FAILED" and item_c["queue_position"] is None
    assert "stages" not in item_c and "options" not in item_c
    assert [i["id"] for i in client.get("/api/v1/jobs?sort=oldest").json()["items"]] == [a, b, c]
    assert [i["id"] for i in client.get("/api/v1/jobs?sort=longest").json()["items"]] == [a, c, b]
    assert [i["id"] for i in client.get("/api/v1/jobs?sort=title").json()["items"]] == [a, b, c]
    filtered = client.get("/api/v1/jobs?status=awaiting_speakers,completed").json()
    assert {i["id"] for i in filtered["items"]} == {a, b}
    assert filtered["status_counts"]["failed"] == 1  # không phụ thuộc bộ lọc
    assert [i["id"] for i in client.get("/api/v1/jobs?q=PHIM_MAU").json()["items"]] == [b]
    assert [i["id"] for i in client.get("/api/v1/jobs?q=mẫu").json()["items"]] == [a]
    assert client.get("/api/v1/jobs?q=%25").json()["total"] == 0
    paged = client.get("/api/v1/jobs?page=2&page_size=2").json()
    assert [i["id"] for i in paged["items"]] == [a] and paged["total"] == 3


@pytest.mark.parametrize("query", ["status=ja", "sort=abc", "page=0", "page_size=101"])
def test_list_validation(client: TestClient, user: Account, query: str) -> None:
    response = client.get(f"/api/v1/jobs?{query}")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_list_requires_login(client: TestClient) -> None:
    assert client.get("/api/v1/jobs").status_code == 401


def test_list_billing_and_credits_spent(
    client: TestClient, user: Account, make_job: Callable[..., str]
) -> None:
    job = make_job(user, status="completed", billing_kind="new_version", run_no=2)
    _hold(job, user.id, status="charged", run_no=1, settled_at=utcnow())
    hold2 = _hold(job, user.id, status="charged", run_no=2, settled_at=utcnow())
    exempt = make_job(user, status="queued", billing_kind="exempt")
    legacy = make_job(user, status="queued")
    items = {i["id"]: i for i in client.get("/api/v1/jobs").json()["items"]}
    assert items[job]["billing"] == {
        "kind": "new_version",
        "status": "charged",
        "credits": 6,
        "run_no": 2,
        "hold_id": hold2,
    }
    assert items[job]["credits_spent"] == 12
    assert items[exempt]["billing"]["status"] == "exempt"
    assert items[legacy]["billing"] is None
    assert items[exempt]["queue_position"] == 1 and items[legacy]["queue_position"] == 2


# ---- GET /jobs/{id} ----
def test_detail_and_ownership(
    client: TestClient, user: Account, make_job: Callable[..., str], make_user: Callable[..., Account]
) -> None:
    job_id = make_job(
        user,
        status="running",
        current_stage="asr",
        stages={"extract": "done", "separate": "done", "asr": "running"},
    )
    with session_scope() as db:
        from app.db.models import JobStage

        row = db.get(JobStage, (job_id, "asr"))
        assert row is not None
        row.started_at = utcnow() - timedelta(seconds=92)
        row.progress = 0.42
        row.message = "Đã nhận dạng 131/312 giây âm thanh"
    _segments(job_id)
    body = client.get(f"/api/v1/jobs/{job_id}").json()
    assert body["status"] == "running" and body["queue_position"] == 1
    assert body["counts"] == {"segments": 2, "speakers": 1}
    asr = body["stages"][2]
    assert asr["name"] == "asr" and asr["progress"] == 0.42 and 91 <= asr["elapsed_sec"] <= 95
    assert body["address_matrix"] is None and body["thumbnail_url"] is None
    other = make_job(make_user(), status="completed", is_sample=True)
    response = client.get(f"/api/v1/jobs/{other}")
    assert response.status_code == 404 and response.json()["error"]["code"] == "JOB_NOT_FOUND"
    assert client.get("/api/v1/jobs/job_khong_co").status_code == 404


# ---- DELETE ----
def test_delete_job_releases_hold_and_removes_files(
    client: TestClient, user: Account, make_job: Callable[..., str], db: Session
) -> None:
    job_id = make_job(user, status="awaiting_review", billing_kind="dub")
    with session_scope() as session:
        owner = session.get(User, user.id)
        assert owner is not None
        owner.balance = 6
    from app.credits import service as credit_service

    with session_scope() as session:
        job = session.get(Job, job_id)
        assert job is not None
        quote = credit_service.quote(session, None, None, "indextts2_vi_m2", duration=312.48)
        credit_service.hold(session, user_id=user.id, job=job, quote=quote)
    _segments(job_id)
    with session_scope() as session:
        session.add(JobEvent(job_id=job_id, stream_id="1-0", type="job.status", data={}))
        session.add(
            Task(
                id="task_ffffffff",
                job_id=job_id,
                owner_id=user.id,
                action="retranslate",
                status="done",
                segment_idx=12,
            )
        )
    response = client.delete(f"/api/v1/jobs/{job_id}")
    assert response.status_code == 204 and response.content == b""
    db.expire_all()
    assert db.get(Job, job_id) is None
    assert db.scalars(select(Segment).where(Segment.job_id == job_id)).all() == []
    assert db.get(Task, "task_ffffffff") is None
    hold = db.scalars(select(CreditHold).where(CreditHold.job_id == job_id)).one()
    assert hold.status == "released" and hold.settled_reason == "deleted"
    assert db.get(User, user.id).balance == 6  # type: ignore[union-attr]
    assert not storage.job_dir(job_id).exists()
    assert client.get(f"/api/v1/jobs/{job_id}").status_code == 404


def test_delete_conflicts(
    client: TestClient, user: Account, make_job: Callable[..., str], make_user: Callable[..., Account]
) -> None:
    sample = make_job(user, status="completed", is_sample=True)
    assert client.delete(f"/api/v1/jobs/{sample}").json()["error"]["code"] == "SAMPLE_JOB_PROTECTED"
    busy = make_job(user, status="queued")
    response = client.delete(f"/api/v1/jobs/{busy}")
    assert response.status_code == 409 and response.json()["error"]["code"] == "JOB_BUSY"
    pending = make_job(user, status="completed")
    with session_scope() as session:
        session.add(
            Task(
                id="task_gggggggg",
                job_id=pending,
                owner_id=user.id,
                action="synthesize",
                status="queued",
                segment_idx=1,
            )
        )
    response = client.delete(f"/api/v1/jobs/{pending}")
    assert response.json()["error"]["code"] == "TASK_ALREADY_PENDING"
    assert response.json()["error"]["details"]["task_ids"] == ["task_gggggggg"]
    other_sample = make_job(make_user(), status="completed", is_sample=True)
    assert client.delete(f"/api/v1/jobs/{other_sample}").status_code == 404


# ---- Export ----
def test_export_job_json(client: TestClient, user: Account, make_job: Callable[..., str]) -> None:
    job_id = make_job(
        user,
        status="completed",
        title="phim_mau_01",
        source_lang="auto",
        stages={"extract": "done", "separate": "done"},
    )
    with session_scope() as session:
        job = session.get(Job, job_id)
        assert job is not None
        job.detected_lang = "zh"
    _segments(job_id)
    with session_scope() as session:
        session.add(
            JobAddressMatrix(
                job_id=job_id,
                status="ready",
                version=4,
                approved_version=4,
                self_terms={"SPK_0": "tôi"},
                cells=[
                    {
                        "from": "SPK_0",
                        "to": "all",
                        "term": "mọi người",
                        "suggested_term": "mọi người",
                        "edited": False,
                        "line_count": 2,
                    }
                ],
            )
        )
    response = client.get(f"/api/v1/jobs/{job_id}/export")
    assert response.status_code == 200
    assert response.headers["content-disposition"] == 'attachment; filename="phim_mau_01.json"'
    doc = response.json()
    assert doc["schema_version"] == "1.0" and doc["job_id"] == job_id
    assert (
        doc["video"] == "input/source.mp4"
        and doc["source_lang"] == "zh"
        and doc["background"] == "stems/bgm.wav"
    )
    assert doc["speakers"]["SPK_0"] == {
        "name": "Lão Trương",
        "relation": {"age_group": "older", "gender": "male", "role": None},
        "ref_audio": "refs/SPK_0.wav",
        "voice_mode": "clone",
        "voice_id": None,
    }
    assert doc["address_matrix"] == {
        "version": 4,
        "approved_version": 4,
        "self_terms": {"SPK_0": "tôi"},
        "cells": [
            {
                "from": "SPK_0",
                "to": "all",
                "term": "mọi người",
                "suggested_term": "mọi người",
                "edited": False,
                "line_count": 2,
            }
        ],
    }
    seg12, seg13 = doc["segments"]
    assert seg12["id"] == 12 and seg12["speaker"] == "SPK_0" and seg12["addressee"] == "all"
    assert seg12["tts"] == {
        "audio": "tts/12.wav",
        "duration": 2.61,
        "target_duration": 2.68,
        "duration_mode": 2,
        "speed": 1.0,
        "hash": "5d41a9c27e3b8f06",
    }
    assert seg12["translation"] == {"stale": False} and seg12["address_mismatch"] is False
    assert "version" not in seg12 and "flags" not in seg12 and "timing_edited" not in seg12
    assert seg13["vi"] is None and seg13["tts"] is None
    # Bản export nhập lại được (import chuẩn hoá null của background và khối tts).
    from app.core import jobfile_sync as sync

    reparsed = sync.parse_import_document(json.dumps(doc).encode())
    assert reparsed["segments"][0]["id"] == 12 and "background" in reparsed


# ---- Outputs ----
def _make_outputs(job_id: str) -> None:
    for run_no, adapter in ((1, "indextts2_vi"), (2, "f5tts_vi")):
        storage.atomic_write_bytes(storage.output_video_path(job_id, run_no), bytes(range(256)) * 4)
        storage.atomic_write_bytes(storage.output_dubbed_audio_path(job_id, run_no), b"RIFF" + b"\x00" * 100)
        with session_scope() as session:
            for kind, rel, mime in (
                ("video", f"output/r{run_no}/dubbed.mp4", "video/mp4"),
                ("dubbed_audio", f"output/r{run_no}/vi_audio.wav", "audio/wav"),
            ):
                session.add(
                    Output(
                        job_id=job_id,
                        run_no=run_no,
                        kind=kind,
                        path=rel,
                        tts_adapter=adapter,
                        mime=mime,
                        size_bytes=1,
                    )
                )
    storage.atomic_write_bytes(storage.stems_vocals_path(job_id), b"RIFF")
    storage.atomic_write_bytes(storage.stems_bgm_path(job_id), b"RIFF1")
    storage.atomic_write_bytes(storage.thumbnail_path(job_id), b"\xff\xd8\xff")


def test_outputs_list_and_files(client: TestClient, user: Account, make_job: Callable[..., str]) -> None:
    job_id = make_job(user, status="completed", title="phim_mau_01", run_no=2)
    _segments(job_id)
    _make_outputs(job_id)
    body = client.get(f"/api/v1/jobs/{job_id}/outputs").json()
    assert body["job_id"] == job_id and body["run_no"] == 2 and body["outputs_stale"] is False
    summary = [(i["kind"], i["run_no"], i["tts_adapter"], i["filename"]) for i in body["items"]]
    assert summary == [
        ("video", 2, "f5tts_vi", "phim_mau_01_vi.mp4"),
        ("video", 1, "indextts2_vi", "phim_mau_01_vi_r1.mp4"),
        ("dubbed_audio", 2, "f5tts_vi", "phim_mau_01_vi.wav"),
        ("dubbed_audio", 1, "indextts2_vi", "phim_mau_01_vi_r1.wav"),
        ("vtt", None, None, "phim_mau_01_vi.vtt"),
        ("vocals", None, None, "phim_mau_01_vocals.wav"),
        ("background", None, None, "phim_mau_01_bgm.wav"),
        ("source", None, None, "phim_mau_01.mp4"),
        ("thumbnail", None, None, "phim_mau_01.jpg"),
        ("job_json", None, None, "phim_mau_01.json"),
    ]
    assert body["items"][0]["url"] == f"/api/v1/jobs/{job_id}/outputs/video?run_no=2"
    assert body["items"][0]["size"] == 1024
    vtt_item = body["items"][4]
    assert vtt_item["size"] is None and vtt_item["created_at"] is None

    video = client.get(f"/api/v1/jobs/{job_id}/outputs/video")
    assert video.status_code == 200 and video.headers["content-type"] == "video/mp4"
    assert video.headers["content-disposition"] == 'attachment; filename="phim_mau_01_vi.mp4"'
    assert video.headers["accept-ranges"] == "bytes"
    partial = client.get(f"/api/v1/jobs/{job_id}/outputs/video?run_no=1", headers={"Range": "bytes=0-9"})
    assert partial.status_code == 206 and len(partial.content) == 10
    assert "phim_mau_01_vi_r1.mp4" in partial.headers["content-disposition"]
    assert (
        client.get(f"/api/v1/jobs/{job_id}/outputs/video?run_no=5").json()["error"]["code"]
        == "OUTPUT_NOT_FOUND"
    )

    vtt = client.get(f"/api/v1/jobs/{job_id}/outputs/vtt")
    assert vtt.status_code == 200 and vtt.headers["content-type"].startswith("text/vtt")
    assert vtt.text == "WEBVTT\n\n1\n00:01:23.420 --> 00:01:26.100\nSao giờ anh mới tới?\n"
    both = client.get(f"/api/v1/jobs/{job_id}/outputs/vtt?subtitle=both").text
    assert "你怎么现在才来？\nSao giờ anh mới tới?" in both and "2\n00:01:26.400" in both
    assert client.get(f"/api/v1/jobs/{job_id}/outputs/vtt?subtitle=x").status_code == 400

    assert client.get(f"/api/v1/jobs/{job_id}/outputs/background").content == b"RIFF1"
    assert client.get(f"/api/v1/jobs/{job_id}/outputs/thumbnail").headers["content-type"] == "image/jpeg"
    source = client.get(f"/api/v1/jobs/{job_id}/outputs/source")
    assert source.status_code == 200 and "phim_mau_01.mp4" in source.headers["content-disposition"]
    job_json = client.get(f"/api/v1/jobs/{job_id}/outputs/job_json")
    assert job_json.json()["job_id"] == job_id
    for kind in ("srt", "bundle", "abc"):
        response = client.get(f"/api/v1/jobs/{job_id}/outputs/{kind}")
        assert response.status_code == 404 and response.json()["error"]["code"] == "INVALID_OUTPUT_KIND"


def test_outputs_before_processing(
    client: TestClient, user: Account, make_job: Callable[..., str], make_user: Callable[..., Account]
) -> None:
    job_id = make_job(user, status="queued")
    body = client.get(f"/api/v1/jobs/{job_id}/outputs").json()
    assert [item["kind"] for item in body["items"]] == ["source", "job_json"]
    for kind in ("video", "vtt", "vocals", "thumbnail"):
        assert (
            client.get(f"/api/v1/jobs/{job_id}/outputs/{kind}").json()["error"]["code"] == "OUTPUT_NOT_FOUND"
        )
    other = make_job(make_user(), status="completed")
    assert client.get(f"/api/v1/jobs/{other}/outputs").json()["error"]["code"] == "JOB_NOT_FOUND"
    assert client.get(f"/api/v1/jobs/{other}/outputs/video").json()["error"]["code"] == "JOB_NOT_FOUND"


def _add_preview(job_id: str, run_no: int, data: bytes, adapter: str = "f5tts_vi") -> None:
    storage.atomic_write_bytes(storage.output_preview_path(job_id, run_no), data)
    with session_scope() as session:
        session.add(
            Output(
                job_id=job_id,
                run_no=run_no,
                kind="preview",
                path=storage.output_preview_rel(run_no),
                tts_adapter=adapter,
                mime="video/mp4",
                size_bytes=len(data),
            )
        )


def test_outputs_preview_kinds_for_web_player(
    client: TestClient, user: Account, make_job: Callable[..., str], make_user: Callable[..., Account]
) -> None:
    """preview (video lồng tiếng 480p) và source_preview (video gốc 480p) cho trình phát web: có trong danh
    sách khi file đã có, phát theo Range; lượt chưa có bản xem trước thì trả file đầy đủ; tải về vẫn là video
    đầy đủ."""
    job_id = make_job(user, status="completed", title="phim_mau_01", run_no=2)
    _segments(job_id)
    _make_outputs(job_id)
    _add_preview(job_id, 2, b"P2" * 300)
    storage.atomic_write_bytes(storage.source_preview_path(job_id), b"S" * 700)
    body = client.get(f"/api/v1/jobs/{job_id}/outputs").json()
    summary = [(i["kind"], i["run_no"], i["tts_adapter"], i["filename"], i["size"]) for i in body["items"]]
    assert summary[:5] == [
        ("video", 2, "f5tts_vi", "phim_mau_01_vi.mp4", 1024),
        ("video", 1, "indextts2_vi", "phim_mau_01_vi_r1.mp4", 1024),
        ("dubbed_audio", 2, "f5tts_vi", "phim_mau_01_vi.wav", 104),
        ("dubbed_audio", 1, "indextts2_vi", "phim_mau_01_vi_r1.wav", 104),
        ("preview", 2, "f5tts_vi", "phim_mau_01_vi_480p.mp4", 600),
    ]
    kinds = [i["kind"] for i in body["items"]]
    assert kinds[kinds.index("source") + 1] == "source_preview"
    by_kind = {i["kind"]: i for i in body["items"]}
    assert by_kind["preview"]["url"] == f"/api/v1/jobs/{job_id}/outputs/preview?run_no=2"
    assert by_kind["preview"]["content_type"] == "video/mp4"
    source_preview = by_kind["source_preview"]
    assert source_preview["url"] == f"/api/v1/jobs/{job_id}/outputs/source_preview"
    assert (source_preview["filename"], source_preview["size"], source_preview["run_no"]) == (
        "phim_mau_01_480p.mp4",
        700,
        None,
    )

    preview = client.get(f"/api/v1/jobs/{job_id}/outputs/preview")
    assert preview.status_code == 200 and preview.content == b"P2" * 300
    assert preview.headers["content-type"] == "video/mp4" and preview.headers["accept-ranges"] == "bytes"
    assert preview.headers["content-disposition"] == 'inline; filename="phim_mau_01_vi_480p.mp4"'
    partial = client.get(f"/api/v1/jobs/{job_id}/outputs/preview?run_no=2", headers={"Range": "bytes=2-5"})
    assert partial.status_code == 206 and partial.content == b"P2P2"
    assert partial.headers["content-range"] == "bytes 2-5/600"
    # Lượt 1 chưa có bản xem trước: trả video đầy đủ của lượt 1.
    fallback = client.get(f"/api/v1/jobs/{job_id}/outputs/preview?run_no=1", headers={"Range": "bytes=0-3"})
    assert fallback.status_code == 206 and fallback.content == bytes(range(4))
    assert "phim_mau_01_vi_r1.mp4" in fallback.headers["content-disposition"]
    assert (
        client.get(f"/api/v1/jobs/{job_id}/outputs/preview?run_no=7").json()["error"]["code"]
        == "OUTPUT_NOT_FOUND"
    )
    src = client.get(f"/api/v1/jobs/{job_id}/outputs/source_preview", headers={"Range": "bytes=0-9"})
    assert src.status_code == 206 and src.content == b"S" * 10
    assert src.headers["content-type"] == "video/mp4" and src.headers["content-range"] == "bytes 0-9/700"
    # Nút tải về vẫn là video đầy đủ của bản mới nhất.
    assert client.get(f"/api/v1/jobs/{job_id}/outputs/video").content == bytes(range(256)) * 4

    # Job cũ chưa có bản xem trước: không có mục trong danh sách, GET trả file đầy đủ.
    old = make_job(user, status="completed", title="phim_cu", run_no=1)
    _make_outputs(old)
    items = client.get(f"/api/v1/jobs/{old}/outputs").json()["items"]
    assert not {"preview", "source_preview"} & {i["kind"] for i in items}
    assert client.get(f"/api/v1/jobs/{old}/outputs/preview").content == bytes(range(256)) * 4
    whole = client.get(f"/api/v1/jobs/{old}/outputs/source_preview")
    assert (
        whole.status_code == 200
        and whole.content == b"\x00" * 16
        and "phim_cu.mp4" in whole.headers["content-disposition"]
    )
    # Chưa lồng tiếng: preview chưa có; job của người khác: như mọi kind.
    fresh = make_job(user, status="queued")
    assert client.get(f"/api/v1/jobs/{fresh}/outputs/preview").json()["error"]["code"] == "OUTPUT_NOT_FOUND"
    other = make_job(make_user(), status="completed")
    for kind in ("preview", "source_preview"):
        assert client.get(f"/api/v1/jobs/{other}/outputs/{kind}").json()["error"]["code"] == "JOB_NOT_FOUND"


# ---- Metrics ----
def test_metrics_paths(client: TestClient, user: Account, make_job: Callable[..., str]) -> None:
    job_id = make_job(user, status="completed", run_no=2)
    with session_scope() as session:
        session.add(
            JobMetrics(
                job_id=job_id,
                run_no=1,
                tts_adapter="indextts25_vi",
                data={
                    "system": "indextts25_vi_m2",
                    "segments": 142,
                    "stages": {"extract": 6.0, "mix": 41.8},
                    "duration": {"mean_abs_error": 0.11, "p95_abs_error": 0.34},
                    "utmos": {"mean": 3.71},
                    "speaker_similarity": {"mean": 0.61, "by_speaker": {"spk_0": 0.66}},
                },
            )
        )
    body = client.get(f"/api/v1/jobs/{job_id}/metrics?run_no=1").json()
    assert body["system"] == "indextts25_vi_m2" and body["segments"] == 142
    assert body["stages"]["extract"] == 6.0 and body["stages"]["asr"] is None
    assert body["duration"]["mean_abs_error"] == 0.11 and body["duration"]["max_atempo"] is None
    assert body["utmos"] == {"mean": 3.71} and body["cer_vi"] is None and body["loudness"] is None
    assert body["speaker_similarity"]["by_speaker"] == {"spk_0": 0.66}
    assert body["computed_at"] is not None
    current = client.get(f"/api/v1/jobs/{job_id}/metrics").json()
    assert current["run_no"] == 2 and current["computed_at"] is None and current["duration"] is None
    assert current["tts_adapter"] == "indextts25_vi" and current["system"] == "indextts25_vi_m2"
    assert client.get(f"/api/v1/jobs/{job_id}/metrics?run_no=3").json()["error"]["code"] == "OUTPUT_NOT_FOUND"
    assert client.get(f"/api/v1/jobs/{job_id}/metrics?run_no=0").status_code == 400


# ---- Dashboard ----
def test_dashboard(
    client: TestClient,
    user: Account,
    make_job: Callable[..., str],
    fake_clock: Any,
    login_user: Callable[..., str],
) -> None:
    fake_clock.set(datetime(2026, 10, 10, 5, 0, tzinfo=UTC))  # 12:00 giờ Việt Nam ngày 10/10
    # Cookie phiên ký theo đồng hồ của app: đăng nhập lại sau khi lùi đồng hồ để chữ ký không nằm ở tương lai.
    login_user(client, user)
    base = datetime(2026, 10, 6, 3, 0, tzinfo=UTC)
    jobs = [
        make_job(user, status=status, title=f"Video {n}", created_at=base + timedelta(hours=n))
        for n, status in enumerate(["completed", "failed", "awaiting_speakers", "running", "queued"])
    ]
    with session_scope() as session:
        session.get(Job, jobs[1]).error = {"code": "TTS_FAILED", "message": "x", "details": {}}  # type: ignore[union-attr]
    _hold(jobs[0], user.id, status="charged", amount=6, settled_at=datetime(2026, 10, 9, 18, 30, tzinfo=UTC))
    _hold(jobs[1], user.id, status="charged", amount=2, settled_at=datetime(2026, 10, 1, 1, 0, tzinfo=UTC))
    _hold(jobs[2], user.id, status="held", amount=3)
    _hold(jobs[3], user.id, status="held", amount=2)
    storage.atomic_write_bytes(storage.thumbnail_path(jobs[4]), b"\xff\xd8")
    body = client.get("/api/v1/me/dashboard").json()
    assert body["balance"] == 12
    assert body["held"] == {"credits": 5, "jobs": 2}
    days = body["usage_by_day"]
    assert (
        [d["date"] for d in days][0] == "2026-10-01" and days[-1]["date"] == "2026-10-10" and len(days) == 10
    )
    # 18:30 UTC ngày 9 là 01:30 ngày 10 giờ Việt Nam; 01:00 UTC ngày 1 là ngày 1.
    assert days[-1]["credits"] == 6 and days[0]["credits"] == 2
    assert body["usage_total"] == 8
    assert body["status_counts"]["completed"] == 1 and body["total_jobs"] == 5
    recent = body["recent_jobs"]
    assert [job["id"] for job in recent] == [jobs[4], jobs[3], jobs[2], jobs[1]]
    assert recent[0]["thumbnail_url"] == f"/api/v1/jobs/{jobs[4]}/outputs/thumbnail"
    assert recent[1]["thumbnail_url"] is None
    assert recent[3]["error_code"] == "TTS_FAILED" and recent[0]["error_code"] is None


def test_dashboard_new_account(client: TestClient, user: Account) -> None:
    body = client.get("/api/v1/me/dashboard").json()
    assert body["recent_jobs"] == [] and body["total_jobs"] == 0 and body["usage_total"] == 0
    assert body["held"] == {"credits": 0, "jobs": 0}


def test_dashboard_requires_login(client: TestClient) -> None:
    assert client.get("/api/v1/me/dashboard").status_code == 401


def test_segment_view_flags(user: Account, make_job: Callable[..., str], db: Session) -> None:
    from app.core.job_views import segments_out

    job_id = make_job(user, status="awaiting_review")
    _segments(job_id)
    storage.atomic_write_bytes(storage.tts_audio_path(job_id, 12), b"RIFF")
    job = db.get(Job, job_id)
    assert job is not None
    outs = segments_out(db, job)
    seg12, seg13 = outs[12], outs[13]
    assert seg12.id == "seg_00012" and seg12.speaker == "spk_0" and seg12.addressee == "all"
    assert (
        seg12.tts is not None
        and seg12.tts.audio_url == f"/api/v1/jobs/{job_id}/segments/seg_00012/audio?kind=tts"
    )
    assert seg12.duration == pytest.approx(2.68)
    assert not seg12.flags.overlap and not seg12.flags.too_long
    assert seg13.flags.low_confidence and seg13.tts is None and seg13.vi_max_chars == round(2.55 * 17)
