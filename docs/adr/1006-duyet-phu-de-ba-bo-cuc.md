# 1006. Duyệt phụ đề: ba bố cục Bảng · Kịch bản · Từng câu

- Trạng thái: thay bằng ADR 1034 (10/12/2026, chỉ còn bố cục Kịch bản); trước đó chấp nhận (21/10/2026, theo yêu cầu người dùng; thiết kế duyệt trên canvas "Duyệt phụ đề · 3 bố cục")
- Phạm vi: web (trang Duyệt phụ đề `EditorPage`, `components/Editor/*`); sửa đổi mục "bố cục Studio" của ADR 1000

## Bối cảnh

Bố cục Studio của ADR 1000 đặt bảng câu bên trái, video và khung sửa câu bên phải. Với câu gốc dài bất thường (ví dụ
tiếng cười "Ow-ho-ho-ho…" hơn 400 ký tự) một hàng của bảng cao gần hết khung, phụ đề trên video che kín khung phim và
khung sửa bị đẩy dài. Người dùng muốn video to hơn, gộp phụ đề và phần lồng tiếng vào một bảng, và tự chọn cách xem
phù hợp với việc đang làm (soát nhanh hay sửa kỹ từng câu).

## Quyết định

1. Trang có ba bố cục, đổi bằng nhóm nút "Bố cục" trên thanh công cụ của trang; trình duyệt nhớ lựa chọn
   (`localStorage` khoá `vidub:editor:layout`, mặc định Bảng; `components/Editor/editorLayout.ts`):
   - **Bảng**: video lớn bên trái; bên phải là một bảng 3 cột (Thời gian · Phụ đề tiếng Việt kèm lời gốc · Lồng
     tiếng). Câu đang chọn mở khung sửa ngay trong bảng (không còn khung sửa riêng).
   - **Kịch bản**: video và dòng thời gian cạnh nhau ở trên; danh sách câu trải ngang ở dưới, lời Việt chữ lớn, lời
     gốc mờ bên dưới; câu đang chọn cũng mở khung sửa ngay trong danh sách.
   - **Từng câu**: video, dòng thời gian và khung sửa một câu xếp dọc bên trái, kèm nút "Câu trước / Câu sau" và số
     thứ tự câu; danh sách gọn (mỗi câu một dòng, chấm trạng thái) ở cột phải.
2. Dòng thời gian giữ kiểu trình dựng của ADR 1000, mỗi nhân vật một track, Âm thanh nền ở cuối, ở cả ba bố cục.
3. Phím Alt + ↑ / ↓ mở câu trước / câu sau ở mọi bố cục, kể cả khi đang gõ trong ô lời tiếng Việt.
4. Câu dài không làm vỡ bố cục: trong danh sách lời Việt tối đa 2 dòng (Kịch bản 3), lời gốc 1 dòng (Kịch bản 2);
   phụ đề trên khung phim tối đa 2 dòng lời gốc và 3 dòng lời Việt; trong khung sửa lời gốc trên 180 ký tự chỉ hiện 3
   dòng kèm nút "Xem đủ".
5. Chế độ phóng to khung phim giữ nguyên như ADR 1000 (khung sửa riêng cạnh danh sách gọn), bất kể bố cục đang chọn.

## Hệ quả

- E2E: câu đang mở ở bố cục Bảng là khung sửa nằm trong danh sách (tên nhân vật đứng trước thời gian); thêm test đổi
  bố cục, câu trước/câu sau, Alt + ↑ / ↓ và nhớ bố cục sau khi tải lại trang.
- Sửa lỗi cũ: tên nhân vật ở đầu khung sửa bị cắt ("Nhân v…") do nút có lề âm 8px mỗi bên mà `max-width: 100%`.
