"""Adapter giả của khâu diarize cho profile dev (CI, test, laptop không GPU), venv core.

Tìm vùng có tiếng theo năng lượng (dubcore.audio.vad), gộp các vùng cách nhau dưới long_gap_s giây thành
một lượt nói, rồi đổi người nói ở mỗi khoảng lặng dài: lượt thứ k thuộc người k mod n, với n = num_speakers
kẹp trong [min_speakers, max_speakers]. Tất định, các lượt không chồng nhau (như chế độ exclusive).
"""

from __future__ import annotations

from pathlib import Path

from dubcore.audio.vad import energy_regions, hop_energies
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


def speaker_count(default: int, min_speakers: int | None, max_speakers: int | None) -> int:
    n = max(1, int(default))
    if min_speakers is not None:
        n = max(n, int(min_speakers))
    if max_speakers is not None:
        n = min(n, int(max_speakers))
    return max(1, n)


@register(Stage.DIARIZE, "mock", venv="core")
class MockDiarizer(AdapterBase):
    """Đổi người nói ở mỗi khoảng lặng dài hơn long_gap_s."""

    def __init__(self, num_speakers: int = 2, long_gap_s: float = 1.0, top_db: float = 30.0,
                 floor_db: float = -45.0, min_speech_s: float = 0.3, min_gap_s: float = 0.35,
                 ref_min_s: float = 4.0, ref_max_s: float = 10.0) -> None:
        if num_speakers < 1 or long_gap_s < 0 or not 0 < ref_min_s <= ref_max_s:
            raise AdapterError("INVALID_ADAPTER_PARAMS", "mock diarize: tham số không hợp lệ")
        self.num_speakers = int(num_speakers)
        self.long_gap_s = float(long_gap_s)
        self.top_db = float(top_db)
        self.floor_db = float(floor_db)
        self.min_speech_s = float(min_speech_s)
        self.min_gap_s = float(min_gap_s)
        self.ref_min_s = float(ref_min_s)
        self.ref_max_s = float(ref_max_s)
        self.capabilities = Capabilities(
            languages=frozenset({"en", "zh"}), sample_rate=None, vram_gb=0.0, needs_gpu=False,
            license="MIT (mã của nhóm)",
            notes="Adapter giả của profile dev: đổi người nói ở mỗi khoảng lặng dài.")
        self._loaded = False

    def load(self) -> None:
        self._loaded = True

    def unload(self) -> None:
        self._loaded = False

    def diarize(self, audio: Path, min_speakers: int | None, max_speakers: int | None,
                progress: ProgressFn) -> list[SpeakerTurn]:
        if not self._loaded:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        duration = audio_info(audio).duration
        energies, hop = hop_energies(audio)
        regions = energy_regions(energies, hop, top_db=self.top_db, floor_db=self.floor_db,
                                 min_speech_s=self.min_speech_s, min_gap_s=self.min_gap_s,
                                 max_region_s=max(duration, 1.0) + 1.0)
        groups: list[list[float]] = []
        for r in regions:
            if groups and r.start - groups[-1][1] < self.long_gap_s:
                groups[-1][1] = r.end
            else:
                groups.append([r.start, r.end])
        n = speaker_count(self.num_speakers, min_speakers, max_speakers)
        turns = [SpeakerTurn(start=a, end=min(b, duration), label=f"SPEAKER_{k % n:02d}")
                 for k, (a, b) in enumerate(groups) if min(b, duration) > a]
        progress(1.0, f"Đã nhận ra {min(n, len(turns))} người nói")
        return turns


__all__ = ["MockDiarizer", "speaker_count"]
