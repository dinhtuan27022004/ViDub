## Thiết kế hệ thống

### Sơ đồ gọi hàm bằng code2flow

Dùng khi đọc code: code2flow phân tích tĩnh mã Python và vẽ hàm nào gọi hàm nào. Bổ sung cho viztracer: code2flow thấy mọi nhánh nhưng không cần chạy, viztracer chỉ thấy nhánh đã chạy.

- **Cài đặt:** `pip install code2flow` và Graphviz (`apt install graphviz`) để xuất PNG, SVG.
- **Một file hoặc thư mục nhỏ:** `code2flow server/app/core/orchestrator.py -o docs/diagrams/orchestrator.svg`. Không chạy cho cả repo vì hình quá rối.
- **Xoay quanh một hàm:** `code2flow server/app dubcore --target-function advance_job --upstream-depth 1 --downstream-depth 2 -o docs/diagrams/advance_job.svg`.
- **Lọc bớt:** `--exclude-namespaces tests`, `--exclude-functions __init__,__repr__`; gặp file lỗi cú pháp thì thêm `--skip-parse-errors`.
- **Giới hạn:** không lần theo registry adapter, tiến trình con `dubcore.run`, task Celery hay `getattr`, nên sơ đồ đứt ở các chỗ đó. Vẽ riêng từng phía rồi đối chiếu với flow chart trong kế hoạch.
- **Từng endpoint:** `make diagrams` chạy `scripts/diagrams.py`, duyệt `app.routes` và gọi code2flow với `--target-function` cho hàm xử lý của từng endpoint. Tên hàm xử lý phải duy nhất trong repo (ví dụ `approve_address_matrix`, không đặt chung là `approve`).
- **Lưu trữ:** sơ đồ ở `docs/diagrams/`, vẽ lại khi đổi API hoặc cấu trúc lớn; không vẽ trong CI.

