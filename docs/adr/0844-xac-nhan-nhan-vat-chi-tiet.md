# 0844. speakers/confirm: dạng details của SPEAKER_VOICE_MISSING và ma trận khi gọi lại

- Trạng thái: chấp nhận
- Phạm vi: server/app/routers/speakers.py (confirm_speakers)

## Bối cảnh

Mục endpoint ghi `details {"speakers": ["spk_2"]}`, còn bảng Mã lỗi ghi “details.speakers là mảng {speaker_id,
name}” và web cần tên để hiện “Nhân vật 3 chưa có giọng nên chưa lưu được”.

## Quyết định

- Theo bảng Mã lỗi: `details.speakers = [{"speaker_id": "spk_2", "name": "Nhân vật 3"}]` (name rỗng thì tên mặc
  định “Nhân vật n+1”).
- Một transaction: ghi tên, giọng của các nhân vật trong body, kiểm mọi nhân vật có giọng (voice cần voice_id;
  clone/clone_per_line cần refs/SPK_n.wav), tạo hoặc giữ dòng job_address_matrix với status `suggesting`, tạo task
  address_suggest (`suggest_task_id`). Lỗi bất kỳ (404, 409, 422, 503) thì rollback, không lưu gì; sự kiện chỉ
  phát sau commit.
- Gọi lại khi job còn awaiting_speakers: giữ cells, self_terms (ô edited và tự xưng đã sửa được giữ khi task
  ghi gợi ý mới), chỉ đổi status về suggesting; `version` không tăng ở đây.
- 409 TASK_ALREADY_PENDING (`details.task_ids`) khi address_suggest trước còn queued/running, kiểm trước khi
  ghi.

## Hệ quả

Web đọc tên trực tiếp từ details. Không có trạng thái nửa vời khi confirm lỗi.
