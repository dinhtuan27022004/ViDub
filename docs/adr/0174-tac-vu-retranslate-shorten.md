# 0174. Tác vụ retranslate và shorten

- Trạng thái: chấp nhận
- Phạm vi: dubcore.translate.stage (run_task), dubcore.translate.core (translate_one, shorten_one)

## Bối cảnh

Mục Giao diện nội bộ ghi shorten "giữ nguyên vi_edited", còn endpoint POST .../shorten ghi "đặt vi_edited=false".
Kế hoạch không nói retranslate có nhắc lại xưng hô hay rút gọn không, và sự kiện segment_done mang gì.

## Quyết định

- retranslate: ngữ cảnh 2 câu trước và 2 câu sau (kèm vi hiện có), hint của task_params, ma trận hiện tại (không
  bắt buộc đã duyệt); lệch xưng hô và adapter uses_address thì dịch lại một lần với strict_address; dài hơn
  vi_max_chars và adapter respects_max_chars thì rút gọn tối đa 2 lần. Ghi vi, vi_max_chars, vi_edited=false,
  tts_stale=true, translation {stale: false, matrix_version}, flags.address_mismatch, flags.too_long.
  segment_done kèm vi, address_mismatch, too_long.
- shorten: theo mục Giao diện nội bộ (khâu ghi job.json): giữ nguyên vi_edited; vi đổi thì tts_stale=true;
  tính lại flags.too_long và flags.address_mismatch; không đụng translation. max_chars lấy task_params.max_chars,
  không có thì vi_max_chars. Bản rút gọn chỉ được nhận khi ngắn hơn, không còn chữ Hán và không làm lệch xưng hô
  một câu đang đúng. segment_done kèm vi, previous_vi, still_too_long (đúng result của endpoint). vi_edited
  trong CSDL do API quyết theo endpoint (runner chỉ nhập vi, translation, flags).
- Adapter của job không cài AddressSuggester thì shorten dùng stages_default.translate; không có nữa mà adapter
  vẫn respects_max_chars thì rút gọn bằng dịch lại kèm lời nhắc ngắn hơn; không thì lỗi SHORTEN_UNSUPPORTED.
- Câu lỗi riêng lẻ báo segment_failed (STAGE_FAILED kèm adapter_code, ví dụ NO_VI); tiến trình vẫn thoát 0.

## Hệ quả

- "Hoàn tác" dùng previous_vi trong kết quả task như endpoint mô tả.
