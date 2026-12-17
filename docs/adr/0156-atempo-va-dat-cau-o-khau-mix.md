# 0156. Atempo, chỗ đặt câu, phần dư và các trường khâu mix ghi

- Trạng thái: chấp nhận
- Phạm vi: dubcore.mix.plan, dubcore.mix.render, dubcore.mix.stage, dubcore.adapters.mix.ffmpeg_mix

## Bối cảnh

Kế hoạch có ba công thức atempo (code khung: min(ngân sách / max(1, pre_speedup), max(1, d/t)); Giao diện nội bộ:
min(max_atempo, max_total_speedup / pre_speed, max(1, d/t)); Quy ước chung: min(max_atempo, max(1, d/t))), ba
nơi ghi hệ số đã áp (tts.speed, tts.mix_atempo, tts.meta.atempo), hai nguồn phần tăng tốc của khâu tts
(tts.total_speedup, tts.pre_speed) và không nói câu được đặt theo mép file hay theo chỗ có tiếng.

## Quyết định

- `atempo = min(max_atempo, max_total_speedup / max(1, pre_speedup), max(1, duration / target))`, làm tròn
  XUỐNG 4 chữ số (như post_stretch, ADR 0107) và không nhỏ hơn 1; duration đo bằng speech_span(top_db=40) trên
  file tts; pre_speedup đọc tts.total_speedup, rồi tts.meta.total_speedup, rồi tts.pre_speed, mặc định 1.
  max_total_speedup lấy từ stages.tts.duration của cấu hình (theo profile, mặc định 1,3).
- Câu đặt sao cho chỗ bắt đầu có tiếng rơi đúng start (giữ tối đa 50 ms đệm trước); câu ngắn hơn khe được đệm
  lặng; câu vượt ngân sách lấn sang sau, câu tràn quá cuối video bị cắt.
- Câu chồng nhau xếp vào các làn không chồng nhau (tham lam theo start, số làn tối thiểu), mỗi làn ghi tuần tự,
  các làn trộn bằng amix normalize=0: hai người nói cùng lúc được trộn chồng, không ép tuần tự, và nhanh hơn
  nhiều so với amix hàng trăm đầu vào adelay.
- Khâu mix ghi atempo vào cả ba chỗ `tts.speed`, `tts.mix_atempo`, `tts.meta.atempo`; `tts.overflow_sec` là phần
  còn dài hơn khe; `flags.too_long=true` khi phần dư vượt `tolerance × khe` của stages.tts.duration (mặc định 5 %,
  cùng ngưỡng với meta.too_long của DurationController), không xoá cờ do khâu khác đặt. `outputs.overflow` liệt kê
  mọi câu còn dư (làm tròn 10 ms, cho chỉ số over_max_atempo).
- outputs gồm run_no, tts_adapter (adapter chiếm đa số trong segments[].tts.adapter, không có thì
  options.tts.adapter), video (null nếu không có hình), dubbed_audio, loudness_lufs (đo lại), applied_speed,
  overflow.

## Hệ quả

- Mọi câu thoả tts.total_speedup × mix_atempo ≤ max_total_speedup (kiểm bằng 3.000 tổ hợp ngẫu nhiên).
