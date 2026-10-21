"""Cửa sổ nói thật của câu gốc theo mốc từng từ (docs/adr/1008): độ dài mục tiêu của tts và chỗ đặt câu ở mix."""

from __future__ import annotations

from dubcore.core.timing import segment_speech_window, speech_target_seconds, speech_window


def test_window_spans_first_word_to_last_word() -> None:
    words = [{"w": "I", "start": 1.15, "end": 1.3}, {"w": "know", "start": 1.32, "end": 1.6},
             {"w": "that", "start": 2.9, "end": 3.2}]
    assert speech_window(1.0, 3.5, words) == (1.15, 3.2)


def test_window_is_clipped_to_slot_and_skips_bad_words() -> None:
    words = [{"start": 0.5, "end": 1.2}, {"start": "x", "end": 2}, {"end": 2.0}, "bad",
             {"start": 2.0, "end": 4.0}]
    assert speech_window(1.0, 3.0, words) == (1.0, 3.0)


def test_window_falls_back_to_slot_without_usable_words() -> None:
    assert speech_window(1.0, 3.0, None) == (1.0, 3.0)
    assert speech_window(1.0, 3.0, []) == (1.0, 3.0)
    # Người dùng kéo câu ra khỏi các từ: không còn từ nào trong khe.
    assert speech_window(5.0, 7.0, [{"start": 1.0, "end": 2.0}]) == (5.0, 7.0)
    # Cửa sổ quá ngắn (dưới 0,2 giây): coi như mốc từ không đáng tin.
    assert speech_window(1.0, 3.0, [{"start": 1.5, "end": 1.6}]) == (1.0, 3.0)


def test_segment_target_is_window_length() -> None:
    seg = {"start": 0.85, "end": 3.35, "words": [{"start": 1.0, "end": 1.4}, {"start": 1.5, "end": 3.05}]}
    assert segment_speech_window(seg) == (1.0, 3.05)
    assert speech_target_seconds(seg) == 2.05
    assert speech_target_seconds({"start": 2.0, "end": 4.68}) == 2.68
