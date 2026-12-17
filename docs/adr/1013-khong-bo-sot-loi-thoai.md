# 1013. Không bỏ sót lời thoại: lượt chép lại thứ hai, uncovered_speech và phát giọng gốc thay cho im lặng

- Trạng thái: chấp nhận (24/11/2026, một phần của "lồng tiếng trước, sửa sau", ADR 1010)
- Phạm vi: dubcore/dubcore/adapters/asr/faster_whisper.py, dubcore/dubcore/audio/asr.py, dubcore/dubcore/mix/render.py,
  dubcore/dubcore/mix/stage.py, schemas/job.schema.json (thêm `uncovered_speech`, `outputs.original_voice`),
  configs/pipeline.yaml (`stages.asr.params.recover_relaxed`, `stages.mix.original_fallback`); bổ sung ADR 0706 (chép lại vùng bị sót) và ADR 0997
  (giữ tiếng gốc)

## Bối cảnh

- Từ ADR 1010 job chạy một mạch extract → … → mix, không ai duyệt trước khi ra phim. Lời mà khâu asr không
  biến thành câu thì không được dịch, không được lồng tiếng, và khâu mix chỉ đặt giọng Việt lên nhạc nền: chỗ đó
  trong phim lồng tiếng là im lặng trong khi diễn viên đang nói. Trên tập Ninjago nhãn tay (ADR 1005) 93/458 s
  lời không có câu ASR nào phủ.
- Bước chép lại của ADR 0706 chỉ xét vùng có tiếng (VAD Silero ngưỡng 0,5) dài từ 0,8 s, chép lại mỗi vùng một
  lần; vùng vẫn sót thì không ai biết. Lời nhỏ, lời lẫn tiếng động mà VAD ngưỡng 0,5 bỏ qua thì chế độ theo lô
  không bao giờ đưa vào Whisper.
- Trước ADR 1010, approve chặn câu thiếu lời Việt nên khâu mix không gặp câu chưa có giọng; nay câu thiếu lời
  Việt (dịch lỗi, người dùng xoá lời) hoặc thiếu giọng (tts bỏ qua) vẫn tới khâu mix.

## Đo trước khi làm

Bộ đo (CPU int8, P-core, `source_lang` ép đúng ngôn ngữ; mỗi clip chạy lượt theo lô MỘT lần rồi áp code cũ (HEAD)
và code mới lên cùng kết quả đó, vì kết quả lượt theo lô int8 còn dao động giữa các lần chạy khi máy tải nặng):
clip_30s_en/zh (ground truth), job_2vvtd5nk (Inside Out, 145 s, vocals của RoFormer; 52 câu người dùng đã xem lại
làm ground truth), và 8 đoạn phim thật trong ~/Downloads/VideoFilm (4 tiếng Anh: Turning Red trailer, Encanto,
How to Train Your Dragon, Big Hero 6; 4 tiếng Trung: Diên Hi Công Lược, Quân Sư Liên Minh, Hoa Mộc Lan 2009,
Phong Thần trailer; vocals tách bằng htdemucs CPU như cpu_debug). Không có ground truth cho 8 đoạn này nên đo
"lời chưa có câu" bằng VAD: phần có tiếng theo Silero (không đệm) không câu nào phủ (câu nới 0,2 s), đoạn từ
0,3 s.

Số đo với faster-whisper-large-v3 (model của gpu12) chạy CPU int8, 11 clip, 1 133 s audio, 440 s lời theo VAD
0,5. "Lời chưa có câu" = giây (số đoạn); "GT sót" = giây lời trong ground truth nằm ngoài mọi câu nới 0,3 s.

| Clip | Dài (s) | Lời VAD (s) | Trước: câu / lời chưa có câu | Sau: câu / lời chưa có câu | Câu lượt hai thêm |
|---|---|---|---|---|---|
| clip_30s_en (GT sót 1,73 → 1,73 s) | 30 | 21,0 | 6 / 0,51 (1) | 6 / 0,51 (1) | |
| clip_30s_zh (GT sót 1,09 → 1,09 s) | 30 | 19,6 | 9 / 0 | 9 / 0 | |
| Inside Out job (GT sót 0,82 → 0,82 s) | 145 | 81,5 | 41 / 2,98 (4) | 44 / 1,92 (3) | "Sure did.", "shut up!", "Fire!" |
| Turning Red trailer | 145 | 66,5 | 29 / 3,00 (6) | 30 / 2,60 (5) | "quirk" |
| Encanto | 111 | 16,4 | 3 / 0 | 4 / 0 | "I'm" |
| How to Train Your Dragon | 100 | 67,5 | 38 / 0,34 (1) | 40 / 0 | "there's", "death" |
| Big Hero 6 | 162 | 40,0 | 18 / 0,97 (2) | 18 / 0,97 (2) | |
| Diên Hi Công Lược | 60 | 15,0 | 15 / 0 | 15 / 0 | |
| Quân Sư Liên Minh | 138 | 43,9 | 41 / 0 | 42 / 0 | "儿子" |
| Hoa Mộc Lan 2009 | 107 | 24,1 | 12 / 0 | 12 / 0 | |
| Phong Thần trailer | 105 | 44,8 | 34 / 1,18 (2) | 34 / 1,18 (2) | |
| Tổng | 1 133 | 440,3 | 246 / 8,98 (97,96 % lời có câu) | 254 / 7,18 (98,37 %) | 8 câu |

- Trên các clip có sẵn, lượt theo lô + ADR 0706 đã phủ khoảng 98 % lời mà VAD 0,5 thấy; không tái hiện được mức sót
  của Ninjago (dữ liệu nhãn tay không còn trên máy). Phần lời bị bỏ chủ yếu nằm DƯỚI ngưỡng VAD 0,5 (lời ngắn, hét,
  lẫn tiếng động): chế độ theo lô không bao giờ đưa vào Whisper, còn ADR 0706 cũng tìm phần sót bằng cùng VAD đó.
  Hạ ngưỡng VAD của Silero (job: 81,5 s lời ở 0,5; 86,2 s ở 0,35; 97,6 s ở 0,2) cho thấy phần đó.
- Lượt hai (bản đầu, mỗi phần sót một cửa sổ) thử ba ngưỡng tìm phần sót trên bộ vocals với faster-whisper-small:
  0,5 chỉ thêm 1 câu cho 11 clip; 0,35 thêm 2; 0,25 thêm 11. Ở job Inside Out, "shut up!" (Riley, 106,3 s,
  xác suất từ 0,99) và "Sure did." (21,5 s) là lời thật mà cả bản ASR lẫn 52 câu người dùng đã xem lại đều
  thiếu; "儿子", "shut up!" được cả bản small và large nghe ra ở cùng mốc.
- Không câu nào lượt hai thêm là câu ảo giác quen thuộc hay lặp câu kề; các câu bị lọc trên bộ vocals: "AHHHHH!"
  (xác suất 0,33), "He's" (0,37), "Make" (0,40), "you're" (0,49), "part" (0,32), "你們" (0,28), "你们" (0,07),
  "不" (0,21), "something's" (lặp câu kề "Something's wrong."). Clip sạch (clip_30s_en/zh) không thêm câu nào.
- Thời gian (CPU int8 large-v3, máy đang chạy tải khác): lượt theo lô 268 s cho 1 133 s audio; lượt một cũ 78 s;
  lượt hai mỗi phần sót một cửa sổ 266 s, ghép phần sót vào cửa sổ 30 s (bản chọn) 55 s; tổng chép lại 78 → 141 s
  (khâu asr cả thảy khoảng +18 % trên CPU). Mỗi lượt VAD Silero thêm khoảng 0,2 s cho 145 s audio.

## Quyết định

### 1. Lượt hai nới lỏng trong adapter asr.faster_whisper

- VAD chạy một lần với `speech_pad_ms=0` (vùng có tiếng thật, không đệm); lượt một (ADR 0706) dùng vùng đó đệm
  lại 0,4 s (`pad_spans`), đúng phần chế độ theo lô đưa vào Whisper. Câu lượt một qua `recovery_problem` (không
  xét câu kề vì lát của lượt một không chứa lời câu kề; tiếng gọi lặp "Mirabel!" là lời thật).
- **Lượt hai** (`recover_relaxed: true`, mặc định) sau lượt một:
  - Tìm phần sót bằng VAD ngưỡng `RELAXED_VAD_THRESHOLD` = 0,25 (thấp hơn 0,5 của chế độ theo lô, để nghe cả lời
    nhỏ, lời lẫn tiếng động), câu đã có coi như phủ thêm 0,2 s mỗi bên, nối phần cách nhau ≤ 0,5 s, giữ phần từ
    0,3 s (ngắn hơn hẳn 0,8 s của lượt một).
  - Mỗi phần sót một lát rộng thêm tối đa 1 s ngữ cảnh mỗi bên (không quá nửa khoảng tới phần sót kề; phần sót
    dài hơn 26 s được chia). Các lát được ghép (theo thứ tự, lặng 0,6 s giữa hai lát) thành gói tối đa 28 s, mỗi
    gói một cửa sổ Whisper: Whisper luôn mã hoá đủ 30 s cho mỗi cửa sổ, nên một cửa sổ cho mỗi phần sót ngắn tốn
    gần bằng cả lượt theo lô (266 s so với 268 s ở bảng trên), ghép lại còn 55 s, như chế độ theo lô vẫn gộp các
    vùng VAD.
  - Chép lại MỘT lần theo lô (`BatchedInferencePipeline.transcribe` trên mảng ghép, `clip_timestamps` là các gói,
    `vad_filter=False`, `without_timestamps=True`: mỗi gói ra đúng một câu nên không rơi câu cuối;
    `word_timestamps=True`), cùng ngôn ngữ, nhiệt độ 0, beam như lượt chính, nên chạy lại ra cùng kết quả. Mốc
    từ được đổi từ mảng ghép về mốc của cả file; chỉ giữ các từ có tâm nằm trong phần sót (nới 0,1 s), nên lời
    câu kề lọt vào lát và từ rơi vào khoảng lặng chèn thêm bị bỏ. Lời của câu là các từ nối lại.
  - **Chặn ảo giác** (câu bị bỏ, ghi log INFO kèm lý do): xác suất trung bình các từ giữ lại < 0,5 (no_speech_prob,
    avg_logprob là của cả gói nên không dùng); lời lặp vòng (tỉ lệ nén zlib > 2,4 với từ 3 từ khác nhau; "ha ha
    ha…" một từ thì giữ để khâu dịch nhận là câu không lời); câu quen thuộc Whisper tự sinh trên đoạn lặng/nhạc
    ("Thanks for watching", "Subtitles by…", "请不吝点赞订阅…", "字幕由…", "谢谢观看"…); lặp lời câu kề trong
    3 s (trùng hẳn, hoặc chuỗi con từ 8 chữ).
  - Câu mới gộp vào, sắp theo thời gian, đánh số lại; các khâu sau (căn mốc, chia lại câu, diarize) xử lý như câu
    thường.
- Kết quả adapter là `WhisperAsrResult` (lớp con của AsrResult) có thêm `speech`: vùng có tiếng VAD ngưỡng 0,5,
  không đệm. Không sửa Protocol ASR: run_asr đọc `getattr(res, "speech", None)`, adapter khác (mock) không có thì
  coi như không biết.

### 2. `uncovered_speech` trong job.json (khâu asr ghi)

- Dạng: mảng `[{"start": giây, "end": giây}]` ở gốc job.json (`$defs/span`), theo thời gian, làm tròn 10 ms,
  mỗi đoạn từ 0,3 s. Là phần của `speech` (ngưỡng 0,5) không câu cuối cùng nào phủ (sau căn mốc và chia lại câu,
  câu nới 0,2 s mỗi bên, nối đoạn cách nhau ≤ 0,3 s). Chạy lại asr thì thay. Adapter không có VAD thì `[]`.
- Ngưỡng 0,5 (không phải 0,25) để con số "N giây lời chưa nhận ra" không bị phồng bởi tiếng thở, tiếng động.
- Server xuất job.json từ CSDL vẫn giữ trường lạ ở gốc file (jobfile_sync.export_job_json gộp `existing`), nên
  trường này còn tới khâu mix sau các lần sửa.

### 3. Khâu mix phát giọng gốc thay cho im lặng

- `has_vi_voice(seg)`: câu được lồng tiếng khi không `keep_original`, có lời Việt (chuỗi khác rỗng) và có
  `tts.audio`. `job_clips` chỉ lấy các câu này (trước đây câu đã mất lời Việt mà còn khối tts cũ vẫn bị đọc).
  `tts.audio` có ghi mà thiếu file vẫn là lỗi STAGE_FAILED như cũ.
- `original_voice(job)` thay `keep_spans(job)` trong `mix_and_render`: giọng gốc (stems/vocals.wav) được phát ở
  (a) câu `keep_original` (ADR 0997), (b) câu không keep_original mà không có giọng Việt (chưa có lời Việt hoặc
  chưa có `tts.audio`), (c) các đoạn `uncovered_speech`. Cùng cơ chế ADR 0997: đệm 0,1 s, gộp, cắt quanh
  [start, end] của mọi câu có giọng Việt (giọng gốc và giọng Việt không phát chồng ở cùng câu, kể cả khi người
  dùng thêm câu mới vào chỗ uncovered), fade 30 ms, chỉnh mức theo giọng Việt, nhạc nền được hạ như câu lồng tiếng.
- Kết quả: `outputs.original_voice = {"spans": [{start, end}], "segment_ids": [id câu thuộc (b)]}` trong job.json;
  `mix_and_render` trả thêm `original_voice`, `keep_spans` nay là mọi khoảng phát giọng gốc.
- `stages.mix.original_fallback: false` trở lại cách cũ (chỉ câu keep_original). Thiếu stems/vocals.wav thì chỉ
  cảnh báo, bản trộn chỉ có nhạc nền ở các chỗ đó như trước.
- Phụ đề không đổi: câu không có lời Việt không có khối phụ đề tiếng Việt ("both" chỉ còn câu gốc); câu có lời
  Việt mà chưa có giọng vẫn có phụ đề tiếng Việt (nghĩa của câu gốc đang phát).

## Hệ quả

- Thêm 8 câu trên 1 133 s phim (large-v3), lời có câu theo VAD 0,5 từ 97,96 % lên 98,37 %; clip sạch không đổi.
  Phép thử khó hơn (chạy thẳng trên tiếng gốc chưa tách giọng, có nhạc; faster-whisper-small, 9 clip): lượt hai
  thêm 10 câu ngắn ("No.", "should have known.", "子", "胜"…), bỏ 7 câu ("What?" 0,16, "河" 0,27, "helicopter"
  0,50…), không câu nào là câu ảo giác quen thuộc.
- Chi phí lượt hai là số gói (tổng độ dài các lát chia 28 s) cửa sổ Whisper chạy theo lô, cộng một lượt VAD;
  trên CPU large-v3 khoảng 5 % thời gian thực (55 s cho 1 133 s audio), faster-whisper-small khoảng 1 s cho mỗi
  clip 2 phút. Chưa đo trên GPU (GPU máy dev đang dùng cho dịch vụ khác).
- Câu lượt hai có xác suất từ 0,5–0,6 mang `flags.low_confidence` (ngưỡng 0,6 của khâu asr), nên người dùng thấy
  ngay câu nên nghe lại.
- Câu do lượt hai thêm thường ngắn (một hai từ, tiếng gọi, câu hét) và có thể nghe sai tên riêng ("Virabelle!"
  thay "Mirabel!"): người dùng sửa như câu thường. Câu bị lọc thì vẫn nằm trong `uncovered_speech` (nếu VAD ngưỡng
  0,5 coi là lời) và được phát giọng gốc, nên lọc nhầm chỉ mất phần lồng tiếng, không mất tiếng.
- Đoạn `uncovered_speech` có thể là tiếng không lời (tiếng thở mạnh, tiếng hét không thành chữ, tiếng hát): phát
  giọng gốc ở đó gần với phim gốc hơn im lặng; con số trên giao diện nên gọi là "lời chưa nhận ra" để người dùng
  nghe lại rồi thêm câu nếu cần.
- Server/web: hiển thị "N giây lời chưa nhận ra" từ `uncovered_speech` trừ đi các câu hiện có (người dùng có thể
  đã thêm câu; dùng `dubcore.audio.asr.uncovered_speech(spans, segments, duration)`), mỗi đoạn nhảy tới
  `start`; đánh dấu câu trong `outputs.original_voice.segment_ids` là "đang phát tiếng gốc (chưa có giọng Việt)";
  trình trộn track trên web dùng `outputs.original_voice.spans` cho track giọng gốc.
