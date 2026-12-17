# 0170. Giao diện adapter dịch: giữ Protocol của code khung, thêm ngữ cảnh lô qua `context=`

- Trạng thái: chấp nhận
- Phạm vi: dubcore.translate.api, dubcore.translate.llm, dubcore.translate.core, adapter dịch (qwen25_hf,
  qwen25_gguf, nllb200, mock)

## Bối cảnh

Kế hoạch có hai bản giao diện dịch khác nhau. Code khung (`dubcore.core.interfaces`, ưu tiên cao hơn theo
docs/dev/conventions.md) có `Translator.translate(items, src_lang, glossary, progress)` với TranslateItem
dataclass (id số, max_chars, speaker, addressee, address_term, self_term), glossary là cặp (src, vi), và
`AddressSuggester` (suggest_address, shorten). Mục "Giao diện nội bộ" của Hợp đồng API lại ghi
`translate(items, context, source_lang, glossary, names)` với TranslateItem TypedDict, AddressCtx và
`generate(prompt)`. Code khung không có chỗ truyền câu ngữ cảnh trước/sau, tên nhân vật, gợi ý của người dùng
hay lời nhắc dịch lại khi lệch xưng hô, trong khi khâu dịch theo lô 8 câu kèm 3 câu ngữ cảnh.

## Quyết định

- Adapter cài đúng Protocol của code khung. `dubcore.translate.api` re-export Translator, AddressSuggester,
  TranslateItem và thêm: `AddressCtx` (TypedDict như Hợp đồng API; nhân vật ghi nhãn SPK_n của job.json, khoá
  là "id" số của câu, tra được cả "seg_00012"), `build_address_ctx(job)`, `ContextLine`, `TranslateContext`.
- Phần mở rộng đi bằng tham số từ khoá `context: TranslateContext` của translate, shorten và suggest_address,
  chỉ truyền khi `capabilities.uses_context` là True. TranslateContext gồm before/after (câu ngữ cảnh kèm vi
  đã có), names, speakers (tên, giới tính đoán, quan hệ), hint, strict_address (nhắc rõ từ gọi và tự xưng),
  window (address_suggest), notes (yêu cầu thêm, ví dụ dịch ngắn hơn), glossary (cho shorten).
- Adapter LLM kế thừa `dubcore.translate.llm.ChatTranslator` và chỉ cài `chat(messages, max_new_tokens,
  temperature)`; lớp cha cài translate, shorten, suggest_address và `generate` của Hợp đồng API, dùng prompt và
  cách đọc câu trả lời của `dubcore.translate.prompts` (JSON `{"12": "..."}` kèm một ví dụ hỏi đáp trong prompt
  hệ thống; đọc chịu lỗi cả rào ```json, mảng `[{"12": ...}, {"13": ...}]`, dạng dòng; hỏi lại một lần câu
  thiếu rồi dịch riêng từng câu; câu rỗng, còn chữ Hán hoặc chép lại phần mô tả của prompt ("(tự xưng: tôi)",
  "Tối đa 43 ký tự") bị coi là thiếu; vẫn hỏng thì StageError STAGE_FAILED, adapter_code TRANSLATION_FAILED).
  `chat_capabilities()` đặt uses_context, uses_address, respects_max_chars. Các cách đọc chịu lỗi này rút ra từ
  lần chạy thử thật với Qwen2.5-1.5B-Instruct trên CPU.
- "Adapter không có generate thì dùng qwen25_hf mặc định" được hiểu là: adapter không cài AddressSuggester
  thì address_suggest/shorten dùng khối `cfg["stages_default"]["translate"]`.
- AddressSuggestion của mục Giao diện nội bộ (có cells) là TypedDict `AddressSuggestionDict`, để không trùng
  tên dataclass AddressSuggestion mà adapter trả theo code khung.

## Hệ quả

- nllb200 (uses_context=False) nhận đúng lời gọi của code khung; hậu kiểm xưng hô vẫn chạy và gắn cờ.
- Người viết qwen25_hf/qwen25_gguf phải khai báo `uses_context=True` và nhận `context=` (có sẵn khi kế thừa
  ChatTranslator).
