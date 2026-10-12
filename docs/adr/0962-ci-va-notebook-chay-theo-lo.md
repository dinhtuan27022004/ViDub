# 0962. CI GitHub Actions và notebook chạy theo lô

- Trạng thái: chấp nhận
- Phạm vi: .github/workflows/ci.yml, .github/pull_request_template.md, notebooks/colab_batch_runner.ipynb

## Bối cảnh

Kế hoạch liệt kê việc CI phải làm (ruff, eslint, tsc, pytest profile dev, contract test OpenAPI với schema.d.ts,
fixture job.json, adapter mock, build image api và web, test credit rồi `reconcile --check`, test quyền của mọi
route) và việc notebook Colab phải làm (dựng venv uv, model trên Drive, bundle, chạy khâu GPU liên tiếp, gửi kết
quả), nhưng không ghi cách chia job CI, CSDL test, hay cách notebook biết bắt đầu từ khâu nào. `job.json` không
mang trạng thái từng khâu.

## Quyết định

CI:
- Năm job song song: lint (ruff, shellcheck, `docker compose config` mọi tổ hợp, notebook đọc được), dubcore,
  server (dịch vụ postgres 16 và redis 7 của GitHub Actions, tạo role `dub_app` và CSDL `dub_test` như máy dev, rồi
  `pytest` và `reconcile --check` trên CSDL test), web (sinh lại `schema.d.ts` bằng `npm run gen:api -- --strict`
  rồi `git diff --exit-code`, typecheck, lint, vitest, build), images (dựng `docker/api.Dockerfile` và
  `docker/web.Dockerfile`, không đẩy; kiểm image api không có torch).
- Venv core dựng bằng chính `scripts/build_envs.sh core` (uv, khoá `envs/core/requirements.txt`), không dựng venv
  model, `HF_HUB_OFFLINE=1`; test có đánh dấu `model` bị bỏ.
- Mẫu PR là checklist nghiệm thu trỏ tới `docs/acceptance/` (ADR 0963).

Notebook:
- Khâu bắt đầu suy từ nội dung bundle theo đúng điều kiện `app.worker.batch` dùng khi nhận kết quả: separate cần
  `stems/vocals.wav` và `stems/bgm.wav`; asr cần chữ ở mọi câu; diarize cần `speakers` và nhân vật ở mọi câu;
  translate cần `vi` ở mọi câu; tts cần file audio của mọi câu. `START_STAGE` chọn tay khi rerun một khâu đã có
  kết quả cũ.
- Dừng sau diarize (video chờ xác nhận nhân vật) và sau translate (chờ duyệt phụ đề), hoặc theo `STOP_AFTER`.
- Lệnh của từng khâu và venv cần dựng lấy từ `dubcore.core.registry.stage_command` với `options` của job, nên chọn
  đúng adapter như runner; hết VRAM (mã thoát 10) thì chạy lại một lần với `--oom-level 1`.
- `voices/` của bundle chép sang `$DUB_DATA_DIR/voices` vì dubcore lấy `paths.voices_dir` từ cấu hình, không từ
  `job.json`.
- Model ở `DRIVE_ROOT/models` (symlink thành `$DUB_DATA_DIR/models`), tải và kiểm bằng
  `scripts/fetch_models.py --profile <profile> --all` rồi `--check`. Khoá lấy từ Secrets của Colab hoặc Kaggle.
- Bundle và kết quả đi qua API bằng `X-API-Key`, hoặc qua Drive (`BUNDLE_SOURCE`, `RESULT_TARGET` = drive) khi
  Colab không tới được máy chủ.

## Hệ quả

CI không cần GPU hay model. Notebook chạy được trên Colab và Kaggle, nhưng tác vụ lẻ (dịch lại, nghe thử) vẫn không
chạy ở chế độ batch như kế hoạch ghi.
