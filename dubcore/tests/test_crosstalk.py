"""Hai người nói chồng lên nhau (docs/adr/1039): vùng chồng lời, chỗ nói dư, ngân sách âm tiết, khe TTS,
tách câu và chọn người nói ở vùng đó, mẫu giọng tránh vùng đó."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from dubcore.audio.attribution import AttributionPolicy, Decision, LLMResult, build_units, fuse
from dubcore.audio.overlap import average_windows, detect_overlap, regions, window_starts
from dubcore.audio.refs import select_spans
from dubcore.core.crosstalk import (
    MAX_ROOM_S,
    OWN_GUARD_S,
    TAIL_S,
    annotate_rooms,
    covered,
    crosstalk_ids,
    overlap_spans,
    talk_room,
)
from dubcore.core.interfaces import SpeakerTurn
from dubcore.translate.budget import syllable_budget
from dubcore.tts.stage import borrowed_target


def _seg(sid: int, start: float, end: float, speaker: str, text: str = "one two three",
         **extra: Any) -> dict[str, Any]:
    toks = text.split()
    step = (end - start) / len(toks)
    words = [{"w": w, "start": start + i * step, "end": start + (i + 1) * step} for i, w in enumerate(toks)]
    return {"id": sid, "start": start, "end": end, "speaker": speaker, "text": text, "words": words,
            "asr_confidence": 0.9, **extra}


# ---- dò vùng chồng lời ----

def test_regions_hysteresis_merge_and_min_length() -> None:
    prob = [0.1] * 5 + [0.6, 0.45, 0.45, 0.6] + [0.1] + [0.7] * 4 + [0.1] * 10 + [0.9] + [0.0] * 3
    # 0,45 không cắt vùng (ngưỡng dưới 0,4), khe 0,1 s được gộp, đỉnh một khung 0,1 s bị bỏ
    assert regions(prob, 0.1) == [(0.5, 1.4)]
    assert regions([], 0.1) == []
    assert regions([0.0, 0.9, 0.9, 0.9], 0.1) == [(0.1, 0.4)]        # vùng chạy tới hết file vẫn được đóng


def test_windows_cover_whole_file_and_average() -> None:
    assert window_starts(50, 100, 25) == [0]
    starts = window_starts(230, 100, 25)
    assert starts[0] == 0 and starts[-1] == 130 and max(np.diff(starts)) <= 25
    out = average_windows([np.ones(10), np.ones(10)], [0.0, 0.5], 0.1, 15)
    assert out == pytest.approx(np.ones(15))


def test_missing_model_gives_no_regions(tmp_path: Any) -> None:
    cfg = {"enabled": True, "model": str(tmp_path / "khong_co"), "device": "cpu"}
    assert detect_overlap(np.zeros(16_000, np.float32), 16_000, cfg) == []


# ---- chỗ nói dư ----

def test_overlap_spans_ignores_bad_items() -> None:
    job = {"overlap_speech": [{"start": 3, "end": 4}, {"start": 1, "end": 2}, {"start": 5, "end": 5},
                              {"end": 1}, 7]}
    assert overlap_spans(job) == [(1.0, 2.0), (3.0, 4.0)]
    assert overlap_spans({}) == [] and overlap_spans({"overlap_speech": None}) == []
    assert covered(0.0, 2.0, [(1.0, 3.0)]) == pytest.approx(0.5)


def test_room_runs_over_other_speaker_but_stops_before_own_next_line() -> None:
    a1, b = _seg(1, 0.0, 2.0, "A"), _seg(2, 2.0, 3.0, "B")
    a2 = _seg(3, 2.3, 4.0, "A")
    spans = [(1.8, 2.6)]
    assert talk_room(a1, [a1, b], spans) == pytest.approx(0.6)             # tới hết vùng chồng lời, đè lên B
    assert talk_room(a1, [a1, b, a2], spans) == pytest.approx(0.3 - OWN_GUARD_S)
    assert talk_room(a1, [a1, b], [(1.9, 2.05)]) == pytest.approx(TAIL_S)
    assert talk_room(a1, [a1, b], [(1.0, 9.0)]) == pytest.approx(MAX_ROOM_S)
    assert talk_room(a1, [a1, b], [(5.0, 6.0)]) == 0.0                     # không chạm vùng chồng lời
    assert talk_room({**a1, "keep_original": True}, [a1, b], spans) == 0.0


def test_annotate_rooms_is_recomputed() -> None:
    a, b = _seg(1, 0.0, 2.0, "A"), _seg(2, 6.0, 7.0, "B", talk_room_s=0.9)
    job: dict[str, Any] = {"segments": [a, b], "overlap_speech": [{"start": 1.8, "end": 2.6}]}
    assert annotate_rooms(job) == 1
    assert a["talk_room_s"] == pytest.approx(0.6) and "talk_room_s" not in b
    job["overlap_speech"] = []
    assert annotate_rooms(job) == 0 and "talk_room_s" not in a
    assert crosstalk_ids([a, b], [(1.0, 2.0)]) == {1} and crosstalk_ids([a, b], []) == set()


# ---- ngân sách và khe ----

def test_room_raises_only_the_upper_budget() -> None:
    low, top = syllable_budget(0.0, 1.0, 0.25)
    low2, top2 = syllable_budget(0.0, 1.0, 0.25, room=0.5)
    assert low2 == low and top2 == 6 > top


def test_tts_slot_may_overlap_other_speaker_only_in_crosstalk() -> None:
    a, b = _seg(1, 0.0, 1.0, "A"), _seg(2, 1.0, 2.0, "B")
    assert borrowed_target(a, 1.0, 1.4, [a, b]) == 1.0
    assert borrowed_target({**a, "talk_room_s": 0.6}, 1.0, 1.4, [a, b]) == pytest.approx(1.6)
    assert borrowed_target({**a, "talk_room_s": 0.6}, 1.0, 0.5, [a, b]) == 1.0     # vừa khe thì không nới


# ---- người nói ở vùng chồng lời ----

def _two_people() -> tuple[list[dict[str, Any]], list[SpeakerTurn]]:
    seg = _seg(1, 0.0, 3.0, "", "Your Honor, you doctored the logbook!")
    far = _seg(2, 10.0, 13.0, "", "I want the truth right now!")
    return [seg, far], [SpeakerTurn(0.0, 9.0, "A"), SpeakerTurn(9.0, 20.0, "B")]


def test_line_is_split_at_comma_only_inside_crosstalk() -> None:
    segs, turns = _two_people()
    assert [u.text for u in build_units(segs, turns)] == [segs[0]["text"], segs[1]["text"]]
    units = build_units(segs, turns, overlaps=[(0.8, 1.4)])
    assert [u.text for u in units][:2] == ["Your Honor,", "you doctored the logbook!"]
    assert units[0].crosstalk and units[1].crosstalk and not units[-1].crosstalk


def test_llm_speaker_counts_only_inside_crosstalk() -> None:
    segs, turns = _two_people()
    units = build_units(segs, turns, overlaps=[(0.8, 1.4)])
    for u in units:
        u.sims = {"A": 0.9, "B": 0.2} if u.label == "A" else {"A": 0.2, "B": 0.9}
    llm = LLMResult(decisions={0: Decision(speaker="A", confidence=0.9),
                               1: Decision(speaker="B", confidence=0.95),
                               2: Decision(speaker="A", confidence=0.95)})
    assert fuse(units, llm, AttributionPolicy())[1].speaker == "A"  # giọng rất giống A: LLM không lật được
    units[1].sims = {"A": 0.5, "B": 0.48}                                  # tiếng lẫn hai giọng: theo LLM
    fin = fuse(units, llm, AttributionPolicy())
    assert [fin[i].speaker for i in range(3)] == ["A", "B", "B"]          # câu ngoài vùng giữ nhãn diarizer
    off = fuse(units, llm, AttributionPolicy(llm_crosstalk=False))
    assert [off[i].speaker for i in range(3)] == ["A", "A", "B"]
    llm.decisions[1] = Decision(speaker="NEW", confidence=0.99)
    assert fuse(units, llm, AttributionPolicy())[1].speaker == "A"        # không nhận nhãn mới


# ---- mẫu giọng ----

def test_reference_avoids_crosstalk_region() -> None:
    segs = [_seg(1, 0.0, 6.0, "A", "a b c d e f"), _seg(2, 10.0, 16.0, "A", "a b c d e f")]
    db = np.full(2000, -20.0)
    spans = select_spans("A", segs, db, 0.01, avoid=[(1.0, 5.0)])
    assert spans and all(b <= 1.01 or a >= 4.99 for a, b in ((float(s.start), float(s.end)) for s in spans))
    only = select_spans("A", segs[:1], db, 0.01, avoid=[(0.0, 6.0)])
    assert only                                                            # không còn đoạn sạch: vẫn có mẫu
