# 0107. Bổ sung cho DurationController và tiện ích audio

- Trạng thái: chấp nhận
- Phạm vi: dubcore.tts.duration, dubcore.core.audio_utils, dubcore.core.ffmpeg

## Bối cảnh

Chạy lại các phép thử của code khung với 3.000 tổ hợp ngẫu nhiên cho thấy `meta.total_speedup` có thể ghi
1,3001: `meta.stretch` được làm tròn LÊN 4 chữ số (1,174451 -> 1,1745) trong khi hệ số áp thật vẫn trong ngân
sách. Mục Giao diện nội bộ còn cho `target=None` khi nghe thử (sinh tự do), code khung thì báo lỗi.
Code khung `speech_bounds` dựng ma trận chỉ số khung × mẫu, tốn bộ nhớ với file dài; `estimate_speech_seconds`
cần `dubcore.text.vi_normalize` mà gói lõi chưa có.

## Quyết định

- `_stretch` làm tròn XUỐNG hệ số tempo tới 4 chữ số trước khi áp; `meta.stretch` đúng bằng hệ số đã áp, nên
  `meta.total_speedup` (làm tròn 4 chữ số) không bao giờ vượt `max_total_speedup`.
- `synthesize(req, target=None)`: chiến lược none (hoặc chỉ áp duration_factor nếu có), `target_duration`
  None, `meta.too_long` False, không có `fit_error`.
- Stretcher dùng dubcore.core.ffmpeg: tempo ngoài [0,5; 2,0] nối nhiều atempo; ffmpeg lỗi hoặc không có thì
  FFMPEG_FAILED kèm stderr_tail; file tạm được xoá khi lỗi. `DurationPolicy` kiểm thêm stretch_engine thuộc
  {atempo, rubberband}.
- `speech_bounds` tính RMS từng khung bằng tổng tích luỹ (cùng khung 25 ms, bước 10 ms, cùng ngưỡng), kết quả
  như code khung nhưng bộ nhớ tuyến tính theo độ dài file. `trim_silence` ghi file tạm .part rồi os.replace.
- `estimate_speech_seconds(text, ..., normalize=None)` dùng `dubcore.text.vi_normalize.normalize_vi` khi có;
  chưa có thì ghi cảnh báo một lần và chỉ chuẩn hoá NFC, mỗi chữ số tính một âm tiết.

## Hệ quả

- Vì khung 25 ms, speech_span đo dư tới khoảng 35 ms so với độ dài tiếng thật; mọi phần của hệ thống dùng
  chung hàm này nên số so được với nhau.
- Khi gói dubcore.text có normalize_vi, ước lượng của chiến lược native tự dùng nó (không cần sửa lõi).
