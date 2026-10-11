# 0409. scripts/build_envs.sh và khoá phụ thuộc envs/<env>/requirements.txt

- Trạng thái: chấp nhận
- Phạm vi: scripts/build_envs.sh, envs/*/requirements.in, envs/*/requirements.txt

## Bối cảnh

Kế hoạch ghi `scripts/make_env.sh <venv>` và khoá `requirements/<venv>.in` → `requirements/<venv>.lock`; quy
ước mục 3 đổi thành `scripts/build_envs.sh <env>` và `envs/<env>/requirements.txt`. Bánh xe torch cu128 nằm ở
index riêng; với chiến lược mặc định của uv (first-index), gói nào có trên index PyTorch (numpy, pillow...) chỉ
được lấy từ đó nên phiên bản ghim có thể không tìm thấy.

## Quyết định

- `envs/<env>/requirements.in`: phụ thuộc trực tiếp, ghim ==, có ghi chú lý do. `requirements.txt`: khoá đầy đủ
  sinh bằng `scripts/build_envs.sh --lock <env>` (uv pip compile, Python 3.11, x86_64-manylinux_2_28,
  `--extra-index-url https://download.pytorch.org/whl/cu128 --index-strategy unsafe-best-match
  --emit-index-url`). Hai file đều commit.
- `scripts/build_envs.sh [--check|--lock] [env...]` (mặc định 8 env ML; `core` khi gọi rõ tên):
  `uv venv --managed-python --python 3.11` (giữ venv có sẵn nếu đúng phiên bản) → `uv pip install -r` khoá →
  bước riêng (llama.cpp cho gguf, gói vendored cho indextts/xtts) → `uv pip install -e dubcore` → kiểm import
  in một dòng JSON (phiên bản, torch.cuda.is_available(), tên GPU, kiến trúc). Mỗi env chạy trong subshell riêng,
  env lỗi không chặn env sau; mã thoát khác 0 nếu có env lỗi. Script tự source scripts/dev-env.sh khi thiếu biến.
- UV_LINK_MODE=hardlink: torch và thư viện nvidia chỉ lưu một lần trong cache uv.

## Hệ quả

- 8 venv + cache uv chiếm khoảng 15 GB thật trên /data_hdd (mỗi venv báo 6,5–8,3 GB nếu đo riêng vì hardlink).
- `uv pip install -r` không gỡ gói thừa: bỏ gói khỏi khoá thì xoá venv rồi dựng lại.
- Image worker-gpu dùng cùng lệnh với DUB_VENVS_DIR=/opt/venvs (cần mạng tới PyPI, index PyTorch, PyPI của
  hatchling; dựng gguf cần CUDA toolkit, xem 0403).
