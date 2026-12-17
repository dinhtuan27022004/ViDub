"""Adapter TTS giả "mock" (dubcore.adapters.mock.tts) theo mục Kiểm thử chung cho mọi adapter: đăng ký,
capabilities, vòng đời, wav mono PCM16 24 kHz, núm speed/total_duration có tác dụng, lỗi có mã, tất định theo
seed, chạy được với DurationController ở mức 1, 2, 3."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import soundfile as sf

from dubcore.core import registry
from dubcore.core.audio_utils import speech_bounds, speech_span
from dubcore.core.interfaces import AdapterError, TTSAdapter, TTSRequest, VoiceRef
from dubcore.core.interfaces import DurationControl as DC
from dubcore.tts.duration import DurationController, DurationPolicy, duration_factor_range


@pytest.fixture
def tts() -> Any:
    adapter = registry.create("tts", "mock", {})
    adapter.load()
    return adapter


def req(out: Path, text: str = "Sao giờ anh mới tới?", **kw: Any) -> TTSRequest:
    return TTSRequest(text=text, out_path=out, seed=kw.pop("seed", 1234), **kw)


def test_registration_capabilities_and_light_import() -> None:
    spec = registry.get_spec("tts", "mock")
    assert spec.venv == "core" and spec.cls.name == "mock"
    adapter = registry.create("tts", "mock", {})
    assert isinstance(adapter, TTSAdapter)
    caps = adapter.capabilities
    assert caps.clone and caps.clone_per_line and not caps.needs_ref_text
    assert caps.duration_controls == {DC.NONE, DC.SPEED, DC.TOTAL_DURATION}
    assert caps.speed_range == (0.5, 2.0) and caps.sample_rate == 24_000 and caps.languages == {"vi"}
    lo, hi = duration_factor_range(caps)
    assert 0.5 <= lo <= hi <= 2.0 and caps.license
    assert "torch" not in sys.modules


def test_lifecycle(tmp_path: Path) -> None:
    adapter = registry.create("tts", "mock", {})
    with pytest.raises(AdapterError) as ei:
        adapter.synthesize(req(tmp_path / "a.wav"))
    assert ei.value.code == "MODEL_NOT_LOADED"
    adapter.load()
    adapter.load()
    adapter.synthesize(req(tmp_path / "a.wav"))
    adapter.unload()
    with adapter:
        adapter.synthesize(req(tmp_path / "b.wav"))


def test_wav_format_and_natural_duration(tts: Any, tmp_path: Path) -> None:
    out = tmp_path / "x.wav"
    res = tts.synthesize(req(out))
    wav, sr = sf.read(str(out), dtype="float32")
    info = sf.info(str(out))
    assert sr == 24_000 and wav.ndim == 1 and info.subtype == "PCM_16"
    assert np.isfinite(wav).all() and float(np.abs(wav).max()) <= 1.0
    start, end = speech_bounds(wav, sr)
    assert start / sr <= 0.3 and (len(wav) - end) / sr <= 0.3
    assert speech_span(out) == pytest.approx(res.duration, abs=0.03)
    assert res.duration == pytest.approx(5 * 0.22, rel=0.06)  # 5 âm tiết × 0,22 s, dao động ±4%
    assert res.sample_rate == 24_000 and res.control is DC.NONE and res.meta["syllables"] == 5


def test_speed_knob_and_total_duration(tts: Any, tmp_path: Path) -> None:
    text = "Hôm nay trời đẹp quá, chúng ta đi dạo một vòng nhé."
    base = speech_span(tts.synthesize(req(tmp_path / "a.wav", text)).wav_path)
    fast = speech_span(tts.synthesize(req(tmp_path / "b.wav", text, control=DC.SPEED, speed=1.25)).wav_path)
    assert fast <= base * 0.88
    exact = tts.synthesize(req(tmp_path / "c.wav", text, control=DC.TOTAL_DURATION, target_duration=3.0))
    assert speech_span(exact.wav_path) == pytest.approx(3.0, abs=0.05)
    short = tts.synthesize(req(tmp_path / "d.wav", "Ừ.", control=DC.SPEED, speed=1.0))
    assert speech_span(short.wav_path) < 1.0


@pytest.mark.parametrize(
    ("kw", "code"),
    [
        ({"control": DC.TOKENS, "target_duration": 2.0}, "DURATION_CONTROL_UNSUPPORTED"),
        ({"lang": "en"}, "LANGUAGE_NOT_SUPPORTED"),
        ({"text": "..."}, "EMPTY_AUDIO"),
        ({"control": DC.TOTAL_DURATION}, "INVALID_TARGET_DURATION"),
        ({"control": DC.SPEED, "speed": 3.0}, "TTS_FAILED"),
        ({"ref": VoiceRef(wav_path=Path("/nonexistent/ref.wav"))}, "TTS_FAILED"),
    ],
)
def test_errors(tts: Any, tmp_path: Path, kw: dict[str, Any], code: str) -> None:
    with pytest.raises(AdapterError) as ei:
        tts.synthesize(req(tmp_path / "e.wav", **kw))
    assert ei.value.code == code


def test_deterministic_by_seed_and_voice(tts: Any, tmp_path: Path, tone: Any) -> None:
    a = tts.synthesize(req(tmp_path / "a.wav", seed=7))
    b = tts.synthesize(req(tmp_path / "b.wav", seed=7))
    assert (tmp_path / "a.wav").read_bytes() == (tmp_path / "b.wav").read_bytes() and a.duration == b.duration
    c = tts.synthesize(req(tmp_path / "c.wav", seed=8))
    assert c.duration != a.duration
    r1, r2 = tone(tmp_path / "r1.wav", 2.0, freq=150), tone(tmp_path / "r2.wav", 2.0, freq=230)
    v1 = tts.synthesize(req(tmp_path / "v1.wav", seed=7, ref=VoiceRef(wav_path=r1)))
    v2 = tts.synthesize(req(tmp_path / "v2.wav", seed=7, ref=VoiceRef(wav_path=r2)))
    assert v1.duration == v2.duration
    assert (tmp_path / "v1.wav").read_bytes() != (tmp_path / "v2.wav").read_bytes()


@pytest.mark.parametrize("mode", [1, 2, 3])
def test_duration_controller_modes(tts: Any, fast_tmp_path: Path, mode: int) -> None:
    ctrl = DurationController(tts, DurationPolicy())
    text = "Sao giờ anh mới tới, tôi đợi anh lâu lắm rồi đấy?"
    fit = ctrl.synthesize(req(fast_tmp_path / f"fit{mode}.wav", text), 3.2, duration_mode=mode)
    assert fit.meta["total_speedup"] <= 1.3 and abs(fit.meta["fit_error"]) < 0.25
    assert fit.strategy == ("regenerate" if mode == 1 else "native")
    tight = ctrl.synthesize(req(fast_tmp_path / f"tight{mode}.wav", text), 1.0, duration_mode=mode)
    assert tight.meta["too_long"] is True and tight.meta["total_speedup"] <= 1.3 + 1e-9
    manual = ctrl.synthesize(
        req(fast_tmp_path / f"m{mode}.wav", text), 3.0, duration_mode=1, duration_factor=1.25
    )
    assert manual.speed == pytest.approx(0.8) and manual.control is DC.SPEED
