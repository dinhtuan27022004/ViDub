# 0206. Đường dẫn file trong CSDL là tương đối; file luôn định vị bằng ID

- Trạng thái: chấp nhận
- Phạm vi: server/app/core/storage.py, cột voices.audio_path, mos_items.*_path, outputs.path, speakers.ref_audio,
  segments.tts_audio

## Bối cảnh

Mục Cơ sở dữ liệu ghi ví dụ đường dẫn tuyệt đối (`voices.audio_path: /data/voices/{voice_id}.wav`,
`mos_items.audio_path: /data/eval/mos/{set_id}/{item_id}.wav`) trong khi đường dẫn trong thư mục job là tương
đối (`tts/12.wav`, `output/r1/dubbed.mp4`). Máy dev chạy với DUB_DATA_DIR=./data, Docker dùng /data; sao lưu
và khôi phục chuyển máy.

## Quyết định

- Cột trong job lưu đường dẫn tương đối với thư mục job; cột ngoài job (voices, mos_items) lưu tương đối với
  DUB_DATA_DIR (`voices/voice_3h8d1x7k.wav`, `eval/mos/set_x/mi_y.wav`).
- Code đọc file không tin cột: dựng đường dẫn từ ID bằng app.core.storage (kiểm dạng ID, chặn path traversal);
  khi phải đọc giá trị cột thì qua `resolve_in_job`/`resolve_in_data` (từ chối đường dẫn tuyệt đối hoặc thoát
  ra ngoài).

## Hệ quả

Đổi DUB_DATA_DIR hay chuyển máy không cần sửa dữ liệu.
