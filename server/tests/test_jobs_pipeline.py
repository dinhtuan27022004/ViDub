# ruff: noqa: F811
"""Orchestrator qua cả vòng đời job: điều phối một job running chạy một mạch tới completed (lồng tiếng trước,
sửa sau, docs/adr/1010), dừng chờ sửa khi chưa lồng được, lỗi, huỷ, reconcile, cùng jobfile_sync (xuất, nhập
job.json sau từng khâu) và chốt credit."""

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
    Voice,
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


def _run_until_stage(job_id: str, stage: StageName) -> None:
    """Chạy các khâu cho tới khi khâu `stage` vừa được đẩy (chưa chạy)."""
    for _ in range(10):
        with session_scope() as session:
            job = session.get(Job, job_id)
            assert job is not None and job.status == "running", job and job.status
            current = StageName(str(job.current_stage))
        if current == stage:
            return
        run_stage(job_id, current)
    raise AssertionError("job chạy quá nhiều khâu")


def _pause_without_voice(job_id: str) -> bytes:
    """Job dừng ở awaiting_review vì SPK_0 mất đoạn mẫu ngay trước khâu tts (pause_reason
    speakers_without_voice, docs/adr/1010). Trả nội dung file mẫu để trả lại sau."""
    _run_until_stage(job_id, StageName.TRANSLATE)
    ref = storage.ref_audio_path(job_id, "SPK_0")
    saved = ref.read_bytes()
    ref.unlink()
    assert run_until_pause(job_id) == "awaiting_review"
    return saved


def _complete_job(client: TestClient, db: Session, job_id: str, user_id: str) -> None:
    assert run_until_pause(job_id) == "completed"


def test_full_pipeline(
    client: TestClient, user: Account, job_id: str, db: Session, jobs_infra: Infra, redis_client: Any
) -> None:
    # Lồng tiếng trước, sửa sau (docs/adr/1010): chạy một mạch tới completed, không dừng chờ người dùng.
    assert run_until_pause(job_id) == "completed"
    job = _job(db, job_id)
    assert job.duration == 3.0 and job.detected_lang == "en" and job.detected_lang_prob == 0.97
    assert job.media_info and job.media_info["audio"]["thumbnail"] == "audio/thumbnail.jpg"
    speakers = db.scalars(select(Speaker).where(Speaker.job_id == job_id).order_by(Speaker.label)).all()
    assert [(sp.label, sp.name, sp.segment_count) for sp in speakers] == [
        ("SPK_0", "Nhân vật 1", 1),
        ("SPK_1", "Nhân vật 2", 1),
    ]
    assert jobs_infra.stages_sent(job_id) == [
        "extract",
        "separate",
        "asr",
        "diarize",
        "translate",
        "tts",
        "mix",
    ]
    events_seen = stream_events(redis_client, job_id)
    completed = [data for event, data in events_seen if event == "stage.completed"]
    diarize_done = [d for d in completed if d["stage"] == "diarize"][-1]
    assert diarize_done["summary"] == {"speakers": 2, "segments": 2}
    translate_done = [d for d in completed if d["stage"] == "translate"][-1]
    assert translate_done["summary"]["address_mismatch"] == 1

    # Khâu translate tự gợi ý và tự duyệt ma trận xưng hô; server nhập rồi phát address_matrix.updated.
    matrix = db.get(JobAddressMatrix, job_id)
    assert matrix is not None and matrix.status == "ready"
    assert matrix.version == 1 and matrix.approved_version == 1 and matrix.approved_at is not None
    assert [cell["term"] for cell in matrix.cells] == ["chị", None, "anh", None]
    matrix_events = [d for e, d in events_seen if e == "address_matrix.updated"]
    assert matrix_events[-1]["reason"] == "approved" and matrix_events[-1]["approved_version"] == 1
    segs = db.scalars(select(Segment).where(Segment.job_id == job_id).order_by(Segment.idx)).all()
    assert [seg.tts_status for seg in segs] == ["done", "done"]
    assert [seg.vi for seg in segs] == ["Câu tiếng Việt 1", "Câu tiếng Việt 2"]
    assert [seg.addressee for seg in segs] == ["SPK_1", "SPK_0"]
    assert [seg.address_mismatch for seg in segs] == [False, True]
    assert segs[0].vi_matrix_version == 1
    assert client.get(f"/api/v1/jobs/{job_id}").json()["pause_reason"] is None

    job = _job(db, job_id)
    assert job.progress == 1.0 and job.finished_at is not None and not job.outputs_stale
    hold = db.scalars(select(CreditHold).where(CreditHold.job_id == job_id)).one()
    assert hold.status == "charged" and hold.settled_reason == "completed"
    outputs = db.scalars(select(Output).where(Output.job_id == job_id)).all()
    assert {(o.kind, o.run_no, o.tts_adapter) for o in outputs} == {
        ("video", 1, "indextts25_vi"),
        ("dubbed_audio", 1, "indextts25_vi"),
        ("preview", 1, "indextts25_vi"),
        ("video_subtitled", 1, "indextts25_vi"),
    }
    assert (_job(db, job_id).media_info or {})["audio"]["source_preview"] == "input/source_preview.mp4"
    metrics = db.get(JobMetrics, (job_id, 1))
    assert metrics is not None and metrics.data["system"] == "indextts25_vi_m2"
    assert metrics.data["speed"]["max"] == 1.1 and metrics.data["duration"]["atempo_applied"] == 1
    seg = db.get(Segment, (job_id, 2))
    assert seg is not None and seg.tts_speed == 1.1 and seg.tts_status == "done" and seg.tts_hash == "h2"
    statuses = job_statuses(redis_client, job_id)
    assert statuses == ["queued", "running", "completed"]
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
    assert run_until_pause(first) == "completed"
    # Job đầu xong: lượt chuyển cho job thứ hai.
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


def test_cancel_paused_and_queued(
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
    _pause_without_voice(job_id)
    response = client.post(f"/api/v1/jobs/{job_id}/cancel")
    assert response.status_code == 200
    assert _job(db, job_id).status == "cancelled"
    assert db.get(User, user.id).balance == 12  # type: ignore[union-attr]


def test_cancel_removes_queued_tasks(user: Account, job_id: str, db: Session, jobs_infra: Infra) -> None:
    _pause_without_voice(job_id)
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
    assert job.run_params == {"from_stage": "separate", "only_stale": False, "keep_manual_edits": True}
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
    saved = _pause_without_voice(job_id)
    # Job dừng chờ sửa trước khâu tts: muốn đi tiếp thì dùng approve, không rerun từ sau translate.
    response = client.post(f"/api/v1/jobs/{job_id}/rerun", json={"from_stage": "tts"})
    assert response.json()["error"]["details"]["field"] == "from_stage"
    response = client.post(f"/api/v1/jobs/{job_id}/rerun", json={})
    assert response.status_code == 422 and response.json()["error"]["details"]["field"] == "from_stage"
    storage.ref_audio_path(job_id, "SPK_0").write_bytes(saved)
    response = client.post(f"/api/v1/jobs/{job_id}/rerun", json={"from_stage": "diarize"})
    assert response.status_code == 202, response.text
    assert response.json()["billing"]["status"] == "held"  # dùng lại khoản giữ đang mở
    assert len(db.scalars(select(CreditHold).where(CreditHold.job_id == job_id)).all()) == 1
    assert run_until_pause(job_id) == "completed"


def test_rerun_old_job_awaiting_speakers_continues(
    client: TestClient, user: Account, job_id: str, db: Session, jobs_infra: Infra
) -> None:
    """Job cũ dừng ở awaiting_speakers (trước docs/adr/1010): rerun chạy tiếp từ translate, khâu translate tự
    gợi ý và tự duyệt ma trận xưng hô rồi lồng tiếng tới completed."""
    _run_until_stage(job_id, StageName.TRANSLATE)
    with session_scope() as session:
        job = session.get(Job, job_id)
        assert job is not None
        job.status = "awaiting_speakers"
        job.current_stage = None
    response = client.post(f"/api/v1/jobs/{job_id}/rerun", json={"from_stage": "tts"})
    assert response.status_code == 422 and response.json()["error"]["details"]["field"] == "from_stage"
    response = client.post(f"/api/v1/jobs/{job_id}/rerun", json={})
    assert response.status_code == 202, response.text
    assert response.json()["from_stage"] == "translate"
    assert run_until_pause(job_id) == "completed"
    matrix = db.get(JobAddressMatrix, job_id)
    assert matrix is not None and matrix.approved_version == matrix.version


def test_rerun_translate_approves_edited_matrix_for_free(
    client: TestClient, user: Account, job_id: str, db: Session
) -> None:
    """Người dùng sửa ma trận sau khi đã có video (chưa duyệt bản mới) rồi chạy lại từ translate: khâu
    translate duyệt nguyên bản đó; video đã trả nên miễn phí (docs/adr/1010)."""
    _complete_job(client, db, job_id, user.id)
    with session_scope() as session:
        matrix = session.get(JobAddressMatrix, job_id)
        assert matrix is not None
        matrix.version = 2
    response = client.post(f"/api/v1/jobs/{job_id}/rerun", json={"from_stage": "translate"})
    assert response.status_code == 202, response.text
    assert response.json()["billing"]["kind"] == "rerender" and response.json()["billing"]["status"] == "free"
    assert run_until_pause(job_id) == "completed"
    db.expire_all()
    matrix = db.get(JobAddressMatrix, job_id)
    assert matrix is not None and matrix.version == 2 and matrix.approved_version == 2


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
    assert run_until_pause(job_id) == "completed"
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
    _pause_without_voice(job_id)
    detail = client.get(f"/api/v1/jobs/{job_id}").json()
    assert detail["status"] == "awaiting_review" and detail["pause_reason"] == "speakers_without_voice"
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
    response = client.post(f"/api/v1/jobs/{job_id}/approve", json={})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "REVIEW_INCOMPLETE"
    # Câu thiếu lời Việt không còn chặn: khâu mix phát tiếng gốc ở câu đó (docs/adr/1010).
    assert response.json()["error"]["details"] == {
        "segments_missing_vi": [],
        "segments_bad_time": [],
        "speakers_without_voice": ["spk_0", "spk_1"],
    }
    with session_scope() as session:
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
    job = _job(db, job_id)
    assert "pause_reason" not in (job.run_params or {})
    assert client.get(f"/api/v1/jobs/{job_id}").json()["pause_reason"] is None


def test_approve_unavailable_adapter(client: TestClient, user: Account, job_id: str, db: Session) -> None:
    _pause_without_voice(job_id)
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
    # Job cũ dừng chờ nhân vật (trước docs/adr/1010): duyệt ma trận đưa job về dịch.
    _run_until_stage(job_id, StageName.TRANSLATE)
    with session_scope() as session:
        job = session.get(Job, job_id)
        assert job is not None
        job.status = "awaiting_speakers"
        job.current_stage = None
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
    assert run_until_pause(job_id) == "completed"
    # Sửa ô sau khi đã có video: câu stale chưa sửa tay vào một task retranslate, câu sửa tay chỉ gắn cờ.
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
    assert result.status == "completed" and result.kept_manual_edits == 1
    assert len(result.tasks) == 1 and result.tasks[0].segments == 2
    db.expire_all()
    task = db.get(Task, result.tasks[0].task_id)
    assert task is not None and task.action == "retranslate"
    # Câu sửa tay đi cùng lô với cờ readdress: chỉ đổi xưng hô, giữ lời (docs/adr/1033).
    assert task.params["segments"] == [1, 2] and task.params["readdress"] == {"seg_00002": True}
    kept = db.get(Segment, (job_id, 2))
    assert kept is not None and kept.vi_edited and kept.vi_stale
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


def test_on_task_finished_readdress_keeps_manual_edit(
    client: TestClient, user: Account, job_id: str, db: Session
) -> None:
    """Câu sửa tay được đổi xưng hô (retranslate readdress, docs/adr/1033) vẫn là câu sửa tay."""
    _complete_job(client, db, job_id, user.id)
    with session_scope() as session:
        seg = session.get(Segment, (job_id, 1))
        assert seg is not None
        seg.vi, seg.vi_edited, seg.vi_stale = "Anh về rồi à?", True, True
        session.add(
            Task(
                id="task_eeeeeeee",
                job_id=job_id,
                owner_id=user.id,
                action="retranslate",
                status="running",
                segment_idx=1,
                params={"readdress": {"seg_00001": True}},
            )
        )
    sync_path = storage.job_json_path(job_id)
    with session_scope() as session:
        sync.export_job_json(session, job_id, None, force=True)
    doc = json.loads(sync_path.read_text(encoding="utf-8"))
    assert doc["segments"][0]["vi_edited"] is True
    doc["segments"][0]["vi"] = "Cô về rồi à?"
    doc["segments"][0]["translation"] = {"stale": False, "matrix_version": 2}
    sync_path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    orchestrator.on_task_finished("task_eeeeeeee", True, {"vi": "Cô về rồi à?"}, None)
    db.expire_all()
    seg = db.get(Segment, (job_id, 1))
    assert seg is not None and seg.vi == "Cô về rồi à?" and seg.vi_edited and not seg.vi_stale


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
    _run_until_stage(job_id, StageName.TRANSLATE)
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
    # Kết quả tác vụ lẻ chưa duyệt; khâu translate duyệt bản này khi chạy (docs/adr/1010).
    assert matrix.approved_version is None
    job = db.get(Job, job_id)
    assert job is not None and job.status == "running" and job.current_stage == "translate"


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


def test_translate_failure_fails_job(user: Account, job_id: str, db: Session) -> None:
    """Khâu translate tự lo ma trận nên lỗi nào của khâu cũng làm job failed như các khâu khác
    (docs/adr/1010)."""
    _run_until_stage(job_id, StageName.TRANSLATE)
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
    assert job.status == "failed" and job.error["details"]["stage"] == "translate"  # type: ignore[index]
    assert db.get(JobStage, (job_id, "translate")).status == "failed"  # type: ignore[union-attr]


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
    assert job.status == "running" and job.current_stage == "translate"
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
    assert run_until_pause(job_id) == "completed"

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

    _run_until_stage(job_id, StageName.MIX)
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
    _run_until_stage(job_id, StageName.TRANSLATE)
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
    _run_until_stage(job_id, StageName.TRANSLATE)
    _suggesting_matrix(job_id, user.id, "task_ffffbbbb", with_cells=False)
    orchestrator.on_task_finished("task_ffffbbbb", False, None, {"code": "STAGE_TIMEOUT", "message": "x"})
    db.expire_all()
    matrix = db.get(JobAddressMatrix, job_id)
    assert matrix is not None and matrix.status == "suggesting"
    task = db.get(Task, "task_ffffbbbb")
    assert task is not None and task.status == "failed" and task.error["code"] == "STAGE_TIMEOUT"


def test_reconcile_lost_suggest_restores_matrix(user: Account, job_id: str, db: Session) -> None:
    _run_until_stage(job_id, StageName.TRANSLATE)
    _suggesting_matrix(job_id, user.id, "task_ffffcccc", with_cells=True)
    orchestrator.reconcile(db, worker_kind="gpu")
    db.commit()
    db.expire_all()
    assert db.get(Task, "task_ffffcccc").error["code"] == "WORKER_LOST"  # type: ignore[union-attr,index]
    assert db.get(JobAddressMatrix, job_id).status == "ready"  # type: ignore[union-attr]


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


def test_pauses_before_tts_when_a_speaker_has_no_voice(
    client: TestClient, user: Account, job_id: str, db: Session, jobs_infra: Infra
) -> None:
    """Nhân vật mất đoạn mẫu và không có giọng có sẵn nào để thay: dịch xong thì dừng chờ sửa (pause_reason
    speakers_without_voice); có giọng rồi thì Tiếp tục lồng tiếng và ghép video (docs/adr/1010)."""
    saved = _pause_without_voice(job_id)
    job = _job(db, job_id)
    assert job.run_params["pause_reason"] == "speakers_without_voice"  # type: ignore[index]
    assert jobs_infra.stages_sent(job_id)[-1] == "translate"
    assert db.get(JobStage, (job_id, "tts")).status == "pending"  # type: ignore[union-attr]
    response = client.post(f"/api/v1/jobs/{job_id}/approve")
    assert response.status_code == 422 and response.json()["error"]["code"] == "REVIEW_INCOMPLETE"

    storage.ref_audio_path(job_id, "SPK_0").write_bytes(saved)
    assert client.post(f"/api/v1/jobs/{job_id}/approve").status_code == 202
    assert run_until_pause(job_id) == "completed"
    assert jobs_infra.stages_sent(job_id)[-3:] == ["translate", "tts", "mix"]


def test_pauses_before_tts_when_tts_adapter_unavailable(
    client: TestClient, user: Account, job_id: str, db: Session
) -> None:
    _run_until_stage(job_id, StageName.TRANSLATE)
    with session_scope() as session:
        job = session.get(Job, job_id)
        assert job is not None
        tts = {"adapter": "indextts2_vi", "duration_mode": 2, "default_voice": "clone"}
        job.options = {**job.options, "tts": tts}
    assert run_until_pause(job_id) == "awaiting_review"
    assert client.get(f"/api/v1/jobs/{job_id}").json()["pause_reason"] == "tts_unavailable"


def test_speaker_without_sample_gets_builtin_voice(
    client: TestClient, user: Account, job_id: str, db: Session
) -> None:
    """diarize không cắt được đoạn mẫu cho SPK_1: máy gán giọng có sẵn đầu tiên rồi lồng tiếp, không dừng
    (docs/adr/1010). Không chọn theo giới tính (docs/adr/1036): SPK_1 là nữ vẫn nhận giọng đầu tiên."""
    with session_scope() as session:
        for voice_id, gender in (("voice_2m8d1x7k", "male"), ("voice_3f8d1x7k", "female")):
            session.add(
                Voice(
                    id=voice_id,
                    owner_id=None,
                    name=f"Giọng {gender}",
                    gender=gender,
                    audio_path=f"voices/{voice_id}.wav",
                    duration=9.0,
                    source_type="upload",
                    consent_note="Giọng có sẵn",
                )
            )

    def no_sample(stage: StageName, job_dir: Path, doc: dict[str, Any]) -> None:
        stage_writer(stage, job_dir, doc)
        (job_dir / "refs/SPK_1.wav").unlink()
        doc["speakers"]["SPK_1"]["ref_audio"] = None

    for stage in (StageName.EXTRACT, StageName.SEPARATE, StageName.ASR):
        run_stage(job_id, stage)
    run_stage(job_id, StageName.DIARIZE, writer=no_sample)
    db.expire_all()
    sp1 = db.get(Speaker, (job_id, "SPK_1"))
    assert sp1 is not None and sp1.gender == "female"
    assert sp1.voice_mode == "voice" and sp1.voice_id == "voice_2m8d1x7k"
    sp0 = db.get(Speaker, (job_id, "SPK_0"))
    assert sp0 is not None and sp0.voice_mode == "clone" and sp0.voice_id is None
    assert run_until_pause(job_id) == "completed"


def test_rerun_from_any_stage_runs_through_for_free(
    client: TestClient, user: Account, job_id: str, db: Session, jobs_infra: Infra
) -> None:
    """Video đã trả: chạy lại từ tts, translate hay diarize đều chạy một mạch tới completed và miễn phí (cùng
    giọng, docs/adr/1010)."""
    _complete_job(client, db, job_id, user.id)
    for stage, sent in (
        ("tts", ["tts", "mix"]),
        ("translate", ["translate", "tts", "mix"]),
        ("diarize", ["diarize", "translate", "tts", "mix"]),
    ):
        body: dict[str, Any] = {"from_stage": stage}
        if stage == "tts":
            body["only_stale"] = True
        response = client.post(f"/api/v1/jobs/{job_id}/rerun", json=body)
        assert response.status_code == 202, response.text
        assert response.json()["billing"]["kind"] == "rerender", stage
        assert response.json()["billing"]["status"] == "free" and response.json()["billing"]["credits"] == 0
        assert run_until_pause(job_id) == "completed"
        assert jobs_infra.stages_sent(job_id)[-len(sent) :] == sent
    assert db.get(User, user.id).balance == 11  # type: ignore[union-attr]


def test_mix_imports_subtitled_video_for_download(
    client: TestClient, user: Account, job_id: str, db: Session
) -> None:
    """Khâu mix ghi thêm bản có phụ đề Việt trong hình (docs/adr/1037): dòng outputs video_subtitled cùng
    lượt, có trong danh sách và tải về được với tên _vi_phude.mp4; lần mix sau không có bản này thì dòng bị
    xoá."""
    _complete_job(client, db, job_id, user.id)
    listing = client.get(f"/api/v1/jobs/{job_id}/outputs").json()
    item = next(i for i in listing["items"] if i["kind"] == "video_subtitled")
    assert item["run_no"] == 1 and item["filename"] == "phim_mau_01_vi_phude.mp4"
    assert item["url"] == f"/api/v1/jobs/{job_id}/outputs/video_subtitled?run_no=1"
    response = client.get(f"/api/v1/jobs/{job_id}/outputs/video_subtitled")
    assert response.status_code == 200
    assert response.headers["content-type"] == "video/mp4"
    assert response.headers["content-disposition"] == 'attachment; filename="phim_mau_01_vi_phude.mp4"'

    job = _job(db, job_id)
    doc = {
        "outputs": {
            "run_no": job.run_no,
            "video": "output/r1/dubbed.mp4",
            "dubbed_audio": "output/r1/vi_audio.wav",
        }
    }
    sync._import_mix(db, job, doc)
    db.commit()
    assert db.get(Output, (job_id, job.run_no, "video_subtitled")) is None
    assert client.get(f"/api/v1/jobs/{job_id}/outputs/video_subtitled").status_code == 404


# ---- Kết quả máy tự kiểm (docs/adr/1011–1014) ----
def _auto_checks_writer(stage: StageName, job_dir: Path, doc: dict[str, Any]) -> None:
    """Như stage_writer, thêm phần các khâu tự kiểm ghi: asr (lời bị sót), translate (story, soát bản dịch),
    tts (nghe lại giọng)."""
    stage_writer(stage, job_dir, doc)
    if stage == StageName.ASR:
        doc["uncovered_speech"] = [{"start": 2.5, "end": 2.95}]
    elif stage == StageName.TRANSLATE:
        doc["story"] = {
            "version": 1,
            "fingerprint": "f" * 40,
            "summary": "Hai bố con nói chuyện ở quán.",
            "era": "modern",
            "tone": "informal",
            "characters": {
                "SPK_0": {"name": "Lão Trương", "gender": "male", "age_group": "elderly", "role": "chủ quán"},
                "SPK_1": {"name": "Cô Lan", "gender": "female", "age_group": "young_adult", "role": None},
            },
            "relations": [
                {
                    "a": "SPK_0",
                    "b": "SPK_1",
                    "type": "family",
                    "detail": "bố con",
                    "senior": "SPK_0",
                    "a_calls_b": "con",
                    "b_calls_a": "bố",
                }
            ],
        }
        first = doc["segments"][0]
        first["translation"]["reviewed"] = True
        first["translation"]["review"] = {
            "category": "meaning",
            "applied": True,
            "previous_vi": "Bản dịch cũ",
            "suggested_vi": None,
            "reject_reason": None,
            "note": "dịch sai nghĩa",
        }
    elif stage == StageName.TTS:
        doc["segments"][1]["tts"]["verify"] = {
            "ok": False,
            "cer": 0.5,
            "errors": 6,
            "asr_text": "giao tụ",
            "attempts": 3,
            "judge": "mock",
            "max_cer": 0.35,
        }
        doc["segments"][1]["flags"] = {**(doc["segments"][1].get("flags") or {}), "voice_mismatch": True}


def test_auto_check_results_are_imported_exported_and_exposed(
    client: TestClient, user: Account, job_id: str, db: Session
) -> None:
    for _ in range(10):
        job = _job(db, job_id)
        if job.status != "running":
            break
        stage = StageName(str(job.current_stage))
        if stage == StageName.TRANSLATE:
            # Người dùng đã tự đặt tên SPK_1 trước khi dịch: tên gợi ý của máy không ghi đè.
            with session_scope() as session:
                sp1 = session.get(Speaker, (job_id, "SPK_1"))
                assert sp1 is not None
                sp1.name = "Bé Na"
        run_stage(job_id, stage, writer=_auto_checks_writer)
    assert _job(db, job_id).status == "completed"

    detail = client.get(f"/api/v1/jobs/{job_id}").json()
    # Câu 2 (1.4–2.6, phủ rộng thêm 0.2 s) đã phủ gần hết đoạn: phần còn lại ngắn hơn 0.3 s nên API không báo.
    assert detail["uncovered_speech"] == []
    assert _job(db, job_id).uncovered_speech == [{"start": 2.5, "end": 2.95}]
    story = detail["story"]
    assert story["summary"] == "Hai bố con nói chuyện ở quán." and story["era"] == "modern"
    assert story["characters"]["spk_0"]["role"] == "chủ quán"
    assert story["relations"][0]["a"] == "spk_0" and story["relations"][0]["senior"] == "spk_0"
    names = {sp.label: sp.name for sp in db.scalars(select(Speaker).where(Speaker.job_id == job_id))}
    assert names == {"SPK_0": "Lão Trương", "SPK_1": "Bé Na"}

    items = {item["id"]: item for item in client.get(f"/api/v1/jobs/{job_id}/segments").json()["items"]}
    first, second = items["seg_00001"], items["seg_00002"]
    assert first["translation"]["reviewed"] is True
    assert first["translation"]["review"]["applied"] is True
    assert first["translation"]["review"]["previous_vi"] == "Bản dịch cũ"
    assert second["flags"]["voice_mismatch"] is True
    assert second["tts"]["verify"] == {"ok": False, "cer": 0.5, "asr_text": "giao tụ", "attempts": 3}
    assert first["flags"]["voice_mismatch"] is False
    flagged = client.get(f"/api/v1/jobs/{job_id}/segments", params={"flag": "voice_mismatch"}).json()
    assert flagged["total"] == 1

    # Xuất lại cho runner: story, uncovered_speech, kết quả soát và nghe lại không mất.
    with session_scope() as session:
        sync.export_job_json(session, job_id, StageName.TTS, force=True)
    doc = json.loads(storage.job_json_path(job_id).read_text(encoding="utf-8"))
    assert doc["story"]["characters"]["SPK_0"]["name"] == "Lão Trương"
    assert doc["uncovered_speech"] == [{"start": 2.5, "end": 2.95}]
    assert doc["segments"][0]["translation"]["review"]["category"] == "meaning"
    assert doc["segments"][1]["tts"]["verify"]["ok"] is False

    # Người dùng tự sửa lời: bỏ đề nghị của lượt soát bản dịch.
    response = client.patch(
        f"/api/v1/jobs/{job_id}/segments/seg_00001",
        json={"vi": "Lời tôi tự sửa", "version": first["version"]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["translation"]["review"] is None

    # Không còn câu nào phủ đoạn đó: API báo lời chưa nhận ra (docs/adr/1013).
    with session_scope() as session:
        session.execute(Segment.__table__.delete().where(Segment.job_id == job_id, Segment.idx == 2))  # type: ignore[attr-defined]
    detail = client.get(f"/api/v1/jobs/{job_id}").json()
    assert detail["uncovered_speech"] == [{"start": 2.5, "end": 2.95}]
