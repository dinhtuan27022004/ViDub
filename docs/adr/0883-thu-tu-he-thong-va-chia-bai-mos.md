# 0883. Thứ tự hệ thống, chia bài theo hình vuông Latin và xoá lượt trả lời MOS

- Trạng thái: chấp nhận
- Phạm vi: server/app/eval/mos.py, server/app/routers/eval.py, server/app/eval/delete_session.py,
  server/app/eval/close_set.py

## Bối cảnh

mos_sets không có cột items_per_session hay thứ tự hệ thống; mos_items không có cột thứ tự. Hợp đồng chỉ ghi
“mỗi phiên nhận 30 bài theo hình vuông Latin (mỗi câu một lần, mỗi hệ thống 5 bài)”.

## Quyết định

- Thứ tự hệ thống ở danh sách bộ, kết quả và CSV: human_ref trước, các hệ thống còn lại theo bảng chữ cái.
- Câu nguồn của bài là (src_job_id, src_seg_idx) khi có, ngược lại text_vi. items_per_session = số câu nguồn
  của bộ (build_mos_set bắt buộc --items-per-session bằng --sentences).
- Phiên thứ r (r = số phiên đã có của bộ, đếm khi đã khoá dòng mos_sets) cho câu thứ j hệ thống thứ (j + r) mod
  S; thiếu ô thì lấy hệ thống kế tiếp có bài; thứ tự trong phiên xáo bằng random.Random(secrets.randbits(64)).
  S phiên liên tiếp phủ mọi ô đúng một lần.
- ci95 = 1.96 × độ lệch chuẩn mẫu / √n, làm tròn 2 chữ số; n = 1 thì ci95 0; hệ thống chưa có phiếu: n 0 và các
  tiêu chí null. similarity của human_ref luôn null (điểm vẫn lưu nhưng không tính); sync null khi hệ thống không
  có điểm sync (không có bài kèm video).
- Nộp điểm cho bài không thuộc item_order của phiên (hoặc thuộc bộ khác) là 400 field ratings[i].item_id.
- Xoá lượt trả lời (API và script): khoá mos_sessions FOR UPDATE, đếm điểm, xoá (CASCADE mos_ratings), audit
  mos.response_delete với target là mã 5Q8W-2E3R, before {response_code, ratings_deleted}, không có
  target_user; script dùng actor là tài khoản hệ thống. Script nhận cả mos_xxxxxxxx lẫn mã.
- close_set đóng giữ closed_at cũ nếu đã đóng; --reopen xoá closed_at.

## Hệ quả

Phiên bị xoá làm số phiên giảm, nên phiên tạo sau dùng lại hàng Latin của phiên đã xoá (giữ cân bằng).
