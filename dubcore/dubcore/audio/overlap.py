"""Dò vùng hai người nói cùng lúc trên stems/vocals.wav (docs/adr/1039).

Model là phần segmentation của pyannote speaker-diarization-community-1 (đã có trong models/, venv speech):
với mỗi khung khoảng 17 ms nó trả xác suất của từng tổ hợp người nói (powerset: không ai, 1 người, 2
người). Cả
diarizer mặc định (MOSS) lẫn Whisper đều chỉ xuất một người mỗi thời điểm nên không cho biết chỗ này.

    OverlapDetector(model, device).detect(samples, sr) -> [(start, end)]
    detect_overlap(samples, sr, cfg) -> [(start, end)]     theo stages.asr.overlap; thiếu model thì []

Cửa sổ 10 s trượt STEP_S, xác suất chồng của một khung là trung bình các cửa sổ phủ nó (trọng số nhỏ ở
hai mép, chỗ
model thiếu ngữ cảnh). Vùng bắt đầu khi xác suất từ `onset`, giữ tới khi dưới `offset`; vùng ngắn hơn
`min_s` thì bỏ, hai vùng cách dưới `merge_gap_s` thì nối.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

log = logging.getLogger(__name__)

SR = 16_000
WINDOW_S = 10.0
STEP_S = 2.5
BATCH = 8
ONSET, OFFSET = 0.5, 0.4
MIN_S, MERGE_GAP_S = 0.2, 0.2

Span = tuple[float, float]


def regions(prob: Sequence[float] | np.ndarray, hop_s: float, onset: float = ONSET, offset: float = OFFSET,
            min_s: float = MIN_S, merge_gap_s: float = MERGE_GAP_S) -> list[Span]:
    """Xác suất chồng lời từng khung -> các vùng (xem đầu module)."""
    raw: list[list[float]] = []
    start: int | None = None
    values = [float(p) for p in prob]
    for i, p in enumerate([*values, -1.0]):
        if start is None and p >= onset:
            start = i
        elif start is not None and p < offset:
            raw.append([start * hop_s, i * hop_s])
            start = None
    merged: list[list[float]] = []
    for a, b in raw:
        if merged and a - merged[-1][1] < merge_gap_s:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    return [(round(a, 2), round(b, 2)) for a, b in merged if b - a >= min_s]


def window_starts(total: int, window: int, step: int) -> list[int]:
    """Mẫu đầu của các cửa sổ phủ hết file; cửa sổ cuối sát cuối file."""
    if total <= window:
        return [0]
    starts = list(range(0, total - window, step))
    return [*starts, total - window]


def average_windows(chunks: Sequence[np.ndarray], starts_s: Sequence[float], hop_s: float,
                    frames: int) -> np.ndarray:
    """Trung bình có trọng số các cửa sổ thành một chuỗi `frames` khung."""
    acc, weight = np.zeros(frames), np.zeros(frames)
    for probs, start in zip(chunks, starts_s):
        n = len(probs)
        w = np.hamming(n) if n > 1 else np.ones(n)
        i0 = int(round(start / hop_s))
        i1 = min(frames, i0 + n)
        if i1 <= i0:
            continue
        acc[i0:i1] += probs[:i1 - i0] * w[:i1 - i0]
        weight[i0:i1] += w[:i1 - i0]
    return acc / np.maximum(weight, 1e-9)


class OverlapDetector:
    def __init__(self, model: str | Path, device: str = "auto") -> None:
        self.model_path = Path(model)
        self.device = device
        self._model: Any = None

    def load(self) -> None:
        if self._model is not None:
            return
        import torch
        from pyannote.audio import Model

        dev = self.device
        if dev == "auto":
            dev = "cuda" if torch.cuda.is_available() else "cpu"
        net = Model.from_pretrained(str(self.model_path))
        if net is None:
            raise RuntimeError(f"không nạp được model segmentation {self.model_path}")
        self._model = net.to(torch.device(dev)).eval()
        self.device = dev

    def unload(self) -> None:
        self._model = None
        from dubcore.core.interfaces import free_cuda

        free_cuda()

    def _overlap_columns(self) -> list[int]:
        """Cột powerset có từ hai người: sau "không ai" và từng người một là các tổ hợp."""
        spec = self._model.specifications
        n, most = len(spec.classes), int(spec.powerset_max_classes or 1)
        if most < 2:
            raise RuntimeError("model segmentation không báo được hai người nói cùng lúc")
        return list(range(1 + n, int(spec.num_powerset_classes)))

    def probabilities(self, samples: np.ndarray, sr: int) -> tuple[np.ndarray, float]:
        """(xác suất chồng lời từng khung, giây mỗi khung)."""
        import torch

        x = np.asarray(samples, dtype=np.float32).reshape(-1)
        if sr != SR:
            import torchaudio

            x = torchaudio.functional.resample(torch.from_numpy(x), sr, SR).numpy()
        window = int(WINDOW_S * SR)
        starts = window_starts(len(x), window, int(STEP_S * SR))
        columns = self._overlap_columns()
        chunks: list[np.ndarray] = []
        for k in range(0, len(starts), BATCH):
            batch = np.zeros((len(starts[k:k + BATCH]), 1, window), dtype=np.float32)
            for j, s in enumerate(starts[k:k + BATCH]):
                part = x[s:s + window]
                batch[j, 0, :len(part)] = part
            with torch.inference_mode():
                logp = self._model(torch.from_numpy(batch).to(self.device)).float()
            chunks += list(logp.exp()[:, :, columns].sum(dim=-1).cpu().numpy())
        hop = WINDOW_S / len(chunks[0])
        frames = int(np.ceil(len(x) / SR / hop))
        return average_windows(chunks, [s / SR for s in starts], hop, frames), hop

    def detect(self, samples: np.ndarray, sr: int, **params: float) -> list[Span]:
        if len(samples) < int(0.5 * sr):
            return []
        prob, hop = self.probabilities(samples, sr)
        return regions(prob, hop, **params)


def detect_overlap(samples: np.ndarray, sr: int, cfg: Any) -> list[Span]:
    """Vùng chồng lời theo khối stages.asr.overlap {enabled, model, device, onset, offset, min_s,
    merge_gap_s}. Tắt, thiếu model hay lỗi thì []: các khâu sau xử lý như trước khi có ADR 1039."""
    if not isinstance(cfg, Mapping) or not cfg.get("enabled", False):
        return []
    model = Path(str(cfg.get("model") or ""))
    if not model.is_dir():
        log.info("chưa có model dò chồng lời (%s): bỏ qua", model)
        return []
    params = {k: float(cfg[k]) for k in ("onset", "offset", "min_s", "merge_gap_s")
              if isinstance(cfg.get(k), (int, float))}
    detector = OverlapDetector(model, str(cfg.get("device") or "auto"))
    try:
        detector.load()
        return detector.detect(samples, sr, **params)
    except Exception as e:   # venv không có pyannote, hết VRAM: không chặn khâu asr
        log.warning("không dò được vùng chồng lời (%s: %s), coi như không có", type(e).__name__, e)
        return []
    finally:
        detector.unload()


__all__ = ["OverlapDetector", "average_windows", "detect_overlap", "regions", "window_starts"]
