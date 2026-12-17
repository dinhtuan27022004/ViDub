"""GET /system/status, GET /system/capabilities, POST /system/cleanup (Hợp đồng API, Hệ thống; ADR 0643,
0647, 0863, 0866)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.core import storage
from app.core.heartbeat import write_gpu_capabilities, write_worker_status
from app.core.timeutil import utcnow
from app.db.models import AdminAuditLog, Job, Output, PricingSettings, Task
from app.db.session import session_scope, unique_id


@pytest.fixture(autouse=True)
def _queue_positions(monkeypatch: pytest.MonkeyPatch) -> None:
    """Vị trí hàng đợi do orchestrator tính; ở đây thay bằng thứ tự created_at để test độc lập."""
    from app.core import orchestrator

    def positions(db: Any, job_ids: Any = None) -> dict[str, int]:
        rows = db.execute(
            select(Job.id).where(Job.status.in_(("queued", "running"))).order_by(Job.created_at, Job.id)
        ).all()
        return {row.id: i for i, row in enumerate(rows, start=1)}

    monkeypatch.setattr(orchestrator, "queue_positions", positions)


# ---- /system/status ----
def test_status_requires_admin(
    client: TestClient, make_user: Callable[..., Any], login_user: Callable[..., str]
) -> None:
    assert client.get("/api/v1/system/status").status_code == 401
    login_user(client, make_user())
    assert client.get("/api/v1/system/status").status_code in (401, 403)


def test_status_without_worker_heartbeat(client: TestClient, api_key_headers: dict[str, str]) -> None:
    response = client.get("/api/v1/system/status", headers=api_key_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["version"] == "1.0.0" and body["profile"] == "dev"
    gpu = body["gpu"]
    assert gpu["online"] is False and gpu["name"] is None and gpu["last_heartbeat"] is None
    assert gpu["current_job_id"] is None
    assert body["cpu_worker"] == {"online": False, "last_heartbeat": None}
    assert body["queue"] == {"items": [], "tasks_queued": 0}
    assert set(body["models"]) == {"separate", "asr", "diarize", "translate", "tts", "mix"}
    assert body["models"]["mix"] == {"adapter": "ffmpeg_mix", "model": None}
    assert body["models"]["tts"]["adapter"] == "mock"  # profile dev
    assert body["storage"]["data_dir"] == str(storage.data_dir())
    assert isinstance(body["storage"]["free_gb"], float)


def test_status_with_heartbeat_and_queue(
    client: TestClient,
    api_key_headers: dict[str, str],
    make_user: Callable[..., Any],
    make_job: Callable[..., str],
) -> None:
    write_worker_status(
        "gpu",
        {
            "gpu_name": "NVIDIA GeForce RTX 3060",
            "memory_total_mb": 12288,
            "memory_used_mb": 7840,
            "utilization_percent": 87,
            "current_job_id": "job_7k2m9qxa",
            "current_stage": "tts",
            "current_adapter": "indextts25_vi",
        },
    )
    write_worker_status("cpu", {"worker_id": "cpu@may"})
    minh = make_user(display_name="Minh Anh")
    ha = make_user(display_name="Lê Thu Hà")
    now = utcnow()
    running = make_job(
        minh,
        status="running",
        current_stage="tts",
        title="phim_mau_01",
        created_at=now - timedelta(minutes=5),
    )
    queued = make_job(ha, status="queued", title="clip_en_03", created_at=now - timedelta(minutes=1))
    make_job(ha, status="completed", title="xong")
    with session_scope() as db:
        db.add(
            Task(
                id=unique_id(db, Task),
                job_id=running,
                owner_id=minh.id,
                action="synthesize",
                status="queued",
                params={},
                segment_idx=1,
            )
        )
    body = client.get("/api/v1/system/status", headers=api_key_headers).json()
    gpu = body["gpu"]
    assert gpu["online"] is True and gpu["name"] == "NVIDIA GeForce RTX 3060"
    assert gpu["memory_total_mb"] == 12288 and gpu["memory_used_mb"] == 7840
    assert gpu["utilization_percent"] == 87 and gpu["last_heartbeat"].endswith("Z")
    assert gpu["current_stage"] == "tts" and gpu["current_adapter"] == "indextts25_vi"
    assert body["cpu_worker"]["online"] is True
    items = body["queue"]["items"]
    assert items == [
        {
            "job_id": running,
            "title": "phim_mau_01",
            "owner_id": minh.id,
            "owner_name": "Minh Anh",
            "status": "running",
            "current_stage": "tts",
            "position": 1,
        },
        {
            "job_id": queued,
            "title": "clip_en_03",
            "owner_id": ha.id,
            "owner_name": "Lê Thu Hà",
            "status": "queued",
            "current_stage": None,
            "position": 2,
        },
    ]
    assert body["queue"]["tasks_queued"] == 1


# ---- /system/capabilities ----
def test_capabilities_without_worker_marks_unavailable(
    client: TestClient, make_user: Callable[..., Any], login_user: Callable[..., str]
) -> None:
    assert client.get("/api/v1/system/capabilities").status_code == 401
    login_user(client, make_user())
    response = client.get("/api/v1/system/capabilities")
    assert response.status_code == 200
    body = response.json()
    assert body["source_langs"] == ["auto", "en", "zh"]
    assert body["tts"]["engine"] == "indextts25_vi"  # ADR 0992
    tts = {item["name"]: item for item in body["adapters"]["tts"]}
    assert tts["indextts25_vi"]["default"] is True and tts["f5tts_vi"]["default"] is False
    assert tts["indextts2_vi"]["default"] is False  # dinhthuan còn là preset chọn được
    assert all(item["available"] is False for item in body["adapters"]["tts"])
    assert all(item["available"] is False for item in body["adapters"]["translate"])
    assert tts["f5tts_vi"]["needs_ref_text"] is True
    assert body["tts"]["duration_modes"] == tts["indextts25_vi"]["duration_modes"]
    translate = {item["name"]: item for item in body["adapters"]["translate"]}
    default_translate = [name for name, item in translate.items() if item["default"]]
    assert len(default_translate) == 1
    assert body["diarize"] is True  # profile dev: diarize mock, không phải single_speaker
    assert body["billing"] == {
        "credits_per_minute": body["billing"]["credits_per_minute"],
        "signup_bonus": body["billing"]["signup_bonus"],
        "rounding": "ceil_minute",
        "extra_version": body["billing"]["extra_version"],
        "rerun_edited": body["billing"]["rerun_edited"],
        "credit_expiry": body["billing"]["credit_expiry"],
    }
    assert body["limits"] == {
        "max_upload_mb": 2048,
        "max_media_duration": 1800.0,
        "max_active_jobs": 5,
        "max_active_jobs_per_user": 2,
        "voice_sample_seconds": [5.0, 15.0],
        "preview_max_chars": 200,
    }


def test_capabilities_readable_with_admin_session(
    client: TestClient,
    make_user: Callable[..., Any],
    make_admin: Callable[..., Any],
    login_admin: Callable[..., str],
) -> None:
    """Trang Hệ thống của khu quản trị chỉ có admin_session vẫn đọc được capabilities (ADR 0980);
    admin_session của tài khoản không phải admin thì 401."""
    login_admin(client, make_user())
    assert client.get("/api/v1/system/capabilities").status_code == 401
    login_admin(client, make_admin())
    response = client.get("/api/v1/system/capabilities")
    assert response.status_code == 200
    assert response.json()["limits"]["max_active_jobs"] == 5


def test_capabilities_from_worker_and_pricing(
    client: TestClient, make_user: Callable[..., Any], login_user: Callable[..., str]
) -> None:
    write_gpu_capabilities(
        {
            "tts": [
                {
                    "name": "indextts25_vi",
                    "adapter": "indextts25_vi",
                    "clone": True,
                    "needs_ref_text": False,
                    "duration_modes": [1, 2],
                    "duration_factor_range": [0.5, 2.0],
                    "languages": ["vi"],
                    "available": True,
                },
                {"name": "vixtts", "available": False, "reason": "ADAPTER_NOT_FOUND"},
            ],
            "translate": [
                {
                    "name": "llm_api",
                    "adapter": "llm_api",
                    "languages": ["en", "zh"],
                    "uses_context": True,
                    "respects_max_chars": True,
                    "available": True,
                },
            ],
        }
    )
    with session_scope() as db:
        db.add(
            PricingSettings(
                credits_per_minute=2,
                signup_bonus=20,
                low_balance_threshold=5,
                order_expiry_minutes=15,
                new_voice_policy="full",
                rerender_free=False,
                credit_expiry=12,
                auto_refund_failed=True,
                auto_refund_cancelled=True,
            )
        )
    login_user(client, make_user())
    body = client.get("/api/v1/system/capabilities").json()
    assert body["adapters"]["tts"][0] == {
        "name": "indextts25_vi",
        "default": True,
        "clone": True,
        "needs_ref_text": False,
        "duration_modes": [1, 2],
        "duration_factor_range": [0.5, 2.0],
        "languages": ["vi"],
        "available": True,
    }
    assert body["adapters"]["tts"][1]["available"] is False
    assert body["adapters"]["tts"][1]["duration_factor_range"] is None
    assert body["adapters"]["translate"] == [
        {
            "name": "llm_api",
            "default": True,
            "languages": ["en", "zh"],
            "uses_context": True,
            "respects_max_chars": True,
            "available": True,
        }
    ]
    assert body["tts"] == {
        "engine": "indextts25_vi",
        "duration_modes": [1, 2],
        "duration_factor_range": [0.5, 2.0],
    }
    assert body["billing"] == {
        "credits_per_minute": 2,
        "signup_bonus": 20,
        "rounding": "ceil_minute",
        "extra_version": "same_as_new",
        "rerun_edited": "full_price",
        "credit_expiry": "12_months",
    }


# ---- /system/cleanup ----
def _write(path: Path, size: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)


def _old_job(
    make_job: Callable[..., str], owner: Any, *, status: str = "completed", days: int = 40, **kwargs: Any
) -> str:
    job_id = make_job(owner, status=status, **kwargs)
    root = storage.job_dir(job_id)
    _write(root / "audio" / "source_44k.wav", 1000)
    _write(root / "audio" / "source_16k.wav", 50)
    _write(root / "tts" / "tmp" / "a.wav", 100)
    _write(root / "tts" / "1.wav", 300)
    _write(root / "mix" / "m.wav", 200)
    _write(root / "stems" / "bgm.wav", 400)
    _write(root / "refs" / "SPK_0.wav", 500)
    _write(storage.output_video_path(job_id, 1), 10)
    _write(storage.output_video_path(job_id, 2), 20)
    with session_scope() as db:
        db.execute(update(Job).where(Job.id == job_id).values(updated_at=utcnow() - timedelta(days=days)))
        for run_no in (1, 2):
            db.add(
                Output(
                    job_id=job_id,
                    run_no=run_no,
                    kind="video",
                    path=f"output/r{run_no}/video.mp4",
                    tts_adapter="mock",
                    mime="video/mp4",
                    size_bytes=10 * run_no,
                    duration=1.0,
                )
            )
    return job_id


def test_cleanup_dry_run_then_real(
    client: TestClient,
    api_key_headers: dict[str, str],
    make_user: Callable[..., Any],
    make_job: Callable[..., str],
) -> None:
    owner = make_user()
    old = _old_job(make_job, owner)
    _old_job(make_job, owner, days=5)  # còn mới
    _old_job(make_job, owner, status="running")  # đang chạy
    _old_job(make_job, owner, is_sample=True)  # job mẫu
    shallow = 1000 + 100 + 200 + 10  # source_44k, tts/tmp, mix, output/r1
    response = client.post("/api/v1/system/cleanup", json={"older_than_days": 30}, headers=api_key_headers)
    assert response.status_code == 200
    assert response.json() == {
        "dry_run": True,
        "older_than_days": 30,
        "archive": False,
        "jobs": 1,
        "archived_jobs": 0,
        "freed_bytes": shallow,
    }
    assert (storage.job_dir(old) / "mix").exists()

    response = client.post(
        "/api/v1/system/cleanup", json={"older_than_days": 30, "dry_run": False}, headers=api_key_headers
    )
    assert response.json() == {
        "dry_run": False,
        "older_than_days": 30,
        "archive": False,
        "jobs": 1,
        "archived_jobs": 0,
        "freed_bytes": shallow,
    }
    root = storage.job_dir(old)
    assert not (root / "mix").exists() and not (root / "tts" / "tmp").exists()
    assert not (root / "audio" / "source_44k.wav").exists() and (root / "audio" / "source_16k.wav").exists()
    assert (root / "tts" / "1.wav").exists() and (root / "stems").exists() and (root / "refs").exists()
    assert not storage.output_dir(old, 1).exists() and storage.output_dir(old, 2).exists()
    with session_scope() as db:
        runs = list(db.scalars(select(Output.run_no).where(Output.job_id == old)))
        assert runs == [2]
        job = db.get(Job, old)
        assert job is not None and job.archived is False
        logs = list(db.scalars(select(AdminAuditLog).where(AdminAuditLog.action == "system.cleanup")))
        assert len(logs) == 1
        assert logs[0].after == {
            "older_than_days": 30,
            "archive": False,
            "jobs": 1,
            "archived_jobs": 0,
            "freed_bytes": shallow,
        }


def test_cleanup_archive_deep(
    client: TestClient,
    api_key_headers: dict[str, str],
    make_user: Callable[..., Any],
    make_job: Callable[..., str],
) -> None:
    owner = make_user()
    old = _old_job(make_job, owner, status="failed", days=20)
    deep = 1000 + 300 + 100 + 200 + 400 + 500 + 10  # tts gồm cả tts/tmp
    body = client.post(
        "/api/v1/system/cleanup", json={"older_than_days": 14, "archive": True}, headers=api_key_headers
    ).json()
    assert body["freed_bytes"] == deep and body["archived_jobs"] == 0 and body["jobs"] == 1
    body = client.post(
        "/api/v1/system/cleanup",
        json={"older_than_days": 14, "archive": True, "dry_run": False},
        headers=api_key_headers,
    ).json()
    assert body == {
        "dry_run": False,
        "older_than_days": 14,
        "archive": True,
        "jobs": 1,
        "archived_jobs": 1,
        "freed_bytes": deep,
    }
    root = storage.job_dir(old)
    for sub in ("stems", "tts", "refs", "mix"):
        assert not (root / sub).exists()
    with session_scope() as db:
        assert db.get(Job, old).archived is True  # type: ignore[union-attr]
    # Job đã lưu trữ không bị xét lại khi dọn sâu.
    body = client.post(
        "/api/v1/system/cleanup",
        json={"older_than_days": 14, "archive": True, "dry_run": False},
        headers=api_key_headers,
    ).json()
    assert body["jobs"] == 0 and body["archived_jobs"] == 0


def test_cleanup_validation(client: TestClient, api_key_headers: dict[str, str]) -> None:
    for body in ({"older_than_days": 0}, {"archive": "true"}, {"dry_run": 1}):
        response = client.post("/api/v1/system/cleanup", json=body, headers=api_key_headers)
        assert response.status_code == 400 and response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_run_cleanup_rejects_small_days(db: Any) -> None:
    from app.core.cleanup import run_cleanup

    with pytest.raises(ValueError):
        run_cleanup(0, True, False, db=db)
