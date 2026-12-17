"""Làm sạch mẫu giọng trước khi đưa vào TTS (docs/adr/0996).

Mẫu giọng chọn tay hay tự chọn đều có thể là câu nói thì thầm, ngắt quãng dài (đoạn kịch tính của trailer, cắt
từ stems/vocals.wav). Model clone giọng (IndexTTS) bắt chước cả khoảng lặng và hơi thở của mẫu: câu sinh ra
chủ yếu là lặng/thở, model không ra token dừng và chạm trần, lời bị cắt hoặc vô nghĩa. Vì vậy trước khi sinh,
mỗi mẫu được "điều kiện hoá" thành một file riêng (không ghi đè refs/SPK_n.wav mà trang Nhân vật đang phát):

1. VAD theo năng lượng (khung 25 ms, bước 10 ms): khung có tiếng khi không thấp hơn khung to nhất quá
   ``top_db`` và không dưới ``floor_db``. Khoảng lặng dài hơn ``max_gap_s`` rút còn ``keep_gap_s`` (giữ nửa
   đầu và nửa cuối của khoảng lặng thật, không chèn lặng số), cắt lặng đầu cuối còn ``edge_s``.
2. Mẫu còn ít lời (``speech_s < min_speech_s``) hoặc mẫu gốc thưa lời (tỉ lệ khung có tiếng ``activity <
   min_activity``) thì ghép thêm câu khác của cùng nhân vật từ stems/vocals.wav: câu không chồng lời người
   khác, dài ``aug_min_s``–``aug_max_s`` giây, không trùng đoạn mẫu, tỉ lệ khung có tiếng cao (≥
   ``aug_min_activity``), asr_confidence cao; mỗi câu cũng được rút lặng, nối nhau bằng ``join_gap_s`` lặng,
   tới khi đủ ``target_speech_s`` giây lời (file không quá ``max_total_s``). Mẫu gốc thưa lời mà câu ghép thêm
   đã đủ ``min_speech_s`` thì bỏ hẳn mẫu gốc (``drop_sparse_source``): đã rút lặng nó vẫn mang chất giọng thì
   thầm, đo thật trên trailer (docs/adr/0996) giữ nó làm model vẫn đọc lẫn hơi thở.
3. Chuẩn hoá RMS cả file về ``target_dbfs`` (mặc định -23 dBFS: IndexTTS sinh to hơn mẫu 4-7 dB, mẫu -20 dBFS
   làm câu sinh chạm 0 dBFS và bị xén), tăng tối đa ``max_gain_db``, rồi giới hạn đỉnh mềm (tanh) ở
   ``peak_dbfs``; ghi WAV mono ``sr`` Hz.

Kết quả lưu cạnh mẫu gốc: refs/SPK_0.cond.wav (+ .cond.json ghi khoá cache và số đo), refs/lines/12.cond.wav
cho clone_per_line (chỉ làm sạch, không ghép thêm), refs/voice_<id>.cond.wav cho giọng thư viện. Khoá cache là
băm của nội dung mẫu gốc, tham số và danh sách câu ứng viên (cùng cỡ, mtime của vocals), nên đổi mẫu hay tham
số thì file được làm lại; tts.hash dùng băm của file điều kiện hoá nên câu đã sinh bằng mẫu cũ thành cũ.
Cấu hình: ``stages.tts.ref_conditioning`` (``enabled`` mặc định true). Không cần GPU, chỉ numpy + soundfile +
ffmpeg (đổi tần số mẫu khi cắt từ vocals).
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import tempfile
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import soundfile as sf

from dubcore.audio.words import has_cjk, join_tokens
from dubcore.core import jobfile
from dubcore.core.audio_utils import FRAME_S, HOP_S, cut_wav, read_wav, resample_wav, to_mono, write_wav
from dubcore.core.interfaces import AdapterError, VoiceRef

log = logging.getLogger(__name__)

COND_VERSION = 1
FADE_S = 0.005                    # fade ở mỗi mối nối (trong vùng lặng nên không nghe thấy)
DEFAULT_CONFIDENCE = 0.8          # câu không có asr_confidence
LIMIT_KNEE = 0.7                  # giới hạn mềm bắt đầu từ 70 % trần đỉnh


@dataclass(frozen=True)
class RefConditioning:
    """Tham số làm sạch mẫu giọng (stages.tts.ref_conditioning)."""

    enabled: bool = True
    sr: int = 24_000
    top_db: float = 30.0
    floor_db: float = -55.0
    max_gap_s: float = 0.25
    keep_gap_s: float = 0.12
    edge_s: float = 0.05
    target_dbfs: float = -23.0     # IndexTTS ra to hơn mẫu 4-7 dB: mẫu -20 dBFS làm câu sinh chạm 0 dBFS
    peak_dbfs: float = -1.0
    max_gain_db: float = 30.0
    min_speech_s: float = 3.0
    min_activity: float = 0.5
    drop_sparse_source: bool = True
    target_speech_s: float = 6.5
    max_total_s: float = 10.0
    join_gap_s: float = 0.25
    aug_min_s: float = 1.5
    aug_max_s: float = 8.0
    aug_min_activity: float = 0.6
    aug_min_confidence: float = 0.6
    loop_below_s: float = 2.0      # mẫu ít lời hơn mức này có thêm bản lặp để sinh lại, 0 là tắt

    def __post_init__(self) -> None:
        ok = (self.sr >= 8000 and 10.0 <= self.top_db <= 60.0 and 0.05 <= self.max_gap_s <= 2.0
              and 0.0 <= self.keep_gap_s <= self.max_gap_s and 0.0 <= self.edge_s <= 0.5
              and -40.0 <= self.target_dbfs <= -6.0 and self.target_dbfs < self.peak_dbfs <= 0.0
              and 0.0 <= self.max_gain_db <= 60.0 and 0.0 <= self.min_speech_s <= self.target_speech_s
              and 0.0 <= self.min_activity <= 1.0 and self.target_speech_s < self.max_total_s <= 30.0
              and 0.0 <= self.join_gap_s <= 1.0 and 0.0 < self.aug_min_s <= self.aug_max_s
              and 0.0 <= self.aug_min_activity <= 1.0 and 0.0 <= self.aug_min_confidence <= 1.0
              and 0.0 <= self.loop_below_s <= 10.0)
        if not ok:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"tts.ref_conditioning không hợp lệ: {self}")

    @classmethod
    def from_cfg(cls, stage_cfg: Mapping[str, Any]) -> RefConditioning:
        raw = dict(stage_cfg.get("ref_conditioning") or {})
        names = {f.name for f in fields(cls)}
        unknown = sorted(set(raw) - names)
        if unknown:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"tts.ref_conditioning: khoá lạ {unknown}")
        try:
            return cls(**raw)
        except (TypeError, ValueError) as e:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"tts.ref_conditioning: {e}") from e


@dataclass
class Conditioned:
    """Mẫu đã điều kiện hoá và số đo (ghi vào .cond.json và seg.tts.meta)."""

    ref: VoiceRef
    path: Path
    source: Path
    activity: float               # tỉ lệ khung có tiếng của mẫu gốc
    source_speech_s: float        # số giây có tiếng của mẫu gốc
    speech_s: float               # số giây có tiếng của file kết quả
    duration: float               # độ dài file kết quả
    augmented: list[int] = field(default_factory=list)   # id câu ghép thêm
    source_kept: bool = True      # False: mẫu gốc thưa lời bị thay hẳn bằng câu liền mạch
    cached: bool = False

    def meta(self, job_dir: Path | None) -> dict[str, Any]:
        rel = str(self.path)
        if job_dir is not None:
            try:
                rel = jobfile.rel_path(job_dir, self.path)
            except jobfile.JobFileError:
                pass
        return {"ref_file": rel, "ref_activity": round(self.activity, 3),
                "ref_speech_s": round(self.speech_s, 2), "ref_augmented": len(self.augmented),
                "ref_source_kept": self.source_kept}


# ---- đo và làm sạch trên mảng ----

def frame_db(wav: np.ndarray, sr: int) -> np.ndarray:
    """dBFS (RMS) của từng khung 25 ms, bước 10 ms. Mảng ngắn hơn một khung cho một khung."""
    x = to_mono(np.asarray(wav, dtype=np.float32)).astype(np.float64)
    frame, hop = max(1, int(sr * FRAME_S)), max(1, int(sr * HOP_S))
    if len(x) == 0:
        return np.zeros(0)
    if len(x) < frame:
        return np.array([10.0 * math.log10(float(np.mean(np.square(x))) + 1e-12)])
    n = 1 + (len(x) - frame) // hop
    csum = np.concatenate(([0.0], np.cumsum(np.square(x))))
    starts = hop * np.arange(n)
    power = np.maximum(csum[starts + frame] - csum[starts], 0.0) / frame
    return 10.0 * np.log10(power + 1e-12)


def active_frames(db: np.ndarray, top_db: float, floor_db: float) -> np.ndarray:
    if len(db) == 0:
        return np.zeros(0, dtype=bool)
    thr = max(float(db.max()) - top_db, floor_db)
    return db >= thr


def speech_activity(wav: np.ndarray, sr: int, top_db: float = 30.0,
                    floor_db: float = -55.0) -> tuple[float, float]:
    """(tỉ lệ khung có tiếng, số giây có tiếng) của một đoạn audio."""
    mask = active_frames(frame_db(wav, sr), top_db, floor_db)
    if len(mask) == 0:
        return 0.0, 0.0
    return float(mask.mean()), float(mask.sum()) * HOP_S


def _regions(mask: np.ndarray, sr: int, n_samples: int, merge_gap_s: float) -> list[tuple[int, int]]:
    """Vùng có tiếng (mẫu đầu, mẫu cuối), gộp các vùng cách nhau không quá merge_gap_s."""
    frame, hop = max(1, int(sr * FRAME_S)), max(1, int(sr * HOP_S))
    padded = np.concatenate([[False], mask.astype(bool), [False]])
    edges = np.flatnonzero(np.diff(padded.astype(np.int8)))
    out: list[tuple[int, int]] = []
    for a, b in zip(edges[0::2], edges[1::2]):
        s, e = int(a) * hop, min(n_samples, (int(b) - 1) * hop + frame)
        if out and s - out[-1][1] <= merge_gap_s * sr:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def _fade(x: np.ndarray, sr: int, head: bool, tail: bool) -> np.ndarray:
    n = min(len(x) // 2, int(FADE_S * sr))
    if n <= 0:
        return x
    x = x.copy()
    ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
    if head:
        x[:n] *= ramp
    if tail:
        x[-n:] *= ramp[::-1]
    return x


def compress_silences(wav: np.ndarray, sr: int, pol: RefConditioning) -> np.ndarray | None:
    """Rút khoảng lặng dài hơn max_gap_s còn keep_gap_s, cắt lặng đầu cuối còn edge_s. None khi không có
    tiếng."""
    x = to_mono(np.asarray(wav, dtype=np.float32))
    mask = active_frames(frame_db(x, sr), pol.top_db, pol.floor_db)
    if len(mask) == 0 or not mask.any() or float(np.max(np.abs(x))) < 1e-4:
        return None
    regions = _regions(mask, sr, len(x), pol.max_gap_s)
    edge, half = int(pol.edge_s * sr), int(pol.keep_gap_s * sr / 2)
    pieces: list[np.ndarray] = []
    start = max(0, regions[0][0] - edge)
    for (_, prev_end), (nxt_start, _) in zip(regions, regions[1:]):
        # khoảng lặng giữa hai vùng > max_gap_s: giữ half đầu và half cuối của nó
        pieces.append(_fade(x[start:prev_end + half], sr, head=bool(pieces), tail=True))
        start = max(prev_end + half, nxt_start - half)
    pieces.append(_fade(x[start:min(len(x), regions[-1][1] + edge)], sr, head=bool(pieces), tail=False))
    return np.concatenate(pieces).astype(np.float32)


def normalize_loudness(x: np.ndarray, pol: RefConditioning) -> tuple[np.ndarray, float]:
    """RMS cả mảng về target_dbfs (tăng tối đa max_gain_db), rồi giới hạn đỉnh mềm ở peak_dbfs. Trả (mảng,
    dB)."""
    rms = float(np.sqrt(np.mean(np.square(x, dtype=np.float64)))) if len(x) else 0.0
    if rms < 1e-9:
        return x, 0.0
    gain_db = min(pol.target_dbfs - 20.0 * math.log10(rms), pol.max_gain_db)
    y = x.astype(np.float64) * 10 ** (gain_db / 20.0)
    ceil = 10 ** (pol.peak_dbfs / 20.0)
    knee = LIMIT_KNEE * ceil
    a = np.abs(y)
    over = a > knee
    if over.any():
        a[over] = knee + (ceil - knee) * np.tanh((a[over] - knee) / (ceil - knee))
        y = np.sign(y) * a
    return y.astype(np.float32), gain_db


# ---- ghép thêm câu của nhân vật ----

@dataclass
class _Cand:
    seg_id: int
    start: float
    end: float
    activity: float
    speech_s: float
    score: float


def _overlaps(a: float, b: float, spans: Sequence[tuple[float, float]]) -> bool:
    return any(min(b, e) - max(a, s) > 0.05 for s, e in spans)


def _speaker_segments(segments: Sequence[Mapping[str, Any]], label: str, overlap_ids: set[int],
                      exclude: Sequence[tuple[float, float]],
                      pol: RefConditioning) -> list[Mapping[str, Any]]:
    out = []
    for s in segments:
        if str(s.get("speaker") or "") != label or int(s["id"]) in overlap_ids:
            continue
        flags = s.get("flags")
        if isinstance(flags, Mapping) and flags.get("overlap"):
            continue
        if s.get("keep_original"):   # câu không lời (la hét, cảm thán, docs/adr/0997)
            continue
        a, b = float(s["start"]), float(s["end"])
        if not pol.aug_min_s <= b - a <= pol.aug_max_s or _overlaps(a, b, exclude):
            continue
        out.append(s)
    return sorted(out, key=lambda s: (float(s["start"]), int(s["id"])))


def _confidence(seg: Mapping[str, Any]) -> float:
    c = seg.get("asr_confidence")
    return float(c) if isinstance(c, (int, float)) and not isinstance(c, bool) else DEFAULT_CONFIDENCE


def rank_candidates(vocals: Path, segs: Sequence[Mapping[str, Any]], pol: RefConditioning) -> list[_Cand]:
    """Đo tỉ lệ khung có tiếng của từng câu trên vocals, xếp theo activity × độ tin cậy (giảm dần). Câu thưa
    lời (activity < aug_min_activity) hoặc độ tin cậy thấp chỉ dùng khi không còn câu nào khác."""
    info = sf.info(str(vocals))
    sr = int(info.samplerate)
    good: list[_Cand] = []
    weak: list[_Cand] = []
    for s in segs:
        a, b = float(s["start"]), float(s["end"])
        i0, i1 = int(round(a * sr)), min(info.frames, int(round(b * sr)))
        if i1 - i0 < int(0.5 * sr):
            continue
        wav, _ = sf.read(str(vocals), start=i0, stop=i1, dtype="float32", always_2d=False)
        act, speech = speech_activity(wav, sr, pol.top_db, pol.floor_db)
        conf = _confidence(s)
        cand = _Cand(int(s["id"]), a, b, act, speech, act * (0.5 + 0.5 * conf) * min(1.0, speech / 2.0))
        (good if act >= pol.aug_min_activity and conf >= pol.aug_min_confidence else weak).append(cand)
    good.sort(key=lambda c: (-c.score, c.start))
    weak.sort(key=lambda c: (-c.score, c.start))
    return good + [c for c in weak if c.activity >= 0.4]


# ---- điều kiện hoá một mẫu ----

def _policy_key(pol: RefConditioning) -> dict[str, Any]:
    return {k: v for k, v in asdict(pol).items() if k not in ("enabled", "loop_below_s")}


def _digest(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()[:16]


def _load_meta(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _read_resampled(path: Path, sr: int) -> np.ndarray:
    wav, file_sr = read_wav(path, mono=True)
    if file_sr == sr:
        return wav.astype(np.float32)
    with tempfile.TemporaryDirectory(prefix="refcond-") as d:
        tmp = Path(d) / "r.wav"
        resample_wav(path, tmp, sr, 1)
        out, _ = read_wav(tmp, mono=True)
    return out.astype(np.float32)


def condition_ref(ref: VoiceRef, out_path: Path, pol: RefConditioning, *, label: str | None = None,
                  segments: Sequence[Mapping[str, Any]] = (), vocals: Path | None = None,
                  exclude_spans: Sequence[tuple[float, float]] = (), overlap_ids: set[int] | None = None,
                  augment: bool = True) -> Conditioned:
    """Điều kiện hoá mẫu ``ref`` ra ``out_path`` (kèm out_path.with_suffix('.json')), dùng lại khi khoá cache
    không đổi. augment=False (mẫu theo câu, giọng thư viện) thì chỉ làm sạch, không ghép thêm câu."""
    src = Path(ref.wav_path)
    meta_path = out_path.with_suffix(".json")
    cands_segs: list[Mapping[str, Any]] = []
    if augment and label and vocals is not None and vocals.is_file():
        cands_segs = _speaker_segments(segments, label, overlap_ids or set(), exclude_spans, pol)
    key_src: dict[str, Any] = {
        "v": COND_VERSION, "src": _digest(src), "pol": _policy_key(pol), "augment": bool(cands_segs),
        "cands": [[int(s["id"]), round(float(s["start"]), 3), round(float(s["end"]), 3),
                   round(_confidence(s), 3)] for s in cands_segs],
    }
    if cands_segs and vocals is not None:
        st = os.stat(vocals)
        key_src["vocals"] = [int(st.st_size), int(st.st_mtime_ns)]
    key = hashlib.sha1(json.dumps(key_src, sort_keys=True).encode()).hexdigest()[:16]
    old = _load_meta(meta_path)
    if old is not None and old.get("key") == key and out_path.is_file():
        return Conditioned(ref=_with_path(ref, out_path, old), path=out_path, source=src,
                           activity=float(old["activity"]), source_speech_s=float(old["source_speech_s"]),
                           speech_s=float(old["speech_s"]), duration=float(old["duration"]),
                           augmented=[int(i) for i in old.get("augmented") or []],
                           source_kept=bool(old.get("source_kept", True)), cached=True)

    sr = int(pol.sr)
    raw = _read_resampled(src, sr)
    activity, source_speech = speech_activity(raw, sr, pol.top_db, pol.floor_db)
    main = compress_silences(raw, sr, pol)
    main_speech = speech_activity(main, sr, pol.top_db, pol.floor_db)[1] if main is not None else 0.0
    sparse = activity < pol.min_activity
    # Mẫu thưa lời (thì thầm, ngắt quãng) vẫn mang chất giọng thở dù đã rút lặng: gom câu liền mạch như thể
    # không có nó; gom đủ min_speech_s thì bỏ hẳn mẫu gốc (drop_sparse_source), không đủ thì giữ mẫu gốc đứng
    # đầu.
    base_speech = 0.0 if sparse and pol.drop_sparse_source else main_speech
    base_len = 0.0 if main is None or (sparse and pol.drop_sparse_source) else len(main) / sr
    added: list[tuple[int, np.ndarray, float]] = []
    if (main_speech < pol.min_speech_s or sparse) and cands_segs and vocals is not None:
        speech, total = base_speech, base_len
        with tempfile.TemporaryDirectory(prefix="refcond-") as d:
            for k, cand in enumerate(rank_candidates(vocals, cands_segs, pol)):
                if speech >= pol.target_speech_s:
                    break
                tmp = Path(d) / f"{k}.wav"
                cut_wav(vocals, tmp, cand.start, cand.end, sr=sr, mono=True)
                piece = compress_silences(read_wav(tmp, mono=True)[0], sr, pol)
                if piece is None:
                    continue
                add = len(piece) / sr + (pol.join_gap_s if total > 0 else 0.0)
                if total + add > pol.max_total_s:
                    continue
                piece_speech = speech_activity(piece, sr, pol.top_db, pol.floor_db)[1]
                added.append((cand.seg_id, normalize_loudness(piece, pol)[0], piece_speech))
                total += add
                speech += piece_speech
    added_speech = sum(x[2] for x in added)
    keep_source = main is not None and not (sparse and pol.drop_sparse_source
                                            and added_speech >= pol.min_speech_s)
    if keep_source and main is not None and base_len == 0.0:
        # mẫu gốc thưa lời mà câu thêm chưa đủ: giữ mẫu gốc, bỏ bớt câu thêm cuối cho vừa max_total_s
        room = pol.max_total_s - len(main) / sr
        kept: list[tuple[int, np.ndarray, float]] = []
        for item in added:
            need_s = len(item[1]) / sr + pol.join_gap_s
            if need_s <= room:
                kept.append(item)
                room -= need_s
        added = kept
    pieces: list[np.ndarray] = []
    if keep_source and main is not None:
        pieces.append(normalize_loudness(main, pol)[0])
    pieces += [x[1] for x in added]
    augmented = [x[0] for x in added]
    if not pieces:
        raise AdapterError("EMPTY_AUDIO", f"mẫu giọng {src} không có tiếng")
    gap = np.zeros(int(pol.join_gap_s * sr), dtype=np.float32)
    joined: list[np.ndarray] = []
    for i, p in enumerate(pieces):
        if i:
            joined.append(gap)
        joined.append(p)
    out, _ = normalize_loudness(np.concatenate(joined), pol)
    write_wav(out_path, out, sr)
    out_speech = speech_activity(out, sr, pol.top_db, pol.floor_db)[1]
    texts = {int(s["id"]): str(s.get("text") or "").strip() for s in cands_segs}
    parts = ([ref.text.strip()] if keep_source and ref.text.strip() else []) + \
        [texts[i] for i in augmented if texts.get(i)]
    record = {"key": key, "source": src.name, "activity": round(activity, 4),
              "source_speech_s": round(source_speech, 3), "speech_s": round(out_speech, 3),
              "duration": round(len(out) / sr, 3), "augmented": augmented, "source_kept": keep_source,
              "sr": sr, "text": join_tokens(parts, cjk=any(has_cjk(t) for t in parts))}
    jobfile.atomic_write_text(meta_path, json.dumps(record, ensure_ascii=False) + "\n")
    log.info("mẫu giọng %s: tỉ lệ có tiếng %.0f%%, %.1f s lời -> %s (%.1f s lời, %.1f s, ghép thêm %s%s)",
             src.name, activity * 100, source_speech, out_path.name, out_speech, len(out) / sr,
             augmented or "không", "" if keep_source else ", bỏ mẫu gốc thưa lời")
    return Conditioned(ref=_with_path(ref, out_path, record), path=out_path, source=src, activity=activity,
                       source_speech_s=source_speech, speech_s=out_speech, duration=len(out) / sr,
                       augmented=augmented, source_kept=keep_source)


def _with_path(ref: VoiceRef, path: Path, record: Mapping[str, Any]) -> VoiceRef:
    # Lời mẫu: lời của mẫu gốc nối lời các câu ghép thêm (theo thứ tự trong file); rút lặng không đổi lời.
    text = record.get("text")
    return VoiceRef(wav_path=path, text=str(text) if isinstance(text, str) else ref.text, lang=ref.lang,
                    duration=float(record.get("duration") or 0.0))


def looped_ref(cond: Conditioned, pol: RefConditioning) -> VoiceRef | None:
    """Bản lặp hai lần của mẫu quá ngắn (refs/SPK_n.loop.cond.wav), None khi mẫu đủ dài hoặc đã tắt. Chỉ
    làm mẫu
    dự phòng cho lần sinh lại (docs/adr/1039): với mẫu 1,6 giây ghép từ nhiều câu cụt nó giảm gần nửa số
    âm tiết đọc sai, còn với mẫu liền mạch 1-3 giây thì không hơn mẫu thường."""
    if not 0.0 < cond.speech_s < pol.loop_below_s:
        return None
    out = cond.path.with_name(cond.path.name.removesuffix(".cond.wav") + ".loop.cond.wav")
    if not (cond.cached and out.is_file()):
        wav, sr = read_wav(cond.path, mono=True)
        gap = np.zeros(int(pol.join_gap_s * sr), dtype=np.float32)
        write_wav(out, np.concatenate([wav, gap, wav]), sr)
    return VoiceRef(wav_path=out, text=f"{cond.ref.text} {cond.ref.text}".strip(), lang=cond.ref.lang,
                    duration=2 * cond.duration + pol.join_gap_s)


def cond_path_for(job_dir: Path, src: Path, voice_id: str | None = None) -> Path:
    """refs/SPK_0.wav -> refs/SPK_0.cond.wav; refs/lines/12.wav -> refs/lines/12.cond.wav; giọng thư viện ->
    refs/voice_<id>.cond.wav (thư mục giọng dùng chung, không ghi vào đó)."""
    if voice_id:
        return Path(job_dir) / jobfile.REFS_DIR / f"{voice_id}.cond.wav"
    return src.with_name(src.stem + ".cond.wav")


__all__ = [
    "COND_VERSION", "Conditioned", "RefConditioning", "active_frames", "compress_silences", "cond_path_for",
    "condition_ref", "frame_db", "looped_ref", "normalize_loudness", "rank_candidates", "speech_activity",
]
