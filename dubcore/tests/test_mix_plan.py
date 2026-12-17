"""Kế hoạch đặt câu của khâu mix: atempo trong ngân sách, phần dư, chỗ đặt, làn trộn chồng."""

from __future__ import annotations

import random
from pathlib import Path

import media_builder as mb
import numpy as np
import pytest

from dubcore.core.interfaces import MixClip
from dubcore.mix.plan import PREROLL_S, assign_lanes, ceil4, clip_atempo, floor4, plan_clip, plan_clips

BUDGET = 1.3


@pytest.mark.parametrize("duration,target,pre,max_atempo,expect", [
    (2.61, 2.68, 1.0, None, 1.0),        # câu 12 của kế hoạch: ngắn hơn khe, đệm lặng, không làm chậm
    (3.0, 2.5, 1.0, None, 1.2),          # vừa ngân sách
    (6.0, 4.0, 1.0, None, 1.3),          # chạm trần 1,3
    (3.0, 2.5, 1.1, None, 1.1818),       # tts đã tăng 1,1: còn 1,3 / 1,1
    (3.0, 2.5, 1.3, None, 1.0),          # tts đã dùng hết ngân sách
    (3.0, 2.5, 1.5, None, 1.0),          # vượt ngân sách (cấu hình cũ): không làm chậm
    (3.0, 2.5, 0.8, None, 1.2),          # người dùng làm chậm ở tts (duration_factor 1,25): tính như 1
    (3.0, 2.5, 1.0, 1.1, 1.1),           # options.mix.max_atempo siết thêm
    (3.0, 0.0, 1.0, None, 1.0),          # khe hỏng: không đổi tốc độ
    (0.0, 2.0, 1.0, None, 1.0),
])
def test_clip_atempo(duration: float, target: float, pre: float, max_atempo: float | None,
                     expect: float) -> None:
    assert clip_atempo(duration, target, pre, BUDGET, max_atempo) == pytest.approx(expect, abs=1e-9)


def test_floor4() -> None:
    assert floor4(1.3) == 1.3 and floor4(1.18181818) == 1.1818 and floor4(1.29999) == 1.2999
    assert floor4(1.0) == 1.0 and floor4(1.2 + 1e-12) == 1.2


def test_budget_holds_for_random_combinations() -> None:
    """Contract của mix: tts.total_speedup × mix_atempo không vượt max_total_speedup (1,3)."""
    rng = random.Random(1234)
    for _ in range(3000):
        pre = round(rng.uniform(0.5, 1.6), 4)
        duration = rng.uniform(0.1, 12.0)
        target = rng.uniform(0.2, 10.0)
        budget = rng.choice([1.3, 1.2, 1.5, 1.0])
        max_atempo = rng.choice([None, 1.3, 1.1, 2.0])
        a = clip_atempo(duration, target, pre, budget, max_atempo)
        assert a >= 1.0 and a == floor4(a)
        if max_atempo is not None:
            assert a <= max_atempo + 1e-12
        if pre >= 1.0 and pre <= budget:
            assert pre * a <= budget + 1e-9
        want = max(1.0, duration / target)
        cap = budget / max(1.0, pre) if max_atempo is None else min(budget / max(1.0, pre), max_atempo)
        if want <= cap:   # vừa ngân sách: phần dư chỉ còn sai số làm tròn 4 chữ số
            assert duration / a - target <= target * 2e-4 + 1e-9


def test_plan_clip_aligns_speech_onset(tmp_path: Path) -> None:
    clip = mb.tts_clip(tmp_path / "a.wav", 2.4, pad=0.2)
    p = plan_clip(MixClip(wav_path=clip, start=4.0, target_duration=2.0, pre_speedup=1.0), 0, BUDGET)
    assert p.sample_rate == mb.TTS_SR
    # speech_bounds dùng khung 25 ms, bước 10 ms: biên lệch tối đa khoảng một khung
    assert p.speech_start == pytest.approx(0.2, abs=0.03) and p.duration == pytest.approx(2.4, abs=0.05)
    assert p.trim_start == pytest.approx(p.speech_start - PREROLL_S)
    assert p.atempo == pytest.approx(floor4(p.duration / 2.0))
    assert p.offset == pytest.approx(4.0 - PREROLL_S / p.atempo)          # chỗ có tiếng rơi đúng 4,0 s
    assert p.placed_duration == pytest.approx(2.0, abs=1e-3) and p.overflow < 1e-3
    early = plan_clip(MixClip(wav_path=clip, start=0.02, target_duration=3.0), 1, BUDGET)
    assert early.speech_start - early.trim_start == pytest.approx(0.02)   # đệm trước không quá mốc 0
    assert early.offset == pytest.approx(0.0, abs=1e-9) and early.atempo == 1.0


def test_plan_clip_overflow_and_silence(tmp_path: Path) -> None:
    long = mb.tts_clip(tmp_path / "long.wav", 4.0)
    p = plan_clip(MixClip(wav_path=long, start=1.0, target_duration=2.0, pre_speedup=1.0), 0, BUDGET)
    assert p.atempo == 1.3 and p.overflow == pytest.approx(p.duration / 1.3 - 2.0) and p.overflow > 1.0
    silent = mb.write_wav(tmp_path / "silent.wav", np.zeros(mb.TTS_SR, np.float32), mb.TTS_SR)
    s = plan_clip(MixClip(wav_path=silent, start=1.0, target_duration=2.0), 1, BUDGET)
    assert s.silent and s.atempo == 1.0 and s.overflow == 0.0
    plans = plan_clips([MixClip(long, 1.0, 2.0), MixClip(silent, 2.0, 1.0)], BUDGET)
    assert [q.index for q in plans] == [0, 1]


def test_assign_lanes() -> None:
    spans = [(0, 10), (5, 15), (10, 20), (12, 13), (30, 40)]
    lanes = assign_lanes(spans)
    assert lanes == [0, 1, 0, 2, 0]
    for k in set(lanes):
        mine = sorted(s for s, lane in zip(spans, lanes) if lane == k)
        assert all(a[1] <= b[0] for a, b in zip(mine, mine[1:]))
    assert assign_lanes([]) == []
    rng = random.Random(7)
    spans = [(a, a + rng.randint(1, 50)) for a in (rng.randint(0, 500) for _ in range(300))]
    lanes = assign_lanes(spans)
    depth = max(sum(1 for a, b in spans if a <= t < b) for t in range(0, 560))
    assert max(lanes) + 1 == depth   # tham lam theo đầu đoạn: số làn bằng độ chồng lớn nhất


@pytest.mark.parametrize("duration,target,min_atempo,expect", [
    (2.61, 2.68, 1.0, 1.0),      # mặc định: không làm chậm, phần còn lại là lặng
    (2.61, 2.68, 0.9, 0.9739),   # ngắn hơn khe: đọc chậm vừa khít (làm tròn lên để không dài quá khe)
    (2.0, 2.68, 0.9, 0.9),       # ngắn nhiều: chậm nhất tới 0,9, phần còn lại là lặng
    (3.0, 2.5, 0.9, 1.2),        # dài hơn khe: vẫn tăng tốc như cũ
    (2.0, 2.68, 0.2, 0.7463),    # min_atempo quá thấp bị chặn ở 0,5; ở đây đủ chậm để vừa khe
])
def test_clip_atempo_slows_short_lines(duration: float, target: float, min_atempo: float, expect: float) -> None:
    """Câu Việt ngắn hơn đoạn nói gốc được đọc chậm lại tới min_atempo (docs/adr/1008)."""
    got = clip_atempo(duration, target, min_atempo=min_atempo)
    assert got == pytest.approx(expect)
    if expect < 1.0 and got > min_atempo:
        assert duration / got <= target + 1e-9


def test_ceil4() -> None:
    assert ceil4(0.97388) == 0.9739
    assert ceil4(0.97) == 0.97
