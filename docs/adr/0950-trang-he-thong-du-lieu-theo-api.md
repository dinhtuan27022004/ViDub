# 0950. Trang Hệ thống: dữ liệu theo API và các chỗ lệch prototype

- Trạng thái: chấp nhận
- Phạm vi: web/src/admin/pages/SystemPage.tsx, web/src/admin/components/System/*, web/src/api/adminSystem.ts

## Bối cảnh

Prototype System.dc.html có số liệu minh hoạ mà GET /system/status (ADR 0647) và GET /health không trả:
nhiệt độ GPU, lịch sử 12 lần đo mức bận, bộ nhớ chia theo từng tiến trình, số máy của mỗi loại worker, dung lượng
tổng của ổ (chỉ có `free_gb`), số chỗ trong hàng chờ, sự cố gần đây có giờ, kích thước từng phần khi dọn. Danh sách
"Bộ giọng và công cụ" cần adapter nào đã cài (`available`), nhưng GET /system/capabilities thuộc router người dùng
(`CurrentUser`): trình duyệt chỉ có `admin_session` thì nhận 401. Prototype báo "chậm" khi heartbeat trễ quá 10 giây
trong khi worker ghi heartbeat đúng mỗi 10 giây và trang hỏi mỗi 5 giây.

## Quyết định

- Tình trạng chung tính ở trình duyệt từ /health (checks) và /system/status (online, last_heartbeat, free_gb), chọn
  vấn đề nặng nhất theo thứ tự: kho dữ liệu hoặc hàng chờ lỗi, máy xử lý chính mất kết nối hoặc chưa từng báo cáo,
  máy việc nhẹ mất kết nối, máy xử lý chậm, máy việc nhẹ chậm, ổ sắp đầy (`checks.disk = low`, hoặc `free_gb < 50`
  khi chưa có /health). "Phản hồi chậm" khi heartbeat trễ quá 15 giây (10 giây chu kỳ + 5 giây chu kỳ hỏi), mất
  kết nối theo `online = false` của máy chủ (quá 30 giây).
- Mức bận: giữ 12 lần đo gần nhất ở trình duyệt (mỗi lần /system/status trả số mới); mở trang thì biểu đồ bắt đầu
  trống. Nhiệt độ: đọc `gpu.temperature_c` nếu máy chủ có gửi, chưa có thì ghi "Chưa có · Máy chưa gửi số đo nhiệt
  độ". Bộ nhớ chỉ có tổng dùng/tổng dung lượng; "Máy đang làm gì" ghi việc hiện tại (current_job_id, current_stage,
  tên video lấy từ queue.items).
- Máy chạy việc: ba loại Việc nhẹ, Việc nặng, Nghe thử (gpu_interactive chạy chung máy xử lý chính), không ghi số máy.
  "Đang chờ" của Việc nặng là số video queued, của Nghe thử là `tasks_queued`.
- Hàng chờ: thanh "Đang dùng X trên N chỗ" chỉ vẽ khi đọc được `limits.max_active_jobs` của capabilities; không có
  phần trăm tiến độ (queue.items không có).
- Bộ giọng và công cụ: gọi /system/capabilities với `skipAuthRedirect`; được thì liệt kê đủ adapter TTS và dịch với
  tên dễ hiểu (Giữ giọng nhân vật, Giọng đọc chuẩn...), chip khả năng suy từ clone, needs_ref_text, duration_modes,
  duration_factor_range, uses_context, respects_max_chars; 401 thì chỉ hiện bộ mặc định của TTS và dịch theo
  `models` kèm một dòng giải thích, không chuyển trang đăng nhập. Các bước khác (tách âm thanh, tách lời, chép lời,
  nhận nhân vật, ghép video) lấy từ `models`, trạng thái "Đang dùng".
- Ổ lưu trữ: hiện "X GB còn trống" và ngưỡng 50 GB, không có thanh phần trăm vì không biết dung lượng tổng.
- Sự cố gần đây: `incidents` của GET /admin/stats (video gặp sự cố trong 24 giờ), câu bằng lời theo mã lỗi như trang
  người dùng; không có giờ xảy ra. Phiên bản: `version` và `profile`, nút sao chép.
- Dọn video cũ: "Xem trước sẽ dọn gì" gửi hai lần dry_run (archive false và true) để biết số video, tổng dung lượng
  và phần lấy thêm khi Dọn sâu; danh sách phần sẽ xoá không có kích thước từng phần (API chỉ trả tổng
  `freed_bytes`). Đổi số ngày khi đang xem trước thì tự xem trước lại. Dung lượng ghi theo đơn vị 1024 như ADR 0308.

## Hệ quả

Khi máy chủ thêm `temperature_c`, dung lượng tổng của ổ hoặc cho admin_session đọc capabilities (hoặc đưa danh sách
adapter vào /system/status), trang hiện đủ như prototype mà không phải đổi bố cục.
