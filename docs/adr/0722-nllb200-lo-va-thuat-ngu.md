# 0722. nllb200: dịch theo lô, thuật ngữ thay trước khi dịch, không có generate

- Trạng thái: chấp nhận (11/10/2026)
- Phạm vi: dubcore/dubcore/adapters/translate/nllb200.py, configs/pipeline.yaml (presets.translate.nllb200,
  profiles.cpu_debug.stages.translate)

## Bối cảnh

Kế hoạch: nllb200 dịch từng câu, không ngữ cảnh, không vi_max_chars, không xưng hô (uses_address=False), "adapter
không có generate thì address_suggest/shorten dùng adapter qwen mặc định". Bộ kiểm thử chung yêu cầu mọi adapter giữ
thuật ngữ glossary (老张 -> Lão Trương), nhưng NLLB không nhận chỉ dẫn. Khối YAML không có device và cỡ lô.

## Quyết định

- Câu được dịch độc lập (không ngữ cảnh) nhưng gộp theo lô `batch_size` câu trong một lần `generate` (xếp theo độ
  dài để ít đệm), tham số `num_beams` 4, `max_length` 256, `forced_bos_token_id` của `vie_Latn`, câu vào cắt ở 512
  token (giới hạn model card). Thêm params `batch_size` (16 ở preset, 8 ở cpu_debug), `device` (auto | cuda | cpu;
  cpu_debug đặt cpu), `dtype` (auto = fp16 trên GPU, fp32 trên CPU).
- Thuật ngữ: thay thuật ngữ nguồn có trong câu bằng bản dịch đã chốt trước khi dịch (dài trước, ngắn sau). NLLB chép
  nguyên tên chữ Latin ("Lão Trương，你好" -> "Lão Trương, ..."). Câu dịch thiếu thuật ngữ hoặc còn chữ Hán thì dịch
  lại riêng (beam 6, no_repeat_ngram_size 3) và dịch câu gốc không thay, giữ bản không còn chữ Hán, có thuật ngữ,
  độ dài gần câu vào nhất.
- Hàm dịch lô nội bộ đặt tên `_generate`, không phải `generate`, để giữ đúng quy ước "nllb200 không có generate".
- Capabilities: uses_context, respects_max_chars, uses_address đều False; needs_gpu False; vram_gb 2,0 khi không ép CPU.

## Hệ quả

- Là mốc so sánh đúng nghĩa: không theo vi_max_chars nên câu dịch có thể dài hơn khe thời gian. Bộ kiểm thử chung
  `test_translate_generic` hiện đòi 90 % câu vừa vi_max_chars × 1,2 với mọi adapter, mâu thuẫn với
  respects_max_chars=False của kế hoạch; đề nghị chủ bộ kiểm thử chỉ áp điều này khi respects_max_chars=True.

## Số đo (12/10/2026, CPU, profile cpu_debug, `cpu_threads: 4`)

Chạy thật bằng `dubcore.run` (venv llm, `CUDA_VISIBLE_DEVICES` rỗng) trên lời gốc của `clip_30s_en.mp4` và
`clip_30s_zh.mp4` (6 câu mỗi clip), so với câu tiếng Việt FLEURS cùng `fleurs_id` (sacrebleu, venv bench):

| Clip | BLEU | chrF++ | Thời gian khâu translate |
|---|---|---|---|
| en | 38,2 | 57,7 | 229 s (máy load ~30; 21,5 s khi chạy riêng, xem docs/adr/0724) |
| zh | 6,7 | 31,0 | 341 s |

Tiếng Trung kém rõ: tên riêng phiên âm sai ("Schengen" -> "SHANGHAN"), câu FLEURS Trung dịch thoáng hơn bản Việt.

## Tác vụ shorten và address_suggest khi máy chủ chỉ có nllb200

Profile cpu_debug dùng nllb200 làm khối translate mặc định, nên `stages_default.translate` cũng là nllb200:
không có adapter qwen nào để mượn. address_suggest khi đó chạy bằng luật (summary `rules_only: true`), còn
shorten báo STAGE_FAILED, adapter_code SHORTEN_UNSUPPORTED (đúng `_shorten` của dubcore.translate.stage, vì
nllb200 không cài AddressSuggester và respects_max_chars=False). Bộ kiểm thử chung
`test_cli_translate_tasks` gọi shorten với mọi adapter dịch nên hỏng với nllb200 ở profile cpu_debug; với
profile gpu12 (mặc định máy chủ là llm_api) shorten mượn adapter mặc định theo `_suggester` (chưa chạy được bộ
kiểm thử ở profile này vì bộ kiểm thử đòi CUDA cho preset nllb200 ở gpu12 và GPU đang bận). Đề nghị chủ bộ kiểm thử bỏ qua bước
shorten khi adapter không phải AddressSuggester và mặc định máy chủ trùng adapter.
