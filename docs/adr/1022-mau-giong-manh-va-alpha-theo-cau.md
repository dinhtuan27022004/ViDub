# 1022. Mẫu giọng mạnh theo nhân vật, mẫu cảm xúc cho câu ngắn và alpha cảm xúc theo câu

- Trạng thái: chấp nhận (25/11/2026). Bật mẫu giọng mạnh và nới cửa sổ câu ngắn; alpha theo câu có sẵn nhưng tắt
- Sửa bởi: ADR 1039 (thêm mẫu giọng nhỏ cho câu nói khẽ)
- Phạm vi: dubcore (`tts/intensity.py` mới, `tts/emotion.py`, `tts/stage.py`), configs (stages.tts.emotion),
  schemas (segmentTts.emotion.intensity, intense_ref)
- Nối tiếp: ADR 1020 (mẫu cảm xúc theo câu)

## Bối cảnh

ADR 1020 gửi đoạn giọng gốc của câu làm `emo_audio_prompt` với alpha cố định 0,7. Cao độ và độ to của giọng Việt
đã bám theo diễn viên, nhưng còn ba chỗ yếu:

- Độ gắng giọng gần như không bám (tương quan 0,08): diễn viên quát thì giọng Việt to và cao hơn nhưng chất giọng
  vẫn là giọng thường.
- Độ giống giọng giảm 0,04.
- Một alpha cho mọi câu là thoả hiệp: alpha 1,0 bám độ to tốt hơn nhưng đọc sai chữ hơn.

Đọc `infer_v2_5.py` (dòng 637–647, 836–842): bước S2M (flow matching ra mel) lấy `ref_mel`, `style` (CAMPPlus) và
`prompt_condition` hoàn toàn từ `spk_audio_prompt`. Mẫu cảm xúc chỉ vào GPT (ngữ điệu, nhịp), còn chất giọng do
mẫu giọng quyết. Mẫu giọng là `refs/SPK_n.cond.wav`: ghép nhiều câu, chuẩn hoá về giọng thường.

## Quyết định

1. **Độ mạnh của câu** (`dubcore.tts.intensity`): mỗi câu gốc dùng được (có nhân vật, không chồng lời, không
   keep_original, từ 0,5 s) đo ba đặc trưng trên vocals bằng numpy:
   - độ to: dB trung bình nửa số khung to nhất;
   - cao độ: trung vị tự tương quan 70–500 Hz trên khung hữu thanh, đỉnh chuẩn hoá ≥ 0,6. Đối chiếu với pyin trên
     job eval: tương quan 0,83, lệch trung vị 0,65 semitone;
   - độ gắng giọng: năng lượng > 1 kHz so với 80 Hz – 1 kHz, chỉ trên khung hữu thanh, vì âm xát làm sáng phổ
     theo nội dung chứ không theo độ gắng.

   z theo từng nhân vật = (giá trị − trung vị) / độ trải. Độ trải là MAD có sàn khi có từ 6 câu; ít hơn thì dùng
   độ trải mặc định. z cao độ kẹp ±2, vì lỗi quãng tám là 12 st; các z khác kẹp ±3. Độ mạnh là trung bình có trọng
   số 0,4 / 0,3 / 0,3. Cache ở `refs/emo/intensity.json` theo mốc câu và vocals: 47 câu đo trong 0,75 s.
2. **Mẫu giọng mạnh** (`intense_ref`): mỗi nhân vật có `refs/SPK_n.intense.cond.wav`, ghép từ các câu có độ mạnh
   từ `intense_z` (0,6), mạnh nhất trước. Điều kiện của câu ghép:
   - dài từ 1 s, SNR ≥ `min_snr_db`;
   - người nói đáng tin: người dùng đã gán, hoặc `speaker_confidence` ≥ 0,7;
   - rút lặng, chuẩn hoá như mẫu thường.

   Cần đủ 3 s lời (tối đa 10 s file). Câu có độ mạnh từ `intense_z` của nhân vật `voice_mode: clone` dùng mẫu này.
   Mẫu thường thành mẫu dự phòng: các lần sinh lại chẵn của verify và lần sinh lại khi chạm trần dùng mẫu thường.
   Không dựng mẫu "nhẹ", vì mẫu thì thầm làm IndexTTS sinh hơi thở và không tự dừng (ADR 0996).
3. **Alpha theo câu** (`adaptive`): alpha = `alpha_min` + (`alpha_max` − `alpha_min`) × min(1, |z_câu −
   z_mẫu| / `full_z`). Câu giống mẫu giọng được ghép thì cần ít cảm xúc từ câu gốc; câu lệch xa (quát mà dùng mẫu
   thường, hay thì thầm) thì cần nhiều. z_mẫu là 0 với mẫu thường, là độ mạnh trung bình các câu đã ghép với mẫu
   mạnh. Alpha làm tròn bước 0,05, để hash không đổi khi độ mạnh xê dịch chút ít.
4. **Câu ngắn** (`short_window_s`): câu ngắn hơn `min_sec` (0,5 s) trước đây không có mẫu cảm xúc. Trên job eval
   có 10/57 câu như vậy, toàn tiếng kêu như "大人!", "开门!", "秦王!", "是.", bị ASR bó còn 0,02–0,48 s. Nay cửa sổ
   cắt được nới đều hai bên tới 0,8 s, dừng trước câu bên cạnh 0,05 s; bên nào chạm câu bên cạnh thì bù sang bên
   kia. Nới vẫn chưa đủ 0,5 s thì vẫn là `too_short`.
5. `seg.tts.emotion` thêm `intensity`, `intense_ref`, `extended`; `seg.tts.meta.ref_intense`. Mẫu mạnh vào `tts.hash` qua
   đường dẫn và băm của mẫu giọng. Câu cùng nhân vật được gom theo file mẫu, để adapter ít tính lại điều kiện giọng.

## Đo A/B

Thử trên bản sao eval `job_jqnqddf3_emo`: 57 câu có lời Việt, `indextts25_vi`, seed 1234, có verify. Mỗi cấu
hình sinh lại cả 57 câu bằng tác vụ synthesize. Cách đo giống ADR 1020: tương quan gốc ↔ Việt sau khi trừ trung
bình theo nhân vật, đặc trưng đo bằng pyin, độc lập với `dubcore.tts.intensity`. Có thêm hai số đo:

- trên 5 câu dùng mẫu mạnh (21, 24, 38, 50, 56): độ gắng giọng của câu Việt hơn câu thường của cùng nhân vật bao
  nhiêu dB. Bản gốc là +4,07 dB;
- SECS so với trung bình giọng gốc của nhân vật trong phim (SECS nhân vật), bên cạnh SECS so với mẫu trung tính.

| Cấu hình | r cao độ | r độ to | r gắng giọng | gắng giọng câu mạnh | CER | SECS nhân vật |
|---|---|---|---|---|---|---|
| tắt (trước ADR 1020) | −0,09 | −0,36 | −0,12 | −0,25 | 0,139 | 0,597 |
| alpha 0,7 (ADR 1020) | 0,80 | 0,39 | 0,17 | +1,03 | 0,128 | 0,574 |
| alpha theo câu 0,6–0,9 | 0,70 | 0,38 | 0,08 | +0,83 | 0,130 | 0,580 |
| mẫu mạnh | 0,80 | 0,40 | 0,24 | +2,68 | 0,131 | 0,570 |
| mẫu mạnh + alpha theo câu 0,6–0,9 | 0,69 | 0,32 | 0,21 | +3,57 | 0,134 | 0,576 |
| **mẫu mạnh + nới câu ngắn (chọn)** | **0,81** | 0,32 | **0,31** | +2,64 | **0,122** | 0,546 |
| mẫu mạnh + nới câu ngắn + alpha 0,7–0,9 | 0,80 | 0,32 | 0,17 | +2,79 | 0,131 | 0,549 |

- **Mẫu mạnh:** độ gắng giọng của câu quát tăng từ +1,03 lên +2,68 dB, cao độ và độ to vẫn bám như alpha 0,7.
  CER của 5 câu mạnh là 0,075, SECS nhân vật của chúng 0,577, bằng mức chung. Đúng giả thuyết: chất giọng do mẫu
  giọng (S2M) quyết.
- **Alpha theo câu 0,6–0,9:** hạ alpha của đa số câu xuống 0,6–0,65, nên cảm xúc yếu đi (r cao độ 0,80 → 0,70).
  Bản 0,7–0,9 không yếu đi ở cao độ nhưng r gắng giọng tụt (0,31 → 0,17) và CER câu mạnh tăng (0,075 → 0,120).
  Cả hai đều tắt.
- **Nới câu ngắn:** cả 10 câu ngắn có mẫu cảm xúc. CER của nhóm này giảm từ 0,272 xuống 0,223, r gắng giọng toàn
  bộ tăng từ 0,24 lên 0,31. r độ to giảm từ 0,40 xuống 0,32, vì các câu ngắn (từ 0,15 s) vào phép đo mà độ to đo
  trên đoạn 0,2–0,5 s rất nhiễu. SECS nhân vật giảm 0,025, toàn bộ từ 10 câu này. Model tất định: 47 câu còn lại
  giống từng byte.

  Câu Việt ngắn đi (0,55–0,95 s → 0,30–0,54 s), sát khe gốc hơn. Cắt bản cũ về cùng độ dài thì SECS đã giảm từ
  0,428 xuống 0,328, nên khoảng 0,10 trong mức giảm 0,14 của nhóm này là do ECAPA đo trên đoạn ngắn. Phần còn lại
  0,04, bằng mức giảm chung khi thêm cảm xúc (ADR 1020).

## Hệ quả

- Cấu hình mặc định: `emotion: {enabled: true, alpha: 0.7, short_window_s: 0.8, intense_ref: true, intense_z:
  0.6, adaptive: false}`.
- Khâu tts đo độ mạnh mọi câu một lần (refs/emo/intensity.json, dưới 1 s cho phim ngắn) và dựng tối đa một mẫu
  mạnh cho mỗi nhân vật. Trên job eval chỉ SPK_0 và SPK_2 đủ 3 s lời mạnh sạch; SPK_1 có câu mạnh nhưng đều dưới
  1 s. Phim dài nhiều câu hơn nên nhiều nhân vật có mẫu mạnh hơn.
- Với job có sẵn: lần "Tạo lại video" sau sẽ sinh lại câu dùng mẫu mạnh (đổi mẫu giọng) và câu ngắn mới có mẫu cảm
  xúc. Các câu khác giữ nguyên hash.
- Mẫu mạnh chỉ ghép câu có người nói đáng tin, nhưng diarize sai vẫn có thể đưa giọng người khác vào. Mẫu thường là
  dự phòng khi verify chê. Tắt bằng `intense_ref: false`.
- Chưa nghe xác nhận trên phim khác thể loại. File nghe thử:
  `/data2t/ViDub/data/eval/ab/job_jqnqddf3/emotion2/{off,fixed,intense,intense_short,...}/{idx}.wav`. Nên so câu
  21, 24, 38, 50, 56 (mẫu mạnh) và 2, 3, 8, 9, 51 (câu ngắn) giữa `fixed` và `intense_short`.
