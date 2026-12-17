# 0157. Hạ nhạc nền, chuẩn hoá độ to, ghép video và thư mục tạm của mix

- Trạng thái: chấp nhận
- Phạm vi: dubcore.adapters.mix.ffmpeg_mix, dubcore.mix.loudness, dubcore.mix.render

## Bối cảnh

Kế hoạch đòi hạ nhạc nền đúng ducking_db (-12 dB) bằng sidechaincompress, chuẩn hoá -16 LUFS bằng loudnorm (mục
09 khuyên chạy hai lượt nếu một lượt lệch quá 1 LU), copy luồng hình. sidechaincompress không có tham số "mức hạ
tối đa"; webm VP8 không đưa thẳng vào MP4 được; MixInput của code khung không có chỗ cho thư mục tạm mix/.

## Quyết định

- Ducking: sidechaincompress (threshold -60 dBFS, ratio 20, attack 20 ms, release 250 ms, knee 1) với tham số
  `mix = (1 - 10^(ducking_db/20)) / (1 - 0,01)` để mức hạ bị chặn quanh ducking_db; mức sidechain chuẩn về
  -20 dBFS bằng level_sc theo mức trung bình của giọng. Đo được -12,0 ± 0,5 dB khi có lời, 0 dB khi không có lời.
  `ducking: none` hoặc ducking_db = 0 thì giữ nguyên nhạc nền.
- Chuẩn hoá hai lượt: lượt 1 đo bằng ebur128=peak=true (I, ngưỡng cổng, LRA, true peak; nhanh hơn lượt phân
  tích của loudnorm khoảng 5 lần), lượt 2 là loudnorm với measured_* và linear=true (I = loudnorm_i,
  TP = loudnorm_tp, LRA 11; không thoả điều kiện tuyến tính thì loudnorm tự chuyển chế độ động). Cả hai lượt dựng
  lại đồ thị trộn giọng + nhạc nền thay vì ghi bản trộn trung gian. Bản trộn gần như lặng thì không chuẩn hoá.
  vi_audio.wav là 44,1 kHz stereo PCM16. outputs.loudness_lufs là số đo lại bằng ebur128 trên file đã ghi.
- Video: copy luồng hình + AAC (audio_bitrate) + `+faststart`; copy thất bại (ví dụ VP8) thì mã hoá lại bằng
  fallback_video_codec (libx264, veryfast, crf 20); burn_subtitles=true thì render_subtitles ra mix/subtitles.srt
  và mã hoá lại với filter subtitles (libass). Timeline dài đúng luồng hình (không có hình thì bằng nhạc nền).
- `dubcore.mix.render.RenderInput(MixInput)` thêm work_dir (mix/ của job), duration và kế hoạch từng câu;
  adapter đọc bằng getattr nên vẫn nhận MixInput thường (khi đó dùng thư mục tạm riêng và xoá khi xong). Trong mix/
  chỉ giữ vi_voice.wav và bgm_ducked.wav (file tạm khác bị xoá ngay).

## Hệ quả

- Bản mix đo được -16 ± 0,3 LUFS và true peak ≤ -1 dBTP trên media thử. Video tổng hợp 10 phút, 157 câu: mix mất
  khoảng 22 giây trên CPU máy dev (RTF 0,037, dưới đề xuất 0,05). mix/ tốn khoảng 200 MB cho video 10 phút tới
  khi dọn dẹp.
