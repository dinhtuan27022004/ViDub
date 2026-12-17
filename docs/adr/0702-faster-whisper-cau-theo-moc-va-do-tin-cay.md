# 0702. Adapter asr.faster_whisper: câu theo mốc của Whisper, độ tin cậy theo từ, dừng sớm khi sai ngôn ngữ

- Trạng thái: chấp nhận
- Phạm vi: dubcore/dubcore/adapters/asr/faster_whisper.py, khối stages.asr của configs/pipeline.yaml

## Bối cảnh

Kế hoạch chọn `BatchedInferencePipeline` (batch_size 8, beam 5, vad_filter true). Đọc faster-whisper 1.2.1:

- Chế độ theo lô gom các vùng có tiếng sau VAD thành khối tối đa 30 s và mặc định `without_timestamps=True`, nên
  mỗi khối ra MỘT câu dài tới 30 s gồm lời của nhiều người. Câu là khe thời gian để đặt giọng Việt, và
  hợp đồng Aligner giữ nguyên số câu, nên câu phải là câu nói thật.
- `avg_logprob`, `no_speech_prob` tính cho cả khối; ngưỡng no_speech/log_prob của Whisper không được áp ở chế
  độ theo lô (mục "Unused Arguments"), nên đoạn nhạc lọt VAD có thể ra câu ảo giác.
- Ngôn ngữ được nhận ngay trong `transcribe()` (trước khi duyệt generator). Contract test đòi run_asr ném
  StageError LANGUAGE_NOT_SUPPORTED cho clip tiếng nước ngoài (kèm detected_lang), tức adapter phải trả kết
  quả có câu chứ không ném lỗi, còn run_asr kiểm "không có câu" (NO_SPEECH_DETECTED) trước "sai ngôn ngữ".
- ctranslate2 báo hết VRAM bằng `RuntimeError("... CUDA failed with error out of memory")`, không khớp
  `is_oom` của dubcore (lớp OutOfMemoryError hoặc chuỗi "CUDA out of memory").

## Quyết định

- Gọi `transcribe(..., without_timestamps=False, word_timestamps=True, language_detection_segments=4)`: Whisper
  tự chia câu theo token mốc thời gian (trên clip_30s_en/zh ra đúng 6 câu như ground truth), có mốc và xác suất
  từng từ (dùng khi WhisperX không căn được câu). language_detection_segments 4: cửa sổ đầu chưa chắc
  (p < 0,5) thì thử thêm tới 4 cửa sổ 30 s.
- `asr_confidence` = trung bình xác suất các từ của câu; không có từ thì exp(avg_logprob) của khối.
- Bỏ câu ảo giác theo đúng quy tắc của Whisper (no_speech_prob > 0,6 và avg_logprob < -1,0) và câu không có
  chữ hay số nào (♪, dấu câu).
- source_lang=auto mà Whisper nhận ra ngôn ngữ ngoài en/zh: chỉ lấy câu đầu tiên làm bằng chứng có lời rồi
  dừng (không chép cả phim bằng ngôn ngữ không dùng được), run_asr báo LANGUAGE_NOT_SUPPORTED kèm
  detected_lang, detected_lang_prob. Ngôn ngữ truyền vào ngoài en/zh thì AdapterError LANGUAGE_NOT_SUPPORTED.
- Lỗi hết bộ nhớ của ctranslate2 (lúc nạp hay lúc chạy) đổi thành AdapterError GPU_OUT_OF_MEMORY (mã thoát 10)
  để runner chạy lại với oom_fallback (batch_size 4).
- Thư mục model phải có model.bin và config.json, nếu không MODEL_LOAD_FAILED ngay (chuỗi không phải thư mục
  bị faster-whisper hiểu là tên model và tải từ Hugging Face).
- `vad_filter: false` (không phải mặc định): chế độ theo lô không tự chia audio khi tắt VAD (RuntimeError "No
  clip timestamps found" với audio từ 30 s trở lên), và nếu tự chia cửa sổ 30 s cố định thì câu cuối cửa sổ
  chưa có token mốc kết thúc bị bỏ (chế độ theo lô không seek lại như chế độ tuần tự; trên clip_30s_en mất câu
  thứ 6). Vì vậy khi tắt VAD adapter dùng `WhisperModel.transcribe` tuần tự (seek đúng, ngưỡng
  no_speech/log_prob có hiệu lực, `condition_on_previous_text=False` như chế độ theo lô); batch_size không
  dùng. Với VAD (mặc định), cửa sổ là các vùng có tiếng gộp tới 30 s, mỗi vùng đệm 400 ms ở hai đầu: đo trên
  hai clip 30 s và hai video mẫu 60 s không câu nào bị rơi.
- Thêm tham số `word_timestamps` (mặc định true) vào khối YAML. vram_gb khai báo theo README (int8 batch 8:
  4,5 GB; fp16: 6,1 GB; bản small 1,5 GB), chưa đo vì GPU máy dev đang bận.

## Hệ quả

- Câu sát lời nói thật; câu nhiều người nói vẫn có thể xảy ra (Whisper không biết người nói) và được khâu
  diarize tách theo words.
- Video không phải en/zh dừng sau một lô (tối đa 8 khối 30 s) thay vì chép hết.
