# 0848. PUT address-matrix: “Về gợi ý”, cờ edited và câu stale

- Trạng thái: chấp nhận
- Phạm vi: server/app/routers/address.py (put_address_matrix)

## Bối cảnh

Kế hoạch ghi term null là “Về gợi ý”, ô và nhân vật không gửi giữ nguyên, job đã qua translate thì câu thuộc cặp
đổi từ gọi và mọi câu của người nói đổi tự xưng thành translation.stale, nhưng không chốt khi nào ô là `edited`
và khi nào một ô tính là “đổi”.

## Quyết định

- term null: term = suggested_term, edited=false. term khác null: edited=true khi khác suggested_term (hoặc chưa
  có gợi ý); gửi đúng bằng gợi ý thì edited=false.
- Cặp tính là đổi khi term mới khác term đang lưu; tự xưng tính là đổi khi khác giá trị hiện hành (mặc định
  “tôi”). Chỉ câu đã có vi bị đánh stale; `stale_segments` trong response là số câu thuộc phạm vi đổi, sự kiện
  `address_matrix.updated` kèm danh sách id và `changed_cells`.
- Khoá dòng jobs rồi job_address_matrix; status suggesting: 409 TASK_ALREADY_PENDING `details.task_ids =
  [suggest_task_id]`; lệch version: 409 VERSION_CONFLICT `details.current`; mỗi lần lưu tăng version kể cả khi không
  có ô nào đổi.

## Hệ quả

Sau khi lưu, approve_version khác version cho tới khi người dùng approve lại; approve gom câu stale vào task
retranslate (ADR 0661 cho nhánh awaiting_speakers).
