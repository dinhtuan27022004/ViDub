# 0880. Chuẩn hoá và kiểm mẫu giọng tải lên (POST /voices)

- Trạng thái: chấp nhận
- Phạm vi: server/app/voices/sample.py, server/app/routers/voices.py

## Bối cảnh

Hợp đồng API ghi mẫu “dài 5 đến 15 giây”, “gần như im lặng hoặc không đọc được” là 422 VOICE_SAMPLE_INVALID,
“không phải wav, mp3, flac, m4a” là 415, ffmpeg chạy trong tiến trình (timeout 15 giây), bỏ lặng đầu cuối, cắt về
10 giây khi không có ref_text. Kế hoạch không nói độ dài đo trước hay sau khi bỏ lặng, ngưỡng “gần như im lặng”,
cũng không phân biệt 415 với 422 khi đuôi đúng mà nội dung sai. Mục bảng voices của Thiết kế hệ thống
(07-…-04) lại ghi “mẫu tải lên dài 3 đến 15 giây”, còn Quy ước chung của Hợp đồng API tách rõ “mẫu thư viện 5–15
giây; mẫu thay cho nhân vật 3–15 giây” và trang Giọng đọc (F23) ghi 5–15 giây.

## Quyết định

- Thứ tự kiểm theo docstring hợp đồng: name, gender, ref_text (400) → consent_note (422 CONSENT_REQUIRED) →
  dung lượng (413) → đuôi (415) → đĩa (507) → ffprobe/ffmpeg.
- ffprobe không đọc được file: 422 VOICE_SAMPLE_INVALID, details.reason `unreadable`. Đọc được nhưng không có
  luồng âm thanh hoặc định dạng không thuộc họ wav, mp3, flac, mov/mp4/m4a: 415 UNSUPPORTED_MEDIA_TYPE.
- Độ dài 5–15 giây (Hợp đồng API thắng Thiết kế hệ thống theo thứ tự ưu tiên của docs/dev/conventions.md;
  3–15 giây chỉ áp cho PUT ref-audio của nhân vật) đo trên file gốc (ffprobe), reason `too_short` /
  `too_long` kèm `duration`.
- Đích: WAV PCM 16 bit mono 24 kHz; bỏ lặng đầu cuối bằng `silenceremove` (ngưỡng −50 dBFS, giữ 50 ms) hai chiều
  (areverse); không có ref_text thì `-t 10`.
- “Gần như im lặng” (reason `silent`): sau khi bỏ lặng còn dưới 3 giây (REF_AUDIO_MIN_SEC, cùng mức tối thiểu
  của mẫu tham chiếu) hoặc đỉnh âm dưới −45 dBFS.
- Mọi tiến trình con chia chung ngân sách 15 giây (FFMPEG_TIMEOUT_SEC); hết giờ là reason `timeout`.
- File tải lên chép tạm vào /data/voices/tmp/upload-*.{ext} rồi xoá; file đích ghi `.part` rồi os.replace; lỗi
  CSDL thì xoá file đích.

## Hệ quả

`duration` trong response là độ dài sau chuẩn hoá (12.4 giây có ref_text, 10.0 giây khi bị cắt). Mẫu 5 giây có
hơn 2 giây lặng bị từ chối là `silent`.
