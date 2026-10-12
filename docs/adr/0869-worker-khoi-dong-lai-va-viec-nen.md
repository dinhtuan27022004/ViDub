# 0869. Worker khởi động lại, việc nền (đối soát credit, file nghe thử 24 giờ) và gọi lại orchestrator

- Trạng thái: chấp nhận
- Phạm vi: server/app/worker/signals.py, server/app/worker/runner.py, server/app/worker/maintenance.py,
  server/app/worker/__main__.py, server/app/core/cleanup.py, server/app/routers/internal.py

## Bối cảnh

Kế hoạch ghi: reconcile lúc worker khởi động (khâu running mất heartbeat quá 30 giây: lần đầu đẩy lại, lần hai
WORKER_LOST), không dùng Celery beat; `python -m app.billing.reconcile --check|--fix` "chạy lúc worker khởi
động"; file nghe thử `.wav` và `.json` "tự xoá sau 24 giờ"; "runner gom mọi preview đang chờ cùng adapter vào
một file task". Kế hoạch không nói:

- worker khởi động lại nhanh (docker restart, máy dev Ctrl-C rồi chạy lại) trong vòng 30 giây sau heartbeat cuối
  của khâu đang chạy: reconcile lúc khởi động bỏ qua khâu đó (heartbeat còn mới) và sau đó không còn ai chạy nó,
  job kẹt ở running;
- máy dev chạy một tiến trình nghe cả ba hàng (`--queues cpu,gpu_interactive,gpu`): chỉ ghi heartbeat
  worker:gpu:status nên /health báo cpu_worker offline, và khâu extract, mix mất heartbeat không được reconcile;
- ai xoá file nghe thử, và callback của orchestrator lỗi tạm thời (deadlock, chờ khoá) thì sao.

## Quyết định

- Loại worker theo hàng đợi: `VIDUB_WORKER_QUEUES` (CLI và `celeryd_init` ghi) cho `worker_kinds()`; tiến trình
  nghe cả hàng GPU lẫn hàng cpu là cả hai loại: một HeartbeatThread cho mỗi loại, reconcile cho mỗi loại.
- worker_ready (chạy trước khi worker lấy task đầu tiên): heartbeat, `reconcile_on_startup` từng loại, đối soát
  credit, worker GPU ghi capabilities và chạy luồng xoá file nghe thử, cuối cùng `reconcile_after_restart`: còn
  khâu running thuộc hàng của mình mà heartbeat chưa quá 30 giây thì chờ tới khi quá hạn (tối đa 32 giây) rồi
  reconcile lại. Mỗi loại chỉ một tiến trình nhận khâu (pipeline một job running, worker GPU concurrency 1) nên
  khâu đó là của lần chạy trước; khâu có heartbeat được làm mới trong lúc chờ không bị đụng tới. Vì chưa nhận
  task nào, việc orchestrator.reconcile đặt mọi task lẻ running thành WORKER_LOST vẫn đúng. Worker tắt trong lúc
  chờ (worker_shutting_down) thì bỏ bước này.
- Heartbeat mang `boot_id` (mã ngẫu nhiên mỗi lần khởi động, đặt ở `VIDUB_WORKER_BOOT`, tiến trình con của pool
  kế thừa). HeartbeatThread chỉ giữ current_job_id, current_stage, current_adapter của bản ghi cùng boot_id, nên
  sau khi khởi động lại trang Hệ thống không hiện việc của lần trước.
- Đối soát credit lúc khởi động: `app.credits.reconcile.check` (chỉ đọc), mỗi sai lệch một dòng log WARNING kèm
  gợi ý `python -m app.billing.reconcile --fix`; không tự sửa.
- File nghe thử: `app.core.cleanup.sweep_preview_files` xoá theo mtime cũ hơn 24 giờ mọi file thường trong
  `/data/voices/tmp/` (file nghe thử theo voice_id, file task, log, file tải lên dở) và chỉ `{task_id}.wav`,
  `{task_id}.json` trong `/data/jobs/{job_id}/tts/tmp/` (bản sinh lần 1 của mức 1 giữ lại). Worker GPU chạy lúc
  khởi động rồi mỗi giờ (luồng nền, không Celery beat). CSDL không đổi: task vẫn done, GET /tasks/{id}/audio trả
  404 OUTPUT_NOT_FOUND khi file đã bị dọn.
- Callback của orchestrator (on_stage_finished, on_stage_cancelled, on_task_finished) được gọi lại tối đa 4 lần
  (chờ 0,5, 1, 2 giây) khi CSDL lỗi tạm thời (OperationalError, mất kết nối); các hàm đó idempotent. Khâu chạy
  thành công mà nhập kết quả ném lỗi không lường trước thì runner báo khâu lỗi STAGE_FAILED với
  `details.adapter_code = RUNNER_ERROR` (task lẻ: task failed cùng mã) để job và task không kẹt ở running.
- Preview không gắn job: runner gom mọi preview không gắn job đang queued cùng adapter (params.adapter) vào một
  file task; preview gắn job gom theo job như các task lẻ khác.
- Trong lúc tiến trình con của task lẻ chạy, runner ghi worker:gpu:status mỗi 10 giây với current_job_id (job
  của task, null với preview theo voice_id), current_adapter, current_stage null (không phải khâu).
- DUB_TRACE=1: `--include_files` gồm cả thư mục gói dubcore lẫn gói app của server như kế hoạch
  (`--include_files dubcore server`).
- job_stages.metrics dùng tên của Bộ metric (stages[].metrics): ngoài số tiến trình con báo (load_s...) runner
  ghi `vram_peak_mb` (bằng gpu_peak_mb: đỉnh toàn GPU trừ nền, lấy mẫu 0,5 giây theo Giao diện nội bộ),
  `vram_reserved_mb` (torch.cuda.max_memory_reserved, giữ cả tên cũ `torch_reserved_peak_mb`), `compute_s`
  (elapsed_sec của dòng done trừ load_s khi tiến trình con không tự báo), `oom_level`, `degraded` và
  `downgraded`.
- Ghi tiến độ khoá dòng jobs trước rồi mới cập nhật job_stages (cùng thứ tự với orchestrator và API), chờ khoá
  quá 2 giây thì bỏ lần ghi đó; job không còn running thì không ghi, không phát stage.progress.
- Zip bundle tạm ở `/data/jobs/.bundles/` cũ hơn 6 giờ (client ngắt giữa chừng nên tác vụ nền không xoá được)
  bị xoá ở lần tải bundle sau.
- Selfcheck venv lúc ghi capabilities (`<python> -c "import dubcore.core.registry"`, 60 giây): import lỗi hoặc
  không có python thì available=false; quá thời gian (máy quá tải) thì chưa kết luận, giữ available theo việc
  python của venv có tồn tại, để adapter dựng đủ venv không bị từ chối 422 INVALID_OPTIONS chỉ vì máy chậm.
- Timeout của khâu: code khung ghi STAGE_TIMEOUT là "quá timeout_s của khâu" (timeout_s đặt cho từng khâu trong
  configs/pipeline.yaml, là số đề xuất chỉnh sau khi đo), còn Thiết kế hệ thống ghi "3 lần độ dài video cộng 10
  phút". Runner áp cả hai: giới hạn là số nhỏ hơn giữa `timeout_s` của cấu hình khâu sau khi áp profile, preset
  và oom_fallback (nếu có) và 3 × độ dài video + 600 giây (chưa biết độ dài thì lấy MAX_MEDIA_DURATION_SEC).
  Task lẻ dùng timeout_s của khâu gốc (translate cho retranslate, shorten, address_suggest; tts cho synthesize,
  preview) theo adapter của task. `details.timeout_sec` của lỗi STAGE_TIMEOUT là giới hạn đã áp.

## Hệ quả

- Worker khởi động lại giữa một khâu có thể chậm nhận việc tối đa khoảng 32 giây; job không còn kẹt ở running.
- Chạy nhiều worker cùng loại song song (ngoài thiết kế) vẫn an toàn vì reconcile chỉ xét heartbeat quá hạn.
- `orchestrator.reconcile` không đổi chữ ký; nếu sau này cần reconcile khâu mà không đụng task lẻ, có thể thêm
  tham số cho hàm đó thay cho bước chờ.
