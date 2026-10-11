# 0193. Chuẩn hoá độ to tuyến tính thật sự; không để lại file .part khi huỷ

- Trạng thái: chấp nhận
- Phạm vi: dubcore.mix.loudness, dubcore.core.audio_utils, dubcore.audio.separate, dubcore.audio.refs,
  dubcore.adapters.extract.ffmpeg_extract, dubcore.adapters.mix.ffmpeg_mix

## Bối cảnh

ADR 0157 chuẩn hoá hai lượt với loudnorm linear=true và LRA 11. ffmpeg chỉ chạy tuyến tính khi measured_LRA <= LRA
đích (và true peak cho phép); bản trộn của job_min (clip 30 s, nhạc nền và lời thưa) có LRA 14,3 LU nên loudnorm âm
thầm chuyển sang chế độ động: ra -16,9 LUFS thay vì -16,0, dải động bị nén. Mục [Tiến trình con] đòi huỷ không để
lại file tạm; SIGTERM của runner thành SystemExit, nhưng vài chỗ ghi file chỉ dọn .part khi ffmpeg lỗi, không dọn
khi bị ngắt ngay sau lúc ghi xong mà chưa đổi tên: write_wav, resample_wav, fit_stem (lượt ffmpeg cuối),
cut_and_concat, ffmpeg_extract (đổi tên hai file và ảnh đại diện), ffmpeg_mix (file của từng câu trong mix/clips).

## Quyết định

- Lượt 2 của chuẩn hoá đặt LRA đích bằng max(LRA cấu hình, LRA đo được + 0,01), tối đa 50: chuẩn hoá chỉ cộng một
  hệ số khuếch đại; chỉ khi true peak không cho phép thì loudnorm mới chuyển chế độ động.
- Mọi chỗ ghi .part nói trên đưa cả bước đổi tên vào khối try và dọn .part với mọi ngoại lệ (kể cả SystemExit).
- Test: dubcore/tests/contract/test_contract_stage_rules.py ngắt đúng lúc file tạm vừa ghi xong (giả lập SIGTERM)
  cho từng chỗ ghi; tests/test_e2e_dev_pipeline.py huỷ giữa khâu extract, separate, mix của job 3 phút.

## Hệ quả

- job_min và E2E đo -16,0 LUFS, true peak dưới -1 dBTP. Thư mục mix/clips có thể còn file .wav tạm khi huỷ giữa
  chừng (không phải .part); lượt mix sau xoá cả thư mục.
