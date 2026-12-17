# 0190. Bộ kiểm thử chung cho mọi adapter: ba tầng, chọn adapter, job_min dựng lúc chạy

- Trạng thái: chấp nhận
- Phạm vi: dubcore/tests/contract (conftest.py, contract_support.py, test_contract_*.py)

## Bối cảnh

Mục "Kiểm thử chung cho mọi adapter" đòi cùng một bộ test chạy cho mọi adapter, kể cả adapter thật viết sau,
nhưng mỗi adapter thật chỉ import được thư viện của nó trong venv riêng (f5tts, speech, llm...) còn venv core
không có torch. Kế hoạch gọi `--job-dir tests/fixtures/job_min` như một thư mục có sẵn, ghi "Clip tiếng Pháp"
(fixture có tiếng Nhật, xem tests/fixtures/media/LICENSES.md), "Nhãn đổi về SPK_0..n theo thứ tự xuất hiện"
(ADR 0154 chọn theo tổng thời lượng nói), và không nói adapter giả (mock) xử lý clip chỉ có nhạc hay clip ngoại ngữ
thế nào.

## Quyết định

- Danh sách adapter lấy từ `registry.MANIFEST`; khối YAML để chạy là khối đầu tiên chọn tới adapter theo thứ tự
  profile: `--contract-profile`, nếu không thì dev cho adapter venv core, gpu12 khi có CUDA hoặc cpu_debug khi
  không có cho adapter thật; mọi cách chọn (preset, `diarize.enabled=false`, oom_fallback, bước con asr.align)
  đều được dò.
- Ba tầng. Tĩnh (import nhẹ trong tiến trình sạch của venv đang chạy và của venv core, đăng ký, capabilities, mọi
  khối YAML, tham số sai, mã lỗi đã ánh xạ, mục capabilities của API): mọi adapter có module, ở mọi venv. Trong
  tiến trình (vòng đời, lỗi có mã, hành vi theo Protocol, núm thời lượng, VRAM): adapter venv core và adapter của
  venv đang chạy pytest. Tiến trình con (`<python của venv adapter> -m dubcore.run` như runner): adapter venv core,
  adapter của venv đang chạy, và mọi adapter chọn bằng `--adapter` (chạy được cả từ venv core vì dùng python của
  venv adapter). Adapter thật mang dấu `@pytest.mark.model`; thiếu model, thiếu venv hay thiếu CUDA thì bỏ qua
  kèm lý do và lệnh cần chạy.
- Chọn adapter: `--adapter KHÂU.TÊN` (lặp lại hoặc ngăn bằng dấu phẩy) hoặc biến `DUB_CONTRACT_ADAPTER`; thêm
  `--contract-profile`, `--contract-lang en|zh`, `--system-csv FILE` (ghi thời gian nạp, đỉnh VRAM NVML và torch);
  `DUB_CONTRACT_NO_GPU=1` bỏ qua adapter cần CUDA. Tuỳ chọn chỉ nhận khi conftest của tests/contract được nạp lúc
  khởi động (`pytest dubcore/tests/contract ...`); chạy từ chỗ khác thì dùng biến môi trường.
- job_min không là thư mục cố định: mỗi phiên dựng một lần (khoảng 3 giây) từ tests/fixtures/media/clip_30s_<lang>.mp4
  bằng chính dubcore.run trong tiến trình với profile dev (extract, separate, address_suggest, translate, tts,
  mix); câu thoại và người nói lấy từ ground truth của clip (như ASR và diarize hoàn hảo) để adapter thật nhận lời
  nói thật và mẫu giọng có ref_text đúng. Bản chụp trước mỗi khâu, thêm "awaiting_speakers" và "done".
- Adapter giả không "nghe" được nội dung: bảng `HINTS` (chỉ có `asr.mock`) thay clip chỉ có nhạc bằng clip lặng và
  cho mock "nhận ra" tiếng Nhật bằng tham số `language`; adapter thật chạy đúng fixture của kế hoạch. Clip tiếng
  Nhật thay clip tiếng Pháp. Lời nói FLEURS được đưa đỉnh về -6 dBFS trước khi dùng (en_5s.wav của fixture có đỉnh
  -48 dBFS).
- Ngưỡng tự đặt: load() lần hai dưới max(0,25 s, 10 % lần nạp đầu) là không nạp lại; dịch theo ma trận đạt khi ít
  nhất 80 % câu có ngôi thứ hai dùng đúng từ gọi (adapter LLM không tất định; khâu có lượt dịch lại nhắc rõ); mẫu
  giọng 3–10 s (±0,05) theo mục [diarize]; nhãn SPK_n theo tổng thời lượng nói giảm dần (ADR 0154); độ to đo bằng
  máy đo ebur128 của ffmpeg (ADR 0191).

## Hệ quả

- Adapter mới chỉ cần có trong MANIFEST và YAML là được kiểm, không sửa test. Venv adapter cần pytest (không có
  trong envs/<env>/requirements.txt hiện tại) để chạy tầng trong tiến trình trong venv đó; tầng tiến trình con
  chạy được từ venv core.
- Kết quả VRAM chỉ đo được trên máy có GPU rảnh; trên máy dev các test này bỏ qua.
