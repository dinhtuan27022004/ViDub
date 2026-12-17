# 0922. Chuyển Editor.dc.html và Result.dc.html sang React: các điểm không chép nguyên

- Trạng thái: chấp nhận
- Phạm vi: web/src/user/pages/{EditorPage.tsx, ResultPage.tsx}, web/src/user/components/{Editor,Result}/,
  web/src/api/{segments.ts, outputs.ts}

## Bối cảnh

Phần markup của hai artboard thiếu vài chi tiết mà phần script và kế hoạch có (Hoàn tác, thanh độ dài, rút gọn cả
loạt, đổi tiếng ở trang Hoàn thành); một số câu chữ là số minh hoạ ("khoảng 5 phút nữa xong", "Phim mẫu 01").

## Quyết định

- Duyệt phụ đề:
  - Câu đang mở có nút "Hoàn tác" ở đầu thẻ (một lần hoàn tác cho cả đợt gõ liền một câu, như prototype), dòng độ
    dài "Vừa khít · 24 / 46 ký tự" (id ed-vi-fit) và một câu gợi ý (id ed-vi-help) đúng aria-describedby của
    prototype; quá vi_max_chars thì ô đỏ.
  - "Rút gọn giúp tôi cả N câu" đặt ở đầu danh sách khi còn câu quá dài (luồng 2); một lô tối đa 200 câu.
  - Mặc định mở câu đầu tiên; bấm câu thì câu mở tại chỗ, cuộn lên đầu khung và video tua tới câu.
  - Tiêu đề dòng thời gian là "Dòng thời gian" ở cả hai bề rộng (bản hẹp của prototype ghi "Time Line").
  - Bỏ ước lượng thời gian trong lời báo (không có số liệu thật); "Tiếp" của prototype ghi đúng tên nút "Tiếp tục".
  - Nút "Tạo lại video với các thay đổi" ghi chi phí theo GET /credits/estimate (thường là "· Miễn phí") và gửi
    expected_credits; giá đổi thì máy chủ trả 409 PRICE_CHANGED và trang báo bằng lời.
  - Hoàn tác "Dịch giúp tôi" dùng lời trước khi gửi task (result của retranslate không có previous_vi); hoàn tác
    rút gọn dùng previous_vi của task. Hoàn tác là PATCH segment kèm version mới nhất.
  - Gọi approve và rerun nằm trong src/api/segments.ts cùng các thao tác của trang này.
- Xem và tải về:
  - Thêm nhóm "Âm thanh" (Tiếng Việt / Tiếng gốc) và nút "Phụ đề" trên thanh điều khiển như trang Duyệt phụ đề vì
    kế hoạch yêu cầu đổi tiếng mà markup của artboard không có; đổi nguồn vẫn giữ chỗ đang xem.
  - Phụ đề song ngữ trên khung lấy từ GET segments (cùng dữ liệu CSDL mà outputs/vtt dựng ra), nên câu vừa sửa
    hiện ngay; không tải và phân tích file VTT trên trình duyệt.
  - Banner "Video chưa có câu bạn vừa sửa" nêu câu đã sửa (một câu thì ghi thời điểm) và chi phí theo báo giá; không
    nhắc file phụ đề tải về vì web không có nút đó.
  - Chưa có video thì báo "Video đang được chuẩn bị" (hoặc "Video chưa lồng tiếng xong") kèm nút mở đúng bước.

## Hệ quả

Khi kế hoạch thêm chi tiết cho các phần trên, sửa trực tiếp ở các file trong phạm vi.
