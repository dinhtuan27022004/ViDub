# Image nhẹ cho api, worker-cpu (và worker-gpu ở chế độ CPU, profile dev) cùng lệnh pipeline: Python 3.11,
# ffmpeg, dubcore + server cài theo khoá envs/core/requirements.txt. Không có torch: adapter model chạy bằng
# venv riêng /opt/venvs/<env> trong image worker-gpu (docker/worker-gpu.Dockerfile) hoặc mount từ máy chủ
# (docker-compose.local.yml).
#
# /opt/venvs/core là venv mỏng (--system-site-packages) trỏ về Python hệ thống của image: runner gọi
# $DUB_VENVS_DIR/core/bin/python cho extract, mix, single_speaker và adapter mock (configs/pipeline.yaml, envs:).
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DUB_DATA_DIR=/data DUB_VENVS_DIR=/opt/venvs DUB_CONFIG=/app/configs/pipeline.yaml
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libsndfile1 curl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
# Phụ thuộc trước (lớp cache riêng), theo đúng khoá của venv core trên máy dev.
COPY envs/core/requirements.txt envs/core/requirements.txt
RUN pip install -r envs/core/requirements.txt
COPY dubcore/pyproject.toml dubcore/README.md dubcore/
COPY dubcore/dubcore dubcore/dubcore
COPY server/pyproject.toml server/README.md server/alembic.ini server/
COPY server/app server/app
COPY server/alembic server/alembic
RUN pip install --no-deps -e ./dubcore -e ./server \
    && python -m venv --system-site-packages --without-pip /opt/venvs/core \
    && /opt/venvs/core/bin/python -c "import dubcore, app"
COPY configs configs
COPY schemas schemas
COPY scripts scripts
COPY docker/api-entrypoint.sh /usr/local/bin/api-entrypoint.sh
WORKDIR /app/server
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --retries=5 CMD curl -fsS http://127.0.0.1:8000/api/v1/health/live || exit 1
ENTRYPOINT ["api-entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--proxy-headers", \
     "--forwarded-allow-ips", "*"]
