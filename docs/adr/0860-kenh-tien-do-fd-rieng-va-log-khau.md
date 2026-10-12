# 0860. Kênh tiến độ là pipe riêng (--progress-fd), stdout và stderr của tiến trình con vào log

- Trạng thái: chấp nhận
- Phạm vi: server/app/worker/runner.py

## Bối cảnh

Giao diện nội bộ mô tả kênh tiến độ là pipe stdout gốc (dubcore.run dup fd 1 rồi chuyển stdout sang stderr).
Thiết kế hệ thống và nhiệm vụ worker yêu cầu "fd riêng đã dup, tách khỏi log". dubcore.run nhận cả hai cách
(`--progress-fd N` hoặc stdout).

## Quyết định

- Runner tạo `os.pipe()`, truyền đầu ghi cho tiến trình con bằng `pass_fds` và tham số `--progress-fd N`
  (thêm vào cuối lệnh của `registry.stage_command`/`preview_command`). Đầu ghi đóng ngay ở tiến trình cha nên
  kênh kết thúc khi tiến trình con thoát.
- stdout và stderr của tiến trình con cùng ghi nối vào `logs/{stage}.log` (task lẻ: `logs/{action}.log`;
  preview không gắn job: `/data/voices/tmp/{task_id}.log`). Thư viện in ra stdout không thể làm hỏng kênh.
- Tiến trình con chạy trong nhóm tiến trình riêng (`start_new_session`), cwd là thư mục job, env kế thừa cộng
  DUB_PROFILE, DUB_CONFIG, DUB_DATA_DIR của worker; DUB_PROGRESS_FD bị gỡ.
- Một luồng đọc kênh đẩy sự kiện vào hàng đợi; vòng chính (0,1 giây một nhịp) xử lý sự kiện, kiểm cờ huỷ mỗi
  giây, heartbeat mỗi 10 giây, lấy mẫu VRAM mỗi 0,5 giây và kiểm timeout.
- Tiến độ được gộp bằng ProgressThrottle (tối đa 2 lần mỗi giây, dòng 1.0 luôn qua); mỗi lần qua cổng mới ghi
  job_stages.progress, jobs.progress (weighted_progress) và phát stage.progress. Ghi tiến độ và heartbeat dùng
  `lock_timeout = 2s`: chờ khoá lâu thì bỏ lần ghi đó thay vì treo khâu.

## Hệ quả

Mã OOM là 10 (ADR 0100), không phải 75 như đoạn cũ của kế hoạch; runner coi là OOM khi mã thoát 10 hoặc dòng
error có code GPU_OUT_OF_MEMORY.
