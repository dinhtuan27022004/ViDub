# 0207. Sự kiện SSE: phát sau commit, quy tắc lưu job_events, dạng address_matrix.updated

- Trạng thái: chấp nhận
- Phạm vi: server/app/core/events.py, bảng job_events

## Bối cảnh

job_events chỉ lưu job.status, stage.started, stage.completed, stage.failed; danh sách "không lưu" của kế hoạch
không nhắc address_matrix.updated. job_events cần stream_id (chỉ có sau XADD) mà sự kiện phải phát sau khi
transaction commit (credit.updated ghi rõ). Ví dụ address_matrix.updated có ba dạng (stale_segments lúc là mảng
id, lúc là số; có hoặc không có matrix, approved_version, reason). Ghi chú (note) của approve chỉ để lưu vết.

## Quyết định

- Chỉ 4 loại trên được lưu (CHECK trong CSDL); address_matrix.updated không lưu (như segment.updated).
- `after_commit=db` hẹn XADD tới khi transaction commit (rollback thì bỏ); dòng job_events ghi bằng transaction
  riêng ngay sau XADD; job đã bị xoá thì bỏ qua.
- address_matrix.updated gửi đủ trường hợp nhất: job_id, reason (suggested|edited|approved), version, status,
  approved_version, changed_cells (mảng), stale_segments (mảng seg_id, rỗng khi chưa dịch), matrix (bản đầy đủ
  hoặc null), at. Web nhận được cả hai dạng (ADR 0303).
- Trường chưa có giá trị vẫn gửi null (task_id của segment.updated, speaker null khi bị gộp).
- note của approve truyền qua `job_status(note=...)` chỉ nằm trong job_events.data, không gửi SSE.
- replay_after báo `trimmed` khi Last-Event-ID cũ hơn mục đầu tiên còn lại mà stream đã từng bị cắt.

## Hệ quả

Nếu tiến trình chết giữa commit và XADD thì sự kiện mất; frontend vẫn đồng bộ nhờ ảnh chụp job.status lúc nối
lại và hỏi GET job mỗi 3 giây khi SSE lỗi.
