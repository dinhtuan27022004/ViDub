"""Khớp màu tiếng và độ vang của giọng Việt theo giọng gốc của từng nhân vật (docs/adr/1018).

Giọng TTS khô, đọc trong "phòng thu" và chỉ có băng tần 24 kHz, nên đặt cạnh nhạc nền của cảnh dễ nghe "tách"
ra.
Hàm ở đây chỉ tính filter ffmpeg cho từng câu; adapter ffmpeg_mix chèn chúng vào chuỗi xử lý câu
(ClipPlan.filters).

    tone_filters(job, job_dir, plan, ids, settings) -> {id câu: (filter, ...)}

- EQ theo phổ trung bình dài hạn (LTAS): với mỗi nhân vật, phổ trung bình theo `bands` dải log từ 80 Hz tới
  11 kHz của giọng gốc (stems/vocals.wav trong cửa sổ nói của các câu đã lồng tiếng) trừ phổ của giọng TTS
  các câu đó. Bỏ phần chênh trung bình của dải giữa (300–3000 Hz: mức chung đã do dubcore.mix.level lo), làm
  mượt ba dải kề, kẹp trong ±max_gain_db, dải lệch dưới 0,5 dB bỏ qua. Mỗi dải là một filter `equalizer`
  (đỉnh, rộng 1 octave). Nhân vật có dưới min_speech_s giây lời gốc thì không chỉnh.
- Độ vang (reverb=true): đuôi tiếng của giọng gốc ngay sau chỗ câu dứt (0,05–0,25 s, chỉ câu có ít nhất 0,4 s
  lặng
  phía sau) so với mức lời nói, của nhân vật đó; đuôi càng dài thì lượng vang càng lớn, tối đa max_wet, dưới
  0,05 thì không thêm. Vang là `aecho` với ba tiếng dội ngắn 23/37/53 ms (cảm giác phòng nhỏ, không thành
  tiếng vọng).
- exciter=true (mặc định tắt): `aexciter` thêm hài âm cao cho giọng 24 kHz thiếu dải trên 12 kHz.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import soundfile as sf

from dubcore.audio.levels import block_power, read_span
from dubcore.core import jobfile
from dubcore.core.timing import segment_speech_window

log = logging.getLogger(__name__)

LO_HZ, HI_HZ = 80.0, 11_000.0
MID_LO, MID_HI = 300.0, 3_000.0
MIN_BAND_DB = 0.5
FRAME = 2048
GATE_DB = -45.0                # khung STFT nhỏ hơn mức này (dBFS) không tính vào phổ
MAX_SPEAKER_S = 90.0           # đọc tối đa chừng này giây lời gốc mỗi nhân vật
TAIL_A, TAIL_B = 0.05, 0.25    # đuôi tiếng sau chỗ câu dứt
TAIL_QUIET_S = 0.4             # chỉ đo đuôi khi sau câu lặng ít nhất chừng này
DRY_TAIL_DB, WET_TAIL_DB = -35.0, -12.0   # đuôi -35 dB so với lời: khô; -12 dB: phòng vang rõ
ECHO_DELAYS = (23, 37, 53)


@dataclass(frozen=True)
class ToneSettings:
    """stages.mix.tone của cấu hình."""

    enabled: bool = True
    bands: int = 10
    max_gain_db: float = 6.0
    min_speech_s: float = 4.0
    reverb: bool = True
    max_wet: float = 0.25
    exciter: bool = False

    @classmethod
    def from_cfg(cls, value: Any) -> "ToneSettings":
        if value is False or value is None:
            return cls(enabled=False)
        if not isinstance(value, Mapping):
            return cls()
        return cls(enabled=bool(value.get("enabled", True)), bands=max(3, int(value.get("bands", 10))),
                   max_gain_db=max(0.0, float(value.get("max_gain_db", 6.0))),
                   min_speech_s=max(0.0, float(value.get("min_speech_s", 4.0))),
                   reverb=bool(value.get("reverb", True)),
                   max_wet=min(0.6, max(0.0, float(value.get("max_wet", 0.25)))),
                   exciter=bool(value.get("exciter", False)))


def band_edges(n: int, lo: float = LO_HZ, hi: float = HI_HZ) -> np.ndarray:
    return np.geomspace(lo, hi, n + 1)


def band_centers(edges: np.ndarray) -> np.ndarray:
    return np.sqrt(edges[:-1] * edges[1:])


def ltas(chunks: Sequence[tuple[np.ndarray, int]], edges: np.ndarray) -> tuple[np.ndarray | None, float]:
    """Phổ trung bình (dB) theo dải của các đoạn (chỉ khung qua cổng), và số giây đã dùng."""
    acc = np.zeros(len(edges) - 1, dtype=np.float64)
    frames = 0
    seconds = 0.0
    win = np.hanning(FRAME)
    for x, sr in chunks:
        if x.size < FRAME:
            continue
        n = x.size // FRAME
        fr = x[: n * FRAME].astype(np.float64).reshape(n, FRAME)
        power = np.mean(np.square(fr), axis=1)
        keep = power > 10 ** (GATE_DB / 10.0)
        if not np.any(keep):
            continue
        spec = np.abs(np.fft.rfft(fr[keep] * win, axis=1)) ** 2
        freqs = np.fft.rfftfreq(FRAME, 1.0 / sr)
        for b in range(len(edges) - 1):
            sel = (freqs >= edges[b]) & (freqs < edges[b + 1])
            if np.any(sel):
                acc[b] += float(np.sum(np.mean(spec[:, sel], axis=1)))
        frames += int(np.count_nonzero(keep))
        seconds += float(np.count_nonzero(keep)) * FRAME / sr
    if frames == 0:
        return None, 0.0
    return 10.0 * np.log10(acc / frames + 1e-18), seconds


def eq_gains(orig: np.ndarray, tts: np.ndarray, centers: np.ndarray, max_gain_db: float) -> np.ndarray:
    """Số dB từng dải để phổ TTS giống phổ gốc: bỏ chênh trung bình dải giữa, làm mượt 3 dải, kẹp."""
    diff = orig - tts
    mid = (centers >= MID_LO) & (centers <= MID_HI)
    diff = diff - (float(np.mean(diff[mid])) if np.any(mid) else float(np.mean(diff)))
    padded = np.concatenate(([diff[0]], diff, [diff[-1]]))
    smooth = (padded[:-2] + padded[1:-1] + padded[2:]) / 3.0
    return np.clip(smooth, -max_gain_db, max_gain_db)


def eq_filters(gains: np.ndarray, centers: np.ndarray) -> tuple[str, ...]:
    out = []
    for f, g in zip(centers, gains):
        if abs(float(g)) >= MIN_BAND_DB:
            out.append(f"equalizer=f={float(f):.0f}:t=o:w=1:g={float(g):.1f}")
    return tuple(out)


def tail_db(vocals: Path, segs: Sequence[Mapping[str, Any]], all_windows: Sequence[tuple[float, float]]) -> \
        float | None:
    """Trung vị (dB) mức đuôi tiếng 0,05–0,25 s sau chỗ câu dứt so với mức lời của câu, chỉ ở câu có ít nhất
    0,4 s lặng phía sau (không câu nào bắt đầu trong khoảng đó)."""
    vals: list[float] = []
    for seg in segs:
        onset, offset = segment_speech_window(seg)
        if any(offset < ws < offset + TAIL_QUIET_S for ws, _we in all_windows):
            continue
        x, sr = read_span(vocals, onset, offset + TAIL_B)
        if x.size == 0:
            continue
        cut = int(round((offset - onset) * sr))
        speech = block_power(x[:cut], sr)
        speech = speech[speech > 10 ** (GATE_DB / 10.0)]
        tail = x[int(round((offset - onset + TAIL_A) * sr)):]
        if speech.size == 0 or tail.size == 0:
            continue
        tp = float(np.mean(np.square(tail.astype(np.float64))))
        sp = float(np.mean(speech))
        if tp <= 0 or sp <= 0:
            continue
        vals.append(10.0 * math.log10(tp / sp))
    if len(vals) < 2:
        return None
    return float(np.median(vals))


def wet_amount(tail: float | None, max_wet: float) -> float:
    if tail is None:
        return 0.0
    frac = (tail - DRY_TAIL_DB) / (WET_TAIL_DB - DRY_TAIL_DB)
    wet = max(0.0, min(1.0, frac)) * max_wet
    return round(wet, 3) if wet >= 0.05 else 0.0


def reverb_filter(wet: float) -> str | None:
    if wet <= 0:
        return None
    decays = "|".join(f"{wet * k:.3f}" for k in (1.0, 0.8, 0.6))
    delays = "|".join(str(d) for d in ECHO_DELAYS)
    return f"aecho=in_gain=1:out_gain={1.0 / (1.0 + wet):.3f}:delays={delays}:decays={decays}"


def chain_level_delta(paths: Sequence[Path], filters: Sequence[str], work: Path) -> float:
    """Độ đổi mức có cổng (dB) khi cho tối đa 3 file tts qua chuỗi filter (EQ, vang): khâu mix trừ số này khỏi
    số dB khớp mức (dubcore.mix.level) để mức sau cùng vẫn bằng mức giọng gốc."""
    from dubcore.audio.levels import gated_db
    from dubcore.core.ffmpeg import run_ffmpeg

    if not filters:
        return 0.0
    work.mkdir(parents=True, exist_ok=True)
    diffs: list[float] = []
    for k, path in enumerate(paths[:3]):
        out = work / f"tone_probe_{k}.wav"
        try:
            run_ffmpeg(["-i", str(path), "-af", ",".join(filters), "-c:a", "pcm_f32le", str(out)])
            before, sr0 = sf.read(str(path), dtype="float32", always_2d=True)
            after, sr1 = sf.read(str(out), dtype="float32", always_2d=True)
        finally:
            out.unlink(missing_ok=True)
        a, b = gated_db(before.mean(axis=1), int(sr0)), gated_db(after.mean(axis=1), int(sr1))
        if a is not None and b is not None:
            diffs.append(b - a)
    return round(float(np.mean(diffs)), 2) if diffs else 0.0


def tone_filters(job: Mapping[str, Any], job_dir: Path, plan: Sequence[Any], ids: Sequence[int],
                 settings: ToneSettings,
                 deltas: dict[int, float] | None = None) -> dict[int, tuple[str, ...]]:
    """Filter ffmpeg của từng câu có giọng Việt (xem đầu module); thiếu stem giọng gốc thì {}. deltas (nếu
    đưa) nhận độ đổi mức của chuỗi filter theo câu (chain_level_delta)."""
    if not settings.enabled:
        return {}
    vocals = jobfile.abs_path(job_dir, str(job.get("vocals") or jobfile.VOCALS))
    if not vocals.is_file():
        return {}
    by_id = {int(s["id"]): s for s in job.get("segments") or [] if isinstance(s, Mapping)}
    all_windows = [segment_speech_window(s) for s in by_id.values()]
    wav_of: dict[int, Path] = {}
    for p, sid in zip(plan, ids):
        if sid not in wav_of and not getattr(p, "silent", False):
            wav_of[sid] = Path(p.wav_path)
    by_speaker: dict[str, list[int]] = {}
    for sid in wav_of:
        spk = str((by_id.get(sid) or {}).get("speaker") or "")
        by_speaker.setdefault(spk, []).append(sid)
    edges = band_edges(settings.bands)
    centers = band_centers(edges)
    out: dict[int, tuple[str, ...]] = {}
    for spk, sids in by_speaker.items():
        orig_chunks: list[tuple[np.ndarray, int]] = []
        tts_chunks: list[tuple[np.ndarray, int]] = []
        total = 0.0
        for sid in sids:
            if total >= MAX_SPEAKER_S:
                break
            seg = by_id[sid]
            onset, offset = segment_speech_window(seg)
            x, sr = read_span(vocals, onset, offset)
            orig_chunks.append((x, sr))
            data, tsr = sf.read(str(wav_of[sid]), dtype="float32", always_2d=True)
            tts_chunks.append((data.mean(axis=1), int(tsr)))
            total += offset - onset
        o_spec, o_s = ltas(orig_chunks, edges)
        t_spec, _t_s = ltas(tts_chunks, edges)
        filters: list[str] = []
        if o_spec is not None and t_spec is not None and o_s >= settings.min_speech_s:
            filters += list(eq_filters(eq_gains(o_spec, t_spec, centers, settings.max_gain_db), centers))
        wet = 0.0
        if settings.reverb:
            wet = wet_amount(tail_db(vocals, [by_id[s] for s in sids], all_windows), settings.max_wet)
            rev = reverb_filter(wet)
            if rev:
                filters.append(rev)
        if settings.exciter:
            filters.append("aexciter=amount=1.5:drive=4:blend=0:freq=7500:ceil=16000")
        if filters:
            delta = chain_level_delta([wav_of[s] for s in sids], filters,
                                      job_dir / jobfile.MIX_DIR) if deltas is not None else 0.0
            log.info("màu tiếng %s: %d dải EQ, vang %.2f, mức đổi %+.1f dB", spk or "?",
                     sum(1 for f in filters if f.startswith("equalizer")), wet, delta)
            for sid in sids:
                out[sid] = tuple(filters)
                if deltas is not None:
                    deltas[sid] = delta
    return out


__all__ = ["ToneSettings", "band_centers", "band_edges", "chain_level_delta", "eq_filters", "eq_gains",
           "ltas", "reverb_filter", "tail_db", "tone_filters", "wet_amount"]
