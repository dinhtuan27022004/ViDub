# Nghiệm thu: Nhân vật, xưng hô và giọng nói

Sinh từ bảng chức năng của kế hoạch (`docs/spec/05-chức-năng-trang-web--01-...md`); mục **Kịch bản** giữ
nguyên văn cột Nghiệm thu. Chuẩn bị dữ liệu và cách ghi kết quả: [README](README.md).

## F18. Danh sách nhân vật và nghe mẫu giọng

Trang Thông tin nhân vật (bước 1) có mỗi nhân vật một tab; thẻ ghi số câu, tổng thời lượng nói và nút Nghe giọng gốc phát đoạn mẫu 5–10 giây. Cột 'Tóm tắt' ghi tỉ lệ lời thoại của từng nhân vật và số mục cần xem.

**Endpoint:** GET /api/v1/jobs/{job_id}/speakers, GET /api/v1/jobs/{job_id}/speakers/{speaker_id}/ref-audio

**Kịch bản:** Mở /jobs/job_7k2m9qxa/speakers: thấy tab của spk_0 (41 câu, 96.4 giây), spk_1 và spk_2; bấm phím mũi tên phải thì thẻ của spk_1 hiện thay cho spk_0; Tóm tắt ghi phần trăm lời thoại cộng lại 100%. Bấm Nghe giọng gốc của spk_0: phát đoạn 8.38 giây, không chứa khoảng 86.40 đến 88.95 của seg_00013 (spk_1).

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Danh sách nhân vật xếp dọc nên chuyển bằng phím mũi tên lên, xuống.

## F19. Đặt tên nhân vật và lưu lựa chọn

Ô 'Tên nhân vật' đặt tên hiển thị, để trống thì dùng tên mặc định như 'Nhân vật 2'. Bấm 'Tiếp tục' lưu tên và giọng mọi nhân vật, hệ thống gợi ý xưng hô rồi tự mở Ma trận xưng hô.

**Endpoint:** POST /api/v1/jobs/{job_id}/speakers/confirm, PATCH /api/v1/jobs/{job_id}/speakers/{speaker_id}

**Kịch bản:** Ở job_7k2m9qxa (awaiting_speakers) đổi tên spk_0 thành Lão Trương rồi bấm Tiếp tục: confirm trả 202, hộp Đang chuẩn bị ma trận xưng hô chạy hết 3 bước rồi mở /jobs/job_7k2m9qxa/address, hàng đầu của ma trận ghi Lão Trương. Đặt spk_2 ở Chọn một giọng có sẵn mà chưa chọn giọng rồi bấm Tiếp tục: nhận 422 SPEAKER_VOICE_MISSING, trang báo Nhân vật 3 chưa có giọng nên chưa lưu được, các thay đổi khác vẫn còn trên trang.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Trang lưu ngay, không còn nút Tiếp tục (ADR 1032). Chọn "giọng có sẵn" mà chưa chọn giọng thì vẫn lưu được; video dừng chờ trước khi lồng.

## F20. Chọn giọng cho nhân vật

Ô 'Giọng Việt' của mỗi nhân vật có ba chế độ: Giữ giọng gốc (khuyên dùng), Giọng gốc theo từng câu và Chọn một giọng có sẵn. Đổi giọng thì các câu của nhân vật cần sinh lại; video dùng Giọng đọc chuẩn thì ba chế độ bị khoá.

**Endpoint:** PATCH /api/v1/jobs/{job_id}/speakers/{speaker_id}, POST /api/v1/jobs/{job_id}/speakers/confirm, GET /api/v1/voices

**Kịch bản:** Ở job_7k2m9qxa, chọn Chọn một giọng có sẵn cho spk_1 và chọn voice_3h8d1x7k (Nữ miền Bắc trầm): sau Tiếp tục, GET speakers trả voice_mode voice và voice_id voice_3h8d1x7k. Ở job đã completed, PATCH spk_1 sang clone thì seg_00013 chuyển tts.stale true. Job lồng bằng mms_tts_vie: trang hiện banner Giọng đọc chuẩn; bấm Đổi sang Giữ giọng nhân vật rồi Tiếp tục thì job có options.tts.adapter indextts2_vi và số dư không đổi.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Không có nút "Đổi sang Giữ giọng nhân vật" (ADR 0910); đổi lại bằng Lồng lại và tốn 3 credit như một bản mới.

## F75. Giọng gốc theo từng câu

Chế độ 'Giọng gốc theo từng câu' lấy chính đoạn gốc của mỗi câu làm mẫu, nên giọng Việt theo sát sắc thái từng câu. Câu quá ngắn hoặc ồn thì dùng mẫu chung của nhân vật; chế độ chỉ có với adapter hỗ trợ clone.

**Endpoint:** PATCH /api/v1/jobs/{job_id}/speakers/{speaker_id}, POST /api/v1/jobs/{job_id}/speakers/confirm

**Kịch bản:** Chọn Giọng gốc theo từng câu cho spk_1: GET speakers trả voice_mode clone_per_line, mọi câu của spk_1 có tts.stale true. Sau khi lồng, job.json ghi nguồn mẫu cho từng câu của spk_1: câu đủ dài dùng đoạn gốc của chính câu đó, câu quá ngắn ghi lùi về refs/SPK_1.wav. Với job dùng mms_tts_vie, lựa chọn này bị khoá.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Ghi chú: Câu từ 2,69 giây dùng đoạn gốc của chính câu; câu 1,1 giây lùi về mẫu chung (too_short).

## F21. Nghe thử giọng Việt của một câu

Câu đang mở ở Duyệt phụ đề có nút 'Nghe thử giọng Việt', hoặc 'Tạo giọng mới và nghe thử' khi câu chưa có giọng hay vừa sửa. Nghe thử không đổi video; video chỉ đổi khi bấm Tiếp tục hoặc Tạo lại video (F13).

**Endpoint:** POST /api/v1/jobs/{job_id}/segments/{seg_id}/synthesize, GET /api/v1/tasks/{task_id}, GET /api/v1/jobs/{job_id}/segments/{seg_id}/audio?kind=tts\|source, GET /api/v1/jobs/{job_id}/events

**Kịch bản:** Mở một câu đã có giọng ở Duyệt phụ đề, bấm 'Nghe thử giọng Việt': phát ngay audio tts của câu. Sửa lời Việt của câu: nút đổi thành 'Tạo giọng mới và nghe thử'; bấm thì trang chờ task synthesize (202, task.completed qua SSE) rồi phát bản mới. Video ở Xem và tải về không đổi cho tới khi bấm Tiếp tục hoặc Tạo lại video. *(Kế hoạch không ghi kịch bản; viết từ mô tả, ADR 0963.)*

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Sự kiện báo xong qua SSE tên là task.updated, như ở F15. Lần chạy đầu không đạt (nghe giọng cũ rồi sửa lời thì nút vẫn phát giọng cũ); đã sửa và chạy lại đạt.

## F22. Chọn lại đoạn mẫu giọng

Khi đoạn mẫu tự cắt lẫn ồn hoặc chồng giọng, thẻ nhân vật báo và có nút 'Chọn đoạn mẫu khác'. Bạn chọn các câu của chính nhân vật đó, tổng 3 đến 15 giây (đẹp nhất 5 đến 10 giây), làm mẫu mới.

**Endpoint:** PUT /api/v1/jobs/{job_id}/speakers/{speaker_id}/ref-audio, GET /api/v1/jobs/{job_id}/speakers/{speaker_id}/ref-audio

**Kịch bản:** Ở Thông tin nhân vật, thẻ nhân vật có đoạn mẫu bị đánh dấu lẫn ồn hiện nút 'Chọn đoạn mẫu khác'. Chọn 2 câu của chính nhân vật đó tổng 7 giây rồi lưu: 200, nghe lại đoạn mẫu mới qua GET ref-audio. Chọn câu của nhân vật khác: 400 VALIDATION_ERROR; tổng dưới 3 giây hoặc trên 15 giây: trang báo bằng lời và không gửi. *(Kế hoạch không ghi kịch bản; viết từ mô tả, ADR 0963.)*

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Chọn câu của nhân vật khác nhận 422 VOICE_SAMPLE_INVALID, không phải 400.

## F23. Thư viện giọng

Trang Giọng đọc liệt kê Giọng có sẵn và Giọng của bạn, có tìm, lọc, sắp xếp và nghe thử. 'Thêm giọng của bạn' gồm 3 bước: tải đoạn mẫu 5–15 giây của một người nói, đặt tên và loại giọng, xác nhận quyền dùng giọng.

**Endpoint:** GET /api/v1/voices, POST /api/v1/voices, POST /api/v1/jobs/{job_id}/speakers/{speaker_id}/save-as-voice, PATCH /api/v1/voices/{voice_id}, GET /api/v1/voices/{voice_id}/audio, DELETE /api/v1/voices/{voice_id}?force=true\|false

**Kịch bản:** Tải lên file 3 giây: trang báo 'Đoạn ghi âm quá ngắn' và API trả 422 VOICE_SAMPLE_INVALID. Tải file 12 giây, đặt tên 'Giọng nam trầm (Minh)', đánh dấu xác nhận rồi bấm Lưu giọng: giọng hiện trong Giọng của bạn với ghi chú chưa dùng được với bản nhanh vì thiếu lời của đoạn mẫu. Ở Thông tin nhân vật của Phim mẫu 01 lưu đoạn mẫu của Lão Trương: Giọng đọc có giọng Lão Trương, xoá Phim mẫu 01 thì giọng vẫn còn.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Ghi chú: Đoạn mẫu 12 giây được cắt còn 10 giây khi lưu.

## F24. Nghe thử giọng với câu tự nhập

Ở trang Giọng đọc, 'Nghe thử với câu của bạn' đọc một câu tiếng Việt tự gõ (tối đa 200 ký tự) bằng giọng đã chọn. Thông tin nhân vật cũng có 'Thử nghe câu' bằng giọng đang chọn của nhân vật; miễn phí.

**Endpoint:** POST /api/v1/tts/preview, GET /api/v1/tasks/{task_id}, GET /api/v1/tasks/{task_id}/audio

**Kịch bản:** Ở trang Giọng đọc, chọn một giọng, gõ 'Xin chào, mình là Minh Anh.' rồi bấm 'Nghe thử với câu của bạn': trang chờ task (202), phát audio từ GET /tasks/{task_id}/audio; số dư credit không đổi. Gõ 201 ký tự: ô nhập báo vượt 200 ký tự và không gửi. Ở Thông tin nhân vật, 'Thử nghe câu' đọc bằng giọng đang chọn của nhân vật đó. *(Kế hoạch không ghi kịch bản; viết từ mô tả, ADR 0963.)*

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)

## F25. Gộp nhân vật

'Gộp nhân vật' trong mục 'Thêm' dùng khi hệ thống tách nhầm một người thành hai: mọi câu chuyển sang nhân vật được giữ lại, vốn giữ tên, đoạn mẫu và giọng. Chỉ làm khi khu quản trị đã xong trước GĐ3.

**Endpoint:** POST /api/v1/jobs/{job_id}/speakers/merge

**Kịch bản:** Ở Thông tin nhân vật của job có SPK_1 và SPK_3 thực ra là một người, chọn 'Gộp nhân vật' trong mục 'Thêm', giữ SPK_1: 200, mọi câu của SPK_3 chuyển sang SPK_1, SPK_1 giữ tên, đoạn mẫu và giọng; SPK_3 biến khỏi danh sách và ma trận xưng hô. Gộp một nhân vật với chính nó: 400 VALIDATION_ERROR; job đã lưu trữ: 409 JOB_ARCHIVED. *(Kế hoạch không ghi kịch bản; viết từ mô tả, ADR 0963.)*

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Ghi chú: Nhân vật tách nhầm được tạo bằng chức năng tách nhân vật rồi gộp lại.

## F73. Ma trận xưng hô

Trang Ma trận xưng hô (bước 2) là bảng người ở hàng gọi người ở cột thế nào: mỗi ô là từ gọi gợi ý sửa được, đường chéo là cách tự xưng. Bấm 'Tiếp tục' thì hệ thống dịch phụ đề theo ma trận rồi mở Duyệt phụ đề.

**Endpoint:** GET /api/v1/jobs/{job_id}/address-matrix, PUT /api/v1/jobs/{job_id}/address-matrix, POST /api/v1/jobs/{job_id}/address-matrix/approve, GET /api/v1/jobs/{job_id}/events

**Kịch bản:** Mở /jobs/job_7k2m9qxa/address sau khi xác nhận nhân vật: bảng 3 hàng Lão Trương, Nhân vật 2, Nhân vật 3 và 4 cột; ô Lão Trương gọi Nhân vật 2 ghi 'anh', 31 câu, Gợi ý; ô Nhân vật 2 gọi Lão Trương ghi 'ông', 38 câu; ô Lão Trương gọi Cả nhóm ghi '—'; đường chéo ghi tôi. Đổi ô Nhân vật 3 gọi Nhân vật 2 từ 'cậu' thành 'anh': PUT trả version mới, ô hiện Về gợi ý. Gửi lại PUT với version cũ: 409 VERSION_CONFLICT. Bấm Tiếp tục: approve trả 202 với next_stage translate, hộp Đang dịch phụ đề chạy hết rồi mở Duyệt phụ đề, 5 câu của cặp đó dùng 'anh'. Ở job completed đổi lại ô đó: PUT trả stale_segments 5, approve chạy retranslate 5 câu, số dư không đổi.

- [x] Đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Khác lời kịch bản: Xưng hô nằm trong trang Sửa phụ đề (ADR 1033). Lỗi hiển thị: thông báo ghi "Đã sửa 0 câu" dù 31 câu đã được dịch lại.

## F74. Gợi ý xưng hô tự động

Sau khi xác nhận nhân vật, mô hình dịch đọc lời gốc để đoán người nghe, quan hệ giữa các nhân vật và gợi ý từ gọi, từ tự xưng cho ma trận. Bản dịch dùng ma trận đã duyệt; câu sai xưng hô được gắn 'Cần kiểm tra'.

**Endpoint:** POST /api/v1/jobs/{job_id}/speakers/confirm, GET /api/v1/jobs/{job_id}/address-matrix, GET /api/v1/tasks/{task_id}, GET /api/v1/jobs/{job_id}/events

**Kịch bản:** Bấm Tiếp tục ở Thông tin nhân vật của job_7k2m9qxa: task address_suggest xong, GET address-matrix trả status ready, mỗi ô có suggested_term và line_count bằng số câu có addressee tương ứng. Sau translate, một câu Nhân vật 2 nói với Lão Trương mà không dùng 'ông' có cờ address_mismatch và nhãn Cần kiểm tra. Từ GĐ2, chạy bộ test dịch có nhãn người nghe: báo cáo ghi hai số Độ đúng người nghe và Tỉ lệ câu dùng đúng xưng hô.

- [ ] Không đạt (16/12/2026, Claude chạy tự động, cf49669 và phần chưa commit, máy dev profile dev)
  - Lý do: Bảng xưng hô có gợi ý và số câu đúng. Chưa có bộ câu gán nhãn người nghe nên chưa có số "Độ đúng người nghe". Cờ address_mismatch chỉ được kiểm bằng test tự động của khâu dịch, chưa thấy trên dữ liệu chạy thử.
