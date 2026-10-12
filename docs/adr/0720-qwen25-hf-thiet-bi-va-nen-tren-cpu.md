# 0720. qwen25_hf: chọn thiết bị tự động, không nén NF4 khi chạy CPU, kiểm bằng Qwen2.5-1.5B

- Trạng thái: chấp nhận (11/10/2026)
- Phạm vi: dubcore/dubcore/adapters/translate/qwen25_hf.py, configs/pipeline.yaml (presets.translate.qwen25_hf)

## Bối cảnh

Kế hoạch ghi qwen25_hf "cần GPU", nạp Qwen2.5-7B-Instruct với BitsAndBytesConfig NF4 (double quant, compute fp16).
Khối YAML không có tham số `device`, còn profile cpu_debug có `device: cpu` ở mức profile (không truyền vào params).
Đo trên máy dev: bitsandbytes 0.50.2 chạy được NF4 trên CPU nhưng Qwen2.5-0.5B sinh 30 token mất hơn 2 phút (kể cả
nạp), chậm khoảng 100 lần so với không nén. Bản 7B chưa tải (15,2 GB, mục `later` của models.lock.yaml).

## Quyết định

- Thêm tham số `device` (auto | cuda | cuda:N | cpu, mặc định auto: cuda khi torch thấy GPU) và `dtype`
  (auto | float16 | bfloat16 | float32; auto = fp16 trên GPU, fp32 trên CPU). `quant` nhận nf4 (mặc định), int8, none.
- Trên GPU: NF4 đúng tham số kế hoạch (double quant, compute fp16 khi dtype auto). `dtype` đặt rõ (ví dụ bfloat16)
  thì cũng là `bnb_4bit_compute_dtype` (đo với 1.5B trên RTX 5070 Ti: fp16 và bf16 cho bản dịch tương đương). Trên CPU: bỏ nén, ghi cảnh báo trong log (quant chỉ có tác dụng trên GPU).
  Đặt `device: cuda` mà không có CUDA thì MODEL_LOAD_FAILED.
- Sinh câu: `apply_chat_template(..., add_generation_prompt=True)`, `generate` với temperature của YAML, top_p 0,8,
  top_k 20, repetition_penalty 1,05 (giá trị generation_config của Qwen2.5); `torch.manual_seed(seed)` trước mỗi lời
  gọi (seed 1234) để chạy lại cùng job ra cùng bản dịch.
- Capabilities: needs_gpu = (device khác cpu), vram_gb 6,0 (ước tính của kế hoạch cho 7B NF4, chưa đo).
- Kiểm thử: model 7B chưa có, nên test model thật và bộ kiểm thử chung chạy với Qwen2.5-1.5B-Instruct (CPU) bằng
  một thư mục model tạm `.cache/translate-local/data/models` trong đó `Qwen2.5-7B-Instruct` là symlink tới bản 1.5B
  (đặt DUB_DATA_DIR khi chạy pytest), không sửa YAML.

- `cpu_threads` (docs/adr/0724): giới hạn số luồng torch khi chạy CPU.

## Số đo (12/10/2026, Qwen2.5-1.5B-Instruct thay cho 7B, 6 câu của clip_30s_en)

- GPU NF4 (compute fp16): VRAM theo nvidia-smi 1,8 GB cả tiến trình, đỉnh torch 1,44 GB; dịch lô 6 câu 6 s sau khi
  nạp. GPU fp16 không nén: đỉnh torch 2,96 GB, 1,5 s. CPU fp32 (máy bận, load ~85): nạp 1,5 phút, dịch 40 phút.
- Chất lượng của 1.5B kém và NF4 làm kém thêm: câu 1 bị thay bằng câu của ví dụ mẫu trong prompt ("Where have you
  been all night?" -> "Tôi đã ở đây suốt đêm") ở cả NF4 lẫn fp16; NF4 1.5B có lần thiếu 5/6 câu rồi trả từng từ.
  Đây là giới hạn của model nhỏ, không phải của adapter; phải đo lại với 7B NF4 trước khi kết luận.

## Bộ kiểm thử chung trên GPU (12/10/2026, Qwen2.5-1.5B-Instruct NF4 thay cho 7B, profile gpu12, preset qwen25_hf)

`DUB_DATA_DIR=.cache/translate-local/data15`: 76 qua, 1 bỏ qua, 4 hỏng. Ba phép thử hỏng vì chất lượng model 1.5B
(`test_translate_generic`: TRANSLATION_FAILED một câu tiếng Trung; `test_translate_follows_address_matrix`: 2/5
câu đúng từ gọi; `test_address_suggester`: rút gọn làm mất từ gọi). Phép thử thứ tư
(`test_cli_fake_oom_exits_10_then_degraded_rerun_passes`) hỏng do bộ kiểm thử: sau mã thoát 10 nó chạy lại
`--oom-level 1` bằng python của venv llm, trong khi oom_fallback là qwen25_gguf ở venv gguf (không có
llama_cpp). Runner của máy chủ dựng lệnh theo adapter của từng oom_level; bộ kiểm thử cần chọn venv theo adapter
sau khi hạ bậc.

## Hệ quả

- Máy không có GPU vẫn chạy được preset qwen25_hf (rất chậm với 7B, cần khoảng 30 GB RAM fp32); profile cpu_debug
  vẫn dùng nllb200.
- Chất lượng dịch, VRAM và tốc độ của 7B NF4 chưa đo; phải chạy lại bộ kiểm thử chung với model thật khi có GPU
  trống và đã tải model.
