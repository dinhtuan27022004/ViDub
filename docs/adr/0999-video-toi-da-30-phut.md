# 0999. Video đầu vào tối đa 30 phút và 2048 MB

- Trạng thái: chấp nhận (13/10/2026, theo yêu cầu "cho phép video dài 30 phút")
- Phạm vi: server (settings, lỗi, mô tả API), nginx, configs/pipeline.yaml (timeout khâu), web (giới hạn dự phòng,
  lời báo), docs/spec (06, 07)

## Bối cảnh

Kế hoạch giới hạn video 600 giây và 500 MB. Video 30 phút 1080p thường nặng 500 MB đến 1,5 GB, nên chỉ nâng độ dài
thì phần lớn video vẫn bị chặn ở dung lượng. Timeout khâu trong `configs/pipeline.yaml` đặt cho video 10 phút; đo
thật trên các job đã chạy (job_stages.elapsed_sec chia độ dài video): tts tới 1,95 lần, translate 0,78, asr 0,61,
diarize 0,39, separate 0,28, mix 0,08, extract 0,03. Với video 30 phút, tts có thể cần khoảng 58 phút, sát timeout
cũ 3600 giây.

## Quyết định

1. `MAX_MEDIA_DURATION_SEC` mặc định 1800, `MAX_UPLOAD_MB` mặc định 2048 (vẫn đặt lại được bằng biến môi trường);
   nginx `client_max_body_size 2100m`.
2. Timeout khâu: extract 900, separate 3600, asr 3600, diarize 3600, translate 3600, tts 7200, mix 1800 giây.
   Runner vẫn lấy min(timeout của khâu, 3 × độ dài video + 600 giây), nên video ngắn giữ hạn chặt như cũ;
   visibility timeout của Celery tự theo `MAX_MEDIA_DURATION_SEC`.
3. Web đọc giới hạn từ `GET /system/capabilities` như cũ; chỉ đổi giới hạn dự phòng (`DEFAULT_LIMITS`) và các câu
   ghi cứng "10 phút" (lời báo MEDIA_TOO_LONG, bước 1 ở trang Dự án của tôi trống).

## Hệ quả

- Một job 30 phút chiếm khoảng 3 đến 6 GB đĩa (ước theo 1 đến 2 GB cho 10 phút) và giữ GPU lâu gấp ba; hàng đợi
  vẫn tối đa 5 job đang chạy toàn hệ thống, 2 job mỗi tài khoản.
- Credit tính theo phút như cũ: video 30 phút tốn gấp ba video 10 phút.
- Số timeout là ước lượng từ video tới 158 giây; cần đo lại trên video 30 phút thật.
