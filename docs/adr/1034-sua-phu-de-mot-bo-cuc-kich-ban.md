# 1034. Sửa phụ đề chỉ còn bố cục Kịch bản, hai cột đều nhau, bấm dòng thời gian mở câu

- Trạng thái: chấp nhận (10/12/2026, theo yêu cầu "phần sửa phụ đề để 1 giao diện là kịch bản thôi, phân bổ cho đồng
  đều; khi click vào dòng thời gian thì hiện lên phần nội dung ngay ở câu đấy")
- Thay cho: ba bố cục Bảng · Kịch bản · Từng câu của ADR 1006
- Phạm vi:
  - web: EditorPage, Editor/TrackTimeline, Editor/SegmentList, Editor/editorModel (`segmentNear`), Editor/editorLayout
    (chỉ còn `neighborIndex`), Editor.module.css; xoá Editor/LayoutSwitch;
  - e2e: editor.spec (phóng to khung phim, bố cục và bấm dòng thời gian);
  - Chương II: đoạn mô tả trang Sửa phụ đề, dòng của trang này trong bảng màn hình, Hình 2.32; UC08 bước 1 (nút Xưng hô ở
    đầu danh sách câu), UC09 bước 3 (mở câu bằng danh sách hoặc dòng thời gian); biểu đồ hoạt động (Hình 2.20, nguồn
    docs/diagrams/chuong-2/hoat_dong.py) và hai biểu đồ tuần tự UC09 (Hình 2.22, 2.27, nguồn tuan_tu.py) thêm bước mở
    câu, kèm câu mô tả trong mục 2.1.5, 2.1.7 b) và 2.3.4 b);
  - spec 05 luồng 3, ADR 1033 (vị trí nút Xưng hô).

## Bối cảnh

Người dùng tự mở trang Sửa phụ đề trên máy thật và thấy ba vấn đề:
1. Ba bố cục làm cùng một việc. Người dùng phải chọn trước khi sửa. Nhóm nút "Bố cục" chiếm một hàng thanh công cụ.
2. Bố cục Kịch bản cũ đặt video và dòng thời gian ở trên, danh sách câu ở dưới. Dòng thời gian ngắn hơn video nên để
   lại khoảng trống, còn danh sách nằm dưới màn hình đầu tiên.
3. Bấm vào dòng thời gian chỉ mở được câu khi bấm trúng khối câu. Bấm chỗ trống thì không có gì xảy ra. Khi danh sách
   nằm dưới màn hình, người dùng cũng không thấy câu vừa mở.

## Quyết định

1. **Một bố cục Kịch bản.**
   - Bỏ nhóm nút "Bố cục", bố cục Bảng và bố cục Từng câu. Trình duyệt không còn phải nhớ lựa chọn.
   - Danh sách luôn đọc như kịch bản: lời Việt chữ lớn, lời gốc nhỏ bên dưới. Câu đang chọn mở khung sửa ngay tại chỗ.
   - Chế độ phóng to khung phim giữ nguyên: khung sửa riêng cạnh danh sách gọn, có "Câu trước"/"Câu sau".
   - Phím Alt + ↑/↓ vẫn đổi câu ở mọi chế độ.
2. **Hai cột đều nhau.**
   - Cột trái xếp video rồi dòng thời gian. Cột phải là danh sách câu, cao bằng cột trái và ít nhất tới đáy màn hình,
     cuộn bên trong.
   - Chiều cao khung phim có giới hạn để video và dòng thời gian vừa một màn hình 1440×900. Video giữ tỉ lệ.
   - Thanh công cụ riêng của trang được gộp vào đầu cột phải: "Phụ đề tiếng Việt", số câu, số câu chưa có lời hoặc
     hơi dài, và nút "Xưng hô". Dòng "Còn … câu hơi dài" với nút "Rút gọn giúp tôi" nằm ngay dưới.
   - Màn hẹp hơn 1100 px hoặc khi mở rộng dòng thời gian: xếp một cột (video, dòng thời gian, danh sách).
3. **Bấm dòng thời gian là mở câu.**
   - Bấm trúng khối câu: mở câu đó, video tua tới đầu câu (như cũ).
   - Bấm chỗ trống (thước, giữa các khối, track khác): mở câu đang nói ở thời điểm đó. Nếu lúc đó không ai nói thì mở
     câu gần nhất. Video tua tới đúng chỗ bấm nếu chỗ đó nằm trong câu, không thì tua tới đầu câu.
   - Câu vừa mở được đưa lên đầu khung cuộn của danh sách. Khi trang xếp một cột và danh sách nằm ngoài màn hình,
     trang cuộn tới danh sách.

## Hệ quả

- Ít lựa chọn hơn: người dùng vào là sửa được ngay, không cần hiểu ba kiểu xem.
- Mất bảng ba cột (Thời gian · Phụ đề · Lồng tiếng) và khung sửa cố định của Từng câu ngoài chế độ phóng to. Ai cần
  soát nhanh vẫn đọc danh sách kịch bản và dùng Alt + ↑/↓.
- Lựa chọn bố cục cũ còn trong localStorage của trình duyệt không được đọc nữa. Không cần dọn.
