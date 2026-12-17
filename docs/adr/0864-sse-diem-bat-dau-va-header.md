# 0864. SSE: điểm bắt đầu đọc stream, Last-Event-ID và header

- Trạng thái: chấp nhận
- Phạm vi: server/app/routers/events.py

## Bối cảnh

Hợp đồng SSE gửi ảnh chụp job.status rồi sự kiện mới, nhưng không nói đọc stream từ đâu khi không có
Last-Event-ID; đọc từ `$` sau khi chụp có thể mất sự kiện phát giữa hai bước.

## Quyết định

- Không có Last-Event-ID (hoặc giá trị sai dạng): đọc id mục cuối của `events:{job_id}` TRƯỚC khi chụp trạng
  thái job, rồi XREAD từ id đó; sự kiện phát giữa lúc chụp và lúc đọc được gửi (có thể lặp trạng thái, vô hại).
- Có Last-Event-ID hợp lệ: gửi bù bằng XRANGE (events.replay_after) rồi đọc tiếp từ mục cuối đã gửi. Id đã bị
  MAXLEN cắt thì gửi phần còn lại; frontend tự tải lại job, segments, speakers.
- Thứ tự: `retry: 3000`, job.status ảnh chụp không id (previous null), sự kiện có `id:`; ping không id khi im
  lặng SSE_PING_SEC (15 giây). XREAD BLOCK dùng client async riêng cho mỗi luồng; Redis lỗi thì chờ 1 giây rồi
  thử lại, luồng không đóng.
- Header: `Content-Type: text/event-stream`, `Cache-Control: no-cache`, `X-Accel-Buffering: no` (Nginx không gom
  bộ đệm), `Connection: keep-alive`. Session CSDL chỉ dùng khi dựng ảnh chụp, đóng trước khi stream.
