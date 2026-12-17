# 1032. Trang Nhân vật và giọng: một trang cho cả UC07, lưu ngay

- Trạng thái: chấp nhận (10/12/2026, theo yêu cầu "luồng cài đặt này khó hiểu, bất tiện, nhiều thông tin thừa;
  làm theo UC và sơ đồ, luồng chưa hợp lý thì sửa luôn"; bỏ hiện độ tuổi theo yêu cầu cùng ngày)
- Thay cho: phần trang Thông tin nhân vật của 1010 (bản nháp + "Lưu thay đổi", thẻ Tóm tắt) và chỗ hiện khối story
  ở trang nhân vật của 1011
- Phạm vi: web (pages/SpeakersPage, components/Speakers, components/Address/StorySummary, storyModel), e2e
  speakers, Chương II (Bảng 2.10 UC07, Bảng 2.11 UC08, yêu cầu chức năng, bảng thực thể, bảng màn hình)

## Bối cảnh

Trang cũ cao gần 2000 px với một clip 22 giây, gồm 9 khối luôn mở:
- tên, số câu và phần lời thoại lặp ba lần (dải tab, đầu thẻ, thẻ Tóm tắt);
- danh sách chọn đoạn mẫu liệt kê mọi câu (phim dài có hàng trăm câu);
- khung Nghe thử, form Lưu vào Giọng đọc và khối Gộp nhân vật luôn hiện;
- thẻ "Máy hiểu kịch bản" ghi từ gọi do máy đọc lần đầu, nên lệch với ma trận xưng hô sau khi người dùng sửa.
  Ví dụ job_mf0ecd1r: thẻ ghi "cô" trong khi ma trận đã là "anh".

Thêm vào đó có hai kiểu lưu: tên và cách đọc phải bấm "Lưu thay đổi", còn gộp, đổi mẫu và lưu giọng thì ghi ngay.
UC07 cũng bị chia ra hai màn hình: gộp ở trang này, tách và chuyển câu ở Sửa phụ đề. Kết thúc luồng phải về trang
video rồi mới tạo lại được.

## Quyết định

1. **Hai cột.** Bên trái là danh sách nhân vật (tab dọc): tên, giới tính, phần lời thoại, và nhãn giọng khi khác
   giọng gốc. Bên phải là chi tiết nhân vật đang chọn. Bỏ dải tab ngang và thẻ Tóm tắt. Không hiện nhóm tuổi; máy
   vẫn dùng nhóm tuổi khi chọn xưng hô.
2. **Mọi thay đổi được lưu ngay** (PATCH từng nhân vật) và có thông báo kèm Hoàn tác (PATCH trả lại giá trị cũ):
   - tên lưu khi rời ô hoặc bấm Enter; Esc bỏ chữ đang gõ;
   - "Giọng có sẵn" chỉ lưu khi đã chọn một giọng, nên không còn trạng thái "chưa có giọng nên chưa lưu được".
3. **Hai nguồn giọng:** Giọng gốc của nhân vật hoặc Giọng có sẵn. "Theo từng câu" (clone_per_line) thành ô tích
   phụ dưới Giọng gốc. Nghe thử nằm ngay dưới phần giọng.
4. **Danh sách "Câu thoại" dùng chung cho các việc với câu.** Người dùng tích câu rồi chọn ở thanh dưới:
   - "Dùng làm đoạn mẫu" (PUT ref-audio);
   - "Chuyển sang…", gồm các nhân vật khác (assign) và "Tách thành nhân vật mới" (split).

   API đã nhận nhiều câu một lúc nên máy chủ không đổi. Danh sách hiện 6 câu đầu, có nút "Xem tất cả". Sửa phụ đề
   vẫn giữ đổi người nói từng câu (UC09).
5. **Gộp nhân vật và Lưu vào Giọng đọc chuyển vào menu "Thêm"** ở đầu thẻ, bấm mới mở. Câu xác nhận gộp không còn
   ghi "không tách lại được", vì giờ chuyển câu ngược lại được.
6. **Thanh "Tạo lại video" dính đáy trang** khi job đã xong mà `outputs_stale`. Thanh gọi đúng rerun từ tts, chỉ
   câu cũ (như UC09), rồi mở trang video.
7. **Khối story chuyển sang đầu ngăn Cách xưng hô (UC08)** thành phần thu gọn "Máy hiểu gì về phim": tóm tắt, bối
   cảnh, giới tính, vai, quan hệ và vai trên. Phần này không nhắc lại từ gọi và tự xưng: ma trận là nguồn duy nhất.

Menu Cài đặt của trang video giữ hàng biểu tượng như hiện tại (đã mô tả ở Chương II mục giao diện).

## Hệ quả

- UC07 làm trọn trên một trang, đúng biểu đồ use case chi tiết (Hình 2.8, không phải vẽ lại). Kịch bản Bảng 2.10
  viết lại theo luồng mới, có thêm ngoại lệ 4.2 (giọng vừa bị xoá). Bảng 2.11 thêm phần "Máy hiểu gì về phim".
- Lưu ngay nên mỗi lần đổi là một PATCH; giọng đã đổi thì câu được đánh dấu đọc lại ngay, Hoàn tác đánh dấu lại
  theo giọng cũ.
- Thanh Tạo lại video trùng chức năng với banner của trang video; hai nơi dùng chung API và báo giá.
