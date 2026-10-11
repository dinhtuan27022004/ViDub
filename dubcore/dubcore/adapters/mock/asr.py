"""Adapter giả của khâu asr cho profile dev (CI, test, laptop không GPU), venv core.

Tìm vùng có tiếng theo năng lượng (dubcore.audio.vad) rồi trả mỗi vùng một câu với lời giả tất định theo
ngôn ngữ nguồn: tiếng Anh khoảng words_per_second từ mỗi giây, tiếng Trung khoảng chars_per_second chữ mỗi
giây, chọn từ một kho từ cố định theo số thứ tự câu. asr_confidence tính theo độ to của câu so với câu to
nhất (câu nhỏ hơn 20 dB có độ tin cậy dưới 0,6). source_lang=auto thì "nhận ra" ngôn ngữ đặt ở tham số
language (mặc định en) với xác suất language_prob. Không có vùng nào có tiếng thì trả danh sách câu rỗng
để run_asr báo NO_SPEECH_DETECTED. Câu chưa có words: bước con align (mock) căn mốc từng từ.
"""

from __future__ import annotations

import logging
from pathlib import Path

from dubcore.audio.vad import Region, energy_regions, hop_energies
from dubcore.core.audio_utils import audio_info
from dubcore.core.interfaces import (
    AdapterBase,
    AdapterError,
    AsrResult,
    Capabilities,
    ProgressFn,
    Segment,
    Stage,
)
from dubcore.core.registry import register

log = logging.getLogger(__name__)

EN_WORDS = (
    "we", "need", "to", "leave", "before", "the", "storm", "arrives", "where", "did", "you", "put", "my",
    "keys", "tonight", "nobody", "knows", "what", "happened", "here", "I", "never", "said", "she", "took",
    "money", "listen", "this", "is", "our", "last", "chance", "come", "back", "tomorrow", "morning",
)
ZH_CHARS = "我们今天必须离开这里你怎么现在才来路上堵车了对不起下次一定早点出门别生气好不好他说过会回来的"
LANGUAGES = frozenset({"en", "zh"})


def placeholder_text(index: int, duration: float, language: str, words_per_second: float = 2.5,
                     chars_per_second: float = 4.0) -> str:
    """Lời giả tất định cho câu thứ index (từ 1) dài duration giây."""
    if language == "zh":
        n = max(2, round(duration * chars_per_second))
        start = (index * 7) % len(ZH_CHARS)
        chars = "".join(ZH_CHARS[(start + k) % len(ZH_CHARS)] for k in range(n))
        return chars + "。"
    n = max(1, round(duration * words_per_second))
    start = (index * 5) % len(EN_WORDS)
    words = [EN_WORDS[(start + k) % len(EN_WORDS)] for k in range(n)]
    text = " ".join(words)
    return text[:1].upper() + text[1:] + "."


def confidence_for(region: Region, loudest_db: float) -> float:
    """0,95 cho câu to nhất, giảm dần theo độ nhỏ tương đối (nhỏ hơn 20 dB thì 0,5)."""
    rel = 10 ** ((region.level_db - loudest_db) / 20.0)
    return round(max(0.3, min(0.95, 0.95 - 0.5 * (1.0 - rel))), 2)


@register(Stage.ASR, "mock", venv="core")
class MockASR(AdapterBase):
    """ASR giả theo năng lượng; lời là văn bản giữ chỗ tất định theo ngôn ngữ."""

    def __init__(self, language: str = "en", language_prob: float = 0.99, top_db: float = 30.0,
                 floor_db: float = -45.0, min_speech_s: float = 0.3, min_gap_s: float = 0.35,
                 max_segment_s: float = 12.0, words_per_second: float = 2.5,
                 chars_per_second: float = 4.0) -> None:
        if not 0.0 <= language_prob <= 1.0 or max_segment_s <= min_speech_s or words_per_second <= 0 \
                or chars_per_second <= 0:
            raise AdapterError("INVALID_ADAPTER_PARAMS", "mock asr: tham số không hợp lệ")
        self.language = str(language).lower()
        self.language_prob = float(language_prob)
        self.top_db = float(top_db)
        self.floor_db = float(floor_db)
        self.min_speech_s = float(min_speech_s)
        self.min_gap_s = float(min_gap_s)
        self.max_segment_s = float(max_segment_s)
        self.words_per_second = float(words_per_second)
        self.chars_per_second = float(chars_per_second)
        self.capabilities = Capabilities(
            languages=LANGUAGES, sample_rate=None, vram_gb=0.0, needs_gpu=False, license="MIT (mã của nhóm)",
            notes="Adapter giả của profile dev: câu theo vùng có tiếng, lời giữ chỗ tất định.")
        self._loaded = False

    def load(self) -> None:
        self._loaded = True

    def unload(self) -> None:
        self._loaded = False

    def transcribe(self, audio: Path, language: str | None, progress: ProgressFn) -> AsrResult:
        if not self._loaded:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        if language is not None and language not in LANGUAGES:
            raise AdapterError("LANGUAGE_NOT_SUPPORTED", f"mock asr không nhận dạng được {language}",
                               detected_lang=language)
        lang = language or self.language
        prob = 1.0 if language else self.language_prob
        duration = audio_info(audio).duration
        energies, hop = hop_energies(audio)
        regions = energy_regions(energies, hop, top_db=self.top_db, floor_db=self.floor_db,
                                 min_speech_s=self.min_speech_s, min_gap_s=self.min_gap_s,
                                 max_region_s=self.max_segment_s)
        loudest = max((r.level_db for r in regions), default=0.0)
        segments: list[Segment] = []
        for i, r in enumerate(regions, start=1):
            end = min(r.end, duration)
            if end - r.start < 0.01:
                continue
            text = placeholder_text(i, end - r.start, lang, self.words_per_second, self.chars_per_second)
            segments.append(Segment(id=i, start=r.start, end=end, text=text,
                                    asr_confidence=confidence_for(r, loudest)))
            progress(end / duration if duration else 1.0,
                     f"Đã nhận dạng {int(end)}/{int(round(duration))} giây âm thanh")
        progress(1.0, f"Đã nhận dạng {int(round(duration))}/{int(round(duration))} giây âm thanh")
        return AsrResult(segments=segments, language=lang, language_prob=prob)


__all__ = ["MockASR", "confidence_for", "placeholder_text"]
