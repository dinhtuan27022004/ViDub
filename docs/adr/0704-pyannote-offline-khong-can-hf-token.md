# 0704. Adapter diarize.pyannote: nạp offline từ thư mục, không đòi HF_TOKEN lúc chạy, exclusive, tắt telemetry

- Trạng thái: chấp nhận
- Phạm vi: dubcore/dubcore/adapters/diarize/pyannote.py, khối stages.diarize của configs/pipeline.yaml

## Bối cảnh

- Code khung có `requires_env` trong `@register` (registry.create báo MODEL_LOAD_FAILED khi thiếu biến), và mục
  Rủi ro nhắc "pyannote cần HF token". Nhưng mục "Cô lập môi trường" ghi HF_TOKEN chỉ dùng khi chạy
  fetch_models.py để tải trước model gated, KHÔNG truyền cho tiến trình khâu; thẻ adapter ghi "lúc chạy khâu không
  cần token".
- `Pipeline.from_pretrained(<chuỗi>)` hiểu chuỗi không phải đường dẫn có sẵn là repo Hugging Face và tải về.
- pyannote.audio 4 có telemetry gửi số liệu sử dụng khi `PYANNOTE_METRICS_ENABLED` bật.
- Kế hoạch: "OOM thì device cpu" (oom_fallback), exclusive true; kết quả DiarizeOutput có
  `exclusive_speaker_diarization`. Pipeline dự phòng speaker-diarization-3.1 (legacy) trả Annotation thường.

## Quyết định

- Đăng ký `@register(Stage.DIARIZE, "pyannote", venv="speech")` không có `requires_env`: lúc chạy không cần
  HF_TOKEN; thiếu model (thư mục không có config.yaml) thì MODEL_LOAD_FAILED ngay, thông điệp chỉ cách tải bằng
  scripts/fetch_models.py với HF_TOKEN. Không bao giờ gọi from_pretrained với tên repo.
- Đặt mặc định `PYANNOTE_METRICS_ENABLED=false` và `HF_HUB_OFFLINE=1` trong tiến trình trước khi import
  pyannote (dữ liệu của người dùng, chạy offline); người vận hành vẫn đặt khác được bằng biến môi trường.
- Audio đưa vào dạng `{"waveform": Tensor[1, T], "sample_rate": sr}` đọc bằng soundfile (không qua torchcodec).
- exclusive=true dùng `exclusive_speaker_diarization`, nối các lượt liền nhau cùng người; pipeline legacy thì tự
  bỏ phần chồng lời (đoạn chồng thuộc người chen vào). exclusive=false trả speaker_diarization nguyên bản.
- min_speakers/max_speakers từ options.diarize: giá trị < 1 bị bỏ, min > max thì hạ min về max.
- device cuda mà không có CUDA thì MODEL_LOAD_FAILED; hết VRAM thì lớp OutOfMemoryError của torch lọt ra để
  dubcore.run trả mã 10 và runner chạy lại với oom_fallback `device: cpu`.
- ref_min_s, ref_max_s, ref_min_confidence là tham số của adapter để khâu diarize đọc khi cắt mẫu giọng.

## Hệ quả

- Contract test "options.diarize.enabled=false chạy được khi không có HF_TOKEN" và chạy pyannote thật đều không
  cần token; máy demo chỉ cần token một lần lúc tải model.
