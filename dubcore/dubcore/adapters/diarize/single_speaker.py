"""Adapter single_speaker của khâu diarize: coi cả video chỉ có một người nói (venv core, không cần GPU).

Không phải model: trả một lượt nói phủ cả audio, nên khâu diarize gán SPK_0 cho mọi câu rồi vẫn cắt mẫu
refs/SPK_0.wav (bằng ffmpeg, dubcore.audio.refs) và ghép ref_text từ lời của các câu được chọn. Dùng khi
options.diarize.enabled=false (khối stages.diarize.disabled, registry.resolve_stage tự chọn), trong profile
cpu_debug, và tạm thời khi chưa tải được model gated của pyannote. Không cần HF_TOKEN.
"""

from __future__ import annotations

from pathlib import Path

from dubcore.core.audio_utils import audio_info
from dubcore.core.interfaces import (
    AdapterBase,
    AdapterError,
    Capabilities,
    ProgressFn,
    SpeakerTurn,
    Stage,
)
from dubcore.core.registry import register

LABEL = "SPK_0"


@register(Stage.DIARIZE, "single_speaker", venv="core")
class SingleSpeaker(AdapterBase):
    """Một người nói duy nhất cho cả video."""

    def __init__(self, ref_min_s: float = 4.0, ref_max_s: float = 10.0) -> None:
        if not 0 < ref_min_s <= ref_max_s:
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"single_speaker: cần 0 < ref_min_s <= ref_max_s ({ref_min_s}, {ref_max_s})")
        self.ref_min_s = float(ref_min_s)     # khâu diarize đọc từ params để cắt mẫu giọng
        self.ref_max_s = float(ref_max_s)
        self.capabilities = Capabilities(
            languages=frozenset({"en", "zh"}), sample_rate=None, vram_gb=0.0, needs_gpu=False,
            license="Mã của nhóm; ffmpeg LGPL hoặc GPL tuỳ bản build",
            notes="Gán SPK_0 cho mọi câu; mẫu giọng ghép từ các câu dài, năng lượng ổn định.")
        self._loaded = False

    def load(self) -> None:
        self._loaded = True

    def unload(self) -> None:
        self._loaded = False

    def diarize(self, audio: Path, min_speakers: int | None, max_speakers: int | None,
                progress: ProgressFn) -> list[SpeakerTurn]:
        duration = audio_info(audio).duration
        progress(1.0, "Chế độ một người nói: mọi câu thuộc một nhân vật")
        return [SpeakerTurn(start=0.0, end=duration, label=LABEL)] if duration > 0 else []


__all__ = ["SingleSpeaker"]
