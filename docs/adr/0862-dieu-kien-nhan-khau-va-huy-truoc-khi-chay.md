# 0862. Điều kiện runner nhận khâu và huỷ trước khi khâu bắt đầu

- Trạng thái: chấp nhận
- Phạm vi: server/app/worker/runner.py

## Bối cảnh

Runner bỏ qua task khi khâu không còn pending, attempt lệch hoặc job có cancel_requested. Nhưng nếu người dùng
huỷ một job running trong lúc khâu kế tiếp còn nằm trong hàng Celery (chưa có tiến trình con nào để kill), không
ai gọi on_stage_cancelled và job kẹt ở running với cancel_requested.

## Quyết định

- Runner chỉ nhận khâu khi job đang running, khâu pending, attempt khớp; ngoài ra bỏ qua không đổi gì.
- Job running có cancel_requested khi task tới lượt: runner không chạy tiến trình con mà gọi ngay
  `orchestrator.on_stage_cancelled(job_id, stage)` để job thành cancelled và hoàn credit như huỷ giữa chừng.
- Lỗi trước khi chạy tiến trình con cũng đi qua on_stage_finished(ok=False): không ghi được job.json là
  STAGE_FAILED; không dựng được lệnh (preset lạ) là MODEL_LOAD_FAILED với adapter_code của registry; python của
  venv không tồn tại là MODEL_LOAD_FAILED với adapter_code VENV_NOT_FOUND.
- Mã lỗi riêng của khâu trong dòng error (ví dụ ADDRESS_MATRIX_NOT_APPROVED) không thuộc STAGE_ERROR_CODES nên
  runner đổi thành STAGE_FAILED và giữ mã gốc ở details.adapter_code; orchestrator nhận ra mã này qua
  adapter_code.
- Trước khi gọi orchestrator, runner ghi job_stages.config = {adapter, oom_level, degraded}; số đo
  (torch_reserved_peak_mb, load_s, oom_level, degraded) đi trong StageRunStats.metrics; job_stages.model là mô tả
  checkpoint dựng từ params của khâu (tên thư mục model kèm compute_type, quant, batch, bước căn mốc).
