# 0993. Ngân sách độ dài lời Việt tính bằng âm tiết

- Trạng thái: chấp nhận (13/10/2026, theo yêu cầu "dịch theo âm tiết, không ngắn hơn nhiều so với câu gốc");
  mục 2 `vi_max_syllables` sửa bởi ADR 0998 (tối đa theo thời gian nói thật và nhịp nói của hai ngôn ngữ)
- Phạm vi: dubcore (translate, tts/stage, mock), schemas/job.schema.json, server (segments, review, job_views,
  jobfile_sync, orchestrator, runner, migration 0005), web (Duyệt phụ đề)

## Bối cảnh

Kế hoạch giới hạn lời Việt bằng `vi_max_chars = round(độ dài khe × 17 ký tự/giây)` và prompt "Tối đa N ký tự".
Ký tự không phải thứ TTS đọc: giọng Việt đọc theo âm tiết (indextts25_vi đo được 0,24 giây mỗi âm tiết,
`stages.tts.duration.sec_per_syllable`; indextts2_vi 0,27; f5tts_vi, vixtts, mms 0,22), một chữ số như "19" đọc
thành hai âm tiết, dấu câu không đọc. Hậu kiểm chỉ chặn trên nên bản dịch hay ngắn hơn hẳn câu gốc, giọng Việt kết
thúc sớm để lại khoảng lặng.

## Quyết định

1. Đếm âm tiết (`dubcore.translate.budget.count_syllables`) trên văn bản SAU `normalize_vi` (cùng hàm khâu tts):
   số, ngày giờ, đơn vị, tiền, chữ viết tắt tính như khi đọc; dấu câu không tính; mỗi tiếng tiếng Việt là một âm
   tiết; tên nước ngoài đếm theo cụm nguyên âm, bỏ "e" câm cuối ("Steve" 1, "VisionQuest" 3); chữ viết tắt viết hoa
   2–3 chữ cái không phải âm tiết tiếng Việt đọc từng chữ ("FBI" 3). Bản TypeScript `web/src/shared/syllables.ts`
   (gồm cả đọc số tới hàng tỷ); hai bên cùng kiểm với `schemas/fixtures/text/vi_syllables.json` (140 câu, sinh bằng
   `scripts/gen_vi_syllables.py`).
2. Ngân sách mỗi câu:
   - `vi_max_syllables = floor(độ dài khe / sec_per_syllable)`, ít nhất 1; `sec_per_syllable` của khối tts sau
     profile và preset `options.tts.adapter` của job (`resolve_sec_per_syllable`; `dubcore.run` ghi vào
     `cfg["tts_sec_per_syllable"]` cho khâu translate và các tác vụ của nó), thiếu thì 0,24.
   - `vi_min_syllables = max(1, ceil(min_fill × floor(thời gian nói / sec_per_syllable)))`, `min_fill` là
     `options.translation.min_fill` (mặc định 0,7), và không quá 1,5 lần số âm tiết của câu gốc.
   - **Lệch so với yêu cầu ban đầu** (`ceil(0,7 × vi_max_syllables)`): "thời gian nói" lấy từ mốc từng từ của asr
     (các từ cách nhau dưới 1 giây gộp một đoạn, khoảng lặng từ 1 giây bỏ ra; không có mốc từ thì là cả khe), và có
     trần theo độ dài câu gốc. Lý do: chạy thật trên trailer VisionQuest với công thức theo cả khe, ba câu có khe dài
     vì nhạc và khoảng lặng ("Have these memories" trong khe 15 giây, "I likely won't win…" 21 giây, câu 17,7 giây
     có quãng lặng 10,8 giây) bị LLM kéo dài thành 48–62 âm tiết và **thêm ý không có trong câu gốc**. Với mức tối
     thiểu theo thời gian nói, cả 18 câu nằm trong khoảng và không câu nào thêm ý. Câu nói kín khe, không có quãng
     lặng dài thì vẫn đúng `ceil(0,7 × vi_max_syllables)`.
   - `vi_max_chars` vẫn tính và lưu để tương thích; prompt và hậu kiểm dùng âm tiết.
3. Prompt dịch: mỗi câu ghi "Khoảng {min}–{max} âm tiết (tối đa {max})"; quy tắc hệ thống: dịch theo ý như lời
   thoại tự nhiên, không dịch từng chữ; nói đủ ý để lấp gần hết thời gian câu gốc; tuyệt đối không vượt tối đa; muốn
   dài hơn thì nói đầy đủ, tự nhiên hơn, không thêm thông tin, không thêm từ đệm. Ví dụ trong prompt và prompt rút
   gọn cũng theo âm tiết.
4. Hậu kiểm (`fit_lengths`, dùng chung cho khâu translate và tác vụ retranslate): vượt tối đa thì rút gọn tối đa
   2 lần, nhận bản ít âm tiết hơn; dưới tối thiểu thì dịch lại MỘT lần với lời nhắc "đầy đủ, tự nhiên hơn, cùng ý"
   kèm bản trước và số âm tiết, nhận bản nhiều âm tiết hơn mà không vượt tối đa và không làm lệch xưng hô; vẫn ngắn
   thì giữ và gắn `flags.too_short = true` (không làm hỏng khâu). Tác vụ shorten nhận `max_syllables` của từng câu.
5. job.json (thêm, tương thích ngược): `segments[].vi_max_syllables`, `vi_min_syllables`, `flags.too_short`,
   `options.translation.min_fill`, `task_params.<câu>.max_syllables`.
6. Máy chủ: cột `segments.vi_max_syllables`, `vi_min_syllables` (migration 0005, NULL với câu dịch trước bản này:
   API tính lại bằng cùng hàm khi đọc); Segment có `vi_max_syllables`, `vi_min_syllables`, `flags.too_short`; cờ
   `too_long`/`too_short` tính khi đọc theo số âm tiết của `vi` (cả ngay sau PATCH); lọc `?flag=too_short`; cảnh báo
   VI_TOO_LONG của approve theo âm tiết ("Bản dịch 14 âm tiết, vượt tối đa 11 âm tiết"); runner ghi `task_params`
   của shorten theo số của từng câu (trước đây ghi cả bảng `{seg_id: n}`, sai schema) và `still_too_long` lấy từ
   `flags.too_long` khâu shorten ghi.
7. Web: thanh độ dài "{n} / {max} âm tiết" với ba trạng thái Vừa khít, Hơi ngắn (n < min, màu cảnh báo, chỉ nhắc),
   Quá dài (n > max); lời báo câu quá dài và nút nhảy tới câu dùng số âm tiết.

## Hệ quả

- Bản dịch dài hơn trước ở câu nói kín khe (thực tế: 1–5 âm tiết mỗi câu), giọng Việt lấp khe tốt hơn; câu có
  khe dài vì lặng/nhạc không bị kéo dài.
- Profile dev: adapter dịch mock ghép thêm vị ngữ tới mức tối thiểu và bỏ chữ tới mức tối đa theo âm tiết.
- Đổi luật đếm phải sửa cả Python và TypeScript rồi sinh lại fixture; test hai bên báo khi lệch.
