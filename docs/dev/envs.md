# Venv, model và media test

Tài liệu cho người dựng máy (dev, demo GPU, Colab) và người viết adapter: dựng venv, tải hoặc liên kết model,
dung lượng, và những gì đã kiểm chứng trên máy dev (RTX 5070 Ti 16 GB, sm_120, driver 580, Ubuntu 24.04).
Quyết định lệch kế hoạch ghi ở docs/adr/0400–0409.

## 1. Dựng venv

```bash
source scripts/dev-env.sh                      # DUB_VENVS_DIR=.venvs, cache uv trong .cache, UV_LINK_MODE=hardlink
scripts/build_envs.sh                          # 8 env ML: demucs speech llm gguf f5tts indextts xtts bench
scripts/build_envs.sh indextts xtts            # chỉ vài env
scripts/build_envs.sh --check                  # chỉ kiểm import, in phiên bản và torch.cuda.is_available()
scripts/build_envs.sh --lock speech            # sinh lại envs/speech/requirements.txt từ requirements.in
```

Mỗi env: `uv venv --managed-python --python 3.11` → `uv pip install -r envs/<env>/requirements.txt` (index
PyTorch cu128, `--index-strategy unsafe-best-match`) → bước riêng → `uv pip install -e dubcore` → kiểm import
(một dòng JSON). Chạy lại không làm gì nếu không có gì đổi. `core` dựng khi gọi rõ `scripts/build_envs.sh core`
(cài thêm `-e server` nếu có server/pyproject.toml).

Bước riêng:

- gguf: dựng `llama-cpp-python==0.3.36` từ mã nguồn. Có nvcc hỗ trợ kiến trúc GPU (kiến trúc đọc từ
  `nvidia-smi`, nvcc tìm theo DUB_NVCC, CUDACXX, `/usr/local/cuda/bin/nvcc`, PATH) thì bản CUDA, không thì bản
  CPU. Biến: `DUB_GGUF_CUDA=auto|1|0`, `DUB_CUDA_ARCHS="120"` (máy dựng không có GPU), `DUB_NVCC`.
- indextts, xtts: cài gói vendored `third_party/index-tts`, `third_party/vixtts-TTS` (không editable, từ bản
  sao tạm; xtts không isolation để Cython dựng với numpy của venv). Sửa mã third_party rồi chạy lại lệnh dựng.
- `DUB_DUBCORE_REQUIRED=0` cho phép dựng khi `dubcore/pyproject.toml` chưa có (chỉ cảnh báo).

| Env | Gói chính | Ghi chú cho người viết adapter (đã chạy thử) |
|---|---|---|
| demucs | torch 2.8.0+cu128, demucs 4.1.0 | `demucs.separate.main(["--two-stems","vocals","-n","htdemucs_ft","--repo",<models>/demucs,"-d","cuda","--segment","7","-o",out,wav])` ghi `out/<model>/<tên file>/vocals.wav` và `no_vocals.wav` (44,1 kHz); gói có `demucs.api.Separator`. |
| speech | faster-whisper 1.2.1, ctranslate2 4.8.2, whisperx 3.8.6, pyannote.audio 4.0.7, torchcodec 0.7.0+cu128, transformers 4.57.6 | `import torch` trước `faster_whisper` để ctranslate2 dùng cuBLAS/cuDNN 12.8 của wheel nvidia. `whisperx.load_align_model(lang, device, model_name=None, model_dir=<models>/whisperx_align, model_cache_only=True)` chạy offline cho en và zh. `Pipeline.from_pretrained(<models>/speaker-diarization-community-1)` chạy offline; kết quả có `exclusive_speaker_diarization`. |
| llm | transformers 4.57.6, accelerate 1.15.0, bitsandbytes 0.50.2, sentencepiece 0.2.2 | `BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", ...)` chạy trên sm_120. `VitsModel.forward` KHÔNG có `speaking_rate`: đặt `model.speaking_rate`. MMS-TTS ra 16 kHz. Dùng `dtype=` thay `torch_dtype=`. |
| gguf | llama-cpp-python 0.3.36 (CUDA 13.2, sm_120), không có torch | `Llama(model_path, n_gpu_layers=-1|0, n_ctx)` + `create_chat_completion` chạy cả GPU và CPU. |
| f5tts | f5-tts 1.1.22, datasets 4.8.5, transformers 4.57.6 | `load_model(DiT, F5TTS_Base.arch, ckpt, mel_spec_type="vocos", vocab_file=<F5>/config.json)`, `load_vocoder("vocos", is_local=True, local_path=<models>/vocos-mel-24khz)`; `fix_duration = ref + 3,0` ra 2,987 s. |
| indextts | IndexTTS d9e41aa, transformers 4.52.1 | `indextts.infer_v2.IndexTTS2(cfg_path, model_dir=<models>/index-tts-2-vietnamese, use_fp16=True, use_qwen_emo=False)` chạy được checkpoint dinhthuan trên mã upstream. `indextts.infer_v2_5.IndexTTS2(..., model_dir=<models>/indextts25_vi/ckpt_main, use_bf16=False)` + `infer(..., lang="vi", text_normalization=False)`. Model phụ đọc từ `<model_dir>/hf_cache`, không gọi mạng khi đủ file; `infer_v2_5` đặt `HF_HUB_CACHE=./checkpoints/hf_cache` lúc import. `INDEXTTS_DISABLE_AUTO_DOWNLOAD` không được d9e41aa đọc (vô hại). |
| xtts | fork TTS 0.1.1, transformers 4.49.0, numpy 1.26.4, vinorm 2.0.7, Python 3.11 | `Xtts.load_checkpoint(cfg, checkpoint_dir=<models>/viXTTS)` nạp được với torch 2.8 (không cần TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD); `inference(..., "vi", speed=...)` ra 24 kHz. `vinorm.TTSnorm` thêm " .." cuối câu. |
| nemo | torch 2.8.0+cu128, nemo-toolkit 3.1.0+218d0b4 (git main), lightning 2.4.0, lhotse 2.0.0a6, transformers 5.20.0, Python 3.12 | `SortformerEncLabelModel.restore_from(<models>/nemotron-3-diarization/Nemotron-3-Diarization.nemo)` và `EncDecSpeakerLabelModel.restore_from(<models>/titanet-large/...nemo)` chạy offline; `model.diarize(audio=np.ndarray, sample_rate=16000, include_tensor_outputs=True)`. Chỉ nhánh main nạp được Nemotron-3 (ADR 1002, 1003). |
| moss | torch 2.8.0+cu128, transformers 5.20.1, accelerate 1.15.0, moss-transcribe-diarize e3bdd93f (git), Python 3.12 | `AutoModelForCausalLM.from_pretrained(<models>/moss-transcribe-diarize, trust_remote_code=True, dtype="auto", attn_implementation="sdpa")` + `AutoProcessor` chạy offline; `generate_transcription(model, processor, build_transcription_messages(<wav>), max_new_tokens=32768, do_sample=False, ...)` ra `[đầu][Sxx]lời[cuối]`. 21 phút audio: khoảng 72 s, đỉnh 4,2 GB (bf16) trên RTX 5070 Ti (ADR 1005). |
| bench | unbabel-comet 2.2.7, numpy 1.26.4, torchmetrics 0.10.3, pyannote.metrics 3.2.1, speechbrain 1.1.1, jiwer 4.0.0, sacrebleu 2.6.0, pyloudnorm 0.2.0, openai-whisper, opencc 1.1.9, pyarrow 22 | UTMOS: `torch.hub.load("tarepan/SpeechMOS:v1.2.0", "utmos22_strong", trust_repo=True)` với `TORCH_HOME=$DUB_DATA_DIR/models/torch` (offline). `opencc.OpenCC("t2s.json")`. `whisper.normalizers.EnglishTextNormalizer`. |

Biến môi trường cho tiến trình khâu (kế hoạch, mục Cô lập môi trường): `HF_HOME=$DUB_DATA_DIR/models/hf`,
`TORCH_HOME=$DUB_DATA_DIR/models/torch`, `HF_HUB_OFFLINE=1`. Mọi lần chạy thử dưới đây đặt `HF_HUB_OFFLINE=1`.

## 2. Model: tải, liên kết, kiểm

`models.lock.yaml` (gốc repo) liệt kê mọi model; `scripts/fetch_models.py` cần pyyaml + huggingface_hub (chạy bằng
python của venv bench hoặc `uv run scripts/fetch_models.py`). Thư mục đích: `$DUB_DATA_DIR/models` (Docker
`/data/models`).

```bash
source scripts/dev-env.sh
P=.venvs/bench/bin/python
$P scripts/fetch_models.py --link --all        # dùng lại model có sẵn trên máy (symlink, không tải)
$P scripts/fetch_models.py                     # tải các mục priority now còn thiếu, kiểm và ghi sha256 vào khoá
$P scripts/fetch_models.py --only Qwen2.5-7B-Instruct,qwen2.5-7b-instruct-gguf   # tải mục later
$P scripts/fetch_models.py --all               # máy demo GPU: tải đủ (pyannote community-1 cần HF token)
$P scripts/fetch_models.py --profile cpu_debug # chỉ model của một profile
$P scripts/fetch_models.py --check --all       # kiểm đủ file + kích thước + sha256 (--quick: bỏ sha256)
```

- priority: `now` (mặc định), `later` (lớn, tải khi cần), `optional` (dự phòng/thử nghiệm).
- `--link` tìm theo `link` của từng mục, cache HF mặc định `~/.cache/huggingface/hub` (đổi bằng
  DUB_LINK_HF_CACHE) và `--link-from <thư mục>`; chỉ tạo symlink trong models_dir, không ghi ra ngoài.
- Băm sha256 được nhớ trong `models_dir/.fetch_models_hashes.json` theo kích thước + mtime (`--rehash` để băm lại).
- Token HF lấy theo cách mặc định của huggingface_hub; script không in, không ghi token.

### Đường dẫn model (dùng trong configs/pipeline.yaml)

| Đường dẫn dưới `$DUB_DATA_DIR/models` | Mục khoá | Dùng cho | Trạng thái trên máy dev |
|---|---|---|---|
| `demucs` (htdemucs.yaml, htdemucs_ft.yaml, 5 file .th) | demucs | separate.demucs `repo` | đã tải, 0,4 GB |
| `faster-whisper-large-v3` | faster-whisper-large-v3 | asr gpu12/gpu24 | symlink cache HF, 3,1 GB |
| `faster-whisper-small` | faster-whisper-small | asr cpu_debug, test | đã tải, 0,5 GB |
| `whisperx_align` (file .pth en + cache HF zh) | whisperx-align-en, whisperx-align-zh | asr.align `model_dir` | en symlink, zh đã tải; 1,7 GB |
| `speaker-diarization-community-1` | speaker-diarization-community-1 | diarize.pyannote (preset `pyannote`) | symlink cache HF |
| `moss-transcribe-diarize` | moss-transcribe-diarize | diarize.moss (mặc định, ADR 1005) | symlink cache HF, 1,8 GB |
| `nemotron-3-diarization` | nemotron-3-diarization | diarize.nemotron3 (preset, ADR 1002) | symlink cache HF, 0,2 GB |
| `titanet-large` | titanet-large | diarize.nemotron3 nối nhãn giữa cửa sổ (ADR 1003) | đã tải, 0,1 GB |
| `hf/hub/models--pyannote--*` | pyannote-* (optional) | dự phòng speaker-diarization-3.1 qua HF_HOME | symlink |
| `Qwen2.5-7B-Instruct` | Qwen2.5-7B-Instruct (later) | translate.qwen25_hf | CHƯA tải (15,2 GB) |
| `qwen2.5-7b-instruct-gguf/qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf` | qwen2.5-7b-instruct-gguf (later) | translate.qwen25_gguf | CHƯA tải (4,7 GB) |
| `qwen2.5-0.5b-instruct-gguf/qwen2.5-0.5b-instruct-q4_k_m.gguf` | qwen2.5-0.5b-instruct-gguf | gguf dev/test | đã tải, 0,5 GB |
| `nllb-200-distilled-600M` | nllb-200-distilled-600M | translate.nllb200, cpu_debug | đã tải, 2,5 GB |
| `Qwen2.5-0.5B-Instruct`, `Qwen2.5-1.5B-Instruct` | cùng tên | qwen25_hf dev/test | đã tải, 1,0 + 3,1 GB |
| `index-tts-2-vietnamese` (+ `config.yaml`) | index-tts-2-vietnamese | tts.indextts2_vi | symlink checkpoints/dinhthuan |
| `IndexTTS-2.5` (+ `config.yaml`) | IndexTTS-2.5 | tts.indextts25_base | symlink checkpoints/IndexTTS-2.5 |
| `indextts25_vi/ckpt_main`, `indextts25_vi/config.yaml` | indextts25_vi-ckpt_main, indextts25_vi-config | tts.indextts25_vi | symlink checkpoints/r3_040000 (ADR 0407) |
| `indextts_aux` (w2v-bert-2.0/, semantic_codec_model.safetensors, campplus_cn_common.bin, bigvgan/) | indextts-aux-* | `hf_cache` của mọi thư mục IndexTTS khi tải mới | symlink từng file |
| `F5-TTS-Vietnamese-ViVoice/model_last.pt`, `.../config.json` | F5-TTS-Vietnamese-ViVoice | tts.f5tts_vi | symlink cache HF, 5,4 GB |
| `vocos-mel-24khz` | vocos-mel-24khz | tts.f5tts_vi vocoder | symlink cache HF |
| `viXTTS` (model.pth, config.json, vocab.json, speakers_xtts.pth) | viXTTS, viXTTS-speakers | tts.vixtts | đã tải, 1,9 GB |
| `mms-tts-vie` | mms-tts-vie | tts.mms_tts_vie, cpu_debug | đã tải, 0,15 GB |
| `PhoWhisper-small` | PhoWhisper-small | test ASR tiếng Việt | đã tải, 1,0 GB |
| `PhoWhisper-large` | PhoWhisper-large (later) | bench.tts.asr_judge | CHƯA tải (6,2 GB) |
| `wavlm-base-plus-sv` | wavlm-base-plus-sv | bench secs_wavlm | đã tải, 0,4 GB |
| `spkrec-ecapa-voxceleb` | spkrec-ecapa-voxceleb | bench secs_ecapa | symlink cache HF |
| `torch/hub/checkpoints/utmos22_strong_step7459_v1.pt`, `torch/hub/tarepan_SpeechMOS_v1.2.0` | utmos22-strong, speechmos-hub | bench utmos (TORCH_HOME) | đã tải, 0,4 GB |
| `wmt22-comet-da`, `hf/hub/models--xlm-roberta-large` | wmt22-comet-da, xlm-roberta-large-tokenizer (later) | bench comet | CHƯA tải (2,3 GB) |
| `F5-TTS` | F5-TTS (optional) | thử nghiệm | symlink cache HF |

Không link được: cache `~/.cache/huggingface/hub` của Qwen2.5-3B-Instruct và Qwen2.5-7B-Instruct-AWQ chỉ có
tokenizer/config, chưa có trọng số (mục optional báo thiếu file); cache dinhthuan, IndexTTS-2.5, w2v-bert-2.0
ở đó cũng rỗng nên lấy từ `/data_hdd/Vidub/do-an-long-tieng-indextts/checkpoints`.

## 3. Dung lượng

| Phần | Dung lượng thật |
|---|---|
| 8 venv + cache uv (`.venvs`, `.cache/uv`, hardlink) | 15 GB (đo riêng từng venv: demucs 6,5; speech 7,3; llm 6,7; gguf 0,5; f5tts 7,6; indextts 8,3; xtts 8,0; bench 7,3 GB) |
| Python do uv quản lý (`.cache/uv-python`) | 0,1 GB |
| `data/models` tải về (thư mục thật) | 13 GB |
| `data/models` qua symlink (cache HF, checkpoints nhóm) | 34 GB, không tốn thêm |
| Mục later khi tải | Qwen2.5-7B 15,2 + GGUF 4,7 + PhoWhisper-large 6,2 + COMET 2,3 GB |
| Media test (commit) | 3,1 MB; video mẫu `data/samples` 3,6 MB |

## 4. Media test và video mẫu

`dubcore/tests/fixtures/media/` (commit; dựng lại bằng `build_media.py`, ADR 0408; giấy phép ở `LICENSES.md`):

| File | Nội dung |
|---|---|
| `clip_30s_en.mp4` + `.json` | 30 s, FLEURS en_us test, nam (spk_0) và nữ (spk_1) nói xen kẽ, nhạc tổng hợp thấp hơn lời 15 LU, chú thích người nói trên hình |
| `clip_30s_zh.mp4` + `.json` | như trên, cmn_hans_cn |
| `clip_music_only.mp4` + `.json` | 30 s chỉ nhạc, `expected_error: NO_SPEECH_DETECTED` |
| `en_5s.wav`, `zh_5s.wav`, `vi_ref_6s.wav`, `ja_6s.wav`, `silence_pad.wav`, `music_only.wav` | 16 kHz mono; lời, mốc lời (`speech_start/end`) và nguồn ở `manifest.json` (`ja_6s.wav` thay `fr_5s.wav`) |
| `manifest.json` | sha256, thời lượng, ngôn ngữ, nguồn FLEURS, giấy phép của từng file |

File `.json` của clip: `utterances[] = {start, end, speaker, text, text_norm, language, gender, fleurs_id,
fleurs_file, fleurs_split}`, `speakers{spk_n: {gender, ecapa_mean_sim, ecapa_min_sim, fleurs_ids}}`, `music`
(LUFS đã đo), `source` (FLEURS revision). Mốc là lời thật (ngưỡng 40 dB như `speech_span`).

`$DUB_DATA_DIR/samples/` (không commit): `sample_zh_01` "Phim mẫu 01" (60 s, 3 người nói, demo_job_id
`job_7k2m9qxa`), `sample_en_01` "Phim mẫu 02" (60 s, 2 người nói, `job_2h7k4m9p`); mỗi thư mục có `source.mp4`,
`sample.json` (title, source_lang, duration, demo_job_id) và `ground_truth.json`.

```bash
source scripts/dev-env.sh
.venvs/bench/bin/python dubcore/tests/fixtures/media/build_media.py               # media test + video mẫu
.venvs/bench/bin/python dubcore/tests/fixtures/media/build_media.py --skip-samples
```

Cần cache FLEURS (google/fleurs revision 70bb2e84...) hoặc mạng để tải phần parquet, ffmpeg có drawtext/libx264,
và model `spkrec-ecapa-voxceleb`. Chạy khoảng 10 phút trên CPU (nhúng ECAPA).

## 5. Đã kiểm chứng trên máy dev (11/10/2026)

Mọi lần chạy đặt `HF_HUB_OFFLINE=1`, model đọc từ `data/models`; GPU chỉ dùng khi còn >= 6 GB trống.

- `scripts/build_envs.sh` (cả 8 env, chạy lại lần hai chỉ cài lại dubcore editable): mọi env import được; 7 env
  có torch báo `torch.cuda.is_available()` = True, danh sách kiến trúc có sm_120; ctranslate2 thấy 1 thiết bị
  CUDA; llama.cpp (gguf, không torch) hỗ trợ GPU offload. Nhánh `core` thử trong thư mục venv tạm.
- `fetch_models.py --link --all` và chế độ tải: 28 mục now đạt; sha256 file LFS khớp sha256 của Hugging Face
  (kể cả các thư mục checkpoint của nhóm).
- demucs: htdemucs CPU 30 s audio trong 48 s, htdemucs_ft GPU 17 s; vocals + no_vocals khôi phục bản gốc với
  SNR 36 dB (htdemucs) và 22 dB (htdemucs_ft).
- speech: CPU (small int8) và GPU (large-v3 int8_float16): nhận đúng ngôn ngữ en/zh (p >= 0,995), căn mốc
  whisperx en/zh; pyannote community-1 (GPU) ra đúng số người nói của cả 4 video, DER collar 0,5 so với ground
  truth: clip_30s_en 0,058, clip_30s_zh 0,113, sample_en_01 0,099, sample_zh_01 (3 người) 0,274.
- media: chạy build_media.py hai lần ra file giống hệt từng byte (sha256 khớp).
- llm: NLLB en→vi, zh→vi; MMS-TTS (speaking_rate 1,25 rút câu 2,90 → 2,50 s); Qwen2.5-0.5B trên CPU;
  Qwen2.5-1.5B NF4 bitsandbytes trên GPU (1,5 GB).
- gguf: Qwen2.5-0.5B GGUF Q4_K_M chạy CPU và GPU.
- TTS trên GPU với `vi_ref_6s.wav`, câu "xin chào các bạn, hôm nay trời đẹp quá.": IndexTTS2 dinhthuan (5,7 GB
  reserved), IndexTTS2.5 + ckpt_main (7,2 GB), F5-TTS, viXTTS; MMS trên CPU. PhoWhisper-small chép lại đúng hoàn
  toàn 4/5 hệ thống (viXTTS sai 2/9 từ); SECS WavLM 0,85–0,96 với 4 hệ thống clone (MMS không clone 0,78);
  UTMOS 2,3–3,5.
- bench: PhoWhisper-small, SECS WavLM và ECAPA, UTMOS qua torch.hub cục bộ, BLEU/chrF++, DER, SI-SDR, LUFS,
  EnglishTextNormalizer, OpenCC; COMET chỉ kiểm import.

Chưa kiểm chứng: Qwen2.5-7B-Instruct NF4 và bản GGUF tách đôi (chưa tải); COMET wmt22 (chưa tải); PhoWhisper-large;
pipeline pyannote 3.1 dự phòng; nhánh dựng llama.cpp bản CPU (máy dev có nvcc); dựng image Docker worker-gpu;
ctranslate2 khi KHÔNG import torch trước (khi đó dùng cuBLAS 12.6 của hệ thống).
