#!/usr/bin/env bash
# Chạy một lệnh với trần RAM, để khi lệnh ăn quá nhiều bộ nhớ thì chỉ lệnh đó chết, không kéo VSCode hay trình duyệt
# theo. Máy dev có 31 GB RAM, 4 GB swap: các lần chạy ASR/diarize trên CPU song song (4–7 GB mỗi tiến trình) từng làm
# kernel OOM và systemd-oomd giết VSCode (app Electron có oom_score_adj 300, python chỉ 100 nên trình soạn thảo chết
# trước).
#
# Hai lớp bảo vệ:
#   1. cgroup riêng qua `systemd-run --user --scope` với MemoryMax (mặc định 10G) và MemorySwapMax=0: chạm trần thì
#      kernel chỉ giết tiến trình lớn nhất trong cgroup đó. Tiến trình con (runner, venv khác) nằm chung cgroup.
#   2. oom_score_adj 800 (kế thừa qua exec và sang tiến trình con): nếu cả máy vẫn hết RAM, kernel chọn lệnh này
#      trước VSCode.
# Không có systemd --user (ví dụ trong container) thì chỉ còn lớp 2, có cảnh báo.
#
# Lệnh chạy trong chính tiến trình này (scope, không phải service): giữ PID, môi trường, thư mục hiện tại và stdin/stdout,
# nên PM2 vẫn gửi tín hiệu thẳng tới lệnh.
#
# Dùng: scripts/mem-cap.sh [--max 10G] [--name tên] [--] lệnh [tham số...]
#   DUB_MEM_MAX         trần mặc định khi không có --max (10G)
#   DUB_OOM_SCORE_ADJ   oom_score_adj đặt cho lệnh (800)
#   DUB_MEM_CAP=0       tắt lớp 1 (chỉ đặt oom_score_adj)
set -eo pipefail

usage() { echo "Dùng: $0 [--max 10G] [--name tên] [--] lệnh [tham số...]" >&2; }

MAX="${DUB_MEM_MAX:-10G}"
NAME=""
while [ $# -gt 0 ]; do
  case "$1" in
    --max) MAX="${2:?--max cần giá trị, ví dụ 8G}"; shift 2 ;;
    --name) NAME="${2:?--name cần giá trị}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    --) shift; break ;;
    *) break ;;
  esac
done
if [ $# -eq 0 ]; then usage; exit 2; fi

# Người dùng thường được tăng (không được giảm) oom_score_adj của chính mình.
echo "${DUB_OOM_SCORE_ADJ:-800}" > /proc/self/oom_score_adj 2>/dev/null || true

if [ "${DUB_MEM_CAP:-1}" != "0" ] && command -v systemd-run >/dev/null 2>&1 \
  && systemctl --user show-environment >/dev/null 2>&1; then
  unit=()
  if [ -n "$NAME" ]; then unit=(--unit "${NAME}-$$"); fi
  exec systemd-run --user --scope --quiet --collect "${unit[@]}" \
    -p MemoryMax="$MAX" -p MemorySwapMax=0 -- "$@"
fi

echo "mem-cap.sh: không gọi được systemd --user, chạy không có trần RAM (chỉ đặt oom_score_adj)." >&2
exec "$@"
