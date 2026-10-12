# 0645. Hợp đồng khảo sát MOS: khoảng tin cậy, kiểm tra điểm, tiêu chí và script

- Trạng thái: chấp nhận
- Phạm vi: server/app/schemas/eval.py, server/app/routers/eval.py, server/app/eval/

## Bối cảnh

- GET /eval/mos/results ghi `ci95 = 1.96 × độ lệch chuẩn / √n`; Bộ metric (mục 09) ghi CI 95% bootstrap hai
  tầng (người chấm, câu).
- Ví dụ `criteria` chỉ có `only_with_video` ở tiêu chí sync.
- Không ghi: similarity có bắt buộc không, nộp trùng item_id trong một lần, enough_raters khi bộ không có
  min_raters, set_id không tồn tại ở results trả mã gì (mục mã trả về ghi 400).
- Hợp đồng nhắc `python -m app.eval.close_set {set_id} [--reopen]` nhưng cây thư mục chỉ có build_mos_set và
  delete_session.

## Quyết định

- API dùng đúng công thức của endpoint (xấp xỉ chuẩn, độ lệch chuẩn mẫu); CI bootstrap hai tầng là phân tích
  của báo cáo (dubcore.bench report, notebook), ghép qua CSV theo khoá <adapter>_m<mức>.
- `only_with_video` bỏ khỏi JSON khi null (pydantic `exclude_if`, cần pydantic ≥ 2.12).
- naturalness bắt buộc 1–5; similarity, sync tuỳ chọn (null) 1–5; sync phải null ở bài không có video và bắt buộc
  ở bài có video (kiểm ở endpoint); comment tối đa 500 ký tự, rỗng là null; một lần nộp không được lặp item_id
  (400). rater_name rỗng là null.
- enough_raters = raters ≥ min_raters; min_raters null thì true.
- set_id không tồn tại ở POST sessions và GET results: 400 VALIDATION_ERROR (field set_id), theo mục mã trả về.
- Thêm script `app/eval/close_set.py`; logic dùng chung ở `app/eval/mos.py`.

## Hệ quả

Trang /admin/eval hiển thị ci95 từ API; số trong chương đánh giá lấy từ phân tích bootstrap.
