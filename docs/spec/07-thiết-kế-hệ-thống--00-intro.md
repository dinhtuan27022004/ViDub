## Thiết kế hệ thống

Hệ thống là một ứng dụng web chạy trên một máy có GPU, đóng gói bằng Docker Compose gồm 6 dịch vụ: nginx, api, postgres, redis, worker-cpu và worker-gpu. Trình duyệt chạy SPA React và gọi REST API FastAPI dưới /api/v1 qua Nginx. API lưu metadata vào PostgreSQL, lưu file dưới /data/jobs/{job_id}/ và nhờ orchestrator đẩy từng khâu vào hàng đợi Celery trên Redis: cpu cho extract và mix, gpu cho separate, asr, diarize, translate và tts, gpu_interactive cho tác vụ lẻ như dịch giúp một câu, rút gọn câu, gợi ý xưng hô hay tạo giọng mới cho một câu. Mỗi lúc chỉ một job chạy trên pipeline, các job khác chờ ở queued theo thứ tự tạo. Duyệt luôn bật: mọi job dừng hai lần chờ người dùng, ở awaiting_speakers sau diarize (Thông tin nhân vật và Ma trận xưng hô) và ở awaiting_review sau translate (Duyệt phụ đề). Mọi khâu viết theo dạng adapter có cùng giao diện run(job_dir, cfg, progress), đăng ký trong registry và được chọn bằng configs/pipeline.yaml cộng file profile (dev, gpu12, gpu24), nên đổi model chỉ cần sửa cấu hình. Riêng adapter TTS và adapter dịch còn chọn được theo từng job qua options.tts.adapter và options.translation.adapter; web không gửi adapter khi tạo job nên máy chủ dùng mặc định; so sánh nhiều TTS trên cùng một video làm bằng rerun đổi options.tts.adapter từ CLI, script và benchmark, không có chọn bản trên web. Mỗi adapter khai báo một môi trường Python riêng (thư mục envs/<adapter>/ ghim phiên bản, venv dựng bằng uv) vì các thư viện TTS xung đột phụ thuộc. Runner gọi tiến trình con python -m dubcore.run <stage> bằng python của venv đó: nạp model, xử lý cả job, ghi file rồi thoát. Cách này giải phóng VRAM chắc chắn, cho phép huỷ bằng kill và cho phép cắm nhiều TTS (indextts2_vi, f5tts_vi, vixtts, indextts25_base, sau fine-tune thêm indextts25_vi, mms_tts_vie là could). Lớp thời lượng (none, regenerate, native, post_stretch) dùng chung cho mọi adapter TTS. job.json là hợp đồng dữ liệu giữa các khâu, còn PostgreSQL là nguồn đúng cho web. Hai bên đồng bộ ở hai điểm cố định: xuất DB ra job.json trước một khâu khi có chỉnh sửa mới, nhập job.json vào DB khi khâu xong. Tiến độ đi từ tiến trình con qua một kênh riêng tới runner, vào Redis Stream events:{job_id}, rồi API đẩy về trình duyệt bằng SSE và gửi bù theo Last-Event-ID. Worker gửi heartbeat mỗi 10 giây và chạy reconcile khi khởi động. Khi không có GPU tại chỗ, phiên bản 1 chạy các khâu GPU theo lô trên Colab hoặc Kaggle bằng file zip. Bộ benchmark dùng chung (python -m dubcore.bench, dữ liệu ở /data/eval/bench và /data/eval/runs) chạy mọi adapter trên cùng bộ test và cùng metric. Thứ tự làm: GĐ1 dựng hệ thống chạy được đầu-cuối với model có sẵn (CLI đầu-cuối trước, rồi web MVP và bảng baseline cuối GĐ1), GĐ2 fine-tune (có cổng kiểm tra sau bản fine-tune thử), GĐ3 tích hợp và đánh giá, đóng băng tính năng cuối GĐ3. Tài khoản, credit và khu quản trị nằm trong kiến trúc hiện có, không thêm dịch vụ vào Docker Compose (vẫn nginx, api, postgres, redis, worker-cpu, worker-gpu) và vẫn chạy trong LAN. Đăng nhập dùng bảng users có vai trò user hoặc admin, không còn mật khẩu quản trị chung. Job, giọng tự thêm, tác vụ lẻ và đơn mua có owner_id; tài nguyên của người khác trả 404. FastAPI vẫn là một ứng dụng với ba nhóm router: công khai, người dùng (cookie session) và quản trị (cookie admin_session hoặc X-API-Key). Mọi thay đổi credit đi qua CreditService trong cùng transaction với thay đổi nghiệp vụ; sổ chỉ thêm dòng và được đối soát khi worker khởi động. Thanh toán chỉ là mô phỏng qua lớp PaymentProvider. Frontend vẫn một bản build React với hai cây route tách nhau, / cho người dùng và /admin nạp lười cho quản trị; trang chấm MOS /eval/:setId vẫn công khai.

**Trình duyệt**React + Vite, TanStack Query, nhận SSE

**Colab hoặc Kaggle (tuỳ chọn)**chạy khâu GPU theo lô qua file zip

HTTPS, cùng origin ↓ ↑ SSE

**Nginx**phục vụ frontend, proxy /api, giới hạn upload 520 MB

↓

**FastAPI + Orchestrator**REST, kiểm tra quyền, xếp khâu vào hàng đợi, đọc ghi job.json

↓ ↑

**PostgreSQL**jobs, segments, speakers, ma trận xưng hô, voices, tasks, MOS

**Redis**hàng đợi Celery, Redis Stream sự kiện, heartbeat

**Kho file /data**video, stems, refs, tts, output, job.json

↓ hàng đợi cpu · gpu · gpu_interactive

**Celery CPU worker**extract, mix, ffmpeg

**Celery GPU worker (concurrency 1)**separate, asr, diarize, translate, tts và tác vụ lẻ; mỗi khâu một tiến trình con dubcore.run

