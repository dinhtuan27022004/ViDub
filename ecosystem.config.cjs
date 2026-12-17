// PM2 cho máy dev chạy trực tiếp (không Docker): 4 tiến trình như `make dev-host` nhưng chạy nền, tự khởi lại.
// Postgres (15432) và Redis (16379) vẫn là container vidub-postgres, vidub-redis.
//
//   make pm2-start              # hoặc: pm2 startOrReload ecosystem.config.cjs
//   pm2 ls / pm2 logs vidub / pm2 restart vidub-api / make pm2-stop
//
// Mọi tiến trình nằm trong namespace "vidub" (pm2 restart vidub, pm2 logs vidub). Log ghi vào .local/logs/pm2/
// trong repo, không vào ~/.pm2/logs trên ổ hệ thống. API không có --reload: sửa code server thì
// `pm2 restart vidub-api vidub-worker-cpu vidub-worker-gpu`; Vite vẫn tự nạp lại phía web.
const path = require('node:path');

const ROOT = __dirname;
// Stack PM2 luôn chạy model thật (configs/pipeline.yaml, profiles): mặc định gpu12; muốn đổi thì đặt DUB_PROFILE khi
// start (`DUB_PROFILE=gpu24 pm2 startOrReload ecosystem.config.cjs --update-env`). Profile dev (adapter mock) bị
// scripts/pm2-run.sh từ chối.
const PROFILE = process.env.DUB_PROFILE && process.env.DUB_PROFILE !== 'dev' ? process.env.DUB_PROFILE : 'gpu12';
const LOG_DIR = path.join(ROOT, '.local', 'logs', 'pm2');

function app(name, extra = {}) {
  return {
    name: `vidub-${name}`,
    namespace: 'vidub',
    cwd: ROOT,
    script: path.join(ROOT, 'scripts', 'pm2-run.sh'),
    args: name,
    interpreter: 'none',
    autorestart: true,
    exp_backoff_restart_delay: 1000,
    max_restarts: 20,
    min_uptime: '10s',
    kill_signal: 'SIGTERM',
    kill_timeout: 10000,
    time: true,
    env: { DUB_PROFILE: PROFILE },
    out_file: path.join(LOG_DIR, `${name}.out.log`),
    error_file: path.join(LOG_DIR, `${name}.err.log`),
    ...extra,
  };
}

// Worker Celery: chỉ gửi SIGTERM cho tiến trình chính (treekill: false) để celery warm shutdown và runner tự huỷ
// tiến trình con (SIGTERM, 3 giây sau SIGKILL), như stop_grace_period 30s của docker-compose.yml.
const worker = { treekill: false, kill_timeout: 30000 };

// Tunnel Cloudflare đưa giao diện ra Internet nên chỉ có khi bật rõ ràng:
//   DUB_TUNNEL=1 pm2 start ecosystem.config.cjs --only vidub-web-public,vidub-tunnel
// Tunnel chỉ trỏ vào vidub-web-public (bản build tĩnh web/dist, cổng 15174), không bao giờ vào Vite dev 15173.
const tunnel = process.env.DUB_TUNNEL === '1' ? [app('web-public'), app('tunnel')] : [];

module.exports = {
  apps: [app('api'), app('worker-cpu', worker), app('worker-gpu', worker), app('web'), ...tunnel],
};
