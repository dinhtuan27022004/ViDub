# 0866. Chi tiết dọn dẹp (POST /system/cleanup)

- Trạng thái: chấp nhận
- Phạm vi: server/app/core/cleanup.py, server/app/routers/system.py

## Quyết định

- Lượt output "mới nhất" là run_no lớn nhất trong hợp của thư mục `output/r{n}` và dòng outputs; các lượt khác
  bị xoá thư mục và dòng outputs (job_metrics giữ nguyên để còn số liệu đánh giá).
- Khi dọn sâu, `tts/tmp` nằm trong `tts` nên chỉ tính một lần. Job đã archived không bị xét khi archive=true;
  với archive=false vẫn được dọn phần nông còn lại.
- `jobs` đếm job có ít nhất một thành phần bị (sẽ bị) xoá hoặc vừa (sẽ) được lưu trữ; freed_bytes tính trước khi
  xoá.
- Dọn thật khoá dòng jobs bằng FOR NO KEY UPDATE SKIP LOCKED (job đang bị thao tác khác khoá thì bỏ qua lượt này),
  xoá file rồi đổi CSDL trong cùng transaction, ghi admin_audit_log system.cleanup (người làm là quản trị viên
  hoặc tài khoản hệ thống khi gọi bằng X-API-Key); không có actor_id (script) thì không ghi nhật ký.
- older_than_days < 1 ở tầng dịch vụ cũng là ValueError, router trả 400 VALIDATION_ERROR.
