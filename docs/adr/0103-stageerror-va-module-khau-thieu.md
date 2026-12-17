# 0103. StageError và mã STAGE_MODULE_NOT_FOUND

- Trạng thái: chấp nhận
- Phạm vi: dubcore.core.interfaces, dubcore.core.stage_api, dubcore.core.run

## Bối cảnh

Mục "Giao diện nội bộ" nói khâu ném `StageError(code, message, details)` với code là mã lỗi khâu canon
(MODEL_LOAD_FAILED, NO_SPEECH_DETECTED, LANGUAGE_NOT_SUPPORTED, FFMPEG_FAILED, TTS_FAILED) hoặc
ADDRESS_MATRIX_NOT_APPROVED, nhưng code khung `interfaces.py` không định nghĩa StageError và `stage_error()`
chỉ biết AdapterError. Ngoài ra dubcore.run phải báo lỗi rõ khi venv thiếu module khâu (ví dụ chưa cài
dubcore.audio.extract) mà bảng ADAPTER_TO_STAGE không có mã nào cho trường hợp này.

## Quyết định

- Thêm `StageError(AdapterError)` vào `dubcore.core.interfaces` với chữ ký `StageError(code, message="",
  details=None, **extra)`. `stage_error()` giữ nguyên code của StageError (ở khâu tts vẫn áp quy tắc đổi
  LANGUAGE_NOT_SUPPORTED/NO_SPEECH_DETECTED sang TTS_FAILED); `details.adapter_code` lấy từ details nếu khâu
  đã ghi, không thì bằng code. Mã ngoài STAGE_EXIT_CODES thoát 1.
- Thêm dòng `"STAGE_MODULE_NOT_FOUND": "MODEL_LOAD_FAILED"` vào ADAPTER_TO_STAGE (mã thoát 11). dubcore.run
  ném mã này khi không import được module khâu hoặc module thiếu hàm điểm vào; details có module, function.
- Lỗi FFMPEG_FAILED từ dubcore.core.ffmpeg (và Stretcher) kèm `details.stderr_tail` như mục Mã lỗi của API.
- Thêm `dubcore.core.errors.error_from_exit()` cho runner khi tiến trình chết mà không ghi dòng error.

## Hệ quả

- Nhóm cần duyệt dòng mới trong ADAPTER_TO_STAGE như mọi mã adapter mới (canon mục 6).
- Test `test_every_adapter_error_code_in_source_is_mapped` quét mã nguồn dubcore: mọi `AdapterError("MÃ")`
  phải có trong ADAPTER_TO_STAGE; StageError không bị quét vì đã mang mã khâu.
