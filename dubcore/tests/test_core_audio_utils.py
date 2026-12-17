"""speech_span, trim_silence và tiện ích WAV trên wav tổng hợp có lặng đầu cuối biết trước."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import numpy as np
import pytest
import soundfile as sf

from dubcore import audio as audio_pkg
from dubcore.core import audio_utils as au
from dubcore.core.interfaces import AdapterError

# speech_bounds dùng khung 25 ms, bước 10 ms: biên có tiếng lệch tối đa khoảng một khung.
FRAME_SLACK = 0.04


def test_speech_span_ignores_leading_and_trailing_silence(tmp_path: Path, tone: Callable[..., Path]) -> None:
    p = tone(tmp_path / "a.wav", 1.0, sr=16_000, lead=0.5, tail=0.3)
    assert sf.info(str(p)).duration == pytest.approx(1.8)
    span = au.speech_span(p)
    assert 1.0 <= span <= 1.0 + FRAME_SLACK


def test_speech_bounds_positions(tone: Callable[..., Path], tmp_path: Path) -> None:
    p = tone(tmp_path / "b.wav", 2.0, sr=24_000, lead=0.25, tail=0.5)
    wav, sr = sf.read(str(p), dtype="float32")
    start, end = au.speech_bounds(wav, sr)
    assert 0.25 - FRAME_SLACK <= start / sr <= 0.25
    assert 2.25 <= end / sr <= 2.25 + FRAME_SLACK


def test_silence_and_too_short_inputs() -> None:
    assert au.speech_bounds(np.zeros(16_000, np.float32), 16_000) == (0, 0)
    assert au.speech_bounds(np.full(16_000, 1e-6, np.float32), 16_000) == (0, 0)  # dưới -80 dBFS
    assert au.speech_bounds(np.ones(100, np.float32), 16_000) == (0, 0)  # ngắn hơn một khung


def test_top_db_threshold_excludes_quiet_noise(tmp_path: Path) -> None:
    sr = 16_000
    t = np.arange(sr) / sr
    loud = 0.5 * np.sin(2 * np.pi * 200 * t)
    quiet = 0.5e-3 * np.sin(2 * np.pi * 200 * t)  # -60 dB so với phần to
    wav = np.concatenate([quiet, loud, quiet]).astype(np.float32)
    p = tmp_path / "noise.wav"
    sf.write(str(p), wav, sr, subtype="FLOAT")
    assert 1.0 <= au.speech_span(p, top_db=40) <= 1.0 + FRAME_SLACK
    assert au.speech_span(p, top_db=80) >= 2.9


def test_stereo_is_mixed_down(tmp_path: Path, tone: Callable[..., Path]) -> None:
    p = tone(tmp_path / "st.wav", 1.5, sr=16_000, lead=0.2, tail=0.2, channels=2)
    assert 1.5 <= au.speech_span(p) <= 1.5 + FRAME_SLACK
    wav, sr = au.read_wav(p, mono=True)
    assert wav.ndim == 1 and sr == 16_000


def test_trim_silence_keeps_50ms_each_side(tmp_path: Path, tone: Callable[..., Path]) -> None:
    p = tone(tmp_path / "t.wav", 1.0, sr=24_000, lead=0.6, tail=0.9)
    new_len = au.trim_silence(p)
    info = sf.info(str(p))
    assert info.duration == pytest.approx(new_len)
    assert 1.1 <= new_len <= 1.1 + FRAME_SLACK
    assert info.subtype == "PCM_16" and info.samplerate == 24_000
    assert not list(tmp_path.glob("*.part"))
    assert 1.0 <= au.speech_span(p) <= 1.0 + FRAME_SLACK  # đo lại sau khi cắt vẫn như cũ


def test_trim_silence_on_silent_file_is_empty_audio(tmp_path: Path) -> None:
    p = tmp_path / "s.wav"
    sf.write(str(p), np.zeros(24_000, np.float32), 24_000)
    with pytest.raises(AdapterError) as ei:
        au.trim_silence(p)
    assert ei.value.code == "EMPTY_AUDIO"


def test_write_wav_is_atomic_and_clips(tmp_path: Path) -> None:
    p = tmp_path / "sub" / "w.wav"
    au.write_wav(p, np.array([0.0, 2.0, -3.0, 0.5], np.float32), 8000)
    wav, sr = au.read_wav(p)
    assert sr == 8000 and wav.max() <= 1.0 and wav.min() >= -1.0
    assert not list(p.parent.glob("*.part"))
    info = au.audio_info(p)
    assert (info.samplerate, info.channels, info.frames, info.format) == (8000, 1, 4, "WAV")
    assert au.audio_duration(p) == pytest.approx(4 / 8000)


def test_estimate_speech_seconds_counts_syllables_and_pauses() -> None:
    ident: Callable[[str], str] = lambda s: s  # noqa: E731
    assert au.estimate_speech_seconds("Sao giờ anh mới tới?", normalize=ident) == pytest.approx(5 * 0.22)
    # dấu phẩy giữa câu là một chỗ nghỉ; dấu câu cuối không tính
    assert au.estimate_speech_seconds("Đường kẹt xe quá, xin lỗi nhé.", normalize=ident) == pytest.approx(
        7 * 0.22 + 0.15
    )
    assert au.estimate_speech_seconds("Ừ.", normalize=ident) == pytest.approx(0.3)  # min_s
    assert au.estimate_speech_seconds("một hai ba", sec_per_syllable=0.3, normalize=ident) == pytest.approx(
        0.9
    )


def test_estimate_speech_seconds_default_normalizer() -> None:
    # Có dubcore.text.vi_normalize thì đọc số thành chữ; chưa có thì mỗi chữ số một âm tiết.
    value = au.estimate_speech_seconds("Năm 2026")
    assert value >= 0.22 * 3


def test_fallback_normalizer() -> None:
    out = au._fallback_normalize("Café 12")  # NFD -> NFC
    assert "Café" in out
    assert out.split()[-2:] == ["1", "2"]


def test_resample_and_ensure_format(tmp_path: Path, tone: Callable[..., Path], require_ffmpeg: str) -> None:
    src = tone(tmp_path / "a16.wav", 1.0, sr=16_000, channels=2)
    out = au.resample_wav(src, tmp_path / "a24.wav", 24_000)
    info = au.audio_info(out)
    assert (info.samplerate, info.channels) == (24_000, 1)
    assert info.duration == pytest.approx(1.0, abs=0.01)
    before = out.stat().st_mtime_ns
    assert (
        au.ensure_wav_format(out, 24_000) == out and out.stat().st_mtime_ns == before
    )  # đã đúng: giữ nguyên
    au.ensure_wav_format(src, 24_000)  # đổi tại chỗ
    assert (au.audio_info(src).samplerate, au.audio_info(src).channels) == (24_000, 1)
    assert not list(tmp_path.glob("*.part"))


def test_resample_failure_is_ffmpeg_failed(tmp_path: Path, require_ffmpeg: str) -> None:
    bad = tmp_path / "bad.wav"
    bad.write_bytes(b"not audio")
    with pytest.raises(AdapterError) as ei:
        au.resample_wav(bad, tmp_path / "o.wav", 16_000)
    assert ei.value.code == "FFMPEG_FAILED"
    assert not (tmp_path / "o.wav.part").exists()


def test_cut_wav(tmp_path: Path, tone: Callable[..., Path], require_ffmpeg: str) -> None:
    src = tone(tmp_path / "v.wav", 3.0, sr=44_100, channels=2)
    out = au.cut_wav(src, tmp_path / "refs" / "lines" / "12.wav", 0.5, 1.75, sr=24_000)
    info = au.audio_info(out)
    assert (info.samplerate, info.channels) == (24_000, 1)
    assert info.duration == pytest.approx(1.25, abs=0.01)
    same = au.cut_wav(src, tmp_path / "keep.wav", 1.0, 2.0, mono=False)
    assert au.audio_info(same).channels == 2 and au.audio_info(same).samplerate == 44_100
    with pytest.raises(AdapterError):
        au.cut_wav(src, tmp_path / "x.wav", 2.0, 1.0)
    with pytest.raises(AdapterError):
        au.cut_wav(src, tmp_path / "x.wav", 10.0, 11.0)


def test_audio_package_reexports_core_helpers() -> None:
    names: dict[str, Any] = {
        "speech_span": au.speech_span,
        "trim_silence": au.trim_silence,
        "speech_bounds": au.speech_bounds,
        "estimate_speech_seconds": au.estimate_speech_seconds,
        "cut_wav": au.cut_wav,
    }
    for name, fn in names.items():
        assert getattr(audio_pkg, name) is fn


def test_long_file_measures_quickly(tmp_path: Path) -> None:
    sr = 16_000
    wav = np.zeros(sr * 120, np.float32)
    t = np.arange(sr * 60) / sr
    wav[sr * 30 : sr * 90] = 0.3 * np.sin(2 * np.pi * 150 * t)
    start, end = au.speech_bounds(wav, sr)
    assert (end - start) / sr == pytest.approx(60.0, abs=FRAME_SLACK)
