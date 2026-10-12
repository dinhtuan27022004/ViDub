# 0952. Trang Khảo sát chất lượng: xoá lượt trả lời trên web, link thật, khoảng tin cậy

- Trạng thái: chấp nhận
- Phạm vi: web/src/admin/pages/MosResultsPage.tsx, web/src/admin/components/Eval/*, web/src/api/adminEval.ts

## Bối cảnh

Prototype Eval.dc.html ghi "Bạn chuyển mã cho nhóm phát triển" và "không có API xoá phiên", trong khi Hợp đồng API
có DELETE /admin/eval/mos/responses/{response_code} (ADR 0645). Prototype dùng link giữ chỗ "[địa chỉ trang]" và mã QR
minh hoạ (không quét được). Điểm chỉ hiện trung bình và chữ thang chấm; ci95 chỉ nằm trong "Chi tiết kỹ thuật", còn
yêu cầu của trang là hiện kết quả kèm khoảng tin cậy. Tên giọng chỉ có cho 6 khoá của Bộ chính v1. Trạng thái "Phiên
đăng nhập đã hết hạn" của prototype đã do guard chung xử lý (401 chuyển /admin/login).

## Quyết định

- Thẻ "Dữ liệu người tham gia" có ô "Mã lượt trả lời" và nút "Xoá lượt trả lời"; mã chuẩn hoá ở trình duyệt
  (không phân biệt hoa thường, gạch nối không bắt buộc, sai dạng báo ngay), hỏi lại bằng hộp xác nhận
  ("Giữ nguyên"/"Xoá lượt trả lời"), 404 MOS_SESSION_NOT_FOUND báo "Không tìm thấy lượt trả lời này". Xoá xong làm
  mới danh sách bộ và kết quả. Câu giải thích đổi thành "Bạn nhập mã vào ô dưới đây...".
- Link chia sẻ là địa chỉ đầy đủ theo origin của trang (`new URL(link, location.origin)`); bỏ câu về phần trong ngoặc
  vuông. Không vẽ mã QR minh hoạ vì không quét được và web chưa có thư viện tạo QR.
- Mỗi thanh điểm có vạch khoảng tin cậy 95% (mean ± ci95, cắt trong 1–5) và chữ "± 0,19"; aria-label đọc cả khoảng.
  Phần "Đọc nhanh" ghi "chưa đủ chắc" khi hai khoảng chồng nhau như kế hoạch. Khi `enough_raters` false hiện nhãn
  "Chỉ để tham khảo" thay cho nhãn "Số liệu minh hoạ" của prototype.
- Tên giọng theo adapter (Giữ giọng nhân vật, Giọng mới của nhóm, Giữ giọng nhân vật · bản nhanh, Giọng đọc chuẩn,
  Bản gốc chưa học tiếng Việt, Bản thử nghiệm giữ chất giọng) cộng hậu tố theo mức: m2 không ghi, m3 "· khớp chính
  xác", m1 "· co giãn tốc độ" (trừ mms_tts_vie chỉ có một mức). Khoá lạ hiện "Giọng <khoá>".
- Tiến độ người nghe vẽ theo `target_raters` (không có thì `min_raters`), vạch "Tối thiểu" theo `min_raters`; bộ
  không đặt tối thiểu thì ghi "Khảo sát không đặt số người tối thiểu.". Bộ chọn sẵn: bộ chính đang mở, rồi bộ đang
  mở, rồi bộ đầu tiên; bộ và tab giữ trên URL (`?set=&tab=`).

## Hệ quả

Quản trị viên tự xử lý yêu cầu rút câu trả lời mà không cần nhóm phát triển; script delete_session vẫn dùng được.
