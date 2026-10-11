"""Adapter giả của khâu separate cho profile dev (CI, test, laptop không GPU), venv core.

Tách theo dải tần, tất định: vocals là dải lời nói (mặc định 250-3800 Hz) lấy bằng bộ lọc FIR pha tuyến
tính (sinc cửa sổ Blackman, bù trễ nên không lệch pha), bgm là phần còn lại = gốc - vocals. Vì vậy
vocals + bgm dựng lại đúng bản gốc (chỉ sai số lượng tử) như contract test của khâu separate đòi hỏi, và
phần trong dải lời không rò sang bgm (bộ lọc IIR có lệch pha nên phép trừ sẽ để lại nhiều). Đọc, lọc và
ghi theo khối nên file dài không tốn bộ nhớ. Không phải model tách giọng: chỉ để chạy cả luồng mà không cần
GPU hay Demucs.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

import numpy as np
import soundfile as sf

from dubcore.core.audio_utils import audio_info
from dubcore.core.interfaces import (
    AdapterBase,
    AdapterError,
    Capabilities,
    ProgressFn,
    SeparationResult,
    Stage,
)
from dubcore.core.registry import register

log = logging.getLogger(__name__)

BLOCK_FRAMES = 1 << 18
COPY_FRAMES = 1 << 16


def bandpass_kernel(sr: int, low_hz: float, high_hz: float, taps: int = 2049) -> np.ndarray:
    """Nhân FIR thông dải pha tuyến tính (số mẫu lẻ): hiệu hai bộ thông thấp sinc nhân cửa sổ Blackman."""
    taps = taps | 1
    m = (taps - 1) // 2
    k = np.arange(taps) - m
    window = np.blackman(taps)

    def lowpass(fc: float) -> np.ndarray:
        x = 2.0 * fc / sr
        return x * np.sinc(x * k) * window

    return lowpass(high_hz) - lowpass(low_hz)


@register(Stage.SEPARATE, "mock", venv="core")
class MockSeparator(AdapterBase):
    """vocals = dải lời nói của audio vào; bgm = phần còn lại (cộng lại đúng bằng gốc)."""

    def __init__(self, low_hz: float = 250.0, high_hz: float = 3800.0, sample_rate: int = 44_100,
                 taps: int = 2049) -> None:
        if not 0 < low_hz < high_hz or sample_rate <= 0 or high_hz >= sample_rate / 2 or taps < 65:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"mock separate: low_hz={low_hz}, "
                               f"high_hz={high_hz}, sample_rate={sample_rate}, taps={taps}")
        self.low_hz = float(low_hz)
        self.high_hz = float(high_hz)
        self.sample_rate = int(sample_rate)
        self.taps = int(taps) | 1
        self.capabilities = Capabilities(
            languages=frozenset({"en", "zh"}), sample_rate=self.sample_rate, vram_gb=0.0, needs_gpu=False,
            license="MIT (mã của nhóm)",
            notes="Adapter giả của profile dev: tách theo dải tần, vocals + bgm bằng đúng bản gốc.")
        self._loaded = False
        self._kernel: np.ndarray | None = None

    def load(self) -> None:
        if self._kernel is None:
            self._kernel = bandpass_kernel(self.sample_rate, self.low_hz, self.high_hz, self.taps)
        self._loaded = True

    def unload(self) -> None:
        self._loaded = False
        self._kernel = None

    def separate(self, audio: Path, out_dir: Path, progress: ProgressFn) -> SeparationResult:
        if not self._loaded or self._kernel is None:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        audio, out_dir = Path(audio), Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        info = audio_info(audio)
        if info.samplerate != self.sample_rate:
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"mock separate cần audio {self.sample_rate} Hz, nhận {info.samplerate} Hz")
        vocals, bgm = out_dir / "vocals.wav", out_dir / "bgm.wav"
        vtmp, btmp = out_dir / "vocals.wav.float.part", out_dir / "bgm.wav.float.part"
        try:
            peaks = self._filter(audio, info.channels, info.frames, vtmp, btmp, progress)
            for tmp, final, peak in ((vtmp, vocals, peaks[0]), (btmp, bgm, peaks[1])):
                if peak <= 1.0:
                    _to_pcm16(tmp, final)
                else:   # phần dư vượt [-1, 1]: giữ float để vocals + bgm vẫn bằng gốc
                    os.replace(tmp, final)
        finally:
            vtmp.unlink(missing_ok=True)
            btmp.unlink(missing_ok=True)
        progress(1.0, "Đã tách lời khỏi nhạc nền")
        return SeparationResult(vocals=vocals, background=bgm)

    def _filter(self, audio: Path, channels: int, frames: int, vout_path: Path, bout_path: Path,
                progress: ProgressFn) -> tuple[float, float]:
        """Lọc theo khối (bù trễ (taps-1)/2 nên pha bằng 0) và ghi hai stem float; trả đỉnh của từng stem."""
        assert self._kernel is not None
        h = self._kernel
        m = (len(h) - 1) // 2
        nfft = 1 << int(np.ceil(np.log2(BLOCK_FRAMES + 2 * m + len(h) - 1)))
        hf = np.fft.rfft(h, nfft)
        vpeak = bpeak = 0.0
        with sf.SoundFile(str(audio)) as src, \
                sf.SoundFile(str(vout_path), "w", samplerate=self.sample_rate, channels=channels,
                             subtype="FLOAT", format="WAV") as vout, \
                sf.SoundFile(str(bout_path), "w", samplerate=self.sample_rate, channels=channels,
                             subtype="FLOAT", format="WAV") as bout:
            for s in range(0, frames, BLOCK_FRAMES):
                e = min(frames, s + BLOCK_FRAMES)
                a, b = max(0, s - m), min(frames, e + m)
                src.seek(a)
                chunk = src.read(b - a, dtype="float64", always_2d=True)
                padded = np.zeros((e - s + 2 * m, channels))
                offset = a - (s - m)
                padded[offset:offset + len(chunk)] = chunk
                z = np.fft.irfft(np.fft.rfft(padded, nfft, axis=0) * hf[:, None], nfft, axis=0)
                v = z[2 * m:2 * m + (e - s)]
                bg = padded[m:m + (e - s)] - v
                vout.write(v.astype(np.float32))
                bout.write(bg.astype(np.float32))
                if len(v):
                    vpeak = max(vpeak, float(np.max(np.abs(v))))
                    bpeak = max(bpeak, float(np.max(np.abs(bg))))
                progress(0.05 + 0.85 * e / max(1, frames), "Đang tách lời khỏi nhạc nền")
        return vpeak, bpeak


def _to_pcm16(src: Path, dst: Path) -> None:
    """Chép WAV float sang PCM16 theo khối, ghi nguyên tử."""
    part = dst.with_name(dst.name + ".part")
    try:
        with sf.SoundFile(str(src)) as f, sf.SoundFile(str(part), "w", samplerate=f.samplerate,
                                                       channels=f.channels, subtype="PCM_16",
                                                       format="WAV") as out:
            while True:
                block = f.read(COPY_FRAMES, dtype="float32", always_2d=True)
                if len(block) == 0:
                    break
                out.write(block)
        os.replace(part, dst)
    finally:
        part.unlink(missing_ok=True)


__all__ = ["MockSeparator", "bandpass_kernel"]
