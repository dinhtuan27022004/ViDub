# 0210. Hạ tầng test của server: dub_test dựng lại mỗi phiên, dọn bằng DELETE, khoá tư vấn

- Trạng thái: chấp nhận
- Phạm vi: server/tests/conftest.py

## Bối cảnh

Conventions: `cd server && pytest` dùng CSDL dub_test (schema do alembic tạo) và Redis DB 15. Nhiều agent có
thể chạy test server cùng lúc trên cùng CSDL. Trên máy dev, thư mục dữ liệu PostgreSQL nằm trên ổ HDD:
TRUNCATE 23 bảng mất 7–15 giây mỗi lần vì phải tạo file mới và fsync.

## Quyết định

- Mỗi phiên pytest: giữ pg_advisory_lock suốt phiên (hai phiên cùng lúc chạy lần lượt), DROP SCHEMA public rồi
  `alembic upgrade head` bằng role chủ; app nối bằng dub_app như máy thật.
- Mỗi test dùng CSDL: DELETE mọi bảng trong một transaction với session_replication_role=replica (role chủ là
  superuser; nếu không thì tạm DISABLE trigger chỉ thêm dòng), setval sequence về giá trị đầu, nạp lại các dòng
  do migration tạo (tài khoản hệ thống, cài đặt giá mặc định).
- Nâng, hạ từng đợt migration chạy trên CSDL tạm `dub_test_mig_*` (tạo và xoá trong test) để không phá CSDL dùng
  chung.
- Từ chối chạy khi tên CSDL không chứa "test" hoặc Redis là DB 0.

## Hệ quả

Toàn bộ test server chạy khoảng 1 phút; test không phụ thuộc thứ tự.
