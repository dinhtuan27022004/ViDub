"""mix_and_render và adapter ffmpeg_mix trên media tổng hợp: atempo trong ngân sách, đệm lặng, trộn chồng,
hạ nhạc nền, -16 LUFS, copy luồng hình, đốt phụ đề, video không đưa thẳng vào MP4 được, job chỉ có tiếng,
bản xem trước 480p cho trình phát web."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Iterator

import media_builder as mb
import numpy as np
import pytest
import soundfile as sf

from dubcore.adapters.mix.ffmpeg_mix import FfmpegMix, duck_mix
from dubcore.core import jobfile, registry
from dubcore.core.audio_utils import speech_bounds
from dubcore.core.interfaces import AdapterError, MixClip, Mixer, MixInput, StageError
from dubcore.core.progress import MemoryChannel
from dubcore.mix import mix_and_render
from dubcore.mix.loudness import measure_loudness
from dubcore.mix.plan import floor4

pytestmark = pytest.mark.skipif(not mb.HAVE_FFMPEG, reason="cần ffmpeg và ffprobe")

DUR = 12.0
TONE_HZ = 2450.0      # nằm giữa hai hài 2380 và 2520 Hz của giọng f0 140 Hz


@pytest.fixture(scope="module")
def work(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    yield from mb.fast_tmpdir(tmp_path_factory.mktemp("mix"))


def _tone_clip(path: Path, seconds: float, hz: float = TONE_HZ, sr: int = mb.TTS_SR,
               pad: float = 0.05) -> Path:
    t = np.arange(int(round(seconds * sr))) / sr
    x = 0.2 * np.sin(2 * np.pi * hz * t) * np.minimum(1.0, np.minimum(t, t[::-1]) / 0.01)
    silence = np.zeros(int(round(pad * sr)))
    return mb.write_wav(path, np.concatenate([silence, x, silence]).astype(np.float32), sr)


@pytest.fixture(scope="module")
def main_job(work: Path) -> dict[str, Any]:
    clips = {
        "tts/1.wav": mb.tts_clip(work / "c1.wav", 2.0, f0=140, seed=1),     # ngắn hơn khe 2,5 s
        "tts/2.wav": mb.tts_clip(work / "c2.wav", 2.4, f0=140, seed=2),     # khe 2,0 s: atempo 1,2
        "tts/3.wav": mb.tts_clip(work / "c3.wav", 3.4, f0=140, seed=3),     # khe 2,0 s: chạm trần 1,3, tràn
        "tts/4.wav": _tone_clip(work / "c4.wav", 1.9),                      # chồng lên câu 3
        "tts/5.wav": mb.tts_clip(work / "c5.wav", 1.55, f0=140, seed=5),    # tts đã tăng 1,2: còn 1,3/1,2
    }
    segs = [mb.tts_segment(1, 1.0, 3.5, "tts/1.wav"), mb.tts_segment(2, 4.0, 6.0, "tts/2.wav"),
            mb.tts_segment(3, 6.5, 8.5, "tts/3.wav"), mb.tts_segment(4, 7.0, 9.0, "tts/4.wav"),
            mb.tts_segment(5, 10.0, 11.5, "tts/5.wav", pre=1.2), mb.tts_segment(6, 11.6, 11.9, None)]
    job_dir = mb.mix_job(work, "main", segments=segs, clips=clips)
    ch = MemoryChannel("mix")
    result = mix_and_render(FfmpegMix(), jobfile.load(job_dir), job_dir, 1, progress=ch)
    return {"dir": job_dir, "result": result, "channel": ch}


def test_result_fields(main_job: dict[str, Any]) -> None:
    res = main_job["result"]
    assert res["run_no"] == 1 and res["video"] == "output/r1/dubbed.mp4"
    assert res["dubbed_audio"] == "output/r1/vi_audio.wav" and res["preview"] == "output/r1/preview.mp4"
    speed = res["applied_speed"]
    assert set(speed) == {"1", "2", "3", "4", "5"}             # câu 6 chưa có giọng
    assert speed["1"] == 1.0 and speed["4"] == 1.0              # ngắn hơn khe: không làm chậm
    assert speed["2"] == pytest.approx(1.2, abs=0.03) and speed["3"] == 1.3
    assert speed["5"] == pytest.approx(1.55 / 1.5, abs=0.03) and speed["5"] <= floor4(1.3 / 1.2)
    assert 1.2 * speed["5"] <= 1.3 + 1e-9
    assert [o["id"] for o in res["overflow"]] == [3]
    assert res["overflow"][0]["overflow_sec"] == pytest.approx(3.4 / 1.3 - 2.0, abs=0.06)
    assert res["loudness_lufs"] == pytest.approx(-16.0, abs=1.0)
    events = [e["progress"] for e in main_job["channel"].of("progress")]
    assert events == sorted(events) and events[-1] == 1.0


def test_audio_output_loudness_peak_and_length(main_job: dict[str, Any]) -> None:
    path = main_job["dir"] / "output/r1/vi_audio.wav"
    info = sf.info(str(path))
    assert (info.samplerate, info.channels, info.subtype) == (44_100, 2, "PCM_16")
    assert abs(info.duration - DUR) <= 0.05
    loud = measure_loudness(path)
    assert loud.integrated == pytest.approx(-16.0, abs=1.0)
    assert loud.true_peak <= -1.0 + 0.1
    x, _ = sf.read(str(path), dtype="int16")
    assert int(np.sum(np.abs(x.astype(np.int32)) >= 32767)) == 0   # không có mẫu bị clip


def test_video_stream_is_copied(main_job: dict[str, Any]) -> None:
    job_dir = main_job["dir"]
    out = job_dir / "output/r1/dubbed.mp4"
    src = job_dir / "input/source.mp4"
    assert abs(mb.stream_duration(out, "v") - mb.stream_duration(src, "v")) <= 0.05
    assert abs(float(mb.ffprobe(out)["format"]["duration"]) - mb.stream_duration(src, "v")) <= 0.05
    assert mb.video_md5(out) == mb.video_md5(src)
    codecs = {s["codec_type"]: s["codec_name"] for s in mb.ffprobe(out)["streams"]}
    assert codecs == {"video": "h264", "audio": "aac"}
    assert measure_loudness(out).integrated == pytest.approx(-16.0, abs=1.0)


def test_temp_files_in_mix_dir(main_job: dict[str, Any]) -> None:
    job_dir = main_job["dir"]
    assert sorted(p.name for p in (job_dir / "mix").iterdir()) == ["bgm_ducked.wav", "vi_voice.wav"]
    assert not list((job_dir / "output/r1").glob("*.part"))
    assert abs(sf.info(str(job_dir / "mix/vi_voice.wav")).duration - DUR) <= 0.001


def _voice(job_dir: Path) -> tuple[np.ndarray, int]:
    x, sr = sf.read(str(job_dir / "mix/vi_voice.wav"), dtype="float32")
    return x, sr


def _speech_in(x: np.ndarray, sr: int, a: float, b: float) -> tuple[float, float]:
    s, e = speech_bounds(x[int(a * sr):int(b * sr)], sr, 40.0)
    return a + s / sr, a + e / sr


def test_clips_start_on_time_and_short_lines_are_not_slowed(main_job: dict[str, Any]) -> None:
    x, sr = _voice(main_job["dir"])
    s1, e1 = _speech_in(x, sr, 0.5, 3.8)
    assert s1 == pytest.approx(1.0, abs=0.03)
    assert e1 - s1 == pytest.approx(2.0, abs=0.06)   # không làm chậm: đệm lặng tới 3,5 s
    s2, e2 = _speech_in(x, sr, 3.7, 6.4)
    assert s2 == pytest.approx(4.0, abs=0.03) and e2 - s2 == pytest.approx(2.0, abs=0.06)   # 2,4 s / 1,2
    s5, e5 = _speech_in(x, sr, 9.7, 11.8)
    assert s5 == pytest.approx(10.0, abs=0.03) and e5 - s5 == pytest.approx(1.5, abs=0.06)


def test_overlapping_lines_are_layered(main_job: dict[str, Any]) -> None:
    x, sr = _voice(main_job["dir"])
    both = x[int(7.2 * sr):int(8.0 * sr)]
    only3 = x[int(6.6 * sr):int(6.95 * sr)]
    tone = (TONE_HZ - 10, TONE_HZ + 10)
    assert mb.band_db(both, sr, *tone) > mb.band_db(only3, sr, *tone) + 20      # câu 4 có mặt
    assert mb.band_db(both, sr, 100, 1000) > mb.band_db(only3, sr, 100, 1000) - 6  # câu 3 vẫn đang nói


def test_background_is_ducked_under_voice(main_job: dict[str, Any]) -> None:
    job_dir = main_job["dir"]
    bgm, sr = sf.read(str(job_dir / jobfile.BACKGROUND), dtype="float64")
    ducked, _ = sf.read(str(job_dir / "mix/bgm_ducked.wav"), dtype="float64")

    def gain(a: float, b: float) -> float:
        sl = slice(int(a * sr), int(b * sr))
        return mb.rms_db(ducked[sl]) - mb.rms_db(bgm[sl])

    assert gain(1.3, 2.8) == pytest.approx(-12.0, abs=1.5)
    assert gain(4.3, 5.7) == pytest.approx(-12.0, abs=1.5)
    assert gain(0.1, 0.8) == pytest.approx(0.0, abs=0.5)    # chưa có lời: giữ nguyên nhạc nền


def test_duck_mix_parameter() -> None:
    assert duck_mix(0.0) == 0.0 and duck_mix(5.0) == 0.0
    assert duck_mix(-12.0) == pytest.approx((1 - 10 ** (-12 / 20)) / 0.99)
    assert duck_mix(-80.0) == 1.0


# ---- các trường hợp khác ----

SMALL = 5.0


def _small_job(work: Path, name: str, **kw: Any) -> Path:
    clips = {"tts/1.wav": mb.tts_clip(work / f"{name}_c1.wav", 1.4, seed=11),
             "tts/2.wav": mb.tts_clip(work / f"{name}_c2.wav", 1.0, seed=12)}
    segs = [mb.tts_segment(1, 0.5, 2.0, "tts/1.wav"), mb.tts_segment(2, 3.0, 4.5, "tts/2.wav")]
    return mb.mix_job(work, name, duration=SMALL, segments=kw.pop("segments", segs), clips=clips, **kw)


def _gray_frame(path: Path, at: float) -> np.ndarray:
    out = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", str(at), "-i", str(path),
                          "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"], check=True,
                         capture_output=True).stdout
    return np.frombuffer(out, np.uint8).astype(np.float64)


def test_burn_subtitles_reencodes_video(work: Path) -> None:
    job_dir = _small_job(work, "burn")
    res = mix_and_render(FfmpegMix(), jobfile.load(job_dir), job_dir, 2, burn_subtitles=True)
    out = job_dir / res["video"]
    assert res["video"] == "output/r2/dubbed.mp4"
    srt = (job_dir / "mix/subtitles.srt").read_text(encoding="utf-8")
    assert "1\n00:00:00,500 --> 00:00:02,000\nCâu số 1.\n" in srt
    assert mb.video_md5(out) != mb.video_md5(job_dir / "input/source.mp4")
    assert abs(mb.stream_duration(out, "v") - SMALL) <= 0.05
    def text_pixels(at: float) -> int:
        diff = np.abs(_gray_frame(out, at) - _gray_frame(job_dir / "input/source.mp4", at))
        return int(np.sum(diff > 100))

    assert text_pixels(1.2) > 50 and text_pixels(3.5) > 50   # có chữ phụ đề trên hình khi có câu
    assert text_pixels(2.5) == 0                             # giữa hai câu: không có chữ
    assert res["preview"] == "output/r2/preview.mp4"         # bản xem trước lấy hình đã đốt phụ đề
    mb.assert_preview(job_dir / res["preview"], out, height=240)


def test_vp8_webm_falls_back_to_reencode(work: Path) -> None:
    job_dir = _small_job(work, "webm", ext="webm")
    res = mix_and_render(FfmpegMix(), jobfile.load(job_dir), job_dir, 1)
    out = job_dir / res["video"]
    codecs = {s["codec_type"]: s["codec_name"] for s in mb.ffprobe(out)["streams"]}
    assert codecs == {"video": "h264", "audio": "aac"}
    assert abs(float(mb.ffprobe(out)["format"]["duration"]) - SMALL) <= 0.05


def test_audio_only_job(work: Path) -> None:
    job_dir = _small_job(work, "audio_only", video=False)
    res = mix_and_render(FfmpegMix(), jobfile.load(job_dir), job_dir, 1)
    assert res["video"] is None and not (job_dir / "output/r1/dubbed.mp4").exists()
    info = sf.info(str(job_dir / res["dubbed_audio"]))
    assert abs(info.duration - SMALL) <= 0.01
    assert res["preview"] is None and not (job_dir / "output/r1/preview.mp4").exists()


def test_job_without_voice_is_background_only(work: Path) -> None:
    job_dir = mb.mix_job(work, "novoice", duration=SMALL, segments=[mb.tts_segment(1, 0.5, 2.0, None)])
    res = mix_and_render(FfmpegMix(), jobfile.load(job_dir), job_dir, 1)
    assert res["applied_speed"] == {} and res["overflow"] == []
    assert res["loudness_lufs"] == pytest.approx(-16.0, abs=1.0)
    bgm, sr = sf.read(str(job_dir / jobfile.BACKGROUND), dtype="float64")
    ducked, _ = sf.read(str(job_dir / "mix/bgm_ducked.wav"), dtype="float64")
    assert abs(mb.rms_db(ducked) - mb.rms_db(bgm)) < 0.1


def test_no_ducking_and_max_atempo(work: Path) -> None:
    clips = {"tts/1.wav": mb.tts_clip(work / "fast.wav", 2.0, seed=21)}
    job_dir = mb.mix_job(work, "options", duration=SMALL, segments=[mb.tts_segment(1, 0.5, 2.0, "tts/1.wav")],
                        clips=clips)
    res = mix_and_render(FfmpegMix(), jobfile.load(job_dir), job_dir, 1, ducking_db=0.0, max_atempo=1.1)
    assert res["applied_speed"] == {"1": 1.1}
    assert res["overflow"][0]["overflow_sec"] == pytest.approx(2.0 / 1.1 - 1.5, abs=0.06)
    bgm, _ = sf.read(str(job_dir / jobfile.BACKGROUND), dtype="float64")
    ducked, _ = sf.read(str(job_dir / "mix/bgm_ducked.wav"), dtype="float64")
    assert abs(mb.rms_db(ducked) - mb.rms_db(bgm)) < 0.1


def test_rubberband_engine(work: Path) -> None:
    job_dir = _small_job(work, "rubber")
    mixer = registry.create("mix", "ffmpeg_mix", {"stretch_engine": "rubberband"})
    res = mix_and_render(mixer, jobfile.load(job_dir), job_dir, 1)  # type: ignore[arg-type]
    assert res["applied_speed"]["1"] == 1.0 and (job_dir / res["dubbed_audio"]).is_file()


def test_missing_inputs_raise_stage_failed(work: Path) -> None:
    job_dir = _small_job(work, "missing")
    (job_dir / "tts/2.wav").unlink()
    with pytest.raises(StageError) as ei:
        mix_and_render(FfmpegMix(), jobfile.load(job_dir), job_dir, 1)
    assert ei.value.code == "STAGE_FAILED" and ei.value.details["segment_id"] == "seg_00002"
    (job_dir / jobfile.BACKGROUND).unlink()
    with pytest.raises(StageError):
        mix_and_render(FfmpegMix(), jobfile.load(job_dir), job_dir, 1)


def test_plain_mix_input_uses_private_temp_dir(work: Path) -> None:
    job_dir = _small_job(work, "plain")
    out = work / "plain_out" / "voice.wav"
    inp = MixInput(background=job_dir / jobfile.BACKGROUND,
                   clips=[MixClip(job_dir / "tts/1.wav", 0.5, 1.5), MixClip(job_dir / "tts/2.wav", 3.0, 1.5)],
                   out_audio=out)
    mixer = FfmpegMix()
    assert isinstance(mixer, Mixer)
    with mixer:
        assert mixer.mix(inp, lambda f, m: None) == out
    assert out.is_file() and sorted(p.name for p in out.parent.iterdir()) == ["voice.wav"]
    with pytest.raises(AdapterError) as ei:
        FfmpegMix().mix(inp, lambda f, m: None)
    assert ei.value.code == "MODEL_NOT_LOADED"


# ---- bản xem trước cho trình phát web ----


def test_preview_is_480p_faststart_same_duration(work: Path) -> None:
    job_dir = _small_job(work, "preview_hd", size="1280x720")
    ch = MemoryChannel("mix")
    res = mix_and_render(FfmpegMix(), jobfile.load(job_dir), job_dir, 1, progress=ch)
    assert res["preview"] == "output/r1/preview.mp4" and res["video"] == "output/r1/dubbed.mp4"
    preview, dubbed = job_dir / res["preview"], job_dir / res["video"]
    info = mb.assert_preview(preview, dubbed)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (int(video["width"]), int(video["height"])) == (854, 480)
    # file tải về giữ nguyên chất lượng: luồng hình 720p copy từ video gốc
    assert mb.video_md5(dubbed) == mb.video_md5(job_dir / "input/source.mp4")
    assert preview.stat().st_size < dubbed.stat().st_size
    # tiếng của bản xem trước là tiếng Việt đã trộn (cùng độ to với dubbed.mp4)
    assert measure_loudness(preview).integrated == pytest.approx(measure_loudness(dubbed).integrated, abs=1.0)
    assert not list((job_dir / "output/r1").glob("*.part"))
    events = [e["progress"] for e in ch.of("progress")]
    assert events == sorted(events) and events[-1] == 1.0
    assert any((e.get("message") or "").startswith("Đang tạo bản xem trước") for e in ch.of("progress"))


def test_preview_disabled_removes_old_preview(work: Path) -> None:
    job_dir = _small_job(work, "preview_off")
    old = job_dir / "output/r1/preview.mp4"
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_bytes(b"cu")    # của lần trộn trước cùng lượt
    mixer = registry.create("mix", "ffmpeg_mix", {"preview": False})
    res = mix_and_render(mixer, jobfile.load(job_dir), job_dir, 1)  # type: ignore[arg-type]
    assert res["preview"] is None and not old.exists() and (job_dir / res["video"]).is_file()


def test_preview_failure_keeps_dubbed_video(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import dubcore.adapters.mix.ffmpeg_mix as fm

    def boom(*args: Any, **kwargs: Any) -> Path:
        raise AdapterError("FFMPEG_FAILED", "libx264 hỏng", stderr_tail="")

    monkeypatch.setattr(fm, "render_preview", boom)
    job_dir = _small_job(work, "preview_fail")
    res = mix_and_render(FfmpegMix(), jobfile.load(job_dir), job_dir, 1)
    assert res["preview"] is None and (job_dir / res["video"]).is_file()
    assert not list((job_dir / "output/r1").glob("preview.mp4*"))


def test_ffmpeg_mix_params() -> None:
    spec = registry.get_spec("mix", "ffmpeg_mix")
    assert spec.venv == "core" and spec.cls is FfmpegMix
    yaml_params = {"ducking": "sidechaincompress", "loudnorm_i": -16, "loudnorm_tp": -1.0,
                   "audio_codec": "aac", "audio_bitrate": "192k", "video_codec": "copy",
                   "stretch_engine": "atempo"}
    assert registry.create("mix", "ffmpeg_mix", yaml_params).capabilities.sample_rate == 44_100
    mixer = registry.create("mix", "ffmpeg_mix", {**yaml_params, "preview": True})
    assert mixer.preview is True and mixer.preview_settings.height == 480   # type: ignore[attr-defined]
    assert mixer.preview_settings.crf == 28 and mixer.preview_settings.maxrate == "900k"  # type: ignore[attr-defined]
    for bad in ({"ducking": "volume"}, {"stretch_engine": "sox"}, {"loudnorm_i": 3}, {"khong_co": 1},
                {"preview_crf": 70}, {"preview_height": 4000}):
        with pytest.raises(AdapterError) as ei:
            registry.create("mix", "ffmpeg_mix", bad)
        assert ei.value.code == "INVALID_ADAPTER_PARAMS"
