## Chức năng trang web

### Luồng 5: Lồng lại khi gặp sự cố

[hình: Lồng giọng gặp sự cố: hoàn 6 credit, báo bằng | lời | Chọn cách sửa | Chọn đoạn mẫu khác cho nhân | vật lỗi | Lồng lại bằng Giữ giọng nhân | vật | Lồng lại bằng giọng khác | Giữ tạm credit, chạy lại lồng giọng và ghép | Bản mới thay bản cũ ở Xem và tải về]

Ba cách sửa đều chạy lại từ bước lồng giọng; phụ đề đã duyệt giữ nguyên.

##### ▸ Chi tiết các bước và API

1. Phim mẫu 01 được lồng bằng 'Giữ giọng nhân vật · bản nhanh' (f5tts_vi) và failed ở tts với TTS_FAILED (adapter_code REF_TEXT_REQUIRED). Trang Tiến độ /jobs/job_7k2m9qxa hiện thẻ 'Chưa lồng được giọng cho Nhân vật 3', ghi '6 credit đã được hoàn lại' và 'Video dừng ở câu lúc 3:52 của Nhân vật 3'; trang không hiện tên adapter hay mã lỗi.
2. Cách 1: bấm 'Chọn đoạn mẫu khác', trang mở Thông tin nhân vật của Nhân vật 3; chọn đoạn rõ lời (PUT …/speakers/spk_2/ref-audio) rồi quay lại lồng tiếp.
3. Cách 2: bấm nút chính 'Lồng lại bằng “Giữ giọng nhân vật”': POST /api/v1/jobs/job_7k2m9qxa/rerun với from_stage tts, only_stale false và options.tts.adapter indextts2_vi trả 202 với reset_stages ['tts','mix'], giữ tạm 6 credit như lần đầu.
4. Cách 3: mở 'Lồng lại bằng giọng khác', danh sách Giọng lồng tiếng đọc GET /api/v1/system/capabilities (Giọng mới của nhóm ghi sắp có và bị khoá); chọn Giọng đọc chuẩn rồi bấm Lồng lại: rerun với options.tts.adapter mms_tts_vie, phụ đề đã duyệt giữ nguyên.
5. Theo dõi khâu tts và mix qua SSE; bản mới mix ra output/r2/ và thay bản cũ. Trang Xem và tải về chỉ có một video; nếu là Giọng đọc chuẩn thì Thông tin nhân vật hiện banner 'Video này dùng “Giọng đọc chuẩn”' kèm 'Đổi sang Giữ giọng nhân vật'.
6. Cho chương đánh giá, nhóm gọi GET /api/v1/jobs/job_7k2m9qxa/metrics với từng run_no để đặt cạnh nhau sai lệch thời lượng, tỉ lệ câu chạm ngân sách tăng tốc 1.3, UTMOS, độ giống giọng; giao diện người dùng không có bảng so sánh.

