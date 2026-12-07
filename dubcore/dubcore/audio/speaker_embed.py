"""Chứng cứ âm học cho gán người nói (docs/adr/1017): embedding giọng và cao độ của từng đơn vị lời.

    SpeakerEmbedder(model_path, device).load(); .embed([wav 16 kHz, ...]) -> mảng [n, d] đã chuẩn hoá
    add_evidence(units, vocals, embedder, gender_clf)
                                            gắn Unit.sims (độ giống tới tâm từng nhãn), Unit.f0, Unit.gender,
                                            Unit.female_p (khi có model giới tính, dubcore.audio.gender)
    f0_median(x, sr)                        cao độ trung vị (Hz) theo tự tương quan, None khi không đủ khung
    hữu thanh

Model: microsoft/wavlm-base-plus-sv (WavLMForXVector của transformers, 512 chiều), đã có ở
${DUB_DATA_DIR}/models/wavlm-base-plus-sv. Khâu diarize chạy trong venv moss (torch, torchaudio,
transformers);
module không import torch ở mức module. Thiếu torch/transformers hoặc model thì add_evidence chỉ gắn cao độ.

Tâm của một nhãn là trung bình embedding các đơn vị của nhãn đó dài từ CENTROID_MIN_S (không tính đơn vị không
lời); độ giống của một đơn vị tới tâm nhãn của chính nó tính kiểu bỏ-một-ra (trừ chính nó khỏi tâm) để không
tự
khen mình. Đơn vị ngắn hơn EMBED_MIN_S không có embedding (quá ngắn để tin).
"""

from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from dubcore.audio.attribution import Unit
from dubcore.audio.levels import read_span

log = logging.getLogger(__name__)

SR = 16_000
EMBED_MIN_S = 0.4
CENTROID_MIN_S = 1.0
MAX_EMBED_S = 8.0
F0_MIN, F0_MAX = 70.0, 400.0
FEMALE_F0 = 165.0
BATCH = 16


def _resample(x: np.ndarray, sr: int) -> np.ndarray:
    if sr == SR or x.size == 0:
        return x.astype(np.float32)
    n = int(round(len(x) * SR / sr))
    if n <= 1:
        return np.zeros(0, dtype=np.float32)
    # nội suy tuyến tính đủ cho cao độ và embedding giọng nói (dải dưới 8 kHz)
    t_src = np.arange(len(x)) / sr
    t_dst = np.arange(n) / SR
    return np.interp(t_dst, t_src, x).astype(np.float32)


def f0_median(x: np.ndarray, sr: int = SR) -> float | None:
    """Cao độ trung vị (Hz) của các khung 40 ms có tiếng và tuần hoàn rõ (tự tương quan chuẩn hoá >= 0,5)."""
    frame = int(0.04 * sr)
    hop = int(0.02 * sr)
    if len(x) < frame:
        return None
    lo, hi = int(sr / F0_MAX), int(sr / F0_MIN)
    energy_floor = 10 ** (-45 / 10)
    vals: list[float] = []
    for start in range(0, len(x) - frame, hop):
        fr = x[start:start + frame].astype(np.float64)
        fr = fr - fr.mean()
        e = float(np.mean(fr * fr))
        if e < energy_floor:
            continue
        ac = np.correlate(fr, fr, mode="full")[frame - 1:]
        if ac[0] <= 0 or hi >= len(ac):
            continue
        seg = ac[lo:hi] / ac[0]
        k = int(np.argmax(seg))
        if seg[k] >= 0.5:
            vals.append(sr / (lo + k))
    if len(vals) < 3:
        return None
    return float(np.median(vals))


def gender_of(f0: float | None) -> str | None:
    if f0 is None:
        return None
    return "female" if f0 >= FEMALE_F0 else "male"


class SpeakerEmbedder:
    """WavLM x-vector (transformers). device "auto": cuda khi có, không thì cpu."""

    def __init__(self, model_path: str | Path, device: str = "auto") -> None:
        self.model_path = Path(model_path)
        self.device = device
        self._model: Any = None
        self._fe: Any = None
        self._torch: Any = None

    def load(self) -> None:
        import torch
        from transformers import AutoFeatureExtractor, WavLMForXVector

        dev = self.device
        if dev == "auto":
            dev = "cuda" if torch.cuda.is_available() else "cpu"
        self._torch = torch
        self._fe = AutoFeatureExtractor.from_pretrained(str(self.model_path))
        self._model = WavLMForXVector.from_pretrained(str(self.model_path)).to(dev).eval()
        self.device = dev

    def unload(self) -> None:
        self._model = None
        self._fe = None
        if self._torch is not None and self.device == "cuda":
            self._torch.cuda.empty_cache()

    def embed(self, waves: Sequence[np.ndarray]) -> np.ndarray:
        torch = self._torch
        out: list[np.ndarray] = []
        for start in range(0, len(waves), BATCH):
            batch = [w[: int(MAX_EMBED_S * SR)] for w in waves[start:start + BATCH]]
            inputs = self._fe(batch, sampling_rate=SR, return_tensors="pt", padding=True,
                              return_attention_mask=True)
            inputs = {k: v.to(self.device) for k, v in inputs.items()}
            with torch.inference_mode():
                emb = self._model(**inputs).embeddings
            emb = torch.nn.functional.normalize(emb.float(), dim=-1)
            out.append(emb.cpu().numpy())
        return np.concatenate(out, axis=0) if out else np.zeros((0, 512), dtype=np.float32)


def add_evidence(units: Sequence[Unit], vocals: Path, embedder: SpeakerEmbedder | None,
                 gender_clf: Any = None) -> int:
    """Gắn f0, gender cho mọi đơn vị đủ dài và sims khi có embedder; trả số đơn vị có embedding.

    Có gender_clf (dubcore.audio.gender.GenderClassifier đã load) thì gender theo model (female_p), vùng không
    chắc là None; không có thì theo cao độ (hay sai khi hét, quát)."""
    waves: dict[int, np.ndarray] = {}
    for u in units:
        if u.duration < EMBED_MIN_S:
            continue
        x, sr = read_span(vocals, u.start, u.end)
        w = _resample(x, sr)
        if w.size < int(EMBED_MIN_S * SR):
            continue
        waves[u.uid] = w
        u.f0 = f0_median(w, SR)
        u.gender = gender_of(u.f0)
    if gender_clf is not None and waves:
        from dubcore.audio.gender import gender_from_prob

        by = {u.uid: u for u in units}
        for uid, p in zip(waves, gender_clf.female_probs(list(waves.values()))):
            by[uid].female_p = round(p, 4)
            by[uid].gender = gender_from_prob(p)
    if embedder is None or not waves:
        return 0
    ids = list(waves)
    emb = embedder.embed([waves[i] for i in ids])
    vec = {uid: emb[k] for k, uid in enumerate(ids)}
    by_uid = {u.uid: u for u in units}
    sums: dict[str, np.ndarray] = {}
    counts: dict[str, int] = {}
    members: dict[int, bool] = {}
    for uid, e in vec.items():
        u = by_uid[uid]
        if u.duration >= CENTROID_MIN_S and not u.nonverbal:
            sums[u.label] = sums.get(u.label, np.zeros_like(e)) + e
            counts[u.label] = counts.get(u.label, 0) + 1
            members[uid] = True
    if not sums:   # nhãn nào cũng chỉ có đơn vị ngắn: dùng mọi đơn vị có embedding
        for uid, e in vec.items():
            lab = by_uid[uid].label
            sums[lab] = sums.get(lab, np.zeros_like(e)) + e
            counts[lab] = counts.get(lab, 0) + 1
            members[uid] = True
    for uid, e in vec.items():
        u = by_uid[uid]
        sims: dict[str, float] = {}
        for lab, total in sums.items():
            n = counts[lab]
            c = total
            if lab == u.label and members.get(uid):
                if n <= 1:
                    continue
                c = total - e
            norm = float(np.linalg.norm(c))
            if norm <= 0:
                continue
            sims[lab] = round(float(np.dot(e, c / norm)), 4)
        if sims and not all(math.isnan(v) for v in sims.values()):
            u.sims = sims
    return len(vec)


__all__ = ["SpeakerEmbedder", "add_evidence", "f0_median", "gender_of"]
