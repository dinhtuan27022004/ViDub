# 0981. Tốc độ nói tự nhiên của indextts2_vi; tts.speed sau sinh lại mức 1

- Trạng thái: chấp nhận
- Phạm vi: configs/pipeline.yaml (stages.tts.duration, presets.tts, profiles cpu_debug và dev)

## Bối cảnh

Agent IndexTTS đo tốc độ nói tự nhiên của indextts2_vi khoảng 0,27 giây mỗi âm tiết, trong khi
`stages.tts.duration.sec_per_syllable` là 0,22. Ở mức 2 (native), đích thời lượng của câu là
`max(khe, ước lượng / 1,3)`; ước lượng thấp hơn giọng thật nên đích đặt ngắn hơn độ dài tự nhiên và câu bị nén
1,1–1,3 lần kể cả khi khe còn rộng. Các preset khác thừa hưởng khối `duration` của stages.tts nếu không ghi riêng.

Agent đó cũng báo "sau sinh lại (mức 1) tts.speed ghi 1,0 dù lần được chọn dùng speed 1,3".

## Quyết định

- `stages.tts.duration.sec_per_syllable` = 0,27 (khối gốc chính là indextts2_vi). Không tạo preset trùng tên
  indextts2_vi: registry bỏ qua preset trùng adapter gốc để profile `dev` (mock) và `cpu_debug` (mms_tts_vie) không bị
  options.tts.adapter = indextts2_vi (server luôn điền) kéo sang model thật.
- Ghim 0,22 ở preset f5tts_vi, vixtts, mms_tts_vie và ở khối tts của profile `cpu_debug`, `dev`; indextts25_vi (0,24)
  và indextts25_base (0,17) giữ số đã đo (ADR 0733). Kết quả resolve_stage chỉ đổi đúng một chỗ: indextts2_vi ở gpu12,
  gpu24 từ 0,22 lên 0,27.
- Không sửa tts.speed: theo ADR 0176, `tts.speed` là atempo dự kiến cho mix (khâu mix ghi đè bằng atempo thật),
  còn phần tăng tốc đã dùng ở khâu tts nằm ở `tts.pre_speed` = `tts.total_speedup` (1,3 trong ví dụ trên). Ghi speed
  1,3 thì mix nén thêm 1,3 lần, vượt ngân sách chung 1,3.

## Hệ quả

Câu của indextts2_vi ở mức 2 ít bị nén khi khe đủ dài. Test `dubcore/tests/test_core_registry.py`,
`test_core_config.py`, `test_core_duration.py` vẫn đạt.
