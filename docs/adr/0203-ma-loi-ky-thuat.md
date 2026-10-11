# 0203. Mã lỗi kỹ thuật NOT_FOUND, METHOD_NOT_ALLOWED và ánh xạ HTTPException

- Trạng thái: chấp nhận
- Phạm vi: server/app/errors.py, server/app/main.py

## Bối cảnh

Mọi lỗi phải có dạng `{"error": {code, message, details}}` với mã trong bảng Mã lỗi. Bảng không có mã cho
đường dẫn không tồn tại hay phương thức không hỗ trợ (lỗi định tuyến của framework), cũng không có mã cho
HTTPException do thư viện ném (ví dụ multipart hỏng). Code khung đề xuất thêm mã khâu STAGE_FAILED.

## Quyết định

- Thêm hai mã kỹ thuật ngoài bảng nghiệp vụ: `NOT_FOUND` (404) cho route không tồn tại, `METHOD_NOT_ALLOWED`
  (405, giữ header Allow). Không endpoint nào được dùng hai mã này thay cho mã không tìm thấy của tài nguyên.
- HTTPException khác ánh xạ theo mã HTTP: 400, 422 -> VALIDATION_ERROR; 401 -> UNAUTHORIZED; 403 -> FORBIDDEN;
  413 -> FILE_TOO_LARGE; 415 -> UNSUPPORTED_MEDIA_TYPE; 429 -> RATE_LIMITED; còn lại 4xx -> VALIDATION_ERROR,
  5xx -> INTERNAL_ERROR (kèm request_id).
- Lỗi Pydantic (422 của FastAPI) -> 400 VALIDATION_ERROR, details.fields [{field, issue}] với field dạng
  `options.tts.adapter`, `segments[3].start` và issue tiếng Việt; OpenAPI thay response 422 HTTPValidationError
  bằng 400 ErrorResponse.
- Mã khâu gồm 8 mã của bảng cộng STAGE_FAILED (code khung đứng trên Hợp đồng API theo conventions); mã khâu
  không bao giờ là mã HTTP.
- Mã HTTP của mỗi mã nghiệp vụ cố định theo bảng (`ApiError` không nhận mã HTTP tự do).

## Hệ quả

Frontend chỉ gặp NOT_FOUND, METHOD_NOT_ALLOWED khi gọi sai đường dẫn (lỗi lập trình).
