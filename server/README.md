# server: API FastAPI của ViDub

Gói Python `dub-server` (import là `app`), cài editable vào venv core:

```bash
source scripts/dev-env.sh
VIRTUAL_ENV=.venvs/core uv pip install -e "server[dev]"
```

Khung này gồm: cấu hình (`app/settings.py`), định dạng lỗi (`app/errors.py`), ID (`app/ids.py`), đường dẫn
`/data` (`app/core/storage.py`), sự kiện SSE (`app/core/events.py`), heartbeat worker (`app/core/heartbeat.py`),
phân trang và thời gian (`app/core/pagination.py`, `app/core/timeutil.py`), CSDL (`app/db/`), migration
(`alembic/`), xác thực (`app/auth/`), script tài khoản (`app/users/`), CreditService (`app/credits/service.py`:
`grant_signup`, `credit_summary`, `current_pricing`, ADR 0212), hộp thư thử cục bộ (`app/core/mail.py`: thư ghi
thành file `.eml` trong `$DUB_DATA_DIR/mail/outbox/`, ADR 0213), endpoint tài khoản người dùng (`/auth/*`) và các
router còn rỗng để các phần khác gắn endpoint vào. Quyết định lệch kế hoạch ghi ở `docs/adr/0200`–`0249`.

## Chạy

```bash
source scripts/dev-env.sh
cd server
# Nâng lược đồ bằng role chủ (owner); thiếu MIGRATION_DATABASE_URL thì dùng DATABASE_URL.
MIGRATION_DATABASE_URL=postgresql+psycopg://dub_owner:dub_owner@127.0.0.1:15432/dub alembic upgrade head
uvicorn app.main:app --port 18000          # máy dev; sau Nginx: --workers 2 --proxy-headers
python -m app.openapi > openapi.json       # OpenAPI cho openapi-typescript
pytest -q                                  # CSDL dub_test, Redis DB 15
ruff check . && ruff format --check .
```

- Cả stack (API, worker CPU, worker GPU, web) để lồng tiếng thật qua giao diện: `docs/dev/run-local.md` (lệnh
  từng terminal, profile, options chọn model, e2e `web/e2e/live/`).
- OpenAPI: `/api/v1/openapi.json`, trang thử `/api/v1/docs`. Không bật CORS (web và API cùng origin).
- Biến môi trường chính: `DATABASE_URL` (role `dub_app`), `MIGRATION_DATABASE_URL` (role chủ), `REDIS_URL`,
  `SECRET_KEY` (bắt buộc trừ profile `dev`, `cpu_debug`), `API_KEY` (header `X-API-Key`), `DUB_DATA_DIR`,
  `DUB_PROFILE`, `DUB_CONFIG`, `GPU_MODE` (`local`|`batch`), `DUB_TRACE`, `PAYMENT_PROVIDER`
  (`simulated`|`sandbox`), `PAYMENT_WEBHOOK_SECRET`, `COOKIE_SECURE` (`true`|`false`|`auto`). Mọi giới hạn của
  kế hoạch (500 MB, 600 giây, 5/2 job, 20/50 GB đĩa, 30 giây heartbeat, giới hạn tần suất...) là trường của
  `Settings`, đọc qua `get_settings()`.
- Script tài khoản (cách duy nhất tạo admin):
  - `python -m app.users.create --email quantri@example.com --role admin --password-stdin` (in mã QR TOTP)
  - `python -m app.users.set_password --email ... --password-stdin` (tăng session_version, thu hồi phiên)
  - `python -m app.users.totp reset|show|verify --email ...`, `python -m app.users.reset_totp --email ...`
  Script không cộng credit tặng; credit chỉ đi qua CreditService.

## Thêm endpoint

1. Viết vào đúng file router trong `app/routers/` (mỗi file ứng với một nhóm của Hợp đồng API, docstring đầu
   file liệt kê endpoint thuộc về nó). Router không có tiền tố: khai báo đường dẫn đầy đủ sau `/api/v1`, ví dụ
   `@router.get("/jobs/{job_id}")`; `internal.py` gắn dưới `/internal`.
2. Schema Pydantic đặt ở `app/schemas/<router>.py`; dùng chung từ `app/schemas/common.py`: `UtcDateTime`
   (JSON "2026-10-07T10:35:02Z"), `MediaTime` (làm tròn 2 chữ số), `Credits`, `Vnd`, `Page[T]`, `ItemList[T]`,
   `ApiWarning`, `CreditsBrief`, `ApiModel` (from_attributes), `RequestModel` (cấm trường lạ),
   `error_responses(401, 404)` cho tham số `responses=`.
3. Quyền (bắt buộc, `tests/test_routes_have_auth.py` kiểm mọi route theo bảng 87 endpoint của kế hoạch):
   - `user: CurrentUser` cho router người dùng (cookie `session` hoặc X-API-Key);
   - `admin: AdminUser` cho `/admin/*`, `/system/status`, `/system/cleanup`, `/jobs/import`, quản lý MOS,
     `/internal/*`;
   - `OptionalUser`, `OptionalAdmin` chỉ cho hai endpoint đăng xuất;
   - kiểm chủ tài nguyên trước mọi việc khác: `job: OwnedJob`, `voice: OwnedVoice` (đọc),
     `voice: WritableVoice` (sửa, xoá: giọng có sẵn trả 403), `task: OwnedTask`, `order: OwnedOrder`; khi cần
     khoá dòng dùng `load_owned_job(db, user, job_id, for_update=True)`.
   Tài nguyên của người khác luôn 404 với mã tương ứng (JOB_NOT_FOUND...), không 403.
4. Session CSDL: luôn khai báo `db: DbSession` (không viết `Depends(get_db)`: khoá cache của FastAPI gồm cả
   scope nên sẽ ra hai session). Session đóng ngay khi hàm endpoint trả về (trước khi gửi response), nên luồng
   SSE không giữ kết nối; endpoint SSE tự mở `with SessionLocal() as db:` ngắn khi cần đọc thêm.
5. **Chú thích kiểu của endpoint và dependency chỉ được tham chiếu tên ở mức module.** Mọi file dùng
   `from __future__ import annotations`, FastAPI giải chú thích dạng chuỗi theo globals của module: tên import
   trong hàm hay biến cục bộ (closure) sẽ không giải được và tham số có thể lặng lẽ biến thành query param.
   Dependency sinh động (như `page_params()`) phải gán `__signature__` bằng đối tượng chú thích thật.
6. Duyệt route (test, script vẽ sơ đồ): dùng `app.core.routes.iter_api_routes(app)`; FastAPI bản này gắn router
   con dạng lười nên `app.routes` không chứa trực tiếp APIRoute.

Mẫu endpoint ghi dữ liệu:

```python
from app.auth.deps import CurrentUser, load_owned_job
from app.core import events
from app.db.session import DbSession, lock_user
from app.errors import ApiError


@router.post("/jobs/{job_id}/cancel", status_code=202)
def cancel_job(job_id: str, user: CurrentUser, db: DbSession) -> CancelResponse:
    job = load_owned_job(db, user, job_id, for_update=True)  # khoá dòng jobs trước (FOR NO KEY UPDATE)
    if job.status in ("completed", "failed", "cancelled"):
        raise ApiError("JOB_NOT_CANCELLABLE")
    ...  # khoá users sau (lock_user) nếu đổi credit
    events.job_status(job.id, ..., after_commit=db)  # chỉ XADD khi commit thành công
    db.commit()  # endpoint tự commit
    return CancelResponse(...)
```

## Lỗi

- `raise ApiError("JOB_NOT_FOUND")`, `ApiError("QUEUE_FULL", details={"scope": "user", "limit": 2})`,
  `ApiError("INVALID_OPTIONS", details={"field": "tts.adapter"})`. Mã HTTP suy từ `ERROR_CODES` (đúng bảng Mã
  lỗi của kế hoạch); mã lạ ném KeyError ngay. Câu mặc định tiếng Việt, truyền `message` để thay.
- `validation_error([("version", "bắt buộc phải có")])` cho kiểm tra tự viết (400 VALIDATION_ERROR,
  details.fields); lỗi Pydantic tự đổi sang dạng này. Validator Pydantic ném `ValueError("câu tiếng Việt")` thì
  câu đó thành `issue`.
- `rate_limited(retry_after)` đặt header Retry-After và details.retry_after.
- Lỗi khâu (job.error, job_stages.error, stage.failed, task.error): `stage_error_payload("TTS_FAILED",
  details={"adapter_code": "EMPTY_AUDIO"})`, mã trong `STAGE_ERROR_CODES` (thêm STAGE_FAILED của code khung).
- Lỗi không lường trước thành 500 INTERNAL_ERROR kèm details.request_id (header X-Request-ID), log có request_id.
- Đường dẫn hoặc phương thức không tồn tại: NOT_FOUND (404), METHOD_NOT_ALLOWED (405) (ADR 0203).
- Cảnh báo không làm request thất bại: trả mảng `warnings` (`ApiWarning`, ví dụ VI_TOO_LONG kèm segment_id).

## ID

`app/ids.py`: `new_id(IdPrefix.JOB)`; khi ghi CSDL dùng `app.db.session.unique_id(db, Job)` (kiểm trùng theo
`__id_prefix__` của model). `is_valid_id`, `ensure_id`; `segment_id(12) == "seg_00012"`,
`parse_segment_id`; `speaker_id("SPK_0") == "spk_0"`, `parse_speaker_id`; `response_code("mos_5q8w2e3r") ==
"5Q8W-2E3R"`, `session_id_from_response_code`; `order_code(n)`/`invoice_no(n)` (GD-10567/HĐ-10567, số lấy từ
cột `orders.code` do sequence `order_code_seq` sinh); `simulated_provider_ref`; `SYSTEM_USER_ID`.

## Đường dẫn /data

`app/core/storage.py` dựng mọi đường dẫn từ ID (sai dạng thì ValueError, nên không thể path traversal):
`job_dir`, `input_source_path(job_id, ext)`, `audio_source_16k_path`, `thumbnail_path`, `stems_vocals_path`,
`stems_bgm_path`, `ref_audio_path(job_id, "SPK_0")`, `ref_line_path`, `tts_audio_path(job_id, idx)`,
`job_preview_path`, `output_video_path(job_id, run_no)`, `output_dubbed_audio_path`, `stage_log_path`,
`voice_audio_path`, `voice_preview_path`, `preview_task_file_path`, `mos_item_*_path`, `bench_suite_dir`,
`bench_run_dir`, `sample_dir`, `trace_*_path`. Cột CSDL lưu đường dẫn tương đối (`tts_audio_rel`,
`ref_audio_rel`, `output_video_rel`, `voice_audio_rel`...), đọc lại bằng `resolve_in_job`/`resolve_in_data`
(ADR 0206). Ghi file: `atomic_write_bytes|text|json` hoặc `with atomic_open(path)` (file `.part` rồi
`os.replace`). `ensure_job_dirs`, `remove_job_dir`, `disk_free_bytes`, `require_free_disk()` (507 DISK_FULL khi
còn dưới 20 GB).

## Trả file media

`app/core/media.py`: `media_file_response(request, path, media_type=MIME_MP4, filename="phim_mau_01_vi.mp4",
disposition="attachment")` cho video, audio, ảnh: Range (206, 416), ETag, `Cache-Control: no-cache` (MOS dùng
`cache_control="private, max-age=3600"`), 304 khi If-None-Match khớp, thiếu file thì 404 (`missing_code`, mặc
định OUTPUT_NOT_FOUND). `content_disposition(filename, disposition)` cho nội dung sinh động (VTT, job.json, CSV);
tên có dấu theo RFC 5987. Hằng `MIME_MP4`, `MIME_WAV`, `MIME_JPEG`, `MIME_JSON`, `MIME_VTT`, `MIME_CSV`.

## Sự kiện SSE

`app/core/events.py` ghi Redis Stream `events:{job_id}` (XADD MAXLEN ~1000; id SSE = id stream). Một hàm cho
mỗi loại: `job_status`, `stage_started`, `stage_progress`, `stage_completed`, `stage_failed`, `segment_updated`,
`speaker_updated`, `task_updated`, `address_matrix_updated`, `credit_updated`; `job_status_snapshot` và
`ping_payload` cho luồng SSE; `replay_after(job_id, last_event_id)` trả (sự kiện, trimmed) để gửi bù;
`sse_format(event, data, id)`. Truyền `after_commit=db` khi sự kiện mô tả thay đổi trong transaction đang mở
(credit.updated bắt buộc). Chỉ job.status, stage.started, stage.completed, stage.failed được lưu vào
`job_events` (ADR 0207); `note` của approve truyền vào `job_status(note=...)` chỉ nằm trong bảng.

Heartbeat (`app/core/heartbeat.py`): worker ghi `write_worker_status("gpu"|"cpu", {...})` mỗi 10 giây (TTL 30
giây, trường `at` ISO UTC); `read_worker_status`, `gpu_worker_online()` (task lẻ trả 503 GPU_UNAVAILABLE khi
False), `write_gpu_capabilities`/`read_gpu_capabilities` (`worker:gpu:capabilities`), `cancel_key(job_id)`.

## Worker Celery (`app/worker/`)

Chạy trên máy dev (sau `source scripts/dev-env.sh`, trong thư mục server; cần Redis và PostgreSQL):

```bash
python -m app.worker --queues gpu_interactive,gpu    # worker GPU: concurrency 1, prefetch 1, node gpu@<máy>
python -m app.worker --queues cpu                    # worker CPU: concurrency 2 (extract, mix)
python -m app.worker --queues cpu,gpu_interactive,gpu --pool solo   # một tiến trình cho cả ba hàng (laptop)
```

Tuỳ chọn: `--concurrency N`, `--pool prefork|solo|threads`, `--loglevel`, `--hostname`, `--parent-pid PID`
(worker tự tắt khi tiến trình cha PID chết, dùng cho test và script tự khởi worker, ADR 0868). Lệnh tương đương:
`celery -A app.worker.celery_app worker -Q gpu_interactive,gpu -c 1 --prefetch-multiplier 1 -n gpu@%h` (ADR
0646, 0861). Khi khởi động (trước khi nhận task đầu tiên) worker ghi heartbeat `worker:{gpu|cpu}:status` mỗi
10 giây (pynvml: tên GPU, VRAM, % dùng, nhiệt độ; tiến trình nghe cả ba hàng ghi cả hai khoá), chạy reconcile
(khâu mất heartbeat quá 30 giây: lần đầu đẩy lại, lần hai WORKER_LOST; khâu của lần chạy trước còn heartbeat
mới thì chờ quá hạn rồi reconcile lại), đối soát sổ credit chỉ đọc (lệch thì ghi log, sửa bằng `python -m
app.billing.reconcile --fix`); worker GPU ghi `worker:gpu:capabilities` (adapter theo profile, venv import
được dubcore) và mỗi giờ xoá file nghe thử quá 24 giờ (ADR 0869).

- Mỗi khâu là một tiến trình con `<venv>/bin/python -m dubcore.run <khâu> --job-dir ... --profile ...
  --progress-fd N` (lệnh từ `dubcore.core.registry.stage_command` theo options của job). stdout, stderr vào
  `logs/{khâu}.log`; tiến độ đi trên pipe riêng, gộp còn tối đa 2 stage.progress mỗi giây (ADR 0860).
- Cờ `cancel:{job_id}` kiểm mỗi giây: SIGTERM cả nhóm tiến trình, sau 3 giây SIGKILL. Timeout khâu là số nhỏ
  hơn giữa `timeout_s` của khâu trong configs/pipeline.yaml và 3 × độ dài video + 600 giây (STAGE_TIMEOUT, ADR
  0869). Thoát mã 10 (OOM) lần đầu thì chạy lại với `--oom-level 1`.
- Task lẻ (retranslate, shorten, address_suggest, synthesize, preview) ở hàng gpu_interactive, gom cùng job và
  action vào một tiến trình con (preview không gắn job: gom theo adapter); kết quả giao
  `orchestrator.on_task_finished` (ADR 0867). Callback của orchestrator được gọi lại khi CSDL lỗi tạm thời.
- `DUB_TRACE=1`: bọc mỗi tiến trình con bằng viztracer, file ở `/data/traces/jobs/{job_id}/{khâu}.json`.
- `GPU_MODE=batch`: khâu GPU chạy ở Colab/Kaggle qua `GET /internal/jobs/{id}/bundle` và
  `POST /internal/jobs/{id}/results` (ADR 0644, 0865).
- Test tích hợp `tests/test_worker_integration.py` khởi một worker thật (pool solo) và chạy trọn job profile dev.

## CSDL

- `app/db/models.py`: đủ 23 bảng; enum là TEXT + CHECK có tên, giá trị lấy từ `app/core/enums.py` (ADR 0200).
  Cột bổ sung so với kế hoạch: ADR 0201. Hằng `ALL_TABLES`, `APPEND_ONLY_TABLES`.
- Transaction: endpoint dùng `DbSession` và tự `db.commit()`; script và worker dùng `with session_scope() as
  db:` (tự commit). `run_after_commit(db, fn)` chạy fn sau khi commit (rollback thì bỏ).
- Khoá hàng: `lock_job`, `lock_user`, `lock_order`, `get_for_update(db, Model, pk)` (SELECT ... FOR NO KEY
  UPDATE, đọc lại bản mới nhất; vẫn tuần tự hoá mọi transaction cùng khoá dòng đó nhưng không chặn việc thêm
  dòng con có khoá ngoại tới nó, ví dụ job_events; `key_update=True` khi sắp xoá dòng). Thứ tự khoá cố định:
  jobs rồi users (rồi orders, credit_holds).
- Chỉ orchestrator đổi `jobs.status`; chỉ CreditService ghi `credit_ledger`, `credit_holds`, `users.balance`.
- JSONB không tự theo dõi sửa tại chỗ: gán lại cả object hoặc `flag_modified(obj, "options")`.
- Mapping tên của API sang cột: `pricing_settings.new_voice_policy` full/half/free ứng với `extra_version`
  same_as_new/half_price/free; `rerender_free` true/false ứng với `rerun_edited` free/full_price;
  `credit_expiry` NULL/12/6 ứng với none/12_months/6_months; `version` của cài đặt là `pricing_settings.id`.
- Migration mới: `alembic revision -m "..."` (đặt số tiếp theo, ví dụ `0004_...`). Bảng mới tự có SELECT,
  INSERT, UPDATE, DELETE cho `dub_app` (ALTER DEFAULT PRIVILEGES ở 0001); bảng chỉ thêm dòng phải REVOKE
  UPDATE, DELETE, TRUNCATE và gắn trigger `forbid_update_delete()` như 0002. Giá trị enum ghi cứng trong
  migration; nhớ cập nhật models.py để `test_models_match_migrated_schema` vẫn xanh.

## Test

`tests/conftest.py`:
- CSDL `dub_test` được dựng lại từ đầu mỗi phiên (DROP SCHEMA, `alembic upgrade head` bằng role chủ), app nối
  bằng `dub_app`. Khoá tư vấn giữ suốt phiên: hai lần chạy pytest cùng lúc sẽ chờ nhau.
- `db_reset` (kéo theo bởi `db`, `client`, `make_*`): CSDL sạch cho mỗi test (DELETE mọi bảng, nạp lại tài
  khoản hệ thống và cài đặt giá mặc định; không dùng TRUNCATE vì rất chậm trên ổ HDD).
- `redis_client`: Redis DB 15 đã FLUSHDB. `data_dir`: DUB_DATA_DIR tạm riêng từng test (tự động).
- `app`, `client` (TestClient chạy lifespan, gửi sẵn `Origin: http://testserver` để qua kiểm Origin).
- `make_user(email=None, role=..., status=..., balance=...) -> Account`, `make_admin() -> Account` (có
  `totp_secret`), `login_user(client, account)`, `login_admin(client, account)` (ký cookie trực tiếp, không cần
  endpoint đăng nhập), `api_key_headers`, `make_job(owner, status=..., stages={...}) -> job_id` (dòng jobs + 7
  khâu + thư mục job, input và job.json tối thiểu), `fake_clock` (đồng hồ giả của `app.core.timeutil`:
  cookie, giới hạn tần suất, TOTP, heartbeat), `owner_engine` (role chủ).
- Mật khẩu trong test băm argon2id tham số rẻ; tham số thật (t=6, m=64 MiB, p=4) kiểm ở
  `test_production_password_parameters`.
