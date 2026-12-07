# 1026. Chỗ ngắt câu không làm giọng cụt: cắt ở khoảng lặng, giữ trọn đuôi âm, một tốc độ cho cả câu, giữ hơi thở

- Trạng thái: chấp nhận (27/11/2026, theo phản hồi "giọng khi ngắt một câu bị ngắt xuống, chất lượng giảm ở đoạn
  ngắt nghỉ")
- Phạm vi: dubcore (`tts/pieces.py`, `tts/stage.py`, `mix/plan.py`, `mix/render.py`, `mix/sounds.py`), configs
  (`stages.mix.pieces.same_tempo`, `stages.mix.vocal_sounds.inner_pauses`), schemas (`segmentTts.split_mode` thêm
  `none`)
- Nối tiếp: ADR 1016 (nói theo cụm), ADR 1023 (tiếng không lời), ADR 1025 (nhịp nói tự nhiên)

## Bối cảnh

Sau ADR 1025, câu Việt chỉ ngắt ở dấu câu, nhưng ngay tại chỗ ngắt giọng vẫn nghe cụt. Đo 34 chỗ ngắt của
job_jqnqddf3 (bản sau ADR 1025):

- **Cắt giữa tiếng**: 5 chỗ.
  - `find_cuts` không thấy khoảng lặng thì lấy chỗ năng lượng nhỏ nhất, tức cắt ngang âm tiết. Câu 50 bị cắt ở mức
    chỉ thấp hơn lời 7 dB.
  - Có chỗ được coi là "khoảng lặng" (dưới đỉnh 35 dB) nhưng vẫn chỉ thấp hơn mức lời trung bình 24 dB.
- **Đuôi và đầu âm bị xén**: 8 chỗ còn tiếng rõ bị xén.
  - Mảnh dừng 40 ms sau chỗ hết tiếng (`speech_bounds`, top_db 40). Phần tắt dần của âm cuối (tới 0,26 s, khoảng
    −35 đến −42 dB so với lời) bị cắt, rồi fade 10 ms.
  - Vế sau cũng mất phần mở (hơi thở, phụ âm đầu).
  - Kết quả là giọng "sập xuống" đột ngột ở chỗ ngắt.
- **Tốc độ nhảy giữa hai vế**: 17 chỗ lệch hơn 0,05. Mỗi mảnh có atempo riêng, ví dụ vế trước 1,12 vế sau 0,95,
  nghe như người nói bỗng nhanh bỗng chậm.
- **Khoảng nghỉ chỉ còn nhạc nền.** Stem giọng gốc trong khoảng ngừng giữa hai cụm thường còn hơi thở, tiếng phòng,
  nhiều chỗ to hơn nhạc nền (−33 so với −45 dBFS). ADR 1023 cấm cả khe câu lồng tiếng, nên chỗ nghỉ "chết" hẳn.
  Nhạc nền không bị hạ (ducking thực dùng 0 dB), nên không phải do nhạc bơm lên xuống.
- `aecho` của khớp màu tiếng có xả đuôi vang (thêm 53 ms), nên không phải nguyên nhân.

## Quyết định

### 1. Chỉ cắt ở khoảng lặng thật

- **Khâu tts** (`pieces_block`): `find_cuts_modes` trả cách tìm của từng điểm cắt. Ranh giới phải lấy theo năng
  lượng (TTS không ngừng ở đó) được gộp, câu Việt đọc liền qua chỗ ấy. Không còn ranh giới nào thì không ghi
  `pieces`, `split_mode: "none"`, và khâu mix đặt cả câu.
- **Khâu mix** (`piece_specs(seg, next_onset, wav_path)`): điểm cắt có mức trong ±15 ms cao hơn (mức lời có cổng
  của file − 30 dB) bị gộp. Lớp này sửa được cả job cũ mà không phải sinh lại.

### 2. Giữ trọn đuôi và đầu âm tới điểm cắt (`mix/plan.py`)

- Mảnh dừng ở chỗ hết tiếng + tối đa `PIECE_EDGE_MAX_S` = 0,3 s (không quá điểm cắt, vốn nằm giữa khoảng lặng),
  thay vì + 40 ms.
- Mảnh sau (không phải mảnh đầu) bắt đầu ở chỗ có tiếng − tối đa 0,3 s, thay vì − 50 ms.
- Fade ở mép cắt 30 ms thay vì 10 ms. Mép nằm trong khoảng lặng nên fade không ăn vào tiếng.
- Chỗ đặt mảnh vẫn tính theo phần có tiếng, như trước. Phần đuôi và phần mở nằm trong khoảng nghỉ; khi chồng nhau
  thì được trộn chồng ở làn khác.

### 3. Một tốc độ cho cả câu (`stages.mix.pieces.same_tempo: true`)

- `unify_piece_tempo`: mọi mảnh của một câu dùng cùng một atempo, bằng tổng thời gian nói của các mảnh chia cho
  tổng khe (cụm cộng phần lấn).
- Tốc độ kẹp trong [min_atempo, max_atempo] của mảnh (0,95–1,25) và trong ngân sách chung.

### 4. Hơi thở, tiếng phòng trong khoảng nghỉ giữa câu (`stages.mix.vocal_sounds.inner_pauses: true`)

- `inner_openings(job)`: khoảng ngừng giữa hai cụm lời (theo mốc từ) của mỗi câu lồng tiếng, cách chữ gốc 0,08 s,
  dài từ 0,15 s.
- Trong các khoảng đó, `dubcore.mix.sounds` mở những khung nhỏ hơn mức câu (phân vị 75) từ `tail_drop_db` 15 dB,
  rồi cấm lại chỗ giọng Việt phát (busy).
- Phần to bằng lời (chữ bị mốc lệch, đuôi chữ) vẫn bị cấm, nên lời gốc không lọt ra. Vùng cấm của ADR 1023 chuyển
  sang dạng mặt nạ theo khung (`_blocked`).

## Đo

Hai job được chạy lại khâu mix trên bản sao `job_*_cuts`, với `pieces` tính lại bằng `pieces_block` mới trên file
tts đã có, như khâu tts làm sau khi sinh. Số "trước" là bản `job_*_natural` của ADR 1025, đo cùng cách, tức áp kế
hoạch trộn cũ lên chính các mảnh đó.

| | job_jqnqddf3 trước | sau | job_vre7q7hm trước | sau |
|---|---|---|---|---|
| Chỗ ngắt | 34 | 26 | 6 | 6 |
| Cắt giữa tiếng (> −30 dB so với lời) | 5 | 0 | 0 | 0 |
| Đuôi hay đầu âm còn tiếng (> −40 dB) bị xén | 8 | 0 | 0 | 0 |
| Hai vế lệch tốc độ > 0,05 | 17 | 0 | 1 | 0 |
| Tiếng gốc trong khoảng nghỉ giữa câu | 0 | 7 đoạn, 2,5 s | 0 | 1 đoạn, 0,5 s |

- Tiếng gốc thêm vào trong khe câu đều nhỏ hơn lời của câu ít nhất 17,6 dB, tức là hơi thở, tiếng phòng.
- File nghe so sánh: `/data2t/ViDub/data/eval/ab/<job>/ngat/{truoc,sau}/` có `dubbed.mp4` và `cau_NN.wav` (các câu
  có chỗ ngắt, kèm nhạc nền).

## Hệ quả

- Chỗ ngắt giữ được phần tắt dần tự nhiên của âm cuối và phần mở của vế sau. Khoảng nghỉ có hơi thở của diễn viên
  thay vì chỉ còn nhạc nền. Tốc độ đều trong cả câu.
- Ít chỗ ngắt hơn: chỗ TTS không ngừng thì câu Việt đọc liền, có thể đọc qua chỗ diễn viên ngừng. Đổi lại, không
  còn cắt ngang tiếng.
- Câu có mảnh bị gộp hết ở khâu mix vẫn còn `tts.pieces` cũ trong job.json. Khâu mix không ghi `pieces_placed` cho
  câu đó vì số mảnh khác nhau; lần sinh lại sau sẽ ghi lại `pieces`.
- `same_tempo: false`, `inner_pauses: false` đưa từng phần về như ADR 1025. Cắt ở khoảng lặng và giữ đuôi âm là
  hằng số trong code (`PIECE_CUT_MAX_REL_DB`, `PIECE_EDGE_MAX_S`).
