#!/usr/bin/env bash
# Sao lưu ViDub (Thiết kế hệ thống: Triển khai, dòng "Sao lưu và chuyển máy"):
#   backups/db_YYYYMMDD.dump        pg_dump -Fc của CSDL dub
#   backups/data_YYYYMMDD.tar.zst   /data nén zstd, BỎ phần tải hoặc sinh lại được: audio/source_44k.wav,
#                                   tts/tmp/, mix/ của mọi job, models/ (scripts/fetch_models.py), traces/,
#                                   voices/tmp/ và file tạm *.part
#   backups/sha256_YYYYMMDD.txt     sha256sum của hai file trên (restore.sh kiểm trước khi khôi phục)
#
# Dùng:
#   scripts/backup.sh                        # máy dev chạy trực tiếp: CSDL theo MIGRATION_DATABASE_URL, dữ liệu $DUB_DATA_DIR
#   scripts/backup.sh --target compose       # stack Docker: pg_dump trong container postgres, dữ liệu $DUB_DATA_HOST
#   scripts/backup.sh --out /mnt/usb/backups --date 20261011
# Biến: COMPOSE_FILES ("-f docker-compose.yml -f docker-compose.gpu.yml"), PG_CONTAINER (máy dev không có pg_dump:
# chạy pg_dump trong container này, mặc định vidub-postgres). Chạy hằng tuần từ cuối GĐ2.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -z "${DUB_DATA_DIR:-}" ]]; then
  # shellcheck source=scripts/dev-env.sh
  source "$ROOT/scripts/dev-env.sh"
fi

TARGET="dev"
OUT_DIR="$ROOT/backups"
STAMP="$(date +%Y%m%d)"
DB_NAME="dub"

log() { printf '[backup] %s\n' "$*" >&2; }
die() { printf '[backup] LỖI: %s\n' "$*" >&2; exit 1; }
usage() { sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target) TARGET="${2:?thiếu giá trị cho --target}"; shift ;;
    --out) OUT_DIR="${2:?thiếu giá trị cho --out}"; shift ;;
    --date) STAMP="${2:?thiếu giá trị cho --date}"; shift ;;
    --db) DB_NAME="${2:?thiếu giá trị cho --db}"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "tham số lạ: $1" ;;
  esac
  shift
done
[[ "$STAMP" =~ ^[0-9]{8}$ ]] || die "--date phải dạng YYYYMMDD"
[[ "$TARGET" == "dev" || "$TARGET" == "compose" ]] || die "--target là dev hoặc compose"
command -v zstd >/dev/null || die "thiếu zstd (apt install zstd)"

# Chuỗi kết nối libpq từ URL SQLAlchemy (postgresql+psycopg://...): bỏ phần +driver, đổi tên CSDL.
libpq_url() {
  local url="${MIGRATION_DATABASE_URL:-}"
  [[ -n "$url" ]] || die "chưa đặt MIGRATION_DATABASE_URL (source scripts/dev-env.sh)"
  url="${url/postgresql+psycopg:/postgresql:}"
  printf '%s/%s' "${url%/*}" "$DB_NAME"
}

compose() {
  # shellcheck disable=SC2086  # COMPOSE_FILES là danh sách tham số
  (cd "$ROOT" && docker compose ${COMPOSE_FILES:--f docker-compose.yml} "$@")
}

if [[ "$TARGET" == "compose" ]]; then
  DATA_DIR="${DUB_DATA_HOST:-$ROOT/data}"
  [[ "$DATA_DIR" = /* ]] || DATA_DIR="$ROOT/$DATA_DIR"
else
  DATA_DIR="$DUB_DATA_DIR"
fi
[[ -d "$DATA_DIR" ]] || die "không có thư mục dữ liệu $DATA_DIR"

mkdir -p "$OUT_DIR"
DUMP="$OUT_DIR/db_${STAMP}.dump"
ARCHIVE="$OUT_DIR/data_${STAMP}.tar.zst"
SUMS="$OUT_DIR/sha256_${STAMP}.txt"
for f in "$DUMP" "$ARCHIVE" "$SUMS"; do
  [[ ! -e "$f" ]] || die "$f đã có; xoá hoặc dùng --date khác"
done
cleanup() { rm -f "$DUMP.part" "$ARCHIVE.part" "$SUMS.part"; }
trap cleanup EXIT

# ---- CSDL: pg_dump -Fc (role chủ dub_owner, gồm cả quyền cấp cho dub_app) ----
log "pg_dump $DB_NAME ($TARGET) -> $DUMP"
if [[ "$TARGET" == "compose" ]]; then
  compose exec -T postgres pg_dump -U dub_owner -d "$DB_NAME" -Fc >"$DUMP.part"
elif command -v pg_dump >/dev/null; then
  pg_dump -Fc -d "$(libpq_url)" -f "$DUMP.part"
else
  docker exec -i "${PG_CONTAINER:-vidub-postgres}" pg_dump -U dub_owner -d "$DB_NAME" -Fc >"$DUMP.part"
fi
[[ -s "$DUMP.part" ]] || die "pg_dump không ra dữ liệu"
mv "$DUMP.part" "$DUMP"

# ---- /data: tar --zstd, bỏ phần tải lại hoặc sinh lại được ----
log "nén $DATA_DIR -> $ARCHIVE"
tar --zstd -C "$DATA_DIR" \
  --exclude='./models' \
  --exclude='./traces' \
  --exclude='./voices/tmp' \
  --exclude='./jobs/*/audio/source_44k.wav' \
  --exclude='./jobs/*/tts/tmp' \
  --exclude='./jobs/*/mix' \
  --exclude='*.part' \
  -cf "$ARCHIVE.part" .
mv "$ARCHIVE.part" "$ARCHIVE"

(cd "$OUT_DIR" && sha256sum "$(basename "$DUMP")" "$(basename "$ARCHIVE")") >"$SUMS.part"
mv "$SUMS.part" "$SUMS"
trap - EXIT

log "xong:"
du -h "$DUMP" "$ARCHIVE" | sed 's/^/[backup]   /' >&2
log "khôi phục: scripts/restore.sh $STAMP${TARGET:+ --target $TARGET}"
