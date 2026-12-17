# 0201. Cột bổ sung so với mục Cơ sở dữ liệu để khớp Hợp đồng API và job.json

- Trạng thái: chấp nhận
- Phạm vi: server/app/db/models.py, server/alembic/versions/0001_gd1.py, 0002_gd2.py

## Bối cảnh

PostgreSQL là nguồn đúng; runner xuất CSDL ra job.json trước khâu khi có chỉnh sửa. Một số trường mà Hợp
đồng API trả về hoặc job.json cần giữ qua vòng xuất/nhập lại không có cột trong mục Cơ sở dữ liệu. Thiếu cột
thì lần xuất sau làm mất dữ liệu (ví dụ ref_text làm f5tts_vi báo REF_TEXT_REQUIRED, pre_speed làm mix tính
sai atempo). Ngoài ra ví dụ GET /eval/mos/sets có `min_raters: null`, trái với `min_respondents NOT NULL`.

## Quyết định

Thêm (theo thứ tự ưu tiên của conventions: Hợp đồng API đứng trên Thiết kế hệ thống):

- `voices.ref_text` TEXT NULL: "Lời của đoạn mẫu" của API voices, cần cho adapter needs_ref_text.
- `speakers.ref_text`, `speakers.ref_lang` TEXT NULL, `speakers.gender` TEXT NULL CHECK (male, female): đầu ra
  của diarize (Giao diện nội bộ); gender chỉ là gợi ý cho address_suggest, API không trả.
- `segments.vi_matrix_version` INT NULL: `translation.matrix_version` của job.json.
- `segments.tts_adapter`, `tts_pre_speed`, `tts_overflow_sec`, `tts_meta` JSONB: khối tts của job.json
  (mix đọc adapter và pre_speed, API gắn flags.too_long theo overflow_sec; strategy, attempts, ref, stretch...
  nằm trong tts_meta).
- `job_address_matrix.suggested_self_terms` JSONB NOT NULL DEFAULT '{}': GET address-matrix trả trường này và
  confirm lại phải giữ tự xưng đã sửa tay.
- `jobs.run_params` JSONB NULL: khối `run` (from_stage, only_stale, keep_manual_edits) của lượt hiện tại để
  runner ghi ra job.json khi khâu thật sự chạy.
- `orders.code` TEXT NOT NULL UNIQUE DEFAULT 'GD-' || nextval('order_code_seq') (bắt đầu 10001): mã đơn GD-10567
  của API; số hoá đơn `invoice_no` dùng cùng số (HĐ-10567).
- `mos_sets.main` BOOLEAN NOT NULL DEFAULT false (API trả `main`); `mos_sets.min_respondents`,
  `target_respondents` cho phép NULL (bộ thử nghiệm).
- `auth_tokens.created_at` và DEFAULT now() cho mọi cột created_at/updated_at/computed_at NOT NULL.
- Chỉ mục phụ cho truy vấn thường gặp: voices(owner_id), tasks(job_id, status), tasks(owner_id),
  tasks(status, created_at), job_events(job_id, id), mos_items(set_id), mos_sessions(set_id),
  mos_ratings(item_id), credit_holds(user_id, status), orders(user_id, created_at), orders(created_at),
  auth_tokens(user_id, purpose).
- Ràng buộc NOT NULL cho các cột chụp lúc tạo đơn (pack_name, credits, amount_vnd, method, status, expires_at)
  mà kế hoạch không ghi rõ.

## Hệ quả

Phần đồng bộ job.json (jobfile_sync) ánh xạ các cột trên; khối tts lạ của job.json đi vào tts_meta.
