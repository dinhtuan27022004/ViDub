# 0724. Tham số cpu_threads cho qwen25_hf, nllb200, mms_tts_vie khi chạy CPU

- Trạng thái: chấp nhận (12/10/2026)
- Phạm vi: dubcore/dubcore/adapters/translate/{qwen25_hf,nllb200}.py, dubcore/dubcore/adapters/tts/mms_tts_vie.py,
  configs/pipeline.yaml (profiles.cpu_debug.stages.translate, profiles.cpu_debug.stages.tts)

## Bối cảnh

Mặc định torch dùng số luồng bằng số lõi (20 trên máy dev). Khi nhiều tiến trình cùng chạy trên CPU (worker chạy
khâu khác, bộ kiểm thử, máy dùng chung), mỗi tiến trình lại mở 20 luồng OpenMP và các luồng chờ nhau. Đo trên máy
dev lúc load average khoảng 85: nllb200 dịch 6 câu của `clip_30s_en.mp4` mất 14 phút với số luồng mặc định, chỉ 21,5
giây với 4 luồng (cùng câu, cùng máy, cùng lúc). mms_tts_vie sinh 6 câu (9 lần gọi model) mất 8 phút 46 giây.
qwen25_gguf đã có `n_threads` (tham số của llama.cpp); ba adapter torch chưa có cách nào giới hạn.

## Quyết định

- Thêm tham số tuỳ chọn `cpu_threads` (số nguyên ≥ 1, mặc định không đặt = mặc định của torch) cho qwen25_hf,
  nllb200, mms_tts_vie. Khi adapter chạy trên CPU và có `cpu_threads`, `load()` gọi `torch.set_num_threads`
  (mỗi khâu là một tiến trình riêng nên không ảnh hưởng khâu khác). Trên GPU tham số không có tác dụng.
- Profile cpu_debug đặt `cpu_threads: 4` cho translate (nllb200) và tts (mms_tts_vie): profile này dùng để thử
  luồng trên máy không GPU, nơi các khâu và test hay chạy song song. Preset của profile GPU không đặt.
- Test model thật của ba adapter chạy với `cpu_threads: 4`.

## Hệ quả

- Máy CPU riêng, không chạy song song, có thể bỏ tham số để torch dùng hết lõi.
- Không đổi kết quả dịch hay âm thanh (chỉ đổi số luồng tính toán).
