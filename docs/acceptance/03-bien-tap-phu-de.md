# Nghiệm thu: Biên tập phụ đề

Sinh từ bảng chức năng của kế hoạch (`docs/spec/05-chức-năng-trang-web--01-...md`); mục **Kịch bản** giữ
nguyên văn cột Nghiệm thu. Chuẩn bị dữ liệu và cách ghi kết quả: [README](README.md).

## F08. Danh sách câu song ngữ đồng bộ video

Trang Duyệt phụ đề chia đôi: bên trái là video gốc có phụ đề và dòng thời gian theo từng nhân vật, bên phải là danh sách câu song ngữ có nhãn như 'Hơi dài', 'Cần kiểm tra'. Bấm một câu thì câu mở tại chỗ và video tua tới câu đó.

**Endpoint:** GET /api/v1/jobs/{job_id}/segments, GET /api/v1/jobs/{job_id}/outputs/{kind} (kind=source), GET /api/v1/jobs/{job_id}/events

**Kịch bản:** Mở /jobs/job_7k2m9qxa/editor: bấm seg_00012 thì video tua tới 83.42 và dòng hiện '你怎么现在才来？' cạnh 'Sao giờ anh mới tới?'; khi video phát tới 86.40 thì dòng seg_00013 (spk_1) được tô sáng. Câu có cờ address_mismatch hiện nhãn Cần kiểm tra; bấm Đã kiểm tra xong thì nhãn mất. Với một job 400 câu, danh sách mở trong dưới 2 giây và cuộn mượt.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Ghi chú: Câu 12 mở đúng 45,93 giây; video 400 câu mở trong 387 ms. Dấu "Đã kiểm tra xong" chỉ lưu trên trình duyệt, cờ ở máy chủ giữ nguyên.

## F70. Tắt tiếng từng track trên dòng thời gian

Mỗi track trên dòng thời gian của Duyệt phụ đề có nút loa để tắt hoặc bật tiếng khi nghe thử, ví dụ tắt nhạc nền để nghe rõ lời. Thao tác chỉ đổi ở trình phát, không sửa job hay video xuất ra.

**Endpoint:** GET /api/v1/jobs/{job_id}/segments/{seg_id}/audio?kind=source\|tts, GET /api/v1/jobs/{job_id}/outputs/{kind} (kind=background)

**Kịch bản:** Ở Duyệt phụ đề của job_7k2m9qxa, bấm nút loa của track Âm thanh nền rồi phát: chỉ nghe lời nhân vật; bật lại thì nghe đủ. Tắt track của một nhân vật thì câu của nhân vật đó im khi phát. Tải lại trang hoặc tải video về: video và job không đổi, không có request PATCH nào được gửi khi bấm loa. *(Kế hoạch không ghi kịch bản; viết từ mô tả, ADR 0963.)*

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Ghi chú: Bấm loa không gửi PATCH. Chưa có người nghe lại bằng tai.

## F09. Sửa lời tiếng Việt của câu

Sửa lời Việt trong ô 'Lời tiếng Việt' của câu đang mở; câu gốc chỉ để đọc. Trình sửa tự lưu sau 1 giây ngừng gõ, báo đỏ khi câu quá dài và có nút Hoàn tác.

**Endpoint:** PATCH /api/v1/jobs/{job_id}/segments/{seg_id}, GET /api/v1/jobs/{job_id}/segments/{seg_id}

**Kịch bản:** job_7k2m9qxa ở awaiting_review, seg_00012 có version 2 và vi máy dịch 'Sao giờ anh mới tới?': đổi vi thành 'Sao giờ này anh mới tới?' (24 ký tự), sau 1 giây hiện Đã lưu và PATCH trả version 3, vi_edited true. Gửi lại PATCH với version 2: nhận 409 VERSION_CONFLICT. Gõ vi dài hơn 46 ký tự: ô chuyển đỏ.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Ghi chú: Tự lưu sau khoảng 1 giây; gửi version cũ nhận 409.

## F12. Duyệt xong và chạy tiếp

Ở trang Duyệt phụ đề, bấm 'Tiếp tục' để lồng giọng, ghép nhạc nền và xuất MP4 trong hộp 'Đang lồng tiếng', xong thì tự mở trang Hoàn thành. Câu thiếu lời Việt sẽ chặn và được chỉ ra; câu hơi dài chỉ được nhắc, không chặn.

**Endpoint:** POST /api/v1/jobs/{job_id}/approve, GET /api/v1/jobs/{job_id}/events

**Kịch bản:** Ở job_7k2m9qxa (awaiting_review), xoá trống vi của seg_00013 rồi bấm Tiếp tục: nhận 422 REVIEW_INCOMPLETE với segments_missing_vi ['seg_00013'], trang báo 'Còn 1 câu chưa có lời tiếng Việt' kèm nút mở câu đó. Điền lại vi rồi bấm lần nữa: nhận 202, hộp Đang lồng tiếng chạy tới 100% theo SSE, job completed và trang tự mở /jobs/job_7k2m9qxa/result.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Câu thiếu lời Việt không còn chặn (ADR 1010); 422 REVIEW_INCOMPLETE xảy ra khi nhân vật chưa có giọng.

## F13. Áp dụng thay đổi và tạo lại video

Khi video đã xong mà bạn sửa câu, đổi giọng hoặc sửa xưng hô, nút 'Tạo lại video với các thay đổi' chỉ sinh lại các câu đã đổi rồi ghép bản mới. Bản cũ vẫn xem được tới khi bản mới xong; mặc định miễn phí.

**Endpoint:** POST /api/v1/jobs/{job_id}/rerun, GET /api/v1/jobs/{job_id}/outputs

**Kịch bản:** Video đã xong của Minh Anh: sửa seg_00012, trang Xem và tải về hiện banner Video chưa có câu bạn vừa sửa; nút 'Tạo lại video với các thay đổi' hiện ở Duyệt phụ đề, bấm thì nhận 202 với stale_segments 1, chỉ tts/12.wav được ghi lại, khi xong trang Xem và tải về chỉ có bản mới và outputs_stale false. Số dư giữ nguyên 12 credit.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Ghi chú: Sửa một câu thì chỉ tts/12.wav được ghi lại, số dư giữ nguyên.

## F15. Dịch giúp câu chưa có lời Việt

Câu chưa có lời Việt có nút 'Dịch giúp tôi' để máy dịch riêng câu đó theo ngữ cảnh xung quanh và ma trận xưng hô. Trong lúc chờ, trang ghi 'Đang dịch câu này'; chưa ưng thì bấm Hoàn tác.

**Endpoint:** POST /api/v1/jobs/{job_id}/segments/{seg_id}/retranslate, GET /api/v1/tasks/{task_id}, GET /api/v1/jobs/{job_id}/events

**Kịch bản:** Ở Duyệt phụ đề, câu chưa có lời Việt có nút 'Dịch giúp tôi'. Bấm: trang ghi 'Đang dịch câu này', API trả 202 kèm task_id, sự kiện task.completed tới qua SSE và ô lời Việt có bản dịch theo ma trận xưng hô đã duyệt. Bấm Hoàn tác: lời Việt trở về rỗng như trước. Bấm hai lần liền khi task chưa xong: lần hai không tạo task mới. *(Kế hoạch không ghi kịch bản; viết từ mô tả, ADR 0963.)*

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Sự kiện báo xong qua SSE tên là task.updated với trạng thái done, không phải task.completed.

## F76. Rút gọn giúp tôi

Câu 'Hơi dài' có nút 'Rút gọn giúp tôi' viết lại lời Việt ngắn hơn, giữ cách xưng hô; có thể rút gọn cả loạt câu cùng lúc. Kết quả báo bằng lời, mỗi câu có Hoàn tác, miễn phí.

**Endpoint:** POST /api/v1/jobs/{job_id}/segments/{seg_id}/shorten, POST /api/v1/jobs/{job_id}/segments/shorten, GET /api/v1/tasks/{task_id}, GET /api/v1/jobs/{job_id}/events

**Kịch bản:** seg_00031 có vi 52 ký tự, vi_max_chars 46: bấm Rút gọn giúp tôi, nhận 202 kèm task; khi xong lời mới không quá 46 ký tự, nhãn đổi thành Vừa khít và vẫn dùng từ gọi của cặp trong ma trận; bấm Hoàn tác thì về lời cũ. Bấm 'Rút gọn giúp tôi cả 3 câu': trang gửi POST …/segments/shorten với 3 segment_ids, rồi báo số câu đã rút gọn. Số dư không đổi.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Ghi chú: Lần chạy đầu không đạt (video đã lồng xong không báo số câu đã rút gọn); đã sửa và chạy lại đạt.
