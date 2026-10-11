## Kiến trúc adapter

### Mã lỗi adapter đổi sang mã lỗi khâu

dubcore.run đổi mã lỗi riêng của adapter sang mã lỗi khâu mà API và web dùng, và giữ mã gốc trong error.details.adapter_code.

| Mã của adapter | Mã lỗi khâu | Mã thoát |
|---|---|---|
| GPU_OUT_OF_MEMORY (torch.cuda.OutOfMemoryError, nhận theo tên lớp hoặc thông điệp 'CUDA out of memory') | GPU_OUT_OF_MEMORY | 10 (runner chạy lại một lần với --oom-level 1) |
| MODEL_LOAD_FAILED (thiếu checkpoint, size mismatch, ImportError qua wrap_load; thiếu biến môi trường) | MODEL_LOAD_FAILED | 11 |
| ADAPTER_NOT_FOUND | MODEL_LOAD_FAILED | 11 |
| INVALID_ADAPTER_PARAMS (sai tham số YAML, preset hoặc profile lạ, khoá lạ trong khối duration) | MODEL_LOAD_FAILED | 11 |
| MODEL_NOT_LOADED | MODEL_LOAD_FAILED | 11 |
| NO_SPEECH_DETECTED (khâu asr) | NO_SPEECH_DETECTED | 12 |
| LANGUAGE_NOT_SUPPORTED (khâu asr: detected_lang không phải en/zh) | LANGUAGE_NOT_SUPPORTED | 13 |
| LANGUAGE_NOT_SUPPORTED hoặc NO_SPEECH_DETECTED (khâu tts hoặc tác vụ synthesize) | TTS_FAILED | 15 |
| FFMPEG_FAILED (extract, Stretcher, mix) | FFMPEG_FAILED | 14 |
| REF_TEXT_REQUIRED | TTS_FAILED | 15 |
| DURATION_STRATEGY_UNSUPPORTED | TTS_FAILED | 15 |
| DURATION_CONTROL_UNSUPPORTED | TTS_FAILED | 15 |
| INVALID_TARGET_DURATION (thay cho SEGMENT_TIME_INVALID cũ trong DurationController) | TTS_FAILED | 15 |
| INVALID_DURATION_FACTOR (ngoài 0,5–2,0; API đã chặn bằng 422 INVALID_OPTIONS, đây là lớp phòng thủ) | TTS_FAILED | 15 |
| EMPTY_AUDIO (adapter trả audio rỗng, hoặc trim_silence không thấy tiếng) | TTS_FAILED | 15 |
| TTS_FAILED | TTS_FAILED | 15 |
| Exception khác ở khâu tts hoặc tác vụ synthesize (details.adapter_code = tên lớp) | TTS_FAILED | 15 |
| Exception khác ở các khâu còn lại (details.adapter_code = tên lớp) | STAGE_FAILED (đề xuất bổ sung canon mục 6, chờ nhóm duyệt ở đầu GĐ1) | 1 |
| Quá timeout_s của khâu (runner kill nhóm tiến trình) | STAGE_TIMEOUT | không có (runner đặt) |
| Mất heartbeat worker GPU quá 30 giây | WORKER_LOST | không có (orchestrator đặt) |

