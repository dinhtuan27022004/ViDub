"""Độ mạnh của từng câu gốc so với giọng thường của chính nhân vật (docs/adr/1022).

Dùng cho hai việc của khâu tts:
- chọn mẫu giọng "mạnh" (refs/SPK_n.intense.cond.wav) cho câu diễn viên quát, kêu, gắng giọng: bước S2M
  của IndexTTS lấy chất giọng (mel, style, prompt) hoàn toàn từ mẫu giọng, nên mẫu trung tính kéo câu quát về
  giọng thường dù mẫu cảm xúc đã đúng;
- alpha theo câu: câu càng lệch khỏi mẫu giọng được ghép thì càng theo cảm xúc của câu gốc.

Mỗi câu đo ba đặc trưng trên stems/vocals.wav (khung 40 ms, bước 10 ms, chỉ khung có tiếng):
- ``loud``: độ to (dB) trung bình nửa số khung to nhất;
- ``pitch``: cao độ trung vị (semitone so với 55 Hz) của khung hữu thanh, tự tương quan trên 70–500 Hz;
- ``effort``: độ gắng giọng, năng lượng trên 1 kHz so với 80 Hz – 1 kHz (dB). Quát, kêu thì phổ sáng lên.

z của mỗi đặc trưng tính theo nhân vật: (giá trị − trung vị) / độ trải. Độ trải là MAD × 1,4826, có sàn,
khi nhân vật có từ ``ROBUST_LINES`` câu đo được; ít câu hơn thì dùng độ trải mặc định. z kẹp ±3 (cao độ ±2,
vì lỗi quãng tám). Độ mạnh của câu là trung bình có trọng số của các z (độ to 0,4, cao độ 0,3, gắng giọng 0,3;
thiếu cao độ thì chia lại trọng số). Nhân vật dưới 2 câu đo được thì không có độ mạnh. Chỉ numpy +
soundfile để venv core đọc được.
"""

from __future__ import annotations

import json
import logging
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import soundfile as sf

from dubcore.core import jobfile
from dubcore.core.audio_utils import to_mono

log = logging.getLogger(__name__)

INTENSITY_VERSION = 2
FRAME_S, HOP_S = 0.04, 0.01
TOP_DB, FLOOR_DB = 30.0, -55.0
F0_MIN, F0_MAX = 70.0, 500.0
VOICED_MIN = 0.6                  # đỉnh tự tương quan chuẩn hoá tối thiểu của khung hữu thanh
MIN_VOICED_FRAMES = 5
MAX_ANALYSIS_S = 15.0
MIN_LINE_S = 0.5
FEATURES = ("loud", "pitch", "effort")
WEIGHTS = {"loud": 0.4, "pitch": 0.3, "effort": 0.3}
DEFAULT_SCALE = {"loud": 4.0, "pitch": 2.5, "effort": 3.0}   # độ trải điển hình giữa các câu của một người
SCALE_FLOOR = {"loud": 1.5, "pitch": 1.0, "effort": 1.0}
ROBUST_LINES = 6
Z_CLIP = {"loud": 3.0, "pitch": 2.0, "effort": 3.0}   # cao độ kẹp chặt hơn: lỗi quãng tám (12 st) chỉ ra z 2


@dataclass(frozen=True)
class LineFeatures:
    loud: float
    pitch: float | None
    effort: float

    def get(self, name: str) -> float | None:
        return getattr(self, name)


def line_features(wav: np.ndarray, sr: int) -> LineFeatures | None:
    """Ba đặc trưng của một đoạn giọng; None khi quá ngắn hoặc gần như lặng."""
    x = to_mono(np.asarray(wav, dtype=np.float32))[: int(MAX_ANALYSIS_S * sr)]
    frame, hop = max(16, int(FRAME_S * sr)), max(1, int(HOP_S * sr))
    if len(x) < 3 * frame:
        return None
    frames = np.lib.stride_tricks.sliding_window_view(x, frame)[::hop]
    db = 10.0 * np.log10(np.mean(np.square(frames, dtype=np.float64), axis=1) + 1e-12)
    active = (db >= db.max() - TOP_DB) & (db > FLOOR_DB)
    if int(active.sum()) < MIN_VOICED_FRAMES:
        return None
    act_db = np.sort(db[active])
    loud = float(act_db[len(act_db) // 2:].mean())
    f = frames[active].astype(np.float64) * np.hanning(frame)
    nfft = 1 << int(math.ceil(math.log2(2 * frame)))
    spec = np.abs(np.fft.rfft(f, n=nfft, axis=1)) ** 2
    freqs = np.fft.rfftfreq(nfft, 1.0 / sr)
    # tự tương quan = irfft(phổ công suất); nfft >= 2 × khung nên không bị cuộn vòng
    ac = np.fft.irfft(spec, n=nfft, axis=1)
    lag_min, lag_max = int(sr / F0_MAX), min(frame - 1, int(sr / F0_MIN))
    voiced = np.zeros(len(spec), dtype=bool)
    pitch: float | None = None
    if lag_max > lag_min:
        seg = ac[:, lag_min:lag_max + 1]
        best = np.argmax(seg, axis=1)
        strength = seg[np.arange(len(seg)), best] / np.maximum(ac[:, 0], 1e-12)
        voiced = strength >= VOICED_MIN
        if int(voiced.sum()) >= MIN_VOICED_FRAMES:
            f0 = sr / (best[voiced] + lag_min)
            pitch = float(np.median(12.0 * np.log2(f0 / 55.0)))
    # độ gắng giọng chỉ trên khung hữu thanh: âm xát (s, sh, x) sáng phổ theo nội dung câu, không theo độ gắng
    use = spec[voiced] if int(voiced.sum()) >= MIN_VOICED_FRAMES else spec
    hi = float(use[:, freqs >= 1000.0].sum())
    lo = float(use[:, (freqs >= 80.0) & (freqs < 1000.0)].sum())
    effort = 10.0 * math.log10(max(hi, 1e-12) / max(lo, 1e-12))
    return LineFeatures(loud=loud, pitch=pitch, effort=effort)


def _usable(seg: Mapping[str, Any], overlap_ids: set[int]) -> bool:
    flags = seg.get("flags")
    return (bool(seg.get("speaker")) and not seg.get("keep_original") and int(seg["id"]) not in overlap_ids
            and not (isinstance(flags, Mapping) and flags.get("overlap"))
            and float(seg["end"]) - float(seg["start"]) >= MIN_LINE_S)


def measure_lines(job_dir: Path, segments: Sequence[Mapping[str, Any]],
                  overlap_ids: set[int]) -> dict[int, LineFeatures]:
    """Đặc trưng của các câu dùng được (có nhân vật, không chồng lời, không keep_original, từ 0,5 s), đọc từ
    stems/vocals.wav. Cache ở refs/emo/intensity.json theo mốc câu và cỡ, mtime của vocals."""
    job_dir = Path(job_dir)
    vocals = job_dir / jobfile.VOCALS
    if not vocals.is_file():
        return {}
    st = os.stat(vocals)
    stamp = [int(st.st_size), int(st.st_mtime_ns)]
    cache_path = job_dir / jobfile.REF_EMO_DIR / "intensity.json"
    cache: dict[str, Any] = {}
    try:
        old = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(old, dict) and old.get("v") == INTENSITY_VERSION and old.get("vocals") == stamp:
            cache = dict(old.get("lines") or {})
    except (OSError, json.JSONDecodeError):
        cache = {}
    info = sf.info(str(vocals))
    sr = int(info.samplerate)
    out: dict[int, LineFeatures] = {}
    lines: dict[str, Any] = {}
    dirty = False
    for s in segments:
        if not _usable(s, overlap_ids):
            continue
        idx, a, b = int(s["id"]), round(float(s["start"]), 3), round(float(s["end"]), 3)
        hit = cache.get(str(idx))
        if isinstance(hit, dict) and hit.get("start") == a and hit.get("end") == b:
            rec = hit
        else:
            i0, i1 = int(a * sr), min(int(info.frames), int(b * sr))
            feats = None
            if i1 > i0:
                wav, _ = sf.read(str(vocals), start=i0, stop=i1, dtype="float32", always_2d=False)
                feats = line_features(wav, sr)
            rec = {"start": a, "end": b, "feats": None if feats is None else
                   {"loud": round(feats.loud, 3), "effort": round(feats.effort, 3),
                    "pitch": None if feats.pitch is None else round(feats.pitch, 3)}}
            dirty = True
        lines[str(idx)] = rec
        fe = rec.get("feats")
        if isinstance(fe, dict):
            out[idx] = LineFeatures(loud=float(fe["loud"]), effort=float(fe["effort"]),
                                    pitch=None if fe.get("pitch") is None else float(fe["pitch"]))
    if dirty or set(lines) != set(cache):
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        jobfile.atomic_write_text(cache_path, json.dumps({"v": INTENSITY_VERSION, "vocals": stamp,
                                                          "lines": lines}, ensure_ascii=False) + "\n")
    return out


def intensity_z(features: Mapping[int, LineFeatures], speakers: Mapping[int, str]) -> dict[int, float]:
    """Độ mạnh (z có dấu) của từng câu so với các câu khác của cùng nhân vật."""
    groups: dict[str, list[int]] = {}
    for idx in features:
        label = speakers.get(idx)
        if label:
            groups.setdefault(label, []).append(idx)
    out: dict[int, float] = {}
    for ids in groups.values():
        if len(ids) < 2:
            continue
        zs: dict[str, dict[int, float]] = {}
        for name in FEATURES:
            vals = {i: v for i in ids if (v := features[i].get(name)) is not None}
            if len(vals) < 2:
                continue
            arr = np.array(list(vals.values()), dtype=np.float64)
            center = float(np.median(arr))
            if len(arr) >= ROBUST_LINES:
                scale = max(1.4826 * float(np.median(np.abs(arr - center))), SCALE_FLOOR[name])
            else:
                scale = DEFAULT_SCALE[name]
            lim = Z_CLIP[name]
            zs[name] = {i: float(np.clip((v - center) / scale, -lim, lim)) for i, v in vals.items()}
        for i in ids:
            parts = [(WEIGHTS[n], zs[n][i]) for n in FEATURES if n in zs and i in zs[n]]
            if parts:
                w = sum(p[0] for p in parts)
                out[i] = round(sum(p[0] * p[1] for p in parts) / w, 3)
    return out


def job_intensity(job_dir: Path, segments: Sequence[Mapping[str, Any]],
                  overlap_ids: set[int]) -> dict[int, float]:
    """Độ mạnh của mọi câu dùng được của job."""
    feats = measure_lines(job_dir, segments, overlap_ids)
    speakers = {int(s["id"]): str(s.get("speaker") or "") for s in segments}
    return intensity_z(feats, speakers)


def quieter_than_ref(features: Mapping[int, LineFeatures], segments: Sequence[Mapping[str, Any]],
                     speakers: Mapping[str, Any]) -> dict[int, float]:
    """Số dB mỗi câu nhỏ hơn mẫu giọng thường của nhân vật (dương là nhỏ hơn, docs/adr/1039). Mức của mẫu
    là trung bình độ to các câu chứa ref_spans, thiếu thì trung vị các câu của nhân vật."""
    by: dict[str, list[Mapping[str, Any]]] = {}
    for s in segments:
        if int(s["id"]) in features and s.get("speaker"):
            by.setdefault(str(s["speaker"]), []).append(s)
    out: dict[int, float] = {}
    for label, lines in by.items():
        sp = speakers.get(label)
        raw = (sp.get("ref_spans") if isinstance(sp, Mapping) else None) or []
        spans = [(float(r["start"]), float(r["end"])) for r in raw if isinstance(r, Mapping)
                 and isinstance(r.get("start"), (int, float)) and isinstance(r.get("end"), (int, float))]
        used = [features[int(s["id"])].loud for s in lines
                if any(min(b, float(s["end"])) - max(a, float(s["start"])) > 0.1 for a, b in spans)]
        if not used:
            used = [float(np.median([features[int(s["id"])].loud for s in lines]))]
        level = float(np.mean(used))
        for s in lines:
            out[int(s["id"])] = round(level - features[int(s["id"])].loud, 2)
    return out


__all__ = ["FEATURES", "LineFeatures", "intensity_z", "job_intensity", "line_features", "measure_lines",
           "quieter_than_ref"]
