"""Mốc lời thoại theo giọng thật và lấp lỗ sau khi căn mốc (docs/adr/1021): kéo mốc từ tới chỗ diễn viên còn
phát âm (snap_to_voice), tìm phần vocals có tiếng mà không TỪ nào phủ, và tách câu trải qua chỗ vừa chép thêm.

Vì sao kéo mốc: căn mốc CTC (WhisperX, wav2vec2) chỉ chắc chỗ BẮT ĐẦU một chữ; phần ngân phía sau bị gán
"blank", nên chữ trước chỗ ngừng hay cuối câu thường chỉ còn 20-60 ms ("说[55,76-55,78]" trong khi diễn viên
ngân thêm 0,8 s). Mọi khâu sau đều đo bằng mốc từ: cửa sổ nói và độ dài đích của giọng Việt (ADR 1008), ngân
sách âm tiết (ADR 0993, 0998), cụm lời (ADR 1016), nên mốc hụt làm câu Việt ngắn hơn câu diễn viên nói và để
trống tiếng ở chỗ ngừng giả. Trên job_jqnqddf3, 34/45 giây "diễn viên nói mà giọng Việt im" nằm ở mép câu và
ở các chỗ ngừng giả đó.

Vì sao theo từ, không theo câu: chế độ theo lô của faster-whisper CẮT BỎ phần VAD Silero (ngưỡng 0,5) không
coi là lời rồi nối các vùng còn lại thành cửa sổ 30 s; mốc trả về mốc gốc nên một câu có thể trải qua cả
đoạn đã bị cắt ("最[10,72-11,52] 让[18,66-18,88]..."). Lời nhỏ, lời đang khóc, giọng qua xử lý mà Silero
cho xác suất dưới 0,5 vì vậy không bao giờ tới Whisper, và lỗ bị mốc câu che nên lượt hai (docs/adr/1013)
không thấy.

Vì sao theo năng lượng: vocals đã tách nhạc nên gần như chỉ còn giọng; khung to gần bằng mức lời của phim là
tiếng người (lời, tiếng khóc, tiếng thở mạnh), còn Silero cho các câu đó xác suất 0,14-0,4. Bộ lọc ảo giác của
adapter loại phần không thành lời.

    snap_to_voice(segments, samples, sr) kéo mốc từ theo giọng (vocals)
    word_spans(segments)                 phần đã chép theo mốc từng từ
    energy_spans(samples, sr, covered)   vùng vocals có năng lượng, ngưỡng theo mức lời của phim
    find_gaps(samples, sr, segments)     lỗ cần chép lại
    split_around(segments, inserted, language)   tách câu cũ quanh câu chép thêm
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Sequence

import numpy as np

from dubcore.core.interfaces import Segment

SHORT_WORD_S = 0.1               # từ ngắn hơn (chữ cuối câu bị căn mốc ép còn vài chục ms) ...
SHORT_WORD_EXT_S = 0.3           # ... coi như dài chừng này (không quá từ sau): phần ngân không phải lỗ
HOP_S = 0.02
REL_DB = -20.0                   # có tiếng: to hơn mức lời của phim + REL_DB
FLOOR_MARGIN_DB = 10.0           # và cao hơn sàn nhiễu ít nhất chừng này
FLOOR_PERCENTILE = 10
MIN_SILENCE_S = 0.25             # khoảng lặng ngắn hơn trong vùng có tiếng được lấp
COVER_PAD_S = 0.2                # từ đã chép coi như phủ thêm mỗi bên
MERGE_GAP_S = 0.5                # hai lỗ cách nhau không quá chừng này thì nối
MIN_GAP_S = 0.3                  # bỏ lỗ ngắn hơn
# snap_to_voice: khung vocals to hơn mức lời + SNAP_REL_DB là đang phát âm; kéo cuối từ tới khi gặp quãng
# không tiếng từ SNAP_PAUSE_S, không quá đầu từ sau (cách SNAP_WORD_GAP_S), mỗi từ trong câu thêm tối đa
# SNAP_WORD_EXT_S, từ cuối câu tối đa SNAP_TAIL_S (cách câu sau SNAP_SEG_GAP_S); đầu từ đầu câu kéo ngược tối
# đa SNAP_HEAD_S. Không bao giờ thu ngắn từ.
SNAP_REL_DB = -18.0
SNAP_PAUSE_S = 0.12
SNAP_WORD_EXT_S = 0.8
SNAP_TAIL_S = 1.0
SNAP_HEAD_S = 0.5
SNAP_WORD_GAP_S = 0.02
SNAP_SEG_GAP_S = 0.05


def word_spans(segments: Sequence[Segment]) -> list[tuple[float, float]]:
    """Phần đã chép theo mốc từng từ (câu không có từ có mốc thì cả câu), theo thời gian. Từ ngắn hơn
    SHORT_WORD_S kéo dài tới SHORT_WORD_EXT_S (không quá đầu từ sau)."""
    raw: list[tuple[float, float]] = []
    for seg in segments:
        timed = [(float(w.start), float(w.end)) for w in seg.words or []
                 if _num(w.start) and _num(w.end) and float(w.end) >= float(w.start)]
        raw.extend(timed if timed else [(float(seg.start), float(seg.end))])
    raw.sort()
    out: list[tuple[float, float]] = []
    for k, (a, b) in enumerate(raw):
        if b - a < SHORT_WORD_S:
            nxt = raw[k + 1][0] if k + 1 < len(raw) else a + SHORT_WORD_EXT_S
            b = max(b, min(a + SHORT_WORD_EXT_S, nxt))
        out.append((a, b))
    return out


def voiced_frames(samples: Any, sr: int, covered: Sequence[tuple[float, float]], rel_db: float = REL_DB,
                  hop_s: float = HOP_S) -> tuple[np.ndarray, float]:
    """(mảng bool theo khung hop_s: vocals đang có tiếng, độ dài khung giây). Có tiếng: to hơn mức lời của
    phim + rel_db (mức lời = trung vị dB các khung nằm trong `covered`; chưa có thì phân vị 80) và cao hơn sàn
    nhiễu (phân vị FLOOR_PERCENTILE) ít nhất FLOOR_MARGIN_DB."""
    hop = max(1, int(round(hop_s * sr)))
    n = len(samples) // hop
    if n == 0:
        return np.zeros(0, dtype=bool), hop / sr
    frames = np.asarray(samples[:n * hop], dtype=np.float64).reshape(n, hop)
    db = 10.0 * np.log10(np.mean(frames ** 2, axis=1) + 1e-12)
    mids = (np.arange(n) + 0.5) * hop / sr
    under = np.zeros(n, dtype=bool)
    for a, b in covered:
        under[(mids >= a) & (mids <= b)] = True
    level = float(np.median(db[under])) if under.any() else float(np.percentile(db, 80))
    floor = float(np.percentile(db, FLOOR_PERCENTILE))
    return db > max(level + rel_db, floor + FLOOR_MARGIN_DB), hop / sr


def energy_spans(samples: Any, sr: int, covered: Sequence[tuple[float, float]], rel_db: float = REL_DB,
                 hop_s: float = HOP_S, min_silence: float = MIN_SILENCE_S) -> list[tuple[float, float]]:
    """Vùng có tiếng của vocals (voiced_frames); khoảng lặng ngắn hơn min_silence được lấp."""
    active, step = voiced_frames(samples, sr, covered, rel_db, hop_s)
    if len(active) == 0:
        return []
    hop = step * sr
    edges = np.flatnonzero(np.diff(np.concatenate([[0], active.astype(np.int8), [0]])))
    out: list[tuple[float, float]] = []
    for i, j in zip(edges[0::2], edges[1::2]):
        a, b = float(i * hop / sr), float(j * hop / sr)
        if out and a - out[-1][1] < min_silence:
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


def _voiced_until(voiced: np.ndarray, step: float, t: float, limit: float, pause: float) -> float:
    """Từ t đi tới trước: chỗ kết thúc của đoạn có tiếng cuối cùng trước khi gặp quãng không tiếng dài từ
    `pause` giây, không quá limit; không có tiếng thì t."""
    last, quiet = t, 0.0
    i = int(t / step)
    while i < len(voiced) and i * step < limit:
        if voiced[i]:
            last, quiet = (i + 1) * step, 0.0
        else:
            quiet += step
            if quiet >= pause - 1e-9:
                break
        i += 1
    return min(max(t, last), max(t, limit))


def _voiced_since(voiced: np.ndarray, step: float, t: float, limit: float, pause: float) -> float:
    """Như _voiced_until nhưng đi lùi: chỗ bắt đầu của đoạn có tiếng sớm nhất, không trước limit."""
    first, quiet = t, 0.0
    i = min(int(t / step), len(voiced)) - 1
    while i >= 0 and (i + 1) * step > limit:
        if voiced[i]:
            first, quiet = i * step, 0.0
        else:
            quiet += step
            if quiet >= pause - 1e-9:
                break
        i -= 1
    return max(min(t, first), min(t, limit))


def snap_to_voice(segments: Sequence[Segment], samples: Any, sr: int, rel_db: float = SNAP_REL_DB,
                  pause: float = SNAP_PAUSE_S, word_ext: float = SNAP_WORD_EXT_S, tail: float = SNAP_TAIL_S,
                  head: float = SNAP_HEAD_S) -> list[Segment]:
    """Kéo mốc từ tới chỗ diễn viên thật sự phát âm (xem đầu module): cuối mỗi từ kéo tới khi vocals hết
    tiếng (quãng không tiếng từ `pause` giây), không quá từ sau trong câu (thêm tối đa `word_ext` giây) hay
    câu sau (từ cuối câu, thêm tối đa `tail`); đầu từ đầu câu kéo ngược tối đa `head` giây, không quá câu
    trước. Mốc câu nới theo từ. Không thu ngắn từ nào; câu không có từ có mốc giữ nguyên."""
    timed = [(si, wi, w) for si, seg in enumerate(segments) for wi, w in enumerate(seg.words or [])
             if _num(w.start) and _num(w.end)]
    if not timed:
        return list(segments)
    covered = [(float(w.start), float(w.end)) for _si, _wi, w in timed]
    voiced, step = voiced_frames(samples, sr, covered, rel_db)
    duration = len(samples) / sr
    timed.sort(key=lambda z: (float(z[2].start), float(z[2].end)))
    ends: dict[tuple[int, int], float] = {}
    for k, (si, wi, w) in enumerate(timed):
        end = float(w.end)
        if k + 1 < len(timed):
            nsi, _nwi, nw = timed[k + 1]
            if nsi == si:
                limit = min(float(nw.start) - SNAP_WORD_GAP_S, end + word_ext)
            else:
                limit = min(float(nw.start) - SNAP_SEG_GAP_S, end + tail)
        else:
            limit = min(duration, end + tail)
        ends[(si, wi)] = _voiced_until(voiced, step, end, limit, pause)
    starts: dict[tuple[int, int], float] = {}
    prev_end = 0.0
    seen: set[int] = set()
    for si, wi, w in timed:
        if si not in seen:
            seen.add(si)
            start = float(w.start)
            lower = max(prev_end + SNAP_SEG_GAP_S if prev_end > 0 else 0.0, start - head)
            starts[(si, wi)] = _voiced_since(voiced, step, start, lower, pause)
        prev_end = max(prev_end, ends[(si, wi)])
    out: list[Segment] = []
    for si, seg in enumerate(segments):
        words = [replace(w, start=round(starts.get((si, wi), float(w.start)), 3),
                         end=round(ends[(si, wi)], 3)) if (si, wi) in ends else w
                 for wi, w in enumerate(seg.words or [])]
        spans = [(float(w.start), float(w.end)) for w in words if _num(w.start) and _num(w.end)]
        if not spans:
            out.append(seg)
            continue
        out.append(replace(seg, start=min(float(seg.start), min(a for a, _ in spans)),
                           end=max(float(seg.end), max(b for _, b in spans)), words=words))
    return out


def subtract_spans(spans: Sequence[tuple[float, float]], covered: Sequence[tuple[float, float]],
                   pad: float = COVER_PAD_S, merge_gap: float = MERGE_GAP_S,
                   min_len: float = MIN_GAP_S) -> list[tuple[float, float]]:
    """Phần của `spans` không nằm trong `covered` (mỗi khoảng nới `pad` mỗi bên); nối phần cách nhau không quá
    merge_gap, bỏ phần ngắn hơn min_len."""
    cov = sorted((a - pad, b + pad) for a, b in covered if b >= a)
    holes: list[tuple[float, float]] = []
    for s, e in sorted(spans):
        cur = s
        for ca, cb in cov:
            if cb <= cur or ca >= e:
                continue
            if ca > cur:
                holes.append((cur, ca))
            cur = max(cur, cb)
            if cur >= e:
                break
        if cur < e:
            holes.append((cur, e))
    merged: list[tuple[float, float]] = []
    for a, b in holes:
        if merged and a - merged[-1][1] <= merge_gap:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return [(round(a, 3), round(b, 3)) for a, b in merged if b - a >= min_len]


def find_gaps(samples: Any, sr: int, segments: Sequence[Segment],
              extra: Sequence[tuple[float, float]] = ()) -> list[tuple[float, float]]:
    """Lỗ cần chép lại: vùng có tiếng (energy_spans, cộng `extra`, ví dụ vùng VAD của adapter) không từ nào
    phủ."""
    covered = word_spans(segments)
    return subtract_spans([*energy_spans(samples, sr, covered), *extra], covered)


def split_around(segments: Sequence[Segment], inserted: Sequence[Segment], language: str) -> list[Segment]:
    """Tách câu cũ có từ ở cả trước lẫn sau một câu chép thêm (câu trải qua lỗ): mỗi phần giữ các từ của nó,
    lời là các từ nối lại (zh viết liền, còn lại cách nhau dấu cách), mốc bó vào từ đầu, từ cuối. Câu không bị
    chèn giữ nguyên. Để chia lại câu (asr._resegment) nối từ đúng thứ tự thời gian."""
    sep = "" if language == "zh" else " "
    mids = sorted((float(r.start) + float(r.end)) / 2 for r in inserted)
    out: list[Segment] = []
    for seg in segments:
        words = [w for w in seg.words or [] if _num(w.start) and _num(w.end)]
        if len(words) < 2 or len(words) != len(seg.words or []):
            out.append(seg)
            continue
        parts: list[list[Any]] = [[]]
        for w in words:
            # tách giữa hai từ liền nhau khi tâm một câu chép thêm nằm giữa chúng
            if parts[-1] and any(float(parts[-1][-1].end) <= m <= float(w.start) for m in mids):
                parts.append([])
            parts[-1].append(w)
        if len(parts) == 1:
            out.append(seg)
            continue
        for p in parts:
            out.append(replace(seg, start=float(p[0].start), end=float(p[-1].end),
                               text=sep.join((w.text or "").strip() for w in p), words=list(p)))
    return sorted(out, key=lambda s: (s.start, s.end))


def merge_spans(spans: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    """Hợp các khoảng (chồng hoặc chạm nhau thì gộp), theo thời gian."""
    out: list[tuple[float, float]] = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        elif b > a:
            out.append((a, b))
    return out


def _num(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and np.isfinite(float(x))


__all__ = ["energy_spans", "find_gaps", "merge_spans", "snap_to_voice", "split_around", "subtract_spans",
           "voiced_frames", "word_spans"]
