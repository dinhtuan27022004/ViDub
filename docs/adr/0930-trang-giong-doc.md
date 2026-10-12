# 0930. Trang Giọng đọc: tab theo URL, lọc ở trình duyệt, cách đọc theo capabilities, xoá giọng đang dùng

- Trạng thái: chấp nhận
- Phạm vi: web/src/user/pages/VoicesPage.tsx, web/src/user/components/Voices/*, web/src/api/voices.ts

## Bối cảnh

Prototype Voices.dc.html có ba phần (danh sách giọng, nghe thử với câu của bạn, thêm giọng 3 bước) và ô "Đọc bằng"
với bốn cách đọc viết bằng lời thường. Hợp đồng API cho GET /voices (giọng có sẵn + giọng của bạn), PATCH/DELETE
/voices/{id} (DELETE trả 409 VOICE_IN_USE kèm details.speakers khi còn nhân vật dùng giọng, `force=true` để xoá
luôn), POST /tts/preview (202 + task, theo dõi qua GET /tasks/{id}) và GET /system/capabilities (danh sách adapter
TTS với `available`, `clone`, `needs_ref_text`, khoảng giây của mẫu giọng). Prototype không nói tên adapter nào
ứng với cách đọc nào, cũng không nói khi adapter chưa có thì hiện gì.

## Quyết định

- Ba phần là ba tab, chọn qua `?tab=list|test|add` để trang khác (Thông tin nhân vật) mở thẳng phần thêm giọng.
- Danh sách đọc một lần rồi tìm (bỏ dấu), lọc giới tính, sắp xếp, chia trang 6 thẻ ở trình duyệt: thư viện mỗi
  người chỉ vài chục giọng; mọi đổi tên/xoá/thêm làm mới `qk.voices`.
- Ô "Đọc bằng" ánh xạ cố định: "Giữ giọng nhân vật" → adapter mặc định có clone; "bản nhanh" → `f5tts_vi`;
  "Giọng đọc chuẩn" → `mms_tts_vie`; "Giọng mới của nhóm" → `indextts25_vi`. Adapter không có trong capabilities thì
  ghi "(sắp có)" và khoá; có mà `available=false` thì ghi "(tạm chưa dùng được)". Không hiện tên adapter cho người
  dùng (nguyên tắc 05--01). Cách đọc cần lời của đoạn mẫu mà giọng chưa có thì khoá nút và gợi ý đổi cách đọc.
- Khoảng giây hợp lệ của mẫu lấy từ capabilities, mặc định 5–15 giây; kiểm tra thời lượng ngay trên trình duyệt
  trước khi tải lên, máy chủ vẫn là nơi quyết định cuối. Ô xác nhận quyền dùng giọng bắt buộc tích mới bật nút lưu.
- Xoá: lần đầu gọi `force=false`; nhận 409 VOICE_IN_USE thì hộp xác nhận liệt kê nhân vật đang dùng và lần bấm sau
  gửi `force=true`, xong làm mới cache job.
- Chỉ một trình phát chạy một lúc (bấm nghe giọng khác thì giọng đang phát dừng), như prototype.
