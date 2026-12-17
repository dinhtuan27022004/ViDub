# 0721. qwen25_gguf: nạp file GGUF tách đôi, kiểm đủ các phần, đánh giá lại prompt mỗi lần gọi

- Trạng thái: chấp nhận (11/10/2026, cập nhật số đo 12/10/2026)
- Phạm vi: dubcore/dubcore/adapters/translate/qwen25_gguf.py, configs/pipeline.yaml (oom_fallback của preset qwen25_hf)

## Bối cảnh

Kế hoạch ghi "nạp file tách đôi bằng cách trỏ vào phần 00001: chưa kiểm chứng". llama-cpp-python 0.3.36 giữ lại
phần prompt đã đánh giá của lần gọi trước (prefix cache): lời gọi sau chỉ đánh giá phần khác, logits lệch nhỏ, nên
cùng prompt cùng seed vẫn ra câu khác (đo được với Qwen2.5-0.5B ở temperature 0,3).

## Quyết định

- Kiểm chứng: dựng `llama-gguf-split` từ mã nguồn llama.cpp đi kèm llama-cpp-python 0.3.36 (bản CPU, trong
  `.cache/translate-local/src`), tách Qwen2.5-0.5B-Instruct Q4_K_M thành
  `qwen2.5-7b-instruct-q4_k_m-0000{1,2}-of-00002.gguf`; `Llama(model_path=<phần 00001>)` nạp đủ 291 tensor của
  hai phần và dịch được. Cách trỏ vào phần 00001 của kế hoạch là đúng.
- Trước khi gọi llama.cpp, adapter suy tên mọi phần từ mẫu `-NNNNN-of-MMMMM.gguf`, kiểm từng phần tồn tại và có
  magic `GGUF`; thiếu hoặc hỏng thì MODEL_LOAD_FAILED liệt kê file thiếu. Model không có chat template trong
  metadata cũng MODEL_LOAD_FAILED.
- Mỗi lần `chat()` gọi `Llama.reset()` rồi `create_chat_completion(..., seed=seed)`: cả prompt được đánh giá lại,
  chạy lại tái lập được. Chi phí: đánh giá lại phần hệ thống của prompt (vài trăm token) mỗi lô.
- Prompt vượt n_ctx (ValueError của llama-cpp-python) báo StageError STAGE_FAILED, adapter_code CONTEXT_OVERFLOW.
- needs_gpu = False (chạy được trên CPU với n_gpu_layers=0), vram_gb 6,0 khi n_gpu_layers khác 0 (ước tính).
- Không truyền `chat_format`: llama-cpp-python lấy chat template Jinja trong metadata GGUF (handler
  `chat_template.default`, đúng ChatML của Qwen2.5 như tokenizer của bản HF).

## Kiểm chứng (12/10/2026, CPU: GPU đang bị dịch vụ khác dùng, bản 7B chưa tải)

Hai bản thay thế, đặt dưới đúng tên file của bản 7B trong thư mục model tạm (`DUB_DATA_DIR`):
`.cache/translate-local/data` (Qwen2.5-0.5B-Instruct Q4_K_M tải sẵn, tự tách đôi) và `.cache/translate-local/data15`
(Qwen2.5-1.5B-Instruct chuyển sang GGUF bằng `convert_hf_to_gguf.py`, nén Q4_K_M bằng `llama-quantize`, tách bằng
`llama-gguf-split --split --split-max-size 800M`: phần 1 có 265 tensor 802 MB, phần 2 có 73 tensor 184 MB). Cả hai
nạp đủ tensor khi trỏ vào phần 00001. Bộ kiểm thử chung chạy với `CUDA_VISIBLE_DEVICES= DUB_CONTRACT_NO_GPU=1`
(profile cpu_debug, llama.cpp chạy CPU):

- Mọi phép thử cơ chế qua với cả hai bản: chạy như runner và chạy lại cho cùng job.json, SIGTERM dừng trong 5 giây,
  giả OOM thoát 10 rồi chạy lại qua, từ chối khi ma trận chưa duyệt, address_suggest/retranslate/shorten qua
  dubcore.run, vòng đời load/unload, checkpoint thiếu hoặc hỏng ra MODEL_LOAD_FAILED, ngôn ngữ lạ ra
  LANGUAGE_NOT_SUPPORTED, prompt mang dòng xưng hô, AddressSuggester.
- Phép thử phụ thuộc chất lượng model hỏng với model nhỏ: 0.5B chỉ 2/5 câu dùng đúng từ gọi
  (`test_translate_follows_address_matrix`, ngưỡng 80 %); 1.5B có 5/6 câu tiếng Anh vừa vi_max_chars × 1,2
  (`test_translate_generic`, ngưỡng 90 %) và để nguyên chữ Hán một câu tiếng Trung qua mọi lần hỏi lại (khâu báo
  STAGE_FAILED, adapter_code TRANSLATION_FAILED, đúng hợp đồng). Ở temperature 0 bản 1.5B chép nguyên câu Trung.
  Đây là giới hạn của model 0.5B/1.5B với prompt tiếng Việt, không phải của adapter; phải chạy lại với bản 7B.
- Chạy thật trên `clip_30s_en.mp4` (lời gốc và người nói theo ground truth; address_suggest rồi translate bằng
  dubcore.run --oom-level 1, venv gguf): 1.5B nạp 1,1 s, address_suggest 54 s, translate 59 s cho 6 câu (máy load
  khoảng 30); BLEU 19,6, chrF++ 36,2 so với câu tiếng Việt FLEURS cùng fleurs_id; 4/6 câu được dịch, 2 câu bị chép
  nguyên tiếng Anh. `clip_30s_zh.mp4` với 1.5B: TRANSLATION_FAILED ở câu 1. 0.5B: BLEU 0,3 (en) và 0,5 (zh), mọi
  câu là lời mô tả người nói bị chép lại ("Tôi là nhân vật 1, tôi").

## Hệ quả

- oom_fallback của qwen25_hf sang GGUF chạy được khi đã tải đủ hai phần của bản 7B. VRAM và chất lượng của bản 7B
  chưa đo.
- Kế hoạch ghi GGUF "cũng dùng khi bitsandbytes lỗi", nhưng không có đường tự động: bitsandbytes lỗi lúc nạp là
  MODEL_LOAD_FAILED (mã thoát 11), còn runner chỉ hạ bậc (--oom-level 1, sang qwen25_gguf) khi mã thoát 10 (OOM).
  Adapter không giả làm OOM để kích hạ bậc. Khi bitsandbytes hỏng, người vận hành chạy lại khâu bằng
  `<venv gguf>/bin/python -m dubcore.run translate --job-dir ... --profile ... --oom-level 1` cho tới khi sửa venv
  llm.
