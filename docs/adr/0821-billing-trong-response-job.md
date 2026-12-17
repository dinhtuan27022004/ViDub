# 0821. Cách suy billing của lượt hiện tại trong JobDetail, JobListItem, CancelResponse, RerunResponse

- Trạng thái: chấp nhận
- Phạm vi: server/app/core/job_views.py

## Bối cảnh

billing {kind, status, credits, run_no, hold_id} là "credit của lượt hiện tại", nhưng job chờ duyệt rerun lại
dùng lại khoản giữ đang mở (khoản có run_no cũ, vì UNIQUE(job_id, run_no)), và lượt miễn phí không có khoản giữ.

## Quyết định

- billing_kind null (job cũ trước khi bật sổ) -> billing null.
- billing_kind exempt -> {kind exempt, status exempt, credits 0, run_no = jobs.run_no, hold_id null}.
- Có khoản đang held của job -> khoản đó (status held, credits = amount, run_no và hold_id của khoản).
- Không có khoản held -> khoản có run_no = jobs.run_no (charged hoặc released).
- Không có khoản nào cho lượt -> {kind, status free, credits 0, run_no = jobs.run_no, hold_id null}.
- credits_spent là tổng amount các khoản charged của video.
- Lượt reuse_hold (rerun khi job còn khoản giữ) giữ nguyên billing_kind cũ.

## Hệ quả

Trang Tiến độ đọc được "6 credit đã được hoàn lại" từ billing.status released sau huỷ hoặc lỗi.
