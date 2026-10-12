"""GET /internal/jobs/{job_id}/bundle và POST /internal/jobs/{job_id}/results (chế độ zip theo lô; ADR
0644, 0865). jobfile_sync.export_job_json và orchestrator.on_stage_finished được thay bằng bản giả ghi lại lời
gọi."""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.core import storage
from app.db.models import Job, JobStage, Speaker, Voice
from app.db.session import session_scope
from app.settings import get_settings


@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[Any]]:
    from app.core import jobfile_sync, orchestrator

    calls: dict[str, list[Any]] = {"export": [], "finished": []}

    def export_job_json(
        db: Any, job_id: str, stage: Any, *, force: bool = False, task_params: Any = None
    ) -> Path:
        calls["export"].append((job_id, stage, force))
        path = storage.job_json_path(job_id)
        storage.atomic_write_json(
            path,
            {
                "video": "input/source.mp4",
                "options": {"tts": {"adapter": "indextts25_vi"}},
                "segments": [],
                "speakers": {},
            },
        )
        return path

    def on_stage_finished(job_id: str, stage: Any, ok: bool, error: Any, *, stats: Any = None) -> None:
        calls["finished"].append((job_id, str(stage), ok, stats.profile if stats else None))
        with session_scope() as db:
            db.execute(
                update(JobStage)
                .where(JobStage.job_id == job_id, JobStage.stage == str(stage))
                .values(status="done", progress=1)
            )
            if str(stage) == "diarize":
                db.execute(
                    update(Job).where(Job.id == job_id).values(status="awaiting_speakers", current_stage=None)
                )

    monkeypatch.setattr(jobfile_sync, "export_job_json", export_job_json)
    monkeypatch.setattr(orchestrator, "on_stage_finished", on_stage_finished)
    return calls


@pytest.fixture
def batch_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GPU_MODE", "batch")
    get_settings.cache_clear()


def test_internal_requires_admin(
    client: TestClient, make_user: Callable[..., Any], login_user: Callable[..., str]
) -> None:
    assert client.get("/internal/jobs/job_7k2m9qxa/bundle").status_code == 401
    login_user(client, make_user())
    assert client.get("/internal/jobs/job_7k2m9qxa/bundle").status_code in (401, 403)
    response = client.post("/internal/jobs/job_7k2m9qxa/results", files={"file": ("r.zip", b"x")})
    assert response.status_code in (401, 403)


def test_bundle_contents(
    client: TestClient,
    api_key_headers: dict[str, str],
    make_user: Callable[..., Any],
    make_job: Callable[..., str],
    fakes: dict[str, list[Any]],
) -> None:
    owner = make_user()
    job_id = make_job(owner, status="running", current_stage="separate", stages={"extract": "done"})
    root = storage.job_dir(job_id)
    (root / "audio" / "source_16k.wav").write_bytes(b"a" * 10)
    (root / "stems").mkdir(exist_ok=True)
    (root / "stems" / "vocals.wav").write_bytes(b"v")
    (root / "output" / "r1").mkdir(parents=True, exist_ok=True)
    (root / "output" / "r1" / "video.mp4").write_bytes(b"o")
    (root / "logs" / "extract.log").write_text("log", encoding="utf-8")
    voice_path = storage.voice_audio_path("voice_3h8d1x7k")
    voice_path.parent.mkdir(parents=True, exist_ok=True)
    voice_path.write_bytes(b"giong")
    with session_scope() as db:
        db.add(
            Voice(
                id="voice_3h8d1x7k",
                owner_id=owner.id,
                name="Giọng",
                audio_path="voices/voice_3h8d1x7k.wav",
                duration=8.0,
                source_type="upload",
                consent_note="Giọng của tôi",
            )
        )
        db.flush()
        db.add(
            Speaker(
                job_id=job_id,
                label="SPK_0",
                name="Nhân vật 1",
                voice_mode="voice",
                voice_id="voice_3h8d1x7k",
                ref_audio="refs/SPK_0.wav",
                ref_spans=[],
                ref_duration=0.0,
                ref_source="auto",
            )
        )
    response = client.get(f"/internal/jobs/{job_id}/bundle", headers=api_key_headers)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert f'filename="{job_id}.zip"' in response.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        names = set(archive.namelist())
        document = json.loads(archive.read("job.json"))
    assert names == {"job.json", "audio/source_16k.wav", "stems/vocals.wav", "voices/voice_3h8d1x7k.wav"}
    assert document["paths"]["voices_dir"] == "voices"
    assert fakes["export"] == [(job_id, "separate", True)]
    assert not list((storage.jobs_dir() / ".bundles").glob("*.zip"))  # file tạm đã xoá


def test_bundle_errors(
    client: TestClient,
    api_key_headers: dict[str, str],
    make_user: Callable[..., Any],
    make_job: Callable[..., str],
    fakes: dict[str, list[Any]],
) -> None:
    assert client.get("/internal/jobs/job_zzzzzzzz/bundle", headers=api_key_headers).status_code == 404
    assert client.get("/internal/jobs/khong-hop-le/bundle", headers=api_key_headers).status_code == 404
    job_id = make_job(make_user(), status="completed", archived=True)
    response = client.get(f"/internal/jobs/{job_id}/bundle", headers=api_key_headers)
    assert response.status_code == 409 and response.json()["error"]["code"] == "JOB_ARCHIVED"


def test_bundle_prunes_stale_temp_zips(
    client: TestClient,
    api_key_headers: dict[str, str],
    make_user: Callable[..., Any],
    make_job: Callable[..., str],
    fakes: dict[str, list[Any]],
) -> None:
    """Zip tạm còn sót (client ngắt giữa chừng) bị dọn ở lần tải bundle sau; zip mới thì giữ."""
    import os
    import time

    from app.routers import internal

    directory = internal.bundles_dir()
    directory.mkdir(parents=True, exist_ok=True)
    stale = directory / "job_aaaaaaaa-cu.zip"
    stale.write_bytes(b"x")
    old = time.time() - internal.BUNDLE_TTL_SEC - 60
    os.utime(stale, (old, old))
    recent = directory / "job_bbbbbbbb-moi.zip"
    recent.write_bytes(b"y")
    job_id = make_job(make_user(), status="running", current_stage="separate", stages={"extract": "done"})
    assert client.get(f"/internal/jobs/{job_id}/bundle", headers=api_key_headers).status_code == 200
    assert not stale.exists() and recent.exists()


def _zip(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def _job_json(job_id: str, **extra: Any) -> bytes:
    doc = {"job_id": job_id, "video": "input/source.mp4", "segments": [], "speakers": {}, **extra}
    return json.dumps(doc).encode()


def test_results_imports_gpu_stages_until_pause(
    client: TestClient,
    api_key_headers: dict[str, str],
    make_user: Callable[..., Any],
    make_job: Callable[..., str],
    fakes: dict[str, list[Any]],
    batch_mode: None,
) -> None:
    job_id = make_job(make_user(), status="running", current_stage="separate", stages={"extract": "done"})
    segments = [
        {"id": 1, "start": 0.5, "end": 2.0, "text": "Hello there", "speaker": "SPK_0"},
        {"id": 2, "start": 2.5, "end": 4.0, "text": "How are you", "speaker": "SPK_1"},
    ]
    payload = _zip(
        {
            "job.json": _job_json(
                job_id,
                segments=segments,
                speakers={"SPK_0": {"voice_mode": "clone"}, "SPK_1": {"voice_mode": "clone"}},
            ),
            "stems/vocals.wav": b"v",
            "stems/bgm.wav": b"b",
            "refs/SPK_0.wav": b"r",
        }
    )
    response = client.post(
        f"/internal/jobs/{job_id}/results",
        files={"file": ("ket_qua.zip", payload, "application/zip")},
        headers=api_key_headers,
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "job_id": job_id,
        "imported_stages": ["separate", "asr", "diarize"],
        "status": "awaiting_speakers",
        "next_stage": None,
    }
    assert [c[1] for c in fakes["finished"]] == ["separate", "asr", "diarize"]
    assert all(c[2] is True and c[3] == "batch" for c in fakes["finished"])
    root = storage.job_dir(job_id)
    assert (root / "stems" / "bgm.wav").read_bytes() == b"b" and (root / "refs" / "SPK_0.wav").exists()
    assert json.loads(storage.job_json_path(job_id).read_text())["segments"][0]["text"] == "Hello there"
    assert not list(root.glob(".results-*"))


def test_results_stops_at_stage_without_results(
    client: TestClient,
    api_key_headers: dict[str, str],
    make_user: Callable[..., Any],
    make_job: Callable[..., str],
    fakes: dict[str, list[Any]],
    batch_mode: None,
) -> None:
    job_id = make_job(make_user(), status="running", current_stage="separate", stages={"extract": "done"})
    payload = _zip({"job.json": _job_json(job_id), "stems/vocals.wav": b"v", "stems/bgm.wav": b"b"})
    body = client.post(
        f"/internal/jobs/{job_id}/results", files={"file": ("r.zip", payload)}, headers=api_key_headers
    ).json()
    assert body == {
        "job_id": job_id,
        "imported_stages": ["separate"],
        "status": "running",
        "next_stage": "asr",
    }


def test_results_errors(
    client: TestClient,
    api_key_headers: dict[str, str],
    make_user: Callable[..., Any],
    make_job: Callable[..., str],
    fakes: dict[str, list[Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = make_user()
    job_id = make_job(owner, status="running", current_stage="separate", stages={"extract": "done"})
    good = _zip({"job.json": _job_json(job_id)})

    def post(data: bytes, target: str = job_id) -> Any:
        return client.post(
            f"/internal/jobs/{target}/results", files={"file": ("r.zip", data)}, headers=api_key_headers
        )

    # GPU_MODE local: không nhận kết quả theo lô.
    response = post(good)
    assert response.status_code == 409 and response.json()["error"]["code"] == "JOB_BUSY"
    monkeypatch.setenv("GPU_MODE", "batch")
    get_settings.cache_clear()
    assert post(good, "job_zzzzzzzz").status_code == 404
    queued = make_job(owner, status="queued")
    assert post(good, queued).status_code == 409
    response = post(b"khong phai zip")
    assert response.status_code == 415 and response.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"
    for files in (
        {"job.json": _job_json(job_id), "../ngoai.wav": b"x"},
        {"job.json": _job_json(job_id), "input/source.mp4": b"x"},
        {"stems/bgm.wav": b"x"},
        {"job.json": b"{khong json"},
        {"job.json": json.dumps({"segments": []}).encode()},  # thiếu video
        {"job.json": _job_json("job_aaaaaaaa")},
    ):
        response = post(_zip(files))
        assert response.status_code == 400, files
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    monkeypatch.setenv("MAX_UPLOAD_MB", "0")
    get_settings.cache_clear()
    response = post(good)
    assert response.status_code == 413 and response.json()["error"]["code"] == "FILE_TOO_LARGE"
    assert fakes["finished"] == []
