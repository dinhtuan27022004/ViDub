# 0105. Cấu hình: mở rộng biến môi trường, profile dev, device và paths

- Trạng thái: chấp nhận
- Phạm vi: dubcore.core.config, configs/pipeline.yaml, configs/presets.ckpt.yaml

## Bối cảnh

Code khung ghi đường dẫn cứng `envs/<venv>/bin/python` và `/data/models/...`. Máy dev chạy trực tiếp
(không Docker) với `DUB_DATA_DIR=./data`, `DUB_VENVS_DIR=./.venvs`; trong Docker là `/data` và `/opt/venvs`.
docs/dev/conventions.md yêu cầu `python: ${DUB_VENVS_DIR:-/opt/venvs}/<env>/bin/python`, model dưới
`${DUB_DATA_DIR:-/data}/models/`, và thêm profile `dev` dùng adapter mock. Mục Giao diện nội bộ có
`cfg["device"]` và `cfg["paths"]` (voices_dir, models_dir) mà YAML của code khung không khai.

## Quyết định

- `load_config(path)` (dubcore.core.config; registry.load_config gọi lại) gộp includes rồi mở rộng đệ quy
  `${VAR}` và `${VAR:-mặc định}` trong mọi chuỗi (mặc định dùng khi biến chưa đặt hoặc rỗng, cho phép lồng
  `${...}`). DUB_DATA_DIR mặc định /data, DUB_VENVS_DIR mặc định /opt/venvs. Biến khác chưa đặt mà không có
  mặc định thì INVALID_ADAPTER_PARAMS (không thay bằng chuỗi rỗng). Chuỗi có `${` trong YAML đặt trong nháy.
- File cấu hình: DUB_CONFIG, không có thì `<DUB_ROOT hoặc gốc repo>/configs/pipeline.yaml`.
- Profile mặc định của tiến trình: `--profile`, rồi DUB_PROFILE, rồi gpu12.
- pipeline.yaml thêm: venv `bench`; khối `paths` {data_dir, jobs_dir, voices_dir, models_dir}; khoá `device`
  ở từng profile (gpu12, gpu24: cuda; cpu_debug, dev: cpu); profile `dev` đổi separate, asr (kèm align),
  diarize, translate, tts sang adapter `mock` ở venv core, extract và mix giữ ffmpeg.
- `configs/presets.ckpt.yaml` là file chỉ có chú thích (gộp vào thành rỗng) cho tới khi scripts/register_ckpt.py
  sinh preset checkpoint.
- Tuỳ chọn job mặc định (`default_job_options`) theo Schema Job của API, adapter lấy từ khối stages gốc.

## Hệ quả

- Job tạo với options.tts.adapter mặc định (indextts2_vi) vẫn chạy mock ở profile dev, vì preset trùng tên
  adapter gốc dùng khối của profile (quy tắc của code khung). Chọn rõ preset khác (ví dụ f5tts_vi) thì preset
  thắng profile.
- describe_stage ở profile dev báo mục "indextts2_vi" với `adapter: "mock"`.
