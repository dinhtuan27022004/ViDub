# 0991. httpx trong venv llm và gguf cho adapter dịch qua API

- Trạng thái: chấp nhận
- Phạm vi: envs/llm/requirements.{in,txt}, envs/gguf/requirements.{in,txt}

## Bối cảnh

Contract test `test_cli_translate_tasks[translate.nllb200]` (venv llm) thất bại: job dùng nllb200 chạy
`address_suggest`, nllb200 không phải AddressSuggester nên khâu lùi về adapter dịch mặc định của máy chủ
(`stages_default.translate`, ADR 0500: `llm_api`). `llm_api` khai báo venv core và theo docs/dev/conventions.md mục 3
"adapter thuộc venv core chạy ở mọi venv có dubcore", nhưng nó cần `httpx`, mà venv llm và gguf không có:
`MODEL_LOAD_FAILED: llm_api: ModuleNotFoundError: No module named 'httpx'`, mã thoát 11. Trên web, bấm "Tiếp tục" ở
Thông tin nhân vật của một video chọn nllb200 sẽ hỏng y như vậy (cả "Rút gọn giúp tôi").

## Quyết định

Ghim `httpx==0.28.1` (cùng bản với venv core) vào `envs/llm` và `envs/gguf` (requirements.in và khoá
requirements.txt), và cài vào hai venv đã dựng trên máy dev. Đây là hai venv chạy khâu translate và tác vụ lẻ của
nó; các venv khác không chạy translate.

## Hệ quả

`address_suggest` và `shorten` của job nllb200 gọi được LLM qua API trong venv llm. Dựng lại venv bằng
`scripts/build_envs.sh llm gguf` giữ được thay đổi.
