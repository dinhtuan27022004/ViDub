"""Sinh giọng cho kế hoạch đọc (danh sách Chunk) bằng adapter TTS nhân bản giọng, rồi ghép thành một file.

Chạy trong venv của adapter TTS (indextts). Mỗi cụm một lần synthesize:
- normal: mẫu giọng làm luôn nguồn cảm xúc (giọng kể đều, ấm).
- promo: cảm xúc theo mẫu nhấn (đoạn người đọc gốc hô giá, khuyến mại) với emotion_alpha, đọc chậm hơn một
  chút (speed < 1) để từng chữ của giá rõ ràng, và to hơn vài dB khi ghép.
- heading: như promo nhưng nhẹ hơn, để mở phần mới.

Tốc độ: mỗi cụm có tốc độ đích target_rate × chunk.pace (âm tiết/giây). Hệ số speed đầu tiên đoán từ tốc
độ tự nhiên của model (trung bình trượt các cụm đã sinh); sinh xong đo tốc độ thật (âm tiết / độ dài có tiếng,
kể cả chỗ ngừng ở dấu phẩy), lệch quá rate_tolerance thì sinh lại MỘT lần cùng seed với speed đã hiệu chỉnh.
IndexTTS 2.5 đổi tốc độ ở S2M (duration_factor), số mã GPT không phụ thuộc speed, nên cùng seed thì lần hiệu
chỉnh trúng đích.

Nghe lại (dubcore.tts.verify, giám khảo PhoWhisper): cụm đọc sai quá ngưỡng âm tiết thì sinh lại với seed và
tham số lấy mẫu khác, giữ lần ít âm tiết sai nhất. Kết quả mỗi cụm lưu ở chunks/<băm>.wav + .json, nên chạy
lại (sau khi dừng giữa chừng, hay sửa vài dòng kịch bản) chỉ sinh cụm mới.

Ghép: cắt sát lặng hai đầu từng cụm, chèn đúng khoảng nghỉ của kế hoạch, cộng gain theo kiểu, chuẩn hoá độ to
(ffmpeg loudnorm) rồi ghi WAV, MP3, timeline JSON và phụ đề SRT.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from dubcore.core.audio_utils import read_wav, write_wav
from dubcore.core.interfaces import (
    EMOTION_ALPHA_KEY,
    EMOTION_REF_KEY,
    EMOTION_VECTOR_KEY,
    GENERATION_KEY,
    DurationControl,
    TTSRequest,
    VoiceRef,
)
from dubcore.voiceover.plan import Chunk

log = logging.getLogger(__name__)

OUT_SR = 22_050


@dataclass(frozen=True)
class StyleSpec:
    """Cách đọc một kiểu cụm. emotion: "promo" dùng mẫu nhấn, None dùng mẫu giọng. emotion_vector: 8 cảm xúc
    của IndexTTS [vui, giận, buồn, sợ, ghê, u sầu, ngạc nhiên, bình thản] (khi có mẫu nhấn thì upstream nhân
    vector với emotion_alpha)."""

    emotion: str | None = None
    emotion_alpha: float = 0.0
    emotion_vector: tuple[float, ...] | None = None
    speed: float = 1.0
    gain_db: float = 0.0


# Nhấn bằng cảm xúc (mẫu nhấn + vector vui 0,45 / giận 0,1 / ngạc nhiên 0,25: đo A/B trên 26 cụm khuyến mại
# cho cao độ +2 bán cung, độ to +1 dB so với phần kể) và độ to khi ghép. Không đổi tốc độ: duration_factor của
# S2M kéo giãn âm làm chữ nhoè và nhịp lệch giữa hai cụm liền nhau (người nghe đánh giá ngày 15/12/2026).
DEFAULT_STYLES: dict[str, StyleSpec] = {
    "normal": StyleSpec(),
    "promo": StyleSpec(emotion="promo", emotion_alpha=1.0, emotion_vector=(0.45, 0.1, 0, 0, 0, 0, 0.25, 0),
                       gain_db=1.5),
    "heading": StyleSpec(emotion="promo", emotion_alpha=0.8, emotion_vector=(0.35, 0, 0, 0, 0, 0, 0.15, 0),
                         gain_db=1.0),
}


@dataclass
class RenderConfig:
    ref_wav: Path                               # mẫu giọng (âm sắc)
    promo_wav: Path | None = None               # mẫu nhấn (cảm xúc khi đọc khuyến mại)
    styles: dict[str, StyleSpec] = field(default_factory=lambda: dict(DEFAULT_STYLES))
    target_rate: float | None = 4.4             # âm tiết/giây của câu kể (None: tốc độ tự nhiên của model)
    model_rate: float = 2.8                     # đoán ban đầu tốc độ tự nhiên ở speed 1 (indextts25_vi)
    rate_tolerance: float = 0.07
    speed_range: tuple[float, float] = (0.8, 2.0)
    # Cụm ngắn: model đọc riêng thì kéo dài (~2 âm tiết/s), ép về tốc độ đích phải nhanh gần 2 lần, S2M nén
    # mạnh nghe gấp và méo (đo 15/12/2026). Tới short_max_syllables âm tiết thì không ép nhanh quá
    # short_max_speed.
    short_max_syllables: int = 8
    short_max_speed: float = 1.35
    # Độ trôi chảy (fluency): sinh lại khi có chỗ ngừng >= fluency_gap_s không nằm ở dấu câu ("chần chờ ‖ gì",
    # "đổi ‖ quà"), hoặc model đọc kéo dài (tốc độ tự nhiên dưới fluency_min_rate âm tiết/giây); giữ lần có
    # điểm thấp nhất: âm tiết sai + fluency_gap_weight × giây ngừng sai chỗ + phạt đọc kéo dài.
    fluency: bool = True
    fluency_gap_s: float = 0.17          # ngắn hơn thường là lúc khép miệng của phụ âm cuối p, t, c, m, n
    fluency_min_rate: float = 2.6
    fluency_gap_weight: float = 5.0
    fluency_drawl_weight: float = 2.0
    seed: int = 1234
    max_attempts: int = 3                       # tổng số lần sinh một cụm khi nghe lại thấy sai
    retake_temperatures: tuple[float, ...] = (0.6, 0.5)
    loudness_lufs: float = -16.0
    true_peak_db: float = -1.5
    edge_keep_s: float = 0.10                   # giữ hơi và đuôi âm tự nhiên; cắt sát nghe cụt
    trim_top_db: float = 40.0
    fade_s: float = 0.02


@dataclass
class ChunkResult:
    index: int
    text: str
    tts_text: str
    style: str
    wav: str
    duration: float
    pause_after_ms: int
    attempts: int = 1
    cer: float | None = None
    syllable_errors: int | None = None
    syllables: int | None = None
    asr_text: str | None = None
    pace_reason: str = ""
    speed: float = 1.0
    rate: float | None = None
    target_rate: float | None = None
    start: float = 0.0
    end: float = 0.0


def _digest(path: Path | None) -> str:
    if path is None:
        return "-"
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()[:16]


def chunk_key(chunk: Chunk, spec: StyleSpec, adapter_name: str, ref_sig: str, promo_sig: str,
              seed: int, target_rate: float | None = None, max_speed: float | None = None,
              fluency: bool = False) -> str:
    data: dict[str, Any] = {"t": chunk.tts_text, "s": asdict(spec), "a": adapter_name, "r": ref_sig,
                            "p": promo_sig if spec.emotion else "-", "seed": seed}
    if target_rate is not None:
        data["rate"] = round(target_rate, 3)
    if max_speed is not None:          # chỉ có khi trần khác speed_range: cụm thường giữ khoá (và cache) cũ
        data["max_speed"] = round(max_speed, 3)
    if fluency:                        # cách chọn lần sinh khác thì kết quả khác: không dùng lại cache cũ
        data["fluency"] = 1
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:20]


def trim_tight(wav: np.ndarray, sr: int, top_db: float, keep_s: float) -> np.ndarray:
    """Cắt lặng hai đầu theo khung 10 ms dưới (đỉnh - top_db), chừa keep_s."""
    if wav.size == 0:
        return wav
    hop = max(1, int(sr * 0.01))
    n = wav.size // hop
    if n == 0:
        return wav
    frames = wav[: n * hop].reshape(n, hop)
    rms = np.sqrt(np.mean(frames.astype(np.float64) ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(rms)
    active = np.where(db > db.max() - top_db)[0]
    if active.size == 0:
        return wav
    keep = int(sr * keep_s)
    a = max(0, active[0] * hop - keep)
    b = min(wav.size, (active[-1] + 1) * hop + keep)
    return wav[a:b]


def spoken_syllables(tts_text: str) -> int:
    """Số âm tiết đọc ra (sau normalize_vi: số thành chữ)."""
    from dubcore.tts.vi_normalize import normalize_vi
    from dubcore.voiceover.plan import count_syllables

    return max(1, count_syllables(normalize_vi(tts_text)))


def speech_rate(path: Path, syllables: int, top_db: float = 35.0) -> float:
    """Âm tiết/giây trên phần có tiếng (cắt lặng hai đầu, giữ chỗ ngừng bên trong)."""
    data, sr = read_wav(path, mono=True)
    core = trim_tight(np.asarray(data, dtype=np.float32), sr, top_db, 0.0)
    return syllables / max(core.size / sr, 0.05)


def _word_syllables(tts_text: str) -> list[tuple[str, int]]:
    """(chữ trong lời, số âm tiết đọc ra) theo thứ tự; số như "99" đọc thành nhiều âm tiết."""
    from dubcore.tts.vi_normalize import normalize_vi
    from dubcore.voiceover.plan import count_syllables

    return [(w, max(1, count_syllables(normalize_vi(w)))) for w in tts_text.split()]


def _peaks(y: np.ndarray, *, prominence: float, distance: int) -> np.ndarray:
    """Đỉnh cục bộ có độ nhô >= prominence (so với đáy cao hơn trong hai đáy hai bên, tới đỉnh cao hơn gần
    nhất) và cách nhau >= distance mẫu (giữ đỉnh cao hơn), như scipy.signal.find_peaks."""
    cand = [i for i in range(1, y.size - 1) if y[i] > y[i - 1] and y[i] >= y[i + 1]]
    keep: list[int] = []
    for i in cand:
        left = i
        while left > 0 and y[left - 1] <= y[i]:
            left -= 1
        right = i
        while right < y.size - 1 and y[right + 1] <= y[i]:
            right += 1
        base = max(y[left:i + 1].min(), y[i:right + 1].min())
        if y[i] - base >= prominence:
            keep.append(i)
    chosen: list[int] = []
    for i in sorted(keep, key=lambda k: -y[k]):
        if all(abs(i - j) >= distance for j in chosen):
            chosen.append(i)
    return np.array(sorted(chosen), dtype=int)


def pause_map(path: Path, tts_text: str, *, min_gap_s: float = 0.15,
              top_db: float = 35.0) -> list[dict[str, Any]]:
    """Các chỗ ngừng bên trong câu: {at (giây), len (giây), after (chữ đứng trước), punct (có dấu câu ở đó)}.

    Vị trí chữ ước lượng bằng cách đếm nhân âm tiết (đỉnh năng lượng cách nhau >= 80 ms) trước chỗ ngừng; mỗi
    âm tiết tiếng Việt có một nguyên âm làm nhân nên đếm đỉnh khớp hơn chia theo thời gian. Chỗ ngừng coi là ở
    dấu câu khi chữ ước lượng hoặc chữ trong khoảng ±2 chữ có dấu câu (đếm nhân lệch được 1–2 âm tiết);
    chữ cuối câu không tính: ngừng sau chữ cuối là âm thừa model kêu thêm."""
    data, sr = read_wav(path, mono=True)
    x = np.asarray(data, dtype=np.float64)
    hop = max(1, int(sr * 0.01))
    n = x.size // hop
    if n < 5:
        return []
    db = 20 * np.log10(np.sqrt(np.mean(x[: n * hop].reshape(n, hop) ** 2, axis=1)) + 1e-9)
    voiced = db > np.percentile(db, 95) - top_db
    idx = np.where(voiced)[0]
    if idx.size == 0:
        return []
    a, b = int(idx[0]), int(idx[-1])
    smooth = np.convolve(db, np.ones(5) / 5, mode="same")
    peaks = _peaks(np.where(voiced, smooth, smooth.min()), prominence=3.0, distance=8)
    words = _word_syllables(tts_text)
    ends = np.cumsum([k for _, k in words])           # âm tiết cuối của từng chữ (đếm từ 1)
    out: list[dict[str, Any]] = []
    i = a
    while i <= b:
        if voiced[i]:
            i += 1
            continue
        j = i
        while j <= b and not voiced[j]:
            j += 1
        if (j - i) * 0.01 >= min_gap_s and words:
            k = int(np.sum(peaks < i))                  # số âm tiết đã nói trước chỗ ngừng
            w = int(min(np.searchsorted(ends, max(k, 1)), len(words) - 1))
            near = [words[t][0] for t in range(w - 2, w + 3) if 0 <= t < len(words) - 1]
            punct = any(re.search(r"[,.!?…;:]$", t) for t in near)
            out.append({"at": round(i * 0.01, 2), "len": round((j - i) * 0.01, 2), "after": words[w][0],
                        "punct": punct})
        i = j
    return out


def _fade(wav: np.ndarray, sr: int, fade_s: float) -> np.ndarray:
    n = min(int(sr * fade_s), wav.size // 2)
    if n <= 1:
        return wav
    out = wav.copy()
    ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
    out[:n] *= ramp
    out[-n:] *= ramp[::-1]
    return out


class Renderer:
    """Giữ adapter (đã nạp) và giám khảo (tuỳ chọn) cho nhiều kịch bản liền nhau."""

    def __init__(self, adapter: Any, cfg: RenderConfig, *, verifier: Any | None = None,
                 cache_dir: Path, progress: Callable[[int, int, ChunkResult], None] | None = None) -> None:
        self.adapter = adapter
        self.cfg = cfg
        self.verifier = verifier
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.progress = progress
        self.ref_sig = _digest(cfg.ref_wav)
        self.promo_sig = _digest(cfg.promo_wav)
        self.voice = VoiceRef(wav_path=Path(cfg.ref_wav), lang="vi")
        self.model_rate = cfg.model_rate         # tốc độ tự nhiên ở speed 1, cập nhật theo các cụm đã sinh

    # ---- một cụm ----

    def _request(self, chunk: Chunk, spec: StyleSpec, out: Path, attempt: int,
                 speed: float = 1.0) -> TTSRequest:
        extra: dict[str, Any] = {}
        if spec.emotion == "promo" and self.cfg.promo_wav is not None and spec.emotion_alpha > 0:
            extra[EMOTION_REF_KEY] = str(self.cfg.promo_wav)
            extra[EMOTION_ALPHA_KEY] = spec.emotion_alpha
        if spec.emotion_vector:
            extra[EMOTION_VECTOR_KEY] = list(spec.emotion_vector)
        if attempt > 1 and self.cfg.retake_temperatures:
            temps = self.cfg.retake_temperatures
            extra[GENERATION_KEY] = {"temperature": temps[(attempt - 2) % len(temps)]}
        speed = speed * spec.speed
        control = DurationControl.SPEED if abs(speed - 1.0) > 1e-6 else DurationControl.NONE
        return TTSRequest(text=chunk.tts_text, out_path=out, lang="vi", ref=self.voice, control=control,
                          speed=speed, seed=self.cfg.seed + 7919 * (attempt - 1), extra=extra)

    def _max_speed(self, chunk: Chunk) -> float | None:
        """Trần speed riêng của cụm (cụm ngắn), None khi dùng trần chung speed_range."""
        hi = self.cfg.speed_range[1]
        if spoken_syllables(chunk.tts_text) <= self.cfg.short_max_syllables and self.cfg.short_max_speed < hi:
            return self.cfg.short_max_speed
        return None

    def _clamp(self, speed: float, hi: float | None = None) -> float:
        lo, top = self.cfg.speed_range
        top = min(top, hi) if hi is not None else top
        return round(min(top, max(lo, speed)), 4)

    def _synth_paced(self, chunk: Chunk, spec: StyleSpec, out: Path, attempt: int,
                     target: float | None) -> tuple[float, float | None]:
        """Sinh một lần theo tốc độ đích; lệch quá rate_tolerance thì sinh lại cùng seed với speed hiệu chỉnh.
        Trả (speed đã dùng, tốc độ đo được)."""
        if target is None:
            self.adapter.synthesize(self._request(chunk, spec, out, attempt))
            return 1.0, None
        syl = spoken_syllables(chunk.tts_text)
        hi = self._max_speed(chunk)
        speed = self._clamp(target / self.model_rate, hi)
        self.adapter.synthesize(self._request(chunk, spec, out, attempt, speed))
        rate = speech_rate(out, syl)
        if abs(rate / target - 1.0) > self.cfg.rate_tolerance:
            fixed = self._clamp(speed * target / rate, hi)
            if abs(fixed - speed) > 1e-3:
                speed = fixed
                self.adapter.synthesize(self._request(chunk, spec, out, attempt, speed))
                rate = speech_rate(out, syl)
        natural = rate / speed
        if syl >= 6:      # cụm rất ngắn đo kém tin cậy
            self.model_rate = 0.8 * self.model_rate + 0.2 * natural
        return speed, rate

    def _fluency(self, path: Path, chunk: Chunk, paced: tuple[float, float | None]) -> dict[str, Any] | None:
        """Chỗ ngừng sai chỗ và độ kéo dài của một lần sinh; None khi tắt."""
        if not self.cfg.fluency:
            return None
        gaps = pause_map(path, chunk.tts_text, min_gap_s=self.cfg.fluency_gap_s)
        bad = [g for g in gaps if not g["punct"]]
        speed, rate = paced
        natural = rate / speed if rate else None
        drawl = max(0.0, self.cfg.fluency_min_rate - natural) if natural else 0.0
        return {"bad_pauses": bad, "bad_pause_s": round(sum(g["len"] for g in bad), 2),
                "natural_rate": round(natural, 2) if natural else None,
                "ok": not bad and drawl == 0.0,
                "penalty": self.cfg.fluency_gap_weight * sum(g["len"] for g in bad)
                + self.cfg.fluency_drawl_weight * drawl}

    def synth_chunk(self, index: int, chunk: Chunk) -> ChunkResult:
        spec = self.cfg.styles.get(chunk.style, StyleSpec())
        target = self.cfg.target_rate * chunk.pace if self.cfg.target_rate else None
        key = chunk_key(chunk, spec, getattr(self.adapter, "name", type(self.adapter).__name__), self.ref_sig,
                        self.promo_sig, self.cfg.seed, target,
                        self._max_speed(chunk) if target is not None else None,
                        fluency=self.cfg.fluency)
        wav = self.cache_dir / f"{key}.wav"
        meta_path = self.cache_dir / f"{key}.json"
        if wav.is_file() and meta_path.is_file():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            return ChunkResult(index=index, text=chunk.text, tts_text=chunk.tts_text, style=chunk.style,
                               wav=str(wav), duration=float(meta["duration"]),
                               pause_after_ms=chunk.pause_after_ms, attempts=int(meta.get("attempts", 1)),
                               cer=meta.get("cer"), syllable_errors=meta.get("syllable_errors"),
                               syllables=meta.get("syllables"), asr_text=meta.get("asr_text"),
                               pace_reason=chunk.pace_reason, speed=float(meta.get("speed", 1.0)),
                               rate=meta.get("rate"), target_rate=meta.get("target_rate"))
        tries: list[tuple[Path, Any, dict[str, Any] | None]] = []
        paced: dict[Path, tuple[float, float | None]] = {}
        best: tuple[Path, Any] | None = None
        attempts = 0
        for attempt in range(1, max(1, self.cfg.max_attempts) + 1):
            attempts = attempt
            out = self.cache_dir / f"{key}.try{attempt}.wav"
            paced[out] = self._synth_paced(chunk, spec, out, attempt, target)
            check = None
            if self.verifier is not None and getattr(self.verifier, "active", False):
                checks = self.verifier.check([(out, chunk.tts_text)])
                check = checks[0] if checks else None
            flu = self._fluency(out, chunk, paced[out])
            tries.append((out, check, flu))
            words_ok = check is None or not self.verifier.needs_retake(check)
            if words_ok and (flu is None or flu["ok"]):
                best = (out, check, flu)
                break
        if best is None:
            def score(t: tuple[Path, Any, dict[str, Any] | None]) -> tuple[float, float]:
                errors = t[1].syllable_errors if t[1] is not None else 0
                return (errors + (t[2]["penalty"] if t[2] else 0.0), t[1].cer if t[1] is not None else 0.0)

            best = min(tries, key=score)
        path, check, flu = best
        os.replace(path, wav)
        for p, _, _ in tries:
            if p != path and p.exists():
                p.unlink()
        data, sr = read_wav(wav, mono=True)
        speed, rate = paced.get(path, (1.0, None))
        meta = {"text": chunk.tts_text, "style": chunk.style, "duration": round(data.size / sr, 3),
                "attempts": attempts, "speed": speed, "rate": round(rate, 3) if rate else None,
                "target_rate": round(target, 3) if target else None, "pace_reason": chunk.pace_reason}
        if flu is not None:
            meta["fluency"] = {k: flu[k] for k in ("bad_pauses", "bad_pause_s", "natural_rate", "ok")}
            meta["fluency_tries"] = [t[2]["bad_pause_s"] if t[2] else None for t in tries]
        if check is not None:
            meta.update(cer=round(check.cer, 4), syllable_errors=check.syllable_errors,
                        syllables=check.syllables, asr_text=check.asr_text)
        tmp = meta_path.with_suffix(".json.part")
        tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, meta_path)
        return ChunkResult(index=index, text=chunk.text, tts_text=chunk.tts_text, style=chunk.style,
                           wav=str(wav), duration=meta["duration"], pause_after_ms=chunk.pause_after_ms,
                           attempts=attempts,
                           cer=meta.get("cer"), syllable_errors=meta.get("syllable_errors"),
                           syllables=meta.get("syllables"), asr_text=meta.get("asr_text"),
                           pace_reason=chunk.pace_reason, speed=speed, rate=meta["rate"],
                           target_rate=meta["target_rate"])

    # ---- cả kịch bản ----

    def synth_all(self, chunks: Sequence[Chunk]) -> list[ChunkResult]:
        out: list[ChunkResult] = []
        for i, chunk in enumerate(chunks):
            t0 = time.monotonic()
            res = self.synth_chunk(i, chunk)
            out.append(res)
            if self.progress is not None:
                self.progress(i + 1, len(chunks), res)
            log.info("cụm %d/%d (%s, %.1fs, %.1fs sinh): %s", i + 1, len(chunks), chunk.style, res.duration,
                     time.monotonic() - t0, chunk.tts_text[:70])
        return out

    def assemble(self, results: Sequence[ChunkResult], out_base: Path, *, title: str = "",
                 extra_meta: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Ghép các cụm thành out_base.wav/.mp3/.json/.srt. Trả nội dung timeline."""
        cfg = self.cfg
        pieces: list[np.ndarray] = []
        t = 0.0
        for r in results:
            data, sr = read_wav(r.wav, mono=True)
            if sr != OUT_SR:
                raise ValueError(f"{r.wav}: sample rate {sr}, cần {OUT_SR}")
            data = trim_tight(data.astype(np.float32), sr, cfg.trim_top_db, cfg.edge_keep_s)
            gain = 10 ** (cfg.styles.get(r.style, StyleSpec()).gain_db / 20)
            data = _fade(data * gain, sr, cfg.fade_s)
            r.start = round(t, 3)
            pieces.append(data)
            t += data.size / sr
            r.end = round(t, 3)
            gap = np.zeros(int(sr * r.pause_after_ms / 1000), dtype=np.float32)
            pieces.append(gap)
            t += gap.size / sr
        mix = np.concatenate(pieces) if pieces else np.zeros(1, dtype=np.float32)
        peak = float(np.max(np.abs(mix))) or 1.0
        if peak > 0.99:
            mix = mix * (0.99 / peak)
        out_base.parent.mkdir(parents=True, exist_ok=True)
        raw = out_base.with_name(out_base.name + ".raw.wav")
        write_wav(raw, mix, OUT_SR, subtype="FLOAT")
        wav_out = out_base.with_suffix(".wav")
        mp3_out = out_base.with_suffix(".mp3")
        _loudnorm(raw, wav_out, cfg.loudness_lufs, cfg.true_peak_db)
        _ffmpeg(["-i", str(wav_out), "-codec:a", "libmp3lame", "-b:a", "192k", str(mp3_out)])
        raw.unlink(missing_ok=True)
        timeline = {"title": title, "duration": round(t, 3), "sample_rate": 44_100,
                    "chunks": [asdict(r) for r in results], **dict(extra_meta or {})}
        for c in timeline["chunks"]:
            c["wav"] = Path(c["wav"]).name
        js = out_base.with_suffix(".json")
        js.write_text(json.dumps(timeline, ensure_ascii=False, indent=1), encoding="utf-8")
        out_base.with_suffix(".srt").write_text(_srt(results), encoding="utf-8")
        return timeline


def _ffmpeg(args: Sequence[str]) -> None:
    exe = shutil.which("ffmpeg") or "ffmpeg"
    subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def _loudnorm(src: Path, dst: Path, lufs: float, tp: float) -> None:
    """Chuẩn hoá độ to hai lượt (đo rồi áp tuyến tính), xuất WAV 44,1 kHz 16-bit."""
    exe = shutil.which("ffmpeg") or "ffmpeg"
    flt = f"loudnorm=I={lufs}:TP={tp}:LRA=11"
    proc = subprocess.run([exe, "-hide_banner", "-nostats", "-i", str(src), "-af", flt + ":print_format=json",
                           "-f", "null", "-"], capture_output=True, text=True, check=True)
    txt = proc.stderr
    stats = json.loads(txt[txt.rindex("{"): txt.rindex("}") + 1])
    flt2 = (f"{flt}:measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
            f"measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
            f"offset={stats['target_offset']}:linear=true")
    _ffmpeg(["-i", str(src), "-af", flt2, "-ar", "44100", "-ac", "1", "-c:a", "pcm_s16le", str(dst)])


def _ts(sec: float) -> str:
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _srt(results: Sequence[ChunkResult]) -> str:
    lines: list[str] = []
    for i, r in enumerate(results, 1):
        lines += [str(i), f"{_ts(r.start)} --> {_ts(r.end)}", r.text, ""]
    return "\n".join(lines)


__all__ = ["ChunkResult", "DEFAULT_STYLES", "RenderConfig", "Renderer", "StyleSpec", "chunk_key",
           "trim_tight"]
