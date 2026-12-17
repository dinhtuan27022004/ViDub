# Chạy cả hệ thống trên máy dev (không Docker)

API (FastAPI), hai worker Celery (CPU và GPU) và web (Vite) chạy thẳng trên máy, dùng Postgres 15432 và Redis
16379 của container `vidub-postgres`, `vidub-redis` (docs/dev/conventions.md mục 5). Mỗi tiến trình một terminal;
terminal nào cũng phải `source scripts/dev-env.sh` trước (nạp `.env`, DUB_DATA_DIR, DUB_VENVS_DIR, cổng,
DATABASE_URL, REDIS_URL). Mở http://127.0.0.1:15173.

## 1. Chuẩn bị (một lần, và sau mỗi migration mới)

```bash
source scripts/dev-env.sh
cd server && alembic upgrade head          # dùng MIGRATION_DATABASE_URL (role dub_owner) của dev-env.sh
```

## 2. Khởi stack

`DUB_PROFILE` phải giống nhau ở API và hai worker (cùng đọc configs/pipeline.yaml):

- `dev`: adapter mock cho separate, asr, diarize, translate, tts (extract, mix vẫn là ffmpeg thật). Một video 1 phút
  xong cả luồng trong khoảng 30 giây, không cần GPU. Dùng để thử giao diện.
- `cpu_debug`: model thật nhỏ trên CPU (htdemucs, faster-whisper-small int8, single_speaker, nllb200,
  mms_tts_vie). Dịch và TTS chọn lại theo từng job bằng options (mục 3).
- `gpu12`: cấu hình đầy đủ trên GPU 12 GB (Nemotron-3 diarize, faster-whisper-large-v3, IndexTTS...).

```bash
# Terminal 1: API
source scripts/dev-env.sh && export DUB_PROFILE=cpu_debug
cd server && uvicorn app.main:app --host 127.0.0.1 --port 18000 --timeout-graceful-shutdown 5

# Terminal 2: worker CPU (extract, mix)
source scripts/dev-env.sh && export DUB_PROFILE=cpu_debug
cd server && python -m app.worker --queues cpu

# Terminal 3: worker GPU (separate, asr, diarize, translate, tts và task lẻ: nghe thử, dịch lại, rút gọn...)
source scripts/dev-env.sh && export DUB_PROFILE=cpu_debug
cd server && python -m app.worker --queues gpu_interactive,gpu

# Terminal 4: web (proxy /api và /internal sang 18000, không đệm SSE)
source scripts/dev-env.sh
cd web && npx vite --host 127.0.0.1 --port 15173 --strictPort
```

Kiểm nhanh: `curl -s 127.0.0.1:18000/api/v1/health` trả `"status":"ok"` với `gpu_worker` và `cpu_worker` là `ok`
(worker ghi heartbeat 10 giây một lần). Worker GPU ghi danh sách adapter cài được vào
`worker:gpu:capabilities` lúc khởi động; đổi profile thì khởi lại cả hai worker và API.

- `--timeout-graceful-shutdown 5`: luồng SSE của trang tiến độ giữ kết nối mở, không có cờ này Ctrl+C (SIGTERM)
  chờ mãi các luồng đó.
- Tạo nhiều tài khoản để thử: đăng ký bị giới hạn 5 lần mỗi giờ mỗi IP; khởi API với
  `REGISTER_IP_PER_HOUR=1000` để chạy e2e lặp lại.
- Tài khoản quản trị: `cd server && python -m app.users.create --email quantri@example.com --role admin
  --password-stdin` (in secret TOTP và mã QR), đăng nhập ở /admin/login.
- Dừng: Ctrl+C từng terminal. Worker đang chạy khâu thì tiến trình con nhận SIGTERM theo nhóm; khâu dở dang được
  worker sau reconcile (đẩy lại hoặc WORKER_LOST).

## 3. Lồng tiếng thật một video qua web

Trang tải lên chỉ gửi ngôn ngữ; adapter dịch và TTS lấy mặc định của profile. Muốn model khác thì gửi `options`
khi tạo job (trường form `options` của POST /api/v1/jobs), ví dụ với profile `cpu_debug`:

```json
{"source_lang": "zh", "translation": {"adapter": "xah"}, "tts": {"adapter": "indextts25_vi"}}
```

- `xah`: dịch bằng LLM qua API (OpenAI-compatible), khoá `XAH_API_KEY` trong `.env`.
- `indextts25_vi`: IndexTTS 2.5 fine-tune tiếng Việt, venv `indextts`, chạy trên GPU (preset không đặt `device`,
  adapter mặc định `cuda`), đỉnh khoảng 8 GB VRAM. Chỉ chạy khi
  `nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits` ≥ 9000. Máy dev dùng chung: giữ
  `.cache/heavy.lock` và `.cache/gpu.lock` trong suốt lần chạy (xem lệnh e2e dưới đây).

## 4. E2E trên stack thật

`web/e2e/live/main-flow.spec.ts` lái trình duyệt qua toàn bộ luồng chính: đăng ký (10 credit tặng), tải video lên
/jobs/new, theo dõi tiến độ qua SSE, Thông tin nhân vật → Tiếp tục, Ma trận xưng hô → Tiếp tục, Duyệt phụ đề sửa
một câu → Tiếp tục, Xem và tải về MP4 (kiểm hộp `ftyp`), credit giữ tạm rồi bị trừ; sau đó tạo admin bằng
`app.users.create`, tính mã TOTP bằng pyotp, đăng nhập /admin/login, cộng credit cho người dùng mới kèm lý do, mở
/admin/system. Spec bỏ qua khi thiếu `LIVE_BASE_URL`.

```bash
source scripts/dev-env.sh && cd web
# Profile dev (khoảng 35 giây):
LIVE_BASE_URL=http://127.0.0.1:15173 npx playwright test -c e2e/live/playwright.live.config.ts

# Model thật (stack khởi với DUB_PROFILE=cpu_debug), giữ khoá dùng chung model và GPU:
flock ../.cache/heavy.lock flock ../.cache/gpu.lock env LIVE_BASE_URL=http://127.0.0.1:15173 \
  LIVE_TIMEOUT_MIN=120 LIVE_STAGE_TIMEOUT_MIN=60 \
  LIVE_OPTIONS='{"translation":{"adapter":"xah"},"tts":{"adapter":"indextts25_vi"}}' \
  LIVE_DOWNLOAD_TO=data/demo/sample_zh_01_vi_indextts25_vi.mp4 \
  npx playwright test -c e2e/live/playwright.live.config.ts
```

Biến: `LIVE_SAMPLE` (mặc định `data/samples/sample_zh_01/source.mp4`), `LIVE_SOURCE_LANG` (`zh`|`en`),
`LIVE_OPTIONS` (gộp vào `options` của form tải lên), `LIVE_STAGE_TIMEOUT_MIN` (chờ tối đa mỗi chặng),
`LIVE_TIMEOUT_MIN` (cả test), `LIVE_DOWNLOAD_TO` (chép MP4 tải về). Spec cần môi trường của dev-env.sh để gọi
`python -m app.users.create` trong server/.

## 5. Kết quả đo (12/10/2026, máy dev RTX 5070 Ti)

`data/samples/sample_zh_01/source.mp4` (60 giây, tiếng Trung), profile `cpu_debug`, dịch `xah`, TTS `indextts25_vi`
trên GPU, chạy bằng lệnh e2e ở mục 4: cả test 3,4 phút (job khoảng 3 phút 20 giây). Thời gian từng khâu (tiến trình
con): extract 0,6 s, separate 23,9 s (htdemucs CPU), asr 21,4 s (faster-whisper-small int8 CPU), diarize 0,4 s
(single_speaker), translate 28,0 s, tts 95,3 s cho 14 câu (gồm khoảng 84 s nạp model từ HDD, VRAM khoảng 7,6 GB),
mix 4,3 s. Kết quả `data/demo/sample_zh_01_vi_indextts25_vi.mp4`: CER 4,3% (PhoWhisper-small chép lại từng câu
TTS, gộp ký tự; trung bình từng câu 5,2%; câu lệch nhiều nhất là số "19" đọc thành "mười chín"), không câu nào tràn
khe hay phải tăng tốc (speedup tối đa 1,0), câu tiếng Việt ngắn hơn khe trung bình 36% vì lời tiếng Trung dày hơn,
loudness tích hợp -16,5 LUFS, true peak -0,8 dBFS.
