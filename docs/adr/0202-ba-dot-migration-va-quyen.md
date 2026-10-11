# 0202. Ba revision alembic theo đợt GĐ1, GĐ2, GĐ3; quyền dub_app và bảng chỉ thêm dòng

- Trạng thái: chấp nhận
- Phạm vi: server/alembic

## Bối cảnh

Kế hoạch chia migration ba đợt (GĐ1: users, login_attempts, job_address_matrix, owner_id; GĐ2: sổ credit,
gói, đơn, nhật ký quản trị, jobs.billing_kind; GĐ3: pricing_settings, auth_tokens) và yêu cầu role ứng dụng
`dub_app` chỉ có SELECT, INSERT trên credit_ledger, admin_audit_log, pricing_settings cộng trigger chặn UPDATE
và DELETE. Repo mới nên chưa có bảng lõi nào trước đợt GĐ1.

## Quyết định

- `0001_gd1` tạo mọi bảng lõi cùng users, login_attempts, job_address_matrix, owner_id NOT NULL ngay; tạo tài
  khoản hệ thống `usr_00000001` (service@localhost, admin, không mật khẩu) để job cũ (nếu có) và X-API-Key có
  chủ. `0002_gd2` thêm jobs.billing_kind rồi đặt `exempt` cho mọi job đã có. `0003_gd3` tạo pricing_settings
  kèm dòng đầu tiên theo giá trị mặc định của kế hoạch (1, 10, 5, 15, half, true, NULL, true, true).
- Migration chạy bằng role chủ (MIGRATION_DATABASE_URL, thiếu thì DATABASE_URL), giữ pg_advisory_lock.
  Role ứng dụng: DUB_APP_DB_ROLE, mặc định user trong DATABASE_URL (dub_app); role không tồn tại hoặc trùng
  role chạy migration thì bỏ qua cấp quyền (NOTICE).
- `0001` cấp SELECT, INSERT, UPDATE, DELETE trên từng bảng (không cấp alembic_version) và ALTER DEFAULT
  PRIVILEGES để bảng, sequence tạo sau tự có quyền DML. Bảng chỉ thêm dòng REVOKE UPDATE, DELETE, TRUNCATE và
  có trigger `forbid_update_delete()` (BEFORE UPDATE OR DELETE, ERRCODE insufficient_privilege) chặn cả owner.
- TRUNCATE không bị trigger chặn (kế hoạch chỉ nói UPDATE, DELETE) nhưng dub_app không có quyền TRUNCATE.
- Mọi ràng buộc đặt tên tường minh bằng op.f(); test so lược đồ sau migration với models (compare_metadata),
  CHECK với enum, và nâng, hạ từng đợt trên một CSDL tạm.

## Hệ quả

Migration sau chỉ cần REVOKE và gắn trigger khi thêm bảng chỉ thêm dòng. Hạ về base gỡ cả default privileges.
