"""Thư viện giọng (Hợp đồng API, Giọng đọc).

- `app.voices.sample`: chuẩn hoá mẫu giọng tải lên bằng ffmpeg (WAV mono 24 kHz, bỏ lặng đầu cuối, cắt 10 giây
  khi không có lời mẫu) và kiểm độ dài, độ im lặng.
- `app.voices.service`: đổi dòng voices sang `VoiceOut`, liệt kê nhân vật đang gán giọng, gỡ giọng khỏi
  nhân vật khi xoá (force=true).
"""

from __future__ import annotations
