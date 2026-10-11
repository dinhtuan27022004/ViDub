# 0406. Thư mục model dưới /data/models và định dạng models.lock.yaml

- Trạng thái: chấp nhận
- Phạm vi: models.lock.yaml, scripts/fetch_models.py, $DUB_DATA_DIR/models (Docker: /data/models)

## Bối cảnh

Kế hoạch có hai bộ tên thư mục model khác nhau: cây `/data/models` ở mục Thư mục dữ liệu (`indextts2-vi/`,
`indextts25/`, `f5tts-vi/`, `vixtts/`, `qwen2.5-7b-instruct/`, `hf/`) và đường dẫn trong `configs/pipeline.yaml`
của code khung (`index-tts-2-vietnamese`, `IndexTTS-2.5`, `indextts25_vi/ckpt_main`,
`F5-TTS-Vietnamese-ViVoice`, `viXTTS`, `Qwen2.5-7B-Instruct`, ...). Code khung ghi khoá ở
`configs/models.lock.yaml`, quy ước ghi `models.lock.yaml` ở gốc repo. Kế hoạch chỉ nói fetch_models.py "tải và
ghi sha256", chưa có định dạng. Thêm nữa: IndexTTS d9e41aa đọc model phụ ở `<model_dir>/hf_cache/` (thư mục
phẳng), `demucs --repo` (demucs 4.1.0) chỉ đọc file `.th` + `.yaml`, whisperx đọc model căn mốc zh dạng cache HF
trong `model_dir`, torch.hub đọc UTMOS ở `$TORCH_HOME/hub`.

## Quyết định

- Tên thư mục theo đúng code khung (thứ tự ưu tiên của quy ước). Bảng đầy đủ ở docs/dev/envs.md.
- `models.lock.yaml` ở gốc repo. Mỗi mục: name, priority (now | later | optional), profiles, used_by, env,
  source ({type: hf, repo, revision} | {type: url} | {type: github_archive, repo, ref, commit} |
  {type: local}), target, layout (local_dir | hf_cache | files | tree | symlinks), include/exclude, links,
  license, gated, link (nơi tìm bản có sẵn), size_bytes, files [{path, size, sha256, src|url}].
  `scripts/fetch_models.py` ghi ngược revision (commit), files, size, sha256; sha256 lệch thì báo lỗi.
- Bố trí riêng:
  - `indextts_aux/` chứa model phụ dùng chung (w2v-bert-2.0, semantic_codec_model.safetensors,
    campplus_cn_common.bin, bigvgan/); khi tải, mỗi thư mục IndexTTS có symlink `hf_cache -> ../indextts_aux`
    (ckpt_main: `../../indextts_aux`). Repo HF của dinhthuan có file rỗng tên `hf_cache`: không tải file này.
  - `indextts25_vi/config.yaml` là symlink tương đối `ckpt_main/config.yaml` (layout symlinks).
  - `demucs/`: 5 file `.th` từ dl.fbaipublicfiles.com (htdemucs + bag htdemucs_ft) và `htdemucs.yaml`,
    `htdemucs_ft.yaml`; bản safetensors của adefossez trên HF không dùng được với `--repo`.
  - `whisperx_align/`: `wav2vec2_fairseq_base_ls960_asr_ls960.pth` (en, torchaudio) nằm thẳng trong thư mục;
    zh ở `models--jonatasgrosman--wav2vec2-large-xlsr-53-chinese-zh-cn/` kèm `refs/main` = revision ghim.
  - `hf/hub/` (HF_HOME=/data/models/hf): pyannote speaker-diarization-3.1 dự phòng (optional) và tokenizer
    `xlm-roberta-large` cho COMET (later, dùng repo id cũ để thư mục cache khớp tên COMET gọi).
  - `torch/hub/` (TORCH_HOME=/data/models/torch): `checkpoints/utmos22_strong_step7459_v1.pt` và mã hub
    `tarepan_SpeechMOS_v1.2.0/`.
- Thêm model nhỏ cho profile dev/cpu_debug và test (không có trong code khung): faster-whisper-small,
  Qwen2.5-0.5B/1.5B-Instruct, Qwen2.5-0.5B-Instruct-GGUF (Q4_K_M), PhoWhisper-small, wavlm-base-plus-sv.
- priority later (không tải mặc định, tổng khoảng 32 GB): Qwen2.5-7B-Instruct (15 GB), Qwen2.5-7B GGUF Q4_K_M,
  PhoWhisper-large, wmt22-comet-da và tokenizer xlm-roberta-large. Optional: pyannote 3.1, F5-TTS gốc,
  Qwen2.5-3B-Instruct, Qwen2.5-7B-Instruct-AWQ.
- `--link` tạo symlink tới bản có sẵn (cache HF mặc định, cache của dự án IndexTTS cũ, thư mục khai ở `link`,
  `--link-from`), chỉ ghi trong models_dir, không ghi vào thư mục ngoài.

## Hệ quả

- Trên máy dev, các thư mục lớn là symlink chỉ đọc sang `~/.cache/huggingface/hub` và
  `/data_hdd/Vidub/do-an-long-tieng-indextts/checkpoints`; đã kiểm sha256 khớp sha256 LFS trên Hugging Face.
  Xoá hoặc dọn các thư mục đó thì link gãy; `fetch_models.py --check` sẽ báo, chạy chế độ tải để lấy bản riêng.
- Cache `~/.cache/huggingface/hub` của Qwen2.5-3B-Instruct, Qwen2.5-7B-Instruct-AWQ, dinhthuan, IndexTTS-2.5,
  w2v-bert-2.0 chỉ có config/tokenizer, không có trọng số: không link được; IndexTTS và w2v-bert lấy từ thư
  mục checkpoints của dự án IndexTTS cũ.
- Đổi model (revision mới) = sửa source/include rồi xoá `files` của mục, chạy fetch_models.py để ghi lại.
