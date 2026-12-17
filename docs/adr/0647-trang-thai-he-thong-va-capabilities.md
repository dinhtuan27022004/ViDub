# 0647. GET /system/status và /system/capabilities khi worker chưa chạy

- Trạng thái: chấp nhận
- Phạm vi: server/app/schemas/system.py, server/app/routers/system.py

## Bối cảnh

Ví dụ /system/status luôn có số liệu GPU; khi worker GPU chưa từng ghi heartbeat thì không có tên GPU hay VRAM.
`models` trong ví dụ không có khâu extract. Capabilities ghi `duration_factor_range` null khi adapter không có
núm tốc độ.

## Quyết định

- `gpu.online` luôn có; mọi trường đo được (name, memory_total_mb, memory_used_mb, utilization_percent,
  last_heartbeat, current_*) là null khi không có heartbeat. `cpu_worker.last_heartbeat` cũng có thể null.
- `models` gồm đúng 6 khoá như ví dụ (separate, asr, diarize, translate, tts, mix); extract luôn là ffmpeg nên
  không liệt kê. `model` null với adapter không có checkpoint (ffmpeg_mix).
- `storage.free_gb` làm tròn 1 chữ số.
- `duration_factor_range` (cả cấp gốc và từng adapter) là `[min, max]` hoặc null. `limits.max_media_duration` là
  số giây, `voice_sample_seconds` là `[5, 15]`.

## Hệ quả

Trang Hệ thống hiện “Chưa có” cho các trường null.
