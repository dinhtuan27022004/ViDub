# Nghiệm thu: Theo dõi tiến độ

Sinh từ bảng chức năng của kế hoạch (`docs/spec/05-chức-năng-trang-web--01-...md`); mục **Kịch bản** giữ
nguyên văn cột Nghiệm thu. Chuẩn bị dữ liệu và cách ghi kết quả: [README](README.md).

## F05. Tiến độ theo thời gian thực

Trang tiến độ có tracker 5 mục từ Tải video lên tới Thông tin nhân vật, mỗi mục ghi trạng thái bằng lời, kèm phần trăm tổng và thời gian còn lại. Xử lý xong, trang tự chuyển sang Thông tin nhân vật; không hiện tên khâu hay mã lỗi.

**Endpoint:** GET /api/v1/jobs/{job_id}/events, GET /api/v1/jobs/{job_id}

**Kịch bản:** Tạo job phim_mau_01: 5 mục của tracker lần lượt Xong mà không cần tải lại trang; job.status awaiting_speakers đến thì sau 1,5 giây trang mở /jobs/job_7k2m9qxa/speakers. Ngắt mạng trình duyệt 20 giây khi đang chạy asr rồi nối lại: trang tự kết nối, nhận bù sự kiện, trạng thái các mục khớp với GET /api/v1/jobs/job_7k2m9qxa.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Danh sách có 8 bước và xong thì mở thẳng trang xem video, không dừng ở Thông tin nhân vật (ADR 1010). Lúc mất mạng trang hiện "Mất kết nối", có mạng thì tự nối lại.

## F06. Gợi ý xử lý khi video gặp sự cố

Khi video gặp sự cố, thẻ sự cố đổi mã lỗi thành lời dễ hiểu: tiêu đề, lý do, vị trí dừng và phần được giữ. Thẻ có nút 'Chọn đoạn mẫu khác' và 'Lồng lại bằng giọng khác'.

**Endpoint:** GET /api/v1/jobs/{job_id}, GET /api/v1/jobs/{job_id}/events, POST /api/v1/jobs/{job_id}/rerun

**Kịch bản:** Phim mẫu 01 lồng bằng f5tts_vi failed ở tts với adapter_code REF_TEXT_REQUIRED: thẻ ghi 'Chưa lồng được giọng cho Nhân vật 3' và '6 credit đã được hoàn lại', có Chọn đoạn mẫu khác, Lồng lại bằng giọng khác và nút chính Lồng lại bằng “Giữ giọng nhân vật”; trang không có chữ f5tts_vi hay TTS_FAILED.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Gây lỗi bằng cách làm hỏng file mẫu giọng, không phải REF_TEXT_REQUIRED; sự cố rơi vào Nhân vật 1.
