# 0200. Enum trong CSDL là TEXT + CHECK có tên, giá trị lấy từ app.core.enums

- Trạng thái: chấp nhận
- Phạm vi: server/app/db/models.py, server/app/core/enums.py, server/alembic/versions

## Bối cảnh

Mục Cơ sở dữ liệu ghi các cột enum dạng `status TEXT NOT NULL CHECK (queued, running, ...)`. Có hai cách cài:
kiểu ENUM của PostgreSQL hoặc TEXT kèm CHECK. Vài cột chỉ liệt kê giá trị mà không ghi CHECK
(`job_events.type`, `orders.provider`, `admin_audit_log.action`), và danh sách action của nhật ký quản trị
không đủ (endpoint xoá lượt MOS ghi `mos.response_delete`).

## Quyết định

- Mọi enum là TEXT + CHECK (col IN (...)) có tên ổn định `ck_<bảng>_<cột>`; không dùng kiểu ENUM của
  PostgreSQL (thêm giá trị chỉ cần thay một CHECK trong migration, không phải ALTER TYPE ngoài transaction).
- Giá trị nằm trong các StrEnum ở `app/core/enums.py`; models.py sinh CHECK từ đó. Migration ghi cứng giá trị
  (migration không đổi theo code); `test_check_constraints_match_models` so CHECK trong CSDL với models.
- Thêm CHECK cho `job_events.type` (đúng 4 loại được lưu) và `orders.provider` (simulated, sandbox) vì danh sách
  đóng. Không CHECK `admin_audit_log.action` (danh sách mở, StrEnum `AuditAction` có thêm `mos.response_delete`),
  `job_stages.profile`, `detected_lang`, `mos_items.system` (theo kế hoạch).
- Thêm vài CHECK cấu trúc an toàn: `email = lower(email)`, độ dài display_name 1–60, `seq BETWEEN 1 AND 7`,
  `idx >= 1`, `run_no >= 1`, nhãn nhân vật `^SPK_[0-9]+$` (đường dẫn refs/SPK_n.wav suy từ nhãn), điểm MOS 1–5,
  rater_name tối đa 40 ký tự.

## Hệ quả

Thêm giá trị enum cần một migration mới thay CHECK và cập nhật enums.py; test báo lệch nếu quên một bên.
