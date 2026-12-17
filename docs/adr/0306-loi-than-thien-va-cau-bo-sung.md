# 0306. Lời báo lỗi dễ hiểu và các câu chưa có trong prototype

- Trạng thái: chấp nhận
- Phạm vi: web/src/shared/errors.ts, web/src/shared/components/{ErrorState,HealthBanner}.tsx

## Bối cảnh

Mục Mã lỗi: "Trang người dùng không hiện mã lỗi, message hay details: web đổi mỗi mã thành một câu dễ hiểu kèm
nút nên bấm". Prototype và kế hoạch chỉ có câu cho một số mã (Không tìm thấy video này, Chưa đọc được file này,
Hệ thống đang bận…). /health có ba mức nhưng prototype chỉ có banner "Hệ thống đang chậm".

## Quyết định

- `friendlyError(error)` đổi mọi mã của hợp đồng (kể cả mã khâu) thành tiêu đề + một câu, giữ câu có sẵn của
  kế hoạch, viết thêm câu cho mã còn thiếu theo giọng văn prototype (gọi "bạn", không đổ lỗi). Trang truyền
  `overrides` khi màn hình có câu riêng. Mã lạ: 5xx "Hệ thống đang gặp trục trặc", 404 "Không tìm thấy nội dung
  này", còn lại "Chưa thực hiện được".
- `message` của API chỉ dùng ở khu quản trị (khối "Chi tiết kỹ thuật").
- Banner sức khoẻ: degraded dùng nguyên câu prototype; down (503 hoặc không tới được API) ghi "Hệ thống đang tạm
  gián đoạn" kèm "Video và credit của bạn vẫn an toàn. Bạn đợi ít phút rồi tải lại trang nhé."
- `eta_hint` của task không hiện ở trang người dùng vì có thể chứa id job và chữ "model".

## Hệ quả

Câu mới tập trung ở một file, dễ rà soát và sửa khi nhóm chốt lời.
