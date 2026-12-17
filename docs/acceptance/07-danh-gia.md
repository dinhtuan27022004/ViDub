# Nghiệm thu: Đánh giá

Sinh từ bảng chức năng của kế hoạch (`docs/spec/05-chức-năng-trang-web--01-...md`); mục **Kịch bản** giữ
nguyên văn cột Nghiệm thu. Chuẩn bị dữ liệu và cách ghi kết quả: [README](README.md).

## F35. Chỉ số chất lượng của từng lần chạy

Giao diện người dùng không có trang hay thẻ chất lượng. Backend vẫn lưu số đo của từng lần chạy (sai lệch thời lượng, độ to, thời gian xử lý, UTMOS…) cho chương đánh giá và khu quản trị, xem qua API.

**Endpoint:** GET /api/v1/jobs/{job_id}/metrics?run_no=

**Kịch bản:** Sau khi job_4n8w2c5r có lượt r2, GET /api/v1/jobs/job_4n8w2c5r/metrics?run_no=2 trả số đo của r2 (sai lệch thời lượng, LUFS, thời gian từng khâu); run_no không có: 404. Giao diện người dùng không có trang hay thẻ chất lượng. *(Kế hoạch không ghi kịch bản; viết từ mô tả, ADR 0963.)*

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)

## F36. Bộ bài nghe MOS

Bộ bài nghe MOS được tạo bằng script: 'Bộ chính v1' gồm 30 câu × 6 giọng, xếp theo hình vuông Latin để mỗi người nghe 30 đoạn. Trang /admin/eval liệt kê các bộ và cho chia sẻ link khảo sát.

**Endpoint:** GET /api/v1/eval/mos/sets

**Kịch bản:** Chạy build_mos_set cho set_4m8q2x7c: /data/eval/mos/set_4m8q2x7c/ có 180 đoạn; /admin/eval ghi Bộ chính v1 · 30 câu thoại · 6 giọng và 14 người đã tham gia, cần thêm 6 người để đủ mức tối thiểu 20. Bấm Sao chép link: nhận link /eval/set_4m8q2x7c. Bộ thử nghiệm ghi Đã đóng và không có link chia sẻ.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Ghi chú: Bộ câu dựng bằng script với âm thanh tổng hợp; mã bộ khác kịch bản.

## F37. Trang chấm MOS ẩn danh

Người nghe mở link chấm MOS không cần đăng nhập, qua 4 bước: Bắt đầu, Kiểm tra tai nghe, Nghe và trả lời, Hoàn tất. Mỗi câu chấm 1–5 về độ tự nhiên, giống giọng gốc, khớp khẩu hình mà không biết hệ thống nào sinh ra; bỏ dở thì làm tiếp được.

**Endpoint:** POST /api/v1/eval/mos/sessions, GET /api/v1/eval/mos/sessions/{session_id}, POST /api/v1/eval/mos/sessions/{session_id}/ratings, GET /api/v1/eval/mos/items/{item_id}/audio?session=

**Kịch bản:** Mở /eval/set_4m8q2x7c trong cửa sổ ẩn danh, nhập biệt danh 'Hội đồng 1', qua kiểm tra tai nghe: trang ghi Câu 1/30. Chấm 7 câu rồi đóng trang, mở lại: trang mời Làm tiếp từ câu 8. Câu không kèm đoạn phim chỉ có 2 câu hỏi. Chấm hết 30 câu: màn Hoàn tất ghi Đã trả lời 30/30 câu và mã dạng XXXX-XXXX.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Ghi chú: Bộ câu dùng âm thanh tổng hợp, chỉ kiểm luồng làm khảo sát; không phải kết quả MOS.

## F38. Kết quả MOS và xuất CSV

Tab Kết quả trên /admin/eval hiện điểm trung bình 1–5 của 6 giọng theo từng câu hỏi, ghi 'chưa đủ chắc' khi khoảng tin cậy chồng nhau, và cho tải CSV. Quản trị viên xoá được lượt chấm khi người nghe gửi mã xin rút.

**Endpoint:** GET /api/v1/eval/mos/results?set_id=&format=json\|csv, DELETE /api/v1/admin/eval/mos/responses/{response_code}

**Kịch bản:** Với dữ liệu seed: Kết quả ghi 14 người, 420 lượt chấm, mỗi giọng 70 lượt; Tải kết quả (CSV) cho file có 6 dòng giọng và 3 cột điểm. Xoá lượt 5Q8W-2E3R: API trả 204, số người còn 13 và số lượt còn 390; mở lại link trên máy người đó thì trang báo Không tìm thấy phần bạn làm dở.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Ghi chú: 14 người và 420 lượt chấm là dữ liệu giả để kiểm phép tính; không phải kết quả MOS.
