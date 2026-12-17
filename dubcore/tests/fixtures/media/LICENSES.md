# Giấy phép của media test và video mẫu

Mọi file trong thư mục này (và video mẫu ở `$DUB_DATA_DIR/samples/`) do
`dubcore/tests/fixtures/media/build_media.py` dựng lại được từ đầu. Không có đoạn phim, nhạc hay giọng nói nào
có bản quyền hạn chế.

| Thành phần | Nguồn | Giấy phép | Ghi công |
|---|---|---|---|
| Giọng nói tiếng Anh, Trung, Việt, Nhật | `google/fleurs` revision `70bb2e84b976b7e960aa89f1c648e09c59f894dd`: phần `test` của `en_us`, `cmn_hans_cn`, `vi_vn`, `ja_jp` cho media test; phần `validation` và `test` của `en_us`, `cmn_hans_cn` cho video mẫu (không lặp câu của clip test) | CC-BY-4.0 | Conneau et al., "FLEURS: Few-shot Learning Evaluation of Universal Representations of Speech", 2022, Google. https://huggingface.co/datasets/google/fleurs |
| Lời thoại trong file `.json` (`text`, `text_norm`) | `raw_transcription`, `transcription` của cùng câu FLEURS | CC-BY-4.0 | như trên |
| Nhạc nền | tổng hợp bằng numpy trong `build_media.py` (pad hợp âm, bass, arpeggio, kick, hi-hat), không dùng mẫu âm thanh nào | CC0-1.0 | không cần |
| Hình video | nền màu và chữ do ffmpeg `drawtext` vẽ với font DejaVu Sans của hệ thống | CC0-1.0 cho khung hình; font DejaVu theo giấy phép Bitstream Vera/DejaVu (cho phép dùng chữ đã vẽ) | không cần |

Ghi chú khi dùng:

- FLEURS không có nhãn người nói. Script chọn các câu của cùng một người bằng cách gom cụm embedding ECAPA
  (`speechbrain/spkrec-ecapa-voxceleb`): cụm average-linkage ngưỡng cosine 0,75, gộp các cụm có tâm giống nhau
  >= 0,5 (trên FLEURS, tâm các cụm của cùng một người giống nhau >= 0,62, của hai người khác <= 0,35), bỏ câu
  có độ giống trung bình với phần còn lại < 0,6. Độ giống trong cụm ghi ở `speakers.*.ecapa_mean_sim` /
  `ecapa_min_sim` của file `.json`. Hai người trong mỗi clip test luôn khác giới; video mẫu ba người nói có thể
  có hai người cùng giới, khi đó cosine giữa tâm hai cụm phải dưới 0,35.
- Mỗi câu FLEURS (theo id câu) xuất hiện nhiều nhất một lần trong một clip, và video mẫu không dùng lại câu nào
  của clip test cùng ngôn ngữ.
- Mốc `start`/`end` trong file `.json` là mốc lời nói thật (ngưỡng 40 dB, giống `speech_span(top_db=40)`),
  không gồm khoảng lặng của bản ghi gốc.
- Khi trích dẫn kết quả đo trên các clip này trong báo cáo, ghi nguồn FLEURS theo CC-BY-4.0 như bảng trên.
- `ja_6s.wav` thay cho `fr_5s.wav` trong danh sách fixture của kế hoạch: cache FLEURS trên máy dev không có
  `fr_fr`, và câu ja_jp ngắn nhất cũng khoảng 6 giây; mọi ngôn ngữ ngoài en/zh đều dùng được để thử
  LANGUAGE_NOT_SUPPORTED.
