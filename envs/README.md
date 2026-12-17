# envs: venv của từng nhóm adapter

Mỗi thư mục là một venv dựng bằng uv tại `$DUB_VENVS_DIR/<env>` (máy dev: `.venvs/<env>`, Docker:
`/opt/venvs/<env>`). Tên env trùng mục `envs:` của `configs/pipeline.yaml`. Hướng dẫn đầy đủ, dung lượng và
kết quả kiểm tra: `docs/dev/envs.md`.

| Env | Python | Adapter | Gói chính (ghim) |
|---|---|---|---|
| core | 3.11 | API, runner, extract, mix, single_speaker, mock | thuộc nhóm core (envs/core) |
| demucs | 3.11 | separate.demucs | torch 2.8.0+cu128, demucs 4.1.0 |
| speech | 3.11 | asr.faster_whisper, asr.whisperx_align, diarize.pyannote | faster-whisper 1.2.1, ctranslate2 4.8.2, whisperx 3.8.6, pyannote.audio 4.0.7, torchcodec 0.7.0 |
| llm | 3.11 | translate.qwen25_hf, translate.nllb200, tts.mms_tts_vie | transformers 4.57.6, accelerate 1.15.0, bitsandbytes 0.50.2 |
| gguf | 3.11 | translate.qwen25_gguf | llama-cpp-python 0.3.36 dựng từ mã nguồn (CUDA nếu có nvcc hỗ trợ GPU), không có torch |
| f5tts | 3.11 | tts.f5tts_vi | f5-tts 1.1.22, datasets 4.8.5 |
| indextts | 3.11 | tts.indextts (indextts2_vi, indextts25_base, indextts25_vi) | IndexTTS d9e41aa (third_party/index-tts), transformers 4.52.1 |
| xtts | 3.11 | tts.vixtts | fork thinhlpg/TTS 0.1.1 (third_party/vixtts-TTS), transformers 4.49.0, vinorm 2.0.7 |
| nemo | 3.12 | diarize.nemotron3 | torch 2.8.0+cu128, nemo-toolkit nhánh main commit 218d0b44 (bản 3.0.0 trên PyPI không nạp được Nemotron-3), lightning 2.4.0, lhotse 2.0.0a6 (docs/adr/1002) |
| moss | 3.12 | diarize.moss (mặc định) | torch 2.8.0+cu128, transformers 5.20.1, accelerate 1.15.0, moss-transcribe-diarize commit e3bdd93f từ GitHub (docs/adr/1005) |
| bench | 3.11 | python -m dubcore.bench score | unbabel-comet 2.2.7, jiwer, sacrebleu, pyannote.metrics 3.2.1, torchmetrics 0.10.3, speechbrain 1.1.1, pyloudnorm, openai-whisper, opencc |

Trong mỗi thư mục:

- `requirements.in`: phụ thuộc trực tiếp, ghim `==`, kèm lý do. Sửa file này khi đổi phiên bản.
- `requirements.txt`: khoá đầy đủ, KHÔNG sửa tay; sinh bằng `scripts/build_envs.sh --lock <env>`.
- `indextts/upstream-lock.txt`: xuất từ `third_party/index-tts/uv.lock`, cũng sinh bằng `--lock indextts`.

Lệnh:

```bash
source scripts/dev-env.sh
scripts/build_envs.sh                 # dựng/cập nhật cả 9 env ML (idempotent)
scripts/build_envs.sh speech llm      # chỉ vài env
scripts/build_envs.sh --check         # chỉ kiểm import + torch.cuda.is_available()
scripts/build_envs.sh --lock bench    # sinh lại khoá sau khi sửa requirements.in
```

Mọi venv cài `dubcore` dạng editable (`uv pip install -e dubcore`). Adapter chạy bằng
`$DUB_VENVS_DIR/<env>/bin/python -m dubcore.run <khâu> ...`.
