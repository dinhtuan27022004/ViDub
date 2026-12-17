# 0501. viztracer dùng --exclude_files; graphviz cài vào .cache/graphviz

- Trạng thái: chấp nhận (11/10/2026)
- Phạm vi: runner (DUB_TRACE=1), Makefile trace-api, scripts/diagrams.py, docs/debug.md

## Bối cảnh

Kế hoạch (mục Truy vết bằng viztracer) ghi `--include_files dubcore server`. Với viztracer 1.1.1, lệnh
`viztracer --include_files <đường dẫn dubcore> -m dubcore.run mix ...` chỉ ghi 2 bản ghi (metadata), dù dùng đường
dẫn tương đối hay tuyệt đối và max_stack_depth 40: bộ lọc include không khớp khung gọi qua `-m`/runpy.
Máy dev không có graphviz hệ thống (không có sudo) nên code2flow không xuất được SVG.

## Quyết định

- Ghi vết bằng bộ lọc loại trừ: `viztracer --exclude_files <repo>/.venvs <repo>/.cache --max_stack_depth 25
  --ignore_c_function -o <file> -m dubcore.run <khâu> ...` (đã thử: khâu mix profile dev ra 5937 bản ghi, chỉ mã
  dubcore và thư viện chuẩn). Runner bọc tiến trình con khi DUB_TRACE=1 theo đúng lệnh này, với --exclude_files là
  thư mục venv của adapter và thư mục Python của uv.
- viztracer và code2flow cài vào venv core; graphviz (dot 14.1) cài bằng conda vào `.cache/graphviz`, đã thêm vào
  PATH trong scripts/dev-env.sh. Trong Docker dùng gói graphviz của apt.
- Ví dụ sơ đồ: `code2flow dubcore/dubcore/core/run.py dubcore/dubcore/core/registry.py -o docs/diagrams/dubcore_run.svg`.

## Hệ quả

- File trace lớn hơn một chút vì có thư viện chuẩn; mở bằng `vizviewer <file>`.
- Lần ghi vết đầu tiên cho thấy `dubcore.core.config.expand_env` được gọi rất nhiều lần mỗi lần nạp cấu hình:
  ứng viên tối ưu nhỏ.
