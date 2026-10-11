"""Chọn mẫu giọng (dubcore.tts.refs): line_ref của clone_per_line (cắt, dùng lại, lùi too_short, overlap,
noisy), choose_ref theo voice_mode và capabilities, ước lượng SNR, câu chồng lời, đoán ngôn ngữ lời mẫu."""

from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import soundfile as sf

from dubcore.core.interfaces import AdapterError, StageError, TTSCapabilities
from dubcore.core.interfaces import DurationControl as DC
from dubcore.tts.refs import (
    LineRefPolicy,
    choose_ref,
    estimate_snr_db,
    file_digest,
    guess_lang,
    line_ref,
    overlapping_ids,
    segment_overlaps,
)

SR = 44_100
CAPS = TTSCapabilities(
    languages=frozenset({"vi"}),
    sample_rate=24_000,
    clone=True,
    clone_per_line=True,
    duration_controls=frozenset({DC.NONE}),
)


def speech_like(seconds: float, sr: int = SR, freq: float = 180.0) -> np.ndarray:
    """Tiếng giả: hoạ âm bật/tắt theo nhịp âm tiết (4 Hz), phần tắt gần lặng nên SNR cao."""
    t = np.arange(int(seconds * sr)) / sr
    gate = (np.sin(2 * np.pi * 4.0 * t) > -0.2).astype(np.float32)
    sig = 0.3 * (np.sin(2 * np.pi * freq * t) + 0.4 * np.sin(4 * np.pi * freq * t))
    return (sig * (gate + 0.003)).astype(np.float32)


def write_vocals(path: Path, total: float, regions: list[tuple[float, float, str]]) -> Path:
    wav = np.zeros(int(total * SR), np.float32)
    rng = np.random.default_rng(0)
    for start, end, kind in regions:
        a, b = int(start * SR), int(end * SR)
        wav[a:b] = (
            speech_like(end - start)[: b - a]
            if kind == "speech"
            else (0.2 * rng.standard_normal(b - a)).astype(np.float32)
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), np.repeat(wav[:, None], 2, axis=1), SR, subtype="PCM_16")
    return path


SPEAKER = {
    "name": "Nhân vật 2",
    "voice_mode": "clone_per_line",
    "ref_audio": "refs/SPK_1.wav",
    "ref_text": "路上堵车了，对不起。",
    "ref_lang": "zh",
}


@pytest.fixture
def job_dir(tmp_path: Path, tone: Any) -> Path:
    jd = tmp_path / "jobs" / "job_7k2m9qxa"
    write_vocals(
        jd / "stems" / "vocals.wav",
        40.0,
        [(1.0, 4.0, "speech"), (5.0, 6.5, "speech"), (8.0, 11.0, "noise"), (12.0, 32.0, "speech")],
    )
    tone(jd / "refs" / "SPK_1.wav", 6.0)
    tone(jd / "refs" / "SPK_0.wav", 6.0, freq=300)
    return jd


def seg(idx: int, start: float, end: float, **kw: Any) -> dict[str, Any]:
    return {"id": idx, "start": start, "end": end, "speaker": "SPK_1", "text": f"câu gốc {idx}", **kw}


def test_estimate_snr(tmp_path: Path) -> None:
    clean = tmp_path / "clean.wav"
    sf.write(str(clean), speech_like(3.0, 24_000), 24_000)
    noisy = tmp_path / "noisy.wav"
    sf.write(str(noisy), (0.2 * np.random.default_rng(1).standard_normal(72_000)).astype(np.float32), 24_000)
    silent = tmp_path / "silent.wav"
    sf.write(str(silent), np.zeros(24_000, np.float32), 24_000)
    assert estimate_snr_db(clean) > 30 and estimate_snr_db(noisy) < 15 and estimate_snr_db(silent) == 0.0


def test_line_ref_cuts_and_reuses(job_dir: Path) -> None:
    ref, reason = line_ref(job_dir, seg(12, 1.0, 4.0), SPEAKER, "zh")
    out = job_dir / "refs" / "lines" / "12.wav"
    assert reason is None and ref.wav_path == out and ref.text == "câu gốc 12" and ref.lang == "zh"
    info = sf.info(str(out))
    assert info.samplerate == 24_000 and info.channels == 1 and info.duration == pytest.approx(3.0, abs=0.01)
    meta = json.loads((job_dir / "refs" / "lines" / "12.json").read_text(encoding="utf-8"))
    assert meta["start"] == 1.0 and meta["end"] == 4.0 and meta["snr_db"] > 15
    stamp = out.stat().st_mtime_ns
    os.utime(out, ns=(stamp - 10**9, stamp - 10**9))
    stamp = out.stat().st_mtime_ns
    line_ref(job_dir, seg(12, 1.0, 4.0), SPEAKER, "zh")
    assert out.stat().st_mtime_ns == stamp  # mốc không đổi: dùng lại file
    line_ref(job_dir, seg(12, 1.0, 3.5), SPEAKER, "zh")
    assert out.stat().st_mtime_ns != stamp  # mốc đổi: cắt lại
    assert sf.info(str(out)).duration == pytest.approx(2.5, abs=0.01)


def test_line_ref_fallbacks(job_dir: Path) -> None:
    ref, reason = line_ref(job_dir, seg(13, 5.0, 6.5), SPEAKER, "zh")
    assert reason == "too_short" and ref.wav_path == job_dir / "refs" / "SPK_1.wav"
    assert ref.text == "路上堵车了，对不起。" and ref.lang == "zh"
    assert line_ref(job_dir, seg(14, 1.0, 4.0, flags={"overlap": True}), SPEAKER, "zh")[1] == "overlap"
    assert line_ref(job_dir, seg(15, 1.0, 4.0), SPEAKER, "zh", overlap=True)[1] == "overlap"
    assert line_ref(job_dir, seg(16, 8.0, 11.0), SPEAKER, "zh")[1] == "noisy"
    assert line_ref(job_dir, seg(17, 5.0, 6.5), SPEAKER, "zh", min_sec=1.0)[1] is None


def test_line_ref_caps_long_lines(job_dir: Path) -> None:
    ref, reason = line_ref(job_dir, seg(20, 12.0, 32.0), SPEAKER, "zh")
    assert reason is None and sf.info(str(ref.wav_path)).duration == pytest.approx(15.0, abs=0.01)


def test_line_ref_missing_inputs(job_dir: Path) -> None:
    (job_dir / "stems" / "vocals.wav").unlink()
    with pytest.raises(StageError) as ei:
        line_ref(job_dir, seg(12, 1.0, 4.0), SPEAKER, "zh")
    assert ei.value.code == "TTS_FAILED" and ei.value.details["adapter_code"] == "VOCALS_MISSING"
    with pytest.raises(StageError) as ei:
        line_ref(job_dir, seg(12, 1.0, 4.0), {**SPEAKER, "ref_audio": "refs/SPK_9.wav"}, "zh", label="SPK_9")
    assert ei.value.details["adapter_code"] == "REF_AUDIO_MISSING" and ei.value.details["speaker"] == "SPK_9"


def test_overlaps() -> None:
    segs = [seg(1, 0.0, 2.0), seg(2, 1.5, 3.0), seg(3, 3.0, 4.0), seg(4, 5.0, 6.0), seg(5, 5.995, 7.0)]
    assert overlapping_ids(segs) == {1, 2}
    assert segment_overlaps({"id": 9, "flags": {"overlap": True}}) is True
    assert segment_overlaps({"id": 1}, {1}) is True and segment_overlaps({"id": 3}, {1}) is False


@pytest.mark.parametrize(
    ("text", "lang"),
    [("你好吗", "zh"), ("Xin chào", "vi"), ("Hello there", "en"), ("", None), (None, None), ("123", None)],
)
def test_guess_lang(text: str | None, lang: str | None) -> None:
    assert guess_lang(text) == lang


SPEAKERS = {
    "SPK_0": {
        "name": "A",
        "voice_mode": "clone",
        "ref_audio": "refs/SPK_0.wav",
        "ref_text": "I never said that",
        "ref_lang": "en",
        "ref_duration": 6.0,
    },
    "SPK_1": SPEAKER,
    "SPK_2": {
        "name": "C",
        "voice_mode": "voice",
        "voice_id": "voice_3h8d1x7k",
        "voice_ref_text": "Hôm nay tôi đọc thử vài câu.",
    },
    "SPK_3": {"name": "D", "voice_mode": "voice", "voice_id": None},
}


def test_choose_ref_by_voice_mode(job_dir: Path, tmp_path: Path, tone: Any) -> None:
    voices = tmp_path / "voices"
    tone(voices / "voice_3h8d1x7k.wav", 5.0, freq=250)
    clone = choose_ref(job_dir, seg(1, 1.0, 4.0, speaker="SPK_0"), SPEAKERS, CAPS, "mock", "zh", voices)
    assert clone.ref is not None and clone.ref.wav_path == job_dir / "refs" / "SPK_0.wav"
    assert (clone.ref.text, clone.ref.lang, clone.ref.duration) == ("I never said that", "en", 6.0)
    assert clone.voice_mode == "clone" and clone.hash_path == "refs/SPK_0.wav" and clone.info is None
    assert clone.digest == file_digest(job_dir / "refs" / "SPK_0.wav")
    line = choose_ref(job_dir, seg(12, 1.0, 4.0), SPEAKERS, CAPS, "mock", "zh", voices)
    assert (
        line.info == {"source": "line", "audio": "refs/lines/12.wav"}
        and line.hash_path == "refs/lines/12.wav"
    )
    back = choose_ref(job_dir, seg(13, 5.0, 6.5), SPEAKERS, CAPS, "mock", "zh", voices)
    assert back.info == {"source": "speaker", "fallback": "too_short"} and back.hash_path == "refs/SPK_1.wav"
    voice = choose_ref(job_dir, seg(2, 1.0, 4.0, speaker="SPK_2"), SPEAKERS, CAPS, "mock", "zh", voices)
    assert voice.ref is not None and voice.ref.wav_path == voices / "voice_3h8d1x7k.wav"
    assert voice.hash_path == "voices/voice_3h8d1x7k.wav" and voice.ref.lang == "vi"
    assert voice.ref.text == "Hôm nay tôi đọc thử vài câu."


def test_choose_ref_errors(job_dir: Path, tmp_path: Path) -> None:
    voices = tmp_path / "voices"
    with pytest.raises(StageError) as ei:
        choose_ref(job_dir, seg(3, 1.0, 4.0, speaker="SPK_3"), SPEAKERS, CAPS, "mock", "zh", voices)
    assert ei.value.details["adapter_code"] == "VOICE_MISSING"
    with pytest.raises(StageError) as ei:
        choose_ref(job_dir, seg(2, 1.0, 4.0, speaker="SPK_2"), SPEAKERS, CAPS, "mock", "zh", voices)
    assert ei.value.details["adapter_code"] == "VOICE_NOT_FOUND"
    no_line = replace(CAPS, clone_per_line=False)
    with pytest.raises(AdapterError) as ei2:
        choose_ref(job_dir, seg(12, 1.0, 4.0), SPEAKERS, no_line, "f5x", "zh", voices)
    assert ei2.value.code == "INVALID_ADAPTER_PARAMS" and ei2.value.details["speakers"] == ["SPK_1"]
    with pytest.raises(StageError) as ei:
        choose_ref(job_dir, seg(4, 1.0, 4.0, speaker="SPK_7"), SPEAKERS, CAPS, "mock", "zh", voices)
    assert ei.value.details["adapter_code"] == "SPEAKER_MISSING"


def test_choose_ref_non_clone_adapter_ignores_voices(job_dir: Path) -> None:
    caps = replace(CAPS, clone=False, clone_per_line=False)
    choice = choose_ref(job_dir, seg(3, 1.0, 4.0, speaker="SPK_3"), SPEAKERS, caps, "mms_tts_vie", "zh", None)
    assert choice.ref is None and choice.voice_mode is None and choice.hash_path == "" and choice.info is None


def test_choose_ref_policy_and_max_ref_seconds(job_dir: Path) -> None:
    caps = replace(CAPS, max_ref_seconds=12.0)
    choice = choose_ref(job_dir, seg(20, 12.0, 32.0), SPEAKERS, caps, "f5", "zh", None)
    assert choice.ref is not None and sf.info(str(choice.ref.wav_path)).duration == pytest.approx(
        12.0, abs=0.01
    )
    strict = LineRefPolicy(min_sec=4.0)
    assert choose_ref(job_dir, seg(12, 1.0, 4.0), SPEAKERS, CAPS, "m", "zh", None, policy=strict).info == {
        "source": "speaker",
        "fallback": "too_short",
    }
    assert LineRefPolicy.from_cfg({"line_ref": {"min_snr_db": 20}}).min_snr_db == 20.0
    with pytest.raises(AdapterError):
        LineRefPolicy.from_cfg({"line_ref": {"bogus": 1}})


def test_file_digest_tracks_content(tmp_path: Path) -> None:
    p = tmp_path / "a.wav"
    p.write_bytes(b"one")
    first = file_digest(p)
    p.write_bytes(b"two")
    os.utime(p, ns=(1, 1))
    assert file_digest(p) != first
