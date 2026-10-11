## Chức năng trang web

### Luồng 3: Tinh chỉnh sau khi đã có kết quả

[hình: Dự án của tôi: Sửa phụ đề rồi tạo lại video | Muốn sửa gì? | Sửa hoặc rút gọn câu, tạo | giọng mới và nghe thử | Câu | Đổi giọng nhân vật ở bước 1 | Giọng | Sửa ô ma trận, dịch lại câu | bị ảnh hưởng | Xưng hô | Xem và tải về báo: video chưa có câu bạn vừa | sửa | Tạo lại video: chỉ sinh lại câu đã đổi, miễn | phí | Bản mới thay bản cũ, tải MP4]

Sửa sau khi xong chỉ sinh lại các câu bị đổi và không tốn credit.

##### ▸ Chi tiết các bước và API

1. Mở Phim mẫu 01 (completed, run_no 1) từ Dự án của tôi, menu Thao tác khác chọn 'Sửa phụ đề rồi tạo lại video · Miễn phí': mở Duyệt phụ đề.
2. seg_00031 nói vội và có nhãn Hơi dài: bấm 'Rút gọn giúp tôi' (POST …/segments/seg_00031/shorten); câu chuyển tts.stale true và nhãn Cần đọc lại giọng. Bấm 'Tạo giọng mới và nghe thử': trang gửi POST /api/v1/jobs/job_7k2m9qxa/segments/seg_00031/synthesize, khi task.updated báo done thì tự phát giọng mới và thanh độ dài báo Vừa khít.
3. Giọng của Nhân vật 2 chưa ổn: mở bước Thông tin nhân vật trên thanh hành trình, đổi sang 'Chọn một giọng có sẵn' với voice_9t4w6p2c (PATCH /api/v1/jobs/job_7k2m9qxa/speakers/spk_1); mọi câu của spk_1 chuyển tts.stale.
4. Lão Trương nên gọi Nhân vật 3 là 'cậu' thay vì 'sếp': mở bước Ma trận xưng hô, sửa ô đó; PUT /api/v1/jobs/job_7k2m9qxa/address-matrix trả stale_segments 4, bấm Tiếp tục thì approve chạy retranslate 4 câu (câu đã sửa tay chỉ gắn Cần kiểm tra), miễn phí.
5. Ở Xem và tải về có banner 'Video chưa có câu bạn vừa sửa'; bấm 'Xem câu đã sửa và tạo lại video' rồi 'Tạo lại video với các thay đổi': POST /api/v1/jobs/job_7k2m9qxa/rerun với from_stage tts và only_stale true trả 202 kèm stale_segments, trang báo 'Miễn phí, không trừ credit'.
6. Worker chỉ sinh lại các câu stale rồi mix ra output/r2/; khi xong bản mới thay bản cũ ở trang Xem và tải về, bấm Tải video MP4 để lấy video mới.

