# 0192. clone_per_line với adapter không clone; lỗi ngôn ngữ có mã ở align giả và ChatTranslator

- Trạng thái: chấp nhận
- Phạm vi: dubcore.tts.stage, dubcore.tts.refs, dubcore.adapters.mock.align, dubcore.translate.llm

## Bối cảnh

Mục [TTS] của "Kiểm thử chung" và ADR 0176: "mms_tts_vie khai báo clone_per_line=False và job chọn chế độ này với
nó bị từ chối bằng INVALID_ADAPTER_PARAMS". Khâu tts chỉ kiểm khi adapter có clone=true, còn choose_ref trả về
ngay với adapter không clone, nên mms_tts_vie lặng lẽ nhận nhân vật clone_per_line. Mục [Mọi adapter] đòi "ngôn
ngữ không có trong languages báo LANGUAGE_NOT_SUPPORTED": adapter align giả bỏ qua tham số language, ChatTranslator
(lớp cha của qwen25_hf, qwen25_gguf) không kiểm src_lang (chỉ khâu translate kiểm trước khi nạp).

## Quyết định

- Khâu tts luôn gọi require_voice_support trước khi nạp model (mọi adapter), và choose_ref kiểm clone_per_line cả
  với adapter không clone; tác vụ synthesize vì thế báo segment_failed (adapter_code INVALID_ADAPTER_PARAMS) cho
  câu của nhân vật đó, câu khác vẫn sinh.
- MockAligner.align báo LANGUAGE_NOT_SUPPORTED khi language không thuộc capabilities.languages.
- ChatTranslator.translate báo AdapterError LANGUAGE_NOT_SUPPORTED khi src_lang không thuộc capabilities.languages
  (suggest_address và shorten không đổi: address_suggest có thể nhận "auto").

## Hệ quả

- Adapter dịch LLM viết trên ChatTranslator tự qua mục lỗi ngôn ngữ của bộ kiểm thử chung. Hành vi của khâu
  translate không đổi (khâu vẫn kiểm trước khi nạp).
