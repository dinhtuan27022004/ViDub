# 0401. Venv speech: whisperx 3.8.6 + pyannote.audio 4.0.7 + faster-whisper 1.2.1

- Trạng thái: chấp nhận
- Phạm vi: envs/speech, adapter asr.faster_whisper, asr.whisperx_align, diarize.pyannote

## Bối cảnh

Kế hoạch gom faster-whisper, whisperx và pyannote.audio 4 vào một venv. whisperx 3.8.6 (bản mới nhất)
đòi `torch~=2.8.0`, `torchaudio~=2.8.0`, `torchvision~=0.23.0`, `torchcodec>=0.6,<0.8`,
`pyannote-audio>=4.0.0`, `faster-whisper>=1.2.0`, `huggingface-hub<1.0`. pyannote.audio 4.0.7 đòi
`torch>=2.8`, `torchcodec>=0.7`. torchcodec phải khớp bản torch (0.7 ↔ torch 2.8); để resolver tự chọn thì
có thể ra bản mới không chạy với torch 2.8.

## Quyết định

Ghim: torch/torchaudio 2.8.0+cu128, torchvision 0.23.0+cu128, torchcodec 0.7.0 (resolver lấy bản +cu128 từ
index PyTorch), faster-whisper 1.2.1, ctranslate2 4.8.2, whisperx 3.8.6, pyannote.audio 4.0.7,
transformers 4.57.6 và huggingface-hub 0.36.2 (nhánh 4.x vì hub < 1.0), numpy 2.2.6. Khoá đầy đủ ở
`envs/speech/requirements.txt`.

## Hệ quả

- Đã chạy thật trên máy dev (HF_HUB_OFFLINE=1, model dưới data/models):
  - CPU: faster-whisper-small int8 nhận đúng en (p=0,999) và zh (p=0,995); whisperx căn mốc en và zh với
    `model_dir=whisperx_align, model_cache_only=True`; pyannote community-1 `Pipeline.from_pretrained(<thư mục>)`.
  - GPU (RTX 5070 Ti, sm_120): faster-whisper-large-v3 `int8_float16`, căn mốc và pyannote trên cuda; clip
    `clip_30s_en`: 2 người nói, DER (collar 0,5) 0,058; `clip_30s_zh`: 2 người nói, DER 0,113.
- ctranslate2 dùng cuBLAS/cuDNN của CUDA 12: adapter nên `import torch` trước `faster_whisper` để nạp thư
  viện của wheel `nvidia-*-cu12` (12.8) thay vì bản 12.6 hệ thống tìm qua ldconfig.
- `pyannote.audio` 4 in cảnh báo `std(): degrees of freedom` ở câu ngắn; không ảnh hưởng kết quả.
