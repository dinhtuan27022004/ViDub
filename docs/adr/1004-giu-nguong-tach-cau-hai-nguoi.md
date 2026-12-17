# 1004. Giữ ngưỡng tách câu hai người (MIN_SPLIT_S 1,0 s, MIN_SPLIT_WORDS 2) sau khi đổi sang nemotron3

- Trạng thái: chấp nhận
- Phạm vi: dubcore/dubcore/audio/diarize.py (assign_speakers), docs/adr/0154

## Bối cảnh

Bước 3 của kế hoạch cải tiến định danh người nói: chỉnh ngưỡng tách câu ASR chứa lời hai người bằng bench
(ADR 1001) sau khi mặc định đổi sang nemotron3 (ADR 1003). Nhãn của diar_v0 theo câu, chỉ 6/191 câu nhãn `multi`
và các câu này bị loại khỏi phần chấm, nên bench chỉ đo được cái giá của tách nhầm câu một người.

## Quyết định

Giữ nguyên MIN_SPLIT_S = 1,0 s và MIN_SPLIT_WORDS = 2. Số đo trên RTTM của nemotron3 (run brun_jyp9pbf1,
brun_hn22nnxn), DER theo câu collar 0,5 trung bình theo item:

| ngưỡng (s / từ) | diar_v0 | câu bị tách | diar_v0_long | câu bị tách |
|---|---|---|---|---|
| 0,5 / 1 | 0,1716 | 13 | 0,1834 | 10 |
| 1,0 / 2 (giữ) | 0,1687 | 6 | 0,1843 | 7 |
| 1,5 / 2 | 0,1640 | 3 | 0,1813 | 4 |
| không tách | 0,1640 | 0 | 0,1813 | 0 |

Ở 1,0 s, 4/5 câu bị tách trong diar_v0 là câu nhãn `multi` (tách đúng), 1 câu tách nhầm; ở 1,5 s còn 2 câu
`multi` được tách. Chênh lệch trên câu một người 0,3–0,5 điểm, dưới mức tối thiểu 2 điểm của mục Bộ metric, trong
khi nâng ngưỡng bỏ sót một nửa số câu hai người (lỗi người xem nhận ra: một câu lồng hai giọng thành một).

## Hệ quả

- Muốn chỉnh tiếp cần nhãn mức từ cho câu `multi` (ranh giới người nói trong câu) để đo phần lợi của việc tách.
