"""Mốc nói thật của câu gốc theo mốc từng từ (segments[].words của asr), docs/adr/1008.

Khe [start, end] của câu thường rộng hơn chỗ diễn viên thật sự nói: asr lùi start trước từ đầu tiên tới 0,15 giây
và cộng đệm sau từ cuối (dubcore.audio.asr.EDGE_PAD). Giọng Việt cần bắt đầu đúng lúc diễn viên mở miệng và dài bằng
đoạn nói đó, nên khâu tts lấy độ dài mục tiêu và khâu mix lấy mốc đặt câu từ speech_window: từ chỗ bắt đầu của từ
đầu tiên tới chỗ kết thúc của từ cuối (các khoảng ngừng giữa câu nằm trong cửa sổ), cắt trong khe. Câu không có
mốc từ dùng được (import không có words, người dùng kéo thời gian ra khỏi các từ) thì dùng cả khe như trước.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

#: Cửa sổ nói ngắn hơn mức này (giây) coi như mốc từ không đáng tin, dùng cả khe.
MIN_WINDOW_S = 0.2


def speech_window(start: float, end: float, words: Iterable[Any] | None) -> tuple[float, float]:
    """(onset, offset) giây trên timeline: từ đầu tiên bắt đầu tới từ cuối kết thúc, cắt trong [start, end];
    không có mốc từ dùng được thì (start, end)."""
    start, end = float(start), float(end)
    onset: float | None = None
    offset: float | None = None
    for w in words or []:
        if not isinstance(w, Mapping):
            continue
        try:
            a, b = max(start, float(w["start"])), min(end, float(w["end"]))
        except (KeyError, TypeError, ValueError):
            continue
        if b <= a:
            continue
        onset = a if onset is None else min(onset, a)
        offset = b if offset is None else max(offset, b)
    if onset is None or offset is None or offset - onset < MIN_WINDOW_S:
        return start, end
    return round(onset, 3), round(offset, 3)


def segment_speech_window(seg: Mapping[str, Any]) -> tuple[float, float]:
    """speech_window của một câu job.json (start, end, words)."""
    return speech_window(seg["start"], seg["end"], seg.get("words"))


def speech_target_seconds(seg: Mapping[str, Any]) -> float:
    """Độ dài mục tiêu của giọng Việt: độ dài cửa sổ nói (giây, làm tròn 10 ms)."""
    onset, offset = segment_speech_window(seg)
    return round(offset - onset, 2)


__all__ = ["MIN_WINDOW_S", "segment_speech_window", "speech_target_seconds", "speech_window"]
