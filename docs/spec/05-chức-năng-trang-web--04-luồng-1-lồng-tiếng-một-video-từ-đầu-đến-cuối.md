## Chức năng trang web

### Luồng 1: Lồng tiếng một video từ đầu đến cuối

[hình: Trang chủ: bấm Lồng tiếng video mới | Tải lên và xử lý: chọn video, ngôn ngữ trong | video | Bắt đầu lồng tiếng: tải file lên, giữ tạm 6 | credit | Tách lời khỏi nhạc, nhận dạng lời thoại, nhận | ra nhân vật | Thông tin nhân vật: đặt tên, chọn giọng, bấm | Tiếp tục | Hệ thống phân tích quan hệ, gợi ý cách xưng hô | Ma trận xưng hô: sửa từ gọi nếu cần, bấm Tiếp | tục | Dịch phụ đề theo ma trận, kiểm tra độ dài câu | Duyệt phụ đề: sửa câu, bấm Tiếp tục | Lồng giọng Việt, ghép nhạc nền, xuất MP4 | Xem và tải về video MP4; 6 credit chuyển Đã | trừ]

Job dừng ba lần chờ người dùng (ô viền màu): Thông tin nhân vật, Ma trận xưng hô, Duyệt phụ đề; giữa các lần dừng hệ thống tự chạy.

##### ▸ Chi tiết các bước và API

1. Đăng nhập bằng email và mật khẩu ở /login (POST /api/v1/auth/login), vào Trang chủ rồi bấm 'Lồng tiếng video mới': mở /jobs/new.
2. Kéo thả phim_mau_01.mp4 vào form 'Chọn video và cách lồng tiếng': trình duyệt chỉ đọc tên, dung lượng và độ dài. Giữ 'Ngôn ngữ trong video' Tự nhận biết, 'Ngôn ngữ lồng tiếng' Tiếng Việt; adapter TTS indextts2_vi, mức thời lượng 2 và tách người nói lấy theo mặc định của máy chủ.
3. Bấm Bắt đầu lồng tiếng: trang gửi file trong một request POST /api/v1/jobs dạng multipart kèm expected_credits 6, mục Tải video lên hiện phần trăm rồi Đang kiểm tra video. Server trả 201 với Location /api/v1/jobs/job_7k2m9qxa, giữ tạm 6 credit; cùng trang đổi URL thành /jobs/job_7k2m9qxa.
4. Trang mở SSE GET /api/v1/jobs/job_7k2m9qxa/events: các mục Tách lời khỏi nhạc nền, Nhận dạng lời thoại, Nhận ra nhân vật lần lượt Xong. diarize xong thì job.status awaiting_speakers, mục Thông tin nhân vật ghi Sẵn sàng, trang ghi 'Đang tự chuyển sang Thông tin nhân vật…' và sau 1,5 giây mở /jobs/job_7k2m9qxa/speakers.
5. Ở Thông tin nhân vật (GET /api/v1/jobs/job_7k2m9qxa/speakers): tab spk_0 nghe giọng gốc, đổi tên thành Lão Trương, giữ 'Giữ giọng gốc của nhân vật'; tab spk_1 chọn 'Giọng gốc theo từng câu'; tab spk_2 chọn 'Chọn một giọng có sẵn', bấm 'Thử nghe câu' (POST /api/v1/tts/preview) rồi chọn Nữ miền Bắc trầm. Bấm Tiếp tục: POST /api/v1/jobs/job_7k2m9qxa/speakers/confirm trả 202 kèm task address_suggest, hộp 'Đang chuẩn bị ma trận xưng hô' chạy 3 bước rồi mở /jobs/job_7k2m9qxa/address.
6. Ở Ma trận xưng hô (GET /api/v1/jobs/job_7k2m9qxa/address-matrix, status ready): Lão Trương gọi Nhân vật 2 là 'anh' (31 câu), Nhân vật 2 gọi Lão Trương là 'ông' (38 câu). Đổi ô Nhân vật 3 gọi Nhân vật 2 từ 'cậu' thành 'anh': PUT /api/v1/jobs/job_7k2m9qxa/address-matrix kèm version, ô hiện 'Về gợi ý'. Bấm Tiếp tục: POST /api/v1/jobs/job_7k2m9qxa/address-matrix/approve trả 202 với next_stage translate, hộp 'Đang dịch phụ đề' chạy 4 bước; translate xong job sang awaiting_review và trang mở /jobs/job_7k2m9qxa/editor.
7. Ở Duyệt phụ đề, trang tải hết câu bằng GET /api/v1/jobs/job_7k2m9qxa/segments; bấm seg_00012 thì video tua tới 83.42, sửa vi từ 'Sao giờ anh mới tới?' thành 'Sao giờ này anh mới tới?' (PATCH kèm version). Câu có nhãn Cần kiểm tra do lệch xưng hô thì bấm Nghe đoạn gốc, sửa lời hoặc bấm Đã kiểm tra xong.
8. Bấm Tiếp tục: POST /api/v1/jobs/job_7k2m9qxa/approve trả 202 với next_stage tts, hộp 'Đang lồng tiếng' chạy 4 bước Lưu phụ đề, Lồng giọng tiếng Việt, Ghép với nhạc nền, Xuất video MP4 theo SSE; job completed, 6 credit chuyển Đã trừ, trang tự mở /jobs/job_7k2m9qxa/result.
9. Ở Xem và tải về, xem video lồng tiếng có phụ đề song ngữ rồi bấm Tải video MP4 (GET /api/v1/jobs/job_7k2m9qxa/outputs/video), nhận phim_mau_01_vi.mp4.

