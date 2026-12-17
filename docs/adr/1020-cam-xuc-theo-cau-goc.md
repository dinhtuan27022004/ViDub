# 1020. Giọng Việt theo cảm xúc của câu gốc (mẫu cảm xúc theo câu cho IndexTTS)

- Trạng thái: chấp nhận (25/11/2026), bật mặc định với alpha 0,7; còn chờ người nghe xác nhận trên nhiều thể loại
- Phạm vi: dubcore (`tts/emotion.py`, `tts/stage.py`, `tts/hashing.py`, `tts/refs.py`, `core/interfaces.py`,
  `core/jobfile.py`, `adapters/tts/indextts.py`), configs (stages.tts.emotion), schemas (segmentTts.emotion)

## Bối cảnh

Người dùng thấy giọng Việt không khớp cảm xúc của nhân vật: diễn viên quát, hoảng, mệt, giọng Việt vẫn đều đều.

IndexTTS2 tách âm sắc (`spk_audio_prompt`) khỏi cảm xúc (`emo_audio_prompt`, `emo_alpha`). Adapter trước đây chỉ
gửi `spk_audio_prompt`. Khi đó upstream lấy luôn mẫu giọng làm nguồn cảm xúc (`infer_v2_5.py` dòng 612–617). Mẫu giọng
lại là `refs/SPK_n.cond.wav`: ghép nhiều câu, rút lặng, chuẩn hoá −23 dBFS (ADR 0996). Kết quả là mọi câu của một
nhân vật nhận cùng một sắc thái trung bình. `clone_per_line` có lấy đoạn gốc của câu, nhưng lấy luôn cả âm sắc từ
một câu ngắn nên giọng chập chờn, và câu dưới 2 giây không dùng được.

## Quyết định

1. Adapter có `capabilities.emotion_ref` (IndexTTS 2.0 và 2.5) nhận mẫu cảm xúc qua `TTSRequest.extra`
   (`emotion_ref`, `emotion_alpha`) và gửi `emo_audio_prompt`, `emo_alpha` cho `infer`. Upstream trộn vector cảm
   xúc `base(mẫu giọng) + alpha × (mẫu cảm xúc − base)`. Khi đã có vector này, GPT chỉ dùng vector, nên alpha kiểm
   soát toàn bộ mức cảm xúc. Không nạp Qwen cảm xúc.
2. Khâu tts (`stages.tts.emotion`) cắt đoạn vocals gốc của chính câu ra `refs/emo/{idx}.wav` (mono 24 kHz, tối đa
   `max_sec`) làm mẫu cảm xúc. Mẫu giọng vẫn là mẫu nhân vật, nên âm sắc giữ ổn định. Câu đã dùng đoạn gốc làm mẫu
   giọng (`clone_per_line`, nguồn `line`) thì bỏ qua, vì cảm xúc đã theo câu.
3. Ngưỡng thấp hơn `line_ref` vì chỉ cần sắc thái, không cần đủ lời để nhân bản giọng: `min_sec` 0,5,
   `min_snr_db` 10. SNR đo trên câu nới thêm 0,5 giây mỗi bên. Lý do: tiếng hét liền hơi không có khoảng lặng bên
   trong, nên đo riêng đoạn câu thì nền ồn chính là tiếng nói và câu bị loại oan. Câu quá ngắn, chồng lời, ồn hay
   thiếu vocals thì không có mẫu và lấy cảm xúc của mẫu giọng như trước.
4. `seg.tts.emotion` ghi `{audio, alpha}` hoặc `{fallback}`. Băm mẫu cảm xúc và alpha vào `tts.hash` chỉ khi câu có
   mẫu, nên bật tính năng không làm sinh lại câu không có mẫu, còn đổi alpha thì sinh lại đúng các câu có mẫu.
5. Lỗi cắt mẫu chỉ cảnh báo, câu vẫn sinh bằng cảm xúc của mẫu giọng.

## Đo A/B

Thử trên bản sao eval `job_jqnqddf3_emo` (phim cổ trang tiếng Trung, `indextts25_vi`, seed 1234, có verify). Có 24
câu nhiều sắc thái (quát, hoảng, mệt, đe doạ), sinh lại bằng tác vụ synthesize ở bốn mức alpha.

- **Bám cảm xúc:** đo bốn đặc trưng của câu gốc (vocals) và câu Việt. Cao độ trung vị (semitone), độ rộng cao độ
  (p90 − p10), độ to phần có tiếng, độ gắng giọng (năng lượng trên so với dưới 1 kHz). Trừ trung bình theo nhân
  vật (nhân vật có ít nhất 2 câu, 16–18 câu) rồi tính tương quan Pearson giữa gốc và Việt.
- **Đọc đúng:** CER của giám khảo PhoWhisper sau verify.
- **Giữ giọng:** SECS, là cosine ECAPA giữa câu Việt và `refs/SPK_n.cond.wav`.

| alpha | r cao độ | r độ rộng cao độ | r độ to | r gắng giọng | CER | SECS | câu sinh lại |
|---|---|---|---|---|---|---|---|
| 0 (cách cũ) | −0,41 | 0,03 | −0,42 | 0,00 | 0,103 | 0,678 | 0 |
| 0,4 | 0,13 | −0,13 | −0,10 | 0,19 | 0,108 | 0,669 | 0 |
| **0,7** | **0,78** | **0,17** | 0,44 | 0,08 | **0,078** | 0,638 | 2 |
| 1,0 | 0,68 | −0,23 | **0,74** | 0,04 | 0,106 | 0,641 | 1 |

Cách cũ cho tương quan quanh 0, thậm chí âm: diễn viên lên giọng thì giọng Việt không lên theo. Kết quả này đúng
với điều người dùng nghe thấy. Alpha 0,4 gần như chưa đổi gì. Ở alpha 0,7, cao độ và độ to bám theo câu gốc và CER
còn thấp hơn. Alpha 1,0 bám độ to hơn nhưng cao độ kém đi, độ rộng cao độ ngược chiều và CER tăng lại. Chọn 0,7.

## Hệ quả

- Bật mặc định (`stages.tts.emotion.enabled: true`, `alpha: 0.7`). Mỗi câu thêm một lần trích đặc trưng mẫu cảm
  xúc (w2v-bert trên tối đa 15 giây), không đáng kể so với lần sinh. Khâu tts ghi thêm `refs/emo/{idx}.wav` và `.json`.
- SECS giảm khoảng 0,04 (0,678 → 0,638). Một phần là do ECAPA cũng nhạy với cảm xúc, nên câu quát đo ra xa mẫu
  giọng trung tính hơn. Cần nghe để chắc âm sắc nhân vật không bị lệch. Nếu lệch, hạ alpha xuống 0,5–0,6.
- Với job có sẵn: bật tính năng làm đổi hash các câu có mẫu cảm xúc. Lần "Tạo lại video" sau sẽ sinh lại các câu
  đó, vẫn giữ seed đã chọn. Các câu không có mẫu thì giữ nguyên.
- Mẫu đo nhỏ (một phim, 3 nhân vật có từ 2 câu), nên tương quan còn dao động. Nên nghe A/B thêm trên phim tiếng Anh
  và phim hiện đại trước khi coi alpha 0,7 là chốt. File nghe thử:
  `/data2t/ViDub/data/eval/ab/job_jqnqddf3/emotion/alpha_{0,0.4,0.7,1.0}/{idx}.wav`.
- Nếu sau này cần cảm xúc mạnh hơn mà không hỏng chữ, hướng tiếp là fine-tune GPT với dữ liệu giàu cảm xúc. Khi
  train, mẫu giọng và mẫu cảm xúc lấy từ hai câu khác nhau của cùng người nói. A/B trên cho thấy chưa cần làm ngay.
- Tắt bằng `stages.tts.emotion.enabled: false`.
- Nối tiếp ở ADR 1022: mẫu giọng mạnh theo nhân vật, mẫu cảm xúc cho câu ngắn (alpha theo câu đã thử, tắt).
