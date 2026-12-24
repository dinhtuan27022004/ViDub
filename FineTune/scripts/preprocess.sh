#!/usr/bin/env bash
# Tiền xử lý Bước 2–8, chạy cuốn chiếu theo lô: mỗi vòng tách giọng tối đa BATCH_HOURS giờ audio có lời rồi chạy
# ASR, đối chiếu, chất lượng cho phần đó, để có kết quả sớm. Mỗi bước là một tiến trình riêng trong venv của nó,
# có trần RAM (scripts/mem-cap.sh), chạy TUẦN TỰ (máy 31 GB RAM, GPU 12 GB dùng chung). Chạy lại an toàn.
#
#   FineTune/scripts/preprocess.sh              # chạy tới khi hết video chờ, rồi chốt manifest
#   FineTune/scripts/preprocess.sh --wait-download   # đợi Bước 1 (step1_download.py) tải xong rồi mới chạy
#   BATCH_HOURS=5 FineTune/scripts/preprocess.sh
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
source scripts/dev-env.sh >/dev/null
V="$DUB_VENVS_DIR"
S=FineTune/scripts
BATCH_HOURS="${BATCH_HOURS:-10}"
LOG=/data2t/ViDub/finetune/youtube/logs/preprocess.log
exec 9>/data2t/ViDub/finetune/youtube/logs/.preprocess.lock
flock -n 9 || { echo "preprocess.sh đang chạy ở tiến trình khác"; exit 1; }

say() { echo "$(date '+%F %T') $*" | tee -a "$LOG"; }
run() {  # run <tên> <venv> <script> [args]
  local name=$1 env=$2 script=$3; shift 3
  say "== $name"
  scripts/mem-cap.sh --max "${MEM_MAX:-10G}" --name "ft-$name" -- "$V/$env/bin/python" "$S/$script" "$@" \
    >> "$LOG" 2>&1 || say "!! $name thoát với mã $?"
}
pending() {  # số video còn chờ ở bước <stage> (đã xong bước <needs>)
  "$V/core/bin/python" - "$1" "$2" <<'EOF'
import sys
sys.path.insert(0, "FineTune/scripts")
import ftcommon as fc
cfg = fc.load_cfg()
print(len(fc.pending(cfg, fc.downloaded(cfg), sys.argv[1], sys.argv[2] or None, None)))
EOF
}

if [ "${1:-}" = "--wait-download" ]; then
  say "đợi Bước 1 tải xong"
  # khớp cả step1_download.py lẫn lệnh nền "chờ lượt trước rồi chạy step1_download.sh" (giữa hai lượt có khoảng
  # trống không có tiến trình python nào)
  while pgrep -f "step1_download" | grep -vw $$ >/dev/null; do sleep 300; done
  say "Bước 1 đã xong"
fi

run vad speech step2_vad.py
while :; do
  run separate demucs step3_separate.py --max-hours "$BATCH_HOURS"
  run asr speech step4_asr.py
  run verify speech step5_verify.py
  run quality bench step6_quality.py
  left=$(pending sep vad)
  say "còn $left video chờ tách giọng"
  [ "$left" -eq 0 ] && break
  if [ "${prev:-}" = "$left" ]; then say "!! số video chờ không giảm, dừng (xem log từng bước)"; break; fi
  prev=$left
done
run finalize bench step8_finalize.py
say "XONG"
