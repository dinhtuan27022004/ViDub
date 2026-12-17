## Chức năng trang web

### Luồng 3: Tinh chỉnh sau khi đã có kết quả

Lồng tiếng trước, sửa sau (docs/adr/1010): mọi chức năng chỉnh sửa gom trong nút “Cài đặt” của trang video (hàng
icon: Nhân vật và giọng, Sửa phụ đề và xưng hô, Nhận lại nhân vật, Dịch lại cả video).

[hình: Trang video: bấm Cài đặt | Muốn sửa gì? | Nhân vật và giọng: đổi tên, chọn giọng, gộp, tách | Sửa phụ đề:
sửa hoặc rút gọn câu, tạo giọng mới và nghe thử, đổi xưng hô ngay ở câu (phụ đề sửa theo) | Câu nên
xem lại: mở Sửa phụ đề lọc sẵn | Làm lại: nhận lại nhân vật, dịch lại cả video | Tạo lại video: chỉ sinh lại câu đã
đổi, miễn phí | Bản mới thay bản cũ, tải MP4]

Sửa sau khi xong chỉ sinh lại các câu bị đổi và không tốn credit. Nhận lại nhân vật hay dịch lại cả video cũng miễn
phí vì video đã được trả (cùng giọng).

##### ▸ Chi tiết các bước và API

1. Mở Phim mẫu 01 (completed, run_no 1) từ Dự án của tôi: mở trang video /jobs/job_7k2m9qxa/result. Bấm Cài đặt:
   hàng icon hiện Nhân vật và giọng, Sửa phụ đề và xưng hô, Nhận lại nhân vật, Dịch lại cả video (docs/adr/1033).
   Banner của trang báo câu nên xem lại (ví dụ 7 câu: 2 câu xưng hô có thể chưa khớp, 5 câu dài so với lúc nhân vật
   nói).
2. Bấm 'Xem các câu này': mở Sửa phụ đề với ?can-xem-lai chỉ hiện 7 câu đó. seg_00031 có nhãn Hơi dài: bấm 'Rút
   gọn giúp tôi' (POST …/segments/seg_00031/shorten); câu chuyển tts.stale true và nhãn Cần đọc lại giọng. Bấm 'Tạo
   giọng mới và nghe thử': POST /api/v1/jobs/job_7k2m9qxa/segments/seg_00031/synthesize, khi task.updated báo done
   thì tự phát giọng mới.
3. Giọng của Nhân vật 2 chưa ổn: mở Nhân vật và giọng, chọn Nhân vật 2 ở danh sách bên trái, bấm 'Giọng có sẵn'
   rồi chọn voice_9t4w6p2c; giọng được lưu ngay (PATCH /api/v1/jobs/job_7k2m9qxa/speakers/spk_1), kèm Hoàn tác;
   mọi câu của spk_1 chuyển tts.stale (docs/adr/1032).
4. Lão Trương nên gọi Nhân vật 3 là 'cậu' thay vì 'sếp': trong Sửa phụ đề mở một câu Lão Trương nói với Nhân vật
   3, bấm dòng 'Xưng hô · với Nhân vật 3: gọi “sếp” · xưng “tôi”', chọn 'cậu' (hộp báo 'Sẽ sửa 4 câu') rồi bấm 'Đổi
   xưng hô'. Web gửi PUT /api/v1/jobs/job_7k2m9qxa/address-matrix (stale_segments 4) rồi approve luôn; một task
   retranslate sửa 4 câu, câu đã sửa tay chỉ đổi từ xưng hô, phần còn lại giữ nguyên (docs/adr/1033), miễn phí.
   Nút 'Xưng hô' ở đầu danh sách câu mở bảng mọi cặp; đóng bảng là áp dụng.
5. Hệ thống tách nhầm số nhân vật: ở Cài đặt chọn 'Nhận lại nhân vật' (POST rerun from_stage diarize,
   keep_manual_edits true): báo 'Miễn phí, không trừ credit', job chạy lại từ diarize tới completed, câu sửa tay giữ
   nguyên.
6. Ở trang video có banner 'Video chưa có câu bạn vừa sửa'; bấm 'Tạo lại video': POST
   /api/v1/jobs/job_7k2m9qxa/rerun với from_stage tts và only_stale true trả 202 kèm stale_segments. Worker chỉ sinh
   lại các câu stale rồi mix ra output/r2/; khi xong bản mới thay bản cũ ở trang video.
