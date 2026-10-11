# 0402. Phiên bản thư viện dùng chung giữa các venv

- Trạng thái: chấp nhận
- Phạm vi: envs/{demucs,speech,llm,gguf,f5tts,indextts,xtts,bench}/requirements.*

## Bối cảnh

Kế hoạch chỉ ghim vài gói (f5-tts==1.1.22, transformers==4.52.1 của IndexTTS, fork TTS 0.1.1); phần còn lại
không ghi phiên bản. Đến 10/2026 PyPI đã có transformers 5.x, huggingface-hub 2.x, setuptools 84; để resolver tự
chọn thì các venv lệch nhánh API và có lỗi khi chạy (đã gặp khi dựng):

- f5tts: resolver lùi `datasets` về 2.14.4 (bản không có cận trên) nên `f5_tts.infer.utils_infer` hỏng vì
  pyarrow mới không còn `PyExtensionType`.
- setuptools >= 81 bỏ `pkg_resources`, trong khi unbabel-comet, torchmetrics 0.10, onnxruntime, jieba,
  cn2an... vẫn import nó; triton kéo setuptools mới nhất nếu không ghim.

## Quyết định

- Mỗi venv có `requirements.in` (phụ thuộc trực tiếp, ghim ==) và `requirements.txt` sinh bằng
  `uv pip compile` (khoá đầy đủ, Python 3.11, nền tảng x86_64-manylinux_2_28, index PyTorch cu128 với
  `--index-strategy unsafe-best-match`). `scripts/build_envs.sh --lock <env>` sinh lại khoá.
- torch 2.8.0+cu128 và torchaudio 2.8.0+cu128 ở mọi venv có torch (gguf không cần torch); torchcodec 0.7.0 ở
  speech và f5tts.
- transformers 4.57.6 + huggingface-hub 0.36.2 (bản cuối nhánh 4) cho speech, llm, f5tts, bench; indextts giữ
  4.52.1 của upstream; xtts dùng 4.49.0 (xem 0405). Cùng nhánh 4 để adapter viết một kiểu API.
- f5tts ghim datasets 4.8.5. setuptools 80.9.0 ở mọi venv có torch. numpy 2.2.6 (bench và xtts 1.26.4).
- Lõi dubcore (pyyaml, numpy, soundfile, jsonschema) ghim trong mọi khoá; `uv pip install -e dubcore` không đổi
  gói nào.

## Hệ quả

- transformers 4.57.6: `VitsModel.forward` CHƯA có tham số `speaking_rate`; adapter mms_tts_vie phải đặt
  `model.speaking_rate` trước khi gọi (đã thử: 1,25 làm câu 2,90 s còn 2,50 s). `torch_dtype` đã bị báo cũ,
  dùng `dtype`.
- `uv pip install -r` không gỡ gói đã bị bỏ khỏi khoá; khi bỏ gói thì xoá `$DUB_VENVS_DIR/<env>` rồi dựng lại.
- Nâng phiên bản: sửa `requirements.in`, chạy `--lock`, dựng lại và chạy `--check` cùng smoke test ở
  docs/dev/envs.md.
