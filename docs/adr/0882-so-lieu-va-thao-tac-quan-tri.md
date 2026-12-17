# 0882. Số liệu Tổng quan, chi tiết người dùng và thao tác khoá, điều chỉnh

- Trạng thái: chấp nhận
- Phạm vi: server/app/admin/users.py, server/app/routers/admin/users.py

## Bối cảnh

GET /admin/stats chỉ có ví dụ và câu “credits_used là tổng credit_holds charged theo settled_at; doanh thu là đơn
succeeded trong tháng; tài khoản hệ thống và job exempt không vào số liệu”. Không định nghĩa users_total,
jobs_today, mốc thời gian của đơn và job lỗi, giới hạn incidents, câu tóm tắt khi hàng đợi trống.

## Quyết định

- Ngày, tuần (từ thứ Hai), tháng tính theo Asia/Ho_Chi_Minh. users_total, users_new_this_week chỉ đếm vai trò
  user (không gồm admin, tài khoản hệ thống). jobs_today theo created_at. credits_used_* là tổng amount của
  credit_holds charged theo settled_at (trừ tài khoản hệ thống). revenue_this_month_vnd là đơn đang succeeded
  theo paid_at (đơn đã refunded đổi trạng thái nên không tính). jobs_failed_24h theo finished_at (thiếu thì
  updated_at).
- queue đếm job queued, running, awaiting_speakers, awaiting_review (trừ job exempt, job của tài khoản hệ thống);
  summary “{running} video đang xử lý, {queued} video đang xếp hàng”, cả hai bằng 0 thì “Không có video nào đang
  xử lý hoặc xếp hàng”.
- recent_orders: 5 đơn mới nhất mọi trạng thái. incidents: tối đa 20 job failed trong 24 giờ, mới nhất trước;
  refunded_credits là khoản giữ của lượt hiện tại đã released với settled_reason failed; thiếu mã lỗi thì
  STAGE_FAILED.
- billing của recent_jobs và /admin/jobs: billing_kind exempt → status exempt; có khoản giữ của lượt hiện tại →
  kind theo billing_kind (thiếu thì theo purpose), status theo khoản giữ; không có khoản giữ mà có billing_kind →
  status free, credits 0; không có billing_kind → null. credits_spent là tổng khoản charged mọi lượt.
- lock.locked_at thiếu (khoá bằng script cũ) thì dùng created_at; locked_by null khi không còn người khoá.
- /admin/jobs liệt kê mọi job, kể cả job mẫu của tài khoản hệ thống (chỉ đọc).
- Ledger của tài khoản hệ thống là 404 USER_NOT_FOUND như chi tiết.
- Điều chỉnh credit: tài khoản đích là admin (kể cả chính mình) hoặc tài khoản hệ thống là 403; gửi lại cùng khoá
  không ghi thêm audit, response 201 kèm Idempotent-Replayed: true; audit credit.adjust before {balance}, after
  {balance, amount}, ledger_id, reason.
- Khoá: audit user.lock before/after {status, session_version}; mở khoá: before {status, locked_reason,
  locked_by}, after {status}, reason tuỳ chọn. Đã ở trạng thái đích thì trả trạng thái hiện tại, không audit.

## Hệ quả

Số trên trang Tổng quan khớp sổ credit và bảng đơn; tile “Người dùng” không gồm tài khoản quản trị.
