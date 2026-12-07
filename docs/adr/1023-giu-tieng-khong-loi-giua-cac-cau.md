# 1023. Giữ tiếng thở dài, tiếng thở và tiếng không lời giữa các câu

- Trạng thái: chấp nhận (27/11/2026, theo phản hồi "các âm thanh như tiếng thở dài đang bị hệ thống cắt mất")
- Phạm vi: dubcore (`mix/sounds.py` mới, `mix/render.py`, `mix/stage.py`, `translate/nonverbal.py`), configs
  (`stages.mix.vocal_sounds`), schemas (`outputs.original_voice.sounds`)
- Nối tiếp: ADR 0997 (giữ tiếng gốc cho câu không lời), ADR 1013 (phát giọng gốc thay cho im lặng)

## Bối cảnh

Bản trộn gồm stem nhạc nền, giọng Việt và đoạn stem giọng gốc (`stems/vocals.wav`) ở ba loại chỗ: câu
`keep_original`, câu chưa có giọng Việt và đoạn `uncovered_speech`. Ngoài ba loại chỗ đó, stem giọng gốc bị bỏ
hẳn.

Tiếng thở dài, tiếng hít vào, tiếng nấc, sụt sịt hay rên không thành chữ, nên:

- khâu asr không ra câu nào;
- VAD Silero ngưỡng 0,5 không coi là lời, nên không có trong `uncovered_speech` (ADR 1013 cố ý chọn 0,5 để con số
  "lời chưa nhận ra" không bị phồng vì tiếng thở).

Vì vậy chỗ đó trong phim lồng tiếng chỉ còn nhạc nền, tiếng của diễn viên biến mất.

Đo trên `job_ne30fq5x` (58 s phim cổ trang, người cha dặn con gái) ở giây 7,0–7,6, trước câu thoại đầu:

| Track | Mức (dBFS) |
|---|---|
| Stem giọng gốc | −36,5 |
| Stem nhạc nền | −57,8 |
| Track giọng của bản lồng tiếng (`mix/vi_voice.wav`) | −120 |

Mức giọng gốc ở đây ngang lời nói, nhưng track giọng của bản lồng tiếng lặng hoàn toàn: tiếng thở dài bị cắt.

## Quyết định

### 1. Tìm tiếng không lời trên stem giọng gốc (`dubcore.mix.sounds`)

Hàm thuần numpy chạy trong venv core, không cần model. Stem được đọc theo khối, khung 20 ms, công suất làm mượt
qua 3 khung.

1. **Mức lời tham chiếu**: phân vị 90 mức các khung trong cửa sổ nói của mọi câu.
2. **Ngưỡng tiếng**: `max(floor_db −55, mức lời − below_speech_db 35)`. Các khung qua ngưỡng tạo thành một
   tiếng. Hai tiếng cách nhau tối đa 0,15 s thì nối lại. Mép tiếng được nới khi khung còn trên (ngưỡng − 10 dB),
   tối đa 0,3 s mỗi bên, để giữ phần đầu và phần tắt dần của tiếng thở.
3. **Vùng cấm**: tiếng không bao giờ được phát trong các vùng sau.
   - [start, end] của mọi câu lồng tiếng, như ADR 0997.
   - Đuôi lời liền câu: các khung sát mép câu còn to trong khoảng `tail_drop_db` 15 dB so với mức câu (phân vị 75
     trong khe), tối đa 0,8 s mỗi bên. Mốc từ cuối hay sớm hơn chỗ diễn viên thật sự dứt. Ví dụ ở job_jqnqddf3,
     câu 26 "我都说." dứt theo mốc từ ở 200,55 s, nhưng chữ "说" còn to tới 200,80 s. Không có vùng này thì đuôi
     lời tiếng Trung lọt ra ngay sau giọng Việt. Tiếng thở sau câu (200,85–201,45 s, khoảng −40 dB so với lời
     −12 dB) vẫn được giữ.
   - Chỗ giọng Việt thật sự phát: [chỗ đặt, chỗ dứt + 0,1 s] của mọi clip hay mảnh trong kế hoạch trộn. Câu
     tràn khe hay mảnh lấn vào khoảng ngừng (ADR 1016) phát qua [start, end] của câu. Ở job_ne30fq5x, câu 4 tràn
     qua 45,14 s: bản thử đầu phát tiếng thở chồng lên giọng Việt, nay vùng này chặn lại.
4. **Lọc**:
   - Phần còn lại cần ít nhất 0,12 s khung qua ngưỡng; bỏ tiếng click và tiếng tách.
   - Bỏ tiếng nhỏ hơn nhạc nền cùng chỗ quá 12 dB (`max_below_bgm_db`). Trong phim gốc tiếng đó cũng bị nhạc lấp,
     phát lại chỉ làm nhạc nền bị hạ theo (ducking) vô ích.
5. **Hoàn thiện**: đệm 0,05 s mỗi bên, không lấn vào vùng cấm, gộp các khoảng chồng nhau.

Khoảng ngừng nằm trong khe một câu lồng tiếng không được xét, vì giọng Việt có thể đang phát ở đó. Trên hai job đo
được, chỉ có một tiếng như vậy (0,2 s, bị nhạc lấp).

### 2. Khâu mix phát giọng gốc ở các khoảng đó

- `mix_and_render` tính kế hoạch trộn trước, rồi gọi `vocal_sound_spans`. Các câu bị chặn lấy theo
  `dubbed_ranges(job, original_fallback)`, cùng tập câu mà `original_voice` dùng để cắt.
- `original_voice(..., sounds=...)` gộp các khoảng tìm được vào `spans`. Adapter `ffmpeg_mix` cắt stem giọng gốc
  theo `spans` như ADR 0997: fade 30 ms, giữ nguyên mức vì cấu hình `keep_original_match_level: false`.
  - Ở các khoảng này, bản trộn bằng nhạc nền cộng giọng gốc, tức đúng bằng tiếng gốc của phim.
- `outputs.original_voice.sounds` ghi riêng phần tiếng không lời, đã gộp vào `spans`. Khâu mix ghi log số khoảng,
  số giây, mức lời, ngưỡng và số tiếng bị nhạc lấp.
- `stages.mix.vocal_sounds: false` (hoặc `{enabled: false}`) tắt tính năng. Công tắc này độc lập với
  `original_fallback`. `mix_and_render(vocal_sounds=None)` mặc định bật.

### 3. Luật câu không lời nhận thêm thán từ thở dài (`translate/nonverbal.py`)

Khi ASR chép tiếng thở dài thành chữ, câu đó trước đây bị dịch rồi đọc bằng TTS. Nay luật nhận thêm:

- `EN_INTERJECTIONS` thêm "sigh", "sighs", "whew", "pff", "huff". Các dạng kéo dài như "Pfff" được gộp về.
- `ZH_INTERJECTIONS` thêm "嗐". "唉" đã có từ trước.

Câu lẫn lời có nghĩa ("Sigh of relief.", "唉，算了吧") vẫn được dịch.

## Đo

Mỗi job được chạy lại khâu mix trên bản sao (`/data2t/ViDub/data/eval/jobs/job_ne30fq5x_sounds`,
`job_jqnqddf3_sounds`); job thật không bị động tới.

Mức tiếng ở job_ne30fq5x (dBFS):

| Chỗ | Tiếng gốc | Trước | Sau |
|---|---|---|---|
| Tiếng thở dài 7,0–7,6 s | −36,5 | −59,9 (chỉ nhạc nền) | −38,6 |
| Tiếng hít vào trước câu 2, 15,0–16,1 s | −49,9 | −57,1 | −52,0 |

Thời lượng tiếng gốc ngoài câu lồng tiếng được phát lại. "Nghe được" là phần to hơn mức (nhạc nền − 12 dB):

| Job | Stem có tiếng (> −50 dBFS), ngoài câu và ngoài chỗ giọng Việt phát | Trong đó nghe được | Được phát trước | Được phát sau |
|---|---|---|---|---|
| job_ne30fq5x | 0,8 s | 0,8 s | 0 % | 100 % |
| job_jqnqddf3 (300 s) | 42,9 s | 31,9 s | 17 % | 72 % |

- Ở job_jqnqddf3 có 37 khoảng (38,4 s), 17 tiếng bị nhạc lấp được bỏ qua. Phần nghe được còn lại chủ yếu là đuôi
  lời liền câu (vùng cấm) và mẩu dưới 0,12 s.
- Không khoảng nào chồng [start, end] của câu lồng tiếng hay chỗ giọng Việt phát.
- `bench sync` cho cùng số của giọng Việt: coverage 78 %, dứt lệch trong ±0,3 s là 37/54 câu. Tính năng chỉ thêm
  giọng gốc, không đổi giọng Việt.
- Tốn khoảng 0,2 s cho 300 s phim: hai lượt đọc stem theo khối.

## Hệ quả

- Tiếng thở dài, tiếng thở, tiếng nấc giữa các câu là tiếng thật của diễn viên, ở đúng mức gốc so với nhạc nền.
- Lời mà ASR bỏ sót mà VAD 0,5 cũng không nhận (lời rất nhỏ, tiếng hét ngắn dưới 0,3 s) cũng được phát giọng gốc.
  Điều này hợp với ADR 1013: giọng gốc vẫn hơn im lặng.
- Stem có giọng gốc lọt nhạc hay tiếng động (tách giọng kém) có thể bị nhận nhầm là tiếng. Ở đó bản trộn chỉ trả
  về đúng tiếng gốc (nhạc nền + stem giọng = bản gốc), nên không sinh tiếng lạ. Phép lọc nhạc nền bỏ phần bị lấp
  để nhạc nền không bị hạ vô ích.
- Tiếng thở dài liền ngay lời (không có khoảng ngừng, to gần bằng lời) bị coi là đuôi lời và không được giữ.
  Tiếng thở dài nằm ở đầu khe câu (đệm `EDGE_PAD` 0,15 s của asr) bị giọng Việt thay. Cả hai trường hợp cần
  tách câu riêng (người dùng bấm "Giữ tiếng gốc", hoặc khâu diarize tách đơn vị không lời như ADR 1017).
- Chưa nghe kiểm trên nhiều thể loại. Các ngưỡng để trong cấu hình để chỉnh: `below_speech_db`, `floor_db`,
  `tail_drop_db`, `max_below_bgm_db`.
