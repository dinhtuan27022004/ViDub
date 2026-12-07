"""Giám khảo nghe lại giả của profile dev (CI, test, laptop không GPU): stages.tts.verify.judge = mock.

Không có model: bản chép là chính lời Việt của câu, trừ một phần file (tỉ lệ fail_rate) bị "đọc sai": chỉ giữ
một chữ trong ba chữ và thêm "ờ ờ ờ", CER vượt mọi ngưỡng hợp lý. File nào sai suy tất định từ crc32 nội dung
WAV, nên cùng audio thì cùng kết quả, còn lần sinh lại với seed khác (audio khác) có thể qua. fail_rate = 0
(mặc định của profile dev): mọi câu khớp lời, bước nghe lại vẫn chạy đủ (chép, đo CER, ghi seg.tts.verify).
"""

from __future__ import annotations

import zlib
from pathlib import Path
from typing import Sequence

from dubcore.core.interfaces import AdapterError
from dubcore.tts.verify import JudgeItem, cer_text

GARBLE_TAIL = "ờ ờ ờ"


def garble(text: str) -> str:
    """Bản chép "đọc sai" của một câu: một chữ trong ba chữ (đã chuẩn hoá) rồi tiếng ậm ừ."""
    words = cer_text(text).split()
    return " ".join([*words[::3], GARBLE_TAIL]).strip()


class MockJudge:
    """Giám khảo giả tất định theo nội dung file."""

    name = "mock"

    def __init__(self, fail_rate: float = 0.0) -> None:
        if not 0.0 <= float(fail_rate) <= 1.0:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"judge mock: fail_rate {fail_rate} (0–1)")
        self.fail_rate = float(fail_rate)
        self.device = "cpu"
        self.loaded = False
        self.calls: list[int] = []    # cỡ từng lô đã chép (test đọc)

    def load(self) -> None:
        self.loaded = True

    def unload(self) -> None:
        self.loaded = False

    def fails(self, wav_path: Path) -> bool:
        """File này có bị "đọc sai" không: crc32(nội dung) / 2^32 < fail_rate."""
        return zlib.crc32(Path(wav_path).read_bytes()) / 2**32 < self.fail_rate

    def transcribe(self, items: Sequence[JudgeItem]) -> list[str]:
        if not self.loaded:
            raise AdapterError("MODEL_NOT_LOADED", "judge mock: gọi load() trước")
        self.calls.append(len(items))
        return [garble(it.text) if self.fails(it.wav_path) else it.text for it in items]


__all__ = ["GARBLE_TAIL", "MockJudge", "garble"]
