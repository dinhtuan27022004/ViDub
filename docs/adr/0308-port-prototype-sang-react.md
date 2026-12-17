# 0308. Chuyển prototype sang React: các điểm không chép nguyên

- Trạng thái: chấp nhận
- Phạm vi: web/src/shared, web/src/user/components, web/src/admin/components

## Bối cảnh

Prototype (18 artboard .dc.html) là HTML tĩnh có dữ liệu minh hoạ; một số chi tiết chỉ dành cho prototype hoặc
lệch với kế hoạch.

## Quyết định

- Không chép footer "Prototype · dữ liệu minh hoạ".
- Trạng thái job: prototype chưa có `awaiting_speakers`; theo Hợp đồng API cả `awaiting_speakers` và
  `awaiting_review` hiện "Chờ bạn duyệt" (khu quản trị: "Chờ người dùng duyệt"), màu cam của prototype.
- Tiêu đề trang Duyệt phụ đề theo kế hoạch ("Duyệt phụ đề"), không theo `<title>` "Sửa phụ đề" của artboard.
- Thanh hành trình: mọi bước là liên kết như kế hoạch ("bước nào cũng bấm được"); biến thể "khoá" của prototype
  chỉ dùng cho trang Tải lên, mà trang này không có thanh hành trình nên không làm.
- Hộp xác nhận theo mục 5.17 của prototype (nằm ngay dưới nút, có biến thể nổi), không dùng modal.
- Chữ viết tắt avatar: chữ đầu của từ đầu và từ cuối ("Minh Anh" → MA, "Quản trị viên" → QV như prototype).
- Dung lượng file tính theo 1024 (MB của trình duyệt).
- Chỉ có giao diện sáng (forceColorScheme light), đúng phong cách "Sáng gọn".

## Hệ quả

Trang nào cần thêm chi tiết của prototype thì port từ artboard tương ứng, dùng token và component chung.
