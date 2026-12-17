# 0701. Venv speech thêm jieba; pytest cài tay vào venv demucs và speech để chạy kiểm thử chung

- Trạng thái: chấp nhận
- Phạm vi: envs/speech/requirements.in, envs/speech/requirements.txt, envs/demucs/requirements.in

## Bối cảnh

Mục "Giao diện nội bộ" ghi tiếng Trung tách theo từ, không tách được thì theo ký tự. dubcore.audio.words và
adapter whisperx_align dùng jieba nếu có, nhưng venv speech chưa cài jieba nên words của job.json tiếng Trung
luôn theo từng chữ (ref_text, tách câu hai người nói, chọn mẫu giọng đều kém hơn). Bộ kiểm thử chung (ADR 0190)
cần pytest trong venv adapter để chạy tầng trong tiến trình.

## Quyết định

- Thêm `jieba==0.42.1` vào envs/speech/requirements.in, sinh lại khoá bằng `scripts/build_envs.sh --lock speech`
  (uv giữ nguyên mọi phiên bản cũ, chỉ thêm jieba) và dựng lại venv.
- pytest không vào khoá của venv chạy khâu (không cần lúc chạy thật): ghi chú trong requirements.in lệnh
  `uv pip install --python .venvs/<env>/bin/python pytest`.

## Hệ quả

- words tiếng Trung là từ (ví dụ 福克兰 / 群岛 / 的 / 官方 / 货币), mốc từ = mốc chữ đầu đến chữ cuối.
- Image worker-gpu dựng từ cùng requirements.txt nên có jieba; jieba ghi cache từ điển vào TMPDIR lần đầu.
