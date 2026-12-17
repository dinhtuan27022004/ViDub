# 1027. Giảm đọc ngọng: nghe lại theo âm tiết, sinh lại bằng cấu hình khác, đặt dấu thanh kiểu cũ

- Trạng thái: chấp nhận (30/11/2026, theo phản hồi "giọng nói ở một số câu vẫn đang bị ngọng")
- Phạm vi: dubcore (`tts/verify.py`, `tts/stage.py`, `tts/vi_normalize.py`, `adapters/tts/indextts.py`,
  `core/interfaces.py`), configs (`stages.tts.verify.max_syllable_error_rate`, `stages.tts.verify.retakes`), schemas
  (`ttsVerify.syllable_errors`, `syllables`, `max_syllable_error_rate`, `tries[].changes`, `segmentTts.retake`)
- Sửa: ADR 1014 (nghe lại giọng Việt)

## Bối cảnh

### Đo độ ngọng

Đo trên 77 câu lồng tiếng của 4 job phim tiếng Trung (job_jqnqddf3, job_vre7q7hm, job_8ky1qjcr, job_ne30fq5x):

- **Cách đo:** ASR tiếng Việt chép lại câu, so từng âm tiết với lời Việt đã chuẩn hoá. Âm tiết thay, thiếu, thừa,
  hay chỉ sai dấu thanh đều tính là sai.
- **Ba bộ chấm**, đều được kiểm trên 383 câu người thật đọc (tập test PhoAudiobook, 74 phút):

  | Bộ chấm | Âm tiết nghe nhầm trên giọng người |
  |---|---|
  | PhoWhisper-small | 2,8 % |
  | PhoWhisper-large | 0,9 % |
  | Whisper large-v3 (faster-whisper, độc lập với PhoWhisper) | 1,1 % |

- **Giọng TTS hiện tại:** PhoWhisper-large nghe sai 14,8 % âm tiết, gấp khoảng 15 lần mức nhầm trên giọng người.
  Phần lớn chỗ "ngọng" là TTS đọc sai thật.

### Loại lỗi

- Chủ yếu sai dấu thanh ("dạ" thành "dợ", "tội" thành "tôi", "ngươi" thành "người"), rồi tới sai vần.
- Câu ngắn sai nhiều hơn: câu đến 6 âm tiết sai 24–31 % âm tiết, câu dài khoảng 11–13 %.

### Hai loại lỗi theo seed

Mỗi câu được sinh 13 lần (5 cấu hình × seed). Trên 938 vị trí âm tiết:

- **Lỗi ngẫu nhiên:** 540 âm tiết lần nào cũng đúng; khoảng 345 âm tiết lúc đúng lúc sai tuỳ seed.
- **Lỗi cố hữu:** 53 âm tiết (5,7 %) sai ở ít nhất 75 % số lần sinh.
  - "ngươi" thành "người" ở 7/7 câu có chữ này.
  - "Tần Vương" thành "Thằng Phương" hay "Thân Phượng"; tên riêng "Phù Du", "Trương", "Tế Dân Đường".
  - "đấy" thành "đây", "ạ" thành "à", "thuộc" thành "thuốc", "hạ (nhân)" thành "hạt".
- **Lý do lỗi cố hữu:**
  - Tokenizer của IndexTTS 2.5 (`multilingual_zh_ja_yue_char_del.tiktoken`) không làm cho tiếng Việt.
  - "người" là một mảnh chữ riêng, còn "ngươi" bị tách thành `ng` + `ư` + `ơi`, cắt giữa nguyên âm đôi "ươ".
  - Lúc fine-tune model cũng thấy đúng cách tách này, nên đổi cách tách lúc suy luận chỉ lệch thêm khỏi dữ liệu
    huấn luyện.

### Bước nghe lại hiện tại gần như không tác dụng (ADR 1014)

- Chỉ sinh lại khi CER > 0,35 và có ít nhất 3 ký tự sai.
- Câu ngắn không bao giờ được sinh lại: "Dạ." đọc thành "dợ" (1 ký tự), "Nói." thành "rồi" (2 ký tự).
- Câu sai một nửa số âm tiết vẫn qua nếu CER dưới 0,35: "Anh đi đi, tôi không cần!" thành "anh đi đi tới công
  trình" có CER 0,30.
- Trên 77 câu, luật này sinh lại trung bình 0,1 lần mỗi câu và chỉ giảm âm tiết sai từ 14,9 % xuống 14,7 %.

### Cái đã thử và không giúp

Mỗi cấu hình được sinh lại cả 77 câu × 3 seed bằng đúng cách khâu tts chọn mẫu giọng, mẫu cảm xúc và khe. Harness
được kiểm là tái tạo đúng từng mẫu âm thanh của pipeline (tương quan 1,0). Điểm là tỉ lệ âm tiết sai do
PhoWhisper-large chấm.

| Cấu hình | Âm tiết sai | Ghi chú |
|---|---|---|
| Hiện tại (alpha cảm xúc 0,7, nhiệt độ 0,8, nén vừa khe) | 14,5 % | 3 seed: 14,2–14,9 % |
| Tắt cảm xúc theo câu gốc tiếng Trung | 13,7 % | |
| Nhiệt độ lấy mẫu 0,5 | 13,9 % | |
| Không ép vừa khe (không nén S2M) | 13,9 % | |
| Beam search không lấy mẫu | 13,3 % | 1 lần, không có seed để sinh lại |
| Mẫu giọng ghép tới 6,5 s (`ref_conditioning.min_speech_s` 6) | 14,3 % | |
| GPT nhận nền giọng Việt (giọng đọc sách gần nhất theo CAM++), giữ cảm xúc diễn viên | 13,8 % | cần bộ giọng Việt có bản quyền |
| GPT nhận hoàn toàn giọng Việt | 10,0 % | nói chậm 1,45 lần, 74 % câu tràn khe, câu một chữ không dừng ("Dạ." thành "dạ đưa khơi") |

- Các cấu hình chênh nhau trong khoảng dao động giữa các seed.
- Giọng Việt làm GPT đọc rõ hơn chủ yếu vì nói chậm hơn, không dùng được với khe thời gian của phim.
- Mẫu giọng tiếng Trung không phải nguyên nhân chính.

## Quyết định

### 1. Sinh lại theo âm tiết sai (`stages.tts.verify.max_syllable_error_rate: 0.15`)

- **Chấm:** `verify.score` đếm thêm `syllable_errors` (khoảng cách Levenshtein theo âm tiết trên chuỗi đã chuẩn
  hoá) và `syllables`.
- **Sinh lại:** `Verifier.needs_retake` cho sinh lại khi số âm tiết sai lớn hơn floor(số âm tiết × 0,15).
  - Câu đến 6 âm tiết: sai 1 âm tiết là sinh lại.
  - Câu 7–13 âm tiết được sai 1, câu 14–19 âm tiết được sai 2.
  - Tổng tối đa `max_attempts` = 3 lần như trước.
- **Chọn lần giữ:** `best_index` giữ lần ít âm tiết sai nhất, hoà thì CER thấp hơn.
- **Cờ cho người dùng không đổi:** `seg.tts.verify.ok` và `flags.voice_mismatch` vẫn theo `max_cer` / `min_errors`.
  - Luật âm tiết dùng để quyết sinh lại, vì sinh lại rẻ hơn để người dùng nghe chữ đọc sai.
  - Gắn cờ theo luật âm tiết sẽ đánh dấu 23/77 câu (luật CER: 2 câu). Nhiều câu trong số đó do chính
    PhoWhisper-small nghe nhầm, làm trình chỉnh sửa ngập cảnh báo.
- **Ghi thêm vào job.json:** `seg.tts.verify` có `syllable_errors`, `syllables`, `max_syllable_error_rate`, và
  `tries[].syllable_errors`; metrics có `verify_syllable_error_rate`.

### 2. Lần sinh lại đổi cấu hình (`stages.tts.verify.retakes: [{temperature: 0.5}, {emotion_alpha: 0.35}]`)

- Chỉ đổi seed thì lần sinh lại hay mắc đúng lỗi của lần trước. Trên 65 câu của job_jqnqddf3 và job_vre7q7hm:
  - mô phỏng cho âm tiết sai 15,6 % xuống 14,2 %;
  - chạy thật khâu tts cho 15,8 % xuống 14,6 %.
- Đổi cấu hình ở lần sinh lại cho lỗi khác hẳn lần đầu:
  - lần 2 lấy mẫu với nhiệt độ 0,5 thay vì 0,8;
  - lần 3 theo cảm xúc câu gốc một nửa (alpha 0,35 thay vì 0,7).
- **Cách làm:**
  - `verify.retake_changes(cfg, attempt)` trả thay đổi của lần sinh thứ attempt; danh sách xoay vòng.
  - Khâu tts áp `emotion_alpha` (không vượt alpha của câu, 0 là bỏ mẫu cảm xúc) và gửi `temperature` qua
    `TTSRequest.extra[GENERATION_KEY]`.
  - Adapter IndexTTS đổi tham số lấy mẫu của riêng lần đó (temperature, top_p, top_k) và ghi vào `meta.generation`.
- **Ghi lại:** lần giữ ghi `seg.tts.retake`, `seg.tts.emotion.alpha` là alpha thật đã dùng; mọi lần ghi
  `verify.tries[].changes`.
- **Hash:** vẫn tính theo cấu hình của câu và seed của lần giữ, nên "Tạo lại video" không sinh lại câu đó.

Mô phỏng trên 77 câu: mỗi cấu hình đã sinh sẵn với seed 1234, 2234, 3234. PhoWhisper-small chọn như pipeline,
PhoWhisper-large và Whisper large-v3 chấm. Ngưỡng âm tiết 15 %, tối đa 3 lần.

| Cách sinh lại | PhoWhisper-large | Whisper large-v3 | Câu ngắn (large) | Lần sinh | Câu giữ lần 1/2/3 |
|---|---|---|---|---|---|
| Chỉ sinh 1 lần | 14,9 % | 20,0 % | 31,6 % | 1,00 | 77/0/0 |
| Luật CER cũ (ADR 1014) | 14,7 % | 18,6 % | | 1,12 | |
| Âm tiết, chỉ đổi seed | 13,0 % | 16,8 % | 24,1 % | 1,92 | 39/21/17 |
| Âm tiết, lần 2 tắt cảm xúc, lần 3 nhiệt độ 0,5 | 10,8 % | 14,1 % | 15,2 % | 1,91 | 37/25/15 |
| Âm tiết, lần 2 cảm xúc 0,35, lần 3 nhiệt độ 0,5 | 11,3 % | 17,4 % | 21,5 % | 1,95 | 38/18/21 |
| **Âm tiết, lần 2 nhiệt độ 0,5, lần 3 cảm xúc 0,35** | **10,7 %** | **14,0 %** | **21,5 %** | **1,94** | **37/26/14** |

- **Chọn "lần 2 nhiệt độ 0,5, lần 3 cảm xúc 0,35":**
  - Lỗi thấp nhất ở cả hai giám khảo chấm, giảm 28–30 % so với sinh 1 lần.
  - Câu dài: 13,4 % xuống 9,7 % (large), 14,8 % xuống 11,4 % (Whisper large-v3).
  - Chỉ 14/77 câu giữ bản theo cảm xúc một nửa.
  - Tắt hẳn cảm xúc ở lần 2 tốt hơn cho câu ngắn (15,2 %), nhưng 25/77 câu mất cảm xúc theo câu gốc, đi ngược ADR
    1020 và 1022.
- **Ngưỡng 10 %, 15 % hay 20 %** gần như như nhau (gộp 4 cấu hình chỉ đổi seed: 12,1 %, 12,1 %, 12,3 % theo large).
  Ngưỡng 15 % ít lần sinh hơn 10 % (1,97 so với 2,17).

### 3. Giám khảo vẫn là PhoWhisper-small
- **PhoWhisper-large làm giám khảo không tốt hơn small.**
  - Khi Whisper large-v3 chấm độc lập trên cấu hình hiện tại, small chọn ra 16,5–16,6 % (ngưỡng 0–20 %), large
    chọn ra 16,7–18,9 %. Trên cấu hình nhiệt độ 0,5: 14,6 % và 14,5–16,4 %.
  - Large chỉ trông tốt hơn khi chính nó chấm (8,3 %), tức thiên lệch.
- Large cũng không vừa GPU 12 GB cạnh TTS (TTS chiếm 7,85 GB, còn khoảng 2,1–2,6 GB). Chạy CPU thì 10 s mỗi câu.

### 4. Dấu thanh kiểu cũ (`vi_normalize.old_style_tones`)

- 289 677 câu PhoAudiobook (dữ liệu fine-tune) chỉ có kiểu cũ: "hòa" 1789 lần, "hoà" 0; "thủy" 1376, "thuỷ" 0;
  "khỏe" 1291, "khoẻ" 0.
- Kiểu mới là ký tự khác, nên tokenizer tách khác: "hòa" là `h` `ò` `a`, "hoà" là `ho` `à`.
- `normalize_vi` đặt dấu của vần oa, oe, uy không có âm cuối ở nguyên âm đầu: "hoà" thành "hòa", "thuỷ" thành
  "thủy". "quý", "hoàn", "khuyết" giữ nguyên.
- Bản dịch của 4 job hiện có chưa có chữ kiểu mới nào. Đây là phòng ngừa cho model dịch khác.
- Hash TTS tính trên lời Việt, không phải lời đã chuẩn hoá, nên không có câu nào bị sinh lại vì thay đổi này.

## Đo trên pipeline thật

- **Cách chạy:** bản sao eval `job_jqnqddf3_ngong` và `job_vre7q7hm_ngong`, đánh dấu `tts_stale` mọi câu, chạy khâu
  tts thật (`python -m dubcore.run tts --profile gpu12`) rồi khâu mix.
- **So với:** bản trước là `job_*_cuts`, cùng lời Việt, mẫu giọng và khe; lần đầu (seed 1234) giống từng mẫu âm thanh.

| 65 câu | Trước | Sau |
|---|---|---|
| Âm tiết sai, PhoWhisper-large chấm | 15,8 % | 11,5 % |
| Âm tiết sai, Whisper large-v3 chấm | 20,3 % | 15,1 % |
| Câu có ít nhất một âm tiết sai (large) | 68 % | 54 % |
| Câu đến 6 âm tiết (large / Whisper large-v3) | 36,5 % / 71,4 % | 27,0 % / 49,2 % |
| Câu dài (large / Whisper large-v3) | 13,9 % / 15,7 % | 10,1 % / 12,1 % |
| job_vre7q7hm (large) | 7,5 % | 3,0 % |

- **Lần giữ:** 29 câu giữ lần đầu, 23 câu lần 2 (nhiệt độ 0,5), 13 câu lần 3 (cảm xúc 0,35).
- **Cờ và số lần sinh:** không câu nào bị gắn `voice_mismatch`; job_jqnqddf3 sinh lại 33/54 câu, 58 lần.
- **Thời gian khâu tts:** job_jqnqddf3 412 s (lần sinh lại toàn bộ trước đây 210 s); job_vre7q7hm 123 s.
- **Ví dụ:**
  - "Tần vương giỏi thì giết ta đi!" từ "thần phượng rồi thì giết tà" thành "thần vương giỏi thì giết ta đi".
  - "Mở!" từ "mất" thành "mở".
  - "Tin vui!" từ "tiền vui" thành "tin vui".
- **Còn sai:** "Ai phái ngươi đến?" vẫn là "ai phải người đến" sau cả 3 lần, đúng loại lỗi cố hữu.
- **File nghe:** `/data2t/ViDub/data/eval/ab/job_jqnqddf3/ngong/` (30 câu đổi) và `.../job_vre7q7hm/ngong/` (4 câu).
  Mỗi thư mục có `truoc/`, `sau/` gồm `cau_NN.wav` (đoạn bản trộn có nhạc nền), `tts_NN.wav` (giọng TTS trần),
  `dubbed.mp4`, kèm `danh_sach.txt` ghi bản chép của máy nghe.

## Hệ quả

- **Thời gian khâu tts tăng khoảng 2 lần** (job_jqnqddf3: 210 s lên 412 s), do trung bình khoảng 1,95 lần sinh mỗi
  câu.
  - Giám khảo nhanh khi nạp được lên GPU (8 s cho 54 câu). Khi GPU còn trống dưới `gpu_min_free_gb` 3 GB, nó chạy
    CPU, khoảng 1,35 s mỗi lần nghe.
  - Muốn nhanh hơn: `max_syllable_error_rate: 0.2` (ít lần sinh hơn, chất lượng gần như bằng) hoặc `max_attempts: 2`.
  - Bỏ `max_syllable_error_rate` và `retakes` thì về luật ADR 1014.
- **Một phần câu theo cảm xúc nhẹ hơn:** khoảng 18 % câu giữ lần 3 (cảm xúc một nửa), khoảng 34 % giữ lần 2 (nhiệt
  độ 0,5, cảm xúc giữ nguyên).
- **Job cũ không tự sinh lại:** hash không đổi. Đánh dấu `tts_stale` hay chạy lại khâu tts cho câu cần sửa.
- **Lỗi cố hữu còn lại** (khoảng 6 % âm tiết) không sửa được bằng sinh lại hay đổi cấu hình suy luận:
  - "ngươi", "ta" và tên Hán Việt hay gặp trong phim cổ trang.
  - Hướng sửa: fine-tune thêm IndexTTS 2.5 trên lời thoại phim lồng tiếng có các từ này, hoặc mở rộng tokenizer
    cho tiếng Việt rồi huấn luyện lại (tốn hơn nhiều).
  - Trong lúc chờ, người dùng sửa lời ở trang Duyệt phụ đề (ví dụ "ngươi" thành "ngài", "cậu" tuỳ vai vế) rồi sinh
    lại câu.
- Các phép đo và file nghe: `/data2t/ViDub/data/eval/ngong/` (manifest có bản chép của ba giám khảo) và
  `/data2t/ViDub/data/eval/ab/<job>/ngong/{truoc,sau}/`.
