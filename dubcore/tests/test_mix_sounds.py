"""Tiếng không lời giữa các câu lồng tiếng (dubcore.mix.sounds, docs/adr/1023)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest
import soundfile as sf

from dubcore.mix.render import original_voice
from dubcore.mix.sounds import VocalSoundPolicy, frame_power, vocal_sound_spans

SR = 44_100
DUR = 10.0


def _noise(rng: np.random.Generator, a: float, b: float, level_db: float, fade: float = 0.05) -> np.ndarray:
    n = int(round((b - a) * SR))
    x = rng.standard_normal(n) * 10 ** (level_db / 20.0)
    ramp = np.minimum(1.0, np.minimum(np.arange(n), np.arange(n)[::-1]) / max(1.0, fade * SR))
    return x * ramp


def _put(buf: np.ndarray, at: float, x: np.ndarray) -> None:
    i = int(round(at * SR))
    buf[i:i + len(x)] += x[: max(0, len(buf) - i)]


def _tone(a: float, b: float, amp: float = 0.2, hz: float = 220.0) -> np.ndarray:
    t = np.arange(int(round((b - a) * SR))) / SR
    return amp * np.sin(2 * np.pi * hz * t)


@pytest.fixture()
def stems(tmp_path: Path) -> dict[str, Any]:
    """Stem giọng: câu A [1, 3] có đuôi lời tới 3,25 rồi tiếng thở nhỏ tới 3,8; tiếng thở dài 4,5-5,3 giữa hai
    câu; câu B [6, 7,5]; tiếng click 10 ms ở 8,0; tiếng thở 8,6-9,2 dưới tiếng nhạc to (8,4-9,4)."""
    rng = np.random.default_rng(7)
    vocals = np.zeros(int(DUR * SR))
    _put(vocals, 1.0, _tone(1.0, 3.25))                    # lời câu A, mốc từ cuối sớm hơn 0,25 s
    _put(vocals, 3.25, _noise(rng, 3.25, 3.8, -42.0, fade=0.0))
    _put(vocals, 4.5, _noise(rng, 4.5, 5.3, -36.0))        # tiếng thở dài
    _put(vocals, 6.0, _tone(6.0, 7.5))                     # lời câu B
    _put(vocals, 8.0, np.full(int(0.01 * SR), 0.5))        # tiếng click
    _put(vocals, 8.6, _noise(rng, 8.6, 9.2, -45.0))        # tiếng thở bị nhạc lấp
    bgm = np.zeros(int(DUR * SR))
    _put(bgm, 8.4, _tone(8.4, 9.4, amp=0.3, hz=440.0))
    sf.write(str(tmp_path / "vocals.wav"), np.stack([vocals, vocals], axis=1).astype(np.float32), SR)
    sf.write(str(tmp_path / "bgm.wav"), np.stack([bgm, bgm], axis=1).astype(np.float32), SR)
    segments = [{"id": 1, "start": 1.0, "end": 3.0, "text": "a"},
                {"id": 2, "start": 6.0, "end": 7.5, "text": "b"}]
    return {"vocals": tmp_path / "vocals.wav", "bgm": tmp_path / "bgm.wav", "segments": segments,
            "dubbed": [(1.0, 3.0), (6.0, 7.5)]}


def _inside(spans: list[tuple[float, float]], a: float, b: float) -> bool:
    return any(s <= a and b <= e for s, e in spans)


def test_finds_sigh_and_breath_but_not_speech_tail_click_or_masked(stems: dict[str, Any]) -> None:
    found = vocal_sound_spans(stems["vocals"], stems["segments"], stems["dubbed"], bgm=stems["bgm"])
    spans = found.spans
    assert found.ref_db is not None and abs(found.ref_db - (-17.0)) < 1.0
    assert found.threshold_db == pytest.approx(-52.0, abs=1.0)
    # tiếng thở dài giữa hai câu, cả phần vào và tắt dần
    assert _inside(spans, 4.5, 5.3)
    sigh = next(s for s in spans if s[0] <= 4.5 <= s[1])
    assert 4.35 <= sigh[0] and sigh[1] <= 5.45, sigh
    # tiếng thở sau câu A: giữ, nhưng bắt đầu sau đuôi lời gốc (3,0-3,25 còn to bằng lời)
    breath = next(s for s in spans if s[0] < 3.7 < s[1])
    assert 3.25 <= breath[0] <= 3.35 and breath[1] >= 3.8, breath
    # không khoảng nào chạm khe câu lồng tiếng hay đuôi lời; tiếng click và tiếng bị nhạc lấp bị bỏ
    for s, e in spans:
        assert e <= 1.0 or s >= 3.25, (s, e)
        assert e <= 6.0 or s >= 7.5, (s, e)
        assert not (s < 8.01 and e > 8.0), (s, e)
        assert not (s < 9.2 and e > 8.6), (s, e)
    assert found.masked == 1


def test_sounds_never_overlap_where_vietnamese_voice_plays(stems: dict[str, Any]) -> None:
    """Giọng Việt của câu A tràn khe tới 4,8 s: tiếng thở dài chỉ còn phần sau đó, tiếng thở 3,25-3,8 mất."""
    spans = vocal_sound_spans(stems["vocals"], stems["segments"], stems["dubbed"], bgm=stems["bgm"],
                              busy=[(1.0, 4.8)]).spans
    assert all(s >= 4.8 or e <= 1.0 for s, e in spans), spans
    assert _inside(spans, 4.8, 5.3)


def test_without_bgm_masked_breath_is_kept(stems: dict[str, Any]) -> None:
    spans = vocal_sound_spans(stems["vocals"], stems["segments"], stems["dubbed"]).spans
    assert _inside(spans, 8.65, 9.15)


def test_disabled_missing_or_silent_stem(stems: dict[str, Any], tmp_path: Path) -> None:
    off = VocalSoundPolicy.from_cfg(False)
    assert not off.enabled
    assert vocal_sound_spans(stems["vocals"], stems["segments"], stems["dubbed"], off).spans == []
    assert vocal_sound_spans(tmp_path / "none.wav", stems["segments"], stems["dubbed"]).spans == []
    silent = tmp_path / "silent.wav"
    sf.write(str(silent), np.zeros((SR * 2, 2), np.float32), SR)
    assert vocal_sound_spans(silent, [], []).spans == []


def test_policy_from_cfg() -> None:
    assert VocalSoundPolicy.from_cfg(None) == VocalSoundPolicy()
    assert VocalSoundPolicy.from_cfg(True) == VocalSoundPolicy()
    p = VocalSoundPolicy.from_cfg({"below_speech_db": 30, "floor_db": -50, "tail_drop_db": -3,
                                   "enabled": True})
    assert p.below_speech_db == 30.0 and p.floor_db == -50.0 and p.tail_drop_db == 0.0
    assert VocalSoundPolicy.from_cfg({"enabled": False}).enabled is False


def test_frame_power_streams_whole_file(tmp_path: Path) -> None:
    x = np.zeros(int(SR * 1.0), np.float32)
    x[int(SR * 0.5):] = 0.5
    sf.write(str(tmp_path / "x.wav"), x, SR)
    power, frame = frame_power(tmp_path / "x.wav")
    assert frame == pytest.approx(0.02) and len(power) == 50
    assert power[:25].max() == 0.0 and power[25:] == pytest.approx(0.25)


def test_original_voice_merges_sounds() -> None:
    job = {"segments": [{"id": 1, "start": 1.0, "end": 2.0, "text": "x", "vi": "Câu.", "tts": {"audio": "a"}},
                        {"id": 2, "start": 2.5, "end": 3.0, "text": "啊", "vi": None, "keep_original": True}]}
    orig = original_voice(job, sounds=[(2.1, 2.45), (4.0, 4.5), (5.0, 4.0)])
    # câu giữ tiếng gốc đệm 0,1 s (2,4-3,1) gộp với tiếng thở 2,1-2,45
    assert orig.spans == [(2.1, 3.1), (4.0, 4.5)]
    assert orig.sounds == [(2.1, 2.45), (4.0, 4.5)]
    assert original_voice(job).sounds == []


def test_inner_pause_keeps_quiet_breath_but_not_speech(tmp_path: Path) -> None:
    """Câu lồng tiếng [1, 5] có hai cụm lời 1-2 s và 4-5 s. Trong khoảng ngừng: tiếng thở nhỏ 2,4-2,9 s
    (-42 dB) được phát lại; tiếng to bằng lời 3,2-3,6 s (chữ bị mốc lệch) thì không; chỗ giọng Việt phát thì
    không."""
    rng = np.random.default_rng(3)
    vocals = np.zeros(int(7.0 * SR))
    _put(vocals, 1.0, _tone(1.0, 2.0))
    _put(vocals, 2.4, _noise(rng, 2.4, 2.9, -42.0))
    _put(vocals, 3.2, _tone(3.2, 3.6))
    _put(vocals, 4.0, _tone(4.0, 5.0))
    path = tmp_path / "v.wav"
    sf.write(str(path), vocals.astype(np.float32), SR)
    segments = [{"id": 1, "start": 1.0, "end": 5.0, "text": "a",
                 "words": [{"w": "a", "start": 1.0, "end": 2.0}, {"w": "b", "start": 4.0, "end": 5.0}]}]
    openings = [(2.08, 3.92, 1.0, 5.0)]
    spans = vocal_sound_spans(path, segments, [(1.0, 5.0)], openings=openings).spans
    assert _inside(spans, 2.45, 2.85), spans
    assert all(e <= 3.2 or s >= 3.6 for s, e in spans), spans
    assert all(e <= 1.0 or s >= 2.0 for s, e in spans) and all(e <= 4.0 or s >= 5.0 for s, e in spans)
    assert vocal_sound_spans(path, segments, [(1.0, 5.0)]).spans == []          # không mở: như ADR 1023
    off = VocalSoundPolicy.from_cfg({"inner_pauses": False})
    assert vocal_sound_spans(path, segments, [(1.0, 5.0)], off, openings=openings).spans == []
    busy = vocal_sound_spans(path, segments, [(1.0, 5.0)], openings=openings, busy=[(1.0, 3.0)]).spans
    assert not any(s < 3.0 for s, _e in busy), busy


def test_inner_openings_from_phrases() -> None:
    from dubcore.mix.render import inner_openings

    words = [{"w": "a", "start": 1.0, "end": 2.0}, {"w": "b", "start": 2.1, "end": 2.5},
             {"w": "c", "start": 4.0, "end": 5.0}]
    job = {"segments": [{"id": 1, "start": 0.9, "end": 5.1, "text": "x", "vi": "Câu.", "words": words,
                         "tts": {"audio": "a.wav"}},
                        {"id": 2, "start": 6.0, "end": 9.0, "text": "y", "vi": None, "keep_original": True,
                         "words": [{"w": "d", "start": 6.0, "end": 6.5},
                                   {"w": "e", "start": 8.0, "end": 9.0}]}]}
    assert inner_openings(job) == [(2.58, 3.92, 0.9, 5.1)]
