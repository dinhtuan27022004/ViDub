# syntax=docker/dockerfile:1.7
# Image worker-gpu cho máy demo có GPU (Thiết kế hệ thống: Triển khai, Chạy model trên GPU).
#
# - CUDA 12.8 + cuDNN (torch 2.8.0+cu128 chạy được cả T4 sm_75 lẫn Blackwell sm_120).
# - Mỗi env adapter là một venv uv ở /opt/venvs/<env>, dựng bằng chính scripts/build_envs.sh từ
#   envs/<env>/requirements.txt (khoá đầy đủ), nên giống hệt venv của máy dev.
# - Tiến trình Celery chạy bằng venv core (không nạp torch); mỗi khâu là tiến trình con
#   /opt/venvs/<env>/bin/python -m dubcore.run ...
# - Model KHÔNG nằm trong image: scripts/fetch_models.py tải vào /data/models (volume).
#
# Dựng (chỉ trên máy demo, cần khoảng 60 GB trống cho lớp dựng và cache; image cuối khoảng 35 GB):
#   docker compose -f docker-compose.yml -f docker-compose.gpu.yml build worker-gpu
# Thêm env bench (benchmark trên máy demo):
#   docker compose -f docker-compose.yml -f docker-compose.gpu.yml build --build-arg DUB_ENVS="core ... bench" worker-gpu
# File bỏ qua riêng của image này: docker/worker-gpu.Dockerfile.dockerignore (cần third_party/).

ARG CUDA_VERSION=12.8.1
ARG UBUNTU=ubuntu24.04

# ---------------------------------------------------------------------------------------------------
# Bước dựng: có nvcc để dựng llama-cpp-python bản CUDA và phần mở rộng Cython của viXTTS.
# ---------------------------------------------------------------------------------------------------
FROM nvidia/cuda:${CUDA_VERSION}-cudnn-devel-${UBUNTU} AS build

ARG DUB_ENVS="core demucs speech llm gguf f5tts indextts xtts nemo moss"
# Kiến trúc GPU dựng sẵn cho llama.cpp: T4 (75), Ampere (80, 86), Ada (89), Blackwell (120).
ARG DUB_CUDA_ARCHS="75;80;86;89;120"

ENV DEBIAN_FRONTEND=noninteractive \
    DUB_ROOT=/app DUB_VENVS_DIR=/opt/venvs DUB_DATA_DIR=/data \
    UV_PYTHON_INSTALL_DIR=/opt/uv-python UV_CACHE_DIR=/root/.cache/uv UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 PYTHONDONTWRITEBYTECODE=1 \
    DUB_GGUF_CUDA=1 DUB_CUDA_ARCHS=${DUB_CUDA_ARCHS}

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl git build-essential cmake ninja-build pkg-config libsndfile1 ffmpeg \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.11.9 /uv /uvx /usr/local/bin/

WORKDIR /app
COPY envs envs
COPY third_party third_party
COPY dubcore/pyproject.toml dubcore/README.md dubcore/
COPY dubcore/dubcore dubcore/dubcore
COPY server/pyproject.toml server/README.md server/alembic.ini server/
COPY server/app server/app
COPY server/alembic server/alembic
COPY scripts/build_envs.sh scripts/dev-env.sh scripts/

# Không có driver lúc dựng: dùng stub libcuda của CUDA toolkit để bước kiểm import (llama_cpp bản CUDA) chạy được.
# Stub chỉ có trong bước dựng; lúc chạy NVIDIA Container Toolkit gắn driver thật.
RUN --mount=type=cache,target=/root/.cache/uv \
    ln -sf /usr/local/cuda/lib64/stubs/libcuda.so /usr/local/cuda/lib64/stubs/libcuda.so.1 \
    && LD_LIBRARY_PATH=/usr/local/cuda/lib64/stubs:${LD_LIBRARY_PATH} \
       TMPDIR=/tmp scripts/build_envs.sh ${DUB_ENVS} \
    && rm -f /usr/local/cuda/lib64/stubs/libcuda.so.1 \
    && find /opt/venvs -name '__pycache__' -prune -o -name '*.pyc' -delete

# ---------------------------------------------------------------------------------------------------
# Image chạy: runtime CUDA + cuDNN, ffmpeg, venv đã dựng, mã dubcore và server (cài editable ở /app).
# ---------------------------------------------------------------------------------------------------
FROM nvidia/cuda:${CUDA_VERSION}-cudnn-runtime-${UBUNTU} AS runtime

ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    DUB_ROOT=/app DUB_DATA_DIR=/data DUB_VENVS_DIR=/opt/venvs DUB_CONFIG=/app/configs/pipeline.yaml \
    DUB_PROFILE=gpu12 HF_HOME=/data/models/hf TORCH_HOME=/data/models/torch HF_HUB_OFFLINE=1 \
    NVIDIA_VISIBLE_DEVICES=all NVIDIA_DRIVER_CAPABILITIES=compute,utility \
    PATH=/opt/venvs/core/bin:${PATH}

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl ffmpeg rubberband-cli libsndfile1 libgomp1 tini \
    && rm -rf /var/lib/apt/lists/*

COPY --from=build /opt/uv-python /opt/uv-python
COPY --from=build /opt/venvs /opt/venvs
WORKDIR /app
COPY --from=build /app/dubcore dubcore
COPY --from=build /app/server server
COPY configs configs
COPY schemas schemas
COPY scripts scripts
COPY models.lock.yaml models.lock.yaml

# Kiểm nhanh: venv core nạp được app và dubcore mà không có torch (tiến trình Celery nhẹ).
RUN /opt/venvs/core/bin/python -c "import app.worker.celery_app, dubcore; import importlib.util as u; \
assert u.find_spec('torch') is None, 'venv core không được có torch'"

WORKDIR /app/server
ENTRYPOINT ["/usr/bin/tini", "--"]
# Celery: -Q gpu_interactive,gpu (gpu_interactive trước), concurrency 1, prefetch 1; acks_late và
# task_reject_on_worker_lost đặt trong app.worker.celery_app (ADR 0646); CLI python -m app.worker (ADR 0861).
CMD ["python", "-m", "app.worker", "--queues", "gpu_interactive,gpu"]
