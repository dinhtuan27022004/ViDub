"""dubcore: lõi pipeline lồng tiếng Việt cho phim tiếng Anh và tiếng Trung (đồ án ViDub).

Bảy khâu extract -> separate -> asr -> diarize -> translate -> tts -> mix trao đổi qua job.json; mỗi khâu
gọi một adapter chọn bằng configs/pipeline.yaml và chạy trong tiến trình con ``python -m dubcore.run``
bằng python của venv thuộc adapter. Module chuẩn ở ``dubcore.core`` (docs/dev/conventions.md mục 2);
``dubcore.types``, ``dubcore.registry``, ``dubcore.duration`` là bí danh để code khung chạy nguyên văn.
Import gói này không nạp thư viện nặng.
"""

from __future__ import annotations

__version__ = "0.1.0"
