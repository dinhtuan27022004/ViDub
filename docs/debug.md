# Gỡ lỗi: viztracer và code2flow

Hai công cụ bổ sung cho nhau (Thiết kế hệ thống: Truy vết bằng viztracer, Sơ đồ gọi hàm bằng code2flow):

| | viztracer | code2flow |
|---|---|---|
| Cách làm | chạy thật, ghi mọi hàm đã đi qua theo thời gian | đọc mã tĩnh, vẽ hàm nào gọi hàm nào |
| Thấy | chỉ nhánh đã chạy, kèm thời gian | mọi nhánh, không có thời gian |
| Dùng khi | tìm khâu hoặc hàm chậm, xem tác vụ lẻ chờ ở đâu | đọc code, đối chiếu flow chart trong kế hoạch với code |
| Kết quả | `$DUB_DATA_DIR/traces/` (không commit, dọn cùng job) | `docs/diagrams/` (commit, vẽ lại khi đổi API) |

Thời gian chính thức của khâu vẫn là `job_stages.elapsed_sec`; trace chỉ để hiểu, không thay metric.

Mọi lệnh dưới đây chạy sau `source scripts/dev-env.sh` (venv core có viztracer và code2flow; Graphviz `dot`
cài ở `.cache/graphviz/bin` và đã có trong PATH, ADR 0501). Trong Docker dùng gói `graphviz` của apt.

## viztracer

### Một khâu

```bash
source scripts/dev-env.sh
viztracer --exclude_files "$DUB_ROOT/.venvs" "$DUB_ROOT/.cache" --max_stack_depth 25 --ignore_c_function \
  -o "$DUB_DATA_DIR/traces/jobs/job_7k2m9qxa/translate.json" \
  -m dubcore.run translate --job-dir "$DUB_DATA_DIR/jobs/job_7k2m9qxa" --profile dev
vizviewer "$DUB_DATA_DIR/traces/jobs/job_7k2m9qxa/translate.json"     # mở trình xem trên http://localhost:9001
```

- Dùng `--exclude_files` thay cho `--include_files dubcore server` của kế hoạch: với viztracer 1.1.1, bộ lọc
  include không khớp khung gọi qua `-m`/runpy và chỉ ghi được 2 bản ghi (ADR 0501).
- `--max_stack_depth 25` và `--ignore_c_function` giữ file nhỏ; không ghi vết bên trong torch (venv của adapter
  nằm trong `--exclude_files`).
- Khâu chạy model thật (profile `cpu_debug`, `gpu12`) phải chạy bằng python của venv adapter
  (`.venvs/<env>/bin/python -m viztracer ...` nếu venv đó có viztracer; nếu không, ghi vết khâu bằng mock ở
  profile `dev` để xem luồng dubcore). Khâu GPU trên máy dev: bọc bằng
  `flock .cache/gpu.lock` và chỉ chạy khi GPU còn trống đủ (`docs/dev/docker.md`).

### Cả một job (runner)

Đặt `DUB_TRACE=1` cho worker: runner bọc mỗi tiến trình con `dubcore.run` bằng viztracer với đúng tham số trên,
mỗi khâu một file `traces/jobs/{job_id}/{stage}.json`. Chỉ bật trên máy dev, không bật ở máy demo.

```bash
DUB_TRACE=1 make dev-host            # hoặc thêm DUB_TRACE=1 vào .env rồi make up
ls "$DUB_DATA_DIR/traces/jobs/"
```

### Từng endpoint (test hợp đồng)

```bash
make trace-api                       # = DUB_TRACE=1 pytest -k contract trong server/, DB test riêng, có khoá file
ls "$DUB_DATA_DIR/traces/api/"       # một file cho mỗi test, ví dụ test_approve_address_matrix.json
```

Fixture `trace_api` trong `server/tests/conftest.py` ghi trace cho từng test khi `DUB_TRACE=1`. Không gắn
viztracer làm middleware trên server thật vì request song song sẽ lẫn vào nhau.

### Đọc trace

- Thanh thời gian ngang: tìm khối rộng nhất trong khâu (ví dụ nạp model, `translate_segments`, `mix_and_render`).
- Ô tìm kiếm của vizviewer: gõ tên hàm (`expand_env`, `speech_span`) để xem số lần gọi và tổng thời gian.
- Tác vụ lẻ (retranslate, shorten, synthesize) chờ ở đâu: so trace của worker với `tasks.created_at`/`started_at`.

## code2flow

### Sơ đồ cho từng endpoint, orchestrator và runner

```bash
make diagrams                         # = cd server && python ../scripts/diagrams.py
python ../scripts/diagrams.py --list  # (trong server/) danh sách endpoint và tên file sẽ vẽ
python ../scripts/diagrams.py --only address-matrix --format png
```

- Mỗi endpoint một sơ đồ `docs/diagrams/api/<method>_<path>.svg`, ví dụ
  `post_jobs_job_id_address_matrix_approve.svg`: đồ thị con quanh hàm xử lý, lên 1 tầng và xuống 2 tầng
  (`--upstream-depth`, `--downstream-depth`).
- `docs/diagrams/orchestrator.svg` và `docs/diagrams/runner.svg` vẽ trọn một file.
- Mã được phân tích một lần cho mọi endpoint (khoảng 30 giây cho 87 endpoint trên máy dev).
- Tên hàm xử lý phải duy nhất trong repo (ví dụ `approve_address_matrix`, không đặt chung là `approve`). Script
  báo lỗi khi hai endpoint trùng tên hàm và cảnh báo khi tên hàm xử lý trùng một hàm khác trong repo.
- code2flow 2.5.1 dừng hẳn khi gặp lời gọi dạng `(a or b)(x)`; script coi các lời gọi đó là không phân giải được
  (như code2flow vẫn làm với `array[2](x)`).

### Vẽ tay

```bash
code2flow server/app/core/orchestrator.py -o docs/diagrams/orchestrator.svg
code2flow server/app dubcore/dubcore --target-function advance_job --upstream-depth 1 --downstream-depth 2 \
  --exclude-namespaces tests --exclude-functions __init__,__repr__ --skip-parse-errors -o /tmp/advance_job.svg
code2flow dubcore/dubcore/core/run.py dubcore/dubcore/core/registry.py -o docs/diagrams/dubcore_run.svg
```

Không chạy cho cả repo vì hình quá rối. Khi `--target-function` báo trùng tên, dùng dạng `file::hàm`
(ví dụ `orchestrator::advance_job`).

### Giới hạn

code2flow không lần theo registry adapter, tiến trình con `dubcore.run`, task Celery hay `getattr`, nên sơ đồ
đứt ở các chỗ đó. Vẽ riêng từng phía (server, dubcore) rồi đối chiếu với flow chart trong kế hoạch; dùng
viztracer để thấy phần chạy thật bên kia ranh giới.

Sơ đồ không vẽ trong CI; vẽ lại khi đổi API hoặc cấu trúc lớn rồi commit cùng thay đổi đó.
