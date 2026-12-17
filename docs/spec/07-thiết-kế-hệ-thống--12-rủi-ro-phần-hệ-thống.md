## Thiết kế hệ thống

### Rủi ro phần hệ thống

Xung đột thư viện giữa các adapter (WhisperX, pyannote, IndexTTS, F5-TTS, XTTS, transformers) làm không cài chung được.Mỗi adapter khai báo env riêng trong envs/<adapter>/ với requirements ghim phiên bản (f5-tts==1.1.22, fork thinhlpg/TTS tag 0.1.1), venv dựng bằng uv; dựng image worker-gpu đủ venv sớm trong GĐ1; CLI đầu-cuối phải chạy được sớm trong GĐ1, trước khi nối web MVP với API thật.

Thư viện TTS in ra stdout làm hỏng kênh tiến độ, hoặc mỗi adapter báo lỗi theo kiểu riêng.Mọi print chuyển sang stderr vào logs/{stage}.log, tiến độ đi trên fd riêng; runner ánh xạ mã lỗi adapter về mã khâu canon (thêm TTS_FAILED) và giữ mã gốc trong error.details.adapter_code; contract test bắt mọi adapter tuân theo giao diện.

Thiếu VRAM hoặc OOM trên GPU 12 GB, nhất là translate và tts.Một model trong VRAM tại một thời điểm, Qwen NF4, IndexTTS fp16, profile gpu12, hạ 1 bậc khi OOM, đo thật trong GĐ1 cho từng adapter; dự phòng thuê GPU 24 GB theo giờ.

Không có GPU ổn định đúng lúc (Colab ngắt phiên, hết hạn mức Kaggle, máy lab bận).Chế độ zip theo lô; máy dev chạy được cả luồng bằng mock; thuê máy GPU chạy Docker Compose cho ngày demo; sao lưu và khôi phục bằng backup.sh, restore.sh.

Celery giao trùng task dài hoặc mất task khi worker chết.acks_late, visibility_timeout 6 giờ, task chỉ chạy khi khâu pending và attempt khớp DB, reconcile khi worker khởi động, ghi file nguyên tử.

Lệch dữ liệu giữa job.json và PostgreSQL.Một bên ghi tại một thời điểm: web chỉ sửa khi job không queued hay running (409 JOB_NOT_REVIEWABLE). Xuất DB ra job.json trước khâu khi data_version > json_version, nhập sau khâu, kiểm JSON Schema ở cả hai chiều. Danh sách trường xuất ra job.json (vi_edited, vi_max_chars, tts_stale, addressee, translation.stale, address_matrix, tts.target_duration, tts.duration_mode, tts.hash) ghi rõ trong job.schema.json và fixture.

Tích hợp muộn vì ba người làm song song.Chốt job.json, OpenAPI và giao diện adapter ở đầu GĐ1; CLI đầu-cuối chạy được trong GĐ1; hệ thống chạy qua web cùng bảng baseline cuối GĐ1; contract test trong CI; merge vào main hằng tuần và chạy clip mẫu.

Cổng kiểm tra sau bản fine-tune thử thất bại hoặc checkpoint fine-tune kém.indextts2_vi và các adapter có sẵn (f5tts_vi, vixtts) vẫn chạy cả hệ thống; mức 3 chỉ hiện khi /system/capabilities liệt kê; benchmark tự động cho từng checkpoint để phát hiện sớm; nếu trễ thì cắt web theo MVP tối thiểu.

Câu tiếng Việt thành chuỗi token quá dài với tokenizer tiktoken gốc của IndexTTS 2.5, làm chậm hoặc giảm chất lượng fine-tune.IndexTTS 2.5 (commit d9e41aa) đã có 'vi' trong LANGUAGES (chỉ số 19) và hàng lang_embedding cho tiếng Việt, nên không thêm token hay hàng embedding mới. Đo số token trung bình mỗi âm tiết Việt với tiktoken gốc trong GĐ1; chỉ mở rộng file .tiktoken và text_embedding khi chuỗi quá dài.

Video không thoại, chỉ có nhạc, hoặc ngôn ngữ khác en và zh làm các khâu sau ra rác.asr báo NO_SPEECH_DETECTED hoặc LANGUAGE_NOT_SUPPORTED, web gợi ý chọn ngôn ngữ thủ công; bộ test có clip chỉ có nhạc; điểm dừng awaiting_speakers, awaiting_review và cờ low_confidence, overlap để sửa tay.

Phạm vi web phình to, lấn thời gian nghiên cứu.Làm web MVP trong GĐ1 trước (tạo job, tiến độ, danh sách, Thông tin nhân vật, Ma trận xưng hô, sửa bản dịch, duyệt, kết quả, health, đăng nhập); phần còn lại (web theo prototype và API tương ứng) làm trong GĐ2; cắt theo thứ tự cắt, bắt đầu từ các could mới của tài khoản và thanh toán (cổng sandbox, xác thực hai lớp, email) rồi tới tắt tiếng từng track, gộp nhân vật, Rút gọn giúp tôi, biểu đồ Trang chủ, dọn dẹp, import (đã cắt, ADR 1019), hoá đơn, các trang quản trị phụ, thư viện giọng, trang hệ thống.

Hết đĩa vì file WAV trung gian, các lượt r{n} so sánh adapter và model của nhiều adapter.Dọn dẹp có giới hạn, dọn sâu bằng archive; từ chối upload khi đĩa trống < 20 GB; /health trả checks.disk low khi < 50 GB; /data/models không đưa vào bản sao lưu.

Lạm dụng clone giọng, bản quyền clip phim, lộ dữ liệu người chấm.Chỉ chạy trong LAN có đăng nhập; consent_note bắt buộc; chỉ dùng đoạn ngắn cho nghiên cứu, không công khai video kết quả; MOS chỉ lưu biệt danh và xoá bằng script theo yêu cầu.

Model bị giới hạn truy cập hoặc giấy phép (pyannote cần HF token, giấy phép Qwen, IndexTTS, checkpoint cộng đồng tiếng Việt, dữ liệu phi thương mại) và tải chậm khi dựng máy demo.scripts/fetch_models.py tải trước vào /data/models và kiểm sha256 theo models.lock.yaml; HF_TOKEN trong .env, không commit; ghi giấy phép từng model vào báo cáo; giữ bản sao /data/models trên ổ ngoài.

Chế độ theo lô thủ công chậm và dễ nhầm job.Notebook một luồng chạy hết các khâu GPU; API kiểm job_id và job.json theo schema khi nhận results; chỉ dùng khi thiếu GPU, demo chính chạy GPU tại chỗ.

Thời gian xử lý dài làm hội đồng phải chờ.Clip demo 30 đến 60 giây, job mẫu đã xong, mặc định duration_mode 2, hiện tiến độ từng khâu và vị trí hàng đợi.

Credit được ghi ở nhiều chỗ làm số dư lệch sổ.Chỉ CreditService ghi; quyền DB và lint chặn; reconcile --check trong CI.

Khoản giữ kẹt ở held vì worker chết hoặc job đứng.Reconcile lúc worker khởi động đánh dấu job mồ côi failed theo luồng hiện có và release; --fix cho trường hợp còn lại; reconcile --check trong CI và log worker.

Trừ hoặc hoàn hai lần.idempotency_key UNIQUE theo hld_ và ord_, khoá jobs và orders FOR UPDATE.

Deadlock giữa orchestrator và API.Thứ tự khoá cố định jobs rồi users; transaction ngắn.

Route mới quên kiểm quyền.Dependency theo router, get_owned_job dùng chung, test duyệt mọi route.

Tạo nhiều tài khoản để lấy credit tặng.Giới hạn đăng ký theo IP; bật F57 thì chỉ tặng khi xác minh email; signup_bonus chỉnh được.

Lợi dụng tạo lại miễn phí để có bản lồng tiếng khác.Miễn phí chỉ khi từ tts hoặc mix với khoá giọng đã trả; đổi giọng hay chạy từ trước tts đều tính giá.

Hội đồng hiểu nhầm là thu tiền thật hoặc giao diện giống công ty thanh toán.Nhãn 'Thanh toán thử' khắp nơi, hoá đơn ghi rõ là hoá đơn minh hoạ, không phải hoá đơn thuế, không dùng tên hay logo thật. Báo cáo ghi rõ đây là thanh toán mô phỏng.

Phần tài khoản, credit và khu quản trị thêm khoảng 22 ngày công cho web và backend, có thể đè lên fine-tune.Lịch fine-tune giữ nguyên; không dời cổng kiểm tra sau bản fine-tune thử và đóng băng cuối GĐ3; could mới đứng đầu thứ tự cắt; F41, F48, F49, F50–F54 và F60–F64 không bao giờ bị cắt.

Thời lượng trình duyệt đọc khác ffprobe làm giá lệch.expected_credits; chỉ báo 409 PRICE_CHANGED khi giá máy chủ cao hơn.

Cookie quản trị bị lộ hoặc dò mật khẩu quản trị.admin_session 8 giờ SameSite=Strict, tạm dừng 1 phút sau 3 lần sai và giới hạn theo IP, TOTP 6 số bắt buộc, audit admin.login.

address_suggest suy luận sai người nghe hoặc quan hệ (cảnh nhiều người, câu nói với cả nhóm, nhân vật chưa rõ tuổi), làm cả cặp dùng sai từ gọi.Người dùng xem và sửa ma trận trước khi dịch, mỗi ô có số câu và nút Về gợi ý; hậu kiểm gắn address_mismatch để Duyệt phụ đề hiện Cần kiểm tra; đo độ đúng người nghe và tỉ lệ dùng đúng xưng hô trên bộ test có nhãn tay.

Ma trận xưng hô chặn khâu dịch: job không dịch được khi address_suggest lỗi hay chậm, và mỗi job thêm một lần nạp Qwen.Làm awaiting_speakers, endpoint ma trận và address_suggest sớm trong GĐ1 (bản đơn giản), hoàn thiện trong GĐ2; address_suggest lỗi thì ma trận vẫn ready với từ mặc định (tôi, bạn) để người dùng tự điền; chạy ở gpu_interactive để đi trước khâu của job khác.

