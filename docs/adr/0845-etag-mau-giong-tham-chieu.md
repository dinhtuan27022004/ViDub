# 0845. ETag của mẫu giọng tham chiếu có băm nội dung

- Trạng thái: chấp nhận
- Phạm vi: server/app/routers/speakers.py (get_ref_audio), server/app/core/review.py (content_etag)

## Bối cảnh

Ví dụ của GET .../ref-audio dùng `ETag: "spk_0-ref-auto"`. Sau PUT ref-audio (hoặc khi chạy lại diarize) file
refs/SPK_n.wav đổi mà source có thể giữ nguyên (manual → manual), trình duyệt sẽ dùng bản cache cũ.

## Quyết định

ETag là `"spk_0-ref-<source>-<8 ký tự hex đầu của SHA-1 nội dung>"`, ví dụ `"spk_0-ref-manual-3f9a1c2e"`.
If-None-Match khớp trả 304; hỗ trợ Range (206) như các file audio khác.

## Hệ quả

Giữ tiền tố như ví dụ của kế hoạch, thêm hậu tố để cache luôn đúng. Đọc file một lần để băm (mẫu ≤ 10 giây).
