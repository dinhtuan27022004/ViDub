# 0868. Worker tự tắt khi tiến trình cha chết (`--parent-pid`)

- Trạng thái: chấp nhận
- Phạm vi: server/app/worker/__main__.py, server/tests/test_worker_integration.py, server/tests/test_worker_cli.py

## Bối cảnh

Test tích hợp khởi `python -m app.worker` bằng `start_new_session=True` để dọn cả nhóm tiến trình khi kết thúc.
Khi pytest bị giết (pytest-timeout, Ctrl-C hai lần, máy quá tải), phần teardown không chạy và worker thành mồ
côi: nó vẫn nghe Redis DB của test với DUB_DATA_DIR cũ, nhận task của phiên test sau và làm hỏng phiên đó
(FFMPEG_FAILED "Không tìm thấy file tải lên"). Kế hoạch không nói tới việc này; worker triển khai thật do
docker/systemd quản lý nên không cần.

## Quyết định

- Thêm tuỳ chọn `--parent-pid PID` cho CLI worker. Khi có, một luồng nền (daemon) kiểm tra mỗi giây
  `os.getppid() == PID`; cha chết (worker bị init/subreaper nhận nuôi) thì worker gửi SIGTERM cho chính mình
  (Celery warm shutdown, runner dừng tiến trình con của khâu như khi huỷ), quá 30 giây vẫn còn thì SIGKILL.
- Không có `--parent-pid` thì hành vi không đổi (triển khai thật, docker-compose).
- Test tích hợp truyền `--parent-pid <pid của pytest>` và đặt tên node riêng mỗi phiên
  `gpu@test-integration-<pid>`, nên worker mồ côi của phiên khác (nếu có) không bị nhầm là worker của phiên này.
- Sự kiện phát sau commit nên test chờ `job.status completed` xuất hiện trên stream thay vì đọc stream ngay khi
  CSDL đã completed.

## Hệ quả

- Worker do test hay script tự khởi không còn sống sót sau khi tiến trình cha chết.
- Không đổi hợp đồng HTTP hay hành vi worker khi chạy thật.
