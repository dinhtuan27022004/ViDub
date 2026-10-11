# 0101. Giao thức kênh tiến độ của dubcore.run

- Trạng thái: chấp nhận
- Phạm vi: dubcore.core.progress, dubcore.core.run, runner (server)

## Bối cảnh

Kế hoạch mô tả kênh tiến độ ở ba chỗ, không khớp nhau: mục "Cô lập môi trường" ghi
`{"progress": 0.42, "msg": ...}`, `{"metrics": {...}}`, `{"error": {...}}`; mục "Giao diện nội bộ" của Hợp đồng
API ghi `{"event": "progress", "stage", "progress", "message"}`, dòng cuối `{"event": "done", ...}` hoặc
`{"event": "error", "code", "message", "details"}`, cộng `segment_done`, `segment_failed`, `task_done`.
Cách truyền kênh: "fd đã dup" (dup stdout gốc rồi dup2(2, 1)).

## Quyết định

- Kênh mặc định là stdout gốc của tiến trình: việc đầu tiên của dubcore.run là `sys.stdout.flush();
  fd = os.dup(1); os.dup2(2, 1)`. Runner đọc pipe stdout. Muốn dùng fd riêng thì truyền `--progress-fd N`
  hoặc biến `DUB_PROGRESS_FD=N` (fd đã kế thừa, ví dụ `pass_fds`); stdout vẫn chuyển sang stderr.
- Mỗi dòng một JSON object, khoá `event` cho loại sự kiện (dạng của Hợp đồng API):
  `started`, `progress` {stage, progress 0..1 làm tròn 4 chữ số, message}, `metrics` {...},
  `segment_done` {segment_id, task_id, ...}, `segment_failed` {segment_id, task_id, error{code, message,
  details}}, `task_done` {task_id, ...}, `task_failed` {task_id, error}, dòng cuối `done` {stage, command,
  adapter, preset, elapsed_sec, torch_reserved_peak_mb, summary?} hoặc `error` {stage, command, code,
  message, details{adapter_code, adapter, ...}, exit_code}.
- dubcore.run không giới hạn tần suất; runner gộp còn tối đa 2 sự kiện stage.progress mỗi giây.
- Phía runner dùng `dubcore.core.progress.parse_event(line)` (dòng hỏng trả None để ghi cảnh báo rồi bỏ qua)
  và `event_error(event)` lấy {code, message, details}.

## Hệ quả

- Thư viện in ra stdout (kể cả code C) đi vào stderr, tức logs/{khâu}.log do runner chuyển vào.
- dubcore.run còn tự thêm FileHandler logs/{lệnh}.log trong thư mục job, trừ khi stderr đã là chính file đó.
