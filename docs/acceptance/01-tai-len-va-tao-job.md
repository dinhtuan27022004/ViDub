# Nghiệm thu: Tải lên và tạo job

Sinh từ bảng chức năng của kế hoạch (`docs/spec/05-chức-năng-trang-web--01-...md`); mục **Kịch bản** giữ
nguyên văn cột Nghiệm thu. Chuẩn bị dữ liệu và cách ghi kết quả: [README](README.md).

## F01. Tải video lên và tạo job

Trang /jobs/new cho kéo thả hoặc chọn video (MP4, MKV, MOV, WEBM, tối đa 10 phút và 500 MB), chọn ngôn ngữ trong video rồi bấm 'Bắt đầu lồng tiếng'. Tracker hiện phần trăm tải lên, lỗi được báo bằng lời kèm nút xử lý, và có thể huỷ khi chưa gửi xong.

**Endpoint:** POST /api/v1/jobs

**Kịch bản:** Minh Anh (12 credit) bấm Lồng tiếng video mới ở Trang chủ: mở /jobs/new. Kéo phim_mau_01.mp4 (48,6 MB, dài 5:12), giữ Tự nhận biết rồi bấm Bắt đầu lồng tiếng: mục Tải video lên chạy tới 100%, qua Đang kiểm tra video, API trả 201, URL đổi thành /jobs/job_7k2m9qxa, chip còn 6. Chọn trailer.avi: form báo 'Chưa đọc được file này' ngay khi chọn, không có request nào được gửi; gửi file đó bằng curl thì nhận 415 UNSUPPORTED_MEDIA_TYPE. Ngắt mạng ở 62%: trang báo Mất kết nối khi đang tải lên, bấm Tải lên lại thì chạy lại từ 0%. Đang có 2 video chạy mà tạo video thứ ba: trang báo 'Bạn đang có 2 video đang xử lý', API trả 429 QUEUE_FULL với scope user, số dư không đổi.

- [ ] Đạt (ngày, người chạy, commit, máy):

## F02. Chọn ngôn ngữ nguồn hoặc tự nhận

Ô 'Ngôn ngữ trong video' cho chọn Tự nhận biết, Tiếng Anh hoặc Tiếng Trung. Video nói ngôn ngữ khác sẽ dừng và được báo bằng lời; từ GĐ2 có thể chọn lại ngôn ngữ khi lồng lại.

**Endpoint:** POST /api/v1/jobs, GET /api/v1/jobs/{job_id}, POST /api/v1/jobs/{job_id}/rerun

**Kịch bản:** Tạo job với một clip tiếng Nhật, để Tự nhận biết: job failed ở asr với LANGUAGE_NOT_SUPPORTED, Dự án của tôi ghi 'Video nói tiếng Nhật, hiện hệ thống mới nhận tiếng Anh và tiếng Trung'. Từ GĐ2, bấm Lồng lại: hộp bắt chọn ngôn ngữ trước, chọn Tiếng Trung rồi xác nhận thì rerun trả 202 và job có options.source_lang zh.

- [ ] Đạt (ngày, người chạy, commit, máy):

## F03. Tuỳ chọn xử lý và chọn adapter của job

Khi tạo video, web chỉ hỏi video và ngôn ngữ; máy chủ tự điền giọng, adapter dịch, adapter TTS và tách người nói theo mặc định. Giọng từng nhân vật chọn ở Thông tin nhân vật (F20), adapter TTS chỉ đổi khi lồng lại sau sự cố (F45).

**Endpoint:** POST /api/v1/jobs, GET /api/v1/system/capabilities

**Kịch bản:** Mở /jobs/new: form không có lựa chọn giọng, ô sửa phụ đề trước, dòng chi phí, adapter, mức thời lượng hay tách người nói. Bấm Bắt đầu lồng tiếng với phim_mau_01.mp4: job tạo ra có options.tts.adapter indextts2_vi, options.translation.adapter qwen25_hf và tts.duration_mode 2. curl POST /api/v1/jobs với options.tts.adapter f5tts_vi khi adapter này có available false: 422 INVALID_OPTIONS, số dư không đổi. curl với diarize.enabled false: mọi câu có speaker spk_0 và có refs/SPK_0.wav.

- [ ] Đạt (ngày, người chạy, commit, máy):

## F46. Job mẫu dựng sẵn

Script dựng sẵn job mẫu (Phim mẫu 02, 03, nhãn 'Ví dụ có sẵn', miễn phí, không xoá được) để hội đồng xem kết quả mà không chờ GPU. Script cũng tạo tài khoản demo, tài khoản quản trị, sổ credit và dữ liệu cho khu quản trị.

**Endpoint:** GET /api/v1/jobs/{job_id}, GET /api/v1/jobs/{job_id}/outputs, DELETE /api/v1/jobs/{job_id}

**Kịch bản:** Chạy scripts/seed_samples.py rồi đăng nhập minhanh@example.com: chip số dư 12, Dự án của tôi có 9 video, Phim mẫu 02 và 03 có nhãn Ví dụ có sẵn, Phim mẫu 01 ghi 18 credit; reconcile --check báo khớp. GET /api/v1/jobs/{job_id}/metrics?run_no=2 của Phim mẫu 01 trả số đo của r2. Khu quản trị: Tổng quan ghi 248 người dùng; xoá Phim mẫu 02 vẫn 409 SAMPLE_JOB_PROTECTED.

- [ ] Đạt (ngày, người chạy, commit, máy):

## F44. Xuất job.json qua API

Tải job.json của một job qua API để chạy module ngoài web hoặc làm fixture kiểm thử. Giao diện người dùng không có nút tải file này.

**Endpoint:** GET /api/v1/jobs/{job_id}/export

**Kịch bản:** Minh Anh gọi GET /api/v1/jobs/job_7k2m9qxa/export bằng phiên đăng nhập: 200 application/json, Content-Disposition đặt tên theo tên video (phim_mau_01.json), nội dung qua kiểm tra schemas/job.schema.json, có chỉnh sửa lời Việt mới nhất và chạy được `python -m dubcore.run tts --job-dir <thư mục chứa file> --profile dev`. Minh Anh gọi cho job của người khác: 404 JOB_NOT_FOUND. Trên giao diện người dùng không có nút tải job.json. *(Kế hoạch không ghi kịch bản; viết từ mô tả, ADR 0963.)*

- [ ] Đạt (ngày, người chạy, commit, máy):

## F47. Nhập job từ job.json

Tạo job từ video kèm job.json, bỏ qua nhận dạng hoặc dịch khi các câu đã có sẵn lời. Chỉ gọi bằng API key hoặc phiên quản trị, không ghi sổ credit, dùng để dựng dữ liệu đánh giá.

**Endpoint:** POST /api/v1/jobs/import

**Kịch bản:** Quản trị viên gửi POST /api/v1/jobs/import với video phim_mau_01.mp4 và job.json đã có text và vi ở mọi câu: 201, job mới đi qua extract rồi bỏ qua asr và translate (khâu ở trạng thái skipped), sổ credit của mọi người không đổi (reconcile --check sạch). Gửi bằng phiên của Minh Anh: 403 FORBIDDEN. job.json sai schema: 400 VALIDATION_ERROR kèm danh sách trường lỗi. *(Kế hoạch không ghi kịch bản; viết từ mô tả, ADR 0963.)*

- [ ] Đạt (ngày, người chạy, commit, máy):
