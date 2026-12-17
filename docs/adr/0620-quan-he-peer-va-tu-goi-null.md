# 0620. relation nhận "peer"; term và suggested_term của ô ma trận có thể null

- Trạng thái: chấp nhận
- Phạm vi: server/app/schemas/speakers.py, server/app/schemas/address.py, server/app/schemas/jobs.py (JobFile*)

## Bối cảnh

Mục Schema Speaker của Quy ước chung ghi relation.age_group là older, younger hoặc null và role là superior,
subordinate hoặc null. Mục Giao diện nội bộ (suggest_address) và mục Định dạng dữ liệu chung (job.json) lại ghi
age_group là older, younger, peer hoặc null, role là superior, subordinate, peer hoặc null; dubcore
(dubcore/translate/address.py, prompts.py) và schemas/job.schema.json đã dùng "peer". Tương tự, ví dụ GET
address-matrix cho ô line_count 0 vẫn có term, còn mục job.json ghi "term null khi cặp có 0 câu".

## Quyết định

- Schema API của relation nhận thêm "peer" cho age_group và role (hiển thị “ngang hàng”).
- AddressCell.term và suggested_term kiểu `string | null` ở API và trong job.json export. Server vẫn nên điền
  từ gọi mặc định khi có thể; null chỉ xuất hiện khi gợi ý không có từ cho cặp (ô “—”).

## Hệ quả

Nếu response chỉ cho phép giá trị của Quy ước chung thì job có quan hệ "peer" sẽ làm lỗi 500 khi trả về. Web cần
xử lý peer (“ngang hàng”) và term null (hiện “—”).
