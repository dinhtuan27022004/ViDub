"""Mẫu cảm xúc theo câu cho khâu tts (docs/adr/1020, 1022).

IndexTTS2 tách âm sắc (spk_audio_prompt) khỏi cảm xúc (emo_audio_prompt). Không có mẫu cảm xúc riêng thì cảm
xúc lấy luôn từ mẫu giọng nhân vật (refs/SPK_n.cond.wav: ghép nhiều câu, chuẩn hoá độ to), nên mọi câu của một
nhân vật cùng một sắc thái trung bình, không theo diễn viên. Ở đây mỗi câu lấy đoạn vocals gốc của chính câu
làm mẫu cảm xúc: refs/emo/{idx}.wav (mono 24 kHz, cắt [start, min(end, start + max_sec)) từ stems/vocals.wav).
Mẫu giọng vẫn là mẫu nhân vật nên âm sắc giữ ổn định; alpha (0–1) là mức theo cảm xúc của câu gốc
(vector cảm xúc = mẫu giọng + alpha × (câu gốc − mẫu giọng)).

Câu ngắn hơn min_sec được nới cửa sổ cắt quanh câu tới ``short_window_s`` (mặc định 0,8 s), không lấn quá
``EDGE_GUARD_S`` trước câu bên cạnh (docs/adr/1022): tiếng kêu "大人!", "开门!" thường bị ASR bó còn 0,1–0,3 s
nhưng lại giàu cảm xúc nhất. Nới vẫn chưa đủ min_sec ("too_short"), chồng lời người khác ("overlap"), ồn dưới
min_snr_db ("noisy") hay thiếu vocals ("vocals_missing") thì không có mẫu cảm xúc: model lấy cảm xúc từ mẫu
giọng như trước. Ngưỡng thấp hơn line_ref vì chỉ cần sắc thái, không cần đủ lời để nhân bản giọng.

Hai bổ sung của docs/adr/1022, dựa trên độ mạnh của câu (dubcore.tts.intensity):
- ``intense_ref``: mẫu giọng "mạnh" của nhân vật (refs/SPK_n.intense.cond.wav) ghép từ các câu mạnh nhất của
  chính nhân vật đó; câu có độ mạnh từ ``intense_z`` dùng mẫu này thay mẫu thường, vì bước S2M lấy chất giọng
  từ mẫu giọng. Mẫu thường thành mẫu dự phòng (sinh lại khi đọc sai, chạm trần).
- ``soft_ref`` (docs/adr/1039): mẫu giọng "nhỏ" (refs/SPK_n.soft.cond.wav) cho câu nhỏ hơn mẫu thường từ
  ``soft_db``
  dB. Mẫu thì thầm dễ làm IndexTTS sinh hơi thở và không tự dừng (docs/adr/0996), nên ghép câu to nhất
  trong các câu nhỏ, và khâu nghe lại sinh lại bằng mẫu thường khi đọc sai.
- ``adaptive``: alpha theo câu, từ ``alpha_min`` (câu giống mẫu giọng được ghép) tới ``alpha_max`` (câu lệch
  từ ``full_z`` trở lên), làm tròn bước ``ALPHA_STEP`` để hash ít đổi khi độ mạnh xê dịch chút ít.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import soundfile as sf

from dubcore.core import jobfile
from dubcore.core.audio_utils import cut_wav, read_wav, to_mono, write_wav
from dubcore.core.interfaces import AdapterError, VoiceRef
from dubcore.tts.ref_condition import RefConditioning, compress_silences, normalize_loudness, speech_activity
from dubcore.tts.refs import LINE_REF_SR, file_digest, snr_db_of

log = logging.getLogger(__name__)

DEFAULT_ALPHA = 0.7
MIN_SEC, MAX_SEC, MIN_SNR_DB = 0.5, 15.0, 10.0
CONTEXT_S = 0.5                  # đo SNR trên câu nới thêm 0,5 giây mỗi bên
EDGE_GUARD_S = 0.05              # cửa sổ nới của câu ngắn dừng trước câu bên cạnh 0,05 s
ALPHA_STEP = 0.05
INTENSE_VERSION = 1


@dataclass(frozen=True)
class EmotionPolicy:
    """stages.tts.emotion của configs/pipeline.yaml."""

    enabled: bool = False
    alpha: float = DEFAULT_ALPHA
    min_sec: float = MIN_SEC
    max_sec: float = MAX_SEC
    min_snr_db: float = MIN_SNR_DB
    short_window_s: float = 0.8          # câu ngắn hơn min_sec: nới cửa sổ cắt tới chừng này (docs/adr/1022)
    # alpha theo câu (docs/adr/1022)
    adaptive: bool = False
    alpha_min: float = 0.6
    alpha_max: float = 0.9
    full_z: float = 1.5
    # mẫu giọng mạnh theo nhân vật (docs/adr/1022)
    intense_ref: bool = False
    intense_z: float = 0.6
    intense_min_line_s: float = 1.0
    intense_min_speech_s: float = 3.0
    intense_target_speech_s: float = 6.5
    intense_max_total_s: float = 10.0
    intense_min_confidence: float = 0.7
    # mẫu giọng nhỏ theo nhân vật (docs/adr/1039): câu nhỏ hơn mẫu thường từ soft_db
    soft_ref: bool = False
    soft_db: float = 9.0
    soft_min_speech_s: float = 2.5

    @classmethod
    def from_cfg(cls, stage_cfg: Mapping[str, Any]) -> EmotionPolicy:
        raw = dict(stage_cfg.get("emotion") or {})
        kinds = {f.name: f.type for f in fields(cls)}
        unknown = sorted(set(raw) - set(kinds))
        if unknown:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"tts.emotion: khoá lạ {unknown}")
        vals: dict[str, Any] = {}
        try:
            for k, v in raw.items():
                if kinds[k] in ("bool", bool):
                    if not isinstance(v, bool):
                        raise ValueError(f"{k} phải là true/false")
                    vals[k] = v
                else:
                    if isinstance(v, bool):
                        raise ValueError(f"{k} phải là số")
                    vals[k] = float(v)
            pol = cls(**vals)
        except (TypeError, ValueError) as e:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"tts.emotion: {e}") from e
        ok = (0.0 <= pol.alpha <= 1.0 and pol.min_sec > 0 and pol.max_sec > pol.min_sec
              and 0.0 <= pol.short_window_s <= pol.max_sec
              and 0.0 <= pol.alpha_min <= pol.alpha_max <= 1.0 and pol.full_z > 0
              and pol.intense_z > 0 and pol.intense_min_line_s > 0
              and 0 < pol.intense_min_speech_s <= pol.intense_target_speech_s
              and pol.intense_target_speech_s < pol.intense_max_total_s <= 30.0
              and 0.0 <= pol.intense_min_confidence <= 1.0
              and pol.soft_db > 0 and 0 < pol.soft_min_speech_s <= pol.intense_target_speech_s)
        if not ok:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"tts.emotion không hợp lệ: {pol}")
        return pol

    def line_alpha(self, z_line: float | None, z_ref: float = 0.0) -> float:
        """Alpha của câu: cố định khi tắt adaptive hoặc chưa biết độ mạnh; không thì theo độ lệch giữa câu và
        mẫu giọng được ghép, làm tròn bước 0,05."""
        if not self.adaptive or z_line is None:
            return round(self.alpha, 3)
        frac = min(1.0, abs(z_line - z_ref) / self.full_z)
        a = self.alpha_min + (self.alpha_max - self.alpha_min) * frac
        return round(round(a / ALPHA_STEP) * ALPHA_STEP, 3)


@dataclass(frozen=True)
class EmotionRef:
    """Mẫu cảm xúc của một câu; path None khi câu không có mẫu (reason là lý do)."""

    path: Path | None
    alpha: float
    rel: str = ""
    digest: str = ""
    reason: str | None = None
    intensity: float | None = None      # độ mạnh của câu (docs/adr/1022)
    intense_ref: bool = False           # câu dùng mẫu giọng mạnh của nhân vật
    soft_ref: bool = False              # câu dùng mẫu giọng nhỏ của nhân vật (docs/adr/1039)
    extended: bool = False              # câu ngắn: cửa sổ cắt đã nới quanh câu

    def info(self) -> dict[str, Any]:
        """seg.tts.emotion."""
        out: dict[str, Any] = {"fallback": self.reason} if self.path is None \
            else {"audio": self.rel, "alpha": self.alpha}
        if self.intensity is not None:
            out["intensity"] = round(self.intensity, 2)
        if self.intense_ref:
            out["intense_ref"] = True
        if self.soft_ref:
            out["soft_ref"] = True
        if self.extended and self.path is not None:
            out["extended"] = True
        return out

    def hash_part(self) -> dict[str, Any] | None:
        """Phần của tts.hash: chỉ khi có mẫu, để câu không có mẫu giữ hash cũ (không sinh lại vô ích). Mẫu
        giọng mạnh đã vào hash qua đường dẫn và băm của mẫu giọng."""
        if self.path is None:
            return None
        return {"digest": self.digest, "alpha": round(self.alpha, 3)}


def short_window(start: float, end: float, bounds: tuple[float, float] | None,
                 policy: EmotionPolicy) -> tuple[float, float]:
    """Cửa sổ cắt của câu ngắn: nới đều hai bên tới max(min_sec, short_window_s), bên nào chạm câu bên cạnh
    (bounds = (hết câu trước, đầu câu sau), trừ EDGE_GUARD_S) thì bù sang bên kia. Không có bounds thì không
    nới."""
    if bounds is None:
        return start, end
    lo, hi = bounds[0] + EDGE_GUARD_S, bounds[1] - EDGE_GUARD_S
    target = max(policy.min_sec, policy.short_window_s)
    need = target - (end - start)
    a = min(start, max(lo, start - need / 2))
    b = max(end, min(hi, end + need / 2))
    rest = target - (b - a)
    if rest > 0:
        a = min(start, max(lo, a - rest))
        b = max(end, min(hi, b + (target - (b - a))))
    return a, b


def emotion_ref(job_dir: Path, seg: Mapping[str, Any], policy: EmotionPolicy, *,
                overlap: bool = False, alpha: float | None = None,
                bounds: tuple[float, float] | None = None) -> EmotionRef:
    """Cắt (hoặc dùng lại) refs/emo/{idx}.wav cho câu. refs/emo/{idx}.json ghi mốc đã cắt và SNR đo được.
    bounds: (hết câu trước, đầu câu sau) để nới cửa sổ của câu ngắn."""
    job_dir = Path(job_dir)
    alpha = float(policy.alpha if alpha is None else alpha)
    start, end = float(seg["start"]), float(seg["end"])
    if overlap or bool((seg.get("flags") or {}).get("overlap")):
        return EmotionRef(None, alpha, reason="overlap")
    cut_start, cut_end = start, min(end, start + policy.max_sec)
    extended = False
    if end - start < policy.min_sec:
        cut_start, cut_end = short_window(start, end, bounds, policy)
        if cut_end - cut_start < policy.min_sec - 1e-6:
            return EmotionRef(None, alpha, reason="too_short")
        extended = True
    idx = int(seg["id"])
    rel = jobfile.emo_ref_rel(idx)
    out = job_dir / rel
    meta_path = out.with_suffix(".json")
    want = {"start": round(start, 3), "end": round(end, 3), "cut_end": round(cut_end, 3), "sr": LINE_REF_SR}
    if extended:
        want["cut_start"] = round(cut_start, 3)
    meta: dict[str, Any] | None = None
    if out.is_file() and meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            meta = None
        if not isinstance(meta, dict) or any(meta.get(k) != v for k, v in want.items()) \
                or not isinstance(meta.get("snr_db"), (int, float)):
            meta = None
    if meta is None:
        vocals = job_dir / jobfile.VOCALS
        if not vocals.is_file():
            return EmotionRef(None, alpha, reason="vocals_missing")
        cut_wav(vocals, out, cut_start, cut_end, sr=LINE_REF_SR, mono=True)
        meta = {**want, "snr_db": round(_context_snr_db(vocals, cut_start, cut_end), 2)}
        jobfile.atomic_write_text(meta_path, json.dumps(meta, ensure_ascii=False) + "\n")
    if float(meta["snr_db"]) < policy.min_snr_db:
        return EmotionRef(None, alpha, reason="noisy")
    return EmotionRef(out, alpha, rel=rel, digest=file_digest(out), extended=extended)


def _context_snr_db(vocals: Path, start: float, end: float) -> float:
    """SNR của câu đo trên cửa sổ nới CONTEXT_S mỗi bên: tiếng hét hay câu kêu liền hơi không có khoảng lặng
    bên trong, đo riêng đoạn câu thì nền ồn (10 % khung nhỏ nhất) là chính tiếng nói và câu bị loại oan."""
    info = sf.info(str(vocals))
    sr = int(info.samplerate)
    a = max(0, int((start - CONTEXT_S) * sr))
    b = min(int(info.frames), int((end + CONTEXT_S) * sr))
    if b <= a:
        return 0.0
    wav, _ = sf.read(str(vocals), start=a, stop=b, dtype="float32", always_2d=False)
    return snr_db_of(to_mono(wav), sr)


# ---- mẫu giọng mạnh của nhân vật (docs/adr/1022) ----

@dataclass(frozen=True)
class IntenseRef:
    """refs/SPK_n.intense.cond.wav (hay .soft.cond.wav khi soft): câu mạnh nhất (nói nhỏ) của nhân vật,
    đã rút lặng và chuẩn hoá như mẫu thường."""

    ref: VoiceRef
    path: Path
    rel: str
    digest: str
    center: float                # độ mạnh trung bình (theo số giây lời) của các câu đã ghép
    lines: tuple[int, ...]
    speech_s: float
    soft: bool = False

    def meta(self) -> dict[str, Any]:
        """Thay khối cond của seg.tts.meta khi câu dùng mẫu này."""
        return {"ref_file": self.rel, "ref_speech_s": round(self.speech_s, 2),
                "ref_augmented": len(self.lines), "ref_source_kept": False,
                ("ref_soft" if self.soft else "ref_intense"): True}


def intense_ref_path(job_dir: Path, label: str) -> Path:
    return Path(job_dir) / jobfile.REFS_DIR / f"{label}.intense.cond.wav"


def _confidence_ok(seg: Mapping[str, Any], minimum: float) -> bool:
    c = seg.get("speaker_confidence")
    return not isinstance(c, (int, float)) or isinstance(c, bool) or float(c) >= minimum


def intense_candidates(segments: Sequence[Mapping[str, Any]], label: str, z: Mapping[int, float],
                       pol: EmotionPolicy, overlap_ids: set[int]) -> list[Mapping[str, Any]]:
    """Câu của nhân vật đủ mạnh để ghép mẫu giọng mạnh, mạnh nhất trước. Câu do người dùng gán lại người nói
    (speaker_source user) luôn được tin; câu máy gán cần speaker_confidence từ intense_min_confidence."""
    out = []
    for s in segments:
        idx = int(s["id"])
        flags = s.get("flags")
        if (str(s.get("speaker") or "") != label or idx not in z or z[idx] < pol.intense_z
                or s.get("keep_original") or idx in overlap_ids
                or (isinstance(flags, Mapping) and flags.get("overlap"))
                or float(s["end"]) - float(s["start"]) < pol.intense_min_line_s):
            continue
        if s.get("speaker_source") != "user" and not _confidence_ok(s, pol.intense_min_confidence):
            continue
        out.append(s)
    return sorted(out, key=lambda s: (-z[int(s["id"])], float(s["start"])))


def soft_ref_path(job_dir: Path, label: str) -> Path:
    return Path(job_dir) / jobfile.REFS_DIR / f"{label}.soft.cond.wav"


def soft_candidates(segments: Sequence[Mapping[str, Any]], label: str, below: Mapping[int, float],
                    pol: EmotionPolicy, overlap_ids: set[int]) -> list[Mapping[str, Any]]:
    """Câu nói nhỏ của nhân vật để ghép mẫu giọng nhỏ: thấp hơn mẫu thường từ soft_db dB (below, dương là
    nhỏ hơn).
    Câu to nhất trong số đó trước, vì câu càng gần thì thầm thì model càng dễ sinh hơi thở (docs/adr/0996)."""
    out = []
    for s in segments:
        idx = int(s["id"])
        flags = s.get("flags")
        if (str(s.get("speaker") or "") != label or below.get(idx, 0.0) < pol.soft_db
                or s.get("keep_original") or idx in overlap_ids
                or (isinstance(flags, Mapping) and flags.get("overlap"))
                or float(s["end"]) - float(s["start"]) < pol.intense_min_line_s):
            continue
        if s.get("speaker_source") != "user" and not _confidence_ok(s, pol.intense_min_confidence):
            continue
        out.append(s)
    return sorted(out, key=lambda s: (below[int(s["id"])], float(s["start"])))


def build_soft_ref(job_dir: Path, label: str, segments: Sequence[Mapping[str, Any]],
                   below: Mapping[int, float], pol: EmotionPolicy, cond: RefConditioning,
                   overlap_ids: set[int], *, ref_lang: str = "zh") -> IntenseRef | None:
    """Mẫu giọng nhỏ của nhân vật (docs/adr/1039): cùng cách ghép với mẫu mạnh, từ các câu nói nhỏ. Cảnh
    nói nhỏ
    rồi hét lên: mẫu thường lấy từ lời hét (nhiều và rõ nhất) nên câu nói nhỏ bị đọc bằng giọng gắng."""
    cands = soft_candidates(segments, label, below, pol, overlap_ids)
    return _build_ref(job_dir, label, cands, {i: -v for i, v in below.items()}, pol, cond,
                      pol.soft_min_speech_s, soft_ref_path(Path(job_dir), label), ref_lang, soft=True)


def build_intense_ref(job_dir: Path, label: str, segments: Sequence[Mapping[str, Any]],
                      z: Mapping[int, float], pol: EmotionPolicy, cond: RefConditioning,
                      overlap_ids: set[int], *, ref_lang: str = "zh") -> IntenseRef | None:
    """Dựng (hoặc dùng lại) mẫu giọng mạnh của nhân vật; None khi chưa đủ intense_min_speech_s giây lời mạnh
    sạch. Câu ghép được rút lặng, chuẩn hoá từng câu rồi cả file như mẫu thường
    (dubcore.tts.ref_condition)."""
    cands = intense_candidates(segments, label, z, pol, overlap_ids)
    return _build_ref(job_dir, label, cands, z, pol, cond, pol.intense_min_speech_s,
                      intense_ref_path(Path(job_dir), label), ref_lang)


def _build_ref(job_dir: Path, label: str, cands: Sequence[Mapping[str, Any]], z: Mapping[int, float],
               pol: EmotionPolicy, cond: RefConditioning, min_speech_s: float, out_path: Path, ref_lang: str,
               soft: bool = False) -> IntenseRef | None:
    """Ghép các câu cands theo thứ tự thành một mẫu giọng ở out_path, cache theo nội dung; None khi chưa đủ
    min_speech_s giây lời sạch."""
    job_dir = Path(job_dir)
    vocals = job_dir / jobfile.VOCALS
    if not cands or not vocals.is_file():
        return None
    kind = "nhỏ" if soft else "mạnh"
    meta_path = out_path.with_suffix(".json")
    st = os.stat(vocals)
    key_src = {
        "v": INTENSE_VERSION, "vocals": [int(st.st_size), int(st.st_mtime_ns)],
        "cands": [[int(s["id"]), round(float(s["start"]), 3), round(float(s["end"]), 3),
                   round(float(z[int(s["id"])]), 2)] for s in cands],
        "pol": [min_speech_s, pol.intense_target_speech_s, pol.intense_max_total_s,
                pol.min_snr_db],
        "cond": [cond.sr, cond.top_db, cond.floor_db, cond.max_gap_s, cond.keep_gap_s, cond.edge_s,
                 cond.target_dbfs, cond.peak_dbfs, cond.max_gain_db, cond.join_gap_s],
    }
    key = hashlib.sha1(json.dumps(key_src, sort_keys=True).encode()).hexdigest()[:16]
    rel = jobfile.rel_path(job_dir, out_path)
    try:
        old = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        old = None
    if isinstance(old, dict) and old.get("key") == key:
        if old.get("lines") and out_path.is_file():
            return IntenseRef(ref=VoiceRef(out_path, text="", lang=ref_lang, duration=float(old["duration"])),
                              path=out_path, rel=rel, digest=file_digest(out_path),
                              center=float(old["center"]), lines=tuple(int(i) for i in old["lines"]),
                              speech_s=float(old["speech_s"]), soft=soft)
        if not old.get("lines"):
            return None                      # đã thử với đúng các câu này: không đủ lời mạnh sạch
    sr = int(cond.sr)
    pieces: list[np.ndarray] = []
    used: list[tuple[int, float]] = []
    speech = total = 0.0
    with tempfile.TemporaryDirectory(prefix="intense-") as d:
        for k, s in enumerate(cands):
            if speech >= pol.intense_target_speech_s:
                break
            a, b = float(s["start"]), float(s["end"])
            if _context_snr_db(vocals, a, b) < pol.min_snr_db:
                continue
            tmp = Path(d) / f"{k}.wav"
            cut_wav(vocals, tmp, a, b, sr=sr, mono=True)
            piece = compress_silences(read_wav(tmp, mono=True)[0], sr, cond)
            if piece is None:
                continue
            add = len(piece) / sr + (cond.join_gap_s if pieces else 0.0)
            if total + add > pol.intense_max_total_s:
                continue
            piece_speech = speech_activity(piece, sr, cond.top_db, cond.floor_db)[1]
            pieces.append(normalize_loudness(piece, cond)[0])
            used.append((int(s["id"]), piece_speech))
            total += add
            speech += piece_speech
    record: dict[str, Any] = {"key": key, "label": label}
    if speech < min_speech_s or not pieces:
        record.update(lines=[], speech_s=round(speech, 3))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        jobfile.atomic_write_text(meta_path, json.dumps(record, ensure_ascii=False) + "\n")
        out_path.unlink(missing_ok=True)
        log.info("mẫu giọng %s %s: chỉ %.1f s lời sạch (< %.1f s), dùng mẫu thường", kind, label, speech,
                 min_speech_s)
        return None
    gap = np.zeros(int(cond.join_gap_s * sr), dtype=np.float32)
    joined: list[np.ndarray] = []
    for i, p in enumerate(pieces):
        if i:
            joined.append(gap)
        joined.append(p)
    wav, _ = normalize_loudness(np.concatenate(joined), cond)
    write_wav(out_path, wav, sr)
    center = sum(z[i] * sp for i, sp in used) / max(sum(sp for _, sp in used), 1e-9)
    record.update(lines=[i for i, _ in used], center=round(center, 3), speech_s=round(speech, 3),
                  duration=round(len(wav) / sr, 3))
    jobfile.atomic_write_text(meta_path, json.dumps(record, ensure_ascii=False) + "\n")
    log.info("mẫu giọng %s %s: %d câu, %.1f s lời, độ mạnh trung bình %.2f -> %s", kind, label,
    len(used), speech,
             center, out_path.name)
    return IntenseRef(ref=VoiceRef(out_path, text="", lang=ref_lang, duration=len(wav) / sr), path=out_path,
                      rel=rel, digest=file_digest(out_path), center=center, lines=tuple(i for i, _ in used),
                      speech_s=speech, soft=soft)




def neighbor_bounds(segments: Sequence[Mapping[str, Any]]) -> dict[int, tuple[float, float]]:
    """(hết câu trước, đầu câu sau) của mỗi câu, xét mọi câu kể cả keep_original; câu đầu tính từ 0, câu cuối
    tới vô cùng. Câu chồng nhau thì biên nằm trong câu nên cửa sổ không nới về phía đó."""
    order = sorted(segments, key=lambda s: (float(s["start"]), int(s["id"])))
    out: dict[int, tuple[float, float]] = {}
    prev_end = 0.0
    for k, s in enumerate(order):
        nxt = float(order[k + 1]["start"]) if k + 1 < len(order) else float("inf")
        out[int(s["id"])] = (prev_end, nxt)
        prev_end = max(prev_end, float(s["end"]))
    return out

__all__ = ["ALPHA_STEP", "DEFAULT_ALPHA", "EmotionPolicy", "EmotionRef", "IntenseRef", "build_intense_ref",
           "build_soft_ref", "soft_candidates", "soft_ref_path",
           "emotion_ref", "intense_candidates", "intense_ref_path", "neighbor_bounds", "short_window"]
