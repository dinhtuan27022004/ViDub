# 0960. Bộ file Docker Compose, image và cổng

- Trạng thái: chấp nhận
- Phạm vi: docker-compose*.yml, docker/, Makefile, docs/dev/docker.md

## Bối cảnh

Kế hoạch (Thiết kế hệ thống: Triển khai) có ba file: `docker-compose.yml` (6 dịch vụ), `docker-compose.gpu.yml`
(cấp GPU cho worker-gpu) và `docker-compose.dev.yml` (laptop, DUB_PROFILE=dev, uvicorn --reload). Máy dev của nhóm
không theo được kế hoạch nguyên văn: ổ `/` chỉ còn vài GB nên không dựng được image worker-gpu (khoảng 35 GB), GPU
dùng chung với dịch vụ khác, các cổng 80, 5432, 6379, 8000, 5173 đã bận. Kế hoạch cũng ghi Vite proxy tới
`localhost:8000` trong khi `web/vite.config.ts` và `scripts/dev-env.sh` dùng 18000.

## Quyết định

- `docker-compose.yml` tự chạy được trên mọi máy: worker-gpu dùng image nhẹ `vidub-api:local` (không torch, chỉ
  adapter của venv core: mock, ffmpeg, single_speaker), nên file gốc đủ cho profile dev. Image CUDA và cấp GPU chỉ
  có ở `docker-compose.gpu.yml`.
- Worker chạy bằng CLI của server `python -m app.worker --queues cpu` và `--queues gpu_interactive,gpu` (ADR 0861):
  concurrency 2 và 1, prefetch 1, acks_late và task_reject_on_worker_lost đặt trong `app.worker.celery_app`
  (ADR 0646). Healthcheck của worker là `celery inspect ping -d <loại>@$HOSTNAME`; worker không chạy migration,
  chỉ api chạy `alembic upgrade head` trong entrypoint và worker chờ api healthy.
- Thêm `docker-compose.local.yml` cho máy dev này: worker và dịch vụ `pipeline` chạy Python của `.venvs/` trên máy
  chủ, repo mount vào container ở đúng đường dẫn tuyệt đối (venv uv trỏ Python ở `.cache/uv-python`, dubcore và
  server cài editable), cache HF và `/data_hdd/Vidub` mount chỉ đọc cho symlink trong `data/models`, container chạy
  bằng uid:gid của người dùng. File ghép được sau `docker-compose.gpu.yml` (`!reset`/`!override` cho build, cổng
  và thiết bị GPU). Đã kiểm: Python của `.venvs/core` nạp được `app.worker` trong image `vidub-api:local` (glibc
  của image Debian mới hơn Ubuntu 24.04 của máy chủ).
- Dịch vụ `pipeline` (profile `tools`) chạy `scripts/run_full.py` trong container: `docker compose run --rm pipeline
  <video> --profile ...`.
- Cổng: nginx công bố `DUB_HTTP_PORT` (mặc định 18080; file gpu đổi thành 80 như kế hoạch), postgres và redis của
  stack không công bố cổng. Ở `docker-compose.dev.yml` api công bố `127.0.0.1:${DUB_API_PORT:-18000}` cho khớp
  Vite proxy của repo, thay cho 8000 của kế hoạch.
- `docker/worker-gpu.Dockerfile`: hai bước (`cudnn-devel` dựng, `cudnn-runtime` chạy), CUDA 12.8.1 (torch cu128 chạy
  từ T4 sm_75 tới Blackwell sm_120), venv dựng bằng chính `scripts/build_envs.sh` từ `envs/<env>/`, model không
  nằm trong image. Không dựng trên máy dev; `make build STACK=gpu` từ chối khi ổ Docker còn dưới 80 GB.
- `make` chọn bộ file bằng `STACK=local|gpu|dev|base` (mặc định `local` khi có `.venvs/core`).

## Hệ quả

Ba file của kế hoạch vẫn dùng đúng lệnh như kế hoạch ghi; máy dev này thêm `-f docker-compose.local.yml`. CI chạy
`docker compose config -q` cho mọi tổ hợp file.
