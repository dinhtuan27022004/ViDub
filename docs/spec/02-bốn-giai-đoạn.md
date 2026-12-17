## Bốn giai đoạn

Dựng hệ thống chạy được đầu-cuối trước bằng model có sẵn, mọi khâu cắm theo adapter. Fine-tune bắt đầu khi đã có hệ thống và bảng số liệu baseline để so sánh. Trong giai đoạn 1, dữ liệu được chuẩn bị song song nhưng chưa huấn luyện.

Giai đoạn 1

### Hệ thống chạy được với model có sẵn

- Cả nhóm chốt job.json, OpenAPI nháp và giao diện adapter cho 7 khâu
- Adapter cho các khâu dùng model có sẵn, CLI chạy đầu-cuối một đoạn phim, rồi API và worker
- Trạng thái `awaiting_speakers`, endpoint ma trận, `address_suggest` bản đơn giản, prompt dịch theo ma trận (làm sớm vì ma trận chặn khâu dịch)
- Cắm adapter IndexTTS2 tiếng Việt cộng đồng, F5-TTS tiếng Việt, viXTTS; song song đăng ký, lọc, chuẩn hoá dữ liệu, kiểm tra tokenizer
- Dựng web MVP theo prototype trên API giả lập, gồm Thông tin nhân vật, Ma trận xưng hô, Duyệt phụ đề; rồi nối API thật
- Chạy bảng baseline cho mọi adapter

Xong khi: tải một video lên web, qua Thông tin nhân vật và Ma trận xưng hô, ra video tiếng Việt; có bảng metric baseline cho từng adapter TTS.

Giai đoạn 2

### Fine-tune và hoàn thiện

- Port trainer sang 2.5, fine-tune thử 20 đến 30 giờ, qua cổng kiểm tra, rồi fine-tune bản chính kèm embedding thời lượng (mức 3)
- Mỗi checkpoint đăng ký thành adapter `indextts25_vi` và tự chạy benchmark
- Diarization, gộp câu, mẫu giọng sạch, dịch theo ngữ cảnh, hoàn thiện gợi ý xưng hô, tác vụ `shorten`, `/me/dashboard`, trộn âm, API cho các màn còn lại
- Chế độ `clone_per_line` trong adapter TTS
- "Rút gọn giúp tôi", thống kê Trang chủ, các màn còn lại của khu người dùng, khu quản trị, gán nhãn tay cho bộ test

Xong khi: checkpoint tiếng Việt chính huấn luyện xong và mỗi khâu có số đo trên bộ test.

Giai đoạn 3

### Tích hợp và đánh giá

- Đổi cấu hình TTS sang checkpoint fine-tune, không sửa code pipeline
- Chạy benchmark đầy đủ cho mọi adapter TTS, so sánh mức thời lượng 1 và 3
- Tổ chức đợt chấm MOS trên web, phân tích kết quả
- Hoàn thiện demo trên máy demo

Xong khi: đóng băng tính năng và có đủ bảng số liệu cho báo cáo.

Giai đoạn 4

### Báo cáo và bảo vệ

- Viết các chương báo cáo
- Ghép báo cáo và slide, quay video demo
- Tập dượt bảo vệ, chuẩn bị câu hỏi phản biện

Xong khi: nộp báo cáo, slide, mã nguồn và video demo.

ADAPTER-START

