# 0823. Một job running và thứ tự khoá trong orchestrator

- Trạng thái: chấp nhận
- Phạm vi: server/app/core/orchestrator.py

## Bối cảnh

"Mỗi lúc chỉ một job running" nhưng FOR UPDATE SKIP LOCKED trên job queued không ngăn hai transaction cùng
thấy pipeline rảnh rồi chạy hai job khác nhau. Giới hạn hàng đợi (5 hệ thống, 2 mỗi tài khoản) cũng có thể bị
hai request cùng lúc vượt qua.

## Quyết định

- dispatch_next giữ khoá tư vấn pg_advisory_xact_lock(72026100801) tới hết transaction trước khi kiểm "không
  có job running". advance_job, on_stage_finished, on_stage_cancelled, request_cancel và reconcile lấy khoá này
  TRƯỚC khi khoá dòng jobs, nên thứ tự khoá là: khoá điều phối, jobs, users.
- check_queue_capacity giữ khoá tư vấn 72026100802 tới hết transaction (tạo job, rerun, approve).
- Endpoint không gọi advance_job khi đang giữ khoá job: commit thay đổi trạng thái trước, rồi advance_job trong
  transaction mới.

## Hệ quả

Người gọi advance_job từ worker không được khoá dòng jobs trước khi gọi.
