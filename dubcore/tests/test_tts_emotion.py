"""Mẫu cảm xúc theo câu (dubcore.tts.emotion, docs/adr/1020): cắt refs/emo/{idx}.wav từ vocals và dùng lại,
lùi too_short, overlap, noisy, vocals_missing, câu kêu liền hơi không bị coi là ồn, cấu hình, phần hash."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from dubcore.core.interfaces import AdapterError
from dubcore.tts.emotion import (
    EmotionPolicy,
    EmotionRef,
    build_intense_ref,
    build_soft_ref,
    emotion_ref,
    intense_ref_path,
    neighbor_bounds,
    short_window,
    soft_candidates,
)
from dubcore.tts.hashing import tts_hash
from dubcore.tts.ref_condition import RefConditioning

SR = 44_100
ON = EmotionPolicy(enabled=True, alpha=0.7)


def speech_like(seconds: float, sr: int = SR) -> np.ndarray:
    t = np.arange(int(seconds * sr)) / sr
    gate = (np.sin(2 * np.pi * 4.0 * t) > -0.2).astype(np.float32)
    return (0.3 * np.sin(2 * np.pi * 180 * t) * (gate + 0.003)).astype(np.float32)


def scream(seconds: float, sr: int = SR) -> np.ndarray:
    """Tiếng kêu liền hơi: không có khoảng lặng bên trong."""
    t = np.arange(int(seconds * sr)) / sr
    return (0.5 * np.sin(2 * np.pi * 420 * t)).astype(np.float32)


@pytest.fixture
def job_dir(tmp_path: Path) -> Path:
    jd = tmp_path / "job_7k2m9qxa"
    wav = np.zeros(int(20 * SR), np.float32)
    rng = np.random.default_rng(0)
    wav[int(1 * SR):int(4 * SR)] = speech_like(3.0)
    wav[int(6 * SR):int(6.8 * SR)] = scream(0.8)                     # quanh nó là lặng
    wav[int(9 * SR):int(13 * SR)] = (0.2 * rng.standard_normal(4 * SR)).astype(np.float32)
    (jd / "stems").mkdir(parents=True)
    sf.write(str(jd / "stems" / "vocals.wav"), np.repeat(wav[:, None], 2, axis=1), SR, subtype="PCM_16")
    return jd


def seg(idx: int, start: float, end: float, **kw: object) -> dict[str, object]:
    return {"id": idx, "start": start, "end": end, "speaker": "SPK_0", **kw}


def test_cuts_line_from_vocals_and_reuses(job_dir: Path) -> None:
    emo = emotion_ref(job_dir, seg(3, 1.0, 4.0), ON)
    assert emo.path == job_dir / "refs" / "emo" / "3.wav" and emo.rel == "refs/emo/3.wav"
    assert emo.reason is None and emo.alpha == 0.7 and len(emo.digest) > 0
    info = sf.info(str(emo.path))
    assert (info.samplerate, info.channels) == (24_000, 1) and info.duration == pytest.approx(3.0, abs=0.01)
    assert emo.info() == {"audio": "refs/emo/3.wav", "alpha": 0.7}
    assert emo.hash_part() == {"digest": emo.digest, "alpha": 0.7}
    mtime = emo.path.stat().st_mtime_ns
    assert emotion_ref(job_dir, seg(3, 1.0, 4.0), ON).digest == emo.digest
    assert emo.path.stat().st_mtime_ns == mtime                              # dùng lại, không cắt lại
    again = emotion_ref(job_dir, seg(3, 1.0, 3.5), ON)                       # đổi mốc: cắt lại
    assert sf.info(str(again.path)).duration == pytest.approx(2.5, abs=0.01)


def test_short_scream_kept_as_emotion(job_dir: Path) -> None:
    """Câu kêu 0,8 giây liền hơi: đo SNR riêng đoạn câu thì nền ồn là chính tiếng kêu; đo cả 0,5 giây lặng
    hai bên thì đúng là câu sạch."""
    emo = emotion_ref(job_dir, seg(5, 6.0, 6.8), ON)
    assert emo.path is not None and emo.reason is None


def test_short_line_window() -> None:
    """docs/adr/1022: câu ngắn nới đều tới 0,8 s; chạm câu bên cạnh (trừ 0,05 s) thì bù sang bên kia; hết chỗ
    thì giữ phần nới được."""
    assert short_window(5.0, 5.2, (0.0, 10.0), ON) == pytest.approx((4.7, 5.5))
    assert short_window(5.0, 5.2, (4.9, 10.0), ON) == pytest.approx((4.95, 5.75))
    assert short_window(5.0, 5.2, (4.9, 5.4), ON) == pytest.approx((4.95, 5.35))
    assert short_window(5.0, 5.2, None, ON) == (5.0, 5.2)
    assert short_window(5.0, 5.2, (5.1, 5.1), ON) == (5.0, 5.2)               # câu chồng: không nới
    segs = [seg(1, 1.0, 2.0), seg(2, 2.5, 2.7), seg(3, 2.6, 4.0), seg(4, 6.0, 6.2)]
    b = neighbor_bounds(segs)
    assert b[1] == (0.0, 2.5) and b[2] == (2.0, 2.6) and b[3] == (2.7, 6.0) and b[4] == (4.0, float("inf"))


def test_fallbacks(job_dir: Path, tmp_path: Path) -> None:
    assert emotion_ref(job_dir, seg(1, 1.0, 1.3), ON).info() == {"fallback": "too_short"}   # không có biên
    short = emotion_ref(job_dir, seg(7, 1.0, 1.3), ON, bounds=(0.0, 4.5))
    assert short.extended and short.info()["extended"] is True
    assert sf.info(str(short.path)).duration == pytest.approx(0.8, abs=0.01)
    assert emotion_ref(job_dir, seg(8, 1.0, 1.3), ON, bounds=(0.9, 1.4)).reason == "too_short"
    assert emotion_ref(job_dir, seg(2, 1.0, 4.0), ON, overlap=True).reason == "overlap"
    assert emotion_ref(job_dir, seg(2, 1.0, 4.0, flags={"overlap": True}), ON).reason == "overlap"
    noisy = emotion_ref(job_dir, seg(4, 9.5, 12.5), ON)
    assert noisy.reason == "noisy" and noisy.path is None and noisy.hash_part() is None
    assert emotion_ref(tmp_path / "khong-co", seg(1, 1.0, 4.0), ON).reason == "vocals_missing"
    long = emotion_ref(job_dir, seg(6, 1.0, 19.0), EmotionPolicy(enabled=True, max_sec=4.0))
    assert long.path is not None and sf.info(str(long.path)).duration == pytest.approx(4.0, abs=0.01)


def test_policy_from_cfg() -> None:
    assert EmotionPolicy.from_cfg({}) == EmotionPolicy(enabled=False)
    pol = EmotionPolicy.from_cfg({"emotion": {"enabled": True, "alpha": 0.5, "min_snr_db": 8,
                                              "adaptive": True, "intense_ref": True, "intense_z": 0.7}})
    assert pol.enabled and pol.alpha == 0.5 and pol.min_snr_db == 8.0 and pol.adaptive and pol.intense_ref
    assert pol.intense_z == 0.7
    for bad in ({"alpha": 1.5}, {"min_sec": 0}, {"bogus": 1}, {"alpha": "x"}, {"adaptive": 1},
                {"alpha": True}, {"alpha_min": 0.9, "alpha_max": 0.6}, {"intense_min_speech_s": 9.0}):
        with pytest.raises(AdapterError) as ei:
            EmotionPolicy.from_cfg({"emotion": {"enabled": True, **bad}})
        assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_hash_unchanged_without_emotion() -> None:
    base = dict(vi="Đi thôi!", voice_mode="clone", ref_path="refs/SPK_0.cond.wav", ref_digest="ab",
                target_duration=1.2, duration_mode=2, adapter="indextts25_vi", checkpoint="{}", seed=1234)
    plain = tts_hash(**base)
    assert tts_hash(**base, emotion=None) == plain
    with_emo = tts_hash(**base, emotion=EmotionRef(Path("x"), 0.7, digest="cd").hash_part())
    assert with_emo != plain
    assert tts_hash(**base, emotion=EmotionRef(Path("x"), 0.9, digest="cd").hash_part()) != with_emo


def test_line_alpha() -> None:
    fixed = EmotionPolicy(enabled=True, alpha=0.7)
    assert fixed.line_alpha(2.0) == 0.7 and fixed.line_alpha(None) == 0.7
    pol = EmotionPolicy(enabled=True, adaptive=True, alpha=0.7, alpha_min=0.6, alpha_max=0.9, full_z=1.5)
    assert pol.line_alpha(None) == 0.7                       # chưa biết độ mạnh: alpha cố định
    assert pol.line_alpha(0.0) == 0.6 and pol.line_alpha(-3.0) == 0.9 and pol.line_alpha(5.0) == 0.9
    assert pol.line_alpha(0.75) == 0.75                                      # giữa khoảng
    assert pol.line_alpha(0.8) == 0.75                                       # làm tròn bước 0,05
    assert pol.line_alpha(1.0, z_ref=1.0) == 0.6                             # câu giống mẫu mạnh được ghép


def intense_job(tmp_path: Path, n_loud: int = 2,
                conf: float = 0.9) -> tuple[Path, list[dict[str, object]], dict[int, float]]:
    jd = tmp_path / "job"
    wav = np.zeros(int(30 * SR), np.float32)
    segs: list[dict[str, object]] = []
    z: dict[int, float] = {}
    for k in range(6):
        a = 1.0 + 4.0 * k
        loud = k < n_loud
        chunk = (2.0 if loud else 1.0) * speech_like(2.5)
        wav[int(a * SR):int(a * SR) + len(chunk)] = chunk
        segs.append({"id": k + 1, "start": a, "end": a + 2.5, "speaker": "SPK_0", "speaker_confidence": conf})
        z[k + 1] = 1.5 - 0.1 * k if loud else -0.2
    (jd / "stems").mkdir(parents=True)
    sf.write(str(jd / "stems" / "vocals.wav"), wav, SR, subtype="PCM_16")
    return jd, segs, z


def test_build_intense_ref(tmp_path: Path) -> None:
    pol = EmotionPolicy(enabled=True, intense_ref=True, intense_z=0.6, intense_min_speech_s=2.0)
    cond = RefConditioning()
    jd, segs, z = intense_job(tmp_path)
    ir = build_intense_ref(jd, "SPK_0", segs, z, pol, cond, set())
    assert ir is not None and ir.path == intense_ref_path(jd, "SPK_0")
    assert ir.rel == "refs/SPK_0.intense.cond.wav"
    assert ir.lines == (1, 2) and 1.4 <= ir.center <= 1.5 and ir.speech_s >= 2.0
    info = sf.info(str(ir.path))
    assert (info.samplerate, info.channels) == (24_000, 1)
    assert ir.meta()["ref_intense"] is True and ir.meta()["ref_file"] == ir.rel
    mtime = ir.path.stat().st_mtime_ns
    again = build_intense_ref(jd, "SPK_0", segs, z, pol, cond, set())
    assert again is not None and again.digest == ir.digest and ir.path.stat().st_mtime_ns == mtime   # cache
    assert build_intense_ref(jd, "SPK_0", segs, z, pol, cond, {1, 2}) is None       # câu mạnh chồng lời
    assert build_intense_ref(jd, "SPK_1", segs, z, pol, cond, set()) is None        # không có câu


def test_intense_ref_needs_enough_trusted_speech(tmp_path: Path) -> None:
    pol = EmotionPolicy(enabled=True, intense_ref=True, intense_z=0.6, intense_min_speech_s=3.0)
    jd, segs, z = intense_job(tmp_path, n_loud=1)
    assert build_intense_ref(jd, "SPK_0", segs, z, pol, RefConditioning(), set()) is None   # 1 câu < 3 s lời
    meta = json.loads(intense_ref_path(jd, "SPK_0").with_suffix(".json").read_text())
    assert meta["lines"] == [] and not intense_ref_path(jd, "SPK_0").exists()
    jd2, segs2, z2 = intense_job(tmp_path / "b", conf=0.5)       # máy gán người nói chưa chắc
    loose = EmotionPolicy(enabled=True, intense_ref=True, intense_min_speech_s=2.0)
    assert build_intense_ref(jd2, "SPK_0", segs2, z2, loose, RefConditioning(), set()) is None
    segs2 = [{**s, "speaker_source": "user"} for s in segs2]                         # người dùng đã gán: tin
    assert build_intense_ref(jd2, "SPK_0", segs2, z2, loose, RefConditioning(), set()) is not None


def test_soft_ref_joins_quiet_lines_loudest_first(job_dir: Path) -> None:
    """Mẫu giọng nhỏ (ADR 1039): chỉ câu nhỏ hơn mẫu thường từ soft_db, câu to nhất trước; thiếu lời thì
    None."""
    segs = [{"id": 1, "start": 1.0, "end": 2.5, "speaker": "SPK_0", "asr_confidence": 0.9},
            {"id": 2, "start": 2.5, "end": 4.0, "speaker": "SPK_0", "asr_confidence": 0.9},
            {"id": 3, "start": 6.0, "end": 6.8, "speaker": "SPK_0", "asr_confidence": 0.9},
            {"id": 4, "start": 9.0, "end": 13.0, "speaker": "SPK_1", "asr_confidence": 0.9}]
    below = {1: 14.0, 2: 10.0, 3: 0.5, 4: 20.0}
    pol = EmotionPolicy(enabled=True, soft_ref=True, soft_min_speech_s=1.0, min_snr_db=0.0)
    assert [s["id"] for s in soft_candidates(segs, "SPK_0", below, pol, set())] == [2, 1]
    assert [s["id"] for s in soft_candidates(segs, "SPK_0", below, pol, {2})] == [1]
    ref = build_soft_ref(job_dir, "SPK_0", segs, below, pol, RefConditioning(), set())
    assert ref is not None and ref.soft and ref.rel == "refs/SPK_0.soft.cond.wav" and ref.path.is_file()
    assert ref.meta()["ref_soft"] is True
    need_more = EmotionPolicy(enabled=True, soft_ref=True, soft_min_speech_s=6.0, min_snr_db=0.0)
    assert build_soft_ref(job_dir, "SPK_0", segs, below, need_more, RefConditioning(), set()) is None
