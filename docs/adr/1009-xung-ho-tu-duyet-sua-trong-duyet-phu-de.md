# 1009. Máy tự quyết cách xưng hô, người dùng sửa ma trận trong Duyệt phụ đề

- Trạng thái: chấp nhận (19/11/2026, theo yêu cầu người dùng "phần ma trận xưng hô để LLM tự quyết định và người
  dùng có thể sửa thông tin trong phần duyệt phụ đề", vì bước Ma trận xưng hô đứng riêng một tab gây khó hiểu).
  Mục 1–3 và thanh hành trình ở mục 5 được thay bằng ADR 1010 (24/11/2026): không còn bước Thông tin nhân vật trước
  khi dịch, khâu translate tự gợi ý và tự duyệt ma trận; ngăn kéo Cách xưng hô trong Duyệt phụ đề giữ nguyên.
- Phạm vi: server (orchestrator), web (thanh hành trình, Thông tin nhân vật, Duyệt phụ đề, tuyến
  `/jobs/:jobId/address`); sửa đổi F73, F74 và luồng 1, 2 (docs/spec/05-chức-năng-trang-web--*), "Trạng thái job"
  (docs/spec/07-thiết-kế-hệ-thống--03-trạng-thái-job.md)

## Bối cảnh

Theo kế hoạch, một video đi 4 bước: Thông tin nhân vật, Ma trận xưng hô, Duyệt phụ đề, Hoàn thành. Bấm Tiếp tục ở
bước 1 thì task `address_suggest` (LLM) gợi ý ma trận; khâu `translate` chỉ chạy sau khi người dùng mở bước 2 và
bấm duyệt (`POST /address-matrix/approve`). Người dùng thấy bước 2 khó hiểu: phần lớn chỉ bấm Tiếp tục mà không
sửa gì, nhưng vẫn phải qua một trang riêng mới có phụ đề.

## Quyết định

1. `address_suggest` xong mà job còn `awaiting_speakers` và ma trận `ready` chưa duyệt bản hiện tại thì
   orchestrator tự duyệt bản gợi ý (`approved_version = version`), đưa job về `queued` và `advance_job` trong một
   transaction mới sau commit (thứ tự khoá như ADR 0661). Sự kiện phát như khi người dùng duyệt:
   `address_matrix.updated` (reason `suggested` rồi `approved`) và `job.status`.
2. Bước tự duyệt không gọi `check_queue_capacity`: job đã được nhận lúc tạo, hàng đợi vẫn chạy từng job một.
3. Gợi ý lỗi thì không tự duyệt (giữ ADR 0828): hộp xử lý ở Thông tin nhân vật báo lỗi, người dùng bấm Thử lại.
4. Ma trận, gate `ADDRESS_MATRIX_NOT_APPROVED` của dubcore và của `segments.py`, API GET/PUT/approve giữ nguyên.
   Sửa ma trận khi job đã dịch đi đường cũ: PUT đánh dấu câu stale, approve dịch lại các câu đó (câu sửa tay không
   bị ghi đè).
5. Web:
   - thanh hành trình còn 3 bước: Thông tin nhân vật, Duyệt phụ đề, Hoàn thành;
   - Tiếp tục ở Thông tin nhân vật mở hộp "Đang dịch phụ đề" theo task gợi ý rồi khâu translate, xong thì mở Duyệt
     phụ đề;
   - Duyệt phụ đề có nút "Xưng hô" mở ngăn kéo chứa ma trận (bảng cũ); "Áp dụng" lưu rồi duyệt, dịch lại các câu
     đổi xưng hô;
   - tuyến `/jobs/:jobId/address` chuyển hướng sang Duyệt phụ đề và mở sẵn ngăn kéo (giữ liên kết cũ).

## Hệ quả

- Người dùng đi thẳng từ nhân vật tới phụ đề; chất lượng xưng hô phụ thuộc gợi ý của LLM ở lần dịch đầu, sửa sau
  thì tốn thêm một lượt dịch lại các câu liên quan.
- Ma trận vẫn được duyệt trước khi dịch nên mọi kiểm tra, contract test và job.json không đổi.
