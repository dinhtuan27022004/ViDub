#!/usr/bin/env bash
# Kiểm tra nhanh stack Docker đang chạy (docker compose up -d): health có đủ worker, rồi chạy trọn một job qua
# API bằng curl như người dùng trên web: đăng ký, tải video lên, xác nhận nhân vật, duyệt ma trận xưng hô, duyệt
# phụ đề, chờ completed và tải video lồng tiếng về. Hợp với DUB_PROFILE=dev (adapter mock, vài chục giây).
#
#   scripts/docker_smoke.sh [video]        # mặc định data/samples/sample_en_01/source.mp4
#   DUB_SMOKE_URL=http://127.0.0.1:18080 DUB_SMOKE_TIMEOUT=600 scripts/docker_smoke.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BASE="${DUB_SMOKE_URL:-http://127.0.0.1:${DUB_HTTP_PORT:-18080}}"
VIDEO="${1:-$ROOT/data/samples/sample_en_01/source.mp4}"
TIMEOUT="${DUB_SMOKE_TIMEOUT:-600}"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/vidub-smoke.XXXXXX")"
JAR="$WORK/cookies.txt"
trap 'rm -rf "$WORK"' EXIT

say() { printf '[smoke] %s\n' "$*"; }
fail() { printf '[smoke] LỖI: %s\n' "$*" >&2; exit 1; }
# Đọc một trường JSON bằng biểu thức Python trên biến d (stdin là JSON).
jq_py() { python3 -c "import json,sys; d=json.load(sys.stdin); print($1)"; }

api() {   # api METHOD PATH [curl args...] -> in body, trả lỗi khi mã HTTP >= 400
  local method="$1" path="$2"; shift 2
  local code
  # Origin như trình duyệt: request ghi bằng cookie phải cùng origin (Hợp đồng API, Xác thực).
  code=$(curl -sS -o "$WORK/body" -w '%{http_code}' -b "$JAR" -c "$JAR" -H "Origin: $BASE" -X "$method" \
    "$BASE$path" "$@")
  if [ "$code" -ge 400 ]; then
    fail "$method $path -> $code: $(cat "$WORK/body")"
  fi
  cat "$WORK/body"
}

wait_for() {   # wait_for MÔ_TẢ LỆNH: chạy lệnh tới khi in "yes", job failed thì dừng
  local what="$1" cmd="$2" deadline=$((SECONDS + TIMEOUT)) out
  while [ $SECONDS -lt $deadline ]; do
    out=$(eval "$cmd")
    case "$out" in
      yes) return 0 ;;
      failed*) fail "$what: job failed: $out" ;;
    esac
    sleep 2
  done
  fail "hết $TIMEOUT giây chờ $what"
}

[ -f "$VIDEO" ] || fail "không thấy video $VIDEO"

say "health $BASE/api/v1/health"
health=""
for _ in $(seq 1 60); do      # nginx, api, worker vừa khởi động: chờ tối đa 2 phút
  health=$(curl -sS "$BASE/api/v1/health" 2>/dev/null || true)
  if echo "$health" | jq_py '"yes" if d["checks"]["gpu_worker"]=="ok" and d["checks"]["cpu_worker"]=="ok" else "no"' \
      2>/dev/null | grep -qx yes; then
    break
  fi
  health="${health:-không kết nối được}"; sleep 2
done
echo "$health"
echo "$health" | grep -q '"gpu_worker":"ok"' && echo "$health" | grep -q '"cpu_worker":"ok"' \
  || fail "worker chưa online: $health"

email="smoke-$(date +%s)-$RANDOM@example.com"
password="smoke-$(date +%s)-matkhau"
say "đăng ký $email"
api POST /api/v1/auth/register -H 'Content-Type: application/json' \
  -d "{\"email\":\"$email\",\"password\":\"$password\",\"display_name\":\"Kiểm tra Docker\",\"accept_terms\":true}" \
  >/dev/null
api POST /api/v1/auth/login -H 'Content-Type: application/json' \
  -d "{\"email\":\"$email\",\"password\":\"$password\"}" >/dev/null

say "tải lên $(basename "$VIDEO")"
job_id=$(api POST /api/v1/jobs -F "file=@$VIDEO;type=video/mp4" -F 'options={"source_lang":"en"}' | jq_py 'd["id"]')
say "job $job_id"

status_is() {   # status_is STATUS -> yes | no | failed:<lỗi>
  api GET "/api/v1/jobs/$job_id" | jq_py \
    "'yes' if d['status']=='$1' else ('failed:'+json.dumps(d.get('error'), ensure_ascii=False) if d['status']=='failed' else 'no')"
}

wait_for "awaiting_speakers" "status_is awaiting_speakers"
n_speakers=$(api GET "/api/v1/jobs/$job_id/speakers" | jq_py 'len(d["items"])')
say "awaiting_speakers: $n_speakers nhân vật; xác nhận"
api POST "/api/v1/jobs/$job_id/speakers/confirm" -H 'Content-Type: application/json' -d '{"speakers":[]}' >/dev/null

wait_for "ma trận xưng hô ready" \
  "api GET /api/v1/jobs/$job_id/address-matrix | jq_py '\"yes\" if d.get(\"status\")==\"ready\" else \"no\"'"
version=$(api GET "/api/v1/jobs/$job_id/address-matrix" | jq_py 'd["version"]')
say "duyệt ma trận xưng hô (version $version)"
api POST "/api/v1/jobs/$job_id/address-matrix/approve" -H 'Content-Type: application/json' \
  -d "{\"version\":$version}" >/dev/null

wait_for "awaiting_review" "status_is awaiting_review"
say "awaiting_review: $(api GET "/api/v1/jobs/$job_id/segments" | jq_py 'len(d["items"])') câu; duyệt phụ đề"
api POST "/api/v1/jobs/$job_id/approve" -H 'Content-Type: application/json' -d '{}' >/dev/null

wait_for "completed" "status_is completed"
kinds=$(api GET "/api/v1/jobs/$job_id/outputs" | jq_py '",".join(sorted(i["kind"] for i in d["items"]))')
say "completed; outputs: $kinds"
curl -sS -f -b "$JAR" -o "$WORK/dubbed.mp4" "$BASE/api/v1/jobs/$job_id/outputs/video" \
  || fail "không tải được outputs/video"
size=$(stat -c %s "$WORK/dubbed.mp4")
[ "$size" -gt 10000 ] || fail "video lồng tiếng quá nhỏ ($size byte)"
say "OK: job $job_id, video lồng tiếng $size byte"
