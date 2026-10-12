# 0500. Khâu dịch dùng LLM qua API (OpenRouter, xAI) làm mặc định

- Trạng thái: chấp nhận (yêu cầu của nhóm, 11/10/2026)
- Phạm vi: dubcore/dubcore/adapters/translate/llm_api.py, configs/pipeline.yaml (stages.translate, presets.translate)

## Bối cảnh

Kế hoạch chọn Qwen2.5-7B-Instruct NF4 chạy cục bộ (qwen25_hf). Nhóm quyết định dùng LLM qua API để có bản dịch tốt
hơn, không tốn VRAM và không phải tải 15 GB model.

## Quyết định

- Thêm adapter `llm_api` (venv core, chỉ cần httpx) gọi `/chat/completions` chuẩn OpenAI. Kế thừa ChatTranslator
  nên dùng chung prompt theo ma trận xưng hô, hậu kiểm address_mismatch, rút gọn và address_suggest.
- `stages.translate` mặc định là `llm_api` với cổng xah (`https://api.xah.io/v1`, model
  `dungcsnd113/gemini-flash-3.8`, đổi bằng XAH_MODEL). Preset: `xah`, `openrouter` (OPENROUTER_MODEL), `xai` (XAI_MODEL), `qwen25_hf` (Qwen cục bộ, giữ oom_fallback sang GGUF), `nllb200`.
- Khoá API nằm trong `.env` (XAH_API_KEY, OPENROUTER_API_KEY, XAI_API_KEY), không commit; thiếu khoá thì MODEL_LOAD_FAILED.
- Lỗi 429/5xx/mạng được thử lại tối đa 4 lần, lùi theo luỹ thừa; 401/403 báo ngay.

## Hệ quả

- Khâu dịch và tác vụ lẻ không còn chiếm GPU; thời gian nạp model gần như bằng 0.
- Nội dung phụ đề được gửi tới nhà cung cấp API. Máy demo cần Internet; không có mạng thì chọn preset qwen25_hf.
- Metric dịch (BLEU, chrF++, COMET, xưng hô) đo cho cả llm_api và qwen25_hf để so sánh trong báo cáo.
