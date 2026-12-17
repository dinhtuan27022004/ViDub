# 0996. Làm sạch mẫu giọng trước khi sinh; mức 2 TOKENS "vừa khe" thay cho "đúng ước lượng"

- Trạng thái: chấp nhận (13/10/2026)
- Phạm vi: dubcore/dubcore/tts/ref_condition.py (mới), dubcore/dubcore/tts/stage.py, dubcore/dubcore/tts/refs.py,
  dubcore/dubcore/tts/duration.py, dubcore/dubcore/adapters/tts/indextts.py, dubcore/dubcore/audio/refs.py,
  configs/pipeline.yaml (stages.tts.ref_conditioning)
- Liên quan: docs/adr/0730 (ba mức thời lượng), 0732 (mức 3), 0733 (chế độ nén, trần sinh), 0734 (ép dừng không ra
  NaN), 0155 (chọn đoạn mẫu giọng), 0176 (khối seg.tts), 0156 (atempo và câu lấn sang sau ở khâu mix)

## Bối cảnh

Người dùng báo: trong video lồng tiếng nhiều câu tiếng Việt bị cắt trước khi hết câu, một số câu nghe không ra
chữ. Chấm bằng faster-whisper large-v3 từng file tts/{idx}.wav của hai job thật (indextts25_vi, mức 2, r1):
job_0qqd8d05 (trailer Avengers, 14 câu) khoảng 10/14 câu bị cắt hoặc vô nghĩa, job_gcp8t53w (trailer VisionQuest,
18 câu) khoảng 12/18. Whisper hay "nghe" ra "Cảm ơn các bạn đã theo dõi" (ảo giác trên đoạn gần như chỉ có lặng và
hơi thở). Hai nguyên nhân:

1. **Mẫu giọng xấu (nguyên nhân chính).** refs/SPK_0.wav của job_0qqd8d05 dài 6,61 s, chọn tay ở trang Nhân vật,
   chỉ 34 % khung có tiếng (khung to hơn đỉnh − 30 dB): giọng thì thầm kịch tính, ngắt quãng dài, cắt từ
   stems/vocals.wav. IndexTTS bắt chước cả khoảng lặng và hơi thở: câu sinh ra phần lớn là lặng/thở, model không
   ra stop_mel_token và chạm trần. Ngay cả sinh tự do (NONE) cũng hỏng câu 3, 4, 5, 7. Ghép mẫu dày lời (câu 8,
   10, 11 của cùng nhân vật, cắt lặng, nối 0,25 s, chuẩn hoá độ to) thì mọi câu thử đều nghe rõ và model tự dừng.
2. **Điều khiển thời lượng mức 2.** DurationController đặt đích của núm TOKENS = ước lượng E (số âm tiết × 0,24 s
   + nghỉ ở dấu câu) khi E ≤ khe; adapter chặn stop trước T = E, trần T × 1,3 (ADR 0733). Câu tự nhiên dài hơn
   1,3 × E bị ép dừng giữa câu dù khe còn rộng (câu 5 "Và họ đã chết": E 0,96 s, tự nhiên 1,56 s, khe 1,2 s, bị cắt
   ở 1,25 s; câu 1 VisionQuest khe 3,86 s, model muốn 3,35 s, bị nén còn 2,55 s). Ở r1 gần như mọi câu có
   tokens_generated = trần + 1 và s2m_speedup 1,29–1,30, trong khi meta.implied_speed/total_speedup ghi 1,0: ngân
   sách max_total_speedup 1,3 không tính phần S2M đã nén, nên post_stretch và atempo của mix có thể nén thêm. Đặt
   T = khe (cấm dừng tới hết khe) cũng hỏng: khe dài hơn câu nhiều thì model nói lan man cho đủ T.

## Quyết định

### A. Điều kiện hoá mẫu giọng (dubcore.tts.ref_condition, không phụ thuộc adapter)

- Trước khi sinh, mỗi mẫu được làm thành một file riêng, KHÔNG ghi đè mẫu gốc (trang Nhân vật vẫn phát
  refs/SPK_n.wav): refs/SPK_n.cond.wav (+ .cond.json), refs/lines/{idx}.cond.wav (clone_per_line),
  refs/voice_<id>.cond.wav (giọng thư viện; thư mục giọng dùng chung không bị ghi). Nghe thử dùng file tạm cạnh
  file ra, xoá sau khi sinh.
- Các bước: VAD năng lượng (khung 25 ms, bước 10 ms, có tiếng khi ≥ đỉnh − 30 dB và ≥ −55 dBFS); khoảng lặng
  > 0,25 s rút còn 0,12 s (giữ nửa đầu, nửa cuối của khoảng lặng thật); đầu, cuối giữ 0,05 s; chuẩn hoá RMS cả file
  về −23 dBFS (tăng tối đa 30 dB) rồi giới hạn đỉnh mềm (tanh) ở −1 dBFS; WAV mono 24 kHz.
  **Lệch so với đề xuất −20 dBFS:** đo thật, IndexTTS sinh to hơn mẫu 4–7 dB; với mẫu −20 dBFS câu sinh đạt RMS
  −13…−17 dBFS và chạm 0 dBFS (bị xén); −23 dBFS cho đỉnh khoảng −2…−4 dBFS.
- Mẫu nhân vật còn dưới 3 s lời hoặc mẫu gốc thưa lời (tỉ lệ khung có tiếng < 50 %): ghép thêm câu của cùng nhân vật
  từ stems/vocals.wav: không chồng lời người khác, không phải câu không lời keep_original (la hét, cảm
  thán, docs/adr/0997), dài 1,5–8 s, không trùng đoạn mẫu (ref_spans), xếp theo tỉ lệ
  khung có tiếng × độ tin cậy asr (câu thưa lời < 60 % hoặc asr_confidence < 0,6 chỉ dùng khi hết câu khác), mỗi
  câu cũng rút lặng và chuẩn hoá, nối nhau bằng 0,25 s lặng, tới khi đủ 6,5 s lời, file không quá 10 s. Lời mẫu
  (ref.text) = lời mẫu gốc nối lời các câu ghép thêm.
- **Bổ sung so với đề xuất ("ghép thêm"):** mẫu gốc thưa lời mà câu ghép thêm đã đủ 3 s lời thì bỏ hẳn mẫu gốc
  (`drop_sparse_source`, mặc định bật). Đo trên job_0qqd8d05 (cùng điều khiển thời lượng mới, seed 1234): giữ mẫu
  gốc đã rút lặng đứng đầu thì câu 10 vẫn vô nghĩa ("hãy sẽ có sức mạnh"), câu 4 và 8 lẫn chữ; bỏ mẫu gốc thì 14/14
  câu đủ chữ (chỉ còn lỗi thanh điệu kiểu "hiểm hòa"). Mẫu gốc liền mạch (≥ 50 %) luôn được giữ và đứng đầu.
- Khoá cache: băm nội dung mẫu gốc, tham số, danh sách câu ứng viên (id, mốc, độ tin cậy) và cỡ, mtime của vocals;
  khoá không đổi thì dùng lại file. tts.hash dùng băm của file đã điều kiện hoá: đổi mẫu, đổi tham số hay bật/tắt
  điều kiện hoá làm câu cũ thành cũ (lần triển khai này làm mọi câu clone cũ được sinh lại khi "Tạo lại video").
- seg.tts.meta ghi `ref_file` (refs/SPK_0.cond.wav…), `ref_activity` (tỉ lệ khung có tiếng của mẫu gốc),
  `ref_speech_s`, `ref_augmented` (số câu ghép thêm), `ref_source_kept`. Lỗi khi điều kiện hoá (mẫu lặng hẳn,
  ffmpeg lỗi) chỉ ghi cảnh báo và dùng mẫu gốc như trước.
- Cấu hình `stages.tts.ref_conditioning` (khoá lạ hoặc giá trị sai là INVALID_ADAPTER_PARAMS); `enabled: false`
  trả về hành vi cũ.
- Bộ tự chọn đoạn mẫu (dubcore.audio.refs.select_spans, ADR 0155) chấm điểm theo SỐ GIÂY CÓ TIẾNG (độ dài × tỉ lệ
  khung có tiếng) × (0,25 + 0,75 × tỉ lệ khung có tiếng) × độ ổn định × độ tin cậy, và xếp đoạn thưa lời (< 45 %)
  sau mọi đoạn khác: đoạn dài mà nhiều khoảng lặng không còn thắng đoạn ngắn hơn nhưng nói liền mạch.

### B. Mức 2 TOKENS "vừa khe" (DurationController + adapter IndexTTS, cả 2.0 và 2.5)

- DurationController gửi KHE làm `target_duration` và ước lượng E trong `TTSRequest.extra["natural_estimate"]`.
  Adapter IndexTTS có khoá này thì chạy chế độ vừa khe, mỗi đoạn văn bản (chia theo số token văn bản như ADR 0730):
  - chặn stop trước `min_stop_ratio` × E = 0,6 × E;
  - sau đó KHÔNG ép dừng khi một beam muốn dừng: beam search của upstream tự dừng như sinh tự do. **Lệch so với
    ADR 0733 mục 2** (ép dừng ngay khi stop là argmax của một beam): đo thật, beam được chọn lúc ép có thể đang giữa
    chữ (câu 4 job_0qqd8d05 mất "gộp lại nhiều");
  - trần sinh = `fit_guard_ratio` × E + `fit_guard_s` = 2,2 × E + 1 s (không quá max_mel_tokens), chỉ để chặn nói lan
    man, KHÔNG phụ thuộc khe. **Lệch so với đề xuất** (trần = min(max(khe, E) × 1,3, 2,2 × E + 1 s)): câu 5 job_0qqd8d05
    cần 40 token tự nhiên, trần max(khe, E) × 1,3 là 39 nên vẫn bị cắt; câu dài hơn khe × 1,3 thì đằng nào cũng tràn
    khe, khâu mix cho lấn sang sau (ADR 0156) và cờ too_long báo cho người dùng, cắt câu tệ hơn tràn khe;
  - chỉ phần mã vượt khe bị S2M nén: hệ số = khe / số mã khi số mã > khe, sàn 1 / max_compress; phần khe chưa dùng
    của đoạn trước cộng cho đoạn sau (câu nhiều đoạn). Câu ngắn hơn khe giữ độ dài tự nhiên (mix đệm lặng), không
    bị kéo cho đầy khe;
  - truncate: trần = min(khe, trần chống lan man), không nén;
  - mức 3: embedding của min(khe, E) token (ADR 0732).
  Gọi adapter trực tiếp không có natural_estimate (bộ contract, bench) vẫn là chế độ "đúng T" của ADR 0730/0733/0734.
- meta của adapter: `fit: "slot"`, `tokens_target` (khe), `tokens_estimate`, `tokens_min`, `tokens_cap`,
  `tokens_generated`, `capped` (có đoạn bị ép dừng ở trần), `s2m_speedup` (mức nén S2M thật lớn nhất).
- Ngân sách: với TOKENS, `implied_speed = s2m_speedup` thật (không còn là ước lượng E / đích), nên `total_speedup`
  = nén S2M × post_stretch và atempo của mix (`pre_speed = total_speedup`, ADR 0176) chỉ dùng phần còn lại của 1,3.
  TOTAL_DURATION (F5-TTS) giữ cách cũ.
- Chạm trần (`meta.capped`) là một lần hỏng: DurationController sinh lại một lần với seed + 1 vào tts/tmp, dùng mẫu
  dự phòng `extra["retry_ref"]` nếu có (câu clone_per_line dùng mẫu theo câu thì dự phòng là mẫu nhân vật đã điều
  kiện hoá; mẫu nhân vật đã là bản điều kiện hoá nên câu clone dùng lại chính nó); giữ lần model tự dừng, cả hai cùng
  chạm trần thì giữ lần đầu. meta: `retried`, `retry_seed`, `retry_capped`, `seed_used`, `retry_ref_used`,
  `first_capped`; `attempts = 2`. seg.tts.seed vẫn là seed yêu cầu (vào tts.hash), nên kết quả tất định. Lỗi ở lần
  sinh lại (trừ OOM) giữ lần đầu.

## Số đo (13/10/2026, RTX 5070 Ti dùng chung, gpu12, indextts25_vi, seed 1234)

Chấm bằng faster-whisper large-v3 (venv speech), đọc lại từng câu: OK = đủ chữ (chấp nhận sai thanh điệu hoặc nghe
nhầm một chữ ở cuối, như "vô nghiệp"/"vô nghĩa"); CUT = mất phần cuối câu; BAD = không nhận ra câu (vô nghĩa, hoặc
Whisper ảo giác "Cảm ơn các bạn đã theo dõi", "Hãy subscribe cho kênh…" trên đoạn chỉ có lặng/thở/âm méo).

Thử trên bản sao (scratch, không ghi vào job):

| Cấu hình | job_0qqd8d05 (14 câu) hỏng | job_gcp8t53w (18 câu) hỏng | Câu chạm trần |
|---|---|---|---|
| mẫu làm sạch giữ mẫu gốc thưa lời + trần max(khe, E) × 1,3, ép dừng khi một beam muốn | 4 (4, 5, 8, 10) | 7 | 1 + 7 |
| mẫu làm sạch giữ mẫu gốc thưa lời + vừa khe (trần 2,2 × E + 1 s, beam search tự dừng) | 1 BAD (10), 2 lẫn chữ | – | 0 |
| bỏ mẫu gốc thưa lời + vừa khe | 0 | 2–3 (5, 7) | 0 |

Chạy thật trên hệ thống (Docker, "Tạo lại video" từ tts: from_stage tts, only_stale, keep_manual_edits; r2 là mã
cuối cùng, mẫu −23 dBFS):

| | job_0qqd8d05 OK / CUT / BAD | job_gcp8t53w OK / CUT / BAD | Câu chạm trần | Nén S2M |
|---|---|---|---|---|
| r1 | 3 / 3 / 8 | 4 / 7 / 7 | gần như mọi câu | 29/32 câu nén ≥ 1,27 |
| r2 | 14 / 0 / 0 | 15 / 0 / 3 | 0 | 10/32 câu nén ≥ 1,29 (đều là câu tự nhiên dài hơn khe); 16/32 không nén |

- r2 không câu nào bị cắt: mọi câu tự dừng (meta.capped = false, không câu nào phải sinh lại). Câu dài hơn khe ×
  1,3 (VisionQuest 3, 4, 8, 11, 14) được nói hết, tràn khe 0,24–0,57 s (too_long), atempo của mix 1,0 vì S2M đã dùng
  hết ngân sách (tích total_speedup × atempo ≤ 1,3; r2 ghi s2m_speedup 1,3001 vì tính từ hệ số đã làm tròn 4 chữ
  số, đã sửa thành tính từ hệ số chưa làm tròn, audio không đổi vì S2M luôn dùng hệ số chưa làm tròn).
- Còn 3 câu BAD, đều của Vision (SPK_0 VisionQuest, mẫu chọn tay 66 % khung có tiếng nên không bị thay): câu 5
  "Mụ phù thủy chết tiệt đó hại con rồi.", câu 7 "vẫn luôn chiếm trọn tâm trí con,", câu 8 "chẳng tốn chút công.".
  Giọng Vision trong trailer trầm, chậm, có xử lý (máy), model nói chậm khoảng 0,35–0,6 s/âm tiết nên câu ngắn bị
  nén 1,1–1,3 lần; kết quả phụ thuộc seed và mẫu (thử riêng: câu 7 nghe rõ với mẫu ghép thêm câu liền mạch của
  Vision ở cả hai seed, câu 5 hỏng ở mọi biến thể). Không phải lỗi cắt câu; không có cách phát hiện không cần ASR
  (model tự dừng, độ dài bình thường).

## Hệ quả

- Câu không còn bị cắt vì ước lượng thấp; câu ngắn hơn khe nói ở tốc độ tự nhiên; câu dài hơn khe × 1,3 được nói
  hết, tràn khe (too_long) để dịch rút gọn thay vì mất chữ.
- total_speedup phản ánh mức nén S2M thật: atempo của mix ít đi ở câu đã nén.
- Mẫu chọn tay thưa lời có thể bị thay bằng câu khác của chính nhân vật đó (seg.tts.meta.ref_source_kept = false).
  Nếu diarize gộp nhầm hai người vào một nhân vật, mẫu ghép có thể lẫn giọng người kia; chọn mẫu nói liền mạch ở
  trang Nhân vật thì mẫu được giữ nguyên.
- Chưa làm: cảnh báo "Mẫu giọng có nhiều khoảng lặng, nên chọn câu nói liền mạch hơn" ở API và trang Nhân vật.
- Phụ thuộc thêm hành vi beam search của transformers trong venv indextts (EOS tự nhiên). Đổi commit IndexTTS hoặc
  transformers phải chạy lại `test_adapter_indextts.py` (cả phần torch) và đo lại như trên.
