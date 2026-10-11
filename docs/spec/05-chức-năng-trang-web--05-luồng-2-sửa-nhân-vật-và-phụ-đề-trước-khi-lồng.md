## Chức năng trang web

### Luồng 2: Sửa nhân vật và phụ đề trước khi lồng

[hình: Mở Thông tin nhân vật | Nhân vật có vấn đề? | Chọn lại đoạn mẫu | Đoạn mẫu chưa rõ | Gộp nhân vật | Tách nhầm | Ổn | Tiếp tục qua Ma trận xưng hô như luồng 1 | Câu trong Duyệt phụ đề có vấn đề? | Dịch giúp tôi | Chưa có lời Việt | Rút gọn giúp tôi (một hoặc | nhiều câu) | Hơi dài | Nghe thử giọng Việt | Muốn nghe | Ổn | Bấm Tiếp tục: còn câu thiếu lời? | Báo câu còn thiếu kèm nút mở | câu đó | Còn | Đủ | Lồng tiếng rồi mở trang Hoàn thành]

Các nút trợ giúp ở bước 1 và bước 3; chỉ khi mọi câu có lời tiếng Việt thì mới lồng tiếng được.

##### ▸ Chi tiết các bước và API

1. Ở Thông tin nhân vật, tab Nhân vật 3 có dấu 'đoạn mẫu chưa rõ': mở Thêm, Chọn lại đoạn mẫu, chọn hai câu rõ lời tổng 7 giây; trang gửi PUT /api/v1/jobs/job_7k2m9qxa/speakers/spk_2/ref-audio, thẻ báo đã đổi đoạn mẫu.
2. Hệ thống tách nhầm một người thành spk_3: mở Thêm, Gộp nhân vật, gộp spk_3 vào spk_1 (POST /api/v1/jobs/job_7k2m9qxa/speakers/merge); Tóm tắt cập nhật phần trăm lời thoại. Bấm Tiếp tục, qua Ma trận xưng hô như luồng 1.
3. Ở Duyệt phụ đề, seg_00013 có nhãn Chưa có lời Việt: bấm 'Dịch giúp tôi', POST /api/v1/jobs/job_7k2m9qxa/segments/seg_00013/retranslate trả 202 kèm task, trang ghi 'Đang dịch câu này', lời mới theo từ gọi của ma trận về qua segment.updated; chưa ưng thì bấm Hoàn tác.
4. seg_00031 có nhãn Hơi dài vì bản dịch 52 ký tự vượt vi_max_chars 46: bấm 'Rút gọn giúp tôi', POST /api/v1/jobs/job_7k2m9qxa/segments/seg_00031/shorten trả 202, lời mới vừa khít và vẫn giữ xưng hô. Còn 3 câu hơi dài thì bấm 'Rút gọn giúp tôi cả 3 câu' ở đầu danh sách (POST /api/v1/jobs/job_7k2m9qxa/segments/shorten với 3 segment_ids).
5. Bấm 'Nghe thử giọng Việt' ở một câu: POST /api/v1/jobs/job_7k2m9qxa/segments/seg_00031/synthesize trả 202, giọng thử về qua task.updated. Muốn nghe riêng một nhân vật thì tắt tiếng các track khác và Âm thanh nền trên dòng thời gian; việc này chỉ đổi ở trình phát.
6. Bấm Tiếp tục. Nếu còn câu thiếu lời thì nhận 422 REVIEW_INCOMPLETE và trang báo 'Còn 1 câu chưa có lời tiếng Việt' kèm nút mở câu đó; đủ thì nhận 202 và hộp Đang lồng tiếng chạy tới trang Hoàn thành như luồng 1.

