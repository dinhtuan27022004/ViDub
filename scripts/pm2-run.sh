#!/usr/bin/env bash
# Điểm vào cho các tiến trình PM2 (ecosystem.config.cjs): nạp scripts/dev-env.sh rồi exec đúng lệnh như
# `make dev-host`, để PM2 gửi tín hiệu thẳng tới uvicorn, celery hay vite (không qua shell trung gian).
# Dùng: scripts/pm2-run.sh api|worker-cpu|worker-gpu|web|tunnel
set -eo pipefail
# DUB_PROFILE do ecosystem.config.cjs truyền vào thắng giá trị trong .env (.env của máy dev để dev cho pytest, CLI).
_PM2_PROFILE="${DUB_PROFILE:-}"
# shellcheck source=dev-env.sh
. "$(dirname "${BASH_SOURCE[0]}")/dev-env.sh"
if [ -n "$_PM2_PROFILE" ]; then export DUB_PROFILE="$_PM2_PROFILE"; fi
set -u

# Stack PM2 không chạy adapter mock: profile dev chỉ dành cho test và CI. Model thật không chạy được thì khâu báo lỗi
# trên job, không lặng lẽ sinh dữ liệu giả.
case "${1:-}" in
  api|worker-cpu|worker-gpu)
    if [ "$DUB_PROFILE" = "dev" ]; then
      echo "pm2-run.sh: DUB_PROFILE=dev dùng adapter mock, không được chạy trong stack PM2. Đặt DUB_PROFILE=gpu12" \
        "(hoặc gpu24, cpu_debug) rồi khởi động lại." >&2
      exit 1
    fi
    ;;
esac

case "${1:-}" in
  api)
    cd "$DUB_ROOT/server"
    exec uvicorn app.main:app --host 127.0.0.1 --port "$DUB_API_PORT"
    ;;
  # Worker chạy trong cgroup có trần RAM (scripts/mem-cap.sh): khâu nào ăn quá trần thì chỉ khâu đó chết và báo lỗi
  # trên job, không kéo VSCode hay trình duyệt theo. worker-cpu chỉ chạy extract, mix (ffmpeg); worker-gpu chạy mọi
  # model, kể cả khi oom_fallback đẩy về CPU (MOSS diarize trên CPU khoảng 6 GB).
  worker-cpu)
    cd "$DUB_ROOT/server"
    exec "$DUB_ROOT/scripts/mem-cap.sh" --max "${DUB_MEM_MAX_WORKER_CPU:-6G}" --name vidub-worker-cpu -- \
      python -m app.worker --queues cpu
    ;;
  worker-gpu)
    cd "$DUB_ROOT/server"
    exec "$DUB_ROOT/scripts/mem-cap.sh" --max "${DUB_MEM_MAX_WORKER_GPU:-12G}" --name vidub-worker-gpu -- \
      python -m app.worker --queues gpu_interactive,gpu
    ;;
  web)
    cd "$DUB_ROOT/web"
    # Cho Vite nhận Host của tunnel Cloudflare (vidub-tunnel: quick tunnel hoặc domain vidub.io.vn); Host giữ nguyên
    # tới API nên kiểm Origin vẫn khớp.
    export __VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS="${__VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS:-.trycloudflare.com,.vidub.io.vn}"
    exec node_modules/.bin/vite --port "$DUB_WEB_PORT"
    ;;
  tunnel)
    # Có cấu hình tunnel có tên (.local/cloudflared/vidub.yml: domain cố định, ví dụ https://vidub.io.vn; credentials
    # nằm cùng thư mục, không commit) thì chạy tunnel đó. Không thì quick tunnel không cần tài khoản: URL
    # https://*.trycloudflare.com đổi mỗi lần khởi động, xem bằng `pm2 logs vidub-tunnel`.
    TUNNEL_CONFIG="${DUB_TUNNEL_CONFIG:-$DUB_ROOT/.local/cloudflared/vidub.yml}"
    if [ -f "$TUNNEL_CONFIG" ]; then
      exec cloudflared tunnel --no-autoupdate --config "$TUNNEL_CONFIG" run
    fi
    exec cloudflared tunnel --no-autoupdate --url "http://127.0.0.1:$DUB_WEB_PORT"
    ;;
  *)
    echo "Dùng: $0 api|worker-cpu|worker-gpu|web|tunnel" >&2
    exit 2
    ;;
esac
