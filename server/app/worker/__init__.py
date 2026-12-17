"""Worker Celery của ViDub (Thiết kế hệ thống, Worker CPU, Worker GPU và runner).

- `app.worker.celery_app`: ứng dụng Celery, ba hàng đợi cpu, gpu, gpu_interactive trên Redis.
- `app.worker.tasks`: task Celery `run_stage`, `run_single_tasks` và hàm đẩy task (`enqueue_stage`,
  `enqueue_single_tasks`) cho orchestrator và API.
- `app.worker.runner`: StageRunner (tiến trình con dubcore.run, tiến độ, heartbeat, VRAM, OOM, huỷ, timeout),
  SingleTaskRunner, reconcile lúc khởi động, heartbeat và capabilities trong Redis.
- `app.worker.signals`: nối tín hiệu khởi động và dừng của worker với runner (heartbeat, reconcile,
  capabilities, đối soát credit, dọn file nghe thử).
- `app.worker.maintenance`: việc nền ngoài khâu (đối soát sổ credit lúc khởi động, xoá file nghe thử quá
  24 giờ).
- `app.worker.__main__`: CLI `python -m app.worker --queues ...` bọc `celery worker`.
- `app.worker.batch`: chế độ zip theo lô (bundle, results) cho router internal.

Chạy (máy dev, sau `source scripts/dev-env.sh`, trong thư mục server):
    python -m app.worker --queues gpu_interactive,gpu    # worker GPU: -c 1, prefetch 1, node gpu@<máy>
    python -m app.worker --queues cpu                    # worker CPU: -c 2, prefetch 1, node cpu@<máy>
tương đương:
    celery -A app.worker.celery_app worker -Q gpu_interactive,gpu -c 1 --prefetch-multiplier 1 -n gpu@%h
    celery -A app.worker.celery_app worker -Q cpu -c 2 --prefetch-multiplier 1 -n cpu@%h
"""

from __future__ import annotations
