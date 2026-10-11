"""Chạy các khâu âm thanh và mix qua ``python -m dubcore.run`` (profile dev, tiến trình con thật)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import media_builder as mb
import pytest
import yaml

from dubcore.core import jobfile

pytestmark = pytest.mark.skipif(not mb.HAVE_FFMPEG, reason="cần ffmpeg và ffprobe")

DUR = 14.0
LINES = [mb.Line(0.5, 3.0, 130), mb.Line(5.0, 2.5, 225), mb.Line(9.0, 2.5, 130), mb.Line(12.8, 1.0, 225)]


@pytest.fixture(scope="module")
def work(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    yield from mb.fast_tmpdir(tmp_path_factory.mktemp("cli"))


def _video(work: Path, name: str, lines: list[mb.Line], music_amp: float | None = 0.05) -> Path:
    audio = mb.write_wav(work / f"{name}.wav", mb.dialogue(lines, DUR, music_amp=music_amp))
    return mb.make_video(work / f"{name}.mp4", DUR, audio)


def _stage(run_cli: Any, stage: str, job_dir: Path, **kw: Any) -> Any:
    env = {"DUB_VALIDATE_JOB": "1", **kw.pop("env", {})}
    res = run_cli([stage, "--job-dir", str(job_dir), "--profile", "dev", *kw.pop("args", [])], env=env,
                  timeout=kw.pop("timeout", 120))
    assert not res.bad_lines, res.bad_lines        # kênh tiến độ chỉ có JSON lines
    assert res.events and res.events[0]["event"] == "started"
    return res


def test_dev_pipeline_through_cli(work: Path, run_cli: Any) -> None:
    job_dir = mb.new_job(work / "jobs", media=_video(work, "dialogue", LINES))
    for stage, adapter in (("extract", "ffmpeg_extract"), ("separate", "mock"), ("asr", "mock"),
                           ("diarize", "mock")):
        res = _stage(run_cli, stage, job_dir)
        assert res.returncode == 0, f"{stage}: {res.stderr[-2000:]}"
        assert res.last["event"] == "done" and res.last["adapter"] == adapter and res.last["stage"] == stage
        assert (job_dir / f"logs/{stage}.log").is_file()
    job = jobfile.load(job_dir, validate=True)
    assert job["has_video"] is True and job["source_lang"] == "en"
    segs = job["segments"]
    assert len(segs) == len(LINES)
    for want, seg in zip(LINES, segs):
        assert seg["start"] == pytest.approx(want.start, abs=0.06)
        assert seg["end"] == pytest.approx(want.end, abs=0.06)
    assert [s["speaker"] for s in segs] == ["SPK_0", "SPK_1", "SPK_0", "SPK_1"]
    assert set(job["speakers"]) == {"SPK_0", "SPK_1"}
    assert job["speakers"]["SPK_0"]["gender"] == "male" and job["speakers"]["SPK_1"]["gender"] == "female"
    assert all((job_dir / s["ref_audio"]).is_file() for s in job["speakers"].values())

    # giả lập khâu translate và tts rồi chạy mix qua dubcore.run
    for seg in segs:
        rel = f"tts/{seg['id']}.wav"
        mb.tts_clip(job_dir / rel, (seg["end"] - seg["start"]) * 0.9, seed=seg["id"])
        seg["vi"] = f"Câu tiếng Việt {seg['id']}."
        seg["tts"] = {"audio": rel, "adapter": "mock", "duration": 0.0,
                      "target_duration": round(seg["end"] - seg["start"], 2), "duration_mode": 2,
                      "strategy": "native", "speed": 1.0, "total_speedup": 1.0, "attempts": 1, "seed": 1234,
                      "hash": f"h{seg['id']}"}
    jobfile.save(job_dir, job)
    res = _stage(run_cli, "mix", job_dir)
    assert res.returncode == 0, res.stderr[-2000:]
    out = jobfile.load(job_dir, validate=True)["outputs"]
    assert out["video"] == "output/r1/dubbed.mp4" and out["tts_adapter"] == "mock" and out["overflow"] == []
    assert abs(float(mb.ffprobe(job_dir / out["video"])["format"]["duration"]) - DUR) <= 0.05


def test_music_only_video_fails_asr_with_code_12(work: Path, run_cli: Any) -> None:
    job_dir = mb.new_job(work / "music", media=_video(work, "music_only", [], music_amp=0.2))
    for stage in ("extract", "separate"):
        assert _stage(run_cli, stage, job_dir).returncode == 0
    res = _stage(run_cli, "asr", job_dir)
    assert res.returncode == 12
    assert res.last["event"] == "error" and res.last["code"] == "NO_SPEECH_DETECTED"
    assert jobfile.load(job_dir)["segments"] == []


def test_unsupported_language_fails_asr_with_code_13(work: Path, run_cli: Any, tmp_path: Path) -> None:
    cfg = yaml.safe_load(mb.CONFIG_PATH.read_text(encoding="utf-8"))
    cfg["profiles"]["dev"]["stages"]["asr"]["params"] = {"language": "ja", "language_prob": 0.91}
    cfg["includes"] = []
    path = tmp_path / "pipeline.yaml"
    path.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    job_dir = mb.new_job(work / "ja", media=_video(work, "ja", LINES[:2]))
    for stage in ("extract", "separate"):
        assert _stage(run_cli, stage, job_dir).returncode == 0
    res = _stage(run_cli, "asr", job_dir, env={"DUB_CONFIG": str(path)})
    assert res.returncode == 13 and res.last["code"] == "LANGUAGE_NOT_SUPPORTED"
    assert res.last["details"]["detected_lang"] == "ja" and res.last["details"]["detected_lang_prob"] == 0.91
    # chọn ngôn ngữ thủ công rồi chạy lại thì qua
    job = jobfile.load(job_dir)
    job["options"]["source_lang"] = "en"
    jobfile.save(job_dir, job)
    res = _stage(run_cli, "asr", job_dir, env={"DUB_CONFIG": str(path)})
    assert res.returncode == 0 and jobfile.load(job_dir)["source_lang"] == "en"


def test_corrupt_upload_fails_extract_with_code_14(work: Path, run_cli: Any) -> None:
    bad = work / "bad.mp4"
    bad.write_bytes(b"\x00" * 4096)
    job_dir = mb.new_job(work / "bad", media=bad)
    res = _stage(run_cli, "extract", job_dir)
    assert res.returncode == 14 and res.last["code"] == "FFMPEG_FAILED"
    assert res.last["details"]["adapter_code"] == "FFMPEG_FAILED" and res.last["details"]["adapter"]


def test_fake_oom_then_degraded_rerun(work: Path, run_cli: Any) -> None:
    job_dir = mb.new_job(work / "oom", media=_video(work, "oom", LINES[:1]))
    assert _stage(run_cli, "extract", job_dir).returncode == 0
    res = _stage(run_cli, "separate", job_dir, env={"DUBCORE_FAKE_OOM": "1"})
    assert res.returncode == 10 and res.last["code"] == "GPU_OUT_OF_MEMORY"
    res = _stage(run_cli, "separate", job_dir, env={"DUBCORE_FAKE_OOM": "1"}, args=["--oom-level", "1"])
    assert res.returncode == 0 and (job_dir / jobfile.BACKGROUND).is_file()
