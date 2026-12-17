"""Khớp mức giọng Việt theo giọng gốc, đo lọt giọng, ducking auto (docs/adr/1015) và khớp màu tiếng
(docs/adr/1018): hàm thuần và một lần trộn thật trên media tổng hợp."""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

import media_builder as mb
import numpy as np
import pytest
import soundfile as sf

from dubcore.adapters.mix.ffmpeg_mix import FfmpegMix
from dubcore.audio.levels import band_db, gated_db, gated_seconds
from dubcore.core import jobfile
from dubcore.mix import mix_and_render
from dubcore.mix.level import LevelPolicy, SourceLevel, auto_ducking_db, bleed_report, match_gains
from dubcore.mix.tone import ToneSettings, eq_filters, eq_gains, reverb_filter, wet_amount


def _tone(seconds: float, hz: float, amp: float, sr: int = 44_100) -> np.ndarray:
    t = np.arange(int(seconds * sr)) / sr
    return (amp * np.sin(2 * np.pi * hz * t)).astype(np.float32)


def test_gated_level_ignores_pauses() -> None:
    sr = 16_000
    loud = _tone(1.0, 220, 0.1, sr)
    with_pause = np.concatenate([loud, np.zeros(sr, np.float32), loud])
    assert gated_db(with_pause, sr) == pytest.approx(gated_db(loud, sr), abs=0.1)
    assert gated_seconds(with_pause, sr) == pytest.approx(2.0, abs=0.06)
    assert gated_db(np.zeros(sr, np.float32), sr) is None


def test_match_gains_follow_source_per_line() -> None:
    src = {1: SourceLevel(-30.0, 2.0), 2: SourceLevel(-15.0, 2.0), 3: SourceLevel(-22.0, 2.0)}
    vi = {1: -20.0, 2: -20.0, 3: -20.0}
    spk = {1: "SPK_0", 2: "SPK_0", 3: "SPK_1"}
    g = match_gains(src, vi, spk, LevelPolicy(smooth=0.0))
    assert g == {1: -10.0, 2: 5.0, 3: -2.0}          # thì thầm nhỏ đi, quát to lên: giữ diễn xuất
    smooth = match_gains(src, vi, spk, LevelPolicy(smooth=0.5))
    assert -10.0 < smooth[1] < g[2] and smooth[2] < 5.0   # làm mượt kéo về trung vị cùng nhân vật


def test_match_gains_fallback_clamp_and_disabled() -> None:
    src = {1: SourceLevel(-20.0, 3.0), 2: SourceLevel(-5.0, 0.1), 3: SourceLevel(None, 0.0)}
    vi = {1: -20.0, 2: -40.0, 3: -26.0}
    spk = {1: "SPK_0", 2: "SPK_0", 3: "SPK_0"}
    g = match_gains(src, vi, spk, LevelPolicy(smooth=0.0, max_gain_db=12.0))
    assert g[1] == 0.0
    assert g[2] == 12.0                     # đo không tin được: trung vị nhân vật (-20), kẹp 12
    assert g[3] == 6.0
    assert match_gains(src, vi, spk, LevelPolicy(enabled=False)) == {1: 0.0, 2: 0.0, 3: 0.0}
    assert LevelPolicy.from_cfg(False).enabled is False
    assert LevelPolicy.from_cfg({"max_gain_db": 6, "smooth": 2}).smooth == 1.0


def test_auto_ducking_only_when_bleeding() -> None:
    assert auto_ducking_db({"median_db": -1.8}) == 0.0
    assert auto_ducking_db({"median_db": 2.5}) == -1.5
    assert auto_ducking_db({"median_db": 9.0}, cap_db=3.0) == -3.0
    assert auto_ducking_db({"median_db": None}) == 0.0


def test_band_db_sees_speech_band_only() -> None:
    sr = 44_100
    low = _tone(1.0, 100, 0.3, sr)
    mid = _tone(1.0, 1000, 0.3, sr)
    assert band_db(mid, sr) > band_db(low, sr) + 20


def test_bleed_report_flags_vocals_left_in_background(tmp_path: Path) -> None:
    sr = 44_100
    bgm = _tone(12.0, 80, 0.1, sr)                         # nhạc nền trầm, đều
    bgm[int(4 * sr):int(6 * sr)] += _tone(2.0, 1200, 0.05, sr)   # giọng gốc lọt trong câu 2
    path = mb.write_wav(tmp_path / "bgm.wav", bgm, sr)
    job = {"segments": [{"id": 1, "start": 1.0, "end": 2.0, "text": "a"},
                        {"id": 2, "start": 4.0, "end": 6.0, "text": "b"}]}
    rep = bleed_report(job, path)
    assert rep["segments"][2] > 6.0 and abs(rep["segments"][1]) < 3.0
    assert rep["flagged"] == [2]


def test_eq_gains_remove_mid_offset_and_clamp() -> None:
    centers = np.array([100.0, 500.0, 1000.0, 2000.0, 8000.0])
    orig = np.array([0.0, 10.0, 10.0, 10.0, 30.0])
    tts = np.array([0.0, 0.0, 0.0, 0.0, 0.0])
    g = eq_gains(orig, tts, centers, 6.0)
    assert abs(g[2]) < 1e-6 and g[-1] == 6.0 and g[0] < 0
    flt = eq_filters(g, centers)
    assert all(f.startswith("equalizer=f=") for f in flt) and len(flt) >= 2


def test_reverb_amount() -> None:
    assert wet_amount(None, 0.25) == 0.0
    assert wet_amount(-40.0, 0.25) == 0.0
    assert wet_amount(-12.0, 0.25) == 0.25
    assert reverb_filter(0.0) is None
    assert reverb_filter(0.2).startswith("aecho=")
    assert ToneSettings.from_cfg(None).enabled is False


pytestmark_ffmpeg = pytest.mark.skipif(not mb.HAVE_FFMPEG, reason="cần ffmpeg và ffprobe")


@pytest.fixture(scope="module")
def work(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    yield from mb.fast_tmpdir(tmp_path_factory.mktemp("level"))


@pytestmark_ffmpeg
def test_mix_matches_source_levels_and_keeps_music(work: Path) -> None:
    """Câu 1 gốc nhỏ, câu 2 gốc to: giọng Việt (cùng một mức) được chỉnh theo; ducking auto không hạ nhạc nền
    khi stem nhạc nền không lọt giọng."""
    clips = {"tts/1.wav": mb.tts_clip(work / "l1.wav", 2.0, f0=140, amp=0.2, seed=1),
             "tts/2.wav": mb.tts_clip(work / "l2.wav", 2.0, f0=140, amp=0.2, seed=2)}
    segs = [mb.tts_segment(1, 1.0, 3.0, "tts/1.wav"), mb.tts_segment(2, 6.0, 8.0, "tts/2.wav")]
    jd = mb.mix_job(work, "levels", segments=segs, clips=clips)
    sr = 44_100
    vocals = np.zeros((int(12 * sr), 2), np.float32)
    vocals[int(1 * sr):int(3 * sr)] += _tone(2.0, 300, 0.02, sr)[:, None]     # khoảng -37 dBFS
    vocals[int(6 * sr):int(8 * sr)] += _tone(2.0, 300, 0.25, sr)[:, None]     # khoảng -15 dBFS
    sf.write(str(jd / jobfile.VOCALS), vocals, sr, subtype="PCM_16")
    steady = _tone(12.0, 80, 0.1, sr)                   # nhạc nền đều, không lọt giọng
    sf.write(str(jd / jobfile.BACKGROUND), np.stack([steady, steady], axis=1), sr, subtype="PCM_16")
    mixer = FfmpegMix(ducking="auto")
    res = mix_and_render(mixer, jobfile.load(jd), jd, 1, level_match={"smooth": 0.0},
                         loudness_target="fixed")
    assert res["gains"]["1"] < -5 and res["gains"]["2"] > 5
    assert res["ducking_db"] == 0.0
    voice, vsr = sf.read(str(jd / "mix/vi_voice.wav"), dtype="float32", always_2d=True)
    v = voice.mean(axis=1)
    l1 = gated_db(v[int(1 * vsr):int(3 * vsr)], vsr)
    l2 = gated_db(v[int(6 * vsr):int(8 * vsr)], vsr)
    assert l2 - l1 > 15                                    # theo chênh lệch của giọng gốc (~22 dB)
    ducked, _ = sf.read(str(jd / "mix/bgm_ducked.wav"), dtype="float32", always_2d=True)
    bgm, _ = sf.read(str(jd / jobfile.BACKGROUND), dtype="float32", always_2d=True)
    n = min(len(ducked), len(bgm))
    assert np.allclose(ducked[:n].mean(axis=1), bgm[:n].mean(axis=1), atol=2e-3)
