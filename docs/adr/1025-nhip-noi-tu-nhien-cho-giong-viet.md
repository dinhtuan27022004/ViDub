# 1025. Nhịp nói tự nhiên cho giọng Việt: ngắt ở dấu câu, giữ khoảng ngừng gốc, không kéo chậm, lấn khoảng trống

- Trạng thái: chấp nhận (27/11/2026, theo phản hồi "giọng nói vẫn không tự nhiên, khá gượng gạo")
- Phạm vi: dubcore (`tts/pieces.py`, `tts/stage.py`, `mix/plan.py`, `mix/render.py`, `mix/stage.py`), configs
  (`stages.tts.borrow_max_s`, `stages.mix.params.min_atempo`, `stages.mix.pieces`)
- Sửa: ADR 1008 (đọc chậm tới 0,9), ADR 1016 (nói theo cụm)

## Bối cảnh

Đo 77 câu lồng tiếng của 4 job gần nhất (job_vre7q7hm, job_8ky1qjcr, job_ne30fq5x, job_jqnqddf3):

- **Gần như câu nào cũng bị co giãn.**
  - 34 câu bị đọc chậm bằng atempo 0,85–0,96. Atempo làm chậm dưới 0,9 nghe lề mề, kéo nguyên âm.
  - 41 câu bị nén nhanh hơn 1,05 lần, trong đó 20/54 câu của job_jqnqddf3 chạm trần nén 1,3 ở khâu tts.
- **Tốc độ nói trung vị chỉ 3,3 âm tiết/s.** Tiếng Việt nói thường khoảng 5 âm tiết/s.
- **Nói theo cụm (ADR 1016) chặt câu Việt theo chỗ ngừng của diễn viên nói tiếng Trung.**
  - LLM chèn dấu ｜ cho đủ số cụm, nên câu Việt bị ngắt ở chỗ vô lý: "Trước đó các ngươi nói ｜ về hình phạt",
    "đi vài lần ｜ thì gân cốt ｜ cũng sẽ…".
  - TTS đọc thêm dấu phẩy ở đó.
  - Khâu mix đặt mỗi mảnh đúng chỗ diễn viên nói tiếp. Mảnh Việt ngắn hơn cụm gốc nên giữa câu chèn khoảng lặng
    trung bình 0,84 s; 33/49 chỗ dài hơn 0,6 s, có chỗ 2 s.
  - Có mảnh cắt hỏng: "thì gân cốt" chỉ còn 0,06 s âm thanh. `find_cuts` chọn khoảng lặng ngay sau điểm cắt
    trước, vì cửa sổ tìm (20 % độ dài câu) rộng hơn cả mảnh.

## Quyết định

### 1. Chỉ ngắt câu Việt ở chỗ người Việt tự nhiên ngừng (`tts.pieces.natural_parts`)

- Ranh giới cụm k được giữ khi đoạn Việt trước nó kết thúc bằng dấu câu (`, . ; : ! ? …`).
- Không có dấu câu thì chỉ giữ khi diễn viên ngừng từ `UNPUNCTUATED_KEEP_GAP_S` = 1,5 s.
- Ranh giới khác được gộp: đoạn Việt nối liền, cụm gốc gộp từ đầu cụm trước tới cuối cụm sau.
- Câu không còn từ hai cụm thì đọc và đặt cả câu như câu thường. Khe lúc đó là cửa sổ nói, có cả khoảng ngừng.
- Khe TTS của câu còn nói theo cụm vẫn tính trên các cụm gốc chưa gộp, như ADR 1016.
- Lời đưa cho TTS không còn dấu phẩy chèn ở chỗ đã gộp, nên hash đổi và các câu đó được sinh lại.

### 2. Mảnh không còn bị cắt quá ngắn

- `find_cuts`: mỗi mảnh và mảnh sau nó dài ít nhất `MIN_PIECE_FRAC` = 0,4 lần độ dài dự tính theo âm tiết.
- Khâu mix (`piece_specs`): mảnh ngắn hơn 0,07 s mỗi âm tiết của đoạn Việt là cắt hỏng và được gộp vào mảnh
  kề. Lớp này sửa được cả các job đã sinh trước đây mà không phải sinh lại.

### 3. Giữ khoảng ngừng của diễn viên thay vì giữ mốc bắt đầu cụm (`stages.mix.pieces`)

- `keep_pauses: true`: mảnh sau bắt đầu sau chỗ mảnh trước dứt đúng bằng khoảng ngừng gốc giữa hai cụm.
- Mảnh sau không muộn hơn chỗ cụm gốc bắt đầu, và không sớm hơn chỗ đó quá `max_lead_s` = 1 s.
- Mảnh Việt dài hơn cụm gốc thì như cũ: mảnh sau đợi mảnh trước dứt.

### 4. Không kéo chậm quá 0,95

- Câu thường: `stages.mix.params.min_atempo` đổi từ 0,9 thành 0,95.
- Mảnh: `stages.mix.pieces.min_atempo` đổi từ 0,85 thành 0,95.
- Giọng Việt ngắn hơn khe thì phần còn lại là lặng, như người nói xong sớm. Đổi tốc độ trong khoảng ±5 % gần như
  không nghe ra.

### 5. Lời dài hơn khe được lấn khoảng trống sau câu (`tts.stage.borrowed_target`, `stages.tts.borrow_max_s`)

- Áp cho câu một cụm khi ước lượng lời Việt (0,24 s/âm tiết cộng 0,25 s phần mở và dứt) dài hơn cửa sổ nói.
- Khe TTS được nới thêm tối đa `BORROW_MAX_S` = 0,4 s vào khoảng trống sau chỗ diễn viên dứt, và dừng trước câu
  kế tiếp ít nhất 0,15 s.
- Giọng Việt nói dư một chút sau khi diễn viên ngậm miệng tự nhiên hơn bị nén 1,3 lần. Ví dụ "Dạ." trước đây có
  khe 0,02 s, nay có 0,42 s.
- Khâu mix vốn lấy khe là max(`tts.target_duration`, cửa sổ nói), nên tự đặt theo khe mới. Tác vụ synthesize
  dùng cùng cách tính.

## Đo

Mỗi job được chạy lại khâu tts (chỉ các câu đổi hash) và mix trên bản sao ở `/data2t/ViDub/data/eval/jobs/`.

- job_vre7q7hm: so với bản đang có.
- job_jqnqddf3: so với bản đối chứng `job_jqnqddf3_baseline`. Bản này cũng sinh lại cả 54 câu bằng code hiện
  tại nhưng tắt 5 thay đổi trên, để hai bên chỉ khác nhau ở ADR này.

| | job_jqnqddf3 đối chứng | job_jqnqddf3 mới | job_vre7q7hm trước | job_vre7q7hm sau |
|---|---|---|---|---|
| Chỗ ngắt giữa câu | 49 | 34 | 6 | 6 |
| Khoảng lặng chèn > 0,6 s | 33 | 25 | 3 | 4 |
| Câu đọc chậm dưới 0,94 | 17 | 0 | 8 | 0 |
| Câu nén từ 1,2 lần | 20 | 14 | 1 | 1 |
| Tốc độ trung vị (âm tiết/s) | 3,68 | 3,79 | 3,87 | 4,01 |
| CER (PhoWhisper-small) | 0,110 | 0,122 | 0,079 | 0,079 |
| UTMOS trung bình | 1,88 | 1,87 | 1,81 | 1,84 |

- **CER**: lệch +0,012 ở job_jqnqddf3 nằm trong dao động của một lần sinh lại.
  - Câu một âm tiết nhảy 0 ↔ 1, ví dụ "Mở!".
  - Câu khó đọc tốt lên hay kém đi tuỳ lần: "Nói." 0,33 → 0, "Tần Vương có ý gì?" 0,29 → 0,47.
- **UTMOS** (`utmos22_strong`, học trên tiếng Anh) không phân biệt được trong miền này:
  - giọng diễn viên gốc chỉ được 1,7–2,1 điểm, ngang giọng TTS (1,9–2,1);
  - khâu mix chỉ làm giảm 0,03–0,2 so với file tts gốc.
  - Chỉ dùng UTMOS để chắc rằng thay đổi không làm giọng kém đi.
- **Nghe so sánh**: `/data2t/ViDub/data/eval/ab/job_vre7q7hm/natural/{truoc,sau}/` và
  `/data2t/ViDub/data/eval/ab/job_jqnqddf3/natural/{truoc,sau}/` có `dubbed.mp4` và `cau_NN.wav` (đoạn có nhạc nền
  của từng câu thay đổi).

## Hệ quả

- Giọng Việt đọc liền mạch trong từng vế câu, ngừng ở dấu câu và đúng bằng khoảng ngừng của diễn viên. Không còn
  câu bị kéo chậm.
- Khớp hình kém đi một chút ở hai chỗ, đổi lại nhịp nói tự nhiên hơn:
  - mảnh sau có thể bắt đầu sớm hơn lúc diễn viên mở miệng (tối đa 1 s);
  - câu dài có thể nói dư 0,4 s sau khi diễn viên dứt.
  - `bench sync` (dứt lệch trong ±0,3 s) sẽ thấp hơn.
- Câu vẫn còn bị nén (14/54) là câu có lời Việt dài hơn khe. Cách sửa là rút gọn lời ở khâu dịch (cờ
  `too_long`), không phải đổi nhịp.
- Tốc độ nói vẫn chậm hơn nói thường, vì lời dịch ngắn và model đọc khoảng 4,2 âm tiết/s. Đây là phần còn lại của
  cảm giác "gượng"; các bước tiếp theo nằm ở khâu dịch (dùng đủ ngân sách âm tiết) và ở model TTS, ví dụ thử alpha
  cảm xúc thấp hơn (ADR 1020).
- `keep_pauses: false`, `min_atempo` 0,9 / 0,85 đưa khâu mix về như trước; `stages.tts.borrow_max_s: 0` tắt lấn
  khoảng trống. Gộp ranh giới ở dấu câu là hằng số trong code (`tts.pieces.UNPUNCTUATED_KEEP_GAP_S`).
