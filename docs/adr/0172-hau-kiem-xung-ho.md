# 0172. Hậu kiểm xưng hô: khớp theo âm tiết, loại ngôi thứ ba và từ ghép

- Trạng thái: chấp nhận; luật "thiếu từ gọi là lệch" đã bỏ ở ADR 1040
- Phạm vi: dubcore.translate.address (check_address, has_phrase, find_terms, other_terms_for)

## Bối cảnh

Code của mục Giao diện nội bộ so khớp "theo cụm từ" trên `vi.lower()` và ghi rõ luật có thể bắt nhầm khi câu
nhắc tới người thứ ba ("ông ấy"). Tiếng Việt viết tách âm tiết nên so chuỗi con sẽ khớp nhầm ("anh" trong
"thanh", "chú" trong "chú ý"), và từ ngắn nằm trong từ dài ("bạn" trong "các bạn").

## Quyết định

- Giữ nguyên luật: câu gốc có ngôi thứ hai (你/您/妳, you/your...) mà lời Việt thiếu từ gọi của ô thì lệch; lời
  Việt dùng từ gọi/tự xưng nào khác {term, self_term} thì lệch.
- So khớp sau NFC + chữ thường, theo dãy âm tiết (`\w+`), giữ dấu ("ánh" khác "anh").
- Không tính: từ một âm tiết theo sau bởi "ấy", "ta", "nọ" (ngôi thứ ba; không gồm "kia", "đó" vì "Ê, anh kia!"
  vẫn là gọi); vài từ ghép không phải xưng hô (chú ý, cô đơn, anh hùng, lông mày, một mình, bác sĩ...); từ
  ngắn nằm gọn trong một từ dài hơn cũng có trong danh sách (bạn trong "các bạn").
- other_terms = mọi từ gọi, gợi ý và tự xưng của ma trận cộng bảng thông dụng (anh, em, chị, ông, bà, cô, chú,
  bác, cậu, dì, cháu, tôi, tớ, mình, tao, mày, bạn, sếp, ngài, mọi người, các bạn...); "con" chỉ tính khi ma
  trận dùng (quá nhập nhằng: "con mèo").

## Hệ quả

- Ít cờ "Cần kiểm tra" nhầm hơn; vẫn chỉ gắn cờ, không tự sửa câu. Metric term adherence của dubcore.bench
  dùng cùng hàm nên số so được với nhau.
