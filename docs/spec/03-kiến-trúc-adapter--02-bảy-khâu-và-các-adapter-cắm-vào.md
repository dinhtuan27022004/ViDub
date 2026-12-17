## Kiến trúc adapter

### Bảy khâu và các adapter cắm vào

Mỗi khâu có một adapter chạy mặc định, là adapter ghi trong `configs/pipeline.yaml`. Các adapter còn lại dùng khi cần thay thế, khi thiếu bộ nhớ GPU, hoặc để so sánh trên cùng bộ metric.

Chạy mặc định Dự phòng hoặc thay thế Dùng để so sánh Bản fine-tune của nhóm

`job.json`**job.json đi qua mọi khâu.** Các khâu không gọi nhau trực tiếp, chỉ trao đổi qua job.json và file audio của job.

1

**Tách audio**`extract`

`ffmpeg_extract`mặc định

Lấy audio ra từ file tải lên. Không dùng model.

2

**Tách giọng và nhạc nền**`separate`

`demucs`mặc định

Tách lời thoại khỏi nhạc nền.

3

**Nhận dạng lời thoại**`asr`

`faster_whisper`mặc định

Chép lời thoại tiếng Anh, tiếng Trung.

`whisperx_align`mặc định

Bước con chạy ngay sau, căn mốc thời gian theo từng từ.

4

**Phân biệt người nói**`diarize`

`pyannote`mặc định

Gán nhãn ai đang nói, cắt mẫu giọng từng người.

`single_speaker`thay thế

Khi tắt phân biệt người nói, coi mọi câu là một người.

5

**Dịch sang tiếng Việt**`translate`Dịch theo ma trận xưng hô đã duyệt. Chọn adapter qua API khi tạo job; web dùng mặc định máy chủ.

`qwen25_hf`mặc định

Bộ dịch chính, dịch theo lô có ngữ cảnh và xưng hô. Cũng chạy tác vụ `address_suggest`, `shorten`.

`qwen25_gguf`dự phòng

Dùng khi hết bộ nhớ GPU hoặc bitsandbytes lỗi. Nhận ngữ cảnh xưng hô như bản chính.

`nllb200`so sánh

Mốc để so điểm dịch, không dùng được ma trận xưng hô. Cũng là bộ dịch khi chạy thử trên máy không GPU.

6

**Tổng hợp giọng Việt**`tts`Chọn adapter qua API khi tạo job; web dùng mặc định máy chủ. Chế độ `clone_per_line` chỉ chạy trên adapter clone được.

`indextts2_vi`mặc định

Baseline chính của GĐ1.

`indextts25_vi`bản fine-tune của nhóm

Nhóm fine-tune ở GĐ2, chất lượng chưa đo. Nếu qua cổng kiểm tra chất lượng thì thành mặc định ở GĐ3.

`f5tts_vi`so sánh

TTS thứ hai để so sánh.

`vixtts`so sánh

TTS thứ ba, chỉ để so A/B.

`indextts25_base`so sánh

Bản gốc trước fine-tune, không dùng cho job thật.

`mms_tts_vie`so sánh

Mốc thấp, không clone giọng, không hỗ trợ `clone_per_line`. Cũng dùng để chạy thử trên máy không GPU.

7

**Trộn và ghép video**`mix`

`ffmpeg_mix`mặc định

Trộn giọng Việt với nhạc nền, ghép vào video. Không dùng model.

