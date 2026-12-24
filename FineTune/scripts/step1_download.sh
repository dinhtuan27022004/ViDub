#!/usr/bin/env bash
# Bước 1: tải audio YouTube cho fine-tune. Ví dụ:
#   FineTune/scripts/step1_download.sh all
#   FineTune/scripts/step1_download.sh download --domain tvc_vi --limit 3
#   FineTune/scripts/step1_download.sh status
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
source scripts/dev-env.sh >/dev/null
# Python của miniconda có sẵn yt_dlp, openpyxl, yaml; đổi bằng biến FT_PYTHON nếu cần.
exec "${FT_PYTHON:-/home/lamquy/miniconda3/bin/python}" FineTune/scripts/step1_download.py "$@"
