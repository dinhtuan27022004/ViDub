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

## Chạy

```bash
source scripts/dev-env.sh
(cd server && uvicorn app.main:app --port 18000 --reload)   # API: http://127.0.0.1:18000/api/v1/health
(cd web && npm run dev)                                      # web: http://127.0.0.1:15173
```

Chạy trọn pipeline cho một video từ dòng lệnh, không cần web (tự duyệt nhân vật, ma trận xưng hô và phụ đề):

```bash
python scripts/run_full.py data/samples/sample_en_01/source.mp4 --profile dev   # adapter mock, CPU, vài giây
python scripts/run_full.py phim.mp4 --profile cpu_debug --lang zh               # model nhỏ trên CPU
python scripts/run_full.py phim.mp4 --profile gpu12 --tts f5tts_vi              # model thật trên GPU 12 GB
python scripts/run_full.py --job-dir data/jobs/job_xxxxxxxx --from tts          # chạy lại từ một khâu
```

Kết quả ở `data/jobs/<job_id>/output/r<n>/dubbed.mp4`; câu gốc, bản dịch và thời lượng trong `job.json`.

Chạy riêng một khâu: `python -m dubcore.run asr --job-dir data/jobs/<job_id> --profile dev`.
Kiểm tra adapter và venv: `python -m dubcore.run selfcheck --profile gpu12`.

## Kiểm thử

```bash
source scripts/dev-env.sh
(cd dubcore && pytest -q)                                        # lõi, các khâu, contract test, e2e profile dev
(cd server && pytest -q)                                         # dùng DB dub_test
(cd web && npm run typecheck && npm run lint && npm run build && npm run test:e2e)
```

## Tiến độ

| Phần | Trạng thái |
|---|---|
| Lõi dubcore, 7 khâu, adapter mock, e2e profile dev | Xong |
| Nền server (23 bảng, migration, auth, lỗi, health) | Xong |
| Nền web (theme theo prototype, routing, shell) | Xong |
| Venv ML và model (IndexTTS2-vi, IndexTTS 2.5, F5-TTS-vi, Whisper, Demucs, NLLB, Qwen nhỏ) | Xong |
| Adapter model thật trong dubcore | Đang làm |
| Endpoint API (jobs, nhân vật, ma trận xưng hô, phụ đề, credit, quản trị, MOS), worker Celery, SSE | Đang làm |
| 18 màn hình web theo prototype | Đang làm |
| Benchmark, Docker Compose, Nginx, training IndexTTS 2.5 | Chưa làm |
