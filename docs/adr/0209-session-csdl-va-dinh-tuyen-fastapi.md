# 0209. Session CSDL scope="function", commit tường minh; duyệt route qua iter_api_routes

- Trạng thái: chấp nhận
- Phạm vi: server/app/db/session.py, server/app/core/routes.py, server/app/core/pagination.py

## Bối cảnh

Luồng SSE mở tới 1 giờ; dependency có yield mặc định chỉ đóng sau khi gửi xong response nên sẽ giữ kết nối
CSDL suốt luồng. Sự kiện credit.updated phải phát sau commit. FastAPI bản đang dùng (0.143) gắn router con
dạng lười (`_IncludedRouter`), `app.routes` không chứa trực tiếp APIRoute nên test "duyệt app.routes" của kế
hoạch phải đổi cách duyệt. Mọi file dùng `from __future__ import annotations`: FastAPI giải chú thích dạng
chuỗi theo globals của module.

## Quyết định

- `DbSession = Annotated[Session, Depends(get_db, scope="function")]` là cách duy nhất lấy session; session đóng
  khi hàm endpoint trả về. Endpoint tự `db.commit()`; không commit thì rollback. `run_after_commit` (sự kiện
  after_commit của SQLAlchemy) cho hành động sau commit. Test kiểm mọi route dùng scope function.
- `expire_on_commit=False`; kết nối đặt timezone UTC; khoá hàng (`get_for_update`, `lock_job`, `lock_user`) dùng
  SELECT ... FOR NO KEY UPDATE kèm populate_existing: vẫn tuần tự hoá các transaction đổi trạng thái job hay số
  dư như "SELECT ... FOR UPDATE" của kế hoạch, nhưng không chặn FOR KEY SHARE của khoá ngoại. Với FOR UPDATE,
  phát job.status (ghi job_events bằng transaction riêng) trong lúc đang khoá chính job đó sẽ tự treo.
  `key_update=True` cho FOR UPDATE khi sắp xoá dòng. Ghi job_events có lock_timeout 5 giây làm lưới an toàn.
- `app.core.routes.iter_api_routes` (dùng `fastapi.routing.iter_route_contexts`, lùi về app.routes với FastAPI
  cũ) là cách duyệt route cho test kiểm quyền và script vẽ sơ đồ.
- Chú thích của endpoint, dependency chỉ tham chiếu tên ở mức module; dependency sinh động (page_params) gán
  `__signature__` bằng đối tượng chú thích thật.

## Hệ quả

Endpoint SSE tự mở session ngắn khi cần đọc thêm trong lúc stream.
