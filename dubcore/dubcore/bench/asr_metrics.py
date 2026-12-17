"""Metric của khâu diarize cho dubcore.bench (mục Bộ metric: DER thô, DER theo câu, sai số số người nói).

Nhãn tham chiếu gán theo câu ASR của bộ test (ref/{item}.json, docs/adr/1001): mỗi câu một nhân vật, hoặc
nhãn đặc biệt "?" (không rõ), "multi" (câu có lời nhiều người), "none" (không phải lời thoại). Câu nhãn đặc
biệt không được chấm và vùng thời gian của chúng bị loại khỏi UEM.

    read_rttm / write_rttm               RTTM <-> list[SpeakerTurn]
    sentence_scores(ref, turns)          độ đúng người nói theo câu (ghép nhãn 1-1 tối ưu theo thời lượng),
                                         purity, coverage, số người nói
    der_components(ref, turns, collar)   DER trong vùng câu đã gán nhãn (pyannote.metrics, chỉ ở venv bench)
    paired_bootstrap(w, ok_a, ok_b)      CI 95% của hiệu độ đúng giữa hai hệ thống, ghép cặp theo câu
    assignment(score)                    ghép 1-1 cực đại (Hungarian), numpy thuần để chạy được ở venv core
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from dubcore.audio.diarize import label_for
from dubcore.core.interfaces import SpeakerTurn

SKIP_LABELS = frozenset({"?", "multi", "none"})
MIN_SPEAKER_S = 3.0          # N_ref, N_hyp chỉ đếm người có >= 3 giây thoại (mục Bộ metric)
WORD_GAP_S = 0.5             # khoảng lặng giữa hai từ dài hơn thế thì cắt lượt tham chiếu


# ---- RTTM ----

def read_rttm(path: Path | str) -> list[SpeakerTurn]:
    turns: list[SpeakerTurn] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        p = line.split()
        if len(p) >= 8 and p[0] == "SPEAKER":
            start, dur = float(p[3]), float(p[4])
            if dur > 0:
                turns.append(SpeakerTurn(start=start, end=start + dur, label=p[7]))
    return sorted(turns, key=lambda t: (t.start, t.end, t.label))


def rttm_text(uri: str, turns: Sequence[SpeakerTurn]) -> str:
    rows = [f"SPEAKER {uri} 1 {t.start:.3f} {t.end - t.start:.3f} <NA> <NA> {t.label} <NA> <NA>"
            for t in sorted(turns, key=lambda t: (t.start, t.end, t.label)) if t.end > t.start]
    return "\n".join(rows) + ("\n" if rows else "")


def segment_turns(segments: Sequence[Mapping[str, Any]]) -> list[SpeakerTurn]:
    """Câu đã gán người nói (đầu ra assign_speakers) -> lượt nói, để chấm "DER theo câu"."""
    return [SpeakerTurn(start=float(s["start"]), end=float(s["end"]), label=str(s["speaker"]))
            for s in segments if float(s["end"]) > float(s["start"])]


# ---- ghép nhãn ----

def assignment(score: np.ndarray) -> list[tuple[int, int]]:
    """Ghép 1-1 hàng-cột có tổng score lớn nhất (Hungarian O(n^3) trên ma trận vuông đã đệm 0)."""
    score = np.asarray(score, dtype=float)
    if score.size == 0:
        return []
    rows, cols = score.shape
    n = max(rows, cols)
    cost = np.zeros((n, n))
    cost[:rows, :cols] = score.max() - score
    cost[:rows, cols:] = score.max()            # cột đệm: ghép vào đó coi như không ghép
    cost[rows:, :] = 0.0
    u = np.zeros(n + 1)
    v = np.zeros(n + 1)
    p = np.zeros(n + 1, dtype=int)             # p[j] = hàng đang ghép với cột j (1-based, 0 = chưa)
    way = np.zeros(n + 1, dtype=int)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = np.full(n + 1, np.inf)
        used = np.zeros(n + 1, dtype=bool)
        while True:
            used[j0] = True
            i0 = p[j0]
            cur = cost[i0 - 1, :] - u[i0] - v[1:]
            free = ~used[1:]
            better = free & (cur < minv[1:])
            minv[1:][better] = cur[better]
            way[1:][better] = j0
            cand = np.where(free, minv[1:], np.inf)
            j1 = int(np.argmin(cand)) + 1
            delta = cand[j1 - 1]
            u[p[used]] += delta
            v[used] -= delta
            minv[1:][free] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while j0:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
    pairs = [(int(p[j]) - 1, j - 1) for j in range(1, n + 1) if p[j] and p[j] - 1 < rows and j - 1 < cols]
    return sorted(pairs)


# ---- theo câu ----

def scored_segments(ref: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [s for s in ref["segments"] if str(s.get("speaker")) not in SKIP_LABELS
            and float(s["end"]) > float(s["start"])]


def _speaker_count(durations: Mapping[str, float]) -> int:
    return sum(1 for v in durations.values() if v >= MIN_SPEAKER_S)


def sentence_scores(ref: Mapping[str, Any], turns: Sequence[SpeakerTurn]) -> dict[str, Any]:
    """Người nói của mỗi câu tham chiếu = nhãn chồng thời gian nhiều nhất (label_for, như khâu diarize).

    acc_dur/acc_cnt: tỉ lệ thời lượng/số câu đúng sau khi ghép nhãn hệ thống <-> nhân vật 1-1 tối ưu theo
    thời lượng; purity: mỗi nhãn hệ thống chủ yếu là một nhân vật; coverage: mỗi nhân vật chủ yếu nằm trong
    một nhãn. sentences giữ (id, thời lượng, đúng/sai) cho bootstrap ghép cặp."""
    segs = scored_segments(ref)
    durs = np.array([float(s["end"]) - float(s["start"]) for s in segs])
    refs = [str(s["speaker"]) for s in segs]
    hyps = [label_for(float(s["start"]), float(s["end"]), turns) if turns else "<none>" for s in segs]
    rl, hl = sorted(set(refs)), sorted(set(hyps))
    mat = np.zeros((len(rl), len(hl)))
    for r, h, d in zip(refs, hyps, durs):
        mat[rl.index(r), hl.index(h)] += d
    mapping = {hl[j]: rl[i] for i, j in assignment(mat)}
    ok = [mapping.get(h) == r for r, h in zip(refs, hyps)]
    total = float(durs.sum())
    ref_dur: dict[str, float] = defaultdict(float)
    for r, d in zip(refs, durs):
        ref_dur[r] += float(d)
    hyp_dur: dict[str, float] = defaultdict(float)
    for t in turns:
        hyp_dur[str(t.label)] += t.end - t.start
    n_ref = _speaker_count(ref_dur)
    n_hyp = _speaker_count(hyp_dur)
    return {
        "acc_dur": float(durs[np.array(ok, dtype=bool)].sum() / total) if total else 0.0,
        "acc_cnt": float(np.mean(ok)) if ok else 0.0,
        "purity": float(mat.max(axis=0).sum() / total) if total else 0.0,
        "coverage": float(mat.max(axis=1).sum() / total) if total else 0.0,
        "n_ref": n_ref, "n_hyp": n_hyp, "abs_dn": abs(n_hyp - n_ref),
        "n_hyp_labels": len(hyp_dur), "n_sent": len(segs), "scored_s": round(total, 3),
        "sentences": [{"id": s["id"], "dur": float(d), "ok": bool(k), "ref": r, "hyp": h,
                       "mapped": mapping.get(h)} for s, d, k, r, h in zip(segs, durs, ok, refs, hyps)],
    }


# ---- DER ----

def reference_turns(ref: Mapping[str, Any],
                    words: Mapping[Any, Sequence[Mapping[str, Any]]]) -> list[SpeakerTurn]:
    """Lượt tham chiếu từ câu đã gán nhãn: theo mốc từ (cắt ở khoảng lặng > 0,5 s), thiếu từ thì cả câu."""
    out: list[SpeakerTurn] = []
    for s in scored_segments(ref):
        lab = str(s["speaker"])
        ws = [w for w in words.get(s["id"]) or words.get(str(s["id"])) or []
              if isinstance(w.get("start"), (int, float)) and isinstance(w.get("end"), (int, float))]
        if not ws:
            out.append(SpeakerTurn(start=float(s["start"]), end=float(s["end"]), label=lab))
            continue
        cur_s, cur_e = float(ws[0]["start"]), float(ws[0]["end"])
        for w in ws[1:]:
            if float(w["start"]) - cur_e > WORD_GAP_S:
                out.append(SpeakerTurn(start=cur_s, end=cur_e, label=lab))
                cur_s = float(w["start"])
            cur_e = max(cur_e, float(w["end"]))
        out.append(SpeakerTurn(start=cur_s, end=cur_e, label=lab))
    return [t for t in out if t.end > t.start]


def scoring_regions(ref: Mapping[str, Any], pad: float = 0.5) -> list[tuple[float, float]]:
    """UEM: hợp các câu đã gán nhãn (nới pad giây mỗi bên), trừ vùng câu nhãn đặc biệt. Chỉ chấm trong vùng
    có nhãn vì ASR có thể sót lời: lời bị sót không có nhãn nên không được tính false alarm."""
    keep = sorted((max(0.0, float(s["start"]) - pad), float(s["end"]) + pad) for s in scored_segments(ref))
    drop = sorted((float(s["start"]), float(s["end"])) for s in ref["segments"]
                  if str(s.get("speaker")) in SKIP_LABELS)
    merged: list[list[float]] = []
    for a, b in keep:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    out: list[tuple[float, float]] = []
    for a, b in merged:
        pieces = [(a, b)]
        for da, db in drop:
            nxt = []
            for pa, pb in pieces:
                if db <= pa or da >= pb:
                    nxt.append((pa, pb))
                    continue
                if da > pa:
                    nxt.append((pa, da))
                if db < pb:
                    nxt.append((db, pb))
            pieces = nxt
        out.extend((pa, pb) for pa, pb in pieces if pb - pa > 1e-3)
    return out


def der_components(ref_turns: Sequence[SpeakerTurn], hyp_turns: Sequence[SpeakerTurn],
                   regions: Sequence[tuple[float, float]], collar: float) -> dict[str, float]:
    """DER = (false alarm + missed + confusion) / tổng thoại tham chiếu, pyannote.metrics, skip_overlap=False.
    collar là tổng độ rộng (chia đôi hai bên ranh giới), như mục Bộ metric."""
    from pyannote.core import Annotation, Segment, Timeline
    from pyannote.metrics.diarization import DiarizationErrorRate

    def ann(turns: Sequence[SpeakerTurn]) -> Annotation:
        a = Annotation()
        for k, t in enumerate(turns):
            a[Segment(t.start, t.end), k] = t.label
        return a

    uem = Timeline([Segment(a, b) for a, b in regions])
    metric = DiarizationErrorRate(collar=collar, skip_overlap=False)
    comp = metric.compute_components(ann(ref_turns), ann(hyp_turns), uem=uem)
    total = float(comp["total"]) or 1.0
    return {"der": float(metric.compute_metric(comp)), "miss": float(comp["missed detection"]) / total,
            "fa": float(comp["false alarm"]) / total, "conf": float(comp["confusion"]) / total,
            "ref_s": float(comp["total"])}


# ---- thống kê ----

def paired_bootstrap(weights: Sequence[float], ok_a: Sequence[bool], ok_b: Sequence[bool],
                     n: int = 10_000, seed: int = 1234) -> dict[str, float]:
    """Hiệu độ đúng có trọng số (a - b) và CI 95% bootstrap ghép cặp theo câu (mục Bộ metric)."""
    w = np.asarray(weights, dtype=float)
    a = np.asarray(ok_a, dtype=float)
    b = np.asarray(ok_b, dtype=float)
    if not len(w) or w.sum() <= 0:
        return {"diff": 0.0, "lo": 0.0, "hi": 0.0, "n": 0}
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(w), size=(n, len(w)))
    ww = w[idx]
    diffs = ((ww * a[idx]).sum(axis=1) - (ww * b[idx]).sum(axis=1)) / ww.sum(axis=1)
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    return {"diff": float(((w * a).sum() - (w * b).sum()) / w.sum()), "lo": float(lo), "hi": float(hi),
            "n": int(len(w))}


__all__ = ["MIN_SPEAKER_S", "SKIP_LABELS", "assignment", "der_components", "paired_bootstrap", "read_rttm",
           "reference_turns", "rttm_text", "scored_segments", "scoring_regions", "segment_turns",
           "sentence_scores"]
