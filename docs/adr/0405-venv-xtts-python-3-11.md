# 0405. Venv xtts dùng Python 3.11 thay vì 3.10

- Trạng thái: chấp nhận
- Phạm vi: envs/xtts, adapter tts.vixtts

## Bối cảnh

Kế hoạch ghi venv xtts dùng Python 3.10 "theo run.sh" của vixtts-demo. Quy ước mục 3 chốt Python 3.11 cho mọi
venv trừ khi thư viện bắt buộc khác. `setup.py` của fork thinhlpg/TTS tag 0.1.1 cho phép `>=3.9,<3.12`.
Với Python <= 3.10, requirements của fork ép `numpy==1.22.0` (bản 2021); với Python > 3.10 là
`numpy>=1.24.3`. Coqui TTS 0.22 dùng `GPT2InferenceModel(GPT2PreTrainedModel).generate`, mà transformers từ
4.50 bỏ GenerationMixin khỏi PreTrainedModel.

## Quyết định

Python 3.11 cho venv xtts, numpy 1.26.4 (pandas<2.0 của fork không chạy với numpy 2), transformers 4.49.0,
Cython 0.29.37 (đúng `cython~=0.29.30` trong build-system của fork), vinorm 2.0.7.

## Hệ quả

- Đã chạy thật trên GPU: `Xtts.init_from_config` + `load_checkpoint(checkpoint_dir=$DUB_DATA_DIR/models/viXTTS)`
  (có speakers_xtts.pth), `get_conditioning_latents`, `inference(..., language="vi", speed=1.0)` ra 24 kHz;
  PhoWhisper-small chép lại đúng 7/9 từ. `torch.load` mặc định của torch 2.8 nạp được checkpoint, không cần
  TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD. transformers 4.49 in cảnh báo GenerationMixin (vô hại ở bản này).
- `vinorm.TTSnorm` chạy được (đọc số thành chữ, thêm " .." cuối câu): adapter nên cắt dấu chấm thừa.
- Comment "Python 3.10" của venv xtts trong configs/pipeline.yaml cần sửa thành 3.11 (file của nhóm cấu hình).
