"""Độ mạnh của câu gốc (dubcore.tts.intensity, docs/adr/1022): đặc trưng độ to, cao độ, độ gắng giọng; z theo
nhân vật; cache refs/emo/intensity.json; câu chồng lời, keep_original, quá ngắn không đo."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import soundfile as sf

from dubcore.tts import intensity as it

SR = 44_100


def voice(seconds: float, f0: float = 150.0, amp: float = 0.2, tilt: float = 1.5, sr: int = SR) -> np.ndarray:
    """Giọng giả: hoạ âm của f0 (biên độ 1 / k^tilt, tilt nhỏ là giọng gắng, sáng), bật tắt theo nhịp âm
    tiết."""
    t = np.arange(int(seconds * sr)) / sr
    sig = sum((1.0 / k ** tilt) * np.sin(2 * np.pi * f0 * k * t) for k in range(1, 30) if f0 * k < sr / 2)
    sig = sig / np.max(np.abs(sig))
    gate = (np.sin(2 * np.pi * 4.0 * t) > -0.3).astype(np.float32)
    return (amp * sig * (gate + 0.002)).astype(np.float32)


def test_line_features_pitch_loud_effort() -> None:
    base = it.line_features(voice(2.0, f0=150.0), SR)
    assert base is not None and base.pitch is not None
    assert base.pitch == pytest.approx(12 * math.log2(150 / 55), abs=0.5)
    louder = it.line_features(voice(2.0, f0=150.0, amp=0.4), SR)
    assert louder is not None and louder.loud - base.loud == pytest.approx(20 * math.log10(2), abs=0.5)
    higher = it.line_features(voice(2.0, f0=250.0), SR)
    assert higher is not None and higher.pitch == pytest.approx(12 * math.log2(250 / 55), abs=0.5)
    bright = it.line_features(voice(2.0, f0=150.0, tilt=0.8), SR)
    assert bright is not None and bright.effort > base.effort + 3.0
    assert it.line_features(np.zeros(SR, np.float32), SR) is None
    assert it.line_features(voice(0.05), SR) is None


def _feats(loud: float, pitch: float | None = 20.0, effort: float = -5.0) -> it.LineFeatures:
    return it.LineFeatures(loud=loud, pitch=pitch, effort=effort)


def test_intensity_z_per_speaker() -> None:
    feats = {i: _feats(-20.0 + 0.3 * i, 20.0 + 0.2 * i, -5.0) for i in range(1, 8)}   # SPK_0: 7 câu thường
    feats[8] = _feats(-8.0, 27.0, 1.0)                                                 # SPK_0 quát
    feats[20], feats[21] = _feats(-30.0), _feats(-10.0)                                # SPK_1: 2 câu
    feats[30] = _feats(-5.0)                                                           # SPK_2: 1 câu
    speakers = {i: "SPK_0" for i in range(1, 9)} | {20: "SPK_1", 21: "SPK_1", 30: "SPK_2"}
    z = it.intensity_z(feats, speakers)
    assert max(z, key=lambda i: z[i] if speakers[i] == "SPK_0" else -9) == 8 and z[8] > 2.0
    assert all(abs(z[i]) < 1.0 for i in range(1, 8))
    assert z[21] > 0 > z[20]                                    # 2 câu: độ trải mặc định, quanh trung vị
    assert 30 not in z                                          # 1 câu: không có độ mạnh
    # thiếu cao độ: chia lại trọng số; lỗi quãng tám chỉ đóng góp z cao độ tối đa 2
    feats2 = {i: _feats(-20.0, 20.0, -5.0) for i in range(1, 8)}
    feats2 |= {8: _feats(-20.0, 32.0, -5.0), 9: _feats(-20.0, None)}
    z2 = it.intensity_z(feats2, {i: "SPK_0" for i in range(1, 10)})
    assert z2[8] == pytest.approx(0.3 * 2.0 / 1.0, abs=1e-6) and z2[9] == pytest.approx(0.0, abs=1e-6)


def _job(tmp_path: Path) -> tuple[Path, list[dict[str, Any]]]:
    jd = tmp_path / "job"
    wav = np.zeros(int(30 * SR), np.float32)
    segs: list[dict[str, Any]] = []
    for k in range(6):
        a = 1.0 + 4.0 * k
        loud = k == 5
        chunk = voice(2.5, f0=230.0 if loud else 150.0, amp=0.5 if loud else 0.15, tilt=0.9 if loud else 1.6)
        wav[int(a * SR):int(a * SR) + len(chunk)] = chunk
        segs.append({"id": k + 1, "start": a, "end": a + 2.5, "speaker": "SPK_0"})
    segs.append({"id": 7, "start": 1.0, "end": 3.0, "speaker": "SPK_1", "flags": {"overlap": True}})
    segs.append({"id": 8, "start": 5.0, "end": 7.0, "speaker": "SPK_0", "keep_original": True})
    segs.append({"id": 9, "start": 9.0, "end": 9.3, "speaker": "SPK_0"})
    (jd / "stems").mkdir(parents=True)
    sf.write(str(jd / "stems" / "vocals.wav"), wav, SR, subtype="PCM_16")
    return jd, segs


def test_measure_lines_cache_and_filters(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    jd, segs = _job(tmp_path)
    feats = it.measure_lines(jd, segs, set())
    assert sorted(feats) == [1, 2, 3, 4, 5, 6]                  # bỏ chồng lời, keep_original, câu 0,3 s
    z = it.job_intensity(jd, segs, set())
    assert max(z, key=lambda i: z[i]) == 6 and z[6] > 1.5
    cache = json.loads((jd / "refs" / "emo" / "intensity.json").read_text())
    assert cache["v"] == it.INTENSITY_VERSION
    assert sorted(cache["lines"], key=int) == ["1", "2", "3", "4", "5", "6"]
    calls: list[int] = []
    real = it.line_features
    monkeypatch.setattr(it, "line_features", lambda w, sr: calls.append(1) or real(w, sr))
    assert it.measure_lines(jd, segs, set()) == feats and calls == []          # đọc cache
    segs[0] = {**segs[0], "end": 3.0}
    it.measure_lines(jd, segs, set())
    assert len(calls) == 1                                       # chỉ đo lại câu đổi mốc
    assert it.measure_lines(tmp_path / "khong-co", segs, set()) == {}
