# 0403. llama-cpp-python dựng từ mã nguồn với CUDA của máy, dự phòng bản CPU

- Trạng thái: chấp nhận
- Phạm vi: envs/gguf, scripts/build_envs.sh, adapter translate.qwen25_gguf

## Bối cảnh

Kế hoạch ghi "llama-cpp-python build CUDA". PyPI chỉ có sdist; bánh xe CUDA dựng sẵn của dự án không có
kiến trúc sm_120 (RTX 5070 Ti). Máy dev có hai bộ CUDA: `/usr/local/cuda-12.6` (nvcc 12.6 chưa biết
compute_120) và `/usr/local/cuda` = 13.2 (có compute_120, thư viện libcudart.so.13/libcublas.so.13 đã có
trong ldconfig). Driver 580 chạy được CUDA 13.x.

## Quyết định

- `envs/gguf/requirements.txt` chỉ khoá phụ thuộc chạy (numpy, jinja2, diskcache, typing-extensions, lõi
  dubcore); KHÔNG có torch.
- `build_envs.sh gguf` dựng `llama-cpp-python==0.3.36` từ mã nguồn:
  `CMAKE_ARGS="-DGGML_CUDA=on -DCMAKE_CUDA_ARCHITECTURES=<arch> -DCMAKE_CUDA_COMPILER=<nvcc>"`, với nvcc
  lấy theo DUB_NVCC, CUDACXX, `/usr/local/cuda/bin/nvcc`, rồi PATH; kiến trúc từ DUB_CUDA_ARCHS hoặc
  `nvidia-smi --query-gpu=compute_cap` (12.0 → 120). Chỉ bật CUDA khi `nvcc --list-gpu-arch` có kiến trúc đó;
  không thì dựng CPU (`-DGGML_CUDA=off`). DUB_GGUF_CUDA=1 bắt buộc CUDA, =0 ép CPU. Dấu
  `.dub-llama-cpp.stamp` ghi phiên bản + cờ để không dựng lại.

## Hệ quả

- Trên máy dev: bản CUDA 13.2 cho sm_120 dựng trong 2 phút 40 giây; `llama_supports_gpu_offload()` = True;
  Qwen2.5-0.5B-Instruct GGUF Q4_K_M chạy cả `n_gpu_layers=0` (CPU) và `-1` (GPU).
- Thư viện liên kết `libcudart.so.13`, `libcublas.so.13` qua ldconfig của `/usr/local/cuda`. Image
  worker-gpu phải có CUDA toolkit hỗ trợ GPU đích (>= 12.8 cho sm_120) lúc dựng và runtime CUDA tương ứng lúc
  chạy; dựng image không có GPU thì đặt DUB_CUDA_ARCHS (ví dụ "75;86;89;120").
- dubcore.run không nên đòi torch trong venv gguf (số `torch.cuda.max_memory_reserved()` không có nghĩa với
  llama.cpp; VRAM đo bằng NVML ở runner).
