"""Cắt mẫu giọng refs/SPK_n.wav cho từng nhân vật (khâu diarize; API gọi lại khi người dùng đổi đoạn mẫu).

    extract_ref_samples(vocals_path, segments, out_dir, min_len=5.0, max_len=10.0, spans=None) -> dict

Quy tắc (mục Giao diện nội bộ, extract_ref_samples):
- spans=None: tự chọn đoạn. Đoạn chỉ nằm trong câu của chính nhân vật và bỏ phần chồng với câu của người
  khác; mép đoạn bám ranh giới từ (words của ASR) để ref_text khớp đúng lời trong audio. Điểm của đoạn theo SỐ
  GIÂY CÓ TIẾNG (độ dài × tỉ lệ khung có tiếng) và độ dày lời, năng lượng ổn định, asr_confidence cao: đoạn
  nói ngắt quãng, thì thầm (tỉ lệ khung có tiếng dưới SPARSE_ACTIVITY) chỉ dùng khi không còn đoạn khác, vì
  model clone giọng bắt chước cả khoảng lặng và hơi thở của mẫu (docs/adr/0996); câu dưới min_confidence cũng
  chỉ dùng khi không còn câu khác. Một đoạn đủ min_len thì dùng một đoạn, chưa đủ thì ghép thêm đoạn kế tiếp
  cho tới khi đủ, tổng không quá max_len (đoạn vượt được cắt ở ranh giới từ).
- spans={"SPK_0": [{"start", "end"}]}: chỉ cắt và ghép đúng các đoạn đó (không chọn lại, không cắt bớt).
- Ghép bằng ffmpeg, mỗi mép đoạn có fade 10 ms để không lách cách; file WAV mono 24 kHz PCM16, ghi file
  tạm .part rồi os.replace. duration là tổng độ dài các đoạn.
- ref_text ghép từ lời trong các đoạn: đoạn phủ trọn câu thì lấy nguyên câu (giữ dấu câu), phủ một phần thì
  lấy phần câu ứng với các từ nằm trong đoạn. gender đoán theo cao độ trung vị (tự tương quan), có thể null.
Hàm không cần GPU và không qua adapter, nên API (venv core) gọi được với timeout 15 giây.
"""

from __future__ import annotations

import logging
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import soundfile as sf

from dubcore.audio.vad import hop_energies, to_db
from dubcore.audio.words import has_cjk, join_tokens, text_for_words
from dubcore.core.audio_utils import audio_info, to_mono
from dubcore.core.ffmpeg import run_ffmpeg
from dubcore.core.interfaces import ProgressFn
from dubcore.core.progress import null_progress

log = logging.getLogger(__name__)

REF_SR = 24_000
MIN_SPAN_S = 0.5              # đoạn sạch ngắn hơn thế thì bỏ (trừ khi nhân vật không còn gì khác)
TIME_EPS = 0.01               # mốc làm tròn 10 ms
WORD_EPS = 0.02               # dung sai khi xét từ nằm trong đoạn (mốc làm tròn 10 ms)
FADE_S = 0.01
DEFAULT_CONFIDENCE = 0.8      # câu không có asr_confidence
F0_MIN, F0_MAX = 70.0, 400.0
VOICED_CORR = 0.5             # đỉnh tự tương quan tối thiểu để coi khung là có thanh
MIN_VOICED_FRAMES = 10        # ít hơn thì không đoán giới tính
GENDER_SPLIT_HZ = 165.0       # nam thường 85-180 Hz, nữ 165-255 Hz
GENDER_MARGIN_HZ = 5.0        # trong khoảng 160-170 Hz thì để null
SPARSE_ACTIVITY = 0.45        # đoạn có tỉ lệ khung có tiếng thấp hơn thế là thưa lời (xếp sau đoạn khác)


@dataclass(frozen=True)
class Span:
    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start

    def as_dict(self) -> dict[str, float]:
        return {"start": round(self.start, 2), "end": round(self.end, 2)}


@dataclass
class _Candidate:
    start: float
    end: float
    seg: Mapping[str, Any]
    conf_ok: bool = True
    sparse: bool = False
    score: float = 0.0

    @property
    def duration(self) -> float:
        return self.end - self.start


# ---- tiện ích câu và từ ----

def _words(seg: Mapping[str, Any]) -> list[dict[str, Any]]:
    out = []
    for w in seg.get("words") or []:
        if isinstance(w, Mapping) and isinstance(w.get("start"), (int, float)) \
                and isinstance(w.get("end"), (int, float)) and str(w.get("w", "")).strip():
            out.append({"w": str(w["w"]), "start": float(w["start"]), "end": float(w["end"])})
    return out


_LABEL_RE = re.compile(r"^spk_(\d+)$", re.IGNORECASE)


def norm_label(speaker: Any) -> str | None:
    """Nhãn nhân vật dạng job.json: "spk_0" (id API) hay "SPK_0" đều thành "SPK_0"; khác thì giữ nguyên."""
    if not speaker:
        return None
    text = str(speaker)
    m = _LABEL_RE.match(text)
    return f"SPK_{int(m.group(1))}" if m else text


def _speaker_of(seg: Mapping[str, Any]) -> str | None:
    return norm_label(seg.get("speaker"))


def _ceil2(x: float) -> float:
    return math.ceil(x * 100 - 1e-6) / 100


def _floor2(x: float) -> float:
    return math.floor(x * 100 + 1e-6) / 100


def _subtract(a: float, b: float, others: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    """[a, b] trừ đi hợp các khoảng others (đã sắp theo start)."""
    pieces = [(a, b)]
    for s, e in others:
        if e <= a or s >= b:
            continue
        nxt: list[tuple[float, float]] = []
        for x, y in pieces:
            if e <= x or s >= y:
                nxt.append((x, y))
                continue
            if s > x:
                nxt.append((x, s))
            if e < y:
                nxt.append((e, y))
        pieces = nxt
    return [(x, y) for x, y in pieces if y - x > 1e-6]


def _snap_to_words(seg: Mapping[str, Any], a: float, b: float) -> tuple[float, float] | None:
    """Thu đoạn [a, b] về từ đầu tiên và từ cuối cùng nằm trọn trong đoạn; câu không có words thì giữ."""
    words = _words(seg)
    if not words:
        return a, b
    inside = [w for w in words if w["start"] >= a - WORD_EPS and w["end"] <= b + WORD_EPS]
    if not inside:
        return None
    x, y = max(a, inside[0]["start"]), min(b, inside[-1]["end"])
    return (x, y) if y > x else None


def _truncate(cand: _Candidate, room: float) -> tuple[float, float] | None:
    """Cắt đoạn còn tối đa room giây, kết thúc ở cuối một từ nằm trọn trong đoạn."""
    words = [w for w in _words(cand.seg)
             if w["start"] >= cand.start - WORD_EPS and w["end"] <= cand.end + WORD_EPS]
    if not words:
        end = cand.start + room
        return (cand.start, end) if end - cand.start >= MIN_SPAN_S else None
    fit = [w for w in words if w["end"] - cand.start <= room + 1e-6]
    if not fit:
        return None
    end = min(cand.end, fit[-1]["end"])
    return (cand.start, end) if end - cand.start >= MIN_SPAN_S else None


# ---- chọn đoạn ----

def _density(db: np.ndarray, hop: float, a: float, b: float) -> tuple[float, float]:
    """(tỉ lệ khung có tiếng 0..1, độ ổn định năng lượng 1 - độ lệch chuẩn dB / 20 của khung có tiếng)."""
    i0, i1 = int(a / hop), max(int(a / hop) + 1, int(math.ceil(b / hop)))
    x = db[i0:i1]
    if len(x) == 0:
        return 0.0, 0.0
    voiced = x >= max(float(x.max()) - 30.0, -60.0)
    if not voiced.any():
        return 0.0, 0.0
    std = float(np.std(x[voiced]))
    return float(np.mean(voiced)), min(1.0, max(0.05, 1.0 - std / 20.0))



def _candidates(label: str, segments: Sequence[Mapping[str, Any]], *, exclude_others: bool,
                min_span: float, avoid: Sequence[tuple[float, float]] = ()) -> list[_Candidate]:
    own = [s for s in segments if _speaker_of(s) == label]
    others = sorted([*((float(s["start"]), float(s["end"])) for s in segments
                       if _speaker_of(s) not in (None, label)), *avoid])
    out: list[_Candidate] = []
    for seg in own:
        start, end = float(seg["start"]), float(seg["end"])
        intervals = _subtract(start, end, others) if exclude_others else [(start, end)]
        for a, b in intervals:
            snapped = _snap_to_words(seg, a, b)
            if snapped is None:
                continue
            x, y = _ceil2(snapped[0]), _floor2(snapped[1])
            if y - x >= min_span:
                out.append(_Candidate(x, y, seg))
    return out


def select_spans(label: str, segments: Sequence[Mapping[str, Any]], db: np.ndarray, hop: float,
                 min_len: float = 5.0, max_len: float = 10.0, min_confidence: float = 0.0,
                 avoid: Sequence[tuple[float, float]] = ()) -> list[Span]:
    """Chọn đoạn mẫu cho một nhân vật theo quy tắc ở đầu module; trả theo thứ tự thời gian. avoid: vùng
    hai người nói cùng lúc (docs/adr/1039), chỉ dùng tới khi nhân vật không còn đoạn sạch nào."""
    cands = _candidates(label, segments, exclude_others=True, min_span=MIN_SPAN_S, avoid=avoid)
    if not cands:   # mọi câu đều chồng lời người khác: dùng câu của chính nhân vật, chấp nhận chồng
        log.warning("%s: không có đoạn nào không chồng lời người khác, lấy cả đoạn chồng", label)
        cands = _candidates(label, segments, exclude_others=False, min_span=MIN_SPAN_S)
    if not cands:   # chỉ có câu rất ngắn
        cands = _candidates(label, segments, exclude_others=False, min_span=TIME_EPS)
    for c in cands:
        conf_raw = c.seg.get("asr_confidence")
        conf = float(conf_raw) if isinstance(conf_raw, (int, float)) else DEFAULT_CONFIDENCE
        c.conf_ok = conf >= min_confidence
        activity, steady = _density(db, hop, c.start, c.end)
        c.sparse = activity < SPARSE_ACTIVITY
        # số giây có tiếng (không phải độ dài đoạn), nhân độ dày lời: đoạn dài mà nhiều khoảng lặng không
        # thắng
        c.score = min(c.duration * activity, max_len) * (0.25 + 0.75 * activity) * (0.5 + 0.5 * steady) \
            * (0.5 + 0.5 * conf)
    ranked = sorted(cands, key=lambda c: (not c.conf_ok, c.sparse, -c.score, c.start))
    chosen: list[Span] = []
    total = 0.0
    for c in ranked:
        if total >= min_len - 1e-6:
            break
        room = max_len - total
        if room < min(MIN_SPAN_S, c.duration):
            break
        a, b = c.start, c.end
        if c.duration > room + 1e-6:
            cut = _truncate(c, room)
            if cut is None:
                continue
            a, b = cut
        chosen.append(Span(a, b))
        total += b - a
    return sorted(chosen, key=lambda s: s.start)


def _clean_given_spans(spans: Sequence[Mapping[str, Any]], duration: float) -> list[Span]:
    """Đoạn do API truyền: kẹp vào [0, độ dài], sắp xếp, gộp đoạn chồng nhau, bỏ đoạn rỗng."""
    items: list[Span] = []
    for sp in spans:
        a, b = float(sp["start"]), float(sp["end"])
        if not (math.isfinite(a) and math.isfinite(b)):
            raise ValueError(f"đoạn mẫu không hợp lệ: {sp}")
        a = max(0.0, a)
        if duration > 0:
            b = min(duration, b)
        if b - a >= TIME_EPS:
            items.append(Span(a, b))
    items.sort(key=lambda s: s.start)
    merged: list[Span] = []
    for s in items:
        if merged and s.start <= merged[-1].end:
            merged[-1] = Span(merged[-1].start, max(merged[-1].end, s.end))
        else:
            merged.append(s)
    return merged


# ---- văn bản mẫu ----

def ref_text_for(label: str, spans: Sequence[Span], segments: Sequence[Mapping[str, Any]]) -> str:
    """Lời nói trong các đoạn mẫu: câu phủ trọn thì lấy nguyên câu, phủ một phần thì lấy phần ứng với các
    từ nằm trong đoạn. Không có câu nào của nhân vật trong đoạn thì xét câu của mọi người."""
    own = sorted((s for s in segments if _speaker_of(s) == label), key=lambda s: float(s["start"]))
    pieces = _text_pieces(spans, own)
    if not pieces:
        pieces = _text_pieces(spans, sorted(segments, key=lambda s: float(s["start"])))
    return join_tokens(pieces, cjk=any(has_cjk(p) for p in pieces))


def _text_pieces(spans: Sequence[Span], segments: Sequence[Mapping[str, Any]]) -> list[str]:
    pieces: list[str] = []
    for span in spans:
        for seg in segments:
            s, e = float(seg["start"]), float(seg["end"])
            if e <= span.start or s >= span.end:
                continue
            text = str(seg.get("text") or "").strip()
            words = _words(seg)
            if not words:
                if span.start <= s + WORD_EPS and span.end >= e - WORD_EPS and text:
                    pieces.append(text)
                continue
            idx = [i for i, w in enumerate(words)
                   if w["start"] >= span.start - WORD_EPS and w["end"] <= span.end + WORD_EPS]
            if not idx:
                continue
            i0, i1 = idx[0], idx[-1]
            piece = text_for_words(text, [w["w"] for w in words], i0, i1,
                                   from_start=i0 == 0, to_end=i1 == len(words) - 1) if text else ""
            if piece:
                pieces.append(piece)
    return pieces


# ---- cắt, ghép bằng ffmpeg ----

def cut_and_concat(vocals_path: str | Path, spans: Sequence[Span], out_path: str | Path,
                   sr: int = REF_SR) -> Path:
    """Cắt các đoạn của vocals và ghép thành WAV mono sr Hz PCM16 (file tạm .part rồi os.replace)."""
    if not spans:
        raise ValueError("không có đoạn nào để cắt mẫu giọng")
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    channels = max(1, audio_info(vocals_path).channels)
    pan = "pan=mono|c0=c0" if channels == 1 else \
        "pan=mono|c0=" + "+".join(f"{1.0 / channels:.6f}*c{k}" for k in range(channels))
    args: list[str] = []
    chains: list[str] = []
    for k, sp in enumerate(spans):
        args += ["-ss", f"{sp.start:.3f}", "-t", f"{sp.duration:.3f}", "-i", str(vocals_path)]
        fade = min(FADE_S, sp.duration / 4)
        chains.append(f"[{k}:a]{pan},aformat=sample_fmts=flt,afade=t=in:st=0:d={fade:.4f},"
                      f"afade=t=out:st={max(0.0, sp.duration - fade):.4f}:d={fade:.4f}[c{k}]")
    n = len(spans)
    if n == 1:
        graph = chains[0].replace("[c0]", f",aresample={sr}[out]")
    else:
        graph = ";".join(chains) + ";" + "".join(f"[c{k}]" for k in range(n)) + \
            f"concat=n={n}:v=0:a=1,aresample={sr}[out]"
    part = out_path.with_name(out_path.name + ".part")
    try:
        run_ffmpeg([*args, "-filter_complex", graph, "-map", "[out]", "-ac", "1", "-ar", str(sr),
                    "-c:a", "pcm_s16le", "-f", "wav", str(part)])
        os.replace(part, out_path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return out_path


# ---- đoán giới tính theo cao độ ----

def estimate_f0(wav: np.ndarray, sr: int) -> float | None:
    """Cao độ trung vị (Hz) của các khung có thanh, bằng tự tương quan chuẩn hoá theo cửa sổ (Boersma)."""
    x = to_mono(wav).astype(np.float64)
    frame, hop = int(0.04 * sr), int(0.02 * sr)
    if frame < 8 or len(x) < frame:
        return None
    n = 1 + (len(x) - frame) // hop
    idx = np.arange(frame)[None, :] + hop * np.arange(n)[:, None]
    frames = x[idx]
    frames = frames - frames.mean(axis=1, keepdims=True)
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    if rms.max() < 1e-4:
        return None
    keep = rms >= max(float(rms.max()) * 10 ** (-30 / 20), 1e-4)
    window = np.hanning(frame)
    frames = frames[keep] * window
    nfft = 1 << (2 * frame - 1).bit_length()
    ac = np.fft.irfft(np.abs(np.fft.rfft(frames, n=nfft, axis=1)) ** 2, n=nfft, axis=1)[:, :frame]
    wac = np.fft.irfft(np.abs(np.fft.rfft(window, n=nfft)) ** 2, n=nfft)[:frame]
    ac = (ac / (ac[:, :1] + 1e-12)) / (wac / wac[0] + 1e-12)[None, :]
    lag_min, lag_max = int(sr / F0_MAX), min(frame - 2, int(sr / F0_MIN))
    if lag_max <= lag_min + 1:
        return None
    f0s: list[float] = []
    for row in ac:
        seg = row[lag_min:lag_max + 1]
        best = float(seg.max())
        if best < VOICED_CORR:
            continue
        k0 = int(np.flatnonzero(seg >= 0.9 * best)[0])   # trễ nhỏ nhất gần cực đại: tránh lỗi quãng tám
        k1 = k0
        while k1 + 1 < len(seg) and seg[k1 + 1] >= 0.9 * best:
            k1 += 1
        k = k0 + int(np.argmax(seg[k0:k1 + 1]))
        lag = float(lag_min + k)
        if 0 < k < len(seg) - 1:   # nội suy parabol quanh đỉnh
            a, b, c = seg[k - 1], seg[k], seg[k + 1]
            denom = a - 2 * b + c
            if abs(denom) > 1e-12:
                lag += 0.5 * (a - c) / denom
        f0s.append(sr / lag)
    if len(f0s) < MIN_VOICED_FRAMES:
        return None
    return float(np.median(f0s))


def guess_gender(path: str | Path) -> str | None:
    """"male", "female" hoặc None (ít tiếng có thanh, hoặc cao độ ở vùng giáp ranh 160-170 Hz)."""
    wav, sr = sf.read(str(path), dtype="float32", always_2d=False)
    f0 = estimate_f0(wav, int(sr))
    if f0 is None:
        return None
    if f0 < GENDER_SPLIT_HZ - GENDER_MARGIN_HZ:
        return "male"
    if f0 > GENDER_SPLIT_HZ + GENDER_MARGIN_HZ:
        return "female"
    return None


# ---- hàm chính ----

def _speaker_order(labels: set[str]) -> list[str]:
    def key(label: str) -> tuple[int, str]:
        tail = label.rsplit("_", 1)[-1]
        return (int(tail), label) if tail.isdigit() else (10**9, label)
    return sorted(labels, key=key)


def extract_ref_samples(vocals_path: str, segments: list[dict[str, Any]], out_dir: str, min_len: float = 5.0,
                        max_len: float = 10.0, spans: dict[str, list[dict[str, Any]]] | None = None, *,
                        min_confidence: float = 0.0, sr: int = REF_SR,
                        progress: ProgressFn | None = None,
                        avoid: Sequence[tuple[float, float]] = ()) -> dict[str, dict[str, Any]]:
    """Cắt refs/{SPK_n}.wav cho từng nhân vật và trả {label: {ref_audio, spans, duration, ref_text, gender}}.

    ref_audio là đường dẫn tương đối với thư mục job (tên thư mục out_dir + tên file, ví dụ
    "refs/SPK_0.wav"). min_confidence (mặc định 0, khâu diarize truyền ref_min_confidence của adapter) chỉ
    dùng khi tự chọn đoạn. Nhân vật không có đoạn nào dùng được thì không có trong kết quả."""
    prog = progress or null_progress
    if max_len <= 0 or min_len < 0:
        raise ValueError(f"min_len/max_len không hợp lệ: {min_len}/{max_len}")
    min_len = min(min_len, max_len)
    vocals = Path(vocals_path)
    out = Path(out_dir)
    duration = audio_info(vocals).duration
    if spans is not None:   # API có thể truyền id "spk_0": đổi về nhãn SPK_0 như tên file refs/SPK_0.wav
        spans = {str(norm_label(k)): v for k, v in spans.items()}
        labels = list(spans)
    else:
        labels = _speaker_order({sp for s in segments if (sp := _speaker_of(s))})
    db = np.zeros(0)
    hop = 0.01
    if spans is None and labels:
        energies, hop = hop_energies(vocals)
        db = to_db(energies)
    result: dict[str, dict[str, Any]] = {}
    for i, label in enumerate(labels):
        if spans is not None:
            chosen = _clean_given_spans(spans[label], duration)
            if not chosen:
                raise ValueError(f"{label}: các đoạn mẫu nằm ngoài audio hoặc rỗng: {spans[label]}")
        else:
            chosen = select_spans(label, segments, db, hop, min_len, max_len, min_confidence, avoid)
        if not chosen:
            log.warning("%s: không có đoạn nào để cắt mẫu giọng", label)
            continue
        path = cut_and_concat(vocals, chosen, out / f"{label}.wav", sr)
        result[label] = {
            "ref_audio": f"{out.name}/{label}.wav",
            "spans": [s.as_dict() for s in chosen],
            "duration": round(sum(s.duration for s in chosen), 2),
            "ref_text": ref_text_for(label, chosen, segments),
            "gender": guess_gender(path),
        }
        prog((i + 1) / len(labels), f"Đã cắt mẫu giọng {i + 1}/{len(labels)} nhân vật")
    return result


__all__ = [
    "REF_SR", "Span", "cut_and_concat", "estimate_f0", "extract_ref_samples", "guess_gender", "norm_label",
    "ref_text_for", "select_spans",
]
