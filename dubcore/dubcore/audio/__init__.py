"""Khâu âm thanh (extract, separate, asr, diarize) và tiện ích audio dùng chung.

Hàm khâu ở module con: dubcore.audio.extract.run, .separate.run, .asr.run, .diarize.run
(run(job_dir, cfg, progress) -> None). Tiện ích đo và xử lý WAV re-export từ dubcore.core.audio_utils
để code khung (``from dubcore.audio import speech_span``) chạy nguyên văn.

Hàm chung theo mục "Giao diện nội bộ giữa các module" (nạp lười khi dùng tới, để import dubcore.audio vẫn
nhẹ): run_asr (dubcore.audio.asr), run_diarization (dubcore.audio.diarize), extract_ref_samples
(dubcore.audio.refs).
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

from dubcore.core.audio_utils import (
    FRAME_S,
    HOP_S,
    SILENT_PEAK,
    AudioInfo,
    audio_duration,
    audio_info,
    cut_wav,
    ensure_wav_format,
    estimate_speech_seconds,
    read_wav,
    resample_wav,
    speech_bounds,
    speech_span,
    to_mono,
    trim_silence,
    write_wav,
)

if TYPE_CHECKING:  # pragma: no cover - chỉ cho bộ kiểm kiểu
    from dubcore.audio.asr import run_asr
    from dubcore.audio.diarize import run_diarization
    from dubcore.audio.refs import extract_ref_samples

_LAZY: dict[str, tuple[str, str]] = {
    "run_asr": ("dubcore.audio.asr", "run_asr"),
    "run_diarization": ("dubcore.audio.diarize", "run_diarization"),
    "extract_ref_samples": ("dubcore.audio.refs", "extract_ref_samples"),
}


def __getattr__(name: str) -> Any:
    target = _LAZY.get(name)
    if target is None:
        raise AttributeError(f"module 'dubcore.audio' has no attribute {name!r}")
    value = getattr(importlib.import_module(target[0]), target[1])
    globals()[name] = value
    return value


__all__ = [
    "FRAME_S", "HOP_S", "SILENT_PEAK", "AudioInfo", "audio_duration", "audio_info", "cut_wav",
    "ensure_wav_format", "estimate_speech_seconds", "extract_ref_samples", "read_wav", "resample_wav",
    "run_asr", "run_diarization", "speech_bounds", "speech_span", "to_mono", "trim_silence", "write_wav",
]
