#!/usr/bin/env bash
# Xuất video demo cho trang giới thiệu (web/public/demo/) từ các job đã lồng tiếng xong: bản tiếng gốc, bản lồng
# tiếng Việt (720p, faststart để phát ngay khi tải) và ảnh bìa. Danh sách phải khớp DEMOS trong
# web/src/user/pages/homeDemo.ts. Chạy sau `source scripts/dev-env.sh`.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
JOBS="${DUB_DATA_DIR:?Chưa nạp scripts/dev-env.sh}/jobs"
OUT="$ROOT/web/public/demo"
mkdir -p "$OUT"

# key  job  bản render  giây lấy ảnh bìa
DEMOS=(
  "gladiator         job_mqxhbcrd r1 7"
  "a-few-good-men    job_q6kn26kn r1 24.5"
  "chan-hoan-truyen  job_ne30fq5x r2 3"
  "de-dan-bay        job_mf0ecd1r r4 6"
)

encode() {
  ffmpeg -v error -y -i "$1" -vf "scale=-2:720" -c:v libx264 -preset slow -crf 25 -pix_fmt yuv420p \
    -c:a aac -b:a 128k -ac 2 -movflags +faststart "$2.part.mp4"
  mv "$2.part.mp4" "$2"
}

for row in "${DEMOS[@]}"; do
  read -r key job run poster_at <<<"$row"
  echo "$key <- $job/$run"
  encode "$JOBS/$job/input/source.mp4" "$OUT/$key.orig.mp4"
  encode "$JOBS/$job/output/$run/dubbed.mp4" "$OUT/$key.vi.mp4"
  ffmpeg -v error -y -ss "$poster_at" -i "$OUT/$key.orig.mp4" -frames:v 1 -vf scale=1280:-2 -q:v 4 "$OUT/$key.jpg"
done
du -sh "$OUT"
