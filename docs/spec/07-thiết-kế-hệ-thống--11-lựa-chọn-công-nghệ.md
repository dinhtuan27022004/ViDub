## Thiết kế hệ thống

### Lựa chọn công nghệ

| Chọn | Phương án khác | Lý do |
|---|---|---|
| React 18 + Vite + TypeScript cho web | Gradio, Streamlit, Next.js | Trình sửa phụ đề cần danh sách ảo, trình phát đồng bộ và cập nhật realtime, Gradio và Streamlit làm khó. Vite build ra file tĩnh cho Nginx, không cần SSR. Gradio chỉ còn là công cụ thử nội bộ nếu cần trước khi web MVP chạy được trong GĐ1. |
| Mantine + TanStack Query + @tanstack/react-virtual | MUI, Ant Design; Redux | Mantine có sẵn bảng, form, thông báo. TanStack Query lo cache và nhận cập nhật từ SSE nên không cần Redux. Danh sách ảo giữ trình sửa mượt với 1000 câu. |
| Kiểu TypeScript sinh bằng openapi-typescript | Viết tay kiểu TypeScript | Backend và frontend làm song song mà không lệch hợp đồng; CI so file sinh ra với file trong repo. |
| FastAPI + Uvicorn + Pydantic v2 | Flask, Django REST Framework | Async hợp với SSE và upload lớn, tự sinh OpenAPI, cùng Python với code ML. |
| Celery 5 + Redis 7 với 3 hàng đợi cpu, gpu, gpu_interactive | RQ, Dramatiq, arq | Định tuyến nhiều hàng đợi, acks_late, queue_order_strategy priority để tác vụ lẻ đi trước; tài liệu nhiều. |
| SSE + Redis Stream | WebSocket, Redis pub/sub, polling | Chỉ cần một chiều. Stream giữ 1000 sự kiện để gửi bù theo Last-Event-ID, pub/sub mất sự kiện khi rớt kết nối. Polling 3 giây làm dự phòng. |
| PostgreSQL 16 + SQLAlchemy 2 + Alembic | SQLite, MongoDB | API và hai worker cùng ghi nên cần khoá hàng FOR UPDATE; JSONB cho options, words, error; Alembic quản lý thay đổi lược đồ khi cả nhóm cùng sửa. |
| Mỗi khâu chạy trong tiến trình con | Giữ model trong worker (GpuSlot), dịch vụ model riêng như Triton | Giải phóng VRAM chắc chắn, huỷ bằng kill, cô lập crash, chạy được bằng python của venv khác nhau, cùng một CLI cho worker, Colab, test và benchmark. Đổi lại tốn 10 đến 40 giây nạp model mỗi khâu. |
| Adapter + registry + configs/pipeline.yaml và profile | Gọi thẳng model trong code khâu | Thay model bằng cấu hình, cắm nhiều TTS, checkpoint fine-tune chỉ là thêm một mục registry, mọi adapter chạy chung bộ benchmark. Hệ thống chạy được đầu-cuối với model có sẵn trước khi fine-tune xong. Chỉ adapter TTS và dịch lộ ra web qua options, các khâu khác chọn bằng cấu hình máy chủ. |
| uv, mỗi adapter khai báo env trong envs/<adapter>/ | pip + requirements.txt trong một venv chung, conda, poetry | Thư viện TTS xung đột phụ thuộc với nhau (IndexTTS, F5-TTS, fork XTTS); uv dựng venv nhanh, requirements ghim phiên bản giúp tái lập trên máy demo và Colab. |
| Model tải trước vào /data/models, ghim sha256 trong models.lock.yaml | Để thư viện tự tải từ Hugging Face lúc chạy | Máy demo không phụ thuộc mạng, biết chắc checkpoint nào đã chạy, adapter chỉ nhận đường dẫn cục bộ. |
| Qwen2.5-7B-Instruct, bitsandbytes NF4 (adapter qwen25_hf) | vLLM, AWQ, Ollama, llama.cpp | Nạp và giải phóng gọn trong tiến trình con, khoảng 6 GB. vLLM giữ trước phần lớn VRAM và khởi động lâu. llama.cpp GGUF Q4_K_M (qwen25_gguf) là dự phòng và chạy được trên CPU cho máy dev. |
| Ma trận xưng hô do người dùng duyệt trước khi dịch | Để LLM tự chọn xưng hô từng câu; sửa xưng hô từng câu sau khi dịch | Tiếng Việt cần từ gọi theo quan hệ; một bảng nhỏ theo cặp nhân vật dễ sửa hơn hàng trăm câu. Gợi ý tự động (address_suggest) dùng chính Qwen của khâu dịch nên không thêm model. Hậu kiểm gắn Cần kiểm tra khi câu lệch ma trận. |
| FileResponse có hỗ trợ Range | X-Accel-Redirect, MinIO | Đủ cho một máy và vài người dùng, ít cấu hình. X-Accel-Redirect nằm ngoài phạm vi phiên bản 1. |
| Tài khoản email, cookie ký (session, admin_session) + X-API-Key | Một mật khẩu quản trị chung cho cả nhóm, bảng sessions, OAuth, basic auth ở Nginx, tham số ?api_key | Mỗi người dùng có video và credit riêng nên cần tài khoản có vai trò user và admin. Cookie ký bằng itsdangerous kèm session_version nên không cần bảng sessions mà vẫn thu hồi được mọi phiên khi đổi mật khẩu hoặc khoá. Cookie quản trị tách riêng, hạn ngắn, SameSite=Strict. Cùng origin nên EventSource và thẻ video tự gửi cookie. Key trên URL bị ghi vào log. |
| Sổ credit chỉ thêm dòng + khoản giữ tạm (CreditService) | Cột số dư sửa trực tiếp; trừ credit khi video xong | Giữ tạm lúc tạo video chặn số dư âm khi nhiều yêu cầu cùng lúc; người dùng chỉ trả cho video thành công vì sự cố hay huỷ thì hoàn đúng số đã giữ. Sổ có balance_after và idempotency_key nên đối soát và giải thích được từng thay đổi. |
| Thanh toán mô phỏng qua lớp PaymentProvider | Tích hợp cổng thanh toán thật ngay từ đầu | Đồ án không thu tiền thật; giao diện luôn ghi 'Thanh toán thử'. Mọi đường thành công đi qua complete_order nên thêm cổng sandbox (could) không phải đổi sổ credit. |
| ID tiền tố + 8 ký tự base32 thường | ULID, UUID4, số tự tăng | Ngắn, dễ đọc trong log và URL, không lộ số lượng bản ghi. Dùng bảng chữ Crockford (0-9 và chữ cái trừ i, l, o, u), 40 bit ngẫu nhiên, kiểm tra trùng khi tạo. |
| Docker Compose + NVIDIA Container Toolkit | Kubernetes, cài thẳng bằng venv hoặc conda | Một máy, cần môi trường CUDA giống nhau giữa máy dev, máy demo và máy thuê. Kubernetes thừa với nhóm 3 người. |
| Nginx làm reverse proxy | Caddy, Traefik | Xử lý tốt upload lớn và SSE, tài liệu nhiều. |
| Zip theo lô cho Colab, Kaggle | Worker trực tuyến qua Tailscale, ngrok | Colab hay ngắt phiên và khó mở kết nối vào; zip không cần mạng riêng. Tailscale để làm nếu dư thời gian. |
| Log ra file (stderr tiến trình con + JSON lines của runner) + bảng job_events | ELK, Loki + Grafana, Sentry | Đủ cho một máy, đọc thẳng file trên máy chủ, không thêm dịch vụ phải vận hành. |

