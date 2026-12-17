"""Hai người nói chồng lên nhau: vùng chồng lời và chỗ cho mỗi người nói hết câu (docs/adr/1039).

ASR chép cả phim thành MỘT dòng lời nối tiếp: A đang nói mà B chen vào thì lời của hai người bị đặt kề
nhau, câu
của A bị coi như dứt đúng lúc câu của B bắt đầu. Khe của mỗi câu vì thế ngắn hơn chỗ diễn viên thật sự nói, và
giọng Việt bị nén (tới 1,3 lần, vẫn tràn) để nhét cả hai người vào một hàng. Thực tế hai người nói cùng
lúc, nên giọng Việt của họ cũng được phép đè lên nhau; khâu mix đã trộn các câu chồng nhau trên nhiều làn.

``overlap_speech`` của job.json (khâu asr ghi, dubcore.audio.overlap): [{start, end}] các vùng có ít nhất hai
người nói cùng lúc. Từ đó:

- ``touches(seg, spans)``: câu nằm trong hoặc sát một vùng chồng lời;
- ``talk_room(seg, segments, spans)``: số giây giọng Việt của câu được nói tiếp sau chỗ câu gốc dứt, đè
  lên lời
  NGƯỜI KHÁC; chỉ dừng trước câu kế tiếp của CHÍNH người đó. Câu không chạm vùng chồng lời thì 0: ở chỗ bình
  thường giọng Việt vẫn không lấn sang câu của người khác.

Thuần Python, dùng chung cho khâu diarize, translate (ngân sách âm tiết) và tts (khe của câu).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from dubcore.core.timing import segment_speech_window

TOUCH_PAD_S = 0.15        # câu cách vùng chồng lời chừng này vẫn coi là chạm (mốc từ và mốc vùng lệch nhau)
TAIL_S = 0.5              # câu chạm vùng chồng lời luôn được nói dư tới chừng này, kể cả khi vùng đã hết
MAX_ROOM_S = 1.2          # nói dư tối đa
OWN_GUARD_S = 0.1         # dừng trước câu kế tiếp của chính người đó chừng này

Span = tuple[float, float]


def overlap_spans(job: Mapping[str, Any]) -> list[Span]:
    """Vùng chồng lời của job.json, theo thời gian; thiếu hay sai dạng thì []."""
    out: list[Span] = []
    raw = job.get("overlap_speech")
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, Mapping):
            continue
        try:
            a, b = float(item["start"]), float(item["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if b > a:
            out.append((a, b))
    return sorted(out)


def near(start: float, end: float, spans: Iterable[Span], pad: float = TOUCH_PAD_S) -> list[Span]:
    """Các vùng chồng lời giao với [start - pad, end + pad]."""
    return [(a, b) for a, b in spans if b > start - pad and a < end + pad]


def covered(start: float, end: float, spans: Iterable[Span]) -> float:
    """Phần (0..1) của [start, end] nằm trong vùng chồng lời (các vùng không chồng nhau)."""
    if end <= start:
        return 0.0
    return min(1.0, sum(max(0.0, min(end, b) - max(start, a)) for a, b in spans) / (end - start))


def touches(seg: Mapping[str, Any], spans: Sequence[Span]) -> bool:
    a, b = segment_speech_window(seg)
    return bool(near(a, b, spans))


def crosstalk_ids(segments: Iterable[Mapping[str, Any]], spans: Sequence[Span],
                  share: float = 0.3) -> set[int]:
    """id các câu có từ `share` thời gian nằm trong vùng chồng lời: tiếng gốc lẫn giọng người khác, không dùng
    để ghép mẫu giọng."""
    if not spans:
        return set()
    return {int(s["id"]) for s in segments if covered(*segment_speech_window(s), spans) >= share}


def talk_room(seg: Mapping[str, Any], segments: Iterable[Mapping[str, Any]], spans: Sequence[Span]) -> float:
    """Số giây được nói dư sau chỗ câu gốc dứt (xem đầu module); 0 khi không chạm vùng chồng lời."""
    speaker = seg.get("speaker")
    if not spans or not speaker or seg.get("keep_original"):
        return 0.0
    onset, offset = segment_speech_window(seg)
    hit = near(onset, offset, spans)
    if not hit:
        return 0.0
    me = int(seg["id"])
    own_next = min((segment_speech_window(s)[0] for s in segments
                    if int(s["id"]) != me and s.get("speaker") == speaker
                    and float(s["start"]) > float(seg["start"]) + 1e-6), default=float("inf"))
    reach = min(max(offset + TAIL_S, max(b for _a, b in hit)), own_next - OWN_GUARD_S, offset + MAX_ROOM_S)
    return round(max(0.0, reach - offset), 2)


def annotate_rooms(job: Mapping[str, Any]) -> int:
    """Ghi talk_room_s (giây) vào các câu chạm vùng chồng lời để ngân sách âm tiết tính cả phần được nói
    dư, xoá ở câu khác; trả số câu có. Tính lại mỗi lần đọc vì người dùng có thể đổi mốc hay người nói."""
    segments = [s for s in job.get("segments") or [] if isinstance(s, dict)]
    spans = overlap_spans(job)
    n = 0
    for seg in segments:
        room = talk_room(seg, segments, spans)
        if room > 0:
            seg["talk_room_s"] = room
            n += 1
        else:
            seg.pop("talk_room_s", None)
    return n


__all__ = ["MAX_ROOM_S", "OWN_GUARD_S", "TAIL_S", "TOUCH_PAD_S", "Span", "annotate_rooms", "covered",
           "crosstalk_ids", "near", "overlap_spans", "talk_room", "touches"]
