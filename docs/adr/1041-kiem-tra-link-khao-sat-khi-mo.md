# 1041. Trang khảo sát kiểm tra link ngay khi mở

- Trạng thái: chấp nhận
- Phạm vi: server/app/routers/eval.py, server/app/schemas/eval.py, web/src/public/MosPage.tsx, web/src/api/mos.ts

## Bối cảnh

20/12/2026 một người nghe mở trang /eval/{set_id} với link sai mã bộ. Trang vẫn hiện đủ màn chào, nhập biệt danh,
chỉ khi bấm Bắt đầu mới báo "Không tìm thấy khảo sát này" (POST /eval/mos/sessions trả 400 VALIDATION_ERROR,
ADR 0645). Log API chỉ có dòng 400 nên không biết link sai thế nào; bộ thật set_0avz7tkq vẫn mở bình thường.

## Quyết định

- Thêm endpoint công khai GET /eval/mos/sets/{set_id}/status trả `{set_id, status}` (open hoặc closed), không lộ
  tên bộ hay hệ thống. set_id không tồn tại hoặc sai dạng: 400 VALIDATION_ERROR (field set_id), giống POST
  /eval/mos/sessions, không thêm mã lỗi mới.
- Trang gọi endpoint này khi máy chưa có phiên của bộ (có phiên thì vẫn mở lại phiên như cũ). Trong lúc chờ hiện
  "Đang mở khảo sát…"; link sai thì thay màn chào bằng thẻ "Link khảo sát không đúng" kèm mã trong link để người
  nghe đối chiếu; bộ đã đóng thì thẻ "Khảo sát đã đóng". Lỗi mạng thì vẫn hiện màn chào, lỗi thật báo khi bấm
  Bắt đầu như trước.
- Mỗi lần không tìm thấy bộ, API ghi cảnh báo kèm set_id nhận được (cắt 64 ký tự) để biết link sai ở đâu.

## Hệ quả

Số route /api/v1 tăng từ 89 lên 90. Người nghe biết link sai trước khi điền gì; người quản trị đọc được mã sai
trong log vidub-api.
