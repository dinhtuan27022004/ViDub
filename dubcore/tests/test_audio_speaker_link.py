"""dubcore.audio.speaker_link: chia cửa sổ, nối nhãn theo vùng chồng và embedding, ghép lượt (ADR 1003)."""

from __future__ import annotations

import numpy as np
import pytest

from dubcore.audio.speaker_link import (
    Node,
    embedding_spans,
    limit_clusters,
    link_speakers,
    overlap_links,
    plan_windows,
    stitch,
)
from dubcore.core.interfaces import SpeakerTurn as T


def _unit(*v: float) -> np.ndarray:
    a = np.asarray(v, dtype=float)
    return a / np.linalg.norm(a)


def test_plan_windows() -> None:
    assert plan_windows(200.0, 300.0, 30.0) == [(0.0, 200.0)]
    assert plan_windows(330.0, 300.0, 30.0) == [(0.0, 330.0)]
    w = plan_windows(586.0, 300.0, 30.0)
    assert len(w) == 3 and w[0][0] == 0.0 and w[-1][1] == 586.0
    lengths = [b - a for a, b in w]
    assert max(lengths) <= 300.0 and max(lengths) - min(lengths) < 1e-2
    for (_, a1), (b0, _) in zip(w, w[1:]):
        assert a1 - b0 == pytest.approx(30.0, abs=1e-2)


def test_overlap_links_match_co_speaking() -> None:
    windows = [(0.0, 100.0), (90.0, 200.0)]
    left = [T(80.0, 95.0, "speaker_0"), T(95.0, 100.0, "speaker_1")]
    right = [T(90.0, 95.0, "speaker_3"), T(95.0, 100.0, "speaker_0"), T(100.0, 150.0, "speaker_2")]
    links = overlap_links([left, right], windows)
    assert sorted(links) == [("w0:speaker_0", "w1:speaker_3"), ("w0:speaker_1", "w1:speaker_0")]
    assert overlap_links([left, [T(99.5, 100.0, "speaker_9")]], windows) == []   # dưới 1 s


def test_link_speakers_uses_must_links_embeddings_and_cannot_links() -> None:
    a, b, c = _unit(1, 0, 0), _unit(0, 1, 0), _unit(0, 0, 1)
    nodes = [Node("w0:x", 0, a, 10.0), Node("w0:y", 0, _unit(1, 0.4, 0), 3.0),   # cùng cửa sổ, khá giống x
             Node("w1:p", 1, b, 5.0), Node("w2:q", 2, _unit(1, 0.05, 0), 4.0),   # q giống x, ở cửa sổ khác
             Node("w2:r", 2, c, 2.0), Node("w1:s", 1, None, 1.0)]
    m = link_speakers(nodes, must=[("w1:s", "w2:r")], threshold=0.8)
    assert m["w0:x"] == m["w2:q"]                    # gộp theo embedding qua cửa sổ
    assert m["w0:x"] != m["w0:y"]                    # cùng cửa sổ: không gộp dù giống
    assert m["w1:s"] == m["w2:r"]                    # gộp theo vùng chồng dù s không có embedding
    assert m["w1:p"] not in {m["w0:x"], m["w2:r"]}
    assert m["w0:x"] == "SPEAKER_00"                 # cụm nói nhiều nhất
    conflict = link_speakers(nodes, must=[("w0:x", "w2:q"), ("w0:y", "w2:q")], threshold=0.99)
    assert conflict["w0:x"] == conflict["w2:q"] != conflict["w0:y"]


def test_limit_clusters() -> None:
    nodes = [Node("w0:a", 0, _unit(1, 0), 10.0), Node("w0:b", 0, _unit(0, 1), 8.0),
             Node("w1:c", 1, _unit(0.1, 1), 1.0), Node("w1:d", 1, None, 0.5)]
    mapping = {"w0:a": "S0", "w0:b": "S1", "w1:c": "S2", "w1:d": "S3"}
    out = limit_clusters(mapping, nodes, 2)
    assert out["w1:c"] == "S1" and out["w1:d"] == "S0" and set(out.values()) == {"S0", "S1"}
    assert limit_clusters(mapping, nodes, 4) == mapping


def test_stitch_cuts_overlap_in_middle() -> None:
    windows = [(0.0, 100.0), (90.0, 200.0)]
    left = [T(80.0, 100.0, "speaker_0")]
    right = [T(90.0, 120.0, "speaker_1")]
    out = stitch([left, right], windows, {"w0:speaker_0": "SPEAKER_00", "w1:speaker_1": "SPEAKER_00"})
    assert [(t.start, t.end, t.label) for t in out] == [(80.0, 95.0, "SPEAKER_00"),
                                                       (95.0, 120.0, "SPEAKER_00")]


def test_embedding_spans_skip_overlap_and_short() -> None:
    turns = [T(0.0, 5.0, "a"), T(3.0, 4.0, "b"), T(6.0, 6.5, "a"), T(10.0, 30.0, "a")]
    spans = embedding_spans(turns, "a", min_s=1.0, max_span_s=10.0, max_total_s=60.0)
    assert spans == [(0.0, 3.0), (4.0, 5.0), (10.0, 20.0)]
    assert embedding_spans(turns, "a", max_total_s=5.0) == [(10.0, 20.0)]
