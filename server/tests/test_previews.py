"""Bản xem trước 480p cho job cũ: python -m app.core.previews và jobfile_sync.sync_previews."""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest
from sqlalchemy import select

from app.core import jobfile_sync as sync
from app.core import previews, storage
from app.db.models import Job, Output
from app.db.session import session_scope
from tests.conftest import Account

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="cần ffmpeg")


@pytest.fixture(scope="module")
def hd_video(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("previews") / "hd.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=25:duration=2",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
            str(path),
        ],
        check=True,
        timeout=60,
    )  # fmt: skip
    return path


def _probe(path: Path) -> dict[str, object]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    data: dict[str, object] = json.loads(out)
    return data


def _completed_job(make_job: Callable[..., str], owner: Account, video: Path) -> str:
    job_id = make_job(owner, status="completed", title="phim_cu", run_no=1, duration=2.0)
    shutil.copyfile(video, storage.input_source_path(job_id, "mp4"))
    dubbed = storage.output_video_path(job_id, 1)
    dubbed.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(video, dubbed)
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job is not None
        job.has_video = True
        job.media_info = {"audio": {"source_16k": "audio/source_16k.wav", "thumbnail": None}}
        db.add(
            Output(
                job_id=job_id,
                run_no=1,
                kind="video",
                path=storage.output_video_rel(1),
                tts_adapter="indextts25_vi",
                mime="video/mp4",
                size_bytes=dubbed.stat().st_size,
            )
        )
    return job_id


def _rows(job_id: str) -> dict[tuple[str, int], Output]:
    with session_scope() as db:
        rows = db.scalars(select(Output).where(Output.job_id == job_id)).all()
        for row in rows:
            db.expunge(row)
    return {(row.kind, row.run_no): row for row in rows}


def test_backfill_creates_previews_and_db_rows(
    make_job: Callable[..., str], make_user: Callable[..., Account], hd_video: Path
) -> None:
    owner = make_user("tuannd@example.com")
    job_id = _completed_job(make_job, owner, hd_video)
    lines = previews.backfill_job(job_id)
    assert any("source_preview.mp4" in line and "giây" in line for line in lines), lines
    assert any(line.startswith(f"{job_id}: r1/preview.mp4") for line in lines), lines
    for path in (storage.source_preview_path(job_id), storage.output_preview_path(job_id, 1)):
        info = _probe(path)
        video = next(s for s in info["streams"] if s["codec_type"] == "video")  # type: ignore[union-attr,index]
        assert (video["width"], video["height"]) == (854, 480)  # type: ignore[index]
    rows = _rows(job_id)
    preview = rows[("preview", 1)]
    assert preview.path == "output/r1/preview.mp4" and preview.tts_adapter == "indextts25_vi"
    assert (
        preview.mime == "video/mp4"
        and preview.size_bytes == storage.output_preview_path(job_id, 1).stat().st_size
    )
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job is not None and job.media_info is not None
        assert job.media_info["audio"] == {
            "source_16k": "audio/source_16k.wav",
            "thumbnail": None,
            "source_preview": "input/source_preview.mp4",
        }
        # job.json xuất cho khâu sau mang audio.source_preview và vẫn hợp lệ theo schema
        doc = sync.build_job_document(db, job, for_export=False)
        assert doc["audio"]["source_preview"] == "input/source_preview.mp4"

    # Chạy lại: file đã có thì giữ.
    mtime = storage.output_preview_path(job_id, 1).stat().st_mtime_ns
    again = previews.backfill_job(job_id)
    assert any("đã có" in line for line in again)
    assert storage.output_preview_path(job_id, 1).stat().st_mtime_ns == mtime

    # File bản xem trước bị xoá: đồng bộ bỏ dòng preview và source_preview.
    storage.output_preview_path(job_id, 1).unlink()
    storage.source_preview_path(job_id).unlink()
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job is not None
        assert sync.sync_previews(db, job) == {"preview_runs": [], "source_preview": False}
        assert (job.media_info or {})["audio"]["source_preview"] is None
    assert ("preview", 1) not in _rows(job_id) and ("video", 1) in _rows(job_id)


def test_backfill_cli_by_owner_skips_running_and_dry_run(
    make_job: Callable[..., str],
    make_user: Callable[..., Account],
    hd_video: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    owner = make_user("tuannd@example.com")
    done = _completed_job(make_job, owner, hd_video)
    running = make_job(owner, status="running")
    other = _completed_job(make_job, make_user(), hd_video)
    assert previews.main(["--owner", "TuanND@example.com", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert f"{done}: source_preview.mp4: sẽ tạo" in out and f"{running}: đang running, bỏ qua" in out
    assert other not in out and not storage.source_preview_path(done).exists()

    assert previews.main(["--owner", "tuannd@example.com"]) == 0
    out = capsys.readouterr().out
    assert "Xong 2/2 job." in out
    assert storage.source_preview_path(done).is_file() and storage.output_preview_path(done, 1).is_file()
    assert ("preview", 1) in _rows(done) and ("preview", 1) not in _rows(other)
    assert not storage.source_preview_path(other).exists()
