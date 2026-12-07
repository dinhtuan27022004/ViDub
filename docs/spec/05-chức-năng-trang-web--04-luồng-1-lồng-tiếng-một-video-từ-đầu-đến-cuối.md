## Chức năng trang web

### Luồng 1: Lồng tiếng một video từ đầu đến cuối

Lồng tiếng trước, sửa sau (docs/adr/1010): người dùng chỉ chọn video và bấm Bắt đầu; hệ thống tự làm hết rồi mở
trang video. Chỉnh sửa (nếu cần) làm sau, ở ngăn kéo Cài đặt của trang video (Luồng 3).

[hình: Trang chủ: bấm Lồng tiếng video mới | Tải lên và xử lý: chọn video, ngôn ngữ trong video | Bắt đầu lồng
tiếng: tải file lên, giữ tạm 6 credit | Tách lời khỏi nhạc, nhận dạng lời thoại, nhận ra nhân vật | Đọc hiểu kịch
bản, tự chọn cách xưng hô theo vai vế, dịch và soát lại phụ đề | Lồng giọng Việt, nghe lại từng câu, ghép nhạc nền,
xuất MP4 | Trang video: xem, tải về; 6 credit chuyển Đã trừ]

Job không dừng chờ người dùng. Chỉ khi chưa lồng giọng được (giọng đọc chưa sẵn sàng, câu sai thời gian, nhân vật
chưa có giọng) thì job dừng ở awaiting_review, trang báo lý do và nút “Tiếp tục lồng tiếng”.

##### ▸ Chi tiết các bước và API

1. Đăng nhập bằng email và mật khẩu ở /login (POST /api/v1/auth/login), vào Trang chủ rồi bấm 'Lồng tiếng video
   mới': mở /jobs/new.
2. Kéo thả phim_mau_01.mp4 vào form 'Chọn video và cách lồng tiếng': trình duyệt chỉ đọc tên, dung lượng và độ dài.
   Giữ 'Ngôn ngữ trong video' Tự nhận biết, 'Ngôn ngữ lồng tiếng' Tiếng Việt; adapter TTS, mức thời lượng và tách
   người nói lấy theo mặc định của máy chủ.
3. Bấm Bắt đầu lồng tiếng: trang gửi file trong một request POST /api/v1/jobs dạng multipart kèm expected_credits 6,
   mục Tải video lên hiện phần trăm rồi Đang kiểm tra video. Server trả 201 với Location /api/v1/jobs/job_7k2m9qxa,
   giữ tạm 6 credit; cùng trang đổi URL thành /jobs/job_7k2m9qxa.
4. Trang mở SSE GET /api/v1/jobs/job_7k2m9qxa/events: các mục Tách lời khỏi nhạc nền, Nhận dạng lời thoại, Nhận ra
   nhân vật, Đọc hiểu và dịch phụ đề, Lồng giọng tiếng Việt, Ghép thành video lần lượt Xong; dòng dưới thanh tiến độ
   ghi thời gian còn lại. Khâu translate tự gợi ý ma trận xưng hô (address_matrix.updated reason approved) rồi dịch.
5. mix xong thì job.status completed, 6 credit chuyển Đã trừ, trang ghi 'Đang mở video lồng tiếng…' và sau 1,5 giây
   mở /jobs/job_7k2m9qxa/result.
6. Ở trang video, xem video lồng tiếng có phụ đề song ngữ rồi bấm Tải video MP4 (GET
   /api/v1/jobs/job_7k2m9qxa/outputs/video), nhận phim_mau_01_vi.mp4. Máy đánh dấu câu nên xem lại thì trang có
   thông báo 'Máy đánh dấu N câu nên xem lại' kèm nút 'Xem các câu này' (Luồng 3).
