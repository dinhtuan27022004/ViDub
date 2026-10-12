# Docker: dựng và chạy ViDub

Thiết kế hệ thống (Thành phần, Triển khai) chốt 6 dịch vụ: nginx, api, worker-cpu, worker-gpu, postgres, redis.
Repo có bốn file compose ghép với nhau theo máy; `make` chọn bộ file qua biến `STACK`.

| File | Vai trò |
|---|---|
| `docker-compose.yml` | Gốc, chạy được trên mọi máy: postgres, redis, api (uvicorn 2 worker, `alembic upgrade head` lúc khởi động), worker-cpu (`python -m app.worker --queues cpu`, concurrency 2), worker-gpu (`--queues gpu_interactive,gpu`, concurrency 1, prefetch 1, acks_late) bằng image nhẹ `vidub-api:local`, nginx (web tĩnh và proxy, cổng `DUB_HTTP_PORT`, mặc định 18080), `pipeline` (profile `tools`: `run_full.py` bằng dòng lệnh). |
| `docker-compose.gpu.yml` | Máy demo có GPU: worker-gpu dùng image `vidub-worker-gpu:local` (CUDA 12.8, mọi venv uv ở `/opt/venvs/<env>`), được cấp GPU (`deploy.resources.reservations.devices`), `DUB_PROFILE=gpu12`, nginx cổng 80. |
| `docker-compose.dev.yml` | Laptop không GPU: `DUB_PROFILE=dev`, api `uvicorn --reload`, mã nguồn mount vào container, api công bố ở `127.0.0.1:${DUB_API_PORT:-18000}` (cổng Vite proxy tới, ADR 0960); nginx chỉ chạy khi thêm `--profile web` (web chạy `npm run dev`). |
| `docker-compose.local.yml` | Máy dev này: worker và `pipeline` chạy venv adapter đã dựng ở `.venvs/` và model trong `data/models` (symlink tới cache HF và checkpoint trên `/data_hdd`), cấp GPU dùng chung; không dựng image worker-gpu. |

| `STACK` | Bộ file | Dùng ở |
|---|---|---|
| `local` (mặc định khi có `.venvs/core`) | `docker-compose.yml` + `docker-compose.local.yml` | máy dev này |
| `gpu` | `docker-compose.yml` + `docker-compose.gpu.yml` | máy demo GPU |
| `dev` | `docker-compose.yml` + `docker-compose.dev.yml` | laptop không GPU |
| `base` | `docker-compose.yml` | máy chỉ cần chạy luồng mock |

`make compose-check` chạy `docker compose config -q` cho mọi tổ hợp (cả `gpu` + `local`, `dev` + `local`); CI
chạy cùng bước này.

## Biến môi trường

`.env` ở gốc repo (không commit, mẫu ở `.env.example`). Compose tự đọc file này. Bắt buộc: `SECRET_KEY`. Nên đặt:
`API_KEY` (X-API-Key cho `/internal/*`, Colab), `POSTGRES_PASSWORD`, `DUB_APP_PASSWORD` (đặt trước lần chạy đầu vì
script khởi tạo của postgres chỉ chạy một lần), `XAH_API_KEY` (khâu dịch mặc định `llm_api`), `HF_TOKEN` (tải
pyannote), `DUB_PROFILE`, `GPU_MODE` (`local` hoặc `batch`), `PAYMENT_PROVIDER` (mặc định `simulated`).

Thư mục trên máy chủ: `DUB_DATA_HOST` (mặc định `./data`, mount thành `/data`), `DUB_PG_DIR`
(`./.local/docker-pg`), `DUB_REDIS_DIR` (`./.local/docker-redis`).

## Máy dev này (RTX 5070 Ti dùng chung, ổ `/` gần đầy)

Quy tắc của máy (docs/dev/conventions.md mục 5): không ghi gì lớn ra ngoài `/data_hdd`, không dựng image
worker-gpu (khoảng 35 GB), GPU đang có dịch vụ khác dùng. Cách làm:

- image `vidub-api:local` (khoảng 1,1 GB, không có torch) dùng cho api, worker-cpu, worker-gpu và `pipeline`;
- worker và `pipeline` gọi Python của `.venvs/core` trên máy chủ; mỗi khâu chạy bằng `.venvs/<env>/bin/python`
  theo `envs:` của `configs/pipeline.yaml`. Repo được mount vào container ở đúng đường dẫn của máy chủ
  (`$DUB_ROOT:$DUB_ROOT`) vì venv do `uv` dựng trỏ tới Python ở `.cache/uv-python` và cài `dubcore`, `server` dạng
  editable theo đường dẫn tuyệt đối;
- `data/` mount thành `/data`; model trong `data/models` là symlink tới `~/.cache/huggingface` và
  `/data_hdd/Vidub` (cả hai mount chỉ đọc, cùng đường dẫn);
- container chạy bằng uid:gid của người dùng (`DUB_UID`, `DUB_GID`, mặc định 1000) để file trong `data/`, `.cache/`
  không thuộc root;
- image Debian của container có glibc mới hơn Ubuntu 24.04 của máy chủ, nên venv dựng trên máy chủ (kể cả
  llama-cpp-python tự dựng) chạy được trong container.

```bash
source scripts/dev-env.sh            # DUB_ROOT, cổng, .env
make envs ENVS="speech llm"          # venv adapter (uv, trên /data_hdd); bỏ qua nếu đã có
make models                          # STACK=local: fetch_models.py --link, không tải lại
make build                           # chỉ api và nginx (image nhẹ); KHÔNG dựng worker-gpu
make up                              # web: http://localhost:18080
scripts/docker_smoke.sh              # health đủ worker + một job profile dev qua nginx bằng curl (ADR 0990)
make seed-docker SEED_ARGS="--reset-db --yes"
make logs SERVICE=worker-gpu
make down
```

Chạy khâu GPU trên máy này (worker-gpu hoặc `pipeline` với profile `gpu12`) chỉ khi GPU còn trống đủ, và bọc
bằng khoá chung để không tranh GPU với các tiến trình khác của nhóm:

```bash
free=$(nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits)
(( free >= 9000 )) && flock .cache/gpu.lock \
  docker compose -f docker-compose.yml -f docker-compose.local.yml run --rm pipeline \
  data/samples/sample_en_01/source.mp4 --profile gpu12
```

`make dub VIDEO=... PROFILE=gpu12` làm đúng các bước kiểm tra đó nhưng chạy thẳng trên máy chủ (không Docker).
Khi GPU bận, dùng `DUB_PROFILE=dev` (adapter mock) trong `.env` cho stack, hoặc `PROFILE=cpu_debug` cho `make dub`.

Cổng 80, 5432, 6379, 8000, 5173 trên máy này đã có dịch vụ khác: stack Docker chỉ công bố nginx ở 18080; postgres
và redis của stack không công bố cổng (khác với `vidub-postgres` cổng 15432, `vidub-redis` cổng 16379 dùng khi chạy
trực tiếp). Muốn chạy không Docker: `make dev-host`.

`make dev` trên máy này công bố api ở cổng `DUB_API_PORT` (18000, theo `scripts/dev-env.sh`): dừng api chạy trực
tiếp trước, hoặc đặt `DUB_API_PORT=18001` cho cả `make dev` lẫn `npm run dev`.

## Máy demo có GPU

Yêu cầu: Ubuntu 22.04, driver NVIDIA ≥ 535, Docker và NVIDIA Container Toolkit, GPU 12 đến 24 GB, ổ dữ liệu
500 GB (trống ≥ 200 GB khi dựng; riêng lớp dựng worker-gpu cần khoảng 60 GB, `make build STACK=gpu` từ chối khi ổ
Docker còn dưới 80 GB).

```bash
git clone <repo> vidub && cd vidub
cp .env.example .env                       # SECRET_KEY, API_KEY, POSTGRES_PASSWORD, DUB_APP_PASSWORD, HF_TOKEN,
                                           # XAH_API_KEY, DUB_PROFILE=gpu12 (gpu24 cho GPU 24 GB), GPU_MODE=local
make build STACK=gpu                       # api, nginx, worker-gpu (CUDA 12.8, venv uv từ envs/<env>)
# Model vào ./data/models (kiểm sha256 theo models.lock.yaml; HF_TOKEN phải đã chấp nhận điều khoản pyannote):
docker compose -f docker-compose.yml -f docker-compose.gpu.yml run --rm --no-deps -e HF_HUB_OFFLINE=0 \
  --entrypoint /opt/venvs/speech/bin/python worker-gpu /app/scripts/fetch_models.py --all
make up STACK=gpu                          # nginx cổng 80; api tự chạy alembic upgrade head
curl -fsS http://localhost/api/v1/system/capabilities | python3 -m json.tool   # mọi adapter TTS available: true
docker compose -f docker-compose.yml -f docker-compose.gpu.yml run --rm pipeline \
  /data/samples/sample_en_01/source.mp4 --profile gpu12                        # clip ngắn qua mọi khâu
docker compose -f docker-compose.yml -f docker-compose.gpu.yml exec api \
  python -m app.users.create --email quantri@example.com --role admin          # web không tạo được admin
```

Ngày bảo vệ: dựng trước ít nhất một ngày bằng `scripts/restore.sh <ngày> --target compose` (bản sao lưu từ máy dev)
hoặc `make seed-docker STACK=gpu SEED_ARGS="--profile gpu12"` (job mẫu, Minh Anh 12 credit, quantri@example.com,
dữ liệu khu quản trị, rồi `reconcile --check`). `make demo STACK=gpu` gộp up, seed và kiểm `/api/v1/health`.

Image worker-gpu (`docker/worker-gpu.Dockerfile`):

- bước dựng `nvidia/cuda:12.8.1-cudnn-devel-ubuntu24.04` có nvcc để dựng llama-cpp-python bản CUDA (kiến trúc 75,
  80, 86, 89, 120) và phần mở rộng Cython của viXTTS; bước chạy dùng bản `-cudnn-runtime-`;
- venv dựng bằng chính `scripts/build_envs.sh` từ `envs/<env>/requirements.txt`, nên giống hệt venv máy dev;
  thêm env bench: `--build-arg DUB_ENVS="core demucs speech llm gguf f5tts indextts xtts bench"`;
- tiến trình Celery chạy bằng venv core (không torch); image kiểm điều này lúc dựng;
- model không nằm trong image, `HF_HUB_OFFLINE=1`; file bỏ qua riêng ở `docker/worker-gpu.Dockerfile.dockerignore`
  (giữ `third_party/`).

## Laptop không GPU

```bash
cp .env.example .env && echo "SECRET_KEY=$(openssl rand -hex 32)" >> .env
make dev                                   # = docker compose -f docker-compose.yml -f docker-compose.dev.yml up
cd web && npm run dev                      # Vite proxy /api tới cổng api công bố (DUB_API_PORT, mặc định 18000)
```

Sửa `server/app` hoặc `dubcore` thì api tự nạp lại; worker Celery cần
`docker compose -f docker-compose.yml -f docker-compose.dev.yml restart worker-cpu worker-gpu`.

## Không có GPU tại chỗ: chạy theo lô trên Colab hoặc Kaggle

Đặt `GPU_MODE=batch` trong `.env` rồi `make up`: khâu GPU không vào Celery, video ở trạng thái đang chạy chờ chạy
theo lô. Mở `notebooks/colab_batch_runner.ipynb` trên Colab (runtime T4), đặt `JOB_ID`, `SERVER_URL` và các khoá trong
mục Secrets (`VIDUB_API_KEY` = `API_KEY` của máy chủ, `HF_TOKEN`, `XAH_API_KEY`), chạy hết các ô. Notebook tải
`GET /internal/jobs/{job_id}/bundle`, chạy các khâu GPU liên tiếp với `--profile gpu12`, dừng ở điểm cần người dùng
(sau diarize, sau translate) và gửi `POST /internal/jobs/{job_id}/results`. Máy chủ phải tới được từ Colab
(Tailscale, ngrok hoặc địa chỉ công khai); nếu không, chọn `BUNDLE_SOURCE=drive`, `RESULT_TARGET=drive` và chép zip
bằng tay:

```bash
curl -fsS -H "X-API-Key: $API_KEY" -o job_7k2m9qxa.zip http://localhost:18080/internal/jobs/job_7k2m9qxa/bundle
curl -fsS -H "X-API-Key: $API_KEY" -F file=@job_7k2m9qxa.results.zip \
  http://localhost:18080/internal/jobs/job_7k2m9qxa/results
```

## Sao lưu và chuyển máy

```bash
make backup                                            # máy dev chạy trực tiếp: CSDL dub (cổng 15432) và data/
scripts/backup.sh --target compose                     # stack Docker: pg_dump trong container postgres
COMPOSE_FILES="-f docker-compose.yml -f docker-compose.gpu.yml" scripts/restore.sh 20261011 --target compose
scripts/restore.sh 20261011 --db dub_restore_test --data-dir /data_hdd/tmp/restore --skip-models --no-health  # thử
```

`backups/` gồm `db_YYYYMMDD.dump` (pg_dump -Fc), `data_YYYYMMDD.tar.zst` (bỏ models, traces, source_44k.wav, tts/tmp,
mix) và `sha256_YYYYMMDD.txt`. `restore.sh` kiểm sha256, giải nén, `pg_restore --clean`, `alembic upgrade head`,
`fetch_models.py` (máy dev: `--link`) rồi gọi `/api/v1/health`.

## Sự cố thường gặp

| Hiện tượng | Xử lý |
|---|---|
| `SECRET_KEY` báo thiếu khi `docker compose config` | Thêm vào `.env`; compose không chạy khi thiếu. |
| worker-gpu `unhealthy` | `make logs SERVICE=worker-gpu`; healthcheck là `celery inspect ping -d gpu@<host>` mỗi 60 giây. Trên máy dev kiểm `.venvs/core` còn và `DUB_ROOT` đúng. |
| Khâu báo thiếu venv hoặc model | `GET /api/v1/system/capabilities` (adapter `available: false`); `make envs`, `make models`. |
| `could not select device driver "nvidia"` | Chưa cài NVIDIA Container Toolkit; máy không GPU dùng `STACK=dev` hoặc `base`. |
| Postgres báo sai mật khẩu `dub_app` | `DUB_APP_PASSWORD` đổi sau lần khởi tạo đầu: `ALTER ROLE dub_app PASSWORD '...'` hoặc xoá `DUB_PG_DIR` (mất dữ liệu). |
| Ổ `/` đầy khi build | Không dựng worker-gpu trên máy dev; `docker builder prune` chỉ khi chắc không ảnh hưởng image của người khác. |
