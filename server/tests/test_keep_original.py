"""Câu không lời giữ tiếng gốc (ADR 0997): cột segments.keep_original/keep_original_by (migration 0006),
đồng bộ job.json, PATCH bật/tắt, lọc ?flag=keep_original, phụ đề VTT, duyệt không đòi lời Việt cho câu này,
rerun từ translate xét lại quyết định của máy."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import IntegrityError

from app.core import jobfile_sync as sync
from app.core import orchestrator, storage
from app.core.enums import StageName, TaskAction
from app.db.models import Job, Segment
from app.db.session import session_scope
from tests.jobs_support import jobs_infra  # noqa: F401
from tests.review_support import enqueued, gpu_online, seed_review_job, stream_events  # noqa: F401

pytestmark = pytest.mark.usefixtures("redis_client")


@pytest.fixture
def owner(make_user: Callable[..., Any], client: TestClient, login_user: Callable[..., str]) -> Any:
    account = make_user()
    login_user(client, account)
    return account


def _url(job_id: str, suffix: str = "") -> str:
    return f"/api/v1/jobs/{job_id}/segments{suffix}"


def _keep(job_id: str, idx: int, by: str = "rule") -> None:
    with session_scope() as db:
        seg = db.get(Segment, (job_id, idx))
        assert seg is not None
        seg.text = "Aaaargh!"
        seg.vi = None
        seg.keep_original = True
        seg.keep_original_by = by


# ---- migration ----
def test_migration_adds_columns(owner_engine: Engine) -> None:
    columns = {col["name"]: col for col in inspect(owner_engine).get_columns("segments")}
    assert columns["keep_original"]["nullable"] is False
    assert "false" in str(columns["keep_original"]["default"]).lower()
    assert columns["keep_original_by"]["nullable"] is True
    checks = {ck["name"]: ck["sqltext"] for ck in inspect(owner_engine).get_check_constraints("segments")}
    assert "keep_original_by" in checks["ck_segments_keep_original_by"]


def test_defaults_and_check(owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner, with_audio=False, with_refs=False, with_tts=False)
    with session_scope() as db:
        seg = db.get(Segment, (job_id, 1))
        assert seg is not None and seg.keep_original is False and seg.keep_original_by is None
    with pytest.raises(IntegrityError), session_scope() as db:
        db.execute(
            text("UPDATE segments SET keep_original_by = 'robot' WHERE job_id = :j AND idx = 1"),
            {"j": job_id},
        )


# ---- API ----
def test_list_shape_and_filter(client: TestClient, owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner, with_tts=False)
    _keep(job_id, 3)
    with session_scope() as db:
        seg = db.get(Segment, (job_id, 3))
        assert seg is not None
        seg.address_mismatch = True  # cờ cũ không còn ý nghĩa với câu giữ tiếng gốc
    items = {item["id"]: item for item in client.get(_url(job_id)).json()["items"]}
    kept = items["seg_00003"]
    assert kept["keep_original"] is True and kept["keep_original_by"] == "rule" and kept["vi"] is None
    assert kept["flags"]["too_short"] is False and kept["flags"]["too_long"] is False
    assert kept["flags"]["address_mismatch"] is False
    assert items["seg_00001"]["keep_original"] is False and items["seg_00001"]["keep_original_by"] is None
    res = client.get(_url(job_id), params={"flag": "keep_original"})
    assert [item["id"] for item in res.json()["items"]] == ["seg_00003"]


def test_patch_keep_and_unkeep(
    client: TestClient, owner: Any, make_job: Callable[..., str], redis_client: Any
) -> None:
    job_id = seed_review_job(make_job, owner, status="completed")
    res = client.patch(_url(job_id, "/seg_00001"), json={"keep_original": True, "version": 1})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["keep_original"] is True and body["keep_original_by"] == "user" and body["vi"] is None
    assert body["vi_edited"] is False and body["tts"]["stale"] is False and body["version"] == 2
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job is not None and job.outputs_stale is True
    events = stream_events(redis_client, job_id, "segment.updated")
    assert events[-1]["segment"]["keep_original"] is True and "keep_original" in events[-1]["fields"]
    # Gửi kèm lời Việt khi giữ tiếng gốc: 400.
    bad = client.patch(_url(job_id, "/seg_00001"), json={"keep_original": True, "vi": "Á!", "version": 2})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "VALIDATION_ERROR"
    assert client.patch(_url(job_id, "/seg_00001"), json={"version": 2}).status_code == 400
    # Bỏ giữ tiếng gốc: câu cần dịch lại (vi null), giọng cũ cần sinh lại.
    res = client.patch(_url(job_id, "/seg_00001"), json={"keep_original": False, "version": 2})
    body = res.json()
    assert res.status_code == 200 and body["keep_original"] is False and body["keep_original_by"] == "user"
    assert body["vi"] is None and body["tts"]["stale"] is True
    # Gõ lời Việt cho câu đang giữ tiếng gốc: câu được lồng tiếng lại.
    _keep(job_id, 2)
    current = client.get(_url(job_id, "/seg_00002")).json()
    res = client.patch(_url(job_id, "/seg_00002"), json={"vi": "Á, đau quá!", "version": current["version"]})
    body = res.json()
    assert body["keep_original"] is False and body["vi"] == "Á, đau quá!" and body["vi_edited"] is True
    assert body["keep_original_by"] == "user"
    # Lệch version vẫn là 409 với bản hiện tại.
    conflict = client.patch(_url(job_id, "/seg_00002"), json={"keep_original": True, "version": 1})
    assert conflict.status_code == 409
    assert conflict.json()["error"]["details"]["current"]["keep_original"] is False


def test_vtt_skips_vietnamese_of_kept_lines(
    client: TestClient, owner: Any, make_job: Callable[..., str]
) -> None:
    job_id = seed_review_job(make_job, owner, status="completed", with_tts=False)
    _keep(job_id, 2)
    with session_scope() as db:
        seg = db.get(Segment, (job_id, 2))
        assert seg is not None
        seg.vi = "Á á!"  # vi cũ còn sót: vẫn không hiện
    vi = client.get(f"/api/v1/jobs/{job_id}/outputs/vtt").text
    assert "Á á!" not in vi and "Aaaargh!" not in vi and vi.count("-->") == 5
    both = client.get(f"/api/v1/jobs/{job_id}/outputs/vtt?subtitle=both").text
    assert "Aaaargh!" in both and "Á á!" not in both and both.count("-->") == 6


@pytest.mark.usefixtures("jobs_infra")
def test_approve_does_not_require_vi_for_kept_lines(
    client: TestClient, owner: Any, make_job: Callable[..., str]
) -> None:
    job_id = seed_review_job(make_job, owner, with_tts=False)
    _keep(job_id, 4)
    res = client.post(f"/api/v1/jobs/{job_id}/approve", json={})
    assert res.status_code == 202, res.text
    assert all(w["segment_id"] != "seg_00004" for w in res.json()["warnings"])


# ---- job.json ----
def test_export_and_import_translate(owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner, with_tts=True)
    _keep(job_id, 3, by="user")
    with session_scope() as db:
        sync.export_job_json(db, job_id, StageName.TRANSLATE, force=True)
    path = storage.job_dir(job_id) / "job.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    by_id = {seg["id"]: seg for seg in doc["segments"]}
    assert by_id[3]["keep_original"] is True and by_id[3]["keep_original_by"] == "user"
    assert by_id[3]["translation"]["reason"] == "nonverbal" and by_id[3]["vi"] is None
    assert by_id[1]["keep_original"] is False and "reason" not in by_id[1]["translation"]
    # Khâu dịch giữ tiếng gốc câu 1 (LLM trả <GIỮ>; câu đã có giọng cũ).
    by_id[1].update(vi=None, keep_original=True, keep_original_by="llm", tts_stale=False)
    by_id[1]["translation"] = {"stale": False, "matrix_version": 3, "reason": "nonverbal"}
    by_id[1]["flags"] = {"address_mismatch": False, "too_long": False, "too_short": False}
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    with session_scope() as db:
        summary = sync.import_job_json(db, job_id, StageName.TRANSLATE)
        assert 1 in summary.changed_segments
        seg = db.get(Segment, (job_id, 1))
        assert seg is not None and seg.keep_original is True and seg.keep_original_by == "llm"
        assert seg.vi is None and seg.tts_stale is False and seg.address_mismatch is False
        kept = db.get(Segment, (job_id, 3))
        assert kept is not None and kept.keep_original is True and kept.keep_original_by == "user"


def test_import_retranslate_unkeeps(owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner, with_tts=False)
    _keep(job_id, 2, by="rule")
    with session_scope() as db:
        sync.export_job_json(db, job_id, TaskAction.RETRANSLATE, force=True)
    path = storage.job_dir(job_id) / "job.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    seg2 = next(seg for seg in doc["segments"] if seg["id"] == 2)
    seg2.update(vi="Á, đau quá!", keep_original=False, keep_original_by="user", vi_edited=False)
    seg2["translation"] = {"stale": False, "matrix_version": 3}
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    with session_scope() as db:
        sync.import_task_results(db, job_id, TaskAction.RETRANSLATE, [2])
        seg = db.get(Segment, (job_id, 2))
        assert seg is not None and seg.keep_original is False and seg.keep_original_by == "user"
        assert seg.vi == "Á, đau quá!"


def test_rerun_from_translate_reconsiders_machine_decisions(owner: Any, make_job: Callable[..., str]) -> None:
    job_id = seed_review_job(make_job, owner, with_tts=False)
    _keep(job_id, 2, by="rule")
    _keep(job_id, 3, by="user")
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job is not None
        orchestrator._clear_translations(db, job, keep_manual_edits=True)
        seg2, seg3 = db.get(Segment, (job_id, 2)), db.get(Segment, (job_id, 3))
        assert seg2 is not None and seg2.keep_original is False and seg2.keep_original_by is None
        assert seg3 is not None and seg3.keep_original is True and seg3.keep_original_by == "user"
