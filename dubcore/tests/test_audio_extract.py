"""Khâu extract và adapter ffmpeg_extract trên media tổng hợp (ffmpeg thật, profile dev)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Iterator

import media_builder as mb
import numpy as np
import pytest
import soundfile as sf

from dubcore.adapters.extract.ffmpeg_extract import FfmpegExtract, thumbnail_time
from dubcore.audio import extract
from dubcore.audio.probe import probe_media
from dubcore.core import jobfile, registry
from dubcore.core.interfaces import AdapterError, Extractor, StageError, stage_error
from dubcore.core.progress import MemoryChannel

pytestmark = pytest.mark.skipif(not mb.HAVE_FFMPEG, reason="cần ffmpeg và ffprobe")

DUR = 6.0
LINES = [mb.Line(0.5, 2.0, 140), mb.Line(3.2, 2.0, 220)]


@pytest.fixture(scope="module")
def work(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    yield from mb.fast_tmpdir(tmp_path_factory.mktemp("extract"))


@pytest.fixture(scope="module")
def media(work: Path) -> dict[str, Path]:
    audio = mb.write_wav(work / "src.wav", mb.dialogue(LINES, DUR))
    return {
        "mp4": mb.make_video(work / "src.mp4", DUR, audio),
        "hd_mov": mb.make_video(work / "hd.mov", DUR, audio, size="1280x720"),
        "mkv": mb.make_video(work / "src.mkv", DUR, audio),
        "webm": mb.make_video(work / "src.webm", DUR, audio),
        "audio_mp4": mb.make_audio_only(work / "audio_only.mp4", audio),
        "video_only": mb.make_video(work / "silent.mp4", DUR, None),
    }


def _audio_end(path: Path) -> float:
    """Giây kết thúc của luồng tiếng theo mốc của video: start_time + duration (mkv ghi ở tags.DURATION)."""
    info = probe_media(path)
    assert info.audio_duration is not None
    return (info.audio_start or 0.0) + info.audio_duration


def _run(job_dir: Path, pipeline_cfg: dict[str, Any]) -> MemoryChannel:
    ch = MemoryChannel("extract")
    extract.run(job_dir, mb.build_stage_cfg(pipeline_cfg, "extract", job_dir), ch)
    return ch


def _job(work: Path, name: str, media: Path, ext: str) -> Path:
    return mb.new_job(work / name, media=media, ext=ext)


def test_extract_mp4_writes_audio_thumbnail_and_job_fields(work: Path, media: dict[str, Path],
                                                          pipeline_cfg: dict[str, Any]) -> None:
    job_dir = _job(work, "mp4", media["mp4"], "mp4")
    ch = _run(job_dir, pipeline_cfg)
    job = jobfile.load(job_dir, validate=True)
    assert job["has_video"] is True
    assert job["duration"] == round(float(mb.ffprobe(media["mp4"])["format"]["duration"]), 2)
    assert job["audio"] == {"source_16k": "audio/source_16k.wav", "source_44k": "audio/source_44k.wav",
                            "thumbnail": "audio/thumbnail.jpg", "source_preview": "input/source_preview.mp4"}
    a16 = sf.info(str(job_dir / "audio/source_16k.wav"))
    a44 = sf.info(str(job_dir / "audio/source_44k.wav"))
    assert (a16.samplerate, a16.channels, a16.subtype) == (16_000, 1, "PCM_16")
    assert (a44.samplerate, a44.channels, a44.subtype) == (44_100, 2, "PCM_16")
    want = _audio_end(media["mp4"])
    assert abs(want - mb.stream_duration(media["mp4"], "a")) < 1e-6
    assert abs(a16.duration - want) <= 0.010 and abs(a44.duration - want) <= 0.010
    thumb = (job_dir / "audio/thumbnail.jpg").read_bytes()
    assert thumb[:2] == b"\xff\xd8" and len(thumb) > 100
    progress = [e["progress"] for e in ch.of("progress")]
    assert progress[0] == 0.0 and progress[-1] == 1.0 and progress == sorted(progress)
    assert not list((job_dir / "audio").glob("*.part"))
    assert not list((job_dir / "input").glob("*.part"))
    # video 320x240 thấp hơn 480: bản xem trước giữ chiều cao, không phóng to
    mb.assert_preview(job_dir / jobfile.SOURCE_PREVIEW, media["mp4"], height=240)


def test_extract_source_preview_is_480p_faststart_same_duration(work: Path, media: dict[str, Path],
                                                                pipeline_cfg: dict[str, Any]) -> None:
    job_dir = _job(work, "preview_hd", media["hd_mov"], "mov")
    _run(job_dir, pipeline_cfg)
    job = jobfile.load(job_dir, validate=True)
    assert job["audio"]["source_preview"] == jobfile.SOURCE_PREVIEW == "input/source_preview.mp4"
    info = mb.assert_preview(job_dir / jobfile.SOURCE_PREVIEW, media["hd_mov"])
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (int(video["width"]), int(video["height"])) == (854, 480)
    # tiếng gốc được giữ: bản xem trước có tiếng (không lặng)
    assert mb.decoded_duration(job_dir / jobfile.SOURCE_PREVIEW) == pytest.approx(DUR, abs=0.1)
    assert (job_dir / "input/source.mov").read_bytes() == media["hd_mov"].read_bytes()   # file gốc không đổi


def test_extract_preview_can_be_disabled_and_clears_old_one(work: Path, media: dict[str, Path],
                                                            pipeline_cfg: dict[str, Any]) -> None:
    job_dir = _job(work, "no_preview", media["mp4"], "mp4")
    (job_dir / jobfile.SOURCE_PREVIEW).write_bytes(b"old")   # của lần chạy trước
    cfg = mb.build_stage_cfg(pipeline_cfg, "extract", job_dir)
    cfg["stages"]["extract"]["params"] = {**cfg["stages"]["extract"]["params"], "preview": False}
    extract.run(job_dir, cfg, MemoryChannel("extract"))
    job = jobfile.load(job_dir, validate=True)
    assert job["audio"]["source_preview"] is None and job["audio"]["thumbnail"] == jobfile.THUMBNAIL
    assert not (job_dir / jobfile.SOURCE_PREVIEW).exists()


def test_extract_preview_failure_does_not_fail_stage(work: Path, media: dict[str, Path],
                                                     pipeline_cfg: dict[str, Any],
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    import dubcore.adapters.extract.ffmpeg_extract as fe

    def boom(*args: Any, **kwargs: Any) -> Path:
        raise AdapterError("FFMPEG_FAILED", "libx264 hỏng", stderr_tail="")

    monkeypatch.setattr(fe, "render_preview", boom)
    job_dir = _job(work, "preview_fail", media["mp4"], "mp4")
    _run(job_dir, pipeline_cfg)
    job = jobfile.load(job_dir, validate=True)
    assert job["audio"]["source_preview"] is None and job["audio"]["thumbnail"] == jobfile.THUMBNAIL
    assert not (job_dir / jobfile.SOURCE_PREVIEW).exists()


def test_extract_thumbnail_is_scaled_to_max_width(work: Path, media: dict[str, Path],
                                                  pipeline_cfg: dict[str, Any]) -> None:
    job_dir = _job(work, "hd", media["hd_mov"], "mov")
    _run(job_dir, pipeline_cfg)
    streams = mb.ffprobe(job_dir / "audio/thumbnail.jpg")["streams"]
    assert (streams[0]["width"], streams[0]["height"]) == (640, 360)


@pytest.mark.parametrize("kind,ext", [("mkv", "mkv"), ("webm", "webm")])
def test_extract_other_containers(work: Path, media: dict[str, Path], pipeline_cfg: dict[str, Any], kind: str,
                                  ext: str) -> None:
    job_dir = _job(work, kind, media[kind], ext)
    _run(job_dir, pipeline_cfg)
    job = jobfile.load(job_dir, validate=True)
    assert job["video"] == f"input/source.{ext}" and job["has_video"] is True
    got = sf.info(str(job_dir / "audio/source_44k.wav")).duration
    assert abs(got - _audio_end(media[kind])) <= 0.010     # bỏ mẫu mồi và phần đệm cuối của codec
    assert abs(job["duration"] - DUR) <= 0.05
    assert (job_dir / "audio/thumbnail.jpg").is_file()


def test_extract_audio_only_has_no_thumbnail_and_clears_old_one(work: Path, media: dict[str, Path],
                                                                pipeline_cfg: dict[str, Any]) -> None:
    job_dir = _job(work, "audio_only", media["audio_mp4"], "mp4")
    (job_dir / "audio").mkdir(parents=True, exist_ok=True)
    (job_dir / "audio/thumbnail.jpg").write_bytes(b"old")   # của lần chạy trước có hình
    _run(job_dir, pipeline_cfg)
    job = jobfile.load(job_dir, validate=True)
    assert job["has_video"] is False and job["audio"]["thumbnail"] is None
    assert job["audio"]["source_preview"] is None and not (job_dir / jobfile.SOURCE_PREVIEW).exists()
    assert not (job_dir / "audio/thumbnail.jpg").exists()
    assert abs(sf.info(str(job_dir / "audio/source_16k.wav")).duration - DUR) <= 0.010


def test_extract_rerun_is_idempotent(work: Path, media: dict[str, Path],
                                     pipeline_cfg: dict[str, Any]) -> None:
    job_dir = _job(work, "again", media["mp4"], "mp4")
    _run(job_dir, pipeline_cfg)
    first = jobfile.load(job_dir)
    audio1 = (job_dir / "audio/source_44k.wav").read_bytes()
    _run(job_dir, pipeline_cfg)
    assert jobfile.load(job_dir) == first
    assert (job_dir / "audio/source_44k.wav").read_bytes() == audio1


def test_extract_keeps_unknown_job_fields(work: Path, media: dict[str, Path],
                                          pipeline_cfg: dict[str, Any]) -> None:
    job_dir = mb.new_job(work / "extra", media=media["mp4"], custom_field={"giữ": "nguyên"})
    _run(job_dir, pipeline_cfg)
    assert jobfile.load(job_dir)["custom_field"] == {"giữ": "nguyên"}


def test_extract_corrupt_input_is_ffmpeg_failed(work: Path, pipeline_cfg: dict[str, Any]) -> None:
    bad = work / "garbage.mp4"
    bad.write_bytes(b"\x00\x01khong phai video" * 100)
    job_dir = _job(work, "bad", bad, "mp4")
    before = (job_dir / "job.json").read_text(encoding="utf-8")
    with pytest.raises(AdapterError) as ei:
        _run(job_dir, pipeline_cfg)
    error, code = stage_error("extract", ei.value)
    assert (error["code"], code) == ("FFMPEG_FAILED", 14)
    assert "stderr_tail" in error["details"]
    assert (job_dir / "job.json").read_text(encoding="utf-8") == before   # job.json không bị ghi dở


def test_extract_video_without_audio_stream_fails(work: Path, media: dict[str, Path],
                                                  pipeline_cfg: dict[str, Any]) -> None:
    job_dir = _job(work, "noaudio", media["video_only"], "mp4")
    with pytest.raises(AdapterError) as ei:
        _run(job_dir, pipeline_cfg)
    assert ei.value.code == "FFMPEG_FAILED" and ei.value.details["reason"] == "no_audio_stream"


def test_extract_missing_input_file(work: Path, pipeline_cfg: dict[str, Any]) -> None:
    job_dir = mb.new_job(work / "missing")
    with pytest.raises(StageError) as ei:
        _run(job_dir, pipeline_cfg)
    assert ei.value.code == "FFMPEG_FAILED"
    assert stage_error("extract", ei.value)[1] == 14
    job = jobfile.load(job_dir)
    job.pop("video")
    jobfile.save(job_dir, job)
    with pytest.raises(StageError):
        _run(job_dir, pipeline_cfg)


def test_extract_cli_writes_progress_channel(work: Path, media: dict[str, Path], run_cli: Any) -> None:
    job_dir = _job(work, "cli", media["mp4"], "mp4")
    res = run_cli(["extract", "--job-dir", str(job_dir), "--profile", "dev"], env={"DUB_VALIDATE_JOB": "1"})
    assert res.returncode == 0, res.stderr
    assert not res.bad_lines and res.last["event"] == "done" and res.last["adapter"] == "ffmpeg_extract"
    assert any(e.get("message", "").startswith("Đã lấy âm thanh") for e in res.of("progress"))
    assert (job_dir / "logs/extract.log").is_file()


# ---- adapter ----


def test_thumbnail_time() -> None:
    assert thumbnail_time(312.48, 312.48, 0.1) == pytest.approx(31.248)
    assert thumbnail_time(10.0, 4.0, 0.1) == pytest.approx(0.4)          # theo luồng hình
    assert thumbnail_time(0.05, 0.05, 0.1) == 0.0                        # quá ngắn: giây 0
    assert thumbnail_time(10.0, None, 1.0) == pytest.approx(9.9)         # không lấy khung sát cuối
    assert thumbnail_time(0.0, None, 0.1) == 0.0


def test_ffmpeg_extract_registration_and_params() -> None:
    spec = registry.get_spec("extract", "ffmpeg_extract")
    assert spec.venv == "core" and spec.cls is FfmpegExtract
    adapter = registry.create("extract", "ffmpeg_extract",
                              {"asr_sr": 16000, "sep_sr": 44100, "thumbnail_at": 0.1})
    assert isinstance(adapter, Extractor)
    assert adapter.capabilities.sample_rate == 44_100 and not adapter.capabilities.needs_gpu
    assert adapter.preview is True and adapter.preview_settings.height == 480
    custom = registry.create("extract", "ffmpeg_extract", {"preview": False, "preview_height": 360,
                                                           "preview_crf": 30, "preview_maxrate": "600k"})
    assert custom.preview is False
    assert (custom.preview_settings.height, custom.preview_settings.crf, custom.preview_settings.maxrate) == \
        (360, 30, "600k")
    for bad in ({"thumbnail_at": 1.5}, {"asr_sr": 0}, {"preview_height": 100}, {"preview_preset": "placebo"}):
        with pytest.raises(AdapterError) as ei:
            registry.create("extract", "ffmpeg_extract", bad)
        assert ei.value.code == "INVALID_ADAPTER_PARAMS"
    with pytest.raises(AdapterError) as ei:
        registry.create("extract", "ffmpeg_extract", {"khong_co": 1})
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_ffmpeg_extract_direct_call_custom_rates(work: Path, media: dict[str, Path]) -> None:
    out = work / "direct"
    with FfmpegExtract(asr_sr=8000, sep_sr=22050, thumbnail_at=0.5, thumbnail_width=160) as ad:
        res = ad.extract(media["mp4"], out, lambda f, m: None)
    assert sf.info(str(res.audio_16k)).samplerate == 8000
    assert sf.info(str(res.audio_44k)).samplerate == 22050
    assert res.thumbnail is not None and mb.ffprobe(res.thumbnail)["streams"][0]["width"] == 160
    assert json.dumps(res.duration)  # số thực JSON được


def _clicks(sr: int = mb.SR) -> np.ndarray:
    x = np.zeros(int(6.0 * sr), np.float32)
    burst = (0.8 * np.sin(2 * np.pi * 1000 * np.arange(int(0.01 * sr)) / sr)).astype(np.float32)
    for t in (1.0, 5.0):
        x[int(t * sr):int(t * sr) + len(burst)] = burst
    return x


def _first_click(path: Path) -> float:
    y, sr = sf.read(str(path), dtype="float32", always_2d=True)
    return float(np.flatnonzero(np.abs(y.mean(axis=1)) > 0.2)[0]) / sr


@pytest.mark.parametrize("variant", ["mkv_aac", "mkv_mp3", "late_audio"])
def test_extract_audio_is_aligned_to_video_timeline(work: Path, variant: str) -> None:
    """Mẫu mồi của codec (start_time âm trong mkv) bị bỏ, luồng tiếng bắt đầu muộn được đệm lặng: tiếng ở giây
    t của video nằm ở giây t của WAV (lệch dưới 1 ms)."""
    clicks = mb.write_wav(work / "clicks.wav", _clicks())
    expect = 1.0
    if variant == "mkv_aac":
        media = mb.make_video(work / "clicks.mkv", 6.0, clicks)
    elif variant == "mkv_mp3":
        media = mb.make_video(work / "clicks_mp3.mkv", 6.0, clicks, acodec="libmp3lame")
    else:
        media = work / "late.mp4"
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                        "color=c=red:s=160x120:r=25:d=7", "-itsoffset", "0.5", "-i", str(clicks),
                        "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "ultrafast",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-t", "7", str(media)], check=True)
        expect = 1.5
    with FfmpegExtract() as ad:
        res = ad.extract(media, work / f"aligned_{variant}", lambda f, m: None)
    assert _first_click(res.audio_44k) == pytest.approx(expect, abs=0.001)
    assert _first_click(res.audio_16k) == pytest.approx(expect, abs=0.001)
