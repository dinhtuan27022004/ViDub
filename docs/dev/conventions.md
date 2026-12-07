# Quy ước triển khai (bắt buộc cho mọi người và mọi agent)

Nguồn sự thật là kế hoạch `docs/Kế hoạch Lồng tiếng Việt.html`, đã chuyển sang markdown và tách theo mục ở
`docs/spec/*.md` (`docs/spec/_full.md` là bản đầy đủ). Prototype giao diện (18 màn hình) ở
`docs/prototype/project/*.dc.html` (mở `canvas.json` để biết tên màn). Khi kế hoạch tự mâu thuẫn, theo thứ tự ưu
tiên: tài liệu này > code khung (`docs/spec/03-kiến-trúc-adapter--05-code-khung.md`) > Hợp đồng API
(`06-hợp-đồng-api--*`) > Thiết kế hệ thống (`07-*`) > phần còn lại. Ghi mọi quyết định lệch kế hoạch vào
`docs/adr/` (mỗi quyết định một file `NNNN-ten.md`).

## 1. Bố cục repo (gốc repo = thư mục này, tương ứng `dubbing-vi/` trong kế hoạch)

```
dubcore/              pyproject.toml (tên gói "dubcore"), mã ở dubcore/dubcore/, test ở dubcore/tests/
server/               pyproject.toml (tên gói "dub-server"), mã ở server/app/ (import là `app`), alembic ở server/alembic/
web/                  React 18 + Vite + TS + Mantine + TanStack Query
configs/              pipeline.yaml (+ includes), billing.yaml
envs/<env>/           requirements.txt ghim phiên bản cho từng venv adapter
schemas/              job.schema.json, fixtures/
scripts/  notebooks/  training/  docs/
models.lock.yaml      ở gốc repo
data/                 DUB_DATA_DIR khi chạy trực tiếp trên máy dev (gitignore); trong Docker là /data
.venvs/<env>/         DUB_VENVS_DIR khi chạy trực tiếp (gitignore); trong Docker là /opt/venvs/<env>
.cache/               cache uv, pip, HF, torch, playwright (gitignore)
```

## 2. Tên module dubcore (chốt, giải quyết chỗ kế hoạch ghi khác nhau)

| Vai trò | Module chuẩn | Bí danh để code khung chạy nguyên văn |
|---|---|---|
| Giao diện chung | `dubcore.core.interfaces` | `dubcore.types` (re-export toàn bộ) |
| Registry | `dubcore.core.registry` | `dubcore.registry` |
| Thời lượng | `dubcore.tts.duration` | `dubcore.duration` |
| speech_span, tiện ích audio | `dubcore.core.audio_utils` | re-export ở `dubcore.audio` (`from dubcore.audio import speech_span`) |
| job.json nguyên tử | `dubcore.core.jobfile` | |
| Kênh tiến độ | `dubcore.core.progress` | |
| Ánh xạ lỗi | `dubcore.core.errors` (re-export stage_error, AdapterError...) | |
| Nạp cấu hình | `dubcore.core.config` (load_config + mở rộng `${VAR}` / `${VAR:-mặc định}`) | |
| CLI | `dubcore.core.run`; `python -m dubcore.run` qua `dubcore/run.py` | |
| Hàm run của khâu | `dubcore.audio.extract.run`, `dubcore.audio.separate.run`, `dubcore.audio.asr.run`, `dubcore.audio.diarize.run`, `dubcore.translate.run`, `dubcore.tts.run`, `dubcore.mix.run` | |
| Hàm chung theo "Giao diện nội bộ" | `dubcore.audio` (run_asr, run_diarization, extract_ref_samples), `dubcore.translate` (Translator, AddressCtx, suggest_address, check_address, translate_segments, translate_one, shorten_one), `dubcore.tts` (line_ref, DurationController), `dubcore.mix` (mix_and_render, render_subtitles) | |
| Adapter | đúng `MANIFEST` của code khung: `dubcore.adapters.extract.ffmpeg_extract`, `.separate.demucs`, `.asr.faster_whisper`, `.asr.whisperx_align`, `.diarize.pyannote`, `.diarize.single_speaker`, `.translate.qwen25_hf`, `.translate.qwen25_gguf`, `.translate.nllb200`, `.tts.indextts` (indextts2_vi, indextts25_base, indextts25_vi), `.tts.f5tts_vi`, `.tts.vixtts`, `.tts.mms_tts_vie`, `.diarize.nemotron3` (thêm ở docs/adr/1002), `.diarize.moss` (thêm ở docs/adr/1005), `.mix.ffmpeg_mix`, giám khảo nghe lại giọng Việt `dubcore.adapters.judge.phowhisper` (docs/adr/1014), mock ở `dubcore.adapters.mock.*` | |
| Benchmark | `python -m dubcore.bench run|score|report` | |

Module adapter KHÔNG import thư viện nặng (torch, transformers, f5_tts, indextts, TTS, demucs, pyannote,
faster_whisper, whisperx, llama_cpp) ở mức module: chỉ import trong `load()`/hàm xử lý, để venv core
(API, runner) đọc được capabilities.

## 3. Venv adapter (tên env theo `envs:` trong configs/pipeline.yaml)

`core` (API, orchestrator, runner, worker Celery, extract, mix, single_speaker, mock), `demucs`, `speech`
(faster-whisper + whisperx + pyannote), `llm` (transformers + bitsandbytes; nllb200; mms_tts_vie), `gguf`
(llama-cpp-python), `f5tts` (f5-tts==1.1.22), `indextts` (IndexTTS commit d9e41aa, dùng cho 2.0 và 2.5),
`xtts` (fork thinhlpg/TTS 0.1.1), `nemo` (NeMo nhánh main ghim commit, Python 3.12; diarize.nemotron3,
docs/adr/1002), `moss` (MOSS-Transcribe-Diarize ghim commit, Python 3.12; diarize.moss mặc định, docs/adr/1005), `bench`. Requirements ở `envs/<env>/requirements.txt`; venv dựng bằng
`scripts/build_envs.sh <env>` (uv) tại `$DUB_VENVS_DIR/<env>`; `dubcore` cài editable vào mọi venv.
Trong `configs/pipeline.yaml`: `python: ${DUB_VENVS_DIR:-/opt/venvs}/<env>/bin/python`, đường dẫn model
`${DUB_DATA_DIR:-/data}/models/...`. GPU máy dev là RTX 5070 Ti (Blackwell sm_120): torch phải là bản cu128
(torch 2.8.0+cu128), Python 3.11 cho mọi venv trừ khi thư viện bắt buộc khác (xtts có thể cần 3.10).

## 4. Profile (`--profile`, biến DUB_PROFILE)

`gpu12` (mặc định trên máy GPU), `gpu24`, `cpu_debug` (model thật nhỏ chạy CPU: htdemucs cpu,
faster-whisper-small int8, single_speaker, nllb200, mms_tts_vie), `dev` (adapter mock cho separate, asr, align,
diarize, translate, tts; extract và mix vẫn là ffmpeg thật; dùng cho CI, test và laptop). Profile nằm trong
`profiles:` của `configs/pipeline.yaml`.

## 5. Máy dev này (chạy trực tiếp, không Docker)

- LUÔN `source scripts/dev-env.sh` trước khi chạy lệnh: nạp `.env` rồi đặt DUB_DATA_DIR, DUB_VENVS_DIR, cache
  uv/pip/HF/torch/playwright, bản Python của uv, TMPDIR, cổng và DATABASE_URL/REDIS_URL. Không có `.env` thì mọi
  thứ nằm trong `./data`, `./.venvs`, `./.cache` của repo.
- Ổ dữ liệu là `/data2t` (HDD 1,8 TB, ext4). `.env` của máy này trỏ mọi thứ lớn vào `/data2t/ViDub/`: `data/` (job,
  voice, model), `venvs/`, `cache/{uv,uv-python,pip,hf,torch,playwright,tmp}`, `checkpoints/`, `config/`
  (DUB_CONFIG). Dữ liệu mới luôn ghi vào đây.
- Ổ hệ thống `/` là NVMe 465 GB dùng chung với dự án khác (khoảng 60 GB trống): không ghi gì lớn lên `/` (không
  pip/uv/npm/HF cache mặc định, không `docker build` image lớn). `./.cache/uv-python` trong repo là symlink sang
  `/data2t/ViDub/cache/uv-python` vì các venv ghi đường dẫn cũ trong `pyvenv.cfg`: đừng xoá. Đường dẫn `/data_hdd`
  trong ADR, models.lock.yaml và docker-compose.local.yml là của máy phát triển trước, máy này không có.
- Cổng: Postgres 15432 (container `vidub-postgres`, DB `dub` và `dub_test`, owner `dub_owner`/`dub_owner`,
  role ứng dụng `dub_app`/`dub_app`), Redis 16379 (container `vidub-redis`), API 18000, Vite 15173. Cổng 80, 5432,
  6379, 8000, 5173, 5300 đã có dịch vụ khác dùng: không đụng tới.
- GPU đang được dịch vụ khác dùng (khoảng 12,7/16 GB). Chạy test trên CPU. Chỉ dùng GPU cho smoke test ngắn khi
  `nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits` ≥ 6000, và không bao giờ kill tiến trình khác.
- RAM chỉ có 31 GB (swap 4 GB), lúc rảnh đã dùng khoảng 10 GB. Lệnh nạp model chạy trên CPU (ASR, diarize, tách
  giọng, TTS, bench, eval) phải chạy qua `scripts/mem-cap.sh [--max 10G] -- lệnh`, và chạy từng lệnh một, không
  song song. Script đặt lệnh vào cgroup có trần RAM, nên vượt trần thì chỉ lệnh đó chết, VSCode không bị kill. Hai
  worker PM2 đã tự chạy qua script này: trần `DUB_MEM_MAX_WORKER_GPU` 12G, `DUB_MEM_MAX_WORKER_CPU` 6G.
- Model đã có sẵn trên máy: không tải lại, tạo symlink dưới `data/models/` (xem `scripts/fetch_models.py --link`):
  `~/.cache/huggingface/hub/models--{dinhthuan--index-tts-2-vietnamese, IndexTeam--IndexTTS-2.5,
  hynt--F5-TTS-Vietnamese-ViVoice, SWivid--F5-TTS, charactr--vocos-mel-24khz, Systran--faster-whisper-large-v3,
  pyannote--speaker-diarization-community-1, Qwen--Qwen2.5-3B-Instruct, Qwen--Qwen2.5-7B-Instruct-AWQ,
  speechbrain--spkrec-ecapa-voxceleb, adefossez--HTDemucs, facebook--w2v-bert-2.0}` và dataset
  `datasets--{google--fleurs, capleaf--viVoice, thivux--phoaudiobook}`; checkpoint fine-tune IndexTTS 2.5 tiếng
  Việt của nhóm ở `/data_hdd/Vidub/do-an-long-tieng-indextts/checkpoints/` (r1…r3, `IndexTTS-2.5-vi`), mã IndexTTS
  commit d9e41aa ở `/data_hdd/Vidub/do-an-long-tieng-indextts/third_party/index-tts`. Các thư mục ngoài repo này
  CHỈ ĐỌC.
- Token Hugging Face của người dùng nằm ở chỗ mặc định của huggingface_hub; không chép token vào code, log hay file.
- Không `git commit`/`git push` trừ khi người dùng yêu cầu.

## 6. Ngôn ngữ và phong cách

- Định danh tiếng Anh; comment, docstring, thông điệp lỗi cho người dùng và chữ trên giao diện bằng tiếng Việt có dấu,
  theo giọng văn của kế hoạch. Chữ trên giao diện lấy nguyên văn từ prototype.
- Python: `from __future__ import annotations`, type hint đầy đủ, ruff (line-length 110). TypeScript strict.
- Ghi file: file tạm `.part` rồi `os.replace`. Đường dẫn file luôn suy từ ID, không nhận từ client.
- Không thêm tính năng ngoài kế hoạch; phần "Ngoài phạm vi phiên bản 1" (docs/spec/07-…-13-…) không làm.

## 7. Kiểm thử

- dubcore: `cd dubcore && pytest` (profile dev, CPU). Test cần model thật đánh dấu `@pytest.mark.model` và bỏ qua khi
  thiếu venv hoặc model.
- server: `cd server && pytest` dùng DB `dub_test` (tạo schema bằng alembic), Redis DB 15 cho test.
- web: `npm run typecheck && npm run lint && npm run build`; Playwright ở `web/e2e/`.
