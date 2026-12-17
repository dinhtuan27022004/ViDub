# 0887. Đếm người chấm MOS: phiên đã nộp ít nhất một điểm

- Trạng thái: chấp nhận
- Phạm vi: server/app/eval/mos.py (count_raters, aggregate_results), server/app/routers/eval.py (GET
  /eval/mos/sets)
- Bổ sung cho docs/adr/0883-thu-tu-he-thong-va-chia-bai-mos.md

## Bối cảnh

Hợp đồng ghi “mỗi phiên là một người nghe” và lấy ví dụ 14 người × 30 bài = 420 điểm, tức mọi phiên đều chấm
xong. Link khảo sát công khai: ai mở link cũng tạo một phiên, kể cả người bỏ đi trước bài đầu. Đếm cả các phiên
đó làm raters, enough_raters và câu “Cần thêm n người để đủ mức tối thiểu” trên /admin/eval báo đủ người khi
chưa có đủ điểm.

## Quyết định

- raters của GET /eval/mos/sets và GET /eval/mos/results là số phiên của bộ có ít nhất một dòng mos_ratings.
  Phiên chấm dở vẫn tính (điểm của họ vào kết quả). enough_raters = raters ≥ min_raters như cũ.
- Hàng của hình vuông Latin vẫn theo số phiên đã tạo (kể cả phiên chưa chấm), để hai phiên tạo cùng lúc không
  trùng hàng.

## Hệ quả

Số “người đã tham gia” chỉ tăng khi người nghe nộp bài đầu tiên; xoá lượt trả lời theo mã cũng làm số này giảm.
