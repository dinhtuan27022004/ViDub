"""Cắt giọng Việt của câu nói theo cụm thành từng mảnh (seg.tts.pieces, docs/adr/1016).

Câu có từ hai cụm lời gốc (dubcore.core.timing.phrases) được đọc MỘT lần cho cả câu (ngữ điệu liền mạch), ranh
giới các đoạn vi_phrases đọc thành dấu phẩy (tts_text). Sau khi sinh, find_cuts tìm k - 1 điểm cắt trong file:

1. Vị trí dự tính của ranh giới j là tỉ lệ âm tiết cộng dồn của các đoạn Việt trên phần có tiếng của file.
2. Chọn tâm của khoảng lặng (khung 10 ms dưới mức to nhất 35 dB và dưới -45 dBFS, dài từ 60 ms) gần vị trí
   dự tính nhất, trong ±max(0,35 s; 20 % độ dài) và sau điểm cắt trước (split_mode "silence").
3. Không có khoảng lặng hợp lệ thì lấy khung năng lượng nhỏ nhất (trung bình trượt 30 ms) trong ±0,25 s quanh
   vị
   trí dự tính (split_mode "energy"): tiếng Việt là ngôn ngữ đơn âm tiết nên chỗ năng lượng thấp nhất thường
   là
   ranh giới âm tiết.
Mỗi mảnh dài ít nhất MIN_PIECE_FRAC độ dài dự tính của nó (điểm cắt không dồn sát nhau, docs/adr/1025).
pieces_block chỉ giữ điểm cắt nằm trong khoảng lặng thật (docs/adr/1026): điểm phải lấy theo năng lượng
nhỏ nhất (TTS không ngừng ở đó) là cắt ngang giữa tiếng, nên ranh giới đó được gộp, câu Việt đọc liền qua chỗ
ấy.

Ranh giới cụm chỉ giữ ở chỗ người Việt tự nhiên ngừng (natural_parts, docs/adr/1025): đoạn Việt
phía trước kết thúc bằng dấu câu, hoặc diễn viên ngừng từ UNPUNCTUATED_KEEP_GAP_S giây. Ranh giới
khác được gộp: đoạn Việt nối liền, cụm gốc gộp từ đầu cụm trước tới cuối cụm sau. Trước đây câu
Việt bị chặt đúng theo chỗ ngừng của diễn viên nói tiếng Trung, tiếng Anh ("Trước đó các ngươi
nói | về hình phạt"), TTS đọc thêm dấu phẩy ở đó và khâu mix chèn khoảng lặng vào giữa cụm từ
tiếng Việt: nghe gượng.

    phrase_parts(seg)        (đoạn Việt, cụm gốc) của câu nói theo cụm, hoặc None
    natural_parts(parts, found)  gộp các ranh giới không phải chỗ ngừng tự nhiên của câu Việt
    tts_text(parts)          câu đọc cho TTS: các đoạn nối bằng dấu phẩy khi chưa có dấu câu
    find_cuts(wav, sr, weights) -> (cuts giây, mode)
    find_cuts_modes(wav, sr, weights) -> [(cut giây, "silence" | "energy")]
    pieces_block(path, parts, found) -> {"pieces": [...], "split_mode": ...}
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import soundfile as sf

from dubcore.core.audio_utils import speech_bounds
from dubcore.core.timing import Phrase, phrases
from dubcore.translate.budget import count_syllables
from dubcore.translate.phrasing import split_by_weights, valid_parts

HOP_S = 0.01
FRAME_S = 0.025
SILENCE_BELOW_PEAK_DB = 35.0
SILENCE_ABS_DB = -45.0
MIN_SILENCE_S = 0.06
SEARCH_MIN_S = 0.35
SEARCH_FRAC = 0.2
ENERGY_SEARCH_S = 0.25
MIN_PIECE_FRAC = 0.4            # mảnh ngắn nhất bằng chừng này phần độ dài dự tính theo âm tiết
UNPUNCTUATED_KEEP_GAP_S = 1.5   # ranh giới không có dấu câu chỉ giữ khi diễn viên ngừng từ chừng này giây
_PUNCT_END = re.compile(r"[,.;:!?…—–\-]+[\"'”’»)]*$")


def phrase_parts(seg: Mapping[str, Any]) -> tuple[list[str], list[Phrase]] | None:
    """(các đoạn Việt, các cụm gốc) cho câu có từ hai cụm: vi_phrases còn khớp vi thì dùng, không thì chia
    theo tỉ lệ thời lượng (split_by_weights). Không chia được thì None (đọc và đặt cả câu như trước)."""
    vi = seg.get("vi")
    if seg.get("keep_original") or not isinstance(vi, str) or not vi.strip():
        return None
    found = phrases(seg)
    if len(found) < 2:
        return None
    parts = seg.get("vi_phrases")
    if not valid_parts(vi, parts, len(found)):
        parts = split_by_weights(vi, [p.duration for p in found])
    if not parts:
        return None
    merged, groups = natural_parts(list(parts), list(found))
    if len(merged) < 2:
        return None
    return merged, groups


def natural_parts(parts: Sequence[str], found: Sequence[Phrase],
                  keep_gap_s: float = UNPUNCTUATED_KEEP_GAP_S) -> tuple[list[str], list[Phrase]]:
    """Gộp các ranh giới cụm mà câu Việt không tự nhiên ngừng ở đó (xem đầu module): giữ ranh giới k khi đoạn
    Việt trước nó kết thúc bằng dấu câu hoặc khoảng ngừng gốc (found[k].start - found[k-1].end) từ
    keep_gap_s."""
    if not parts or len(parts) != len(found):
        return list(parts), list(found)
    out_p = [str(parts[0])]
    out_f = [found[0]]
    for k in range(1, len(parts)):
        gap = float(found[k].start) - float(found[k - 1].end)
        if _PUNCT_END.search(out_p[-1].strip()) or gap >= keep_gap_s:
            out_p.append(str(parts[k]))
            out_f.append(found[k])
            continue
        out_p[-1] = f"{out_p[-1].rstrip()} {str(parts[k]).lstrip()}"
        prev = out_f[-1]
        out_f[-1] = Phrase(start=prev.start, end=found[k].end, w0=prev.w0, w1=found[k].w1)
    return out_p, out_f


def tts_text(parts: Sequence[str]) -> str:
    """Nối các đoạn thành câu cho TTS; đoạn chưa kết thúc bằng dấu câu được thêm dấu phẩy để model ngừng."""
    out: list[str] = []
    for k, part in enumerate(parts):
        p = part.strip()
        if k < len(parts) - 1 and not _PUNCT_END.search(p):
            p += ","
        out.append(p)
    return " ".join(out)


def _frames_db(x: np.ndarray, sr: int) -> np.ndarray:
    frame, hop = max(1, int(sr * FRAME_S)), max(1, int(sr * HOP_S))
    if len(x) < frame:
        return np.zeros(0)
    n = 1 + (len(x) - frame) // hop
    csum = np.concatenate(([0.0], np.cumsum(np.square(x.astype(np.float64)))))
    starts = hop * np.arange(n)
    power = np.maximum(csum[starts + frame] - csum[starts], 0.0) / frame
    return 10.0 * np.log10(power + 1e-12)


def _silences(db: np.ndarray, lo_f: int, hi_f: int) -> list[tuple[float, float]]:
    """Các khoảng lặng (giây đầu, giây cuối) trong [lo_f, hi_f) khung."""
    if db.size == 0:
        return []
    peak = float(db.max())
    quiet = (db < peak - SILENCE_BELOW_PEAK_DB) | (db < SILENCE_ABS_DB)
    out: list[tuple[float, float]] = []
    start: int | None = None
    for i in range(max(0, lo_f), min(len(db), hi_f)):
        if quiet[i] and start is None:
            start = i
        elif not quiet[i] and start is not None:
            if (i - start) * HOP_S >= MIN_SILENCE_S:
                out.append((start * HOP_S, i * HOP_S))
            start = None
    return out


def find_cuts(x: np.ndarray, sr: int, weights: Sequence[float],
              top_db: float = 40.0) -> tuple[list[float], str]:
    """k - 1 điểm cắt (giây, tăng dần) cho k = len(weights) đoạn; mode "silence" khi mọi điểm rơi vào khoảng
    lặng, "energy" khi có điểm phải lấy theo năng lượng nhỏ nhất (xem đầu module)."""
    found = find_cuts_modes(x, sr, weights, top_db)
    mode = "energy" if any(m == "energy" for _c, m in found) else "silence"
    return [c for c, _m in found], mode


def find_cuts_modes(x: np.ndarray, sr: int, weights: Sequence[float],
                    top_db: float = 40.0) -> list[tuple[float, str]]:
    """Như find_cuts nhưng trả cách tìm của từng điểm cắt: "silence" (tâm khoảng lặng) hoặc "energy"."""
    x = np.asarray(x, dtype=np.float32).reshape(-1)
    a, b = speech_bounds(x, sr, top_db)
    if b <= a:
        a, b = 0, len(x)
    s0, s1 = a / sr, b / sr
    total = max(1e-6, float(sum(max(0.0, w) for w in weights)))
    lengths = [(s1 - s0) * max(0.0, w) / total for w in weights]
    expected = []
    acc = 0.0
    for w in weights[:-1]:
        acc += max(0.0, w)
        expected.append(s0 + (s1 - s0) * acc / total)
    db = _frames_db(x, sr)
    sil = _silences(db, int(s0 / HOP_S), int(s1 / HOP_S))
    centers = [((p + q) / 2.0, q - p) for p, q in sil]
    window = max(SEARCH_MIN_S, SEARCH_FRAC * (s1 - s0))
    cuts: list[float] = []
    modes: list[str] = []
    smooth = np.convolve(db, np.ones(3) / 3.0, mode="same") if db.size else db
    for j, t in enumerate(expected):
        prev = cuts[-1] if cuts else s0
        nxt_limit = expected[j + 1] if j + 1 < len(expected) else s1
        # mảnh j và mảnh sau đều không ngắn hơn MIN_PIECE_FRAC độ dài dự tính (tránh mảnh vài chục ms)
        low = prev + max(0.05, MIN_PIECE_FRAC * lengths[j])
        high = min(nxt_limit, s1 - max(0.05, MIN_PIECE_FRAC * lengths[j + 1]))
        if high <= low:
            low, high = prev + 0.05, min(nxt_limit, s1 - 0.05)
        cands = [(abs(c - t) - 0.05 * min(1.0, w / 0.3), c) for c, w in centers
                 if low < c < high and abs(c - t) <= window]
        if cands:
            cuts.append(min(cands)[1])
            modes.append("silence")
            continue
        modes.append("energy")
        lo = max(low, t - ENERGY_SEARCH_S)
        hi = min(high, s1 - 0.05, t + ENERGY_SEARCH_S)
        lo_f, hi_f = int(lo / HOP_S), int(hi / HOP_S)
        if smooth.size == 0 or hi_f <= lo_f:
            cuts.append(min(max(t, prev + 0.05), s1 - 0.05))
            continue
        i = lo_f + int(np.argmin(smooth[lo_f:hi_f]))
        cuts.append(i * HOP_S + FRAME_S / 2)
    return [(round(c, 3), m) for c, m in zip(cuts, modes)]


def piece_weights(parts: Sequence[str]) -> list[float]:
    return [float(max(1, count_syllables(p))) for p in parts]


def pieces_block(path: Path, parts: Sequence[str], found: Sequence[Phrase]) -> dict[str, Any]:
    """{"pieces": [{start, end, file_start, file_end, text}], "split_mode"} cho file tts của câu nói theo cụm.
    Chỉ cắt ở khoảng lặng thật (docs/adr/1026): ranh giới mà TTS không ngừng được gộp; không còn ranh giới nào
    thì {"pieces": [], "split_mode": "none"} (khâu mix đặt cả câu)."""
    data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    x = data.mean(axis=1)
    found_cuts = find_cuts_modes(x, int(sr), piece_weights(parts))
    dur = len(x) / sr
    texts = [str(parts[0])]
    groups = [found[0]]
    cuts: list[float] = []
    for k, (cut, mode) in enumerate(found_cuts, start=1):
        if mode == "silence":
            cuts.append(cut)
            texts.append(str(parts[k]))
            groups.append(found[k])
            continue
        texts[-1] = f"{texts[-1].rstrip()} {str(parts[k]).lstrip()}"
        prev = groups[-1]
        groups[-1] = Phrase(start=prev.start, end=found[k].end, w0=prev.w0, w1=found[k].w1)
    if len(groups) < 2:
        return {"pieces": [], "split_mode": "none"}
    bounds = [0.0, *cuts, dur]
    pieces = []
    for k, ph in enumerate(groups):
        pieces.append({"start": round(ph.start, 3), "end": round(ph.end, 3),
                       "file_start": round(bounds[k], 3), "file_end": round(bounds[k + 1], 3),
                       "text": texts[k]})
    return {"pieces": pieces, "split_mode": "silence"}


__all__ = ["MIN_PIECE_FRAC", "UNPUNCTUATED_KEEP_GAP_S", "find_cuts", "find_cuts_modes", "natural_parts",
           "phrase_parts", "piece_weights", "pieces_block", "tts_text"]
