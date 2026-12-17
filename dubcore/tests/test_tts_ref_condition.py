"""Làm sạch mẫu giọng trước khi sinh (dubcore.tts.ref_condition, docs/adr/0996): rút khoảng lặng dài, chuẩn
hoá độ to và giới hạn đỉnh, ghép thêm câu liền mạch của nhân vật từ stems/vocals.wav khi mẫu ngắn hoặc thưa
lời, bỏ mẫu gốc thưa lời khi đã đủ câu thay, cache theo nội dung và tham số, tham số sai là
INVALID_ADAPTER_PARAMS."""

from __future__ import annotations

import json
import math
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import soundfile as sf

from dubcore.core.interfaces import AdapterError, VoiceRef
from dubcore.tts.ref_condition import (
    RefConditioning,
    active_frames,
    compress_silences,
    cond_path_for,
    condition_ref,
    frame_db,
    looped_ref,
    speech_activity,
)

SR = 24_000
VOCALS_SR = 44_100


def burst(seconds: float, sr: int = SR, freq: float = 160.0, amp: float = 0.3) -> np.ndarray:
    """Lời giả liền mạch: sóng sin có biên độ dao động theo âm tiết (không có khoảng lặng thật)."""
    t = np.arange(int(seconds * sr)) / sr
    env = 0.6 + 0.4 * np.abs(np.sin(2 * np.pi * 3.0 * t))
    return (amp * env * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def quiet(seconds: float, sr: int = SR, level: float = 1e-4, seed: int = 0) -> np.ndarray:
    """Khoảng lặng có nền ồn rất nhỏ (khoảng -80 dBFS) như mẫu cắt từ vocals."""
    return (level * np.random.default_rng(seed).standard_normal(int(seconds * sr))).astype(np.float32)


def write(path: Path, wav: np.ndarray, sr: int = SR) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), wav, sr, subtype="PCM_16")
    return path


def pausy_ref(path: Path, n: int = 5, word: float = 0.5, gap: float = 1.0) -> Path:
    """Mẫu nói ngắt quãng: n cụm lời word giây cách nhau gap giây lặng (tỉ lệ có tiếng khoảng 1/3)."""
    parts: list[np.ndarray] = [quiet(0.4)]
    for i in range(n):
        parts.append(burst(word, freq=150 + 10 * i))
        parts.append(quiet(gap, seed=i + 1))
    return write(path, np.concatenate(parts))


def longest_gap_s(wav: np.ndarray, sr: int, pol: RefConditioning) -> float:
    mask = active_frames(frame_db(wav, sr), pol.top_db, pol.floor_db)
    first, last = int(np.argmax(mask)), len(mask) - int(np.argmax(mask[::-1]))
    best = run = 0
    for v in mask[first:last]:
        run = 0 if v else run + 1
        best = max(best, run)
    return best * 0.010


def rms_dbfs(wav: np.ndarray) -> float:
    return 20.0 * math.log10(float(np.sqrt(np.mean(np.square(wav.astype(np.float64))))))


# ---- làm sạch một mẫu ----


def test_long_pauses_are_shortened_and_loudness_normalized(tmp_path: Path) -> None:
    src = pausy_ref(tmp_path / "refs" / "SPK_0.wav")
    raw, _ = sf.read(str(src))
    pol = RefConditioning(target_dbfs=-20.0)
    act, speech = speech_activity(raw, SR, pol.top_db, pol.floor_db)
    assert act < 0.45 and speech == pytest.approx(2.5, abs=0.15)
    assert longest_gap_s(raw, SR, pol) > 0.9
    out = cond_path_for(tmp_path, src)
    assert out == tmp_path / "refs" / "SPK_0.cond.wav"
    c = condition_ref(VoiceRef(src, text="a b c", lang="en"), out, pol, augment=False)
    wav, sr = sf.read(str(out))
    assert sr == SR and c.path == out and c.ref.wav_path == out and c.ref.lang == "en"
    assert longest_gap_s(wav, sr, pol) <= pol.max_gap_s                      # không còn quãng lặng > 0,25 s
    assert rms_dbfs(wav) == pytest.approx(-20.0, abs=1.0)
    assert float(np.max(np.abs(wav))) <= 10 ** (pol.peak_dbfs / 20) + 1e-3
    # 5 cụm 0,5 s (mỗi vùng dài thêm tới một khung 25 ms), 4 khoảng lặng rút còn ~0,12 s, đầu cuối 0,05 s
    assert 2.5 + 4 * 0.12 + 0.1 - 0.05 <= c.duration <= 2.5 + 4 * 0.12 + 0.1 + 5 * 0.04
    assert c.speech_s == pytest.approx(speech, abs=0.15) and c.augmented == [] and c.source_kept is True
    assert c.ref.text == "a b c"                                               # rút lặng không đổi lời
    meta = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
    assert meta["activity"] == pytest.approx(act, abs=1e-3) and meta["source"] == "SPK_0.wav"
    assert sf.read(str(src))[0].shape == raw.shape                            # mẫu gốc không bị ghi đè
    assert c.meta(tmp_path) == {"ref_file": "refs/SPK_0.cond.wav", "ref_activity": round(act, 3),
                                "ref_speech_s": round(c.speech_s, 2), "ref_augmented": 0,
                                "ref_source_kept": True}


def test_default_target_is_minus_23_and_peaks_limited(tmp_path: Path) -> None:
    loud = np.concatenate([burst(2.0, amp=0.05), 0.95 * np.sign(burst(0.3)), burst(2.0, amp=0.05)])
    src = write(tmp_path / "loud.wav", loud.astype(np.float32))
    pol = RefConditioning()
    assert pol.target_dbfs == -23.0
    c = condition_ref(VoiceRef(src), tmp_path / "loud.cond.wav", pol, augment=False)
    wav, _ = sf.read(str(c.path))
    assert float(np.max(np.abs(wav))) <= 10 ** (-1.0 / 20) + 1e-3          # đỉnh <= -1 dBFS (giới hạn mềm)
    assert rms_dbfs(wav) == pytest.approx(-23.0, abs=1.5)


def test_compress_silences_keeps_short_gaps_and_none_for_silence() -> None:
    pol = RefConditioning()
    wav = np.concatenate([burst(0.5), quiet(0.2), burst(0.5)])               # khoảng lặng 0,2 s giữ nguyên
    out = compress_silences(wav, SR, pol)
    assert out is not None and len(out) / SR == pytest.approx(1.2, abs=0.06)
    assert compress_silences(np.zeros(SR, np.float32), SR, pol) is None


def test_resamples_to_policy_rate(tmp_path: Path, require_ffmpeg: str) -> None:
    src = write(tmp_path / "r16.wav", np.concatenate([burst(1.0, sr=16_000), quiet(0.8, sr=16_000),
                                                     burst(1.0, sr=16_000)]), sr=16_000)
    c = condition_ref(VoiceRef(src), tmp_path / "r16.cond.wav", RefConditioning(), augment=False)
    info = sf.info(str(c.path))
    assert info.samplerate == SR and info.channels == 1 and c.duration == pytest.approx(2.17, abs=0.1)


def test_silent_ref_without_material_is_error(tmp_path: Path) -> None:
    src = write(tmp_path / "s.wav", np.zeros(SR * 2, np.float32))
    with pytest.raises(AdapterError) as ei:
        condition_ref(VoiceRef(src), tmp_path / "s.cond.wav", RefConditioning(), augment=False)
    assert ei.value.code == "EMPTY_AUDIO"


# ---- ghép thêm câu của nhân vật ----


def make_vocals(path: Path) -> list[dict[str, Any]]:
    """vocals.wav 44,1 kHz stereo 40 s và các câu: SPK_0 có câu liền mạch (2, 4, 6), một câu thưa lời (3), một
    câu chồng lời SPK_1 (5), một câu quá ngắn (7), một câu quá dài (8); câu 1 là đoạn mẫu."""
    total = np.zeros(int(40 * VOCALS_SR), np.float32)
    segs: list[dict[str, Any]] = []

    def put(idx: int, start: float, wav: np.ndarray, speaker: str = "SPK_0", conf: float = 0.9,
            text: str | None = None) -> None:
        a = int(start * VOCALS_SR)
        total[a:a + len(wav)] += wav
        segs.append({"id": idx, "start": start, "end": round(start + len(wav) / VOCALS_SR, 2),
                     "speaker": speaker, "asr_confidence": conf, "text": text or f"line {idx}"})

    put(1, 0.5, np.concatenate([burst(0.5, VOCALS_SR), quiet(1.2, VOCALS_SR), burst(0.5, VOCALS_SR)]))
    put(2, 4.0, burst(2.5, VOCALS_SR, 170), text="We fight together.")
    put(3, 8.0, np.concatenate([burst(0.4, VOCALS_SR), quiet(1.6, VOCALS_SR, seed=3),
                                burst(0.4, VOCALS_SR)]))
    put(4, 11.0, burst(2.0, VOCALS_SR, 180), conf=0.95, text="Stand with me.")
    put(5, 15.0, burst(2.5, VOCALS_SR, 175))
    put(51, 16.0, burst(2.5, VOCALS_SR, 220), speaker="SPK_1")
    put(6, 20.0, burst(2.2, VOCALS_SR, 165), conf=0.85, text="Nothing else matters.")
    put(7, 24.0, burst(0.8, VOCALS_SR, 160))
    put(8, 26.0, burst(9.0, VOCALS_SR, 160))
    sf.write(str(path), np.stack([total, total], axis=1), VOCALS_SR, subtype="PCM_16")
    return sorted(segs, key=lambda s: s["start"])


def test_short_ref_is_augmented_with_dense_lines_of_same_speaker(tmp_path: Path, require_ffmpeg: str) -> None:
    vocals = tmp_path / "stems" / "vocals.wav"
    vocals.parent.mkdir(parents=True)
    segs = make_vocals(vocals)
    src = write(tmp_path / "refs" / "SPK_0.wav", np.concatenate([burst(1.0), quiet(0.6), burst(0.8)]))
    pol = RefConditioning(target_speech_s=5.0)
    c = condition_ref(VoiceRef(src, text="Hold on.", lang="en"), tmp_path / "refs" / "SPK_0.cond.wav", pol,
                      label="SPK_0", segments=segs, vocals=vocals, exclude_spans=[(0.5, 2.7)],
                      overlap_ids={5, 51})
    # mẫu chỉ 1,8 s lời (< 3 s) nhưng liền mạch: giữ mẫu, ghép câu liền mạch tốt nhất tới khi đủ 5 s lời;
    # không lấy câu thưa lời (3), chồng lời (5), quá ngắn (7), quá dài (8), trùng đoạn mẫu (1)
    assert c.source_kept is True and c.augmented and set(c.augmented) <= {2, 4, 6}
    assert c.augmented[0] == 4                                                 # độ tin cậy cao nhất trước
    assert c.speech_s >= 5.0 - 0.3 and c.duration <= pol.max_total_s
    assert c.ref.text.startswith("Hold on.") and "Stand with me." in c.ref.text
    wav, _ = sf.read(str(c.path))
    assert longest_gap_s(wav, SR, pol) <= pol.join_gap_s + 0.02
    # gọi lại: dùng cache (cùng file, cùng số đo); đổi mẫu gốc thì làm lại
    mtime = c.path.stat().st_mtime_ns
    again = condition_ref(VoiceRef(src, text="Hold on.", lang="en"), c.path, pol, label="SPK_0",
                          segments=segs, vocals=vocals, exclude_spans=[(0.5, 2.7)], overlap_ids={5, 51})
    assert again.cached and again.augmented == c.augmented and c.path.stat().st_mtime_ns == mtime
    assert again.ref.text == c.ref.text
    write(src, np.concatenate([burst(1.0), quiet(0.6), burst(0.9)]))
    third = condition_ref(VoiceRef(src), c.path, pol, label="SPK_0", segments=segs, vocals=vocals,
                          exclude_spans=[(0.5, 2.7)], overlap_ids={5, 51})
    assert not third.cached
    changed = condition_ref(VoiceRef(src), c.path, replace(pol, keep_gap_s=0.1), label="SPK_0", segments=segs,
                            vocals=vocals, exclude_spans=[(0.5, 2.7)], overlap_ids={5, 51})
    assert not changed.cached                                                 # đổi tham số: làm lại


def test_sparse_source_is_replaced_when_enough_dense_material(tmp_path: Path, require_ffmpeg: str) -> None:
    vocals = tmp_path / "stems" / "vocals.wav"
    vocals.parent.mkdir(parents=True)
    segs = make_vocals(vocals)
    src = pausy_ref(tmp_path / "refs" / "SPK_0.wav", n=4, word=0.6, gap=1.2)   # thưa lời, ~2,4 s lời
    kw: dict[str, Any] = {"label": "SPK_0", "segments": segs, "vocals": vocals, "overlap_ids": {5, 51}}
    pol = RefConditioning(target_speech_s=5.0)
    dropped = condition_ref(VoiceRef(src, text="whisper"), tmp_path / "a.cond.wav", pol, **kw)
    assert dropped.activity < pol.min_activity and dropped.source_kept is False
    assert dropped.speech_s >= pol.min_speech_s and "whisper" not in dropped.ref.text
    kept = condition_ref(VoiceRef(src, text="whisper"), tmp_path / "b.cond.wav",
                         replace(pol, drop_sparse_source=False), **kw)
    assert kept.source_kept is True and kept.ref.text.startswith("whisper") and kept.augmented
    # không có câu nào để thay: giữ mẫu gốc (đã rút lặng)
    alone = condition_ref(VoiceRef(src), tmp_path / "c.cond.wav", pol, label="SPK_0", segments=[],
                          vocals=vocals)
    assert alone.source_kept is True and alone.augmented == []


def test_candidate_lines_exclude_overlap_nonverbal_and_ref_span() -> None:
    from dubcore.tts.ref_condition import _speaker_segments

    pol = RefConditioning()
    segs = [{"id": 1, "start": 0.0, "end": 3.0, "speaker": "SPK_0"},
            {"id": 2, "start": 4.0, "end": 6.0, "speaker": "SPK_0"},
            {"id": 3, "start": 7.0, "end": 9.0, "speaker": "SPK_0", "keep_original": True},
            {"id": 4, "start": 10.0, "end": 12.0, "speaker": "SPK_0", "flags": {"overlap": True}},
            {"id": 5, "start": 13.0, "end": 15.0, "speaker": "SPK_1"},
            {"id": 6, "start": 16.0, "end": 17.0, "speaker": "SPK_0"},
            {"id": 7, "start": 18.0, "end": 27.0, "speaker": "SPK_0"},
            {"id": 8, "start": 28.0, "end": 30.0, "speaker": "SPK_0"}]
    got = _speaker_segments(segs, "SPK_0", {8}, [(0.5, 2.5)], pol)
    assert [s["id"] for s in got] == [2]          # 1 trùng mẫu, 3 không lời, 4 và 8 chồng lời, 6 ngắn, 7 dài


def test_no_augmentation_without_vocals_or_when_disabled(tmp_path: Path) -> None:
    src = write(tmp_path / "refs" / "SPK_0.wav", burst(1.5))
    segs = [{"id": 2, "start": 4.0, "end": 6.5, "speaker": "SPK_0"}]
    c = condition_ref(VoiceRef(src), tmp_path / "refs" / "SPK_0.cond.wav", RefConditioning(), label="SPK_0",
                      segments=segs, vocals=tmp_path / "khong-co.wav")
    assert c.augmented == [] and c.source_kept
    c2 = condition_ref(VoiceRef(src), tmp_path / "refs" / "x.cond.wav", RefConditioning(), label="SPK_0",
                       segments=segs, vocals=None, augment=False)
    assert c2.augmented == []


# ---- cấu hình ----


def test_policy_from_cfg_and_validation() -> None:
    assert RefConditioning.from_cfg({}) == RefConditioning()
    pol = RefConditioning.from_cfg({"ref_conditioning": {"enabled": False, "target_dbfs": -20.0}})
    assert pol.enabled is False and pol.target_dbfs == -20.0
    for bad in ({"max_gap_s": 0.01}, {"keep_gap_s": 0.5}, {"target_dbfs": -3.0}, {"min_activity": 1.5},
                {"target_speech_s": 12.0}, {"aug_min_s": 9.0}):
        with pytest.raises(AdapterError) as ei:
            RefConditioning(**bad)
        assert ei.value.code == "INVALID_ADAPTER_PARAMS", bad
    with pytest.raises(AdapterError) as ei:
        RefConditioning.from_cfg({"ref_conditioning": {"gap": 1}})
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_repo_config_enables_conditioning(pipeline_cfg: dict[str, Any]) -> None:
    from dubcore.core.registry import resolve_stage

    for preset in (None, "indextts2_vi", "f5tts_vi"):
        st = resolve_stage(pipeline_cfg, "tts", "gpu12", preset=preset)
        pol = RefConditioning.from_cfg(st)
        assert pol.enabled and pol.max_gap_s == 0.25 and pol.target_dbfs == -23.0
    assert RefConditioning.from_cfg(resolve_stage(pipeline_cfg, "tts", "dev")).enabled


def test_very_short_ref_has_looped_retake_copy(tmp_path: Path) -> None:
    """Mẫu dưới loop_below_s giây lời có bản lặp hai lần cho lần sinh lại (ADR 1039); mẫu đủ dài thì không."""
    sr = 24_000
    t = np.arange(sr) / sr
    src = tmp_path / "SPK_3.wav"
    sf.write(src, (0.2 * np.sin(2 * np.pi * 200 * t)).astype(np.float32), sr)
    pol = RefConditioning()
    cond = condition_ref(VoiceRef(src, text="hey", lang="en"), tmp_path / "SPK_3.cond.wav", pol)
    loop = looped_ref(cond, pol)
    assert loop is not None and Path(loop.wav_path).name == "SPK_3.loop.cond.wav" and loop.text == "hey hey"
    assert sf.info(str(loop.wav_path)).duration == pytest.approx(2 * cond.duration + pol.join_gap_s, abs=0.01)
    assert looped_ref(cond, RefConditioning(loop_below_s=0.0)) is None
    assert looped_ref(cond, RefConditioning(loop_below_s=0.5)) is None
