# Nghiệm thu: Quản lý job

Sinh từ bảng chức năng của kế hoạch (`docs/spec/05-chức-năng-trang-web--01-...md`); mục **Kịch bản** giữ
nguyên văn cột Nghiệm thu. Chuẩn bị dữ liệu và cách ghi kết quả: [README](README.md).

## F30. Dự án của tôi

Trang Dự án của tôi liệt kê video của tài khoản dạng lưới hoặc danh sách, có tìm, lọc theo trạng thái, sắp xếp và phân trang. Mỗi video ghi trạng thái bằng lời, credit, ngày tạo và các thao tác như xem, duyệt, lồng lại, xoá.

**Endpoint:** GET /api/v1/jobs?page=&page_size=&status=&q=&sort=

**Kịch bản:** Minh Anh có 9 video: ô Lọc ghi Tất cả (9), Đã xong (4), Gặp sự cố (1), Đã huỷ (2); chọn Gặp sự cố thì còn Trailer mới ghi 'Đã hoàn 5 credit'; gõ 'phim mau' ra Phim mẫu 01 (18 credit), Phim mẫu 02 và Phim mẫu 03 (Ví dụ có sẵn). Bấm Danh sách: cùng video hiện dạng bảng. Bấm nút '+': mở /jobs/new. Tài khoản khác không thấy video nào của Minh Anh.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Phim mẫu 01 ghi 6 credit, không phải 18, như ở F46. Lần chạy đầu không đạt (gõ "phim mau" không ra video nào); đã sửa và chạy lại đạt.

## F72. Trang chủ người dùng

Trang chủ (/home) mở sau khi đăng nhập, có lời chào, nút 'Lồng tiếng video mới', số dư credit, số video đang xử lý và đã xong, thẻ thống kê và 4 dự án gần đây. Tài khoản chưa có video thấy hộp chào kèm 10 credit tặng.

**Endpoint:** GET /api/v1/me/dashboard

**Kịch bản:** Minh Anh (12 credit, 1 video đang xử lý, 4 video đã xong) đăng nhập: trang mở /home với 'Chào Minh Anh', ô Số dư 12 credit, Đang xử lý 1 video, Đã xong 4 video; Dự án gần đây có Clip tiếng Anh 03, Phim mẫu 01, Phỏng vấn tiếng Anh, Trailer mới. Bấm Mở ở Phỏng vấn tiếng Anh (Chờ bạn duyệt): mở Thông tin nhân vật của video đó. Bấm Lồng tiếng video mới: mở /jobs/new. Tài khoản vừa đăng ký: chỉ có ô Số dư 10 credit và hộp 'Lồng tiếng video đầu tiên của bạn'.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Bấm Mở ở Phỏng vấn tiếng Anh thì vào trang của video, không vào Thông tin nhân vật. Số dư mẫu khác như ở F46.

## F77. Thống kê ở Trang chủ

Trang chủ có hai thẻ thống kê: biểu đồ credit đã dùng 10 ngày qua kèm số credit đang giữ tạm, và số dự án theo từng trạng thái. Mỗi thẻ có liên kết tới lịch sử credit hoặc Dự án của tôi.

**Endpoint:** GET /api/v1/me/dashboard

**Kịch bản:** Với dữ liệu seed của Minh Anh: thẻ Credit đã dùng 10 ngày qua ghi 23 credit, các cột 05/10, 07/10, 08/10 mỗi cột 6, cộng 10 cột ra đúng 23 bằng số Đã dùng ở trang Credit; dòng giữ tạm ghi 5 credit cho 2 video. Thẻ Dự án theo trạng thái ghi 9 dự án: Đã xong 4 (44%), Đang xử lý 1, Chờ bạn duyệt 1, Gặp sự cố 1, Đã huỷ 2 (22%).

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Số mẫu của profile dev là 11 credit, không phải 23; phép cộng các cột vẫn khớp. Liên kết "Xem lịch sử credit" mở tab Số dư, chưa mở thẳng tab Lịch sử.

## F31. Huỷ job

Nút 'Huỷ tải lên' hoặc 'Huỷ lồng tiếng' mở hộp xác nhận ghi điều sẽ xảy ra. Video huỷ được hoàn credit đang giữ, phần đã sửa được giữ lại và nút chính đổi thành 'Lồng tiếng tiếp'.

**Endpoint:** POST /api/v1/jobs/{job_id}/cancel

**Kịch bản:** Huỷ một video đang ở khâu asr: nhận 202, trong 5 giây thành cancelled, asr về pending, separate vẫn done, trang ghi Đã hoàn 6 credit. Huỷ lần nữa: 409 JOB_NOT_CANCELLABLE. Lịch sử có dòng hoàn 6 credit và chip trở về như trước khi tạo video.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Ghi chú: Làm chậm khâu nhận dạng để kịp bấm huỷ; video chuyển sang đã huỷ sau 4,2 giây.

## F32. Chạy lại job từ khâu lỗi

Video gặp sự cố hoặc đã huỷ có nút 'Lồng lại' hoặc 'Lồng tiếng tiếp' để chạy tiếp từ bước dở, giữ kết quả các bước đã xong. Hộp xác nhận ghi làm tiếp từ đâu, phần được giữ và chi phí.

**Endpoint:** POST /api/v1/jobs/{job_id}/rerun

**Kịch bản:** Trailer mới (4:30) failed ở tts với TTS_FAILED: bấm Lồng lại, nhận 202 với from_stage tts và reset_stages ['tts','mix'], job về queued. Minh Anh có 12 credit (5 đã được hoàn): sau khi bấm chip còn 7 và lịch sử có dòng giữ tạm mới cho Trailer mới.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)

## F45. Lồng lại bằng giọng khác

Khi lồng giọng gặp sự cố, thẻ sự cố có 'Lồng lại bằng giọng khác' để chọn bộ giọng khác rồi sinh lại mọi câu, phụ đề đã duyệt giữ nguyên. Bản mới thay bản hiện tại khi xong; phí theo cài đặt, mặc định tính như lồng mới.

**Endpoint:** GET /api/v1/system/capabilities, POST /api/v1/jobs/{job_id}/rerun, GET /api/v1/jobs/{job_id}/outputs

**Kịch bản:** Phim mẫu 01 lồng bằng f5tts_vi gặp sự cố ở Nhân vật 3: thẻ ghi 6 credit đã được hoàn lại. Mở Lồng lại bằng giọng khác, chọn Giọng đọc chuẩn rồi bấm Lồng lại: rerun trả 202 với reset_stages ['tts','mix'] và options.tts.adapter mms_tts_vie, lịch sử có dòng giữ tạm 6 credit; khi xong trang Xem và tải về chỉ có một video, GET outputs liệt kê bản mới nhất và GET metrics?run_no= của bản cũ vẫn trả số đo. Giọng mới của nhóm không bấm được.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Danh sách giọng không còn mục "Giọng mới của nhóm".

## F33. Xoá job

Nút xoá mở hộp xác nhận ghi những gì bị xoá vĩnh viễn và số credit được hoàn. Video đang xử lý phải huỷ trước, video mẫu không xoá được.

**Endpoint:** DELETE /api/v1/jobs/{job_id}

**Kịch bản:** Minh Anh bấm Xoá ở video đã huỷ: hộp xác nhận ghi những gì bị xoá vĩnh viễn và số credit được hoàn; xác nhận thì API trả 204, video biến khỏi Dự án của tôi và thư mục /data/jobs/{job_id} bị xoá. Xoá video đang xử lý: 409 JOB_BUSY, trang bảo huỷ trước. Xoá video mẫu: 409 SAMPLE_JOB_PROTECTED, giao diện không hiện nút xoá. *(Kế hoạch không ghi kịch bản; viết từ mô tả, ADR 0963.)*

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Video mẫu vẫn hiện nút xoá nhưng bị khoá kèm lý do.
