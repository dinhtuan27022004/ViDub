"""Mốc nói thật của câu gốc theo mốc từng từ (segments[].words của asr), docs/adr/1008.

Khe [start, end] của câu thường rộng hơn chỗ diễn viên thật sự nói: asr lùi start trước từ đầu tiên tới 0,15 giây
và cộng đệm sau từ cuối (dubcore.audio.asr.EDGE_PAD). Giọng Việt cần bắt đầu đúng lúc diễn viên mở miệng và dài bằng
đoạn nói đó, nên khâu tts lấy độ dài mục tiêu và khâu mix lấy mốc đặt câu từ speech_window: từ chỗ bắt đầu của từ
đầu tiên tới chỗ kết thúc của từ cuối (các khoảng ngừng giữa câu nằm trong cửa sổ), cắt trong khe. Câu không có
mốc từ dùng được (import không có words, người dùng kéo thời gian ra khỏi các từ) thì dùng cả khe như trước.

Cụm lời (phrases, docs/adr/1016): diễn viên thường ngừng nhiều lần trong một câu. Câu được chia thành cụm tại
các
khoảng ngừng từ PHRASE_GAP_S giây giữa hai từ; cụm ngắn hơn PHRASE_MIN_S gộp vào cụm kề có khoảng ngừng nhỏ
hơn, trừ khi nó cách mọi cụm kề từ PHRASE_KEEP_GAP_S (như "那," rồi ngừng 1,9 s: giữ riêng);
nhiều hơn PHRASE_MAX cụm thì gộp dần ở khoảng ngừng nhỏ nhất. Khâu tts cắt giọng Việt thành từng mảnh theo
cụm,
khâu mix đặt mỗi mảnh tại chỗ cụm gốc bắt đầu.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

#: Cửa sổ nói ngắn hơn mức này (giây) coi như mốc từ không đáng tin, dùng cả khe.
MIN_WINDOW_S = 0.2
#: Khoảng ngừng giữa hai từ từ mức này (giây) thì sang cụm mới (docs/adr/1016).
PHRASE_GAP_S = 0.35
#: Cụm ngắn hơn mức này (giây) gộp vào cụm kề.
PHRASE_MIN_S = 0.3
#: Tối đa số cụm của một câu.
PHRASE_MAX = 12
#: Cụm ngắn cách cụm kề từ chừng này (giây) trở lên thì giữ riêng (vd "那," rồi ngừng 1,9 s).
PHRASE_KEEP_GAP_S = 1.0


@dataclass(frozen=True)
class Phrase:
    """Một cụm lời gốc: [start, end] giây trên timeline, w0..w1 là chỉ số từ (theo words của câu)."""

    start: float
    end: float
    w0: int
    w1: int

    @property
    def duration(self) -> float:
        return self.end - self.start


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


def _timed_words(seg: Mapping[str, Any]) -> list[tuple[int, float, float]]:
    start, end = float(seg["start"]), float(seg["end"])
    out: list[tuple[int, float, float]] = []
    for i, w in enumerate(seg.get("words") or []):
        if not isinstance(w, Mapping):
            continue
        try:
            a, b = max(start, float(w["start"])), min(end, float(w["end"]))
        except (KeyError, TypeError, ValueError):
            continue
        if b > a:
            out.append((i, a, b))
    return out


def phrases(seg: Mapping[str, Any], gap: float = PHRASE_GAP_S, min_len: float = PHRASE_MIN_S,
            max_phrases: int = PHRASE_MAX) -> list[Phrase]:
    """Cụm lời của câu theo mốc từng từ (xem đầu module). Không có mốc từ dùng được thì []; câu không có chỗ
    ngừng nào thì một cụm."""
    words = sorted(_timed_words(seg), key=lambda t: (t[1], t[0]))
    if not words:
        return []
    groups: list[list[float]] = []   # [start, end, w0, w1]
    for i, a, b in words:
        if groups and a - groups[-1][1] < gap:
            groups[-1][1] = max(groups[-1][1], b)
            groups[-1][3] = i
        else:
            groups.append([a, b, i, i])

    def merge(k: int, j: int) -> None:
        lo, hi = min(k, j), max(k, j)
        groups[lo] = [groups[lo][0], max(groups[lo][1], groups[hi][1]), groups[lo][2], groups[hi][3]]
        del groups[hi]

    def gap_after(k: int) -> float:
        return groups[k + 1][0] - groups[k][1]

    def isolated(k: int) -> bool:
        gaps = [gap_after(k - 1)] if k > 0 else []
        gaps += [gap_after(k)] if k < len(groups) - 1 else []
        return bool(gaps) and min(gaps) >= PHRASE_KEEP_GAP_S

    while len(groups) > 1:
        short = [k for k, g in enumerate(groups) if g[1] - g[0] < min_len and not isolated(k)]
        if not short:
            break
        k = min(short, key=lambda j: (groups[j][1] - groups[j][0], j))
        if k == 0:
            merge(0, 1)
        elif k == len(groups) - 1:
            merge(k - 1, k)
        else:
            merge(k, k - 1 if gap_after(k - 1) <= gap_after(k) else k + 1)
    while len(groups) > max(1, int(max_phrases)):
        k = min(range(len(groups) - 1), key=gap_after)
        merge(k, k + 1)
    return [Phrase(round(g[0], 3), round(g[1], 3), int(g[2]), int(g[3])) for g in groups]


__all__ = ["MIN_WINDOW_S", "PHRASE_GAP_S", "PHRASE_KEEP_GAP_S", "PHRASE_MAX", "PHRASE_MIN_S", "Phrase",
           "phrases", "segment_speech_window", "speech_target_seconds", "speech_window"]
