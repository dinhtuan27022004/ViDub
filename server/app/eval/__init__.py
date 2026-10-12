"""Khảo sát MOS (Hợp đồng API, Eval MOS).

- `app.eval.mos`: logic dùng chung cho router eval (chia bài hình vuông Latin, tổng hợp điểm, xoá lượt).
- Script: `python -m app.eval.build_mos_set` (tạo bộ), `python -m app.eval.close_set` (đóng hoặc mở lại),
  `python -m app.eval.delete_session` (xoá một lượt trả lời khi không có web).
"""

from __future__ import annotations
