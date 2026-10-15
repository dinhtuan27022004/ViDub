# 0730. IndexTTS: ba mức điều khiển thời lượng không sửa third_party

- Trạng thái: chấp nhận (11/10/2026); khâu tts dùng chế độ "vừa khe" của docs/adr/0996 thay cho T = ước
  lượng (núm TOKENS nhận khe và ước lượng qua extra natural_estimate)
- Phạm vi: dubcore/dubcore/adapters/tts/indextts.py (tts.indextts2_vi, tts.indextts25_base, tts.indextts25_vi),
  configs/pipeline.yaml (stages.tts, presets.tts.indextts25_*)

## Bối cảnh

- Kế hoạch (03-…-04, mục indextts2_vi) ghi mức 2 "qua generation_kwargs (max_mel_tokens + logits processor chặn
  stop token)". Đọc mã d9e41aa: `gpt/model_v2.py::inference_speech` tự dựng `LogitsProcessorList` rồi gọi
  `inference_model.generate(..., logits_processor=...)`, nên truyền thêm `logits_processor` trong
  generation_kwargs bị trùng tham số; generation_kwargs không chèn được processor.
- Tốc độ mã âm khác nhau giữa hai phiên bản: S2M lấy `target_lengths = số mã × 1,72` khung mel (22 050 Hz, hop
  256 = 86,13 khung/giây). Bản 2.0 mã 50 Hz nên 1 giây = 50,08 token; codec 2.5 hạ mẫu ×2 (S_infer 50 Hz ứng với
  25 Hz mã GPT) nên 1 giây = 25,04 token.
- infer chia câu dài thành nhiều đoạn theo `max_text_tokens_per_segment`, mỗi đoạn gọi generate riêng và chèn
  `interval_silence` (200 ms) giữa các đoạn. GPU dưới 10 GB, infer_v2_5 còn tự tách câu theo dấu câu thành cụm
  ≤ 40 ký tự trước khi chia đoạn.
- Bản 2.0 không có duration_factor (target_lengths cố định); bản 2.5 nhân `duration_factor` vào target_lengths
  của S2M (infer_v2_5.py:829).

## Quyết định

- Mức 1 SPEED: 2.5 truyền `duration_factor = 1 / speed`, speed_range (0,5; 2,0). Bản 2.0 chỉ khai SPEED khi
  `patch_duration_factor=true`: bọc `forward` của `s2mel.models["gpt_layer"]` và `["length_regulator"]` trên đối
  tượng đã nạp, chỉ nhân `ylens` của phần câu sinh (lần gọi length_regulator ngay sau gpt_layer), giữ nguyên phần
  mẫu giọng, đúng như dòng 829 của 2.5. Mặc định tắt (chưa đo đủ chất lượng).
- Mức 2 TOKENS (`forced_stop=true`): bọc `gpt.inference_model.generate` của đối tượng đã nạp, thêm một
  `LogitsProcessor` vào danh sách infer tự dựng: bước < T chặn stop_mel_token, bước ≥ T ép chọn stop_mel_token
  (cách đặt điểm cụ thể đã đổi để beam search không ra NaN, xem docs/adr/0734); đặt `max_length = độ dài prompt + T + 1` và `max_mel_tokens = max(T) + 2`. Không sửa mã
  third_party, không monkeypatch module (chỉ thuộc tính của đối tượng), nên hai adapter chạy cùng tiến trình không
  ảnh hưởng nhau.
- Câu tự nhiên dài hơn T (`overflow`): đo trên 12 câu thật của indextts25_vi, ép dừng cứng ở T = 0,8 × độ dài
  tự nhiên làm CER tăng từ 10,4 % lên 33,3 % (mất chữ cuối), trong khi T ≥ độ dài tự nhiên không làm tăng CER.
  Vì vậy thêm `overflow`: `truncate` ép dừng đúng T như trên; `compress` vẫn chặn stop trước T nhưng sau T để
  model tự dừng, tối đa `ceil(T × max_compress)` token (ép dừng tại đó), rồi nhân `ylens` của lần gọi
  `length_regulator` cho câu sinh với T / số mã để S2M nén câu về đúng T. Lần gọi cho câu sinh nhận ra nhờ lời
  gọi đứng ngay trước nó: `semantic_codec.decode` ở 2.5, `gpt_layer` ở 2.0. Mặc định `compress` ở cả ba preset
  (`max_compress: 1.3`, bằng ngân sách max_total_speedup); bản đầu của ADR này để 2.0 mặc định `truncate`, đã
  đổi theo docs/adr/0733 vì hàm bọc length_regulator nén được 2.0 mà không cần `patch_duration_factor`. Ở chế
  độ nén, model đã muốn dừng trước T thì ép dừng đúng T (docs/adr/0733). meta ghi `overflow` và `s2m_scales`
  (hệ số nén từng đoạn).
- T = (giây − interval_silence × (số đoạn − 1)) × tốc độ mã âm, chia cho các đoạn theo số token văn bản của từng
  đoạn (làm tròn phần dư lớn nhất, mỗi đoạn ≥ 5 token). Số đoạn tính lại đúng như infer: 2.0 dùng
  `tokenizer.split_segments`, 2.5 lặp lại bước làm sạch, chú âm, `split_text_by_tokens` và (khi `low_vram`) bước
  tách 40 ký tự. Nếu infer gọi generate nhiều lần hơn dự tính, đoạn thừa sinh tự do và `meta.segments_mismatch`.
- Ghi vào meta: `tokens_target`, `tokens_used`, `tokens_generated`, `natural_tokens` (bước đầu tiên model muốn
  dừng, đo độ lệch so với độ dài tự nhiên), `token_rate`, `n_segments`, `raw_seconds`.
- Mức 3: xem docs/adr/0732.
- Adapter cắt lặng đầu và cuối, giữ 0,2 s mỗi bên (hợp đồng ≤ 0,3 s); DurationController đo bằng speech_span.
- `seed` cố định random, numpy, torch (cả CUDA): do_sample với cùng seed cho cùng số token.
- Thiếu VRAM: `oom_fallback` của các preset giảm `max_text_tokens_per_segment` 120 → 60 (đoạn ngắn hơn, ít bộ nhớ
  KV hơn); dubcore.run đổi OOM thành mã 10, runner chạy lại khâu với `--oom-level 1`.

## Hệ quả

- Hàm bọc phụ thuộc tên thuộc tính nội bộ ở d9e41aa (`gpt.inference_model.generate`, `gpt.prepare_gpt_inputs`,
  `s2mel.models[...]`, `semantic_codec.decode`, `stop_mel_token`, `split_text_by_tokens`). Đổi commit IndexTTS phải chạy lại
  `dubcore/tests/test_adapter_indextts.py -m model` và bộ contract.
- Ở chế độ `truncate`, T quá ngắn so với câu làm mất chữ cuối (CER tăng); ở mọi chế độ, T dài hơn câu làm model
  kéo dài âm cuối hoặc ngắt nghỉ thêm. Số đo ở docs/adr/0733.
