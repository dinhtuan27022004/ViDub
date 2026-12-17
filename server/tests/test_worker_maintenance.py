"""Việc nền của worker (ADR 0869): xoá file nghe thử quá 24 giờ, đối soát sổ credit lúc khởi động."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app.core import storage
from app.core.cleanup import PREVIEW_TTL_SEC, sweep_preview_files
from app.worker import maintenance

OLD = PREVIEW_TTL_SEC + 3600  # tuổi file đã quá hạn (giây)


def _write(path: Path, data: bytes = b"RIFF0000", *, age: float = 0.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    stamp = time.time() - age
    os.utime(path, (stamp, stamp))
    return path


def test_sweep_preview_files_removes_only_expired_previews(data_dir: Path) -> None:
    voices_tmp = storage.voices_tmp_dir()
    old_wav = _write(voices_tmp / "task_9w3c5h7e.wav", b"x" * 100, age=OLD)
    old_json = _write(voices_tmp / "task_9w3c5h7e.json", b"{}", age=OLD)
    old_upload = _write(voices_tmp / "upload-0123456789abcdef.mp3", b"y" * 10, age=OLD)
    fresh_wav = _write(voices_tmp / "task_2b7q4c9k.wav", b"z", age=60)
    job_id = "job_7k2m9qxa"
    tts_tmp = storage.tts_tmp_dir(job_id)
    job_old_preview = _write(tts_tmp / "task_k2p9x4mz.wav", b"a" * 7, age=OLD)
    job_old_task_file = _write(tts_tmp / "task_k2p9x4mz.json", b"{}", age=OLD)
    job_fresh_preview = _write(tts_tmp / "task_r4d8w2nc.wav", b"b", age=10)
    # Bản sinh lần 1 của mức 1 nằm cùng thư mục: không phải file nghe thử nên giữ.
    first_pass = _write(tts_tmp / "12_pass1.wav", b"c", age=OLD)
    voice = _write(storage.voice_audio_path("voice_3h8d1x7k"), b"giong", age=OLD)
    final_tts = _write(storage.tts_audio_path(job_id, 12), b"tts", age=OLD)

    report = sweep_preview_files()
    assert report.files == 5
    assert report.freed_bytes == 100 + 2 + 10 + 7 + 2
    for gone in (old_wav, old_json, old_upload, job_old_preview, job_old_task_file):
        assert not gone.exists(), gone
    for kept in (fresh_wav, job_fresh_preview, first_pass, voice, final_tts):
        assert kept.exists(), kept
    # Gọi lại không còn gì để xoá; thư mục chưa có cũng không lỗi.
    assert sweep_preview_files().files == 0


def test_sweep_preview_files_without_directories(data_dir: Path) -> None:
    report = sweep_preview_files(now=time.time())
    assert report.files == 0 and report.freed_bytes == 0


def test_sweep_preview_files_custom_age(data_dir: Path) -> None:
    path = _write(storage.voices_tmp_dir() / "task_9w3c5h7e.wav", age=120)
    assert sweep_preview_files(3600).files == 0 and path.exists()
    assert sweep_preview_files(60).files == 1 and not path.exists()


def test_preview_sweep_thread_runs_now_and_stops(data_dir: Path) -> None:
    path = _write(storage.voices_tmp_dir() / "task_9w3c5h7e.wav", age=OLD)
    thread = maintenance.PreviewSweepThread(interval=3600)
    thread.start()
    deadline = time.monotonic() + 10
    while path.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    thread.stop()
    thread.join(timeout=5)
    assert not path.exists() and not thread.is_alive() and thread.daemon


def test_preview_sweep_thread_survives_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(max_age_sec: float) -> Any:
        raise OSError("ổ đĩa lỗi")

    monkeypatch.setattr(maintenance, "sweep_preview_files", boom)
    assert maintenance.PreviewSweepThread().sweep() is None


def test_check_credit_ledger_logs_mismatch(
    make_user: Callable[..., Any], caplog: pytest.LogCaptureFixture
) -> None:
    make_user(balance=0)
    with caplog.at_level(logging.INFO, logger="app.worker.maintenance"):
        assert maintenance.check_credit_ledger() == []
    assert "sổ credit khớp" in caplog.text
    caplog.clear()
    # Số dư không khớp tổng sổ (không có dòng sổ nào): đối soát báo, chỉ ghi log, không sửa.
    user = make_user(balance=7)
    with caplog.at_level(logging.WARNING, logger="app.worker.maintenance"):
        problems = maintenance.check_credit_ledger()
    assert [(p.kind, p.subject) for p in problems] == [("balance_mismatch", user.id)]
    assert "balance_mismatch" in caplog.text and "--fix" in caplog.text
    from app.db.models import User
    from app.db.session import session_scope

    with session_scope() as db:
        row = db.get(User, user.id)
        assert row is not None and row.balance == 7
