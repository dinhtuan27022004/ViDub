# 0621. Cách khai báo hợp đồng nhóm jobs (upload, đường dẫn, lọc, response nhiều dạng)

- Trạng thái: chấp nhận
- Phạm vi: server/app/routers/{jobs,segments,speakers,address,outputs,events}.py, server/app/schemas/*

## Bối cảnh

Một số yêu cầu của Hợp đồng API không viết trực tiếp được bằng khai báo FastAPI thông thường, hoặc kế hoạch
chưa nói rõ:

1. POST /jobs và POST /jobs/import phải kiểm QUEUE_FULL và DISK_FULL TRƯỚC khi đọc body và trả 413 ngay khi
   luồng upload vượt 500 MB, nhưng FastAPI đọc hết form trước khi gọi handler khi tham số khai báo File/Form.
2. PUT ref-audio nhận hai kiểu nội dung: application/json (spans hoặc segment_ids) hoặc multipart/form-data
   (file).
3. ID câu, nhân vật và kind sai dạng: Hợp đồng chỉ liệt kê 404 (SEGMENT_NOT_FOUND, SPEAKER_NOT_FOUND,
   INVALID_OUTPUT_KIND).
4. GET segments có query stale=true|false nhưng không nói stale nào (tts.stale hay translation.stale).
5. POST /jobs trả gần như chi tiết job (thiếu address_matrix); cancel trả 200 hoặc 202 với hai dạng body;
   address-matrix/approve trả hai dạng body tuỳ trạng thái job; approve có body tuỳ chọn (web gửi rỗng).

## Quyết định

1. Hai endpoint upload nhận `Request` và tự đọc multipart theo luồng; schema multipart khai báo bằng
   `openapi_extra` (JOB_CREATE_MULTIPART, JOB_IMPORT_MULTIPART), phần options nhúng JSON Schema của
   JobOptionsInput (encoding contentType application/json). options sai kiểu (kể cả source_lang lạ) là 422
   INVALID_OPTIONS vì nằm trong form; options không phải JSON là 400 VALIDATION_ERROR.
2. PUT ref-audio cũng nhận `Request`; openapi_extra khai cả hai kiểu nội dung (JSON là RefAudioSelection).
3. seg_id, speaker_id, kind nhận chuỗi tuỳ ý ở đường dẫn (không pattern), nên sai dạng trả 404 với mã không
   tìm thấy tương ứng, không phải 400.
4. stale=true lọc câu có tts.stale hoặc translation.stale; stale=false lọc câu không có cờ nào.
5. POST /jobs và POST /jobs/import trả cùng schema JobDetail (address_matrix null). cancel khai response_model
   CancelResponse với mã 200, thêm 202 cùng schema (billing chỉ có ở 200). address-matrix/approve có
   response_model là hợp (AddressApproveQueued | AddressApproveRetranslate). approve nhận body null hoặc
   ApproveRequest.
6. Hàm xử lý của giai đoạn hợp đồng ném NotImplementedError (501 NOT_IMPLEMENTED) cho tới khi phần tính năng
   làm xong; chữ ký service ở app/core/orchestrator.py, tasks.py, jobfile_sync.py là chữ ký chốt.

## Hệ quả

Kiểu TypeScript sinh từ OpenAPI vẫn có đủ trường của các body đọc bằng Request. Người làm tính năng phải tự
kiểm kích thước, đuôi file, JSON của options và trả đúng mã lỗi trong các endpoint này.
