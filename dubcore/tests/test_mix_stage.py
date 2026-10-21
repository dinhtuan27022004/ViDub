"""Khâu mix (dubcore.mix.run): ghi outputs và tts của từng câu vào job.json, chạy qua dubcore.run."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import media_builder as mb
import pytest
import yaml

from dubcore.core import jobfile
from dubcore.core.progress import MemoryChannel
from dubcore.mix import run as mix_run
from dubcore.mix.stage import DurationRules, duration_rules, speedup_budget

pytestmark = pytest.mark.skipif(not mb.HAVE_FFMPEG, reason="cần ffmpeg và ffprobe")

DUR = 6.0


@pytest.fixture(scope="module")
def work(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    yield from mb.fast_tmpdir(tmp_path_factory.mktemp("mix_stage"))


def _job(work: Path, name: str, adapter: str = "f5tts_vi") -> Path:
    clips = {"tts/1.wav": mb.tts_clip(work / f"{name}_1.wav", 1.4, seed=1),     # khe 1,5 s: vừa
             "tts/2.wav": mb.tts_clip(work / f"{name}_2.wav", 2.6, seed=2),     # khe 1,5 s: tràn
             "tts/3.wav": mb.tts_clip(work / f"{name}_3.wav", 1.0, seed=3)}     # khe 1,0 s, tts đã tăng 1,2
    segs = [mb.tts_segment(1, 0.5, 2.0, "tts/1.wav", adapter=adapter),
            mb.tts_segment(2, 2.2, 3.7, "tts/2.wav", pre=1.0, adapter=adapter),
            mb.tts_segment(3, 4.5, 5.5, "tts/3.wav", pre=1.2, adapter=adapter)]
    segs[0]["tts"]["meta"] = {"stretch": 1.0}
    job_dir = mb.mix_job(work, name, duration=DUR, segments=segs, clips=clips)
    job = jobfile.load(job_dir)
    job["run"] = {"run_no": 2, "from_stage": "tts", "only_stale": True, "keep_manual_edits": True}
    job["run_no"] = 2
    jobfile.save(job_dir, job)
    return job_dir


def test_mix_stage_updates_job_json(work: Path, pipeline_cfg: dict[str, Any]) -> None:
    job_dir = _job(work, "stage")
    cfg = mb.build_stage_cfg(pipeline_cfg, "mix", job_dir)
    ch = MemoryChannel("mix")
    mix_run(job_dir, cfg, ch)
    job = jobfile.load(job_dir, validate=True)
    out = job["outputs"]
    assert out["run_no"] == 2 and out["tts_adapter"] == "f5tts_vi"
    assert out["video"] == "output/r2/dubbed.mp4" and out["dubbed_audio"] == "output/r2/vi_audio.wav"
    assert out["preview"] == "output/r2/preview.mp4" == jobfile.output_rel(2, jobfile.OUTPUT_PREVIEW)
    mb.assert_preview(job_dir / out["preview"], job_dir / out["video"], height=240)
    assert out["loudness_lufs"] == pytest.approx(-16.0, abs=1.0)
    assert (job_dir / out["video"]).is_file() and (job_dir / out["dubbed_audio"]).is_file()
    segs = {s["id"]: s for s in job["segments"]}
    for sid, seg in segs.items():
        tts = seg["tts"]
        a = out["applied_speed"][str(sid)]
        assert tts["speed"] == tts["mix_atempo"] == tts["meta"]["atempo"] == a
        assert tts.get("total_speedup", 1.0) * a <= 1.3 + 1e-9    # contract test của mix
    assert segs[1]["tts"]["meta"]["stretch"] == 1.0                # meta cũ được giữ
    # Câu ngắn hơn đoạn nói: đọc chậm lại tới min_atempo 0,9 cho dứt gần chỗ câu gốc dứt (docs/adr/1008).
    assert 0.9 <= segs[1]["tts"]["speed"] < 1.0 and segs[1]["tts"]["overflow_sec"] == 0.0
    for sid in (1, 2):
        tts = segs[sid]["tts"]
        assert tts["placed_duration"] == pytest.approx(tts["target_duration"] + tts["end_error_sec"], abs=2e-3)
    assert abs(segs[1]["tts"]["end_error_sec"]) <= 0.01
    assert segs[2]["tts"]["speed"] == 1.3 and segs[2]["tts"]["overflow_sec"] > 0.4
    assert segs[2]["flags"]["too_long"] is True and segs[1]["flags"]["too_long"] is False
    assert out["overflow"] == [{"id": 2, "overflow_sec": segs[2]["tts"]["overflow_sec"]}]
    assert 1.0 < segs[3]["tts"]["speed"] <= round(1.3 / 1.2, 4) and segs[3]["tts"]["overflow_sec"] == 0.0
    assert ch.of("progress")[-1]["progress"] == 1.0


def test_small_overflow_within_tolerance_is_not_too_long(work: Path, pipeline_cfg: dict[str, Any]) -> None:
    clips = {"tts/1.wav": mb.tts_clip(work / "tol.wav", 2.0, seed=4)}
    segs = [mb.tts_segment(1, 0.5, 2.0, "tts/1.wav", pre=1.3)]   # đã hết ngân sách: tràn khoảng 0,5 s
    job_dir = mb.mix_job(work, "tol", duration=DUR, segments=segs, clips=clips)
    cfg = mb.build_stage_cfg(pipeline_cfg, "mix", job_dir)
    cfg["stages"]["mix"]["too_long_tolerance"] = 0.5        # dung sai 50 % của khe 1,5 s = 0,75 s
    mix_run(job_dir, cfg, MemoryChannel("mix"))
    seg = jobfile.load(job_dir)["segments"][0]
    assert 0.3 < seg["tts"]["overflow_sec"] < 0.75 and seg["flags"]["too_long"] is False
    assert jobfile.load(job_dir)["outputs"]["overflow"][0]["id"] == 1   # vẫn tính vào chỉ số over_max_atempo


def test_mix_stage_preview_can_be_disabled(work: Path, pipeline_cfg: dict[str, Any]) -> None:
    job_dir = _job(work, "nopreview")
    cfg = mb.build_stage_cfg(pipeline_cfg, "mix", job_dir)
    assert cfg["stages"]["mix"]["params"]["preview"] is True          # configs/pipeline.yaml bật mặc định
    cfg["stages"]["mix"]["params"] = {**cfg["stages"]["mix"]["params"], "preview": False}
    mix_run(job_dir, cfg, MemoryChannel("mix"))
    out = jobfile.load(job_dir, validate=True)["outputs"]
    assert "preview" not in out and not (job_dir / "output/r2/preview.mp4").exists()
    assert (job_dir / out["video"]).is_file()


def test_tts_adapter_falls_back_to_job_options(work: Path, pipeline_cfg: dict[str, Any]) -> None:
    job_dir = _job(work, "noadapter")
    job = jobfile.load(job_dir)
    for seg in job["segments"]:
        seg["tts"].pop("adapter")
    jobfile.save(job_dir, job)
    mix_run(job_dir, mb.build_stage_cfg(pipeline_cfg, "mix", job_dir), MemoryChannel("mix"))
    assert jobfile.load(job_dir)["outputs"]["tts_adapter"] == "indextts25_vi"


def test_duration_rules(tmp_path: Path, pipeline_cfg: dict[str, Any]) -> None:
    cfg = {"stages": {"mix": {}}, "config_path": str(mb.CONFIG_PATH), "profile": "dev"}
    assert duration_rules(cfg) == DurationRules(1.3, 0.05) and speedup_budget(cfg) == 1.3
    custom = yaml.safe_load(mb.CONFIG_PATH.read_text(encoding="utf-8"))
    custom["stages"]["tts"]["duration"].update(max_total_speedup=1.2, tolerance=0.1)
    custom["includes"] = []
    path = tmp_path / "pipeline.yaml"
    path.write_text(yaml.safe_dump(custom, allow_unicode=True), encoding="utf-8")
    assert duration_rules({"stages": {"mix": {}}, "config_path": str(path), "profile": "gpu12"}) == \
        DurationRules(1.2, 0.1)
    assert speedup_budget({"stages": {"mix": {"max_total_speedup": 1.25}}}) == 1.25
    assert duration_rules({"stages": {"mix": {}}, "config_path": str(tmp_path / "khong_co.yaml")}) == \
        DurationRules(1.3, 0.05)
    assert duration_rules({"stages": {"mix": {}}}) == DurationRules(1.3, 0.05)


def test_mix_cli_success_and_validation(work: Path, run_cli: Any) -> None:
    job_dir = _job(work, "cli")
    res = run_cli(["mix", "--job-dir", str(job_dir), "--profile", "dev"], env={"DUB_VALIDATE_JOB": "1"},
                  timeout=180)
    assert res.returncode == 0, res.stderr
    assert not res.bad_lines and res.last["event"] == "done" and res.last["adapter"] == "ffmpeg_mix"
    messages = [e.get("message") or "" for e in res.of("progress")]
    assert any(m.startswith("Đang hạ nhạc nền") for m in messages)
    assert (job_dir / "logs/mix.log").is_file()
    assert jobfile.load(job_dir)["outputs"]["run_no"] == 2


def test_mix_cli_missing_tts_file(work: Path, run_cli: Any) -> None:
    job_dir = _job(work, "cli_missing")
    (job_dir / "tts/2.wav").unlink()
    res = run_cli(["mix", "--job-dir", str(job_dir), "--profile", "dev"], timeout=120)
    assert res.returncode == 1
    err = res.last
    assert err["event"] == "error" and err["code"] == "STAGE_FAILED"
    assert err["details"]["segment_id"] == "seg_00002" and err["details"]["adapter_code"] == "STAGE_FAILED"
    assert "outputs" not in jobfile.load(job_dir)


def test_mix_cli_ffmpeg_failure_exit_code(work: Path, run_cli: Any) -> None:
    job_dir = _job(work, "cli_badvideo")
    (job_dir / "input/source.mp4").write_bytes(b"hong")
    job = jobfile.load(job_dir)
    job.pop("has_video")
    jobfile.save(job_dir, job)
    res = run_cli(["mix", "--job-dir", str(job_dir), "--profile", "dev"], timeout=120)
    assert res.returncode == 14 and res.last["code"] == "FFMPEG_FAILED"
    assert "stderr_tail" in res.last["details"]


def test_mix_rerun_is_idempotent(work: Path, pipeline_cfg: dict[str, Any]) -> None:
    job_dir = _job(work, "again")
    cfg = mb.build_stage_cfg(pipeline_cfg, "mix", job_dir)
    mix_run(job_dir, cfg, MemoryChannel("mix"))
    first = jobfile.load(job_dir)
    audio = (job_dir / "output/r2/vi_audio.wav").read_bytes()
    mix_run(job_dir, cfg, MemoryChannel("mix"))
    assert jobfile.load(job_dir) == first
    assert (job_dir / "output/r2/vi_audio.wav").read_bytes() == audio


def test_mix_cli_sigterm_stops_quickly_without_orphans(work: Path, tmp_path: Path) -> None:
    """Huỷ job: SIGTERM cho tiến trình dubcore.run mix đang chạy ffmpeg thì thoát 143 trong 5 giây và không để
    lại ffmpeg mồ côi (mục Kiểm thử chung, tiến trình con)."""
    import os
    import signal
    import subprocess
    import sys
    import time

    long_dur = 240.0
    clips = {f"tts/{i}.wav": mb.tts_clip(work / f"long_{i}.wav", 2.0, seed=i) for i in range(1, 41)}
    segs = [mb.tts_segment(i, 5.0 * i, 5.0 * i + 2.5, f"tts/{i}.wav") for i in range(1, 41)]
    job_dir = mb.mix_job(work, "sigterm", duration=long_dur, segments=segs, clips=clips)
    env = dict(os.environ, DUB_CONFIG=str(mb.CONFIG_PATH), DUB_PROFILE="dev", PYTHONUNBUFFERED="1")
    cmd = [sys.executable, "-m", "dubcore.run", "mix", "--job-dir", str(job_dir), "--profile", "dev"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, cwd=tmp_path,
                            start_new_session=True)
    assert proc.stdout is not None
    for line in proc.stdout:   # đợi tới khi đang chạy ffmpeg (đã báo tiến độ đặt câu)
        if b'"progress"' in line and "đặt".encode() in line:
            break
    t0 = time.monotonic()
    proc.send_signal(signal.SIGTERM)
    rc = proc.wait(timeout=10)
    assert rc == 143 and time.monotonic() - t0 < 5.0
    time.sleep(0.2)
    ps = subprocess.run(["pgrep", "-f", str(job_dir)], capture_output=True, text=True)
    assert ps.stdout.strip() == "", ps.stdout   # không còn ffmpeg nào làm việc trên thư mục job
    assert "outputs" not in jobfile.load(job_dir)
