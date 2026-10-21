"""Nối nhãn người nói giữa các cửa sổ của một file dài (docs/adr/1003), numpy thuần, không phụ thuộc model.

Bộ tách người nói có trần số người mỗi lần chạy (Nemotron-3: 8 kênh) chạy từng cửa sổ; nhãn cục bộ của các
cửa sổ được nối thành nhân vật của cả file:
    plan_windows(duration, window_s, overlap_s)      cửa sổ dài bằng nhau, chồng nhau overlap_s giây
    overlap_links(turns_by_window, windows)          ghép người nói hai cửa sổ kề nhau theo thời gian cùng nói
                                                     trong vùng chồng (ràng buộc "là một người")
    link_speakers(nodes, must, threshold)            gom cụm phân cấp theo cosine của embedding: trước hết gộp
                                                     theo must, rồi gộp cặp cụm giống nhất còn >= threshold;
                                                     hai nhãn cùng cửa sổ không bao giờ gộp (model đã tách họ)
    stitch(turns_by_window, windows, mapping)        ghép lượt nói, vùng chồng cắt ở giữa, đổi sang nhãn chung
    limit_clusters(...)                              giữ k cụm nói nhiều nhất, cụm khác về cụm giống nhất
    embedding_spans(turns, label, ...)               đoạn sạch (không chồng người khác) để tính embedding
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Mapping, Sequence

import numpy as np

from dubcore.core.interfaces import SpeakerTurn

MIN_LINK_S = 1.0                 # thời gian cùng nói tối thiểu trong vùng chồng để coi là một người


@dataclass
class Node:
    """Một nhãn cục bộ: key "w<i>:<nhãn>", cửa sổ i, embedding (chuẩn hoá L2, có thể None), thời lượng nói."""
    key: str
    window: int
    emb: np.ndarray | None
    weight: float


@dataclass
class _Cluster:
    keys: list[str]
    windows: set[int]
    emb_sum: np.ndarray | None
    weight: float = 0.0
    emb_weight: float = 0.0

    def mean(self) -> np.ndarray | None:
        if self.emb_sum is None:
            return None
        n = float(np.linalg.norm(self.emb_sum))
        return self.emb_sum / n if n > 0 else None


def plan_windows(duration: float, window_s: float, overlap_s: float) -> list[tuple[float, float]]:
    """Một cửa sổ nếu file ngắn hơn window_s + overlap_s; không thì n cửa sổ dài bằng nhau (<= window_s),
    hai cửa sổ kề nhau chồng overlap_s giây."""
    if duration <= window_s + overlap_s or window_s <= overlap_s:
        return [(0.0, duration)]
    n = math.ceil((duration - overlap_s) / (window_s - overlap_s))
    length = (duration + (n - 1) * overlap_s) / n
    step = length - overlap_s
    out = [(round(i * step, 3), round(min(duration, i * step + length), 3)) for i in range(n)]
    out[-1] = (out[-1][0], duration)
    return out


def _clip(turns: Sequence[SpeakerTurn], a: float, b: float) -> list[SpeakerTurn]:
    out = []
    for t in turns:
        s, e = max(a, t.start), min(b, t.end)
        if e > s:
            out.append(SpeakerTurn(start=s, end=e, label=t.label))
    return out


def overlap_links(turns_by_window: Sequence[Sequence[SpeakerTurn]], windows: Sequence[tuple[float, float]],
                  min_s: float = MIN_LINK_S) -> list[tuple[str, str]]:
    """Cặp (w<i>:a, w<i+1>:b) cùng nói nhiều nhất trong vùng chồng của hai cửa sổ kề nhau (ghép 1-1 tham lam
    theo thời gian cùng nói, mỗi cặp >= min_s giây và >= một nửa thời gian nói ngắn hơn của hai nhãn ở đó)."""
    links: list[tuple[str, str]] = []
    for i in range(len(windows) - 1):
        a0, a1 = windows[i + 1][0], windows[i][1]
        if a1 <= a0:
            continue
        left = _clip(turns_by_window[i], a0, a1)
        right = _clip(turns_by_window[i + 1], a0, a1)
        co: dict[tuple[str, str], float] = {}
        dur_l: dict[str, float] = {}
        dur_r: dict[str, float] = {}
        for t in left:
            dur_l[t.label] = dur_l.get(t.label, 0.0) + t.end - t.start
        for t in right:
            dur_r[t.label] = dur_r.get(t.label, 0.0) + t.end - t.start
        for x in left:
            for y in right:
                ov = min(x.end, y.end) - max(x.start, y.start)
                if ov > 0:
                    co[(x.label, y.label)] = co.get((x.label, y.label), 0.0) + ov
        used_l: set[str] = set()
        used_r: set[str] = set()
        for (la, lb), v in sorted(co.items(), key=lambda kv: -kv[1]):
            if la in used_l or lb in used_r:
                continue
            if v >= min_s and v >= 0.5 * min(dur_l[la], dur_r[lb]):
                links.append((f"w{i}:{la}", f"w{i + 1}:{lb}"))
                used_l.add(la)
                used_r.add(lb)
    return links


def _new_cluster(n: Node) -> _Cluster:
    emb = n.emb * n.weight if n.emb is not None else None
    return _Cluster(keys=[n.key], windows={n.window}, emb_sum=emb, weight=n.weight,
                    emb_weight=n.weight if n.emb is not None else 0.0)


def _merge(a: _Cluster, b: _Cluster) -> _Cluster:
    if a.emb_sum is None:
        emb = b.emb_sum
    elif b.emb_sum is None:
        emb = a.emb_sum
    else:
        emb = a.emb_sum + b.emb_sum
    return _Cluster(keys=a.keys + b.keys, windows=a.windows | b.windows, emb_sum=emb,
                    weight=a.weight + b.weight, emb_weight=a.emb_weight + b.emb_weight)


def link_speakers(nodes: Sequence[Node], must: Sequence[tuple[str, str]], threshold: float) -> dict[str, str]:
    """key cục bộ -> nhãn chung "SPEAKER_<k>" (k theo tổng thời lượng giảm dần). Gộp theo must trước (bỏ
    qua cặp làm hai nhãn cùng cửa sổ chung một cụm), rồi gộp cặp cụm có cosine tâm embedding lớn nhất khi còn
    >= threshold và hai cụm không chung cửa sổ nào."""
    clusters: dict[int, _Cluster] = {}
    where: dict[str, int] = {}
    for k, n in enumerate(nodes):
        clusters[k] = _new_cluster(n)
        where[n.key] = k
    for a, b in must:
        if a not in where or b not in where:
            continue
        ca, cb = where[a], where[b]
        if ca == cb or clusters[ca].windows & clusters[cb].windows:
            continue
        merged = _merge(clusters[ca], clusters[cb])
        clusters[ca] = merged
        del clusters[cb]
        for key in merged.keys:
            where[key] = ca
    while True:
        best: tuple[float, int, int] | None = None
        ids = sorted(clusters)
        means = {i: clusters[i].mean() for i in ids}
        for x in range(len(ids)):
            for y in range(x + 1, len(ids)):
                i, j = ids[x], ids[y]
                if clusters[i].windows & clusters[j].windows or means[i] is None or means[j] is None:
                    continue
                sim = float(np.dot(means[i], means[j]))
                if sim >= threshold and (best is None or sim > best[0]):
                    best = (sim, i, j)
        if best is None:
            break
        _, i, j = best
        clusters[i] = _merge(clusters[i], clusters[j])
        del clusters[j]
    order = sorted(clusters.values(), key=lambda c: (-c.weight, min(c.keys)))
    return {key: f"SPEAKER_{k:02d}" for k, c in enumerate(order) for key in c.keys}


def limit_clusters(mapping: Mapping[str, str], nodes: Sequence[Node], k: int) -> dict[str, str]:
    """Giữ k nhãn chung nói nhiều nhất; nhãn khác về nhãn được giữ có tâm embedding giống nhất (không có
    embedding thì về nhãn nói nhiều nhất)."""
    by_key = {n.key: n for n in nodes}
    groups: dict[str, list[Node]] = {}
    for key, lab in mapping.items():
        groups.setdefault(lab, []).append(by_key[key])
    if len(groups) <= k:
        return dict(mapping)
    weight = {lab: sum(n.weight for n in ns) for lab, ns in groups.items()}
    keep = sorted(groups, key=lambda lab: (-weight[lab], lab))[:k]

    def centroid(ns: Sequence[Node]) -> np.ndarray | None:
        vs = [n.emb * n.weight for n in ns if n.emb is not None]
        if not vs:
            return None
        v = np.sum(vs, axis=0)
        norm = float(np.linalg.norm(v))
        return v / norm if norm > 0 else None

    cents = {lab: centroid(groups[lab]) for lab in keep}
    out = dict(mapping)
    for lab, ns in groups.items():
        if lab in keep:
            continue
        c = centroid(ns)
        target = keep[0]
        cands = [(float(np.dot(c, cents[x])), x) for x in keep if c is not None and cents[x] is not None]
        if cands:
            target = max(cands)[1]
        for n in ns:
            out[n.key] = target
    return out


def stitch(turns_by_window: Sequence[Sequence[SpeakerTurn]], windows: Sequence[tuple[float, float]],
           mapping: Mapping[str, str]) -> list[SpeakerTurn]:
    """Lượt nói của cả file: cửa sổ i giữ phần trong [giữa vùng chồng trước, giữa vùng chồng sau]."""
    cuts = [0.0] + [(windows[i + 1][0] + windows[i][1]) / 2 for i in range(len(windows) - 1)] + [math.inf]
    out: list[SpeakerTurn] = []
    for i, turns in enumerate(turns_by_window):
        for t in _clip(turns, cuts[i], cuts[i + 1]):
            out.append(SpeakerTurn(start=t.start, end=t.end, label=mapping.get(f"w{i}:{t.label}", t.label)))
    return sorted(out, key=lambda t: (t.start, t.end, t.label))


def embedding_spans(turns: Sequence[SpeakerTurn], label: str, min_s: float = 1.0, max_span_s: float = 10.0,
                    max_total_s: float = 60.0) -> list[tuple[float, float]]:
    """Đoạn của label không chồng lượt người khác, dài >= min_s (cắt còn max_span_s), dài trước, tổng
    <= max_total_s: dùng tính embedding của nhãn đó."""
    others = [t for t in turns if t.label != label]
    spans: list[tuple[float, float]] = []
    for t in turns:
        if t.label != label:
            continue
        pieces = [(t.start, t.end)]
        for o in others:
            nxt = []
            for a, b in pieces:
                if o.end <= a or o.start >= b:
                    nxt.append((a, b))
                    continue
                if o.start > a:
                    nxt.append((a, o.start))
                if o.end < b:
                    nxt.append((o.end, b))
            pieces = nxt
        spans.extend((a, min(b, a + max_span_s)) for a, b in pieces if b - a >= min_s)
    spans.sort(key=lambda ab: -(ab[1] - ab[0]))
    out, total = [], 0.0
    for a, b in spans:
        if total >= max_total_s:
            break
        out.append((a, b))
        total += b - a
    return sorted(out)


__all__ = ["MIN_LINK_S", "Node", "embedding_spans", "limit_clusters", "link_speakers", "overlap_links",
           "plan_windows", "stitch"]
