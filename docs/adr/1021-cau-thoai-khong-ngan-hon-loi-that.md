# 1021. Câu thoại không ngắn hơn lời thật: mốc từ theo giọng và lấp lỗ sau căn mốc

- Trạng thái: chấp nhận (26/11/2026). Đã đo ở khâu asr; chưa chạy lại tts, mix để đo `bench sync` đầu cuối (cần GPU).
- Phạm vi: dubcore (`audio/gaps.py` mới, `audio/asr.py`, `adapters/asr/faster_whisper.py`), configs
  (`stages.asr.voice_timing`, `stages.asr.params.fill_gaps`). Bổ sung ADR 1013 (lượt hai, uncovered_speech) và các ADR
  dùng mốc từ: 0993, 0998 (ngân sách âm tiết), 1008 (cửa sổ nói), 1016 (cụm lời).

## Bối cảnh

Người dùng báo "ASR bỏ lỡ nhiều câu thoại, câu bị ngắn hơn thực tế". Đo trên job_jqnqddf3 (phim cổ trang 5 phút,
đã mix) bằng `bench sync` và một phép phân rã từng khung 50 ms: diễn viên có tiếng 157,7 s, trong đó **45,1 s không
có giọng Việt**:

| Chỗ | Giây |
|---|---|
| Trong câu, rơi vào "chỗ ngừng" giữa hai cụm lời mà diễn viên vẫn đang phát âm | 11,6 |
| Trong câu, giọng Việt của cụm ngắn hơn cụm gốc (và sau khi giọng Việt dứt) | 12,3 |
| Ngoài câu, trong 1 s sau mép cuối câu | 12,4 |
| Ngoài câu, trong 1 s trước mép đầu câu | 4,7 |
| Ngoài câu, xa mọi câu (lời bị sót, thở, khóc) | 4,2 |

Nguyên nhân, theo thứ tự ảnh hưởng:

1. **Mốc từ hụt so với lời thật.** Căn mốc CTC (WhisperX, wav2vec2) chỉ chắc chỗ bắt đầu một chữ; phần ngân phía
   sau bị gán "blank", nên chữ trước chỗ ngừng hay cuối câu chỉ còn 20–60 ms ("说[55,76-55,78]", "为[251,35-251,37]",
   "郡主[276,43-276,46]") trong khi diễn viên ngân thêm 0,4–1 s. Mọi khâu sau đo bằng mốc từ: cửa sổ nói và độ dài
   đích của giọng Việt (ADR 1008), thời gian nói của ngân sách âm tiết (ADR 0993, 0998), cụm lời và chỗ đặt mảnh
   (ADR 1016). Vì vậy câu Việt được dịch ngắn hơn ("中午的菜肴要更换吗?" 9 chữ chỉ được tối đa 4 âm tiết: "Đổi
   món trưa không?"), dứt sớm, và để trống tiếng ở các chỗ ngừng giả.
2. **Lời bị cắt khỏi Whisper.** Chế độ theo lô của faster-whisper (`collect_chunks`) CẮT BỎ phần VAD Silero
   (ngưỡng 0,5) không coi là lời rồi nối các vùng còn lại thành cửa sổ 30 s. Lời nhỏ, lời đang khóc, tiếng hét
   ngắn có xác suất Silero 0,14–0,56 (ví dụ "一切都要讓步" 0,42 dù to -30 dBFS) nên không bao giờ tới Whisper. Mốc
   trả về mốc gốc nên câu trải qua cả đoạn bị cắt ("最[10,72-11,52] 让[18,66-18,88]"); lượt hai (ADR 1013) tìm
   lỗ theo mốc CÂU nên không thấy, và `uncovered_speech` báo 0,0 s ở clip sót 4 câu.

## Đo

Bộ đánh giá dựng từ phụ đề cứng (dò lúc phụ đề xuất hiện/đổi chữ, OCR tesseract), 12 đoạn phim Trung trong
VideoFilm (ZH02, 04, 07, 12, 13, 15, 16, 17, 20, 21, 29, 33; sự kiện không phải lời như logo, chữ tiêu đề đã gắn nhãn
tay), job_jqnqddf3 (JQ) và job_2vvtd5nk (IO, tiếng Anh, 52 câu người dùng đã duyệt). Vocals của 12 đoạn tách bằng
htdemucs CPU; JQ, IO dùng vocals RoFormer của job. Whisper large-v3 int8 CPU, WhisperX CPU. Ba thước đo:

- câu phụ đề có lời ASR (từ ASR phủ từ 25% thời gian câu phụ đề);
- số chữ: chữ Hán ASR trong khung mỗi dòng phụ đề so với số chữ OCR (OCR sai chữ nhưng ít khi thiếu chữ), 4 nguồn có
  phụ đề giản thể đọc được (ZH15, 16, 17, JQ);
- tiếng diễn viên (vocals, -42 dBFS như `bench sync`) nằm trong cụm lời (nơi giọng Việt được đặt), 14 nguồn.

| | Gốc | Quyết định này |
|---|---|---|
| Câu phụ đề có lời ASR (13 nguồn, 609 câu) | 579 (95,1%), sót 30 | 599 (98,4%), sót 10 |
| Riêng ZH17 (cảnh hỗn loạn, la hét) | 40/53 | 50/53 |
| Số chữ ASR / chữ phụ đề: ZH15–17 | 85,8%, 22% dòng hụt quá 25% | 88,9%, 19% |
| Số chữ ASR / chữ phụ đề: JQ | 97,3% | 97,0% |
| Tiếng diễn viên trong cụm lời (14 nguồn) | 57,8% | 84,2% |
| Riêng JQ / IO | 73,8% / 81,3% | 91,9% / 92,4% |
| Diễn viên im trong cụm lời | 9,5% | 9,8% |
| Tổng độ dài đích giọng Việt | 1 116 s | 1 403 s |

Trên JQ, lời gần như đủ chữ (97%): "câu ngắn" ở job này chủ yếu do mốc thời gian (nguyên nhân 1). Ở cảnh khó
(ZH15–17) có thêm mất chữ (nguyên nhân 2). Phần im trong cụm lời không đổi, nghĩa là thời lượng thêm nằm đúng chỗ
diễn viên đang phát âm.

Đã thử và bỏ:

- Hạ ngưỡng VAD của lượt chính (0,35; 0,2): ZH02 + ZH04 từ 38 lên 39 và 40/44 câu, ít hơn lấp lỗ (42/44).
- Lấp lỗ trong adapter theo mốc từ THÔ của Whisper: mốc thô hay kéo một chữ qua cả đoạn bị cắt nên vẫn sót câu.
- Ghép lát vào cửa sổ 10 s hoặc không ghép: ZH02 29/29 và 28/29 câu, so với 28/29 của cửa sổ 28 s, nhưng tốn 2,6 và
  4,7 lần thời gian.
- Tìm lỗ TRƯỚC khi kéo mốc: phần ngân của chữ bị ép thành "lỗ", chép lại ra chữ trùng ("我就恨" rồi "恨", "端端妃",
  "只只不过"), 47 câu thêm trên 10 đoạn, nhiều mảnh. Kéo mốc trước: 24 câu thêm trên 14 nguồn, gần như đều là lời
  thật ("不会再有孩子了", "皇上", "害得…好苦啊", "大人莫不是忘了", "以三军为…棋盘").

## Quyết định

1. **Kéo mốc từ theo giọng** (`dubcore.audio.gaps.snap_to_voice`, `stages.asr.voice_timing`), chạy trong `run_asr`
   ngay sau căn mốc:
   - Khung 20 ms của vocals (16 kHz) là "có tiếng" khi to hơn mức lời của phim + `rel_db` (-18 dB; mức lời = trung vị
     dB các khung dưới từ đã chép) và cao hơn sàn nhiễu 10 dB.
   - Cuối mỗi từ kéo tới khi gặp quãng không tiếng từ `pause` (0,12 s), không quá đầu từ sau trừ 20 ms, mỗi từ trong
     câu thêm tối đa `word_ext` (0,8 s); từ cuối câu thêm tối đa `tail` (1,0 s), cách câu sau 50 ms. Đầu từ đầu câu
     kéo ngược tối đa `head` (0,5 s), không qua câu trước. Không bao giờ thu ngắn từ. Mốc câu nới theo từ.
   - Ngưỡng -18 dB chọn theo mô phỏng trên JQ: -15 dB cho 83%, -18 dB 86%, -22 dB 89% tiếng diễn viên trong cụm lời;
     -22 dB bắt đầu ăn vào tiếng thở và tiếng nền lọt vào stem.
   - Các khâu sau không đổi: cửa sổ nói, ngân sách âm tiết, cụm lời, độ dài đích, chỗ đặt mảnh tự theo mốc mới.
2. **Lấp lỗ sau căn mốc** (`stages.asr.params.fill_gaps`, mặc định true):
   - Lỗ (`gaps.find_gaps`) = vùng vocals có tiếng (cùng cách đo, ngưỡng -20 dB, lấp quãng lặng dưới 0,25 s) cộng vùng
     VAD 0,5 của adapter, trừ các TỪ (đã kéo mốc) nới 0,2 s; nối lỗ cách nhau tới 0,5 s, giữ lỗ từ 0,3 s.
   - `run_asr` nạp lại model ASR, gọi `FasterWhisperASR.transcribe_gaps`: như lượt hai (mỗi lỗ một lát có ngữ cảnh
     tối đa 1 s mỗi bên, ghép vào cửa sổ 28 s, chép MỘT lần theo lô, nhiệt độ 0, giữ từ có tâm trong lỗ). Câu mới được
     căn mốc, câu cũ có từ ở cả hai phía câu mới được tách (`split_around`) để chia lại câu nối từ đúng thứ tự, rồi kéo
     mốc lại cả bộ.
   - Bộ lọc câu chép thêm (ngoài các bộ lọc của ADR 1013): xác suất từ trung bình dưới 0,5; `echo_problem` với câu
     sẵn có (không xét các câu cùng lượt chép thêm, để giữ chuỗi gọi lặp "侍医 / 传侍医 / 快传侍医"): chỉ lặp 1–3 từ
     đứng ngay trước/sau trong 0,6 s; từ 60% chữ (tiếng Trung) hay từ (thứ tiếng khác) đã có trong câu sẵn có cách
     không quá 2,5 s; mảnh tới 2 chữ Hán (hoặc 1 từ) cách từ sẵn có dưới 0,3 s.
   - Câu ảo giác quen thuộc được tìm trên lời của CẢ cửa sổ trước khi chia về từng lát (`hallucinated_words`):
     "优优独播剧场——YoYo Television Series Exclusive" trải qua nhiều lát, chia rồi mới lọc thì mảnh nào cũng lọt.
     Thêm cụm "字幕志愿者", "独播剧场", "yoyotelevision", "televisionseriesexclusive", "不代表本台立场", "感谢收看".
   - Adapter không có `fill_gaps`/`transcribe_gaps` (mock) thì bỏ bước này.
3. Thứ tự trong `run_asr`: chép → căn mốc → kéo mốc → tìm lỗ, chép lỗ, căn mốc câu mới, tách, kéo mốc lại → chia lại
   câu (`_resegment`) → `uncovered_speech`.

## Hệ quả

- Câu Việt nhận thời gian nói và ngân sách âm tiết theo lời thật; số chỗ ngừng giả giảm (JQ 49 → 46, ZH15 60 → 29).
  Job chạy trước thay đổi này giữ mốc cũ cho tới khi chạy lại khâu asr.
- Chi phí: bước lấp lỗ khoảng 30 s mỗi đoạn trên CPU int8 (23% thời gian khâu asr trên 14 nguồn, phần lớn là nạp lại
  Whisper và bộ căn mốc từ ổ HDD); không có lỗ thì không nạp lại. Kéo mốc là phép tính numpy.
- Rủi ro đã biết: tiếng thở, tiếng cười ngay sau lời có thể bị tính vào chữ cuối (giới hạn 1 s; câu không lời vẫn
  được LLM tách và giữ tiếng gốc theo ADR 1017). Stem vocals có nhạc có lời (ZH07, ZH12) thì phần tiếng diễn viên nằm
  ngoài cụm lời vẫn lớn. Lấp lỗ còn thêm vài chữ đơn đứng riêng nghe sai ("你" ở chỗ "侍医").
- Chưa giải quyết: Whisper nghe sai chữ trong câu ("最让朕觉得匪夷所思的是" → "最让人觉得费力是"; ZH15–17 còn 11%
  chữ thiếu); `uncovered_speech` vẫn tính theo VAD 0,5. Cần đo đầu cuối (dịch, tts, mix, `bench sync`) trên bản sao
  job trước khi coi các số trên là chất lượng bản lồng tiếng.
