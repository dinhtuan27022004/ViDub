# 0843. retranslate và shorten cần ma trận đã duyệt; job import không có ma trận

- Trạng thái: chấp nhận
- Phạm vi: server/app/routers/segments.py (_ensure_matrix_approved)

## Bối cảnh

Bảng Mã lỗi: ADDRESS_MATRIX_NOT_APPROVED trả khi “retranslate hoặc shorten khi ma trận chưa từng được duyệt”,
details version và approved_version; nhưng mục endpoint retranslate/shorten không liệt kê mã này. Job tạo từ
POST /jobs/import với job.json đã có vi bỏ qua translate và có thể không có dòng job_address_matrix.

## Quyết định

retranslate, shorten (một câu và theo lô) trả 409 ADDRESS_MATRIX_NOT_APPROVED `{version, approved_version}` khi
ma trận tồn tại mà `approved_version` null. Ma trận đã từng duyệt (kể cả đang có bản sửa chưa duyệt lại) thì cho
chạy, prompt dùng bản hiện hành. Job không có ma trận (import) thì dịch không theo cặp xưng hô và không chặn.
synthesize không kiểm ma trận.

## Hệ quả

Mã lỗi được khai báo trong responses 409 của hai endpoint; web hiện thông điệp chung của mã.
