#!/usr/bin/env bash
# Khôi phục bản sao lưu của scripts/backup.sh (Thiết kế hệ thống: Triển khai, dòng "Sao lưu và chuyển máy"):
#   1. kiểm sha256 theo backups/sha256_YYYYMMDD.txt;
#   2. giải nén data_YYYYMMDD.tar.zst vào thư mục dữ liệu (/data);
#   3. pg_restore --clean --if-exists db_YYYYMMDD.dump vào CSDL (XOÁ dữ liệu hiện có của CSDL đó);
#   4. alembic upgrade head (bản sao lưu cũ hơn mã hiện tại vẫn lên đúng schema);
#   5. scripts/fetch_models.py (model không nằm trong bản sao lưu);
#   6. gọi /api/v1/health.
# Mục tiêu: khôi phục máy demo trong dưới 1 giờ (Yêu cầu phi chức năng: Ổn định cho demo).
#
# Dùng:
#   scripts/restore.sh [YYYYMMDD]                  # mặc định bản mới nhất trong backups/; máy dev chạy trực tiếp
#   scripts/restore.sh 20261011 --target compose   # stack Docker: dừng api/worker, khôi phục, dựng lại
#   scripts/restore.sh 20261011 --db dub_restore_test --data-dir /tmp/x --skip-models --no-health   # thử khôi phục
# Tuỳ chọn: --from DIR (thư mục bản sao lưu), --yes (không hỏi lại), --models-args "--check --all",
# --api-url URL (mặc định http://127.0.0.1:$DUB_API_PORT; compose: cổng nginx). Biến COMPOSE_FILES như backup.sh.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -z "${DUB_DATA_DIR:-}" ]]; then
  # shellcheck source=scripts/dev-env.sh
  source "$ROOT/scripts/dev-env.sh"
fi

TARGET="dev"
FROM_DIR="$ROOT/backups"
STAMP=""
DB_NAME="dub"
DATA_DIR=""
ASSUME_YES=0
SKIP_MODELS=0
CHECK_HEALTH=1
MODELS_ARGS=""
API_URL=""

log() { printf '[restore] %s\n' "$*" >&2; }
die() { printf '[restore] LỖI: %s\n' "$*" >&2; exit 1; }
usage() { sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//'; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target) TARGET="${2:?thiếu giá trị cho --target}"; shift ;;
    --from) FROM_DIR="${2:?thiếu giá trị cho --from}"; shift ;;
    --db) DB_NAME="${2:?thiếu giá trị cho --db}"; shift ;;
    --data-dir) DATA_DIR="${2:?thiếu giá trị cho --data-dir}"; shift ;;
    --models-args) MODELS_ARGS="${2?thiếu giá trị cho --models-args}"; shift ;;
    --api-url) API_URL="${2:?thiếu giá trị cho --api-url}"; shift ;;
    --skip-models) SKIP_MODELS=1 ;;
    --no-health) CHECK_HEALTH=0 ;;
    -y|--yes) ASSUME_YES=1 ;;
    -h|--help) usage; exit 0 ;;
    [0-9]*) STAMP="$1" ;;
    *) die "tham số lạ: $1" ;;
  esac
  shift
done
[[ "$TARGET" == "dev" || "$TARGET" == "compose" ]] || die "--target là dev hoặc compose"
[[ "$DB_NAME" =~ ^[a-z_][a-z0-9_]*$ ]] || die "tên CSDL không hợp lệ: $DB_NAME"
command -v zstd >/dev/null || die "thiếu zstd (apt install zstd)"

compose() {
  # shellcheck disable=SC2086  # COMPOSE_FILES là danh sách tham số
  (cd "$ROOT" && docker compose ${COMPOSE_FILES:--f docker-compose.yml} "$@")
}

libpq_url() {
  local url="${MIGRATION_DATABASE_URL:-}" db="$1"
  [[ -n "$url" ]] || die "chưa đặt MIGRATION_DATABASE_URL (source scripts/dev-env.sh)"
  url="${url/postgresql+psycopg:/postgresql:}"
  printf '%s/%s' "${url%/*}" "$db"
}

# ---- Chọn bản sao lưu ----
if [[ -z "$STAMP" ]]; then
  latest="$(find "$FROM_DIR" -maxdepth 1 -name 'sha256_*.txt' -printf '%f\n' 2>/dev/null | sort | tail -1)"
  [[ -n "$latest" ]] || die "không có bản sao lưu nào trong $FROM_DIR"
  STAMP="${latest#sha256_}"; STAMP="${STAMP%.txt}"
fi
[[ "$STAMP" =~ ^[0-9]{8}$ ]] || die "ngày sao lưu phải dạng YYYYMMDD"
DUMP="$FROM_DIR/db_${STAMP}.dump"
ARCHIVE="$FROM_DIR/data_${STAMP}.tar.zst"
SUMS="$FROM_DIR/sha256_${STAMP}.txt"
for f in "$DUMP" "$ARCHIVE" "$SUMS"; do [[ -f "$f" ]] || die "thiếu $f"; done

if [[ -z "$DATA_DIR" ]]; then
  if [[ "$TARGET" == "compose" ]]; then
    DATA_DIR="${DUB_DATA_HOST:-$ROOT/data}"
  else
    DATA_DIR="$DUB_DATA_DIR"
  fi
fi
[[ "$DATA_DIR" = /* ]] || DATA_DIR="$ROOT/$DATA_DIR"

log "kiểm sha256 ($SUMS)"
(cd "$FROM_DIR" && sha256sum --quiet -c "$(basename "$SUMS")") || die "sha256 không khớp: bản sao lưu hỏng"

if [[ "$ASSUME_YES" != 1 ]]; then
  printf 'Khôi phục bản %s vào CSDL "%s" (XOÁ dữ liệu hiện có) và thư mục %s? [y/N] ' "$STAMP" "$DB_NAME" "$DATA_DIR" >&2
  read -r answer
  [[ "$answer" == "y" || "$answer" == "Y" ]] || die "đã huỷ"
fi

# ---- Dừng tiến trình đang ghi (stack Docker) ----
if [[ "$TARGET" == "compose" ]]; then
  log "dừng nginx, api, worker-cpu, worker-gpu"
  compose stop nginx api worker-cpu worker-gpu
  compose up -d postgres redis
fi

# ---- /data ----
log "giải nén $ARCHIVE -> $DATA_DIR"
mkdir -p "$DATA_DIR"
tar --zstd -C "$DATA_DIR" -xf "$ARCHIVE"

# ---- CSDL ----
log "pg_restore --clean -> $DB_NAME"
if [[ "$TARGET" == "compose" ]]; then
  compose exec -T postgres sh -c "psql -U dub_owner -d postgres -tAc \"SELECT 1 FROM pg_database WHERE datname='$DB_NAME'\" | grep -q 1 || createdb -U dub_owner '$DB_NAME'"
  compose exec -T postgres pg_restore -U dub_owner -d "$DB_NAME" --clean --if-exists --no-owner --exit-on-error <"$DUMP"
elif command -v pg_restore >/dev/null; then
  admin_url="$(libpq_url postgres)"
  if [[ -z "$(psql "$admin_url" -tAc "SELECT 1 FROM pg_database WHERE datname='$DB_NAME'")" ]]; then
    psql "$admin_url" -qc "CREATE DATABASE \"$DB_NAME\""
  fi
  pg_restore -d "$(libpq_url "$DB_NAME")" --clean --if-exists --no-owner --exit-on-error "$DUMP"
else
  container="${PG_CONTAINER:-vidub-postgres}"
  docker exec -i "$container" sh -c "psql -U dub_owner -d postgres -tAc \"SELECT 1 FROM pg_database WHERE datname='$DB_NAME'\" | grep -q 1 || createdb -U dub_owner '$DB_NAME'"
  docker exec -i "$container" pg_restore -U dub_owner -d "$DB_NAME" --clean --if-exists --no-owner --exit-on-error <"$DUMP"
fi

# ---- Migration (bản sao lưu có thể cũ hơn mã) ----
log "alembic upgrade head"
if [[ "$TARGET" == "compose" ]]; then
  compose run --rm --no-deps --entrypoint alembic api upgrade head
else
  (cd "$ROOT/server" && MIGRATION_DATABASE_URL="$(libpq_url "$DB_NAME" | sed 's#^postgresql:#postgresql+psycopg:#')" \
    alembic upgrade head)
fi

# ---- Model (không nằm trong bản sao lưu) ----
if [[ "$SKIP_MODELS" != 1 ]]; then
  if [[ -z "$MODELS_ARGS" && "$TARGET" == "dev" ]]; then MODELS_ARGS="--link"; fi
  log "fetch_models.py ${MODELS_ARGS:-(tải phần còn thiếu)}"
  command -v uv >/dev/null || die "thiếu uv để chạy scripts/fetch_models.py"
  # shellcheck disable=SC2086  # MODELS_ARGS là danh sách tham số
  (cd "$ROOT" && DUB_DATA_DIR="$DATA_DIR" uv run --script scripts/fetch_models.py $MODELS_ARGS)
fi

# ---- Dựng lại và kiểm sức khoẻ ----
if [[ "$TARGET" == "compose" ]]; then
  compose up -d
fi
if [[ "$CHECK_HEALTH" == 1 ]]; then
  if [[ -z "$API_URL" ]]; then
    if [[ "$TARGET" == "compose" ]]; then
      API_URL="http://127.0.0.1:$(compose port nginx 80 | sed 's/.*://')"
    else
      API_URL="http://127.0.0.1:${DUB_API_PORT:-18000}"
    fi
  fi
  log "GET $API_URL/api/v1/health"
  body="$(mktemp)"
  code=000
  for _ in $(seq 1 30); do
    code="$(curl -s -o "$body" -w '%{http_code}' "$API_URL/api/v1/health" || true)"
    [[ "$code" == "000" ]] || break
    sleep 2
  done
  [[ "$code" != "000" ]] || { rm -f "$body"; die "API không trả lời ở $API_URL"; }
  cat "$body" >&2; echo >&2
  rm -f "$body"
  if [[ "$code" != "200" ]]; then
    log "CẢNH BÁO: /health trả $code (xem khối components; worker GPU có thể chưa khởi động xong)"
    exit 3
  fi
fi
log "xong: bản $STAMP đã khôi phục vào CSDL $DB_NAME và $DATA_DIR"
