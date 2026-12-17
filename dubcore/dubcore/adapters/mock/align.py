"""Adapter giả của bước con align (khâu asr) cho profile dev, venv core.

Chia đều khoảng [start, end] của câu cho các từ (dubcore.audio.words.split_words: tiếng Anh theo khoảng
trắng, tiếng Trung theo từng chữ Hán), tất định, không đọc audio. Câu đã có words thì giữ nguyên.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from dubcore.audio.words import split_words
from dubcore.core.interfaces import (
    AdapterBase,
    AdapterError,
    Capabilities,
    ProgressFn,
    Segment,
    Stage,
    Word,
)
from dubcore.core.registry import register


def even_words(seg: Segment, language: str | None) -> list[Word]:
    """Các từ của câu với mốc chia đều trên [start, end]."""
    tokens = split_words(seg.text, language)
    if not tokens:
        return []
    step = (seg.end - seg.start) / len(tokens)
    return [Word(text=tok, start=seg.start + k * step, end=seg.start + (k + 1) * step, score=None)
            for k, tok in enumerate(tokens)]


@register(Stage.ALIGN, "mock", venv="core")
class MockAligner(AdapterBase):
    """Căn mốc giả: mỗi từ một khoảng bằng nhau trong câu."""

    def __init__(self) -> None:
        self.capabilities = Capabilities(
            languages=frozenset({"en", "zh"}), sample_rate=None, vram_gb=0.0, needs_gpu=False,
            license="MIT (mã của nhóm)", notes="Adapter giả của profile dev: chia đều thời gian cho các từ.")
        self._loaded = False

    def load(self) -> None:
        self._loaded = True

    def unload(self) -> None:
        self._loaded = False

    def align(self, audio: Path, segments: list[Segment], language: str,
              progress: ProgressFn) -> list[Segment]:
        if not self._loaded:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        if language not in self.capabilities.languages:   # mục Kiểm thử chung: ngôn ngữ ngoài languages
            raise AdapterError("LANGUAGE_NOT_SUPPORTED", f"mock align không căn mốc được {language}",
                               detected_lang=language)
        out: list[Segment] = []
        total = len(segments)
        for i, seg in enumerate(segments, start=1):
            out.append(seg if seg.words else replace(seg, words=even_words(seg, language)))
            progress(i / total, f"Đã căn mốc {i}/{total} câu")
        return out


__all__ = ["MockAligner", "even_words"]
