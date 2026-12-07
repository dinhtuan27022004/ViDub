# 1018. Khớp màu tiếng và độ vang của giọng Việt theo nhân vật

- Trạng thái: chấp nhận (25/11/2026, giai đoạn 4 của kế hoạch sửa chất lượng ngày 24/11/2026)
- Phạm vi: dubcore (`mix/tone.py`, `mix/render.py`, `mix/plan.py`, `adapters/mix/ffmpeg_mix.py`), configs
  (stages.mix.tone)

## Bối cảnh

Giọng TTS khô, đọc như trong phòng thu và chỉ có băng tần 24 kHz, nên đặt cạnh nhạc nền của cảnh dễ nghe "tách" ra
khỏi phim. Mức đã khớp ở ADR 1015, còn màu tiếng và độ vang thì chưa.

## Quyết định

1. **EQ theo phổ trung bình dài hạn**: mỗi nhân vật lấy phổ 10 dải log (80 Hz – 11 kHz) của giọng gốc (tối đa 90 s
   lời trong cửa sổ nói các câu đã lồng tiếng) trừ phổ giọng TTS các câu đó. Bỏ phần chênh trung bình của dải giữa
   300–3000 Hz (mức chung do ADR 1015 lo), làm mượt ba dải kề, kẹp ±6 dB, bỏ dải lệch dưới 0,5 dB. Mỗi dải là một
   `equalizer` rộng 1 octave. Nhân vật có dưới 4 s lời gốc thì không chỉnh.
2. **Vang**: đuôi tiếng của giọng gốc 0,05–0,25 s sau chỗ câu dứt, so với mức lời. Chỉ đo ở câu có ít nhất 0,4 s
   lặng phía sau, lấy trung vị của nhân vật. Đuôi −35 dB coi là khô, −12 dB là vang rõ. Lượng vang tối đa 0,25, dưới
   0,05 thì không thêm. Vang là `aecho` ba tiếng dội 23/37/53 ms (cảm giác phòng nhỏ, không thành tiếng vọng). Lệch
   so với kế hoạch: không dùng reverb tích chập (afir), vì cần thêm luồng đáp ứng xung cho mỗi câu trong đồ thị ffmpeg.
3. **Bù dải cao**: `aexciter` (thêm hài âm trên 7,5 kHz) có sẵn nhưng mặc định tắt (`tone.exciter`) cho tới khi nghe
   A/B.
4. Filter của nhân vật gắn vào mọi câu của nhân vật đó (`ClipPlan.filters`), sau volume, trước atempo.

## Hệ quả

- Trên job_jqnqddf3: 7–9 dải EQ mỗi nhân vật; nhân vật có đuôi vang dài nhận vang 0,25. EQ và vang đổi mức chung
  tới −4 dB, nên khâu mix đo độ đổi đó và bù vào số dB khớp mức (ADR 1015).
- Bản nghe A/B: /data2t/ViDub/data/eval/ab/job_jqnqddf3/ (1_ban_cu, 2_ban_moi_co_mau_tieng,
  3_ban_moi_tat_mau_tieng).
- Chưa có số đo nghe (MOS). Cần nghe A/B trên ba clip (cổ trang tiếng Trung, phim hiện đại tiếng Anh, hoạt hình)
  bằng trang khảo sát MOS trước khi bật exciter hoặc nới max_wet. Tắt toàn bộ bằng `stages.mix.tone.enabled: false`.
