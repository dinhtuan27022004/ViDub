# 1002. Adapter diarize.nemotron3, venv nemo (Python 3.12, NeMo main ghim commit), khoá input của khâu diarize

- Trạng thái: chấp nhận
- Phạm vi: dubcore/dubcore/adapters/diarize/nemotron3.py, dubcore/dubcore/audio/diarize.py (khoá `input`),
  envs/nemo/, scripts/build_envs.sh, mục envs và presets.diarize của configs/pipeline.yaml, models.lock.yaml

## Bối cảnh

- Bench diar_v0 (ADR 1001; nhãn nháp do Claude đoán, người dùng chấp nhận dùng để chọn): nvidia/Nemotron-3-
  Diarization (ra 23/09/2026, OpenMDW 1.1, dùng thương mại được) trên tiếng gốc đúng người nói 0,794 thời lượng
  câu so với 0,754 của community-1 trên vocals; chỉ tính câu có nhãn chắc: +5,6 điểm, CI 95% [+0,5; +11,3].
  Cùng model trên vocals chỉ +1,8 điểm; community-1 thì ngược lại, trên vocals tốt hơn trên tiếng gốc.
- Model chỉ chạy bằng NeMo. nemo-toolkit 3.0.0 trên PyPI không nạp được (`self_attention_model='rope' is not
  supported`); nhánh main đòi Python >= 3.12, khác quy ước "Python 3.11 cho mọi venv".
- Model có tối đa 8 kênh người nói mỗi file (theo thứ tự xuất hiện) và không nhận số người nói; contract test
  đòi `max_speakers=1` thì chỉ còn một nhãn.

## Quyết định

- Venv mới `nemo`: `envs/nemo/python-version` = 3.12, `requirements.in` ghim torch 2.8.0+cu128 và
  `nemo_toolkit[asr] @ git+https://github.com/NVIDIA/NeMo@218d0b44...` (14/10/2026), khoá sinh bằng
  `scripts/build_envs.sh --lock nemo`; thêm vào ALL_ENVS và phần kiểm import của build_envs.sh. Đổi commit NeMo
  thì chạy lại `bench --suite diarize`.
- Model `nemotron-3-diarization` trong models.lock.yaml (file `Nemotron-3-Diarization.nemo`, revision f667ed73,
  gated: chỉ fetch_models.py cần HF token), nạp bằng `SortformerEncLabelModel.restore_from(<file .nemo>)` với
  `HF_HUB_OFFLINE=1`, không bao giờ gọi from_pretrained.
- Adapter `diarize.nemotron3` (venv nemo) giữ giao diện Diarizer: preset offline của model card (chunk 340, ngữ
  cảnh phải 40, FIFO 40, cập nhật cache 300, spkcache 264), đọc WAV bằng soundfile, đổi về 16 kHz mono trong bộ
  nhớ, exclusive như pyannote (make_exclusive + merge_turns). min_speakers bị bỏ qua (ghi log);
  max_speakers = k thì giữ k kênh nói nhiều nhất, lượt của kênh khác chuyển sang kênh được giữ có xác suất
  trung bình cao nhất trên đoạn của lượt. Cả 8 kênh đều hoạt động thì ghi cảnh báo (có thể nhiều nhân vật hơn
  mức model tách được). OOM để dubcore.run trả mã 10; oom_fallback là device cpu.
- Khâu diarize đọc `stages.diarize.input`: `vocals` (mặc định, như cũ) hoặc `mix` (audio/source_16k.wav của khâu
  extract). Mẫu giọng refs/SPK_n.wav luôn cắt từ stems/vocals.wav vì TTS cần giọng sạch. Giá trị khác hoặc thiếu
  file thì STAGE_FAILED.
- Preset `presets.diarize.nemotron3` (input: mix). Khối gốc `stages.diarize` CHƯA đổi sang nemotron3: video tới 30
  phút có thể quá 8 nhân vật, trong khi community-1 không giới hạn; đổi mặc định sau khi có lớp nhận lại nhân vật
  trên cả phim (chạy theo cửa sổ và nối nhãn), hoặc khi người dùng chấp nhận giới hạn 8 người. (Đã đổi ở ADR
  1003: `stages.diarize` là nemotron3, preset nemotron3 bỏ, community-1 thành preset `pyannote`.)

## Hệ quả

- Bench `--presets nemotron3` qua adapter cho cùng kết quả bản thử nghiệm (DER theo câu 0,169, đúng theo câu
  0,812), 0,2–0,3 s mỗi clip 2–4 phút trên RTX 5070 Ti (clip đầu khoảng 4 s do khởi động CUDA), VRAM đỉnh
  khoảng 0,6 GB.
- Venv nemo nặng khoảng 7,5 GB. Test model thật: `.venvs/nemo/bin/python -m pytest
  dubcore/tests/test_adapters_audio_models.py -k nemotron3` (pytest cài tay như venv speech).
