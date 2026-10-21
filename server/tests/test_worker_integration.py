"""Tích hợp: API + worker Celery thật (tiến trình con `python -m app.worker`) + Redis + PostgreSQL (dev).

Một video tổng hợp ngắn (hai giọng giả, nhạc nền) đi trọn đường của hệ thống (Thiết kế hệ thống, Một job đi
qua hệ thống): POST /jobs -> extract (ffmpeg thật, hàng cpu) -> separate, asr, diarize (mock, hàng gpu) ->
awaiting_speakers -> POST speakers/confirm (task address_suggest ở hàng gpu_interactive) -> POST
address-matrix/approve -> translate -> tts (lồng sẵn, docs/adr/1007) -> awaiting_review -> POST approve ->
tts -> mix (ffmpeg thật) ->
completed; rồi một task synthesize lẻ; cuối cùng huỷ một job thứ hai giữa chừng. Kiểm trạng thái CSDL (khâu
done kèm worker_id, adapter, elapsed_sec), sự kiện trên Redis Stream (stage.started/progress/completed,
task.updated, job.status, credit.updated), heartbeat và capabilities do worker ghi, file output, credit hoàn
khi huỷ.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core import storage
from app.core.heartbeat import read_gpu_capabilities, read_worker_status
from app.db.models import Job, JobStage
from app.db.session import session_scope
from app.settings import get_settings

SERVER_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = SERVER_DIR.parent
DUBCORE_TESTS = REPO_ROOT / "dubcore" / "tests"

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="cần ffmpeg cho extract và mix"
)


def _media_builder() -> Any:
    if str(DUBCORE_TESTS) not in sys.path:
        sys.path.insert(0, str(DUBCORE_TESTS))
    import media_builder

    return media_builder


@pytest.fixture
def dialogue_video(tmp_path: Path) -> Path:
    mb = _media_builder()
    lines = [
        mb.Line(start=0.5, duration=1.8, f0=140.0, speaker="A"),
        mb.Line(start=2.9, duration=1.6, f0=220.0, speaker="B"),
        mb.Line(start=5.1, duration=1.7, f0=140.0, speaker="A"),
    ]
    wav = mb.write_wav(tmp_path / "thoai.wav", mb.dialogue(lines, 7.5))
    return mb.make_video(tmp_path / "phim_thu.mp4", 7.5, wav)


# Tên node riêng cho mỗi phiên pytest: worker mồ côi của phiên khác (nếu có) không bị nhầm là worker này.
WORKER_ID = f"gpu@test-integration-{os.getpid()}"


@pytest.fixture
def worker(
    client: TestClient, data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[subprocess.Popen[bytes]]:
    """Worker Celery thật, một tiến trình (pool solo) nghe cả ba hàng đợi."""
    monkeypatch.setenv("DISK_MIN_FREE_GB", "0.001")
    get_settings.cache_clear()
    env = dict(os.environ)
    env.update({"DUB_DATA_DIR": str(data_dir), "DUB_PROFILE": "dev", "PYTHONUNBUFFERED": "1"})
    log = open(tmp_path / "worker.log", "wb")  # noqa: SIM115
    process = subprocess.Popen(  # noqa: S603
        [
            sys.executable,
            "-m",
            "app.worker",
            "--queues",
            "cpu,gpu_interactive,gpu",
            "--pool",
            "solo",
            "--hostname",
            WORKER_ID,
            "--loglevel",
            "INFO",
            # pytest bị giết (timeout, Ctrl-C hai lần) thì worker tự tắt, không thành worker mồ côi.
            "--parent-pid",
            str(os.getpid()),
        ],
        cwd=str(SERVER_DIR),
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    try:
        wait_for(
            lambda: read_worker_status("gpu").online and read_gpu_capabilities() is not None,
            120,
            "worker GPU ghi heartbeat và capabilities",
            process,
            tmp_path,
        )
        yield process
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
        log.close()


def wait_for(
    predicate: Callable[[], Any],
    timeout: float,
    what: str,
    process: subprocess.Popen[bytes] | None = None,
    log_dir: Path | None = None,
) -> Any:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        if process is not None and process.poll() is not None:
            break
        time.sleep(0.3)
    tail = ""
    if log_dir is not None and (log_dir / "worker.log").exists():
        tail = (log_dir / "worker.log").read_text(encoding="utf-8", errors="replace")[-4000:]
    raise AssertionError(f"Hết thời gian chờ: {what}\n{tail}")


def job_status(client: TestClient, job_id: str) -> str:
    return str(client.get(f"/api/v1/jobs/{job_id}").json()["status"])


def stream(redis_client: Any, job_id: str) -> list[tuple[str, dict[str, Any]]]:
    return [(f["event"], json.loads(f["data"])) for _id, f in redis_client.xrange(f"events:{job_id}")]


def test_full_pipeline_with_real_worker(
    client: TestClient,
    redis_client: Any,
    make_user: Callable[..., Any],
    login_user: Callable[..., str],
    dialogue_video: Path,
    worker: subprocess.Popen[bytes],
    tmp_path: Path,
) -> None:
    caps = read_gpu_capabilities()
    # adapter TTS mặc định (ADR 0992) chạy mock ở profile dev nên luôn sẵn sàng
    assert caps is not None and any(
        item["name"] == "indextts25_vi" and item["available"] for item in caps["tts"]
    )

    owner = make_user(balance=50)
    login_user(client, owner)
    with dialogue_video.open("rb") as handle:
        response = client.post(
            "/api/v1/jobs",
            data={"options": json.dumps({"source_lang": "en"})},
            files={"file": ("phim_thu.mp4", handle.read(), "video/mp4")},
        )
    assert response.status_code == 201, response.text
    job_id = response.json()["id"]

    def reached(status: str) -> Callable[[], bool]:
        def check() -> bool:
            current = job_status(client, job_id)
            assert current != "failed", client.get(f"/api/v1/jobs/{job_id}").json()
            return current == status

        return check

    # extract -> separate -> asr -> diarize, rồi dừng chờ xác nhận nhân vật.
    wait_for(reached("awaiting_speakers"), 240, "job tới awaiting_speakers", worker, tmp_path)
    speakers = client.get(f"/api/v1/jobs/{job_id}/speakers").json()["items"]
    assert speakers, "diarize mock phải tạo nhân vật"
    segments = client.get(f"/api/v1/jobs/{job_id}/segments").json()["items"]
    assert segments and all(seg["text"] for seg in segments)

    # Xác nhận nhân vật: task address_suggest chạy ở hàng gpu_interactive.
    response = client.post(f"/api/v1/jobs/{job_id}/speakers/confirm", json={"speakers": []})
    assert response.status_code == 202, response.text

    def matrix_ready() -> dict[str, Any] | None:
        matrix = client.get(f"/api/v1/jobs/{job_id}/address-matrix").json()
        return matrix if matrix.get("status") == "ready" else None

    matrix = wait_for(matrix_ready, 180, "ma trận xưng hô sẵn sàng", worker, tmp_path)
    response = client.post(
        f"/api/v1/jobs/{job_id}/address-matrix/approve", json={"version": matrix["version"]}
    )
    assert response.status_code in (200, 202), response.text

    # translate xong thì lồng tiếng sẵn (tts) rồi mới chờ duyệt phụ đề (docs/adr/1007).
    wait_for(reached("awaiting_review"), 240, "job tới awaiting_review", worker, tmp_path)
    segments = client.get(f"/api/v1/jobs/{job_id}/segments").json()["items"]
    assert all(seg["vi"] for seg in segments)
    assert all(seg["tts"] and seg["tts"]["status"] == "done" for seg in segments)
    response = client.post(f"/api/v1/jobs/{job_id}/approve", json={})
    assert response.status_code in (200, 202), response.text

    # tts (chỉ câu đã sửa, ở đây không có) -> mix -> completed.
    wait_for(reached("completed"), 300, "job hoàn tất", worker, tmp_path)
    job = client.get(f"/api/v1/jobs/{job_id}").json()
    assert job["progress"] == 1.0

    with session_scope() as db:
        rows = {row.stage: row for row in db.scalars(select(JobStage).where(JobStage.job_id == job_id))}
        for name, row in rows.items():
            assert row.status == "done", (name, row.status, row.error)
            assert row.worker_id == WORKER_ID, name
            assert row.elapsed_sec is not None and row.elapsed_sec >= 0, name
            assert row.profile == "dev" and row.adapter, name
            assert row.config and row.config["degraded"] is False, name
        assert rows["extract"].adapter == "ffmpeg_extract" and rows["mix"].adapter == "ffmpeg_mix"
        assert rows["tts"].adapter == "mock"
        db_job = db.get(Job, job_id)
        assert db_job is not None and db_job.status == "completed" and db_job.finished_at is not None

    outputs = client.get(f"/api/v1/jobs/{job_id}/outputs").json()
    kinds = {item["kind"] for item in outputs["items"]}
    assert "video" in kinds
    assert storage.output_dir(job_id, 1).is_dir()
    for stage in ("extract", "separate", "asr", "diarize", "translate", "tts", "mix"):
        assert storage.stage_log_path(job_id, stage).exists(), stage

    # Sự kiện phát sau commit: CSDL có thể đã completed trước khi job.status completed vào stream.
    def completed_event() -> list[tuple[str, dict[str, Any]]] | None:
        items = stream(redis_client, job_id)
        done = any(k == "job.status" and d["status"] == "completed" for k, d in items)
        return items if done else None

    events = wait_for(completed_event, 30, "sự kiện job.status completed", worker, tmp_path)
    kinds_seen = [kind for kind, _ in events]
    started = [d["stage"] for k, d in events if k == "stage.started"]
    completed = [d["stage"] for k, d in events if k == "stage.completed"]
    expected = ["extract", "separate", "asr", "diarize", "translate", "tts", "tts", "mix"]
    assert started == expected and completed == expected
    assert "stage.progress" in kinds_seen
    gpu_started = {d["stage"]: d for k, d in events if k == "stage.started"}
    assert gpu_started["asr"]["message"] == "Đang nạp model, khoảng 30 giây"
    assert gpu_started["extract"]["message"] is None
    statuses = [d["status"] for k, d in events if k == "job.status"]
    for status in ("running", "awaiting_speakers", "queued", "awaiting_review", "completed"):
        assert status in statuses, statuses
    assert statuses[-1] == "completed"
    suggest = [d for k, d in events if k == "task.updated" and d["action"] == "address_suggest"]
    assert [d["status"] for d in suggest][-2:] == ["running", "done"]
    assert suggest[-1]["result"]["version"] >= 1
    assert "credit.updated" in kinds_seen

    # Task lẻ synthesize sau khi đã có kết quả: chạy ở gpu_interactive, segment.updated rồi task.updated.
    seg_id = segments[0]["id"]
    response = client.post(f"/api/v1/jobs/{job_id}/segments/{seg_id}/synthesize")
    assert response.status_code == 202, response.text
    task_id = response.json()["task_id"]

    def task_done() -> dict[str, Any] | None:
        body = client.get(f"/api/v1/tasks/{task_id}").json()
        assert body["status"] != "failed", body
        return body if body["status"] == "done" else None

    task = wait_for(task_done, 120, "task synthesize xong", worker, tmp_path)
    assert task["result"]["audio_url"] == f"/api/v1/jobs/{job_id}/segments/{seg_id}/audio?kind=tts"
    assert task["result"]["duration"] > 0

    # task.updated done phát sau commit: chờ nó vào stream rồi mới kiểm thứ tự.
    def task_done_event() -> list[tuple[str, dict[str, Any]]] | None:
        items = stream(redis_client, job_id)
        done = any(
            k == "task.updated" and d.get("task_id") == task_id and d.get("status") == "done"
            for k, d in items
        )
        return items if done else None

    events = wait_for(task_done_event, 30, "sự kiện task.updated done", worker, tmp_path)
    order = [(k, d.get("task_id")) for k, d in events if d.get("task_id") == task_id]
    assert ("segment.updated", task_id) in order
    assert order[-1] == ("task.updated", task_id)
    assert client.get(f"/api/v1/jobs/{job_id}").json()["outputs_stale"] is True

    status = read_worker_status("gpu")
    assert status.online and status.data["worker_id"] == WORKER_ID
    # Một tiến trình nghe cả ba hàng: ghi heartbeat cho cả worker GPU lẫn worker CPU (ADR 0869).
    cpu_status = read_worker_status("cpu")
    assert cpu_status.online and cpu_status.data["worker_id"] == WORKER_ID
    assert cpu_status.data["boot_id"] == status.data["boot_id"]

    # Huỷ job thứ hai giữa chừng: khâu đang chạy thì runner dừng tiến trình con (202), khâu chưa được nhận thì
    # huỷ ngay (200); cả hai đường đều kết thúc cancelled, không khâu nào kẹt running, credit giữ được hoàn.
    before = client.get("/api/v1/credits/balance").json()
    with dialogue_video.open("rb") as handle:
        response = client.post(
            "/api/v1/jobs",
            data={"options": json.dumps({"source_lang": "en"})},
            files={"file": ("phim_huy.mp4", handle.read(), "video/mp4")},
        )
    assert response.status_code == 201, response.text
    second = response.json()["id"]
    assert client.get("/api/v1/credits/balance").json()["held"] > 0

    def started() -> bool:
        current = job_status(client, second)
        assert current not in ("failed", "completed", "cancelled"), current
        return current in ("running", "awaiting_speakers")

    wait_for(started, 120, "job thứ hai bắt đầu chạy", worker, tmp_path)
    response = client.post(f"/api/v1/jobs/{second}/cancel")
    assert response.status_code in (200, 202), response.text
    wait_for(lambda: job_status(client, second) == "cancelled", 90, "job thứ hai bị huỷ", worker, tmp_path)
    with session_scope() as db:
        rows = list(db.scalars(select(JobStage).where(JobStage.job_id == second)))
        assert all(row.status != "running" for row in rows), [(r.stage, r.status) for r in rows]
        cancelled = db.get(Job, second)
        assert cancelled is not None and cancelled.cancel_requested is False
    after = client.get("/api/v1/credits/balance").json()
    assert after["balance"] == before["balance"] and after["held"] == 0

    def released() -> bool:
        items = stream(redis_client, second)
        return any(kind == "credit.updated" and data["status"] == "released" for kind, data in items)

    wait_for(released, 30, "sự kiện credit.updated released của job bị huỷ", worker, tmp_path)
