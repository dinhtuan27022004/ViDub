# 0404. Venv bench theo giới hạn của unbabel-comet (numpy 1.26)

- Trạng thái: chấp nhận
- Phạm vi: envs/bench, python -m dubcore.bench score

## Bối cảnh

Mục 09 cần trong một venv chấm: COMET (unbabel-comet), jiwer, sacrebleu, pyannote.metrics, torchmetrics
(SI-SDR), WavLM và ECAPA cho SECS, UTMOS (torch.hub tarepan/SpeechMOS), pyloudnorm, PhoWhisper (transformers),
EnglishTextNormalizer của openai-whisper, OpenCC. unbabel-comet 2.2.7 (bản mới nhất) đòi `numpy<2`,
`torchmetrics<0.11`, `protobuf<5`, `transformers<5`, `huggingface-hub<1.0`, `jsonargparse==3.13.1`;
pyannote.metrics 4.x đòi numpy>=2.2; pyarrow >= 23 đòi NumPy 2 lúc chạy (metadata không ghi).

## Quyết định

Một venv bench với numpy 1.26.4, torchmetrics 0.10.3 (đã có ScaleInvariantSignalDistortionRatio),
pyannote.metrics 3.2.1 + pyannote.core 5.0.0, protobuf 4.25.8, transformers 4.57.6, huggingface-hub 0.36.2,
speechbrain 1.1.1, jiwer 4.0.0, sacrebleu 2.6.0, pyloudnorm 0.2.0, openai-whisper 20250625, opencc 1.1.9
(gói pip `opencc`, có `OpenCC("t2s.json")`), pyarrow 22.0.0 (đọc parquet bộ dữ liệu), setuptools 80.9.0.

## Hệ quả

- Đã chạy thật (CPU, offline): PhoWhisper-small chép lại audio của 5 TTS, SECS WavLM và ECAPA, UTMOS qua
  `torch.hub.load('tarepan/SpeechMOS:v1.2.0', 'utmos22_strong', trust_repo=True)` với
  `TORCH_HOME=$DUB_DATA_DIR/models/torch`, BLEU/chrF++, DER, SI-SDR, LUFS, EnglishTextNormalizer, OpenCC.
- COMET chỉ kiểm import (`comet.load_from_checkpoint`); model wmt22-comet-da (2,3 GB) và tokenizer
  xlm-roberta-large để priority later trong models.lock.yaml.
- Không có bánh xe pyarrow mới hơn 22 cho venv này; khi COMET bỏ giới hạn numpy<2 thì nâng cả venv lên numpy 2.
