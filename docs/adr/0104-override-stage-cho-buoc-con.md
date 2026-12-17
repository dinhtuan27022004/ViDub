# 0104. override_stage áp quy tắc đổi adapter cho cả bước con

- Trạng thái: chấp nhận
- Phạm vi: dubcore.core.registry, configs/pipeline.yaml

## Bối cảnh

`override_stage` của code khung bỏ `params` và `oom_fallback` cũ khi khối mới đổi adapter, nhưng chỉ ở cấp
khâu. Bước con như `asr.align` được gộp sâu, nên profile dev đổi `align` sang adapter mock vẫn mang theo
params của WhisperX (model_dir, device...) và tạo adapter mock báo INVALID_ADAPTER_PARAMS.

## Quyết định

`override_stage` xử lý mọi khối con có khoá `adapter` (ở khối cũ hoặc khối mới) bằng chính quy tắc đó, đệ
quy: đổi adapter thì bỏ params/oom_fallback cũ của khối con; cùng adapter thì gộp sâu như cũ. Các khối khác
(params, duration...) giữ cách gộp sâu của code khung.

## Hệ quả

- Profile dev cho `asr.align` là `{adapter: mock, params: {}}`; profile cpu_debug vẫn chỉ đổi
  `align.params.device` sang cpu.
- oom_fallback của asr thêm `align: {params: {device: cpu}}` theo bảng "Chạy model trên GPU" (căn mốc trên
  CPU khi hạ bậc), và separate thêm `shifts: 0` theo mục Giao diện nội bộ.
