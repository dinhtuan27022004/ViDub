## Chức năng trang web

### Luồng 3: Tinh chỉnh sau khi đã có kết quả

Lồng tiếng trước, sửa sau (docs/adr/1010): mọi chức năng chỉnh sửa gom trong ngăn kéo “Cài đặt video” của trang
video (nút Cài đặt cạnh trình phát).

[hình: Trang video: bấm Cài đặt | Muốn sửa gì? | Nhân vật và giọng: đổi tên, chọn giọng, gộp, tách | Sửa phụ đề:
sửa hoặc rút gọn câu, tạo giọng mới và nghe thử | Cách xưng hô: sửa ô ma trận, dịch lại câu bị ảnh hưởng | Câu nên
xem lại: mở Sửa phụ đề lọc sẵn | Làm lại: nhận lại nhân vật, dịch lại cả video | Tạo lại video: chỉ sinh lại câu đã
đổi, miễn phí | Bản mới thay bản cũ, tải MP4]

Sửa sau khi xong chỉ sinh lại các câu bị đổi và không tốn credit. Nhận lại nhân vật hay dịch lại cả video cũng miễn
phí vì video đã được trả (cùng giọng).

##### ▸ Chi tiết các bước và API

1. Mở Phim mẫu 01 (completed, run_no 1) từ Dự án của tôi: mở trang video /jobs/job_7k2m9qxa/result. Bấm Cài đặt:
   ngăn kéo hiện Nhân vật và giọng, Sửa phụ đề, Cách xưng hô, Câu nên xem lại (ví dụ 7 câu: 2 câu xưng hô có thể
   chưa khớp, 5 câu dài so với lúc nhân vật nói), Làm lại và nút Tạo lại video với các thay đổi.
2. Bấm 'Xem các câu này': mở Sửa phụ đề với ?can-xem-lai chỉ hiện 7 câu đó. seg_00031 có nhãn Hơi dài: bấm 'Rút
   gọn giúp tôi' (POST …/segments/seg_00031/shorten); câu chuyển tts.stale true và nhãn Cần đọc lại giọng. Bấm 'Tạo
   giọng mới và nghe thử': POST /api/v1/jobs/job_7k2m9qxa/segments/seg_00031/synthesize, khi task.updated báo done
   thì tự phát giọng mới.
3. Giọng của Nhân vật 2 chưa ổn: mở Nhân vật và giọng, đổi sang 'Chọn một giọng có sẵn' với voice_9t4w6p2c rồi bấm
   Lưu thay đổi (PATCH /api/v1/jobs/job_7k2m9qxa/speakers/spk_1); mọi câu của spk_1 chuyển tts.stale.
4. Lão Trương nên gọi Nhân vật 3 là 'cậu' thay vì 'sếp': mở Cách xưng hô, sửa ô đó; PUT
   /api/v1/jobs/job_7k2m9qxa/address-matrix trả stale_segments 4, bấm Áp dụng thì approve chạy retranslate 4 câu
   (câu đã sửa tay chỉ gắn Cần kiểm tra), miễn phí.
5. Hệ thống tách nhầm số nhân vật: ở Cài đặt chọn 'Nhận lại nhân vật' (POST rerun from_stage diarize,
   keep_manual_edits true): báo 'Miễn phí, không trừ credit', job chạy lại từ diarize tới completed, câu sửa tay giữ
   nguyên.
6. Ở trang video có banner 'Video chưa có câu bạn vừa sửa'; bấm 'Tạo lại video': POST
   /api/v1/jobs/job_7k2m9qxa/rerun với from_stage tts và only_stale true trả 202 kèm stale_segments. Worker chỉ sinh
   lại các câu stale rồi mix ra output/r2/; khi xong bản mới thay bản cũ ở trang video.
