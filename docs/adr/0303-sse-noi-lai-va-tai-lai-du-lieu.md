# 0303. SSE: nối lại bằng EventSource, kết nối mới thì tải lại dữ liệu job

- Trạng thái: chấp nhận
- Phạm vi: web/src/shared/hooks/{useJobEvents.ts, jobEventStream.ts, jobEventCache.ts}

## Bối cảnh

Hợp đồng chỉ định nghĩa header `Last-Event-ID` để nhận bù, không có tham số query; "id quá cũ thì frontend tải
lại job, segments và speakers"; "Frontend dùng EventSource tự kết nối lại; lỗi liên tục thì gọi GET job mỗi 3 giây".
EventSource chỉ gửi `Last-Event-ID` khi chính nó tự nối lại; một EventSource mới không đặt được header. Mục sự kiện
ghi hai dạng khác nhau cho `address_matrix.updated` (một chỗ ghi `matrix` là bản đầy đủ, ví dụ lại chỉ có
`changed_cells`; `stale_segments` lúc là mảng id, lúc là số).

## Quyết định

- Rớt mạng thường: để EventSource tự nối lại (gửi `Last-Event-ID`), không tải lại gì.
- EventSource bỏ cuộc (HTTP lỗi, proxy 502) hoặc im lặng quá 45 giây (3 lần ping 15 giây): đóng, mở EventSource mới
  sau 1, 2, 4… tối đa 30 giây (lệch ±20%); khi mở được thì làm mới toàn bộ query của job (nhánh "id quá cũ").
  Không thêm tham số query ngoài hợp đồng.
- Từ lỗi thứ 3 liên tiếp, hoặc trong lúc chờ mở kết nối mới: hỏi `GET /api/v1/jobs/{job_id}` mỗi 3 giây; job đổi
  trạng thái thì làm mới câu thoại, nhân vật, ma trận, outputs. 401/403/404 thì dừng hẳn.
- `address_matrix.updated`: có `matrix` thì thay thẳng (không lùi version); không có thì vá version, status,
  approved_version, ô đổi rồi lấy lại bản đầy đủ. Nhận `stale_segments` cả hai dạng.
- `job.status` lúc kết nối có thể kèm `stages`; có thì áp luôn.

## Hệ quả

Không mất trạng thái khi mạng chập chờn; mất kết nối lâu thì có thêm một lượt GET. Nếu server muốn nhận bù cả
khi kết nối mới, cần thêm tham số vào hợp đồng trước rồi mới sửa web.
