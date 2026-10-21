# ruff: noqa: F811
"""Orchestrator qua cả vòng đời job: điều phối một job running, dừng duyệt, hoàn tất, lỗi, huỷ, reconcile,
cùng jobfile_sync (xuất, nhập job.json sau từng khâu) và chốt credit."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import jobfile_sync as sync
from app.core import orchestrator, storage
from app.core.enums import StageName
from app.core.heartbeat import cancel_key, write_worker_status
from app.core.timeutil import utcnow
from app.db.models import (
    CreditHold,
    Job,
    JobAddressMatrix,
    JobMetrics,
    JobStage,
    Output,
    Segment,
    Speaker,
    Task,
    User,
)
from app.db.session import session_scope
from tests.conftest import Account
from tests.jobs_support import (  # noqa: F401
    Infra,
    claim_stage,
    job_statuses,
    jobs_infra,
    make_ready_matrix,
    media_files,
    run_stage,
    run_until_pause,
    stage_status,
    stage_writer,
    stream_events,
    upload,
)

pytestmark = pytest.mark.usefixtures("jobs_infra")


@pytest.fixture
def user(make_user: Callable[..., Account], client: TestClient, login_user: Callable[..., str]) -> Account:
    account = make_user("minhanh@example.com", balance=12)
    login_user(client, account)
    return account


@pytest.fixture
def job_id(client: TestClient, user: Account, media_files: dict[str, Path]) -> str:
    response = upload(client, media_files["ok"], options={"source_lang": "auto"}, expected=1)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _job(db: Session, job_id: str) -> Job:
    db.expire_all()
    job = db.get(Job, job_id)
    assert job is not None
    return job


def _approve_matrix(db: Session, job_id: str, user_id: str) -> Any:
    job = _job(db, job_id)
    owner = db.get(User, user_id)
    assert owner is not None
    matrix = db.get(JobAddressMatrix, job_id)
    assert matrix is not None
    result = orchestrator.approve_address_matrix(db, job, actor=owner, version=matrix.version)
    db.commit()
    orchestrator.advance_job(db, job_id)
    db.commit()
    return result


def test_full_pipeline(
    client: TestClient, user: Account, job_id: str, db: Session, jobs_infra: Infra, redis_client: Any
) -> None:
    assert run_until_pause(job_id) == "awaiting_speakers"
    job = _job(db, job_id)
    assert job.progress == pytest.approx(0.45)
    assert job.duration == 3.0 and job.detected_lang == "en" and job.detected_lang_prob == 0.97
    assert job.media_info and job.media_info["audio"]["thumbnail"] == "audio/thumbnail.jpg"
    speakers = db.scalars(select(Speaker).where(Speaker.job_id == job_id).order_by(Speaker.label)).all()
    assert [(sp.label, sp.name, sp.segment_count) for sp in speakers] == [
        ("SPK_0", "Nhân vật 1", 1),
        ("SPK_1", "Nhân vật 2", 1),
    ]
    assert jobs_infra.stages_sent(job_id) == ["extract", "separate", "asr", "diarize"]
    completed = [data for event, data in stream_events(redis_client, job_id) if event == "stage.completed"]
    assert completed[-1]["stage"] == "diarize"
    assert completed[-1]["summary"] == {"speakers": 2, "segments": 2}

    # Chưa có ma trận đã duyệt: không chạy translate. Duyệt ma trận thì job về queued rồi chạy translate.
    make_ready_matrix(job_id)
    result = _approve_matrix(db, job_id, user.id)
    assert result.status == "queued" and result.next_stage == "translate" and result.queue_position == 1
    assert _job(db, job_id).status == "running"
    # Dịch xong thì lồng tiếng sẵn mọi câu rồi mới dừng chờ duyệt (docs/adr/1007).
    assert run_until_pause(job_id) == "awaiting_review"
    job = _job(db, job_id)
    assert job.progress == pytest.approx(0.9)
    assert jobs_infra.stages_sent(job_id)[-2:] == ["translate", "tts"]
    assert client.get(f"/api/v1/jobs/{job_id}").json()["review_approved"] is False
    segs = db.scalars(select(Segment).where(Segment.job_id == job_id).order_by(Segment.idx)).all()
    assert [seg.tts_status for seg in segs] == ["done", "done"]
    assert [seg.vi for seg in segs] == ["Câu tiếng Việt 1", "Câu tiếng Việt 2"]
    assert [seg.address_mismatch for seg in segs] == [False, True]
    assert segs[0].vi_matrix_version == 1
    events_seen = stream_events(redis_client, job_id)
    translate_done = [d for e, d in events_seen if e == "stage.completed" and d["stage"] == "translate"][-1]
    assert translate_done["summary"]["address_mismatch"] == 1

    approve = client.post(f"/api/v1/jobs/{job_id}/approve")
    assert approve.status_code == 202, approve.text
    body = approve.json()
    assert body["next_stage"] == "tts" and body["status"] == "queued"
    assert body["summary"]["segments"] == 2 and body["summary"]["speakers_using_clone"] == 2
    assert _job(db, job_id).status == "running"
    assert client.get(f"/api/v1/jobs/{job_id}").json()["review_approved"] is True
    assert run_until_pause(job_id) == "completed"
    assert jobs_infra.stages_sent(job_id)[-4:] == ["translate", "tts", "tts", "mix"]

    job = _job(db, job_id)
    assert job.progress == 1.0 and job.finished_at is not None and not job.outputs_stale
    hold = db.scalars(select(CreditHold).where(CreditHold.job_id == job_id)).one()
    assert hold.status == "charged" and hold.settled_reason == "completed"
    outputs = db.scalars(select(Output).where(Output.job_id == job_id)).all()
    assert {(o.kind, o.run_no, o.tts_adapter) for o in outputs} == {
        ("video", 1, "indextts25_vi"),
        ("dubbed_audio", 1, "indextts25_vi"),
        ("preview", 1, "indextts25_vi"),
    }
    assert (_job(db, job_id).media_info or {})["audio"]["source_preview"] == "input/source_preview.mp4"
    metrics = db.get(JobMetrics, (job_id, 1))
    assert metrics is not None and metrics.data["system"] == "indextts25_vi_m2"
    assert metrics.data["speed"]["max"] == 1.1 and metrics.data["duration"]["atempo_applied"] == 1
    seg = db.get(Segment, (job_id, 2))
    assert seg is not None and seg.tts_speed == 1.1 and seg.tts_status == "done" and seg.tts_hash == "h2"
    statuses = job_statuses(redis_client, job_id)
    assert statuses == [
        "queued",
        "running",
        "awaiting_speakers",
        "queued",
        "running",
        "awaiting_review",
        "queued",
        "running",
        "completed",
    ]
    detail = client.get(f"/api/v1/jobs/{job_id}").json()
    assert detail["billing"]["status"] == "charged" and detail["credits_spent"] == 1
    assert detail["address_matrix"] == {"status": "ready", "version": 1, "approved_version": 1}
    assert detail["thumbnail_url"] == f"/api/v1/jobs/{job_id}/outputs/thumbnail"
    assert detail["counts"] == {"segments": 2, "speakers": 2}
    assert all(stage["status"] == "done" for stage in detail["stages"])

    metrics_body = client.get(f"/api/v1/jobs/{job_id}/metrics").json()
    assert metrics_body["system"] == "indextts25_vi_m2"
    assert metrics_body["stages"]["mix"] == 1.5
    assert metrics_body["loudness"]["integrated_lufs"] == -16.2
    assert metrics_body["utmos"] is None
    assert client.get(f"/api/v1/jobs/{job_id}/metrics?run_no=2").status_code == 404


def test_single_running_job_and_turn_passing(
    client: TestClient, user: Account, media_files: dict[str, Path], jobs_infra: Infra, db: Session
) -> None:
    first = upload(client, media_files["ok"]).json()["id"]
    second = upload(client, media_files["ok"], filename="hai.mp4").json()["id"]
    assert _job(db, second).status == "queued"
    assert orchestrator.queue_position(db, first) == 1 and orchestrator.queue_position(db, second) == 2
    assert run_until_pause(first) == "awaiting_speakers"
    # Job đầu dừng chờ nhân vật: lượt chuyển cho job thứ hai.
    assert _job(db, second).status == "running"
    assert jobs_infra.stages_sent(second) == ["extract"]
    assert orchestrator.queue_position(db, first) is None
    assert orchestrator.queue_positions(db) == {second: 1}


def test_stage_failure_releases_credit(
    client: TestClient, user: Account, job_id: str, db: Session, redis_client: Any
) -> None:
    run_stage(job_id, StageName.EXTRACT)
    run_stage(
        job_id,
        StageName.SEPARATE,
        ok=False,
        error={"code": "GPU_OUT_OF_MEMORY", "message": "Hết VRAM", "details": {"tried": [0, 1]}},
    )
    job = _job(db, job_id)
    assert job.status == "failed" and job.current_stage is None
    assert job.error == {
        "code": "GPU_OUT_OF_MEMORY",
        "message": "Hết VRAM",
        "details": {"tried": [0, 1], "stage": "separate"},
    }
    row = db.get(JobStage, (job_id, "separate"))
    assert row is not None and row.status == "failed" and row.error["code"] == "GPU_OUT_OF_MEMORY"
    hold = db.scalars(select(CreditHold).where(CreditHold.job_id == job_id)).one()
    assert hold.status == "released" and hold.settled_reason == "failed"
    assert db.get(User, user.id).balance == 12  # type: ignore[union-attr]
    kinds = [event for event, _ in stream_events(redis_client, job_id)]
    assert "stage.failed" in kinds and "credit.updated" in kinds
    # Gọi lại cho khâu không còn running thì bỏ qua.
    orchestrator.on_stage_finished(job_id, StageName.SEPARATE, False, {"code": "TTS_FAILED"})
    assert _job(db, job_id).error["code"] == "GPU_OUT_OF_MEMORY"  # type: ignore[index]

    detail = client.get(f"/api/v1/jobs/{job_id}").json()
    assert detail["billing"]["status"] == "released"
    listing = client.get("/api/v1/jobs").json()
    assert listing["items"][0]["error_code"] == "GPU_OUT_OF_MEMORY"


def test_unknown_error_code_maps_to_stage_failed(job_id: str, db: Session) -> None:
    run_stage(job_id, StageName.EXTRACT, ok=False, error={"code": "EMPTY_AUDIO", "message": "rỗng"})
    job = _job(db, job_id)
    assert job.error["code"] == "STAGE_FAILED"  # type: ignore[index]
    assert job.error["details"]["adapter_code"] == "EMPTY_AUDIO"  # type: ignore[index]


def test_invalid_job_json_fails_stage(job_id: str, db: Session) -> None:
    def broken(stage: StageName, job_dir: Path, doc: dict[str, Any]) -> None:
        doc["segments"] = [{"id": 1, "start": 2.0, "end": 1.0, "text": "x"}]

    run_stage(job_id, StageName.EXTRACT)
    run_stage(job_id, StageName.SEPARATE)
    run_stage(job_id, StageName.ASR, writer=broken)
    job = _job(db, job_id)
    assert job.status == "failed"
    assert job.error["code"] == "STAGE_FAILED"  # type: ignore[index]
    assert job.error["details"]["fields"][0]["field"] == "segments[0].end"  # type: ignore[index]


def test_cancel_running_then_runner_stops(
    client: TestClient, user: Account, job_id: str, db: Session, redis_client: Any
) -> None:
    claim_stage(job_id, StageName.EXTRACT)
    response = client.post(f"/api/v1/jobs/{job_id}/cancel")
    assert response.status_code == 202
    assert response.json() == {"id": job_id, "status": "running", "cancel_requested": True, "billing": None}
    assert redis_client.get(cancel_key(job_id)) == "1"
    assert client.post(f"/api/v1/jobs/{job_id}/cancel").status_code == 202
    # rerun, approve, DELETE trả JOB_BUSY khi job còn running.
    assert client.post(f"/api/v1/jobs/{job_id}/rerun", json={}).json()["error"]["code"] == "JOB_BUSY"
    assert client.delete(f"/api/v1/jobs/{job_id}").json()["error"]["code"] == "JOB_BUSY"
    orchestrator.on_stage_cancelled(job_id, StageName.EXTRACT)
    job = _job(db, job_id)
    assert job.status == "cancelled" and not job.cancel_requested and job.current_stage is None
    row = db.get(JobStage, (job_id, "extract"))
    assert row is not None and row.status == "pending" and row.started_at is None
    hold = db.scalars(select(CreditHold).where(CreditHold.job_id == job_id)).one()
    assert hold.status == "released" and hold.settled_reason == "cancelled"
    assert redis_client.get(cancel_key(job_id)) is None
    kinds = [event for event, _ in stream_events(redis_client, job_id)]
    assert "stage.failed" not in kinds
    assert client.post(f"/api/v1/jobs/{job_id}/cancel").json()["error"]["code"] == "JOB_NOT_CANCELLABLE"


def test_cancel_running_before_worker_claims(
    client: TestClient, user: Account, job_id: str, db: Session, jobs_infra: Infra
) -> None:
    # extract đã được đẩy nhưng worker chưa nhận: huỷ ngay (200) và gỡ task Celery.
    response = client.post(f"/api/v1/jobs/{job_id}/cancel")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "cancelled" and body["billing"]["status"] == "released"
    assert jobs_infra.revoked == ["celery-1"]
    row = db.get(JobStage, (job_id, "extract"))
    assert row is not None and row.status == "pending" and row.attempt == 2


def test_cancel_awaiting_review_and_queued(
    client: TestClient, user: Account, job_id: str, media_files: dict[str, Path], db: Session
) -> None:
    second = upload(client, media_files["ok"], filename="hai.mp4").json()["id"]
    response = client.post(f"/api/v1/jobs/{second}/cancel")
    assert response.status_code == 200
    assert response.json()["billing"] == {
        "kind": "dub",
        "status": "released",
        "credits": 1,
        "run_no": 1,
        "hold_id": response.json()["billing"]["hold_id"],
    }
    assert run_until_pause(job_id) == "awaiting_speakers"
    response = client.post(f"/api/v1/jobs/{job_id}/cancel")
    assert response.status_code == 200
    assert _job(db, job_id).status == "cancelled"
    assert db.get(User, user.id).balance == 12  # type: ignore[union-attr]


def test_cancel_removes_queued_tasks(user: Account, job_id: str, db: Session, jobs_infra: Infra) -> None:
    assert run_until_pause(job_id) == "awaiting_speakers"
    with session_scope() as session:
        session.add(
            Task(
                id="task_aaaaaaaa", job_id=job_id, owner_id=user.id, action="address_suggest", status="queued"
            )
        )
    job = _job(db, job_id)
    owner = db.get(User, user.id)
    assert owner is not None
    body, code = orchestrator.request_cancel(db, job, actor=owner)
    db.commit()
    assert code == 200 and body.status == "cancelled"
    task = db.get(Task, "task_aaaaaaaa")
    db.refresh(task)
    assert task is not None and task.status == "failed" and task.error["details"]["reason"] == "job_cancelled"


def test_rerun_after_failure_continues_from_failed_stage(
    client: TestClient, user: Account, job_id: str, db: Session, jobs_infra: Infra
) -> None:
    run_stage(job_id, StageName.EXTRACT)
    run_stage(job_id, StageName.SEPARATE, ok=False, error={"code": "MODEL_LOAD_FAILED", "message": "x"})
    response = client.post(f"/api/v1/jobs/{job_id}/rerun", json={"expected_credits": 1})
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["from_stage"] == "separate"
    assert body["reset_stages"] == ["separate", "asr", "diarize", "translate", "tts", "mix"]
    assert body["run_no"] == 2 and body["stale_segments"] == 0
    assert (
        body["billing"]["kind"] == "dub"
        and body["billing"]["status"] == "held"
        and body["billing"]["run_no"] == 2
    )
    job = _job(db, job_id)
    assert job.status == "running" and job.current_stage == "separate" and job.error is None
    assert job.run_params == {
        "from_stage": "separate",
        "only_stale": False,
        "keep_manual_edits": True,
        "review_approved": False,
    }
    assert db.get(JobStage, (job_id, "separate")).error is None  # type: ignore[union-attr]
    assert jobs_infra.stages_sent(job_id)[-1] == "separate"
    doc = json.loads(storage.job_json_path(job_id).read_text(encoding="utf-8"))
    assert doc["run_no"] == 1  # chưa xuất lại cho tới khi runner nhận khâu
    claim_stage(job_id, StageName.SEPARATE)
    doc = json.loads(storage.job_json_path(job_id).read_text(encoding="utf-8"))
    assert doc["run"] == {
        "run_no": 2,
        "from_stage": "separate",
        "only_stale": False,
        "keep_manual_edits": True,
    }


def _complete_job(client: TestClient, db: Session, job_id: str, user_id: str) -> None:
    assert run_until_pause(job_id) == "awaiting_speakers"
    make_ready_matrix(job_id)
    _approve_matrix(db, job_id, user_id)
    assert run_until_pause(job_id) == "awaiting_review"
    assert client.post(f"/api/v1/jobs/{job_id}/approve").status_code == 202
    assert run_until_pause(job_id) == "completed"


def test_rerun_from_tts_rerender_free_and_new_voice(
    client: TestClient, user: Account, job_id: str, db: Session, jobs_infra: Infra
) -> None:
    _complete_job(client, db, job_id, user.id)
    # Tạo lại video cùng giọng: miễn phí (rerender).
    response = client.post(f"/api/v1/jobs/{job_id}/rerun", json={"from_stage": "tts", "only_stale": True})
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["billing"] == {
        "kind": "rerender",
        "status": "free",
        "credits": 0,
        "run_no": 2,
        "hold_id": None,
    }
    assert (
        body["stale_segments"] == 0
        and body["reset_stages"] == ["tts", "mix"]
        and body["tts_adapter"] == "indextts25_vi"
    )
    assert run_until_pause(job_id) == "completed"
    assert _job(db, job_id).run_no == 2
    # Giọng khác: new_version, giảm một nửa theo cài đặt mặc định (ceil(1/2) = 1).
    response = client.post(
        f"/api/v1/jobs/{job_id}/rerun",
        json={"from_stage": "tts", "options": {"tts": {"adapter": "f5tts_vi"}}, "expected_credits": 5},
    )
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["tts_adapter"] == "f5tts_vi" and body["stale_segments"] == 2 and body["run_no"] == 3
    assert body["billing"]["kind"] == "new_version" and body["billing"]["status"] == "held"
    assert run_until_pause(job_id) == "completed"
    outputs = db.scalars(select(Output).where(Output.job_id == job_id, Output.kind == "video")).all()
    assert sorted((o.run_no, o.tts_adapter) for o in outputs) == [
        (1, "indextts25_vi"),
        (2, "indextts25_vi"),
        (3, "f5tts_vi"),
    ]
    listing = client.get(f"/api/v1/jobs/{job_id}/outputs").json()
    names = [
        (item["kind"], item["run_no"], item["filename"])
        for item in listing["items"]
        if item["kind"] == "video"
    ]
    assert names == [
        ("video", 3, "phim_mau_01_vi.mp4"),
        ("video", 2, "phim_mau_01_vi_r2.mp4"),
        ("video", 1, "phim_mau_01_vi_r1.mp4"),
    ]


@pytest.mark.parametrize(
    ("payload", "code", "field"),
    [
        ({"from_stage": "translate", "only_stale": True}, 422, "only_stale"),
        ({"from_stage": "mix", "options": {"tts": {"adapter": "f5tts_vi"}}}, 422, "tts.adapter"),
        (
            {"from_stage": "tts", "options": {"translation": {"adapter": "qwen25_hf"}}},
            422,
            "translation.adapter",
        ),
        ({"from_stage": "tts", "options": {"tts": {"adapter": "indextts2_vi"}}}, 422, "tts.adapter"),
        ({"from_stage": "tts", "options": {"tts": {"duration_mode": 3}}}, 422, "tts.duration_mode"),
        ({"from_stage": "tts", "options": {"source_lang": "ja"}}, 422, "source_lang"),
        ({"from_stage": "khong_co"}, 400, None),
        ({"from_stage": "tts", "expected_credits": -1}, 400, None),
    ],
)
def test_rerun_validation(
    client: TestClient,
    user: Account,
    job_id: str,
    db: Session,
    payload: dict[str, Any],
    code: int,
    field: str | None,
) -> None:
    _complete_job(client, db, job_id, user.id)
    response = client.post(f"/api/v1/jobs/{job_id}/rerun", json=payload)
    assert response.status_code == code, response.text
    if field is not None:
        assert response.json()["error"]["code"] == "INVALID_OPTIONS"
        assert response.json()["error"]["details"]["field"] == field


def test_rerun_states_and_conflicts(client: TestClient, user: Account, job_id: str, db: Session) -> None:
    assert client.post(f"/api/v1/jobs/{job_id}/rerun", json={}).json()["error"]["code"] == "JOB_BUSY"
    assert run_until_pause(job_id) == "awaiting_speakers"
    response = client.post(f"/api/v1/jobs/{job_id}/rerun", json={"from_stage": "tts"})
    assert response.json()["error"]["details"]["field"] == "from_stage"
    # Không còn khâu failed hay pending trước điểm dừng: from_stage null quy về translate (pending đầu tiên)
    # nhưng ma trận chưa duyệt.
    response = client.post(f"/api/v1/jobs/{job_id}/rerun", json={})
    assert response.status_code == 422
    response = client.post(f"/api/v1/jobs/{job_id}/rerun", json={"from_stage": "diarize"})
    assert response.status_code == 202, response.text
    assert response.json()["billing"]["status"] == "held"  # dùng lại khoản giữ đang mở
    assert len(db.scalars(select(CreditHold).where(CreditHold.job_id == job_id)).all()) == 1
    assert run_until_pause(job_id) == "awaiting_speakers"


def test_rerun_translate_requires_approved_matrix(
    client: TestClient, user: Account, job_id: str, db: Session
) -> None:
    _complete_job(client, db, job_id, user.id)
    with session_scope() as session:
        matrix = session.get(JobAddressMatrix, job_id)
        assert matrix is not None
        matrix.version = 2
    response = client.post(f"/api/v1/jobs/{job_id}/rerun", json={"from_stage": "translate"})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "ADDRESS_MATRIX_NOT_APPROVED"


def test_rerun_translate_keeps_manual_edits(
    client: TestClient, user: Account, job_id: str, db: Session
) -> None:
    _complete_job(client, db, job_id, user.id)
    with session_scope() as session:
        seg = session.get(Segment, (job_id, 1))
        assert seg is not None
        seg.vi = "Bản sửa tay"
        seg.vi_edited = True
    response = client.post(f"/api/v1/jobs/{job_id}/rerun", json={"from_stage": "translate"})
    assert response.status_code == 202, response.text
    db.expire_all()
    assert db.get(Segment, (job_id, 1)).vi == "Bản sửa tay"  # type: ignore[union-attr]
    assert db.get(Segment, (job_id, 2)).vi is None  # type: ignore[union-attr]
    assert run_until_pause(job_id) == "awaiting_review"
    db.expire_all()
    assert db.get(Segment, (job_id, 1)).vi == "Bản sửa tay"  # type: ignore[union-attr]
    assert db.get(Segment, (job_id, 2)).vi == "Câu tiếng Việt 2"  # type: ignore[union-attr]


def test_rerun_rejected_with_pending_task_and_archived(
    client: TestClient, user: Account, job_id: str, db: Session
) -> None:
    run_stage(job_id, StageName.EXTRACT, ok=False, error={"code": "FFMPEG_FAILED", "message": "x"})
    with session_scope() as session:
        session.add(
            Task(
                id="task_bbbbbbbb",
                job_id=job_id,
                owner_id=user.id,
                action="synthesize",
                status="running",
                segment_idx=1,
            )
        )
    response = client.post(f"/api/v1/jobs/{job_id}/rerun", json={})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "TASK_ALREADY_PENDING"
    assert response.json()["error"]["details"]["task_ids"] == ["task_bbbbbbbb"]
    with session_scope() as session:
        session.get(Task, "task_bbbbbbbb").status = "done"  # type: ignore[union-attr]
        session.get(Job, job_id).archived = True  # type: ignore[union-attr]
    assert client.post(f"/api/v1/jobs/{job_id}/rerun", json={}).json()["error"]["code"] == "JOB_ARCHIVED"


def test_rerun_price_changed_and_insufficient(
    client: TestClient, user: Account, job_id: str, db: Session
) -> None:
    run_stage(job_id, StageName.EXTRACT, ok=False, error={"code": "FFMPEG_FAILED", "message": "x"})
    response = client.post(f"/api/v1/jobs/{job_id}/rerun", json={"expected_credits": 0})
    assert response.status_code == 409
    assert response.json()["error"]["details"] == {"expected": 0, "actual": 1}
    with session_scope() as session:
        owner = session.get(User, user.id)
        assert owner is not None
        owner.balance = 0
    response = client.post(f"/api/v1/jobs/{job_id}/rerun", json={})
    assert response.status_code == 402
    assert response.json()["error"]["details"]["shortfall"] == 1
    assert _job(db, job_id).status == "failed"


def test_approve_validation(client: TestClient, user: Account, job_id: str, db: Session) -> None:
    assert client.post(f"/api/v1/jobs/{job_id}/approve").json()["error"]["code"] == "JOB_BUSY"
    assert run_until_pause(job_id) == "awaiting_speakers"
    response = client.post(f"/api/v1/jobs/{job_id}/approve")
    assert response.status_code == 422 and response.json()["error"]["details"]["field"] == "status"
    make_ready_matrix(job_id)
    _approve_matrix(db, job_id, user.id)
    assert run_until_pause(job_id) == "awaiting_review"
    with session_scope() as session:
        # ngân sách âm tiết khâu translate ghi vào job.json được nhập vào cột (ADR 0993) và xuất lại
        imported = session.get(Segment, (job_id, 1))
        assert imported is not None
        assert (imported.vi_max_syllables, imported.vi_min_syllables) == (4, 3)
        job_row = session.get(Job, job_id)
        assert job_row is not None
        doc = sync.build_job_document(session, job_row, for_export=False)
        assert (doc["segments"][0]["vi_max_syllables"], doc["segments"][0]["vi_min_syllables"]) == (4, 3)
    with session_scope() as session:
        seg = session.get(Segment, (job_id, 2))
        assert seg is not None
        seg.vi = None
        seg1 = session.get(Segment, (job_id, 1))
        assert seg1 is not None
        seg1.vi = "Một câu tiếng Việt rất dài vượt ngân sách"
        sp = session.get(Speaker, (job_id, "SPK_1"))
        assert sp is not None
        sp.voice_mode = "voice"
        sp.voice_id = None
    storage.ref_audio_path(job_id, "SPK_0").unlink()
    response = client.post(f"/api/v1/jobs/{job_id}/approve", json={})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "REVIEW_INCOMPLETE"
    assert response.json()["error"]["details"] == {
        "segments_missing_vi": ["seg_00002"],
        "segments_bad_time": [],
        "speakers_without_voice": ["spk_0", "spk_1"],
    }
    with session_scope() as session:
        session.get(Segment, (job_id, 2)).vi = "Xong"  # type: ignore[union-attr]
        sp = session.get(Speaker, (job_id, "SPK_1"))
        assert sp is not None
        sp.voice_mode = "clone"
        session.get(Job, job_id).options = {  # type: ignore[union-attr]
            **session.get(Job, job_id).options,  # type: ignore[union-attr]
            "tts": {"adapter": "mms_tts_vie", "duration_mode": 1, "default_voice": "clone"},
        }
    # Adapter không clone thì bỏ qua kiểm giọng; câu dài chỉ là cảnh báo.
    response = client.post(f"/api/v1/jobs/{job_id}/approve", json={"note": "Đã sửa 1 câu"})
    assert response.status_code == 202, response.text
    warnings = response.json()["warnings"]
    assert warnings == [
        {
            "code": "VI_TOO_LONG",
            "segment_id": "seg_00001",
            "message": "Bản dịch 9 âm tiết, vượt tối đa 4 âm tiết",
        }
    ]


def test_approve_unavailable_adapter(client: TestClient, user: Account, job_id: str, db: Session) -> None:
    assert run_until_pause(job_id) == "awaiting_speakers"
    make_ready_matrix(job_id)
    _approve_matrix(db, job_id, user.id)
    assert run_until_pause(job_id) == "awaiting_review"
    with session_scope() as session:
        job = session.get(Job, job_id)
        assert job is not None
        job.options = {
            **job.options,
            "tts": {"adapter": "indextts2_vi", "duration_mode": 2, "default_voice": "clone"},
        }
    response = client.post(f"/api/v1/jobs/{job_id}/approve")
    assert response.status_code == 422 and response.json()["error"]["details"]["field"] == "tts.adapter"


def test_address_matrix_approve_paths(
    client: TestClient, user: Account, job_id: str, db: Session, jobs_infra: Infra
) -> None:
    owner = db.get(User, user.id)
    assert owner is not None
    assert run_until_pause(job_id) == "awaiting_speakers"
    from app.errors import ApiError

    with pytest.raises(ApiError) as excinfo:
        orchestrator.approve_address_matrix(db, _job(db, job_id), actor=owner, version=1)
    assert excinfo.value.code == "ADDRESS_MATRIX_NOT_FOUND"
    db.rollback()
    make_ready_matrix(job_id)
    with pytest.raises(ApiError) as excinfo:
        orchestrator.approve_address_matrix(db, _job(db, job_id), actor=owner, version=5)
    assert excinfo.value.code == "VERSION_CONFLICT"
    assert excinfo.value.details["current"]["cells"][0]["from"] == "spk_0"
    db.rollback()
    _approve_matrix(db, job_id, user.id)
    assert run_until_pause(job_id) == "awaiting_review"
    # Sửa ô sau khi dịch: câu stale chưa sửa tay vào một task retranslate, câu sửa tay chỉ gắn cờ.
    with session_scope() as session:
        matrix = session.get(JobAddressMatrix, job_id)
        assert matrix is not None
        matrix.version = 2
        for idx, edited in ((1, False), (2, True)):
            seg = session.get(Segment, (job_id, idx))
            assert seg is not None
            seg.vi_stale = True
            seg.vi_edited = edited
    write_worker_status("gpu", {"worker_id": "gpu@test"})
    result = orchestrator.approve_address_matrix(db, _job(db, job_id), actor=owner, version=2)
    db.commit()
    assert result.status == "awaiting_review" and result.kept_manual_edits == 1
    assert len(result.tasks) == 1 and result.tasks[0].segments == 1
    db.expire_all()
    task = db.get(Task, result.tasks[0].task_id)
    assert task is not None and task.segment_idx == 1 and task.action == "retranslate"
    kept = db.get(Segment, (job_id, 2))
    assert kept is not None and kept.address_mismatch and not kept.vi_stale
    assert db.get(JobAddressMatrix, job_id).approved_version == 2  # type: ignore[union-attr]
    assert jobs_infra.single == [(job_id, [task.id])]


def test_on_task_finished_retranslate(
    client: TestClient, user: Account, job_id: str, db: Session, redis_client: Any
) -> None:
    _complete_job(client, db, job_id, user.id)
    with session_scope() as session:
        session.add(
            Task(
                id="task_cccccccc",
                job_id=job_id,
                owner_id=user.id,
                action="retranslate",
                status="running",
                segment_idx=1,
                params={"hint": None},
            )
        )
    # Runner đã ghi kết quả vào job.json.
    sync_path = storage.job_json_path(job_id)
    with session_scope() as session:
        sync.export_job_json(session, job_id, None, force=True)
    doc = json.loads(sync_path.read_text(encoding="utf-8"))
    doc["segments"][0]["vi"] = "Bản dịch lại"
    doc["segments"][0]["translation"] = {"stale": False, "matrix_version": 1}
    sync_path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    orchestrator.on_task_finished("task_cccccccc", True, {"vi": "Bản dịch lại"}, None)
    db.expire_all()
    seg = db.get(Segment, (job_id, 1))
    assert seg is not None and seg.vi == "Bản dịch lại" and seg.tts_stale and not seg.vi_edited
    assert _job(db, job_id).outputs_stale
    task = db.get(Task, "task_cccccccc")
    assert task is not None and task.status == "done" and task.result == {"vi": "Bản dịch lại"}
    evs = stream_events(redis_client, job_id)
    updated = [data for event, data in evs if event == "segment.updated"]
    assert updated[-1]["segment_id"] == "seg_00001" and updated[-1]["segment"]["vi"] == "Bản dịch lại"
    assert updated[-1]["segment"]["tts"]["stale"] is True
    assert [data["status"] for event, data in evs if event == "task.updated"][-1] == "done"
    # Lần gọi lại bị bỏ qua.
    orchestrator.on_task_finished("task_cccccccc", False, None, {"code": "TTS_FAILED"})
    assert db.get(Task, "task_cccccccc").status == "done"  # type: ignore[union-attr]


def test_on_task_finished_failure(user: Account, job_id: str, db: Session, redis_client: Any) -> None:
    with session_scope() as session:
        session.add(
            Task(
                id="task_dddddddd",
                job_id=job_id,
                owner_id=user.id,
                action="synthesize",
                status="running",
                segment_idx=1,
            )
        )
    orchestrator.on_task_finished("task_dddddddd", False, None, {"code": "TTS_FAILED", "message": "lỗi"})
    db.expire_all()
    task = db.get(Task, "task_dddddddd")
    assert task is not None and task.status == "failed" and task.error["code"] == "TTS_FAILED"
    assert [d["status"] for e, d in stream_events(redis_client, job_id) if e == "task.updated"] == ["failed"]


def test_address_suggest_import(user: Account, job_id: str, db: Session, redis_client: Any) -> None:
    assert run_until_pause(job_id) == "awaiting_speakers"
    with session_scope() as session:
        session.add(
            JobAddressMatrix(
                job_id=job_id,
                status="suggesting",
                version=1,
                self_terms={},
                cells=[],
                suggest_task_id="task_eeeeeeee",
            )
        )
        session.add(
            Task(
                id="task_eeeeeeee",
                job_id=job_id,
                owner_id=user.id,
                action="address_suggest",
                status="running",
            )
        )
    with session_scope() as session:
        sync.export_job_json(session, job_id, None, force=True)
    path = storage.job_json_path(job_id)
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["segments"][0]["addressee"] = "SPK_1"
    doc["speakers"]["SPK_0"]["relation"] = {"age_group": "older", "gender": "male", "role": None}
    doc["address_matrix"] = {
        "version": 1,
        "status": "ready",
        "self_terms": {"SPK_0": "tôi", "SPK_1": "em"},
        "suggested_self_terms": {"SPK_0": "tôi", "SPK_1": "em"},
        "cells": [
            {
                "from": "SPK_0",
                "to": "SPK_1",
                "term": "em",
                "suggested_term": "em",
                "edited": False,
                "line_count": 1,
            }
        ],
        "approved_version": None,
    }
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    orchestrator.on_task_finished("task_eeeeeeee", True, {"version": 1}, None)
    db.expire_all()
    matrix = db.get(JobAddressMatrix, job_id)
    assert matrix is not None and matrix.status == "ready" and matrix.self_terms["SPK_1"] == "em"
    assert db.get(Segment, (job_id, 1)).addressee == "SPK_1"  # type: ignore[union-attr]
    assert db.get(Speaker, (job_id, "SPK_0")).relation["age_group"] == "older"  # type: ignore[union-attr,index]
    updated = [d for e, d in stream_events(redis_client, job_id) if e == "address_matrix.updated"]
    assert updated[-1]["reason"] == "suggested"
    assert updated[-1]["matrix"]["cells"][0] == {
        "from": "spk_0",
        "to": "spk_1",
        "term": "em",
        "suggested_term": "em",
        "edited": False,
        "line_count": 1,
    }


def test_reconcile_requeues_then_fails(job_id: str, db: Session, jobs_infra: Infra) -> None:
    claim_stage(job_id, StageName.EXTRACT)
    with session_scope() as session:
        row = session.get(JobStage, (job_id, "extract"))
        assert row is not None
        row.heartbeat_at = utcnow() - timedelta(minutes=5)
    handled = orchestrator.reconcile(db, worker_kind="cpu")
    db.commit()
    assert handled == [job_id]
    row = db.get(JobStage, (job_id, "extract"))
    db.refresh(row)
    assert row is not None and row.status == "pending" and row.attempt == 2
    assert jobs_infra.sent[-1] == (job_id, "extract", 2)
    # GPU worker không đụng khâu cpu.
    assert orchestrator.reconcile(db, worker_kind="gpu") == []
    db.commit()
    claim_stage(job_id, StageName.EXTRACT)
    with session_scope() as session:
        row = session.get(JobStage, (job_id, "extract"))
        assert row is not None
        row.heartbeat_at = utcnow() - timedelta(minutes=5)
    orchestrator.reconcile(db, worker_kind="cpu")
    db.commit()
    job = _job(db, job_id)
    assert job.status == "failed" and job.error["code"] == "WORKER_LOST"  # type: ignore[index]


def test_translate_not_approved_returns_to_awaiting_speakers(user: Account, job_id: str, db: Session) -> None:
    assert run_until_pause(job_id) == "awaiting_speakers"
    make_ready_matrix(job_id)
    _approve_matrix(db, job_id, user.id)
    claim_stage(job_id, StageName.TRANSLATE)
    orchestrator.on_stage_finished(
        job_id,
        StageName.TRANSLATE,
        False,
        {
            "code": "STAGE_FAILED",
            "message": "chưa duyệt",
            "details": {"adapter_code": "ADDRESS_MATRIX_NOT_APPROVED"},
        },
    )
    job = _job(db, job_id)
    assert job.status == "awaiting_speakers"
    assert db.get(JobStage, (job_id, "translate")).status == "pending"  # type: ignore[union-attr]


def test_batch_mode_keeps_gpu_stage_waiting(
    user: Account, job_id: str, db: Session, jobs_infra: Infra, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.settings import get_settings

    monkeypatch.setenv("GPU_MODE", "batch")
    get_settings.cache_clear()
    run_stage(job_id, StageName.EXTRACT)
    job = _job(db, job_id)
    assert job.current_stage == "separate"
    assert jobs_infra.stages_sent(job_id) == ["extract"]
    row = db.get(JobStage, (job_id, "separate"))
    assert row is not None and row.message == orchestrator.BATCH_WAIT_MESSAGE


def test_export_job_json_only_when_stale(job_id: str, db: Session) -> None:
    path = storage.job_json_path(job_id)
    path.write_text(json.dumps({"video": "input/source.mp4", "segments": [], "la": 1}), encoding="utf-8")
    sync.export_job_json(db, job_id, None)
    assert json.loads(path.read_text(encoding="utf-8"))["la"] == 1
    job = _job(db, job_id)
    job.data_version += 1
    sync.export_job_json(db, job_id, StageName.TTS)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["la"] == 1 and data["job_id"] == job_id and data["status"] == "running"
    assert job.json_version == job.data_version
    # task_params trỏ tới câu không có: file xuất ra sẽ sai schema nên không ghi.
    with pytest.raises(sync.JobImportError):
        sync.export_job_json(
            db, job_id, None, task_params={"seg_00001": {"task_id": "task_aaaaaaaa", "hint": None}}
        )
    db.rollback()


# ---- diarize tách câu, outputs của lượt cũ ----
def _split_second_segment(stage: StageName, job_dir: Path, doc: dict[str, Any]) -> None:
    """Như dubcore diarize với câu chứa lời hai người: câu 2 giữ id nhưng chỉ còn phần đầu (phần asr, bỏ bản
    dịch và giọng cũ), phần sau thành câu mới id 3."""
    stage_writer(stage, job_dir, doc)
    assert stage == StageName.DIARIZE
    head = {
        "id": 2,
        "start": 1.4,
        "end": 1.9,
        "text": "How",
        "words": [{"w": "How", "start": 1.4, "end": 1.7}],
        "asr_confidence": 0.5,
        "speaker": "SPK_1",
        "addressee": None,
    }
    tail = {
        "id": 3,
        "start": 2.0,
        "end": 2.6,
        "text": "are you?",
        "words": [{"w": "are", "start": 2.0, "end": 2.2}, {"w": "you?", "start": 2.2, "end": 2.6}],
        "asr_confidence": 0.5,
        "speaker": "SPK_0",
        "addressee": None,
    }
    doc["segments"] = [seg for seg in doc["segments"] if seg["id"] != 2] + [head, tail]
    doc["segments"].sort(key=lambda seg: (seg["start"], seg["id"]))


def test_diarize_split_adds_segment_and_drops_old_translation(
    client: TestClient, user: Account, job_id: str, db: Session, redis_client: Any
) -> None:
    for stage in (StageName.EXTRACT, StageName.SEPARATE, StageName.ASR):
        run_stage(job_id, stage)
    run_stage(job_id, StageName.DIARIZE, writer=_split_second_segment)
    job = _job(db, job_id)
    assert job.status == "awaiting_speakers"
    segs = db.scalars(select(Segment).where(Segment.job_id == job_id).order_by(Segment.idx)).all()
    assert [(seg.idx, seg.start_sec, seg.end_sec, seg.text, seg.speaker_label) for seg in segs] == [
        (1, 0.2, 1.2, "Hello there.", "SPK_0"),
        (2, 1.4, 1.9, "How", "SPK_1"),
        (3, 2.0, 2.6, "are you?", "SPK_0"),
    ]
    assert segs[2].words[1] == {"w": "you?", "start": 2.2, "end": 2.6} and segs[2].version == 1
    sp0 = db.get(Speaker, (job_id, "SPK_0"))
    assert sp0 is not None and sp0.segment_count == 2
    summary = [d for e, d in stream_events(redis_client, job_id) if e == "stage.completed"][-1]["summary"]
    assert summary == {"speakers": 2, "segments": 3}
    assert client.get(f"/api/v1/jobs/{job_id}").json()["counts"] == {"segments": 3, "speakers": 2}

    # Rerun từ diarize khi câu 2 đã có bản sửa tay và giọng: câu bị tách lại bỏ bản dịch, giọng cũ.
    with session_scope() as session:
        seg2 = session.get(Segment, (job_id, 2))
        assert seg2 is not None
        seg2.vi = "Bản sửa tay"
        seg2.vi_edited = True
        seg2.tts_audio = "tts/2.wav"
        seg2.tts_status = "done"
        seg2.tts_duration = 0.4
        seg2.start_sec, seg2.end_sec, seg2.text = 1.4, 2.6, "How are you?"
        session.execute(
            Segment.__table__.delete().where(Segment.job_id == job_id, Segment.idx == 3)  # type: ignore[attr-defined]
        )
    response = client.post(f"/api/v1/jobs/{job_id}/rerun", json={"from_stage": "diarize"})
    assert response.status_code == 202, response.text
    run_stage(job_id, StageName.DIARIZE, writer=_split_second_segment)
    db.expire_all()
    seg2 = db.get(Segment, (job_id, 2))
    assert seg2 is not None and seg2.end_sec == 1.9 and seg2.text == "How"
    assert seg2.vi is None and not seg2.vi_edited and seg2.tts_audio is None and seg2.tts_status is None
    seg3 = db.get(Segment, (job_id, 3))
    assert seg3 is not None and seg3.speaker_label == "SPK_0"


def test_mix_outputs_of_previous_run_fail_stage(
    client: TestClient, user: Account, job_id: str, db: Session
) -> None:
    def stale_outputs(stage: StageName, job_dir: Path, doc: dict[str, Any]) -> None:
        stage_writer(stage, job_dir, doc)
        if stage == StageName.MIX:
            doc["outputs"]["run_no"] = doc["run"]["run_no"] + 1

    assert run_until_pause(job_id) == "awaiting_speakers"
    make_ready_matrix(job_id)
    _approve_matrix(db, job_id, user.id)
    assert run_until_pause(job_id) == "awaiting_review"
    assert client.post(f"/api/v1/jobs/{job_id}/approve").status_code == 202
    run_stage(job_id, StageName.TTS)
    run_stage(job_id, StageName.MIX, writer=stale_outputs)
    job = _job(db, job_id)
    assert job.status == "failed" and job.error["code"] == "STAGE_FAILED"  # type: ignore[index]
    assert job.error["details"]["fields"][0]["field"] == "outputs.run_no"  # type: ignore[index]
    assert db.scalars(select(Output).where(Output.job_id == job_id)).all() == []


# ---- address_suggest lỗi ----
def _suggesting_matrix(job_id: str, user_id: str, task_id: str, *, with_cells: bool) -> None:
    if with_cells:
        make_ready_matrix(job_id, approved=True)
    with session_scope() as session:
        matrix = session.get(JobAddressMatrix, job_id)
        if matrix is None:
            matrix = JobAddressMatrix(job_id=job_id, status="suggesting", version=1, self_terms={}, cells=[])
            session.add(matrix)
        matrix.status = "suggesting"
        matrix.suggest_task_id = task_id
        session.add(
            Task(id=task_id, job_id=job_id, owner_id=user_id, action="address_suggest", status="running")
        )


def test_failed_resuggest_restores_previous_matrix(
    user: Account, job_id: str, db: Session, redis_client: Any
) -> None:
    assert run_until_pause(job_id) == "awaiting_speakers"
    _suggesting_matrix(job_id, user.id, "task_ffffaaaa", with_cells=True)
    orchestrator.on_task_finished("task_ffffaaaa", False, None, {"code": "STAGE_TIMEOUT", "message": "x"})
    db.expire_all()
    matrix = db.get(JobAddressMatrix, job_id)
    assert matrix is not None and matrix.status == "ready" and len(matrix.cells) == 4
    events = [
        (e, d)
        for e, d in stream_events(redis_client, job_id)
        if e in ("address_matrix.updated", "task.updated")
    ]
    # task.updated failed đi trước để hộp xử lý báo lỗi, rồi ma trận cũ trở lại ready.
    assert [e for e, _ in events] == ["task.updated", "address_matrix.updated"]
    assert events[0][1]["status"] == "failed"
    assert events[1][1]["status"] == "ready" and events[1][1]["matrix"]["cells"]


def test_failed_first_suggest_keeps_suggesting(user: Account, job_id: str, db: Session) -> None:
    assert run_until_pause(job_id) == "awaiting_speakers"
    _suggesting_matrix(job_id, user.id, "task_ffffbbbb", with_cells=False)
    orchestrator.on_task_finished("task_ffffbbbb", False, None, {"code": "STAGE_TIMEOUT", "message": "x"})
    db.expire_all()
    matrix = db.get(JobAddressMatrix, job_id)
    assert matrix is not None and matrix.status == "suggesting"
    task = db.get(Task, "task_ffffbbbb")
    assert task is not None and task.status == "failed" and task.error["code"] == "STAGE_TIMEOUT"


def test_reconcile_lost_suggest_restores_matrix(user: Account, job_id: str, db: Session) -> None:
    assert run_until_pause(job_id) == "awaiting_speakers"
    _suggesting_matrix(job_id, user.id, "task_ffffcccc", with_cells=True)
    orchestrator.reconcile(db, worker_kind="gpu")
    db.commit()
    db.expire_all()
    assert db.get(Task, "task_ffffcccc").error["code"] == "WORKER_LOST"  # type: ignore[union-attr,index]
    assert db.get(JobAddressMatrix, job_id).status == "ready"  # type: ignore[union-attr]


# ---- Job import giữ nhân vật trong file ----
def _import_doc(*, matrix: bool) -> dict[str, Any]:
    segments = [
        {"id": 1, "start": 0.2, "end": 1.2, "speaker": "SPK_0", "addressee": "SPK_1", "text": "Hello."},
        {"id": 2, "start": 1.4, "end": 2.6, "speaker": "SPK_1", "addressee": "SPK_0", "text": "Bye."},
    ]
    for seg, vi in zip(segments, ("Chào chị.", "Tạm biệt anh."), strict=True):
        seg["vi"] = vi
    doc: dict[str, Any] = {
        "schema_version": "1.0",
        "video": "input/source.mp4",
        "source_lang": "en",
        "options": {"source_lang": "en"},
        "speakers": {
            "SPK_0": {
                "name": "Lão Trương",
                "relation": None,
                "ref_audio": "refs/SPK_0.wav",
                "voice_mode": "clone",
                "voice_id": None,
            },
            "SPK_1": {
                "name": "Cô Lan",
                "relation": None,
                "ref_audio": "refs/SPK_1.wav",
                "voice_mode": "clone",
                "voice_id": None,
            },
        },
        "segments": segments,
    }
    if matrix:
        doc["address_matrix"] = {
            "version": 2,
            "approved_version": 2,
            "self_terms": {"SPK_0": "tôi", "SPK_1": "em"},
            "cells": [
                {
                    "from": "SPK_0",
                    "to": "SPK_1",
                    "term": "chị",
                    "suggested_term": "chị",
                    "edited": False,
                    "line_count": 1,
                },
                {
                    "from": "SPK_1",
                    "to": "SPK_0",
                    "term": "anh",
                    "suggested_term": "anh",
                    "edited": True,
                    "line_count": 1,
                },
            ],
        }
    return doc


def _json_bytes(doc: dict[str, Any]) -> bytes:
    return json.dumps(doc, ensure_ascii=False).encode()


def _import(client: TestClient, media: Path, api_key_headers: dict[str, str], doc: dict[str, Any]) -> str:
    response = upload(
        client,
        media,
        url="/api/v1/jobs/import",
        headers=api_key_headers,
        extra_files={"job_json": ("p.json", _json_bytes(doc), "application/json")},
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _keep_speakers_diarize(stage: StageName, job_dir: Path, doc: dict[str, Any]) -> None:
    """diarize theo run.keep_speakers: giữ nhân vật và người nói của từng câu, chỉ cắt lại refs."""
    assert stage == StageName.DIARIZE and doc["run"]["keep_speakers"] is True
    for label in doc["speakers"]:
        (job_dir / "refs").mkdir(parents=True, exist_ok=True)
        (job_dir / "refs" / f"{label}.wav").write_bytes(b"RIFF0000WAVE")


def test_import_keeps_speakers_and_matrix(
    client: TestClient, media_files: dict[str, Path], api_key_headers: dict[str, str], db: Session
) -> None:
    job_id = _import(client, media_files["ok"], api_key_headers, _import_doc(matrix=True))
    assert _job(db, job_id).run_params["keep_speakers"] is True  # type: ignore[index]
    run_stage(job_id, StageName.EXTRACT)
    run_stage(job_id, StageName.SEPARATE)
    run_stage(job_id, StageName.DIARIZE, writer=_keep_speakers_diarize)
    # Đã có bản dịch: lồng tiếng sẵn rồi mới chờ duyệt (docs/adr/1007).
    job = _job(db, job_id)
    assert job.status == "running" and job.current_stage == "tts"
    assert run_until_pause(job_id) == "awaiting_review"
    names = {sp.label: sp.name for sp in db.scalars(select(Speaker).where(Speaker.job_id == job_id))}
    assert names == {"SPK_0": "Lão Trương", "SPK_1": "Cô Lan"}
    matrix = db.get(JobAddressMatrix, job_id)
    assert matrix is not None and matrix.approved_version == 2 and matrix.cells[1]["edited"] is True
    assert db.get(Segment, (job_id, 1)).addressee == "SPK_1"  # type: ignore[union-attr]


def test_import_relabelled_speakers_drop_matrix(
    client: TestClient, media_files: dict[str, Path], api_key_headers: dict[str, str], db: Session
) -> None:
    job_id = _import(client, media_files["ok"], api_key_headers, _import_doc(matrix=True))
    run_stage(job_id, StageName.EXTRACT)
    run_stage(job_id, StageName.SEPARATE)

    # stage_writer gán lại người nói (SPK_0, SPK_1 theo thứ tự câu) giống bản file: đổi chỗ để nhãn lệch.
    def swapped(stage: StageName, job_dir: Path, doc: dict[str, Any]) -> None:
        stage_writer(stage, job_dir, doc)
        for seg, label in zip(doc["segments"], ("SPK_1", "SPK_0"), strict=True):
            seg["speaker"] = label

    run_stage(job_id, StageName.DIARIZE, writer=swapped)
    assert run_until_pause(job_id) == "awaiting_review"
    assert db.get(JobAddressMatrix, job_id) is None


def test_import_without_speakers_has_no_keep_flag(
    client: TestClient, media_files: dict[str, Path], api_key_headers: dict[str, str], db: Session
) -> None:
    doc = _import_doc(matrix=False)
    doc["segments"][1]["speaker"] = None
    job_id = _import(client, media_files["ok"], api_key_headers, doc)
    assert "keep_speakers" not in (_job(db, job_id).run_params or {})
    claim_stage(job_id, StageName.EXTRACT)
    exported = json.loads(storage.job_json_path(job_id).read_text(encoding="utf-8"))
    assert "keep_speakers" not in exported["run"]


def test_reconcile_requeues_waiting_stage(
    job_id: str, db: Session, jobs_infra: Infra, monkeypatch: pytest.MonkeyPatch
) -> None:
    # extract đã được đẩy nhưng task Celery bị mất: worker cpu khởi động thì đẩy lại với attempt mới.
    assert jobs_infra.sent == [(job_id, "extract", 1)]
    assert orchestrator.reconcile(db, worker_kind="gpu") == []
    db.commit()
    assert orchestrator.reconcile(db, worker_kind="cpu") == [job_id]
    db.commit()
    assert jobs_infra.sent[-1] == (job_id, "extract", 2)
    row = db.get(JobStage, (job_id, "extract"))
    db.refresh(row)
    assert row is not None and row.status == "pending" and row.attempt == 2
    assert row.celery_task_id == "celery-2"
    run_stage(job_id, StageName.EXTRACT)
    # GPU_MODE=batch: khâu GPU chờ chạy theo lô, không đẩy lại.
    from app.settings import get_settings

    monkeypatch.setenv("GPU_MODE", "batch")
    get_settings.cache_clear()
    sent = len(jobs_infra.sent)
    assert orchestrator.reconcile(db, worker_kind="gpu") == []
    db.commit()
    assert len(jobs_infra.sent) == sent


def test_reconcile_cancels_waiting_stage_with_cancel_flag(job_id: str, db: Session) -> None:
    with session_scope() as session:
        session.get(Job, job_id).cancel_requested = True  # type: ignore[union-attr]
    assert orchestrator.reconcile(db, worker_kind="cpu") == [job_id]
    db.commit()
    job = _job(db, job_id)
    assert job.status == "cancelled" and not job.cancel_requested
    hold = db.scalars(select(CreditHold).where(CreditHold.job_id == job_id)).one()
    assert hold.status == "released" and hold.settled_reason == "cancelled"


def test_dub_before_review_waits_when_a_speaker_has_no_voice(
    client: TestClient, user: Account, job_id: str, db: Session, jobs_infra: Infra
) -> None:
    """Nhân vật chưa có giọng mẫu: không lồng tiếng sẵn được nên dịch xong thì dừng chờ duyệt ngay như trước
    (docs/adr/1007); có giọng rồi thì Tiếp tục lồng tiếng và ghép video."""
    assert run_until_pause(job_id) == "awaiting_speakers"
    ref = storage.ref_audio_path(job_id, "SPK_0")
    saved = ref.read_bytes()
    ref.unlink()
    make_ready_matrix(job_id)
    _approve_matrix(db, job_id, user.id)
    assert run_until_pause(job_id) == "awaiting_review"
    assert _job(db, job_id).progress == pytest.approx(0.6)
    assert jobs_infra.stages_sent(job_id)[-1] == "translate"
    assert db.get(JobStage, (job_id, "tts")).status == "pending"  # type: ignore[union-attr]
    response = client.post(f"/api/v1/jobs/{job_id}/approve")
    assert response.status_code == 422 and response.json()["error"]["code"] == "REVIEW_INCOMPLETE"

    ref.write_bytes(saved)
    assert client.post(f"/api/v1/jobs/{job_id}/approve").status_code == 202
    assert run_until_pause(job_id) == "completed"
    assert jobs_infra.stages_sent(job_id)[-3:] == ["translate", "tts", "mix"]


def test_rerun_keeps_review_after_tts_and_dubs_again_from_translate(
    client: TestClient, user: Account, job_id: str, db: Session, jobs_infra: Infra
) -> None:
    """Chạy lại từ tts của job đã duyệt: không dừng chờ duyệt lại. Chạy lại từ translate: dịch lại, lồng tiếng
    sẵn rồi chờ duyệt lại (docs/adr/1007)."""
    _complete_job(client, db, job_id, user.id)
    response = client.post(f"/api/v1/jobs/{job_id}/rerun", json={"from_stage": "tts", "only_stale": True})
    assert response.status_code == 202, response.text
    assert run_until_pause(job_id) == "completed"
    assert client.get(f"/api/v1/jobs/{job_id}").json()["review_approved"] is True

    response = client.post(f"/api/v1/jobs/{job_id}/rerun", json={"from_stage": "translate"})
    assert response.status_code == 202, response.text
    assert run_until_pause(job_id) == "awaiting_review"
    assert jobs_infra.stages_sent(job_id)[-2:] == ["translate", "tts"]
    assert client.get(f"/api/v1/jobs/{job_id}").json()["review_approved"] is False
    assert client.post(f"/api/v1/jobs/{job_id}/approve").status_code == 202
    assert run_until_pause(job_id) == "completed"
