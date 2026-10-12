# 0910. Trang Thông tin nhân vật: bản nháp, nút Tiếp tục và các điểm lệch prototype

- Trạng thái: chấp nhận
- Phạm vi: web/src/user/pages/SpeakersPage.tsx, web/src/user/components/Speakers/, web/src/api/speakers.ts, web/src/api/tasks.ts

## Bối cảnh

Hợp đồng ghi "Trang Thông tin nhân vật lưu từng thay đổi bằng PATCH, còn nút Tiếp tục gọi speakers/confirm", nhưng
F19 lại yêu cầu khi confirm trả 422 SPEAKER_VOICE_MISSING thì "các thay đổi khác vẫn còn trên trang", và prototype
Speakers.dc.html có nhãn "Chưa lưu", nút "Hoàn tác" và chấm chưa lưu trên tab (bản nháp chỉ lưu khi bấm nút).
Prototype còn có vài chi tiết không có trong hợp đồng: ô giới tính, nút "Lưu lựa chọn giọng" riêng, thẻ bên
"Trước khi lồng tiếng", nút "Đổi sang Giữ giọng nhân vật" và "Nghe thử" trên thẻ giọng đọc câu của nhân vật.

## Quyết định

- Tên và giọng là bản nháp trên trang. "Tiếp tục" khi job `awaiting_speakers` gửi một lần `POST speakers/confirm`
  với đủ mọi nhân vật (tên trống gửi tên mặc định "Nhân vật n"); 422 giữ nguyên bản nháp và hiện banner "X chưa có
  giọng nên chưa lưu được" kèm nút "Mở X". Trang tự chặn trước (không gọi API) khi một nhân vật ở "Chọn một giọng
  có sẵn" mà chưa chọn giọng. 409 TASK_ALREADY_PENDING thì theo luôn task trong `details.task_ids`.
- Job đã qua bước này (awaiting_review, completed, failed, cancelled): confirm trả 409 JOB_NOT_AWAITING_SPEAKERS
  nên "Tiếp tục" lưu từng nhân vật có thay đổi bằng PATCH (chỉ phần đã đổi) rồi mở Ma trận xưng hô, không mở hộp
  xử lý. Job queued/running thì khoá sửa (PATCH trả 409 JOB_NOT_REVIEWABLE) và báo "Video đang được xử lý".
- Hộp "Đang chuẩn bị ma trận xưng hô" theo task address_suggest: sự kiện task.updated vá cache, đồng thời hỏi
  GET /tasks/{id} mỗi 2 giây làm dự phòng; xong thì tự mở /jobs/{id}/address. Task lỗi thì báo bằng lời và có
  nút "Thử lại" (gọi lại confirm).
- Chọn đoạn mẫu, gộp nhân vật và lưu vào Giọng đọc là thao tác tức thì của máy chủ (không thuộc bản nháp).
- Không có ô giới tính (PATCH từ chối trường gender; relation chỉ đọc), không có nút "Lưu lựa chọn giọng" riêng
  (một nút chính "Tiếp tục" cho mỗi màn hình) và không làm thẻ "Trước khi lồng tiếng" (không có trong artboard
  hiện hành).
- "Tóm tắt" tính phần trăm lời thoại theo `total_speech` như hợp đồng (prototype dùng số câu), làm tròn sao cho
  cộng lại đúng 100%.
- Video dùng adapter không clone (capabilities `clone=false`, ví dụ mms_tts_vie) hiện banner "Giọng đọc chuẩn" và
  khoá ô Giọng Việt, nhưng không có nút "Đổi sang Giữ giọng nhân vật" vì Hợp đồng API không có endpoint đổi
  `options.tts.adapter` của job (ghi ở phần việc còn thiếu).
- Nút "Nghe thử" trên thẻ giọng có sẵn phát đoạn mẫu của giọng (GET /voices/{id}/audio, như hợp đồng ghi), không
  sinh câu của nhân vật; muốn nghe giọng đọc câu thì dùng "Thử nghe câu" (POST /tts/preview theo voice_id).
- Thư viện giọng trả 404/501 (mục bị cắt) thì ẩn lựa chọn "Chọn một giọng có sẵn". Adapter `needs_ref_text`
  thì giọng thiếu `ref_text` hiện "Chưa dùng được với bản nhanh vì thiếu lời của đoạn mẫu" và không chọn được.
- "Lưu vào Giọng đọc" hiện trong phần công cụ (F23) với ô tên, không có ô xác nhận quyền vì máy chủ tự ghi
  consent_note; đã lưu thì nhận ra qua `source.speaker_id` trong GET /voices.
- Một kênh âm thanh cho cả trang: phát thứ khác hoặc đổi tab thì thứ đang phát dừng.

## Hệ quả

Người dùng chỉ thấy một nút chính; thay đổi chưa gửi được đánh dấu rõ và trình duyệt hỏi lại khi rời trang.
