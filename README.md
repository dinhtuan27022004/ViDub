# ViDub — Lồng tiếng Việt cho phim tiếng Anh và tiếng Trung

Đồ án tốt nghiệp (nhóm 3 người). Nhập một video tiếng Anh hoặc tiếng Trung, hệ thống tách lời thoại, dịch sang
tiếng Việt theo ma trận xưng hô, đọc lại bằng giọng Việt giữ chất giọng diễn viên gốc, rồi ghép với nhạc nền thành
video hoàn chỉnh.

- Kế hoạch đầy đủ: [docs/Kế hoạch Lồng tiếng Việt.html](docs/Kế%20hoạch%20Lồng%20tiếng%20Việt.html), bản markdown
  tách mục ở [docs/spec/](docs/spec/)
- Prototype giao diện (18 màn hình): [docs/prototype/project/](docs/prototype/project/)
- Quy ước triển khai: [docs/dev/conventions.md](docs/dev/conventions.md), quyết định kỹ thuật: [docs/adr/](docs/adr/)

## Pipeline

```
video ─► 1 extract ─► 2 separate ─► 3 asr ─► 4 diarize ─► [Thông tin nhân vật + Ma trận xưng hô]
          ffmpeg       Demucs        Whisper   pyannote        người dùng duyệt (awaiting_speakers)
                                     WhisperX
      ─► 5 translate ─► [Duyệt phụ đề] ─► 6 tts ─► 7 mix ─► dubbed.mp4
          Qwen2.5-7B     (awaiting_review)  IndexTTS2   ffmpeg: atempo, ducking, -16 LUFS
          theo ma trận                      F5-TTS, viXTTS,
          xưng hô                           IndexTTS 2.5 fine-tune
```

Mỗi khâu là một **adapter** cùng giao diện, chọn trong `configs/pipeline.yaml`; đổi model chỉ cần đổi cấu hình.
Các khâu trao đổi qua `job.json` ([schemas/job.schema.json](schemas/job.schema.json)). Mỗi khâu chạy trong một tiến
trình con `python -m dubcore.run <khâu>` bằng venv riêng của adapter, nên giải phóng VRAM chắc chắn và huỷ được bằng
kill.

## Cấu trúc repo

| Thư mục | Nội dung |
|---|---|
| `dubcore/` | Thư viện pipeline: giao diện, registry, điều khiển thời lượng, 7 khâu, adapter, benchmark |
| `server/` | FastAPI + Celery + PostgreSQL + Redis: API, orchestrator, worker, tài khoản, credit |
| `web/` | React 18 + Vite + TypeScript + Mantine: khu người dùng, khu quản trị, trang khảo sát MOS |
| `configs/` | `pipeline.yaml` (adapter, preset, profile `dev` / `cpu_debug` / `gpu12` / `gpu24`) |
| `envs/` | requirements ghim phiên bản cho từng venv adapter (core, demucs, speech, llm, gguf, f5tts, indextts, xtts, bench) |
| `schemas/` | `job.schema.json` và job.json mẫu |
| `scripts/` | dựng venv, tải model, chạy trọn pipeline |
| `third_party/index-tts/` | mã IndexTTS commit d9e41aa (IndexTTS2 và 2.5) |
| `docs/` | kế hoạch, spec, prototype, ADR |

`configs/`, `schemas/`, `envs/` nằm ở gốc vì cả `dubcore` (chạy độc lập trong venv adapter, trên Colab, trong
benchmark) và `server` cùng dùng.

## Cài đặt (máy dev, chạy trực tiếp)

Yêu cầu: Linux, Python 3.11 (qua [uv](https://docs.astral.sh/uv/)), Node 20, ffmpeg, Docker (cho PostgreSQL và
Redis). GPU NVIDIA là tuỳ chọn (torch bản cu128).

```bash
source scripts/dev-env.sh            # cache, venv, dữ liệu trong repo; cổng; DATABASE_URL, REDIS_URL

# PostgreSQL 16 + Redis 7 (cổng 15432, 16379)
docker run -d --name vidub-postgres -p 127.0.0.1:15432:5432 \
  -e POSTGRES_USER=dub_owner -e POSTGRES_PASSWORD=dub_owner -e POSTGRES_DB=dub postgres:16-alpine
docker run -d --name vidub-redis -p 127.0.0.1:16379:6379 redis:7-alpine redis-server --appendonly yes
# tạo role ứng dụng: CREATE ROLE dub_app LOGIN PASSWORD 'dub_app'; CREATE DATABASE dub_test OWNER dub_owner;

scripts/build_envs.sh                # dựng mọi venv (hoặc: scripts/build_envs.sh core f5tts)
.venvs/bench/bin/python scripts/fetch_models.py --priority now     # tải model (--link nếu đã có cache HF)
(cd server && alembic upgrade head)  # tạo bảng
python -m app.users.create --email quantri@example.com --role admin --password-stdin
(cd web && npm install)
```

## Chạy trên máy dev (không Docker)

Cần 4 tiến trình: API, worker hàng `cpu` (extract, mix), worker hàng `gpu_interactive,gpu` (các khâu model, nghe thử,
tác vụ lẻ) và web. Tạo `.env` từ `.env.example` (ít nhất `SECRET_KEY`; `XAH_API_KEY` cho khâu dịch mặc định).

```bash
source scripts/dev-env.sh                                    # mỗi terminal
(cd server && uvicorn app.main:app --port 18000 --reload)    # API: http://127.0.0.1:18000/api/v1/health
(cd server && python -m app.worker --queues cpu)
(cd server && python -m app.worker --queues gpu_interactive,gpu)
(cd web && npm run dev)                                      # web: http://127.0.0.1:15173
```

Chạy nền bằng PM2 (tự khởi lại, log ở `.local/logs/pm2/`): `make pm2-start`, `make pm2-logs SERVICE=api`,
`make pm2-stop`. Cấu hình ở `ecosystem.config.cjs`, các tiến trình `vidub-api`, `vidub-worker-cpu`, `vidub-worker-gpu`,
`vidub-web` trong namespace `vidub`; API chạy không `--reload`, sửa code server thì `pm2 restart vidub`.

`DUB_PROFILE` (trong `.env`) chọn adapter: `dev` là mock, chạy vài giây trên CPU; `cpu_debug` là model nhỏ trên CPU;
`gpu12` / `gpu24` là model thật trên GPU. Tài khoản quản trị:
`(cd server && python -m app.users.create --email quantri@example.com --role admin --password-stdin)`.

### Chạy trọn pipeline bằng dòng lệnh (`scripts/run_full.py`)

Không cần API, worker hay web: script tạo job như `POST /api/v1/jobs`, chạy từng khâu bằng `python -m dubcore.run`
trong đúng venv của adapter, tự duyệt nhân vật, ma trận xưng hô gợi ý và bản dịch.

```bash
source scripts/dev-env.sh
python scripts/run_full.py data/samples/sample_en_01/source.mp4 --profile dev          # adapter mock, vài giây
python scripts/run_full.py phim.mp4 --profile cpu_debug --lang zh                       # model nhỏ trên CPU
python scripts/run_full.py phim.mp4 --profile gpu12 --tts f5tts_vi                      # model thật, GPU 12 GB
python scripts/run_full.py phim.mp4 --profile cpu_debug --tts indextts25_vi --translate xah
python scripts/run_full.py --job-dir data/jobs/job_xxxxxxxx --from tts --profile dev   # chạy lại từ một khâu
```

Preset dịch: `xah` (mặc định, LLM qua API), `openrouter`, `xai`, `qwen25_hf`, `nllb200`. Preset TTS:
`indextts2_vi`, `indextts25_vi`, `indextts25_base`, `f5tts_vi`, `vixtts`, `mms_tts_vie`. Kết quả ở
`data/jobs/<job_id>/output/r<n>/dubbed.mp4`; câu gốc, bản dịch và thời lượng trong `job.json`. Chạy riêng một khâu:
`python -m dubcore.run asr --job-dir data/jobs/<job_id> --profile dev`; kiểm adapter và venv:
`python -m dubcore.run selfcheck --profile gpu12`.

### Video demo (`data/demo/`)

| File | Cách tạo |
|---|---|
| `data/demo/sample_en_01_vi_indextts25_vi.mp4` | `data/samples/sample_en_01` (60 giây, tiếng Anh), `run_full.py --profile cpu_debug --translate xah --tts indextts25_vi` (IndexTTS 2.5 fine-tune tiếng Việt của nhóm). Nhận lại lời bằng ASR: CER trung bình 4,6 % |

`data/` không nằm trong git; video mẫu nguồn và giấy phép ở `data/samples/` (`LICENSES.md`).

## Chạy bằng Docker

Sáu dịch vụ: nginx (web tĩnh + proxy, cổng `DUB_HTTP_PORT`, mặc định 18080), api, worker-cpu, worker-gpu, postgres,
redis. Chi tiết từng file compose, máy demo GPU, laptop, Colab, sao lưu: [docs/dev/docker.md](docs/dev/docker.md).

```bash
source scripts/dev-env.sh
# Máy dev này: worker dùng venv adapter .venvs/ và model data/models của máy chủ, không dựng image worker-gpu
docker compose -f docker-compose.yml -f docker-compose.local.yml build api nginx
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d     # hoặc: make build && make up
curl -s http://127.0.0.1:18080/api/v1/health      # gpu_worker và cpu_worker phải là "ok"
scripts/docker_smoke.sh                           # chạy trọn một job (profile dev) qua nginx bằng curl
docker compose -f docker-compose.yml -f docker-compose.local.yml run --rm pipeline \
  /data/samples/sample_en_01/source.mp4 --profile dev                      # run_full.py trong container

# Máy demo có GPU: image worker-gpu (CUDA 12.8, mọi venv), nginx cổng 80, DUB_PROFILE=gpu12
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build
```

Web: http://localhost:18080. Postgres và Redis của Docker là riêng (`./.local/docker-pg`, `./.local/docker-redis`),
không đụng cơ sở dữ liệu `dub` trên cổng 15432 của chế độ chạy trực tiếp.

## Kiểm thử

```bash
source scripts/dev-env.sh
(cd dubcore && pytest -q)            # lõi, 7 khâu, adapter, contract test, e2e profile dev; test @model cần venv + model
(cd server && pytest -q)             # DB dub_test (đổi bằng DUB_TEST_DB_NAME), Redis DB 15
(cd web && npm run typecheck && npm run lint && npm test && npm run build)
(cd web && npx playwright test)      # e2e giả lập API (bỏ qua e2e/live)
# e2e trên stack thật: LIVE_BASE_URL=http://127.0.0.1:15173 npx playwright test -c e2e/live/playwright.live.config.ts
# test @model tự giữ .cache/heavy.lock khi nạp model: không bọc cả phiên pytest trong flock heavy.lock (tự khoá chết)
# contract test cho adapter thật trong venv của nó:
.venvs/llm/bin/python -m pytest dubcore/tests/contract --adapter translate.nllb200
```

## Tiến độ

Số test ở lần chạy gần nhất (12/10/2026) ghi ở cột Kiểm thử.

| Phần | Trạng thái | Kiểm thử |
|---|---|---|
| Lõi dubcore: registry, job.json, điều khiển thời lượng, 7 khâu, adapter mock, CLI `dubcore.run` | Xong | `pytest -m "not model"`: 1201 passed, 23 skipped |
| Adapter model thật: ffmpeg extract/mix, Demucs, faster-whisper + WhisperX, pyannote, single_speaker, dịch qua API (`llm_api`), Qwen2.5 (HF, GGUF), NLLB-200, IndexTTS2-vi, IndexTTS 2.5 (gốc và fine-tune), F5-TTS-vi, viXTTS, MMS-TTS | Xong | `pytest -m model` (venv core, model chạy trong venv adapter): 104 passed, 11 skipped; contract test adapter thật theo venv (`--adapter ...`) |
| Server: 87 endpoint theo Hợp đồng API, orchestrator, worker Celery, SSE, credit giữ/trừ/hoàn, thanh toán thử, quản trị, MOS | Xong | 792 passed |
| Web: 18 màn hình theo prototype (người dùng, quản trị, khảo sát MOS) | Xong | typecheck, lint, build sạch; vitest 257 passed; Playwright 136 passed |
| Docker Compose (nginx, api, worker-cpu, worker-gpu, postgres, redis), Makefile, CI, notebook Colab | Xong; máy dev chạy worker bằng venv của máy chủ (`docker-compose.local.yml`), image worker-gpu CUDA (khoảng 35 GB) chưa dựng thử | `scripts/docker_smoke.sh` qua job profile dev |
| Chạy thật đầu-cuối: `run_full.py` profile cpu_debug, dịch xah, TTS IndexTTS 2.5 fine-tune | Xong (`data/demo/`) | CER 4,6 % |
| Fine-tune IndexTTS 2.5 tiếng Việt | Checkpoint của nhóm ở `/data_hdd/Vidub/do-an-long-tieng-indextts/` (ngoài repo); mã huấn luyện chưa đưa vào repo | |
| Benchmark `python -m dubcore.bench` | Chưa làm (mới có gói rỗng) | |
