# 0997. Dịch theo văn nói đời thường và giữ tiếng gốc cho câu không lời

- Trạng thái: chấp nhận (13/10/2026, theo yêu cầu "các phần dịch cần dịch theo phong cách văn nói đời thường,
  các âm thanh như tiếng hét, tiếng cảm thán thì không cần dịch")
- Phạm vi: dubcore (translate/prompts, translate/nonverbal, translate/core, translate/stage, tts/stage, mix,
  adapters/mix/ffmpeg_mix, mix/subtitles), schemas/job.schema.json và fixture, server (migration 0006, models,
  jobfile_sync, segments, review, job_views, orchestrator, outputs), web (Duyệt phụ đề, trình trộn track, phụ đề)

## Bối cảnh

1. Bản dịch của khâu translate đúng nghĩa nhưng nghe như văn viết: nhiều từ Hán Việt nặng ("phẩm hạnh", "không
   tưởng", "hiểm họa"), câu bê nguyên cấu trúc tiếng Anh ("Tôi có ký ức của anh ta"), "một cách", chuỗi "của", thiếu
   tiểu từ cuối câu. Lời lồng tiếng cần nghe như người Việt nói thật trong phim.
2. Câu chỉ là tiếng hét, tiếng cười, tiếng thở, cảm thán ("Aaargh!", "Hahaha", "啊——", "[screams]") vẫn bị dịch rồi
   đọc bằng TTS ("Á á á!"): tốn lượt LLM, giọng TTS đọc tiếng hét rất giả, và mất tiếng thật của diễn viên.

## Quyết định

### 1. Prompt văn nói đời thường (`dubcore/translate/prompts.py`)

- `SPOKEN_STYLE` nằm trong prompt hệ thống của `translate_messages` (dùng cho khâu dịch, retranslate, dịch lại đầy
  đủ hơn): câu ngắn, khẩu ngữ; tiểu từ cuối câu khi hợp ngữ cảnh (à, ư, nhé, nhỉ, đấy, chứ, mà, thôi, cơ, hả,
  vậy), không lạm dụng; tránh văn viết, văn chương, Hán Việt nặng trừ khi nhân vật hay hoàn cảnh trang trọng (kèm
  ba cặp ví dụ của người dùng); không dịch kiểu máy (động từ, đại từ hợp ngữ cảnh: "have" không mặc định là "có",
  người thứ ba thân quen là "cậu ấy" chứ không phải "anh ta"; ví dụ "I have his memories" → "Tôi mang ký ức của
  cậu ấy"), không "một cách", không chuỗi "của", tránh bị động và đại từ thừa; giữ nguyên độ mạnh của cảm xúc và
  câu chửi; dịch theo ý.
- `STYLE_EXAMPLES`: 6 cặp gọn (4 nguồn tiếng Anh, 2 tiếng Trung) dạng "Gốc | Tránh | Nên", chỉ bản "Nên" là câu
  trả lời. Ví dụ tự viết, không lấy từ phim thật để không lệch đánh giá. Ví dụ hỏi đáp JSON đổi "Anh bận ở chỗ làm."
  thành "Anh đi làm mà.".
- Giữ nguyên mọi luật cũ: xưng hô đúng ma trận (từ gọi, từ tự xưng), ngân sách âm tiết (ADR 0993, 0998), thuật
  ngữ và tên, không chữ Hán, chỉ trả JSON. `shorten_messages` nhắc giữ văn nói khi rút gọn. Prompt hệ thống dài
  khoảng 4 000 ký tự (vừa ngữ cảnh 8 192 token của bản GGUF).

### 2. Câu không lời giữ tiếng gốc

- **Luật** (`dubcore.translate.nonverbal.is_nonverbal`, hàm thuần): bỏ mô tả âm thanh trong ngoặc
  (`[...]`, `(...)`, `（...）`, `【...】`, `*...*`) và lời hát giữa hai dấu ♪; câu chỉ còn dấu câu là không lời.
  Phần còn lại: mọi từ Latin phải là thán từ tiếng Anh (bảng `EN_INTERJECTIONS`; dạng kéo dài chỉ gộp về thán từ:
  "Aaaaah" → "ah", "Hmmmm" → "hm", còn "Nooooo" → "no" không thuộc bảng nên vẫn có lời; tiếng cười lặp "hahaha",
  "muahaha") và mọi chuỗi chữ Hán phải ghép hết được từ thán từ tiếng Trung (`ZH_INTERJECTIONS`, lặp tuỳ ý;
  "嘿" chỉ tính khi cả câu toàn "嘿" vì hay dùng để gọi người). Từ một chữ có nghĩa (No, Yes, Yeah, Hey, Stop,
  Help, Wait, 不, 好, 喂, 走, 救命) không thuộc bảng; câu lẫn thán từ với lời có nghĩa ("Oh, no!") dịch bình thường.
- **LLM là tín hiệu thứ hai**: khi `TranslateContext.allow_keep` (khâu dịch), prompt cho phép trả đúng `"<GIỮ>"`
  cho câu chỉ là âm thanh mà luật chưa bắt ("Hnnngh rrrah!"). Chỉ nhận khi câu gốc ngắn (`llm_keep_allowed`: tối
  đa 3 từ Latin và 4 chữ Hán) và người dùng chưa yêu cầu dịch câu đó; không thì hỏi lại riêng câu đó với lời nhắc
  phải dịch (`MUST_TRANSLATE_NOTE`), vẫn "<GIỮ>" thì lỗi `EMPTY_TRANSLATION` như câu trả lời rỗng. Bản rút gọn hay
  bản đầy đủ hơn là "<GIỮ>" thì bỏ. Retranslate ("Dịch giúp tôi", "Dịch câu này", dịch lại sau khi duyệt ma trận)
  tắt quyền này.
- **Dữ liệu** (job.json, bổ sung): `segments[].keep_original` (bool), `keep_original_by` (`rule` | `llm` | `user`
  | null), `vi` là **null** (theo quy ước "null là chưa/không có lời Việt" của schema, không dùng chuỗi rỗng),
  `translation.reason = "nonverbal"`, cờ `too_long`/`too_short`/`address_mismatch` false. CSDL: cột
  `segments.keep_original BOOLEAN NOT NULL DEFAULT false` và `segments.keep_original_by TEXT NULL` có CHECK
  (migration `0006_keep_original`, nối sau `0005_syllables`). **Lệch so với yêu cầu**: thêm `keep_original_by` để
  khâu dịch không đổi quyết định của người dùng (người dùng bấm "Dịch câu này" thì lần dịch sau không đánh dấu lại
  câu đó; người dùng bấm "Giữ tiếng gốc" thì không bị dịch lại).
- **Khâu translate**: trước khi gọi adapter, câu cần dịch trong lượt này mà luật nhận ra (và người dùng chưa quyết)
  được giữ tiếng gốc ngay, không tốn lượt LLM; vẫn nằm trong ngữ cảnh trước/sau của lô để LLM hiểu mạch. Câu
  `keep_original` không dịch, không hậu kiểm xưng hô và độ dài; ngân sách âm tiết vẫn ghi để API có số. Luật chỉ
  áp cho câu cần dịch trong lượt chạy (câu đã dịch và không stale giữ nguyên); rerun từ translate xét lại câu do
  luật hay LLM giữ (`_clear_translations`), quyết định của người dùng thì giữ.
- **Khâu tts**: bỏ qua câu `keep_original` (không sinh clip, không cảnh báo thiếu lời); `synthesize` câu đó báo
  `NO_VI`.
- **Khâu mix**: câu `keep_original` không có clip giọng Việt (kể cả còn khối tts cũ). `keep_spans(job)`: khoảng
  [start − 0,1 giây, end + 0,1 giây], gộp khoảng chồng nhau, rồi cắt bỏ mọi phần chồng lên [start, end] của câu
  không giữ tiếng gốc (giọng gốc của câu đã lồng tiếng không lọt ra; đệm sau dừng đúng ở đầu câu lồng tiếng kế
  tiếp), bỏ đoạn ngắn dưới 50 ms. Adapter `ffmpeg_mix` cắt đúng các khoảng đó từ `stems/vocals.wav` bằng ffmpeg,
  fade vào/ra 30 ms (`keep_original_fade_s`), chỉnh mức cho khớp giọng Việt (`keep_original_match_level`: mức giọng
  Việt của các clip trừ mức stem giọng gốc trong khe các câu đã lồng tiếng, đo có cổng −50 dBFS theo khối 50 ms,
  tối đa 200 câu, giới hạn ±12 dB) rồi đặt cùng track giọng (`mix/vi_voice.wav`). Vì vậy tiếng hét nằm trong cả
  `vi_audio.wav`, `dubbed.mp4` và bản xem trước 480p, và nhạc nền được hạ như với câu lồng tiếng. Thiếu stem giọng
  gốc thì cảnh báo và chỉ còn nhạc nền ở khoảng đó.
- **Phụ đề**: `render_subtitles` bỏ lời Việt của câu `keep_original` (VTT/SRT tiếng Việt bỏ qua câu đó, song ngữ
  chỉ còn câu gốc); `GET outputs/vtt` cũng vậy.
- **API**: Segment có `keep_original`, `keep_original_by`; flags độ dài và xưng hô false cho câu này;
  `GET .../segments?flag=keep_original`. `PATCH .../segments/{id}` nhận `vi` và/hoặc `keep_original` cùng `version`:
  `true` thì vi null, vi_edited false, address_mismatch false, tts_stale false; `false` thì câu dịch bình thường
  lại (vi là lời gửi kèm hoặc null, tts_stale true nếu đã có giọng); gửi `vi` khác rỗng cho câu đang giữ tiếng gốc
  cũng là bỏ giữ; gửi cả `keep_original: true` lẫn `vi` khác rỗng là 400. Mọi lần đổi ghi `keep_original_by =
  user`, đánh dấu `outputs_stale` khi job đã xong. Duyệt (`approve`) không đòi lời Việt và không cảnh báo
  VI_TOO_LONG cho câu này. Rerun từ tts chỉ để mix lại khi chỉ đổi câu giữ tiếng gốc (không câu nào cần sinh giọng).
- **Web, Duyệt phụ đề**: câu giữ tiếng gốc hiện câu gốc và nhãn mờ "Giữ tiếng gốc (tiếng hét, cảm thán)" thay ô
  lời tiếng Việt và thanh âm tiết, kèm nút "Dịch câu này" (PATCH `keep_original=false` rồi retranslate như "Dịch
  giúp tôi"); câu thường có nút "Giữ tiếng gốc" cạnh "Hoàn tác" ở đầu câu đang mở (prototype không có menu của câu;
  Hoàn tác gửi lại lời cũ nên câu được lồng tiếng lại). Dòng câu trong danh sách ghi "Giữ tiếng gốc", không có nhãn
  cờ; câu này không tính là thiếu lời khi Tiếp tục hay Tạo lại video. Phụ đề trên khung chỉ hiện câu gốc. Trình
  trộn track (ADR 0921) trên video đã lồng tiếng phát stem giọng gốc (`kind=vocals`, theo thời điểm) cho câu này.

## Hệ quả

- Không tốn lượt LLM và lượt TTS cho câu không lời; tiếng hét, tiếng cười giữ giọng thật của diễn viên.
- Dịch thật hai job (job_0qqd8d05, job_gcp8t53w, bản sao) cho bản dịch ngắn gọn, khẩu ngữ hơn ("Không thể nào
  đâu.", "Tôi đâu nói vậy.", "Mọi người dẹp xích mích đi."), "không tưởng" → "không ai ngờ", "hiểm họa" → "mối nguy"
  hay "hiểm nguy", "Tôi mang ký ức của cậu ấy". LLM không luôn theo đúng mọi luật (lần chạy đầu vẫn ra "Tôi có ký ức
  của anh ta" nên luật được viết rõ hơn); người dùng vẫn sửa ở Duyệt phụ đề.
- Chạy luật trên 564 câu của 61 job có sẵn trong `data/jobs`: không câu nào bị nhận nhầm là không lời (dữ liệu hiện
  có cũng không có câu không lời thật).
- Cần nâng CSDL lên `0006_keep_original` và dựng lại image (dubcore, server, web) trước khi dùng.
