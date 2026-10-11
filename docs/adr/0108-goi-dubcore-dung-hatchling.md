# 0108. Gói dubcore build bằng hatchling

- Trạng thái: chấp nhận
- Phạm vi: dubcore/pyproject.toml, mọi venv cài -e dubcore

## Bối cảnh

Repo có thư mục dự án `dubcore/` chứa gói `dubcore/dubcore/`. Với setuptools, `pip/uv install -e dubcore`
cài một import hook (meta path finder) đứng sau PathFinder. Khi thư mục làm việc là gốc repo, thư mục
`dubcore/` của dự án (không có `__init__.py`) được nhận thành namespace package trước, nên `import dubcore`
ra gói rỗng và `python -m dubcore.run` hỏng nếu runner hay người dùng đứng ở gốc repo.

## Quyết định

Dùng hatchling làm build backend (`packages = ["dubcore"]`). Bản cài -e của hatchling là một file .pth thêm
thư mục `dubcore/` vào sys.path; gói thường (có `__init__.py`) luôn thắng namespace package nên import đúng
từ mọi thư mục làm việc. Lệnh cài giữ nguyên: `VIRTUAL_ENV=<venv> uv pip install -e dubcore`.

## Hệ quả

- uv tải hatchling vào cache khi build (cần mạng hoặc cache có sẵn).
- Không chạy python với thư mục làm việc là `dubcore/dubcore/`: file `dubcore/types.py` (bí danh bắt buộc
  theo conventions) sẽ che module chuẩn `types`.
