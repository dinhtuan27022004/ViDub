# 0100. Mã thoát của dubcore.run: OOM là 10, --degrade là tên cũ của --oom-level

- Trạng thái: chấp nhận
- Phạm vi: dubcore.core.run, dubcore.core.interfaces, runner (server)

## Bối cảnh

Kế hoạch ghi hai bộ mã thoát khác nhau cho `python -m dubcore.run`:

- Code khung `interfaces.py` (`STAGE_EXIT_CODES`) và mục "Cô lập môi trường": 0 xong; 10 GPU_OUT_OF_MEMORY;
  11 MODEL_LOAD_FAILED; 12 NO_SPEECH_DETECTED; 13 LANGUAGE_NOT_SUPPORTED; 14 FFMPEG_FAILED; 15 TTS_FAILED;
  1 lỗi không lường trước. Runner chạy lại với `--oom-level 1`.
- Mục "Giao diện nội bộ" của Hợp đồng API và mục "Chạy model trên GPU": 0 xong; 1 lỗi khâu; 75 hết VRAM;
  runner chạy lại với `--degrade 1`.

Theo thứ tự ưu tiên của docs/dev/conventions.md, code khung đứng trên Hợp đồng API và Thiết kế hệ thống.

## Quyết định

- Mã thoát theo `STAGE_EXIT_CODES` của code khung: 10, 11, 12, 13, 14, 15; 1 cho mọi mã khác (STAGE_FAILED,
  mã khâu riêng như ADDRESS_MATRIX_NOT_APPROVED). Không dùng 75.
- Thêm mã 2 cho lỗi cú pháp dòng lệnh (argparse); dòng error kèm `code` STAGE_FAILED và
  `details.adapter_code` USAGE_ERROR.
- Cờ chuẩn là `--oom-level N`; `--degrade N` được nhận như tên khác của cùng cờ để lệnh viết theo Hợp đồng
  API vẫn chạy. `cfg["degrade"]` và `cfg["oom_level"]` mang cùng giá trị.
- Mã thoát 143 (128 + SIGTERM) khi bị huỷ: SIGTERM thành SystemExit để unload() và khối finally chạy.

## Hệ quả

- Runner: thấy mã 10 (hoặc dòng error có code GPU_OUT_OF_MEMORY) thì chạy lại một lần với `--oom-level 1`;
  vẫn 10 thì khâu failed GPU_OUT_OF_MEMORY. Tiến trình chết không kịp ghi dòng error thì dùng
  `dubcore.core.errors.error_from_exit(stage, returncode)` để suy mã.
- Contract test `DUBCORE_FAKE_OOM=1` thoát mã 10 (xem docs/adr/0106 cho ý nghĩa giá trị n).
