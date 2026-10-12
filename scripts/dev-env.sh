# shellcheck shell=bash
# Biến môi trường cho máy dev chạy trực tiếp (không Docker). Dùng: source scripts/dev-env.sh
# Mọi cache, venv và dữ liệu nằm trong repo (đã .gitignore) để không làm đầy ổ hệ thống.
_DUB_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export DUB_ROOT="${DUB_ROOT:-$_DUB_ROOT}"
# Khoá API và cấu hình riêng của máy: .env ở gốc repo (không commit), xem .env.example.
if [ -f "$DUB_ROOT/.env" ]; then set -a; . "$DUB_ROOT/.env"; set +a; fi
export DUB_DATA_DIR="${DUB_DATA_DIR:-$DUB_ROOT/data}"
export DUB_VENVS_DIR="${DUB_VENVS_DIR:-$DUB_ROOT/.venvs}"
export DUB_PROFILE="${DUB_PROFILE:-dev}"
export UV_CACHE_DIR="${UV_CACHE_DIR:-$DUB_ROOT/.cache/uv}"
export UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-$DUB_ROOT/.cache/uv-python}"
export UV_LINK_MODE="${UV_LINK_MODE:-hardlink}"
export PIP_CACHE_DIR="${PIP_CACHE_DIR:-$DUB_ROOT/.cache/pip}"
export HF_HUB_CACHE="${HF_HUB_CACHE:-$DUB_ROOT/.cache/hf/hub}"
export TORCH_HOME="${TORCH_HOME:-$DUB_ROOT/.cache/torch}"
export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-$DUB_ROOT/.cache/playwright}"
export TMPDIR="${TMPDIR_DUB:-$DUB_ROOT/.cache/tmp}"
# Cổng mặc định cho máy dev chạy trực tiếp (tránh trùng dịch vụ khác trên máy).
export DUB_PG_PORT="${DUB_PG_PORT:-15432}"
export DUB_REDIS_PORT="${DUB_REDIS_PORT:-16379}"
export DUB_API_PORT="${DUB_API_PORT:-18000}"
export DUB_WEB_PORT="${DUB_WEB_PORT:-15173}"
export DATABASE_URL="${DATABASE_URL:-postgresql+psycopg://dub_app:dub_app@127.0.0.1:$DUB_PG_PORT/dub}"
export REDIS_URL="${REDIS_URL:-redis://127.0.0.1:$DUB_REDIS_PORT/0}"
export MIGRATION_DATABASE_URL="${MIGRATION_DATABASE_URL:-postgresql+psycopg://dub_owner:dub_owner@127.0.0.1:$DUB_PG_PORT/dub}"
export PATH="$DUB_VENVS_DIR/core/bin:$DUB_ROOT/.cache/graphviz/bin:$PATH"   # graphviz (dot) cho code2flow
mkdir -p "$UV_CACHE_DIR" "$UV_PYTHON_INSTALL_DIR" "$PIP_CACHE_DIR" "$HF_HUB_CACHE" "$TORCH_HOME" "$TMPDIR" "$DUB_DATA_DIR" "$DUB_VENVS_DIR"
unset _DUB_ROOT
