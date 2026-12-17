# 0152. Khâu extract: tạo adapter qua registry và canh mốc âm thanh theo video

- Trạng thái: chấp nhận
- Phạm vi: dubcore.audio.extract, dubcore.adapters.extract.ffmpeg_extract, dubcore.audio.probe

## Bối cảnh

Mục Giao diện nội bộ ghi khâu extract "không có model nên không qua registry", trong khi code khung có
Stage.EXTRACT, Protocol Extractor, MANIFEST "extract.ffmpeg_extract" và stages.extract. Thử trên media tổng hợp
cho thấy: AAC trong mkv có start_time âm (mẫu mồi 23 ms) nên WAV giải mã thẳng bị trễ 23 ms so với hình; bộ giải
mã AAC trả dư vài chục ms ở cuối; luồng tiếng bắt đầu muộn hơn hình (itsoffset) thì WAV mất phần lệch.

## Quyết định

- Khâu tạo adapter bằng `registry.create_from_config("extract", cfg["stages"]["extract"])` như mọi khâu (code khung
  ưu tiên hơn); adapter vẫn ở venv core và chỉ dùng ffmpeg/ffprobe.
- Một lệnh ffmpeg ghi cả hai file với `-copyts` và `aresample=<sr>:async=1:first_pts=<mốc hình>` rồi
  `atrim=end_sample=…` tới hết luồng tiếng (start_time + duration của luồng tiếng): mẫu mồi bị bỏ, tiếng bắt đầu
  muộn được đệm lặng, nên giây t của WAV đúng là giây t của video (đo bằng tiếng click: lệch dưới 1 ms với mp4,
  mov, mkv AAC/MP3, webm Opus).
- `duration` trong job.json là format.duration của ffprobe (cùng số API đo lúc tải lên), làm tròn 10 ms.
- Thiếu file tải lên, file hỏng, không có luồng tiếng (details.reason `no_audio_stream`) đều là FFMPEG_FAILED
  (mã thoát 14). Tiến độ đọc từ `-progress pipe:1` của ffmpeg ("Đã lấy âm thanh 120/312 giây").

## Hệ quả

- Độ dài WAV bằng độ dài luồng tiếng mà container khai báo (±10 ms), có thể ngắn hơn số mẫu bộ giải mã trả ra.
