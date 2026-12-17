"""dubcore.bench suite diarize: metric theo câu, ghép nhãn, UEM, bootstrap, gen bằng adapter mock (ADR 1001).

Phần DER cần pyannote.metrics (chỉ có ở venv bench) nên bỏ qua ở venv core."""

from __future__ import annotations

import importlib.util
import itertools
import json
from pathlib import Path

import numpy as np
import numpy.testing as npt
import pytest
import soundfile as sf

from dubcore.bench import asr_metrics as M
from dubcore.bench.common import BenchError, load_testset, resolve_suite, sha256_file
from dubcore.core.interfaces import SpeakerTurn

REPO = Path(__file__).resolve().parents[2]


def _ref(rows: list[tuple[int, float, float, str]]) -> dict:
    return {"item": "X", "characters": sorted({r[3] for r in rows} - M.SKIP_LABELS),
            "segments": [{"id": i, "start": a, "end": b, "text": "", "speaker": s} for i, a, b, s in rows]}


def _brute(m: np.ndarray) -> float:
    r, c = m.shape
    if r <= c:
        return max(sum(m[i, p[i]] for i in range(r)) for p in itertools.permutations(range(c), r))
    return max(sum(m[p[j], j] for j in range(c)) for p in itertools.permutations(range(r), c))


def test_assignment_matches_brute_force() -> None:
    rng = np.random.default_rng(7)
    for _ in range(200):
        r, c = int(rng.integers(1, 6)), int(rng.integers(1, 6))
        m = rng.random((r, c)) * rng.integers(0, 2, (r, c)) * 10
        pairs = M.assignment(m)
        assert len({i for i, _ in pairs}) == len(pairs) and len({j for _, j in pairs}) == len(pairs)
        assert sum(m[i, j] for i, j in pairs) == pytest.approx(_brute(m))
    assert M.assignment(np.zeros((0, 0))) == []


def test_sentence_scores_ignore_label_names_and_special_labels() -> None:
    ref = _ref([(1, 0, 4, "A"), (2, 4, 6, "B"), (3, 6, 8, "?"), (4, 8, 10, "B"), (5, 10, 11, "multi")])
    swapped = [SpeakerTurn(0, 4, "spk1"), SpeakerTurn(4, 11, "spk0")]
    sc = M.sentence_scores(ref, swapped)
    assert sc["acc_dur"] == pytest.approx(1.0) and sc["acc_cnt"] == pytest.approx(1.0)
    assert sc["n_sent"] == 3                       # câu ? và multi không chấm
    assert sc["n_ref"] == 2 and sc["n_hyp"] == 2 and sc["abs_dn"] == 0
    one = M.sentence_scores(ref, [SpeakerTurn(0, 11, "x")])
    assert one["acc_dur"] == pytest.approx(0.5)   # một cụm: chỉ ghép được với A (4 s trên 8 s)
    assert one["purity"] == pytest.approx(0.5) and one["coverage"] == pytest.approx(1.0)
    assert M.sentence_scores(ref, [])["acc_dur"] == pytest.approx(0.5)


def test_scoring_regions_drop_special_sentences() -> None:
    ref = _ref([(1, 1.0, 3.0, "A"), (2, 3.2, 5.0, "multi"), (3, 5.0, 7.0, "B")])
    regions = M.scoring_regions(ref, pad=0.5)
    assert regions[0] == pytest.approx((0.5, 3.2))
    assert regions[1] == pytest.approx((5.0, 7.5))
    assert all(not (a < 4.0 < b) for a, b in regions)


def test_reference_turns_split_on_word_gaps() -> None:
    ref = _ref([(1, 0.0, 5.0, "A"), (2, 5.0, 6.0, "none")])
    words = {1: [{"w": "a", "start": 0.1, "end": 0.5}, {"w": "b", "start": 0.6, "end": 1.0},
                 {"w": "c", "start": 3.0, "end": 3.5}]}
    turns = M.reference_turns(ref, words)
    assert [(t.start, t.end, t.label) for t in turns] == [(0.1, 1.0, "A"), (3.0, 3.5, "A")]


def test_rttm_roundtrip(tmp_path: Path) -> None:
    turns = [SpeakerTurn(1.0, 2.5, "s1"), SpeakerTurn(0.0, 1.0, "s0")]
    (tmp_path / "x.rttm").write_text(M.rttm_text("X", turns))
    back = M.read_rttm(tmp_path / "x.rttm")
    assert [(t.start, t.end, t.label) for t in back] == [(0.0, 1.0, "s0"), (1.0, 2.5, "s1")]


def test_paired_bootstrap() -> None:
    same = M.paired_bootstrap([1, 2, 3], [True, False, True], [True, False, True], n=200)
    assert same["diff"] == 0 and same["lo"] == 0 and same["hi"] == 0
    full = M.paired_bootstrap([1.0] * 20, [True] * 20, [False] * 20, n=200)
    assert full["diff"] == pytest.approx(1.0) and full["lo"] == pytest.approx(1.0)
    assert M.paired_bootstrap([], [], [])["n"] == 0


def test_der_components_perfect_and_swapped() -> None:
    pytest.importorskip("pyannote.metrics")
    ref_t = [SpeakerTurn(0, 2, "A"), SpeakerTurn(2, 4, "B")]
    regions = [(0.0, 4.0)]
    assert M.der_components(ref_t, [SpeakerTurn(0, 2, "x"), SpeakerTurn(2, 4, "y")], regions, 0.0)["der"] == 0
    one = M.der_components(ref_t, [SpeakerTurn(0, 4, "x")], regions, 0.0)
    npt.assert_allclose([one["der"], one["conf"], one["miss"], one["fa"]], [0.5, 0.5, 0.0, 0.0])


def test_resolve_suite(pipeline_cfg: dict) -> None:
    kind, path = resolve_suite(pipeline_cfg, "diarize")
    assert kind == "diarize" and path.name == "diar_v1"
    kind, path = resolve_suite(pipeline_cfg, "diar_v0")
    assert kind == "diarize" and path.name == "diar_v0" and path.parent.name == "bench"
    with pytest.raises(BenchError):
        resolve_suite(pipeline_cfg, "khong_co")


def _build_module():
    spec = importlib.util.spec_from_file_location("build_diar_testset",
                                                  REPO / "scripts" / "build_diar_testset.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_remap_labels_marks_split_sentences_multi() -> None:
    mod = _build_module()
    asr = [{"id": 1, "start": 0.0, "end": 4.0, "text": "a b"},
           {"id": 2, "start": 4.0, "end": 6.0, "text": "c"},
           {"id": 3, "start": 6.0, "end": 8.0, "text": "d"}, {"id": 4, "start": 9.0, "end": 9.5, "text": "e"}]
    labelled = [{"id": 1, "start": 0.0, "end": 2.0, "speaker": "A", "confidence": "high"},
                {"id": 9, "start": 2.0, "end": 4.0, "speaker": "B", "confidence": "low"},
                {"id": 2, "start": 4.0, "end": 5.0, "speaker": "A", "confidence": "high"},
                {"id": 10, "start": 5.0, "end": 6.0, "speaker": "A", "confidence": "low"},
                {"id": 3, "start": 6.0, "end": 8.0, "speaker": "B", "note": "x"}]
    out = {r["id"]: r for r in mod.remap_labels(asr, labelled)}
    assert out[1]["speaker"] == "multi"
    assert out[2]["speaker"] == "A" and out[2]["confidence"] == "low"
    assert out[3]["speaker"] == "B" and out[3]["note"] == "x"
    assert out[4]["speaker"] == "?"


def _tiny_testset(root: Path) -> Path:
    """Bộ test một item: hai đoạn tiếng cách nhau 1,5 s (adapter mock đổi người ở khoảng lặng dài)."""
    sr = 16_000
    t = np.arange(int(2.0 * sr)) / sr
    tone = (0.4 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    gap = np.zeros(int(1.5 * sr), np.float32)
    wav = np.concatenate([gap[: sr // 2], tone, gap, tone, gap[: sr // 2]])
    d = root / "T1"
    d.mkdir(parents=True)
    sf.write(str(d / "mix_16k.wav"), wav, sr, subtype="PCM_16")
    sf.write(str(d / "vocals.wav"), wav, sr, subtype="PCM_16")
    segs = [{"id": 1, "start": 0.5, "end": 2.5, "text": "một"},
            {"id": 2, "start": 4.0, "end": 6.0, "text": "hai"}]
    (d / "segments.json").write_text(json.dumps(segs))
    ref = {"item": "T1", "verified": True, "characters": ["A", "B"],
           "segments": [{**s, "speaker": lab} for s, lab in zip(segs, "AB")]}
    (d / "ref.json").write_text(json.dumps(ref))
    files = {"mix": "T1/mix_16k.wav", "vocals": "T1/vocals.wav", "segments": "T1/segments.json",
             "ref": "T1/ref.json"}
    line = {"item": "T1", "lang": "en", "duration": len(wav) / sr, "files": files, "ref_status": "verified",
            "sha256": {k: sha256_file(root / v) for k, v in files.items()}}
    (root / "manifest.jsonl").write_text(json.dumps(line) + "\n")
    return root


def test_load_testset_detects_changed_file(tmp_path: Path) -> None:
    root = _tiny_testset(tmp_path / "diar_t")
    assert [it["item"] for it in load_testset(root)] == ["T1"]
    (root / "T1" / "ref.json").write_text("{}")
    with pytest.raises(BenchError):
        load_testset(root)


def test_gen_with_mock_adapter_then_score(tmp_path: Path) -> None:
    from dubcore.bench import diarize_gen

    root = _tiny_testset(tmp_path / "diar_t")
    out = tmp_path / "run" / "hyp" / "default"
    assert diarize_gen.main(["--testset", str(root), "--preset", "default", "--profile", "dev",
                             "--out", str(out)]) == 0
    turns = M.read_rttm(out / "T1.rttm")
    assert len({t.label for t in turns}) == 2
    timing = [json.loads(x) for x in (out / "timing.jsonl").read_text().splitlines()]
    assert timing[0]["item"] == "T1" and timing[0]["n_speakers"] == 2
    meta = json.loads((out / "meta.json").read_text())
    assert meta["adapter"] == "mock" and meta["input"] == "vocals"

    pytest.importorskip("pyannote.metrics")
    from dubcore.bench import diarize
    from dubcore.bench.common import testset_digest

    manifest = {"run_id": "brun_test0000", "suite": "diar_t", "testset": str(root),
                "testset_sha256": testset_digest(root), "ref_status": "verified", "items": ["T1"],
                "systems": {"default": meta}}
    (tmp_path / "run" / "manifest.json").write_text(json.dumps(manifest))
    summary = diarize.score(tmp_path / "run")
    assert summary[0]["acc_dur"] == pytest.approx(1.0)
    assert summary[0]["der_sent_c05"] == pytest.approx(0.0, abs=1e-6)
    text = diarize.report([tmp_path / "run"], "default", None)
    assert "| default | vocals |" in text and "Cảnh báo" not in text
