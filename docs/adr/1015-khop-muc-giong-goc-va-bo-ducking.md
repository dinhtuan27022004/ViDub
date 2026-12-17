# 1015. Khớp mức giọng Việt theo giọng gốc từng câu, bỏ hạ nhạc nền cố định, độ to theo bản gốc

- Trạng thái: chấp nhận (25/11/2026, theo kế hoạch sửa chất lượng "Sửa lồng tiếng ViDub" ngày 24/11/2026)
- Phạm vi: dubcore (`mix/level.py`, `mix/render.py`, `mix/plan.py`, `mix/stage.py`, `adapters/mix/ffmpeg_mix.py`,
  `audio/levels.py`, `bench/sync.py`), configs/pipeline.yaml (stages.mix); sửa canon mục 18 (sidechaincompress,
  -16 LUFS) và ADR 0997 (mức của đoạn giữ tiếng gốc)

## Bối cảnh

Đo trên job_jqnqddf3 (phim cổ trang tiếng Trung, 5 phút, 45 câu lồng tiếng):

- Giọng Việt giữ nguyên mức IndexTTS sinh ra. So với giọng gốc cùng câu lệch từ −7,1 đến +8,4 dB (độ lệch chuẩn
  4 dB), chỉ 15/45 câu trong ±2 dB: lời thì thầm thành to, lời quát thành nhỏ.
- Nhạc nền bị hạ cố định −12 dB mỗi khi có giọng Việt. Stem giọng gốc cộng stem nhạc nền chính là bản gốc, nên
  nhạc vốn đã đúng mức so với lời thoại. "Giọng nổi trên nhạc" (trung vị) của bản lồng tiếng là 23,0 dB, bản gốc
  11,2 dB: chênh 11,9 dB, gần đúng bằng mức hạ. Nhạc tụt khi vào thoại, trồi lên khi hết thoại.
- Stem nhạc nền trong và ngoài vùng thoại cùng mức (−29,2 dB): chưa thấy giọng gốc lọt rõ.

## Quyết định

1. **Khớp mức từng câu** (`stages.mix.level_match`, mặc định bật): mức đích là mức có cổng (khối 50 ms, cổng
   −50 dBFS) của stems/vocals.wav trong cửa sổ nói của câu. Câu đo không tin được (dưới 0,3 s qua cổng) dùng trung
   vị của nhân vật. Làm mượt nhẹ theo nhân vật (smooth 0,25), kẹp ±12 dB. Số dB áp bằng `volume` trong chuỗi xử lý
   câu và ghi vào `tts.mix_gain_db`. Mọi mảnh của một câu (ADR 1016) dùng chung một số.
2. **Ducking "auto"** (mặc định mới của `params.ducking`): khâu mix đo độ lọt giọng gốc trong stem nhạc nền theo
   từng câu (dải 300–3400 Hz trong cửa sổ nói trừ quanh câu, `bleed_report`). Chỉ hạ khi trung vị độ lọt vượt
   1 dB, hạ bằng phần vượt, tối đa min(3, |options.mix.ducking_db|) dB. Câu lọt quá 6 dB được liệt kê ở
   `outputs.bleed.flagged`. "sidechaincompress" (−12 dB cũ) và "none" vẫn dùng được.
3. **Độ to bản xuất theo tiếng gốc** (`stages.mix.loudness_target: source`): đích là độ to tích hợp của
   audio/source_44k.wav, kẹp [−30, −10] LUFS, áp tuyến tính hai lượt như cũ. `fixed` dùng `loudnorm_i` (−16 LUFS,
   canon mục 18) khi cần xuất cho nền tảng. Số thực dùng ghi ở `outputs.loudness_target`.
4. **Đoạn giữ tiếng gốc** phát ở mức gốc (`keep_original_match_level: false`), vì giọng Việt đã cùng thang với
   giọng gốc.
5. **Lệnh đo** `python -m dubcore.bench sync --job-dir …` (venv core) xuất các chỉ số của kế hoạch: trùng tiếng,
   giọng Việt lúc diễn viên im, chỗ dứt, mức trong ±2 dB, giọng nổi trên nhạc, câu không lời bị đọc bằng TTS, và
   độ đúng người nói theo từ khi có nhãn tay (`--labels`, mẫu ghi bằng `--write-label-template`).

## Hệ quả

- Chạy lại riêng khâu mix trên bản sao job_jqnqddf3 (khoảng 30 s): 42/45 câu trong ±2 dB (độ lệch chuẩn 1,07 dB),
  chênh "giọng nổi trên nhạc" so với bản gốc còn 0,28 dB, ducking auto đo độ lọt −1,8 dB nên không hạ nhạc.
- EQ và vang của ADR 1018 đổi mức chung (giọng nữ SPK_2: EQ −2,7 dB, vang −1,5 dB). Khâu mix cho tối đa 3 file tts
  của mỗi nhân vật qua chuỗi filter, đo độ đổi mức (`chain_level_delta`) rồi trừ vào số dB khớp mức. Chạy cả
  pipeline (diarize → mix): 47/47 câu dài từ 0,5 s trong ±2 dB (độ lệch chuẩn 0,43 dB), "giọng nổi trên nhạc" lệch
  bản gốc −0,65 dB, độ to bản xuất −17,1 LUFS bằng tiếng gốc.
- Lệnh đo bỏ câu dưới 0,5 s khỏi thống kê mức, vì mức giọng gốc trong cửa sổ 0,1–0,3 s không tin được. Lệnh đo có
  thêm `coverage_in_segments`: stem giọng còn khoảng 20–28 s tiếng thở, tiếng hét, tiếng đám đông không thuộc câu
  nào, giọng Việt không phủ được phần đó.
- Job cũ chỉ cần chạy lại khâu mix, không phải sinh lại giọng.
- Test hợp đồng và e2e đo độ to theo `outputs.loudness_target` thay cho −16 cố định.
