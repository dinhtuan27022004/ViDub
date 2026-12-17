# 0992. TTS mặc định chuyển sang indextts25_vi (Run 3)

- Trạng thái: chấp nhận (12/10/2026, theo yêu cầu chạy web bằng model thật)
- Phạm vi: configs/pipeline.yaml (stages.tts, presets.tts, bench.suites.tts)

## Bối cảnh

Kế hoạch đặt indextts2_vi (dinhthuan) làm baseline GĐ1 và đổi sang bản fine-tune của nhóm ở GĐ3 nếu qua cổng kiểm
tra "WER dưới 15%". Run 3 (bước 40k, ADR 0407) đo trên 180 câu test zero-shot: CER 4,3%, WER 9,5%, độ giống giọng
ECAPA 0,762 (cao nhất), giữ cảm xúc khi câu mẫu tiếng Anh 72% (cao nhất). Lồng tiếng thật hai clip mẫu qua pipeline:
CER 4,6% (en, dòng lệnh) và 4,3% (zh, qua web).

## Quyết định

- `stages.tts` dùng adapter indextts25_vi với checkpoint chính `models/indextts25_vi/ckpt_main`,
  `duration.sec_per_syllable` 0,24.
- indextts2_vi chuyển thành preset (giữ `sec_per_syllable` 0,27 của ADR 0981). Bỏ preset indextts25_vi trùng tên
  khối gốc, để job mặc định (`options.tts.adapter = indextts25_vi`) không kéo profile dev/cpu_debug sang model thật.
- Bộ benchmark tts thêm indextts25_vi vào đầu danh sách.

## Hệ quả

- Web (không gửi adapter) lồng bằng Run 3 ở profile gpu12/gpu24; VRAM đỉnh khoảng 7,6 GB (fp32), nạp model khoảng
  84 giây từ HDD.
- dinhthuan vẫn chọn được bằng `options.tts.adapter = indextts2_vi` hoặc `--tts indextts2_vi`.
