"""Đường dẫn trong /data suy từ ID, ghi nguyên tử, kiểm chỗ trống."""

from __future__ import annotations

import json
from collections import namedtuple
from pathlib import Path

import pytest

from app.core import storage
from app.errors import ApiError
from app.settings import GIB

DiskUsage = namedtuple("DiskUsage", "total used free")
JOB = "job_7k2m9qxa"


def test_job_paths(data_dir: Path) -> None:
    root = data_dir.resolve() / "jobs" / JOB
    assert storage.job_dir(JOB) == root
    assert storage.job_json_path(JOB) == root / "job.json"
    assert storage.input_source_path(JOB, "mkv") == root / "input" / "source.mkv"
    assert storage.input_source_rel("mp4") == "input/source.mp4"
    assert storage.audio_source_16k_path(JOB) == root / "audio" / "source_16k.wav"
    assert storage.audio_source_44k_path(JOB) == root / "audio" / "source_44k.wav"
    assert storage.thumbnail_path(JOB) == root / "audio" / "thumbnail.jpg"
    assert storage.stems_vocals_path(JOB) == root / "stems" / "vocals.wav"
    assert storage.stems_bgm_path(JOB) == root / "stems" / "bgm.wav"
    assert storage.ref_audio_rel("SPK_0") == "refs/SPK_0.wav"
    assert storage.ref_audio_path(JOB, "SPK_2") == root / "refs" / "SPK_2.wav"
    assert storage.ref_line_path(JOB, 12) == root / "refs" / "lines" / "12.wav"
    assert storage.tts_audio_rel(12) == "tts/12.wav"
    assert storage.tts_audio_path(JOB, 12) == root / "tts" / "12.wav"
    assert storage.job_preview_path(JOB, "task_9w3c5h7e") == root / "tts" / "tmp" / "task_9w3c5h7e.wav"
    assert storage.mix_dir(JOB) == root / "mix"
    assert storage.output_video_rel(2) == "output/r2/dubbed.mp4"
    assert storage.output_dubbed_audio_rel(2) == "output/r2/vi_audio.wav"
    assert storage.output_video_path(JOB, 1) == root / "output" / "r1" / "dubbed.mp4"
    assert storage.stage_log_path(JOB, "tts") == root / "logs" / "tts.log"


def test_library_and_eval_paths(data_dir: Path) -> None:
    base = data_dir.resolve()
    assert storage.voice_audio_rel("voice_3h8d1x7k") == "voices/voice_3h8d1x7k.wav"
    assert storage.voice_audio_path("voice_3h8d1x7k") == base / "voices" / "voice_3h8d1x7k.wav"
    assert storage.voice_preview_path("task_9w3c5h7e") == base / "voices" / "tmp" / "task_9w3c5h7e.wav"
    assert storage.preview_task_file_path("task_9w3c5h7e") == base / "voices" / "tmp" / "task_9w3c5h7e.json"
    set_dir = base / "eval" / "mos" / "set_4m8q2x7c"
    assert storage.mos_item_audio_path("set_4m8q2x7c", "mi_q7w2k9ze") == set_dir / "mi_q7w2k9ze.wav"
    assert storage.mos_item_reference_path("set_4m8q2x7c", "mi_q7w2k9ze") == set_dir / "mi_q7w2k9ze_ref.wav"
    assert storage.mos_item_video_path("set_4m8q2x7c", "mi_q7w2k9ze") == set_dir / "mi_q7w2k9ze.mp4"
    assert storage.bench_suite_dir("tts_vi_v1") == base / "eval" / "bench" / "tts_vi_v1"
    assert storage.bench_run_dir("tts_vi_v1_20261106") == base / "eval" / "runs" / "tts_vi_v1_20261106"
    assert storage.sample_dir("sample_zh_01") == base / "samples" / "sample_zh_01"
    assert storage.trace_job_stage_path(JOB, "translate") == base / "traces" / "jobs" / JOB / "translate.json"
    assert storage.trace_api_path("test_approve_address_matrix") == (
        base / "traces" / "api" / "test_approve_address_matrix.json"
    )
    assert storage.models_dir() == base / "models"


@pytest.mark.parametrize(
    "call",
    [
        lambda: storage.job_dir("../etc"),
        lambda: storage.job_dir("job_7K2M9QXA"),
        lambda: storage.input_source_path(JOB, "avi"),
        lambda: storage.ref_audio_path(JOB, "../../x"),
        lambda: storage.ref_audio_path(JOB, "spk_0"),
        lambda: storage.tts_audio_path(JOB, 0),
        lambda: storage.output_dir(JOB, -1),
        lambda: storage.voice_audio_path("voice_../../a"),
        lambda: storage.stage_log_path(JOB, "upload"),
        lambda: storage.bench_suite_dir("../runs"),
        lambda: storage.sample_dir("a/b"),
        lambda: storage.mos_item_audio_path("set_4m8q2x7c", "mi_../x"),
    ],
)
def test_invalid_inputs_never_build_paths(call: object) -> None:
    with pytest.raises(ValueError):
        call()  # type: ignore[operator]


def test_resolve_relative_paths(data_dir: Path) -> None:
    storage.ensure_job_dirs(JOB)
    assert storage.resolve_in_job(JOB, "tts/12.wav") == storage.tts_audio_path(JOB, 12)
    assert storage.rel_to_job(JOB, storage.tts_audio_path(JOB, 12)) == "tts/12.wav"
    for bad in ["../job_00000000/job.json", "/etc/passwd", "tts/../../x", ""]:
        with pytest.raises(ValueError):
            storage.resolve_in_job(JOB, bad)
    assert storage.resolve_in_data("voices/voice_3h8d1x7k.wav") == storage.voice_audio_path("voice_3h8d1x7k")
    assert storage.rel_to_data(storage.voice_audio_path("voice_3h8d1x7k")) == "voices/voice_3h8d1x7k.wav"
    with pytest.raises(ValueError):
        storage.resolve_in_data("../outside")


def test_ensure_and_remove_job_dirs(data_dir: Path) -> None:
    root = storage.ensure_job_dirs(JOB)
    for sub in storage.JOB_SUBDIRS:
        assert (root / sub).is_dir()
    storage.atomic_write_bytes(storage.tts_audio_path(JOB, 1), b"x" * 100)
    assert storage.dir_size_bytes(root) == 100
    storage.remove_job_dir(JOB)
    assert not root.exists()
    storage.remove_job_dir(JOB)  # không có thì bỏ qua


def test_atomic_writes(data_dir: Path) -> None:
    target = storage.job_json_path(JOB)
    storage.atomic_write_json(target, {"title": "Phim mẫu 01", "segments": []})
    assert json.loads(target.read_text(encoding="utf-8")) == {"title": "Phim mẫu 01", "segments": []}
    assert "Phim mẫu 01" in target.read_text(encoding="utf-8")  # không escape tiếng Việt
    assert not storage.part_path(target).exists()

    with pytest.raises(RuntimeError), storage.atomic_open(target, "w") as handle:
        handle.write("dở dang")
        raise RuntimeError("huỷ giữa chừng")
    assert json.loads(target.read_text(encoding="utf-8"))["title"] == "Phim mẫu 01"
    assert not storage.part_path(target).exists()
    with pytest.raises(ValueError):
        storage.atomic_open(target, "a").__enter__()


def test_require_free_disk(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(storage.shutil, "disk_usage", lambda _p: DiskUsage(500 * GIB, 490 * GIB, 10 * GIB))
    with pytest.raises(ApiError) as info:
        storage.require_free_disk()
    assert info.value.code == "DISK_FULL"
    assert info.value.status_code == 507
    monkeypatch.setattr(storage.shutil, "disk_usage", lambda _p: DiskUsage(500 * GIB, 400 * GIB, 100 * GIB))
    storage.require_free_disk()
    assert storage.disk_free_bytes() == 100 * GIB
