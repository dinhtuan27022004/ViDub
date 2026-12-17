"""dubcore.audio.gender: gộp xác suất theo nhân vật, ngưỡng; model thật đánh dấu model."""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest

from dubcore.audio import gender as g


def test_gender_from_prob_has_unsure_band() -> None:
    assert g.gender_from_prob(0.9) == "female"
    assert g.gender_from_prob(0.1) == "male"
    assert g.gender_from_prob(0.5) is None
    assert g.gender_from_prob(None) is None


def test_pooled_prob_weights_duration_and_needs_evidence() -> None:
    assert g.pooled_prob([(0.9, 0.5)]) is None                     # dưới SPEAKER_MIN_S
    p = g.pooled_prob([(0.02, 3.0), (0.6, 0.5)])
    assert p is not None and p < g.MALE_MAX                       # câu dài, chắc thắng câu ngắn
    cap = g.pooled_prob([(0.02, 40.0), (0.98, 4.0)])
    assert cap is not None and 0.3 < cap < 0.7                    # câu rất dài bị cắt trọng số


class _FakeClf:
    def __init__(self, by_len: dict[int, float]) -> None:
        self.by_len = by_len

    def female_probs(self, waves: list[np.ndarray]) -> list[float]:
        return [self.by_len.get(round(len(w) / g.SR), 0.5) for w in waves]


def test_speaker_genders_pools_segments(tmp_path: Path) -> None:
    import soundfile as sf

    voc = tmp_path / "vocals.wav"
    sf.write(voc, np.zeros(16_000 * 12, dtype=np.float32), 16_000)
    segs = [{"id": 1, "start": 0.0, "end": 2.0, "speaker": "SPK_0"},
            {"id": 2, "start": 2.0, "end": 5.0, "speaker": "SPK_1"},
            {"id": 3, "start": 5.0, "end": 5.2, "speaker": "SPK_1"},            # quá ngắn
            {"id": 4, "start": 6.0, "end": 10.0, "speaker": "SPK_2", "keep_original": True}]
    out = g.speaker_genders(_FakeClf({2: 0.05, 3: 0.95}), voc, segs)  # type: ignore[arg-type]
    assert out == {"SPK_0": "male", "SPK_1": "female"}


MODEL = Path(os.environ.get("DUB_DATA_DIR", "/data")) / "models" / "voice-gender-classifier"


@pytest.mark.model
@pytest.mark.skipif(not (MODEL / "model.safetensors").is_file(), reason="thiếu model giới tính")
def test_real_model_on_examples() -> None:
    pytest.importorskip("torch")
    pytest.importorskip("torchaudio")
    import soundfile as sf

    clf = g.GenderClassifier(MODEL, "cpu")
    clf.load()
    probs = []
    for name in ("example1.wav", "example2.wav"):
        x, sr = sf.read(MODEL / name, dtype="float32")
        assert sr == g.SR
        probs.append(clf.female_probs([x if x.ndim == 1 else x.mean(axis=1)])[0])
    assert probs[0] > 0.9 and probs[1] < 0.1
