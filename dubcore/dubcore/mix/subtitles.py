"""Xuất phụ đề SRT/VTT từ các câu thoại (mục Giao diện nội bộ, render_subtitles).

    render_subtitles(segments, fmt, field="vi", speaker_names=None) -> str

Module thuần Python (chỉ thư viện chuẩn, không import torch hay numpy) để image API dùng cho
GET outputs/srt, outputs/vtt; khâu mix dùng khi burn_subtitles=true. segments lấy từ CSDL (id "seg_00012",
speaker "spk_0") hoặc từ job.json (id 12, speaker "SPK_0"); cả hai dạng đều nhận.

- Đánh số 1..N theo start tăng dần (không theo idx); mốc dạng 00:01:23,420 (SRT) hoặc 00:01:23.420 (VTT).
- field: "vi" (lời Việt), "text" (câu gốc), "both" (hai dòng: tiếng Việt rồi câu gốc). Câu không có chữ ở
  trường cần lấy thì bỏ qua (không có khối rỗng). Câu keep_original (giữ tiếng gốc, docs/adr/0997) không có
  lời Việt: "vi" bỏ qua câu đó, "both" chỉ còn câu gốc.
- speaker_names (khi speaker_labels=true), ví dụ {"SPK_0": "Lão Trương"}: dòng đầu có tiền tố
  "[Lão Trương] ". Khoá là nhãn hay id đều được (SPK_0/spk_0); nhân vật thiếu tên thì dùng tên mặc định
  "Nhân vật n+1" như API.
- VTT có dòng WEBVTT ở đầu; ký tự &, <, > trong lời được thoát (&amp; &lt; &gt;) theo chuẩn WebVTT.
"""

from __future__ import annotations

import re
from typing import Any, Literal, Mapping, Sequence

SubtitleFormat = Literal["srt", "vtt"]
SubtitleField = Literal["vi", "text", "both"]
FORMATS: tuple[str, ...] = ("srt", "vtt")
FIELDS: tuple[str, ...] = ("vi", "text", "both")
_WS = re.compile(r"\s+")
_LABEL_NUM = re.compile(r"^(?:spk|SPK)_(\d+)$")


def format_timestamp(seconds: float, fmt: SubtitleFormat = "srt") -> str:
    """83.42 -> "00:01:23,420" (srt) hoặc "00:01:23.420" (vtt); làm tròn tới mili giây, âm thì 0."""
    ms = max(0, int(round(float(seconds) * 1000)))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    sep = "," if fmt == "srt" else "."
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def default_speaker_name(speaker: str) -> str | None:
    """Tên mặc định của API: SPK_0/spk_0 -> "Nhân vật 1"."""
    m = _LABEL_NUM.match(speaker)
    return f"Nhân vật {int(m.group(1)) + 1}" if m else None


def _speaker_name(speaker: Any, names: Mapping[str, str]) -> str | None:
    if not speaker:
        return None
    spk = str(speaker)
    for key in (spk, spk.upper(), spk.lower()):
        name = names.get(key)
        if name and str(name).strip():
            return _clean(str(name))
    return default_speaker_name(spk) or spk


def _clean(text: Any) -> str:
    """Gộp mọi khoảng trắng, xuống dòng thành một dấu cách (dòng trống sẽ cắt ngang khối phụ đề)."""
    return _WS.sub(" ", str(text or "")).strip()


def _escape_vtt(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _order_key(seg: Mapping[str, Any]) -> tuple[float, float, int]:
    raw = seg.get("idx", seg.get("id"))
    idx = 0
    if isinstance(raw, int) and not isinstance(raw, bool):
        idx = raw
    elif isinstance(raw, str):
        digits = re.sub(r"\D", "", raw)
        idx = int(digits) if digits else 0
    return float(seg["start"]), float(seg["end"]), idx


def _lines(seg: Mapping[str, Any], field: str) -> list[str]:
    vi = None if seg.get("keep_original") else seg.get("vi")   # câu giữ tiếng gốc: không có lời Việt
    if field == "vi":
        candidates = [vi]
    elif field == "text":
        candidates = [seg.get("text")]
    else:
        candidates = [vi, seg.get("text")]
    return [t for t in (_clean(c) for c in candidates) if t]


def render_subtitles(segments: Sequence[Mapping[str, Any]], fmt: SubtitleFormat,
                     field: SubtitleField = "vi", speaker_names: Mapping[str, str] | None = None) -> str:
    """Chuỗi phụ đề SRT hoặc VTT của các câu (xem đầu module)."""
    if fmt not in FORMATS:
        raise ValueError(f"định dạng phụ đề không hỗ trợ: {fmt} (srt hoặc vtt)")
    if field not in FIELDS:
        raise ValueError(f"trường phụ đề không hỗ trợ: {field} (vi, text hoặc both)")
    out: list[str] = ["WEBVTT", ""] if fmt == "vtt" else []
    n = 0
    for seg in sorted(segments, key=_order_key):
        lines = _lines(seg, field)
        if not lines:
            continue
        if speaker_names is not None:
            name = _speaker_name(seg.get("speaker"), speaker_names)
            if name:
                lines[0] = f"[{name}] {lines[0]}"
        if fmt == "vtt":
            lines = [_escape_vtt(t) for t in lines]
        start = float(seg["start"])
        end = max(float(seg["end"]), start + 0.001)
        n += 1
        out += [str(n), f"{format_timestamp(start, fmt)} --> {format_timestamp(end, fmt)}", *lines, ""]
    return "\n".join(out) if out else ""


__all__ = ["FIELDS", "FORMATS", "default_speaker_name", "format_timestamp", "render_subtitles"]
