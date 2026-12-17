"""TTS giả của profile dev (CI, test, laptop không GPU): adapter "mock" của khâu tts, venv core.

Không có model: sinh một tiếng "giả giọng" (hoạ âm có đường bao theo âm tiết) với lặng đầu và cuối, tất định
theo (văn bản, seed, mẫu giọng). Độ dài phần có tiếng, đo bằng speech_span, xấp xỉ:
- control none: số âm tiết × sec_per_syllable + nghỉ ở dấu câu giữa câu, nhân hệ số dao động nhỏ theo seed;
- speed: như trên chia cho speed (speed > 1 là nhanh hơn);
- total_duration: đúng target_duration (sai số dưới 1 khung đo).
Cao độ suy từ nội dung file mẫu giọng (mỗi giọng một cao độ). Capabilities: clone, clone_per_line, điều khiển
none/speed/total_duration, speed_range 0,5..2,0, 24 kHz mono.
"""

from __future__ import annotations

import functools
import math
import re
import zlib
from pathlib import Path

import numpy as np

from dubcore.core.audio_utils import FRAME_S, speech_bounds, write_wav
from dubcore.core.interfaces import (
    AdapterBase,
    AdapterError,
    Stage,
    TTSCapabilities,
    TTSRequest,
    TTSResult,
)
from dubcore.core.interfaces import DurationControl as DC
from dubcore.core.registry import register
from dubcore.tts.vi_normalize import normalize_vi

_WORDS = re.compile(r"\w+", re.UNICODE)
_PAUSE = re.compile(r"[,;:.!?…]+")
MIN_SPEECH_S = 0.12


def _syllables_and_pauses(text: str) -> tuple[int, int]:
    t = normalize_vi(text)
    return len(_WORDS.findall(t)), len(_PAUSE.findall(t.rstrip(" .!?…")))


def _voice_f0(ref_path: Path | None) -> float:
    """Cao độ 100..240 Hz suy từ 64 KB đầu của file mẫu (không có mẫu thì 180 Hz)."""
    if ref_path is None:
        return 180.0
    with open(ref_path, "rb") as f:
        head = f.read(65536)
    return 100.0 + float(zlib.crc32(head) % 141)


def _render(n_samples: int, sr: int, f0: float, syllables: int, phase: float) -> np.ndarray:
    """Phần có tiếng: 3 hoạ âm, đường bao 0,55..1 theo nhịp âm tiết (không tụt dưới -40 dB so với đỉnh)."""
    t = np.arange(n_samples, dtype=np.float64) / sr
    dur = max(n_samples / sr, 1e-3)
    rate = max(1, syllables) / dur
    env = 0.55 + 0.45 * np.abs(np.sin(math.pi * rate * t + phase))
    vibrato = 1.0 + 0.01 * np.sin(2 * math.pi * 5.0 * t)
    base = 2 * math.pi * f0 * np.cumsum(vibrato) / sr
    sig = np.sin(base) + 0.5 * np.sin(2 * base + phase) + 0.25 * np.sin(3 * base + 2 * phase)
    out = 0.35 * env * sig
    fade = min(int(0.005 * sr), n_samples // 2)
    if fade > 0:
        ramp = np.linspace(0.2, 1.0, fade)
        out[:fade] *= ramp
        out[-fade:] *= ramp[::-1]
    return out.astype(np.float32)


@functools.lru_cache(maxsize=8)
def _span_bias(sr: int) -> int:
    """Số mẫu speech_span đo dư so với phần có tiếng thật (khung 25 ms, bước 10 ms), để bù khi sinh."""
    n = sr  # 1 giây
    lead = np.zeros(int(0.2 * sr), np.float32)
    wav = np.concatenate([lead, _render(n, sr, 160.0, 4, 0.3), lead])
    start, end = speech_bounds(wav, sr, 40.0)
    return max(0, (end - start) - n)


@register(Stage.TTS, "mock", venv="core")
class MockTTS(AdapterBase):
    """TTS giả tất định (profile dev). Tham số đều có mặc định nên profile dev tạo bằng params {}."""

    def __init__(self, sample_rate: int = 24_000, sec_per_syllable: float = 0.22, pause_s: float = 0.15,
                 lead_s: float = 0.12, tail_s: float = 0.18, jitter: float = 0.04) -> None:
        if sample_rate < 8000 or sec_per_syllable <= 0 or not 0 <= jitter < 0.5:
            raise AdapterError("INVALID_ADAPTER_PARAMS", "tham số của tts.mock không hợp lệ")
        self.sample_rate = int(sample_rate)
        self.sec_per_syllable = float(sec_per_syllable)
        self.pause_s = float(pause_s)
        self.lead_s = float(lead_s)
        self.tail_s = float(tail_s)
        self.jitter = float(jitter)
        self.capabilities = TTSCapabilities(
            languages=frozenset({"vi"}), sample_rate=self.sample_rate, vram_gb=0.0, needs_gpu=False,
            license="MIT",
            notes="Adapter giả của profile dev: tiếng hoạ âm theo số âm tiết, không cần model.",
            clone=True, clone_per_line=True, needs_ref_text=False,
            duration_controls=frozenset({DC.NONE, DC.SPEED, DC.TOTAL_DURATION}), speed_range=(0.5, 2.0),
            duration_embedding=False, max_ref_seconds=15.0, seed_deterministic=True)
        self._loaded = False

    def load(self) -> None:
        self._loaded = True

    def unload(self) -> None:
        self._loaded = False

    def natural_seconds(self, text: str, seed: int | None = None) -> float:
        """Thời lượng nói tự nhiên (control none) của câu với seed này."""
        syllables, pauses = _syllables_and_pauses(text)
        base = syllables * self.sec_per_syllable + pauses * self.pause_s
        u = (zlib.crc32(f"{seed}|{normalize_vi(text)}".encode()) % 10_000) / 10_000.0
        return base * (1.0 + self.jitter * (2.0 * u - 1.0))

    def synthesize(self, req: TTSRequest) -> TTSResult:
        if not self._loaded:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        if req.lang not in self.capabilities.languages:
            raise AdapterError("LANGUAGE_NOT_SUPPORTED", req.lang)
        if req.control not in self.capabilities.duration_controls:
            raise AdapterError("DURATION_CONTROL_UNSUPPORTED", req.control.value)
        ref_path = Path(req.ref.wav_path) if req.ref is not None else None
        if ref_path is not None and not ref_path.is_file():
            raise AdapterError("TTS_FAILED", f"không đọc được mẫu giọng {ref_path}")
        syllables, _ = _syllables_and_pauses(req.text)
        if syllables == 0:
            raise AdapterError("EMPTY_AUDIO", f"không có chữ để đọc: {req.text[:60]!r}")
        natural = self.natural_seconds(req.text, req.seed)
        speed = 1.0
        if req.control is DC.SPEED:
            lo, hi = self.capabilities.speed_range or (0.5, 2.0)
            if not lo - 1e-9 <= req.speed <= hi + 1e-9:
                raise AdapterError("TTS_FAILED", f"speed {req.speed} ngoài khoảng {lo}..{hi}")
            speed = float(req.speed)
            speech = natural / speed
        elif req.control is DC.TOTAL_DURATION:
            if req.target_duration is None or req.target_duration <= 0:
                raise AdapterError("INVALID_TARGET_DURATION", str(req.target_duration))
            speech = float(req.target_duration)
        else:
            speech = natural
        speech = max(MIN_SPEECH_S, speech)
        sr = self.sample_rate
        n = max(int(FRAME_S * sr), int(round(speech * sr)) - _span_bias(sr))
        phase = (zlib.crc32(f"{req.seed}|{req.text}".encode()) % 628) / 100.0
        voiced = _render(n, sr, _voice_f0(ref_path), syllables, phase)
        wav = np.concatenate([np.zeros(int(self.lead_s * sr), np.float32), voiced,
                              np.zeros(int(self.tail_s * sr), np.float32)])
        write_wav(req.out_path, wav, sr)
        return TTSResult(
            wav_path=Path(req.out_path), duration=speech, sample_rate=sr, control=req.control, speed=speed,
            target_duration=req.target_duration, seed=req.seed,
            meta={"adapter": self.name, "syllables": syllables, "natural_s": round(natural, 3),
                  "ref_lang": req.ref.lang if req.ref is not None else None})


__all__ = ["MockTTS"]
