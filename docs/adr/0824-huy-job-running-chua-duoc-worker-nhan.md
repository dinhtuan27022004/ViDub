# 0824. Huỷ job running khi khâu chưa được worker nhận, và khâu xong sau khi đã yêu cầu huỷ

- Trạng thái: chấp nhận
- Phạm vi: server/app/core/orchestrator.py (request_cancel, on_stage_finished, advance_job)

## Bối cảnh

Hợp đồng: job running thì cancel trả 202 và runner dừng tiến trình con. Nhưng job running có thể có khâu
hiện tại còn pending (task Celery chưa được worker nhận, hoặc GPU_MODE=batch chờ chạy theo lô); runner bỏ qua
task khi thấy cancel_requested, nên job sẽ kẹt ở running mãi.

## Quyết định

- Khâu hiện tại đang running trong tiến trình con: 202 như Hợp đồng.
- Khâu hiện tại chưa chạy: gỡ task Celery, tăng attempt của khâu (task cũ nếu còn sẽ không khớp), huỷ ngay như
  job queued và trả 200 kèm billing, rồi chuyển lượt cho job kế.
- Khâu xong (thoát mã 0) khi job đã có cancel_requested: kết quả khâu vẫn nhập, khâu done, job chuyển
  cancelled (khoản giữ chốt như huỷ).

## Hệ quả

Web xử lý cancel như nhau với 200 và 202 (cả hai đều có status trong body).
