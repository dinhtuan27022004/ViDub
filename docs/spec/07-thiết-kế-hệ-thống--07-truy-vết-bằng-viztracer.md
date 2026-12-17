## Thiết kế hệ thống

### Truy vết bằng viztracer

Dùng khi gỡ lỗi hoặc tìm chỗ chậm: viztracer ghi lại mọi hàm một job thực sự đi qua, xem dạng dòng thời gian. Không thay metric; thời gian chính thức vẫn lấy từ `elapsed_sec`.

- **Một khâu:** `viztracer -o /data/traces/job_7k2m9qxa_translate.json -m dubcore.run translate --job-dir /data/jobs/job_7k2m9qxa --profile dev`, mở bằng `vizviewer`.
- **Cả job:** đặt `DUB_TRACE=1` thì runner bọc mỗi tiến trình con `dubcore.run` bằng viztracer, mỗi khâu một file. Chỉ bật trên máy dev, không bật ở máy demo.
- **Giữ file nhỏ:** `--include_files dubcore server`, `--max_stack_depth 15`, `--ignore_c_function`; không ghi vết bên trong torch.
- **Từng endpoint:** `make trace-api` chạy `DUB_TRACE=1 pytest server/tests/contract`; fixture trong `conftest.py` ghi một file trace cho mỗi test. Không gắn viztracer làm middleware trên server thật vì request song song sẽ lẫn vào nhau.
- **Lưu trữ:** file trace ở `/data/traces/`, không commit, dọn cùng job.
- **Dùng để:** kiểm flow chart trong kế hoạch có khớp code không, tìm khâu hoặc hàm chậm, xem tác vụ lẻ chờ ở đâu.

