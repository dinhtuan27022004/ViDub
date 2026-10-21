Đồ án tốt nghiệp · Kế hoạch toàn hệ thống

# Hệ thống lồng tiếng Việt cho phim Anh và Trung

Nhập một video tiếng Anh hoặc tiếng Trung, hệ thống tách lời thoại, dịch sang tiếng Việt, đọc lại bằng giọng Việt giữ chất giọng diễn viên gốc, rồi ghép với nhạc nền thành video hoàn chỉnh. Nhóm 3 người.

3 thành viên TTS: IndexTTS 2.5 fine-tune tiếng Việt, dự phòng IndexTTS2 Web: React + FastAPI + Celery [Prototype giao diện](https://claude.ai/artifact/HYiKrHNbCiWV6bdv59y26A) Cập nhật 11/10/2026

PipelineGiai đoạnAdapterThời lượngChức năng webAPIHệ thốngChecklistMetricRủi ro

**Hai việc còn thiếu thông tin:** GPU nhóm dùng được (fine-tune đầy đủ cần GPU 24 GB, Colab hoặc Kaggle chỉ đủ cho bản thử) và email trường để đăng ký dữ liệu viVoice, PhoAudiobook.

## Kiến trúc pipeline

Bảy khâu chạy nối tiếp phía backend, giao diện web gọi vào pipeline qua API. Các khâu trao đổi với nhau qua một file JSON chung, và mỗi khâu là một adapter nên đổi model chỉ cần sửa file cấu hình. Job luôn dừng hai lần chờ người dùng (ô viền đứt): sau khâu 4 và trước khâu 6.

1Tách audioffmpeg, 16 kHz mono cho ASR

2Tách giọng và nhạc nềnDemucs htdemucs

3Nhận dạng lời thoạifaster-whisper large-v3, WhisperX căn mốc theo từ

4Phân biệt người nóipyannote, cắt mẫu giọng từng nhân vật

Dừng · awaiting_speakersThông tin nhân vật + Ma trận xưng hôNgười dùng đặt tên, chọn giọng, duyệt cách xưng hô gợi ý

5Dịch sang tiếng ViệtQwen2.5 7B Instruct, theo ma trận xưng hô, giới hạn độ dài theo thời lượng

Dừng · awaiting_reviewDuyệt phụ đềNgười dùng sửa câu dịch rồi bấm Tiếp tục

6Tổng hợp giọng ViệtAdapter IndexTTS2, F5-TTS, viXTTS; sau fine-tune thêm IndexTTS 2.5 tiếng Việt

7Trộn và ghép videoffmpeg atempo, ducking nhạc nền, xuất MP4

## Bốn giai đoạn

Dựng hệ thống chạy được đầu-cuối trước bằng model có sẵn, mọi khâu cắm theo adapter. Fine-tune bắt đầu khi đã có hệ thống và bảng số liệu baseline để so sánh. Trong giai đoạn 1, dữ liệu được chuẩn bị song song nhưng chưa huấn luyện.

Giai đoạn 1

### Hệ thống chạy được với model có sẵn

- Cả nhóm chốt job.json, OpenAPI nháp và giao diện adapter cho 7 khâu
- Adapter cho các khâu dùng model có sẵn, CLI chạy đầu-cuối một đoạn phim, rồi API và worker
- Trạng thái `awaiting_speakers`, endpoint ma trận, `address_suggest` bản đơn giản, prompt dịch theo ma trận (làm sớm vì ma trận chặn khâu dịch)
- Cắm adapter IndexTTS2 tiếng Việt cộng đồng, F5-TTS tiếng Việt, viXTTS; song song đăng ký, lọc, chuẩn hoá dữ liệu, kiểm tra tokenizer
- Dựng web MVP theo prototype trên API giả lập, gồm Thông tin nhân vật, Ma trận xưng hô, Duyệt phụ đề; rồi nối API thật
- Chạy bảng baseline cho mọi adapter

Xong khi: tải một video lên web, qua Thông tin nhân vật và Ma trận xưng hô, ra video tiếng Việt; có bảng metric baseline cho từng adapter TTS.

Giai đoạn 2

### Fine-tune và hoàn thiện

- Port trainer sang 2.5, fine-tune thử 20 đến 30 giờ, qua cổng kiểm tra, rồi fine-tune bản chính kèm embedding thời lượng (mức 3)
- Mỗi checkpoint đăng ký thành adapter `indextts25_vi` và tự chạy benchmark
- Diarization, gộp câu, mẫu giọng sạch, dịch theo ngữ cảnh, hoàn thiện gợi ý xưng hô, tác vụ `shorten`, `/me/dashboard`, trộn âm, API cho các màn còn lại
- Chế độ `clone_per_line` trong adapter TTS
- "Rút gọn giúp tôi", thống kê Trang chủ, các màn còn lại của khu người dùng, khu quản trị, gán nhãn tay cho bộ test

Xong khi: checkpoint tiếng Việt chính huấn luyện xong và mỗi khâu có số đo trên bộ test.

Giai đoạn 3

### Tích hợp và đánh giá

- Đổi cấu hình TTS sang checkpoint fine-tune, không sửa code pipeline
- Chạy benchmark đầy đủ cho mọi adapter TTS, so sánh mức thời lượng 1 và 3
- Tổ chức đợt chấm MOS trên web, phân tích kết quả
- Hoàn thiện demo trên máy demo

Xong khi: đóng băng tính năng và có đủ bảng số liệu cho báo cáo.

Giai đoạn 4

### Báo cáo và bảo vệ

- Viết các chương báo cáo
- Ghép báo cáo và slide, quay video demo
- Tập dượt bảo vệ, chuẩn bị câu hỏi phản biện

Xong khi: nộp báo cáo, slide, mã nguồn và video demo.

ADAPTER-START

## Kiến trúc adapter

Mỗi khâu của pipeline là một adapter có cùng giao diện. Đổi model chỉ cần sửa file cấu hình, không sửa code pipeline. Nhờ vậy hệ thống chạy được ngay bằng model có sẵn, rồi checkpoint fine-tune chỉ là thêm một adapter TTS nữa để so sánh trên cùng bộ metric.

### Một khâu gọi adapter như thế nào

Ví dụ dưới đây lấy khâu tts. Các khâu khác đi đúng bốn bước này, chỉ khác tên khâu và tên hàm chung.

1 · File cấu hình

#### Chọn adapter cho từng khâu

configs/pipeline.yaml `stages: tts: adapter: **indextts2_vi**` Sửa ở đây khi đổi model

tên adapter

2 · Registry

#### Tìm adapter theo tên

dubcore/registry.py

Tra tên trong danh sách adapter đã đăng ký rồi tạo adapter đó.

Bước này chưa nạp model.

adapter đã tạo

3 · Khâu

#### Đọc, gọi, ghi

dubcore/stages/tts.py

Đọc `job.json`, gọi giao diện chung, ghi kết quả vào `job.json`.

Khâu tts chỉ gọi hàm `synthesize` và không biết tên model.

Code giữ nguyên

gọi hàm chung

4 · Adapter cụ thể

#### Bọc một model

dubcore/adapters/tts/

Mọi adapter của khâu tts có cùng hàm `synthesize`, nên thay cho nhau được.

- indextts2_vi đang chọn
- f5tts_vi
- vixtts

**Đổi model chỉ cần đổi một dòng cấu hình, code khâu giữ nguyên.** Ví dụ chọn `f5tts_vi` thay cho `indextts2_vi` thì khâu tts chạy F5-TTS tiếng Việt. Tham số riêng của F5-TTS đã khai sẵn thành một preset cùng tên trong file cấu hình, nên chỉ cần chọn tên.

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

### Nguyên tắc

- Khâu không biết tên model. Mỗi khâu chỉ có hàm run(job_dir, cfg, progress): đọc và ghi job.json, gọi một Protocol (Extractor, Separator, ASR, Aligner, Diarizer, Translator, AddressSuggester, TTSAdapter, Mixer). Đổi model chỉ cần đổi adapter và params, hoặc chọn preset, trong configs/pipeline.yaml. Job chọn được adapter TTS và adapter dịch qua options.tts.adapter và options.translation.adapter (canon mục 19); các khâu khác chọn bằng cấu hình máy chủ. Không sửa code khâu.
- Khai báo khả năng, không viết if theo tên model. Mỗi adapter có capabilities: ngôn ngữ, clone, clone_per_line, needs_ref_text, uses_address (dịch), kiểu điều khiển thời lượng (none/speed/total_duration/tokens), speed_range, sample rate, VRAM và giấy phép. DurationController, GET /system/capabilities (duration_modes, duration_factor_range, available, qua registry.describe_stage) và benchmark chỉ đọc capabilities.
- Khởi tạo nhẹ, nạp nặng, chỉ dùng file cục bộ. __init__ chỉ lưu tham số và dựng capabilities. Thư viện nặng (torch, f5_tts, indextts...) chỉ import trong load(), và load() đi qua AdapterBase.wrap_load để mọi lỗi nạp thành MODEL_LOAD_FAILED. Model tải trước bằng scripts/fetch_models.py vào /data/models, sha256 ghi ở models.lock.yaml; params chỉ nhận đường dẫn cục bộ (canon mục 18). Nhờ vậy API chạy ở venv core vẫn liệt kê được adapter mà không cần cài torch.
- Cô lập bằng venv và tiến trình con. Mỗi lần chạy một khâu, hoặc một lô tác vụ lẻ synthesize/retranslate/address_suggest/shorten, là một tiến trình python -m dubcore.run, dùng python của venv thuộc adapter (venv dựng bằng uv). Các tiến trình chỉ trao đổi qua job.json và file audio trong /data/jobs/{job_id}/. Tiến độ đi trên kênh riêng (fd đã dup), mọi print của thư viện sang stderr. Tiến trình thoát là VRAM được trả hết. Huỷ job là kill tiến trình.
- Thời lượng là chính sách chung, không nằm trong adapter. Adapter chỉ cung cấp núm (speed, total_duration, tokens). DurationController chọn none, regenerate (mức 1), native (mức 2 và 3) hoặc post_stretch theo capabilities. Người dùng truyền duration_factor thì speed = 1 / duration_factor. Tổng speed × tốc độ ngầm của native × post_stretch × atempo của mix không vượt max_total_speedup = 1,3; câu vẫn dài hơn khe thì gắn too_long để khâu dịch rút gọn. Độ dài luôn đo lại từ file bằng speech_span(top_db=40) sau khi cắt lặng, không tin số adapter tự báo.
- Lỗi phải tường minh, adapter không tự đổi hành vi. Mọi lỗi là AdapterError có mã. dubcore.run đổi mã đó sang mã lỗi khâu canon (mục 6, 18 và 19, có TTS_FAILED) bằng bảng ADAPTER_TO_STAGE trong types.py và giữ mã gốc trong error.details.adapter_code. Ví dụ: F5-TTS thiếu ref_text thì báo REF_TEXT_REQUIRED (thành TTS_FAILED), không âm thầm gọi Whisper.
- Văn bản đưa vào model phải được chuẩn hoá giống lúc model được huấn luyện, và chuẩn hoá như nhau cho văn bản mẫu và văn bản cần sinh. F5 tiếng Việt và indextts25_vi dùng NFC, normalize_vi (chỉ cho phần tiếng Việt) rồi đổi chữ thường. IndexTTS 2.5 không tự chuẩn hoá khi lang='vi', nên adapter tự làm rồi truyền text_normalization=False.
- Có đo mới so được. Mọi adapter phải qua cùng bộ contract test và tự ghi số đo chuẩn: thời gian nạp, RTF, đỉnh VRAM (NVML toàn GPU trừ mức nền, kèm torch.cuda.max_memory_reserved() làm số dự phòng), lệch thời lượng, total_speedup. Benchmark chung (python -m dubcore.bench run|score|report) chấm CER/WER (PhoWhisper-large), SECS, UTMOS và MOS. Mọi adapter dùng cùng bộ câu, cùng seed, cùng sample rate khi chấm và cùng chuẩn hoá loudness.

### Adapter dự kiến

Mỗi adapter được giải thích riêng: model là gì, làm gì trong hệ thống, khi nào dùng và cần lưu ý gì. Thông số kỹ thuật và nguồn kiểm chứng nằm trong mục Chi tiết kỹ thuật của từng thẻ.

Lấy âm thanh ra khỏi video · extract

Khâu đầu tiên lấy phần âm thanh ra khỏi file người dùng tải lên và đổi sang đúng định dạng mà các khâu sau cần. Khâu này chỉ có một adapter là ffmpeg_extract. Nó chạy trên CPU và không dùng model AI nào.

ffmpeg_extract [Must] GĐ1

#### ffmpeg, lấy âm thanh và ảnh đại diện từ file tải lên

Đây không phải model AI. ffmpeg và ffprobe là hai công cụ dòng lệnh phổ biến để đọc và chuyển đổi file âm thanh, video.

- **Trong hệ thống**
  Nhận file video hoặc audio người dùng tải lên. Trả ra hai file WAV (16 kHz mono cho chép lời, 44,1 kHz stereo cho tách giọng), ảnh thumbnail nếu có video, và ghi thời lượng vào job.json.
- **Khi nào dùng**
  Adapter duy nhất của khâu, luôn chạy đầu tiên trong pipeline.
- **Điểm mạnh**
  Chỉ dùng tham số ffmpeg phổ biến và không phụ thuộc thư viện model, nên chỉ cần venv core, không cần GPU.
- **Cần lưu ý**
  File lỗi hoặc không có luồng âm thanh đã bị API chặn lúc tải lên (MEDIA_PROBE_FAILED). Nếu ffmpeg vẫn lỗi trong khâu này thì job báo FFMPEG_FAILED.
- **Cần gì để chạy**
  Không cần GPU (VRAM 0), chạy trên CPU. Không cần văn bản của mẫu giọng.
- **Giấy phép**
  ffmpeg theo LGPL hoặc GPL tuỳ bản build. Đây là giấy phép mã nguồn mở, dùng cho nghiên cứu và demo được.

##### ▸ Chi tiết kỹ thuật

- **Model**
  Không có model
- **Thư viện**
  ffmpeg và ffprobe CLI (subprocess). ffprobe đọc thời lượng, luồng audio và video; ffmpeg -vn -ac 1 -ar 16000 ra source_16k.wav, -ac 2 -ar 44100 ra source_44k.wav; lấy một khung hình ở 10% thời lượng làm thumbnail.jpg
- **Ghi chú cài đặt**
  Venv core. Params asr_sr 16000, sep_sr 44100, thumbnail_at 0.1 (khung hình ở 10% thời lượng), timeout_s 300.
- **VRAM**
  0 (CPU, venv core)
- **Giấy phép**
  ffmpeg: LGPL hoặc GPL tuỳ bản build
- **Vai trò (bản gốc)**
  Khâu đầu tiên của pipeline (trọng số tiến độ 0,03, hàng đợi cpu). Tạo audio/source_16k.wav cho ASR, audio/source_44k.wav cho Demucs, audio/thumbnail.jpg khi có video; ghi has_video và thời lượng vào job.json. Định dạng và luồng audio đã được API kiểm khi tải lên (422 MEDIA_PROBE_FAILED); lỗi ffmpeg trong khâu này là FFMPEG_FAILED (mã thoát 14)
- **Kiểm chứng**
  Logic nội bộ với tham số ffmpeg phổ biến; không phụ thuộc thư viện model. Đã thêm Stage.EXTRACT, Protocol Extractor và stages.extract để pipeline đủ 7 khâu

Tách giọng nói khỏi nhạc nền · separate

Khâu này tách âm thanh gốc thành hai file: giọng nói, và nhạc nền cùng mọi âm thanh còn lại. Giọng nói dùng để nhận dạng lời và cắt mẫu giọng, còn nhạc nền được giữ để trộn với giọng Việt ở khâu cuối, nên khâu luôn chạy. Hiện chỉ có một adapter là demucs, mặc định dùng model htdemucs_ft.

demucs [Must] GĐ1; GĐ2

#### Demucs, tách giọng nói và nhạc nền thành hai file

Demucs là thư viện tách nguồn âm thanh mã nguồn mở của facebookresearch. Nhóm dùng Demucs 4 với model htdemucs_ft.

- **Trong hệ thống**
  Nhận file âm thanh 44,1 kHz từ khâu extract. Trả ra vocals.wav (giọng nói) và bgm.wav (nhạc nền cùng mọi âm thanh còn lại).
- **Khi nào dùng**
  Adapter duy nhất của khâu và luôn chạy, vì khâu trộn cuối luôn cần file nhạc nền.
- **Điểm mạnh**
  Chế độ two-stems tách thẳng ra đúng hai phần pipeline cần, giọng nói và phần nền, chỉ bằng một lệnh.
- **Cần lưu ý**
  README ghi htdemucs_ft chậm hơn htdemucs khoảng 4 lần, nên nhóm sẽ đo rồi mới chốt model. Thư viện không còn bảo trì tích cực, và nạp model từ thư mục cục bộ chưa chạy thử.
- **Cần gì để chạy**
  Mặc định chạy GPU; profile cpu_debug chạy htdemucs trên CPU. README ghi khoảng 7 GB VRAM với tham số mặc định, khoảng 3 GB khi đặt --segment 8; chưa đo trên máy nhóm. Không cần văn bản mẫu.
- **Giấy phép**
  MIT: được dùng, sửa và chia sẻ tự do, chỉ cần giữ thông báo bản quyền. Dùng cho nghiên cứu và demo đều được.

##### ▸ Chi tiết kỹ thuật

- **Model**
  htdemucs_ft (khi hạ bậc OOM dùng htdemucs). Trọng số tải trước vào /data/models/demucs, gọi kèm --repo để không tải lúc chạy
- **Thư viện**
  demucs 4 (facebookresearch/demucs). README trỏ sang fork adefossez/demucs và ghi là không còn bảo trì tích cực. Gọi qua demucs.separate.main([...]) hoặc CLI
- **Ghi chú cài đặt**
  Venv demucs, gọi demucs.separate.main([...]) hoặc CLI, không dựa vào demucs.api. Params two_stems vocals, segment 7 (model nhận tối đa 7,8 s), shifts 1, repo /data/models/demucs; OOM thì htdemucs, segment 5.
- **VRAM**
  Theo README: khoảng 7 GB với tham số mặc định, khoảng 3 GB khi đặt --segment 8. Model Hybrid Transformer chỉ nhận segment tối đa 7,8 s nên đặt 7. Chưa đo trên máy của nhóm
- **Giấy phép**
  MIT
- **Vai trò (bản gốc)**
  Tách vocals.wav và bgm.wav bằng --two-stems=vocals. Bắt buộc vì mix luôn cần stem bgm. Stem vocals dùng cho ASR và để cắt mẫu giọng sạch
- **Kiểm chứng**
  Đã đọc README nhánh main: --two-stems=vocals; -n htdemucs_ft (chậm hơn htdemucs khoảng 4 lần); --segment; demucs.separate.main(...); bảng yêu cầu VRAM. docs/api.md có mô tả demucs.api.Separator, nhưng gói trên PyPI có module api hay không thì chưa kiểm chứng, nên adapter không dựa vào module đó. Nạp model từ thư mục cục bộ bằng --repo: chưa chạy thử

Chép lời thoại thành chữ · asr

Khâu này nghe file giọng nói rồi chép lại thành từng câu, mỗi câu có mốc bắt đầu và kết thúc. Mốc của câu chính là khe thời gian để đặt giọng Việt vào. Khâu chỉ có một adapter là faster_whisper, dùng Whisper large-v3 cho tiếng Anh và tiếng Trung.

faster_whisper [Must] GĐ1

#### Whisper large-v3, chép lời tiếng Anh và tiếng Trung thành chữ

Whisper là model nhận dạng giọng nói của OpenAI. faster-whisper là thư viện của SYSTRAN, chạy cùng model Whisper large-v3 nhưng qua bộ chạy CTranslate2.

- **Trong hệ thống**
  Nhận file giọng nói từ Demucs. Trả ra các câu có mốc bắt đầu, kết thúc, nội dung và độ tin cậy, kèm ngôn ngữ phát hiện được và xác suất của nó.
- **Khi nào dùng**
  Adapter mặc định và duy nhất để chép lời. Máy không có GPU (profile cpu_debug) dùng bản faster-whisper-small trên CPU.
- **Điểm mạnh**
  Tự nhận ra ngôn ngữ nên báo lỗi rõ khi video không phải tiếng Anh hay tiếng Trung; không chép được câu nào thì cũng báo lỗi riêng.
- **Cần lưu ý**
  Số VRAM trong README là đo cho large-v2; large-v3 chưa đo, chỉ dự kiến tương đương. Ngôn ngữ khác tiếng Anh và tiếng Trung bị dừng ở khâu này (LANGUAGE_NOT_SUPPORTED).
- **Cần gì để chạy**
  Mặc định chạy GPU; profile cpu_debug chạy bản small trên CPU. README đo large-v2 cần khoảng 4,5 GB (int8, batch 8) đến 6,1 GB (fp16, batch 8); large-v3 chưa đo. Không cần văn bản mẫu.
- **Giấy phép**
  Code faster-whisper và trọng số Whisper đều theo MIT, dùng tự do cho nghiên cứu và demo, chỉ cần giữ thông báo bản quyền.

##### ▸ Chi tiết kỹ thuật

- **Model**
  Whisper large-v3 bản CTranslate2 (Systran/faster-whisper-large-v3), tải trước vào /data/models/faster-whisper-large-v3; WhisperModel nhận đường dẫn thư mục nên không tải lúc chạy
- **Thư viện**
  faster-whisper (SYSTRAN): WhisperModel + BatchedInferencePipeline
- **Ghi chú cài đặt**
  Venv speech, model đọc từ /data/models/faster-whisper-large-v3. Params compute_type int8_float16, batch_size 8, beam_size 5, vad_filter true; OOM thì batch_size 4, profile gpu24 dùng batch 16, float16.
- **VRAM**
  README đo large-v2 trên GPU: int8 batch 8 khoảng 4,5 GB; fp16 batch 8 khoảng 6,1 GB. large-v3 chưa đo, dự kiến tương đương
- **Giấy phép**
  MIT (code); trọng số Whisper MIT
- **Vai trò (bản gốc)**
  ASR chính cho en/zh. Phát hiện ngôn ngữ (language, language_probability) để báo LANGUAGE_NOT_SUPPORTED (mã thoát 13). Không ra câu nào thì báo NO_SPEECH_DETECTED (mã thoát 12). Cung cấp asr_confidence
- **Kiểm chứng**
  Đã đọc faster_whisper/transcribe.py nhánh master. WhisperModel(model_size_or_path, device="auto", device_index, compute_type="default", ...). BatchedInferencePipeline.transcribe(audio, language=None, beam_size=5, word_timestamps=False, vad_filter=True, batch_size=8, ...). WhisperModel.transcribe có vad_filter mặc định False. README có ví dụ compute_type="int8_float16"

whisperx_align [Must] GĐ1

#### WhisperX align, gắn mốc thời gian cho từng từ

Đây là phần căn mốc của thư viện WhisperX. Nó dùng model wav2vec2 (một loại model nhận dạng giọng nói) riêng cho tiếng Anh và tiếng Trung để xác định lúc mỗi từ bắt đầu và kết thúc.

- **Trong hệ thống**
  Nhận các câu Whisper vừa chép cùng file giọng nói. Trả lại các câu đó kèm danh sách từ, mỗi từ có mốc bắt đầu và kết thúc.
- **Khi nào dùng**
  Bước con bắt buộc của khâu asr, chạy chung tiến trình với faster_whisper, chỉ nạp sau khi Whisper đã được giải phóng.
- **Điểm mạnh**
  Mốc theo từ giúp cắt, gộp câu đúng ranh giới từ và lấy đúng lời nói trong đoạn mẫu giọng, tức ref_text cho f5tts_vi.
- **Cần lưu ý**
  VRAM chưa kiểm chứng, chỉ ước tính 1 đến 2 GB. Giấy phép của từng model căn mốc cũng chưa kiểm chứng.
- **Cần gì để chạy**
  Mặc định chạy GPU; profile cpu_debug chạy trên CPU. Ước tính 1 đến 2 GB VRAM, chưa đo. Không cần văn bản mẫu; ngược lại, các từ nó gắn mốc là nguồn để ghép văn bản mẫu.
- **Giấy phép**
  Thư viện whisperx theo BSD-2-Clause, dùng tự do cho nghiên cứu và demo. Giấy phép của hai model wav2vec2 chưa kiểm chứng, cần xem trước khi ghi vào báo cáo.

##### ▸ Chi tiết kỹ thuật

- **Model**
  Model align mặc định của WhisperX. en: WAV2VEC2_ASR_BASE_960H (torchaudio). zh: jonatasgrosman/wav2vec2-large-xlsr-53-chinese-zh-cn. Tải trước vào /data/models/whisperx_align và gọi với model_cache_only=True
- **Thư viện**
  whisperx 3.8.x: load_align_model + align
- **Ghi chú cài đặt**
  Venv speech chung với faster-whisper và pyannote, vì whisperx đòi torch~=2.8 và pyannote-audio>=4.0. Params model_name null (model mặc định), model_dir /data/models/whisperx_align, model_cache_only true.
- **VRAM**
  Chưa kiểm chứng, ước tính 1–2 GB với wav2vec2 large. Theo canon, chỉ nạp sau khi đã giải phóng whisper
- **Giấy phép**
  whisperx BSD-2-Clause. Giấy phép của từng model align: chưa kiểm chứng
- **Vai trò (bản gốc)**
  Lấy mốc thời gian mức từ để cắt và gộp câu, chọn span cho mẫu giọng và ghép ref_text khớp đúng span
- **Kiểm chứng**
  Đã đọc whisperx/alignment.py nhánh main. load_align_model(language_code, device, model_name=None, model_dir=None, model_cache_only=False). align(transcript, model, align_model_metadata, audio, device, interpolate_method="nearest", return_char_alignments=False, ...). zh nằm trong LANGUAGES_WITHOUT_SPACES. pyproject đòi Python >=3.10,<3.14, torch~=2.8.0, faster-whisper>=1.2.0, pyannote-audio>=4.0.0, nên gom chung venv speech với pyannote

Nhận ra ai đang nói · diarize

Khâu này gán mỗi câu cho một người nói (SPK_0, SPK_1...) và cắt cho mỗi người một mẫu giọng dài 4 đến 10 giây để TTS bắt chước giọng. Mặc định chạy pyannote. Khi người dùng tắt tách người nói, hệ thống dùng single_speaker và coi cả video chỉ có một người nói.

pyannote [Must] GĐ1

#### pyannote, nhận ra ai đang nói và cắt mẫu giọng từng người

pyannote.audio là thư viện mã nguồn mở chuyên phân biệt người nói. Nhóm dùng model speaker-diarization-community-1, dự phòng bằng bản cũ speaker-diarization-3.1.

- **Trong hệ thống**
  Nhận file giọng nói và các câu từ khâu asr. Gán mỗi câu nhãn SPK_0, SPK_1..., rồi cắt cho mỗi người một mẫu refs/SPK_n.wav dài 4 đến 10 giây, kèm lời nói trong mẫu (cách ghi này còn chờ nhóm duyệt).
- **Khi nào dùng**
  Adapter mặc định khi tách người nói đang bật (options.diarize.enabled=true).
- **Điểm mạnh**
  Có chế độ mỗi thời điểm chỉ một người nói nên dễ ghép với mốc câu của ASR, và nhận trước được số người nói, hoặc số người nói tối thiểu và tối đa.
- **Cần lưu ý**
  Model bị gated: phải chấp nhận điều kiện trên Hugging Face và dùng HF_TOKEN để tải trước. VRAM chưa kiểm chứng, và nạp từ thư mục cục bộ khi offline chưa chạy thử.
- **Cần gì để chạy**
  Thư viện mặc định chạy CPU; cấu hình của nhóm đưa lên GPU và quay về CPU khi thiếu VRAM. VRAM chưa kiểm chứng. Không cần văn bản mẫu.
- **Giấy phép**
  Model community-1 theo CC-BY-4.0: dùng cho nghiên cứu và demo được nếu ghi nguồn; muốn tải phải chấp nhận điều kiện trên Hugging Face và có HF token. Code pyannote.audio theo MIT.

##### ▸ Chi tiết kỹ thuật

- **Model**
  pyannote/speaker-diarization-community-1 (dự phòng: bản legacy pyannote/speaker-diarization-3.1). Model gated: scripts/fetch_models.py dùng HF_TOKEN tải trước vào /data/models/speaker-diarization-community-1; lúc chạy khâu không cần token
- **Thư viện**
  pyannote.audio 4.x: Pipeline.from_pretrained(<thư mục cục bộ>)
- **Ghi chú cài đặt**
  Venv speech. Pipeline.from_pretrained(<thư mục cục bộ>), tải trước bằng scripts/fetch_models.py với HF_TOKEN. Params device cuda, exclusive true, ref_min_s 4.0, ref_max_s 10.0, ref_min_confidence 0.7; OOM thì device cpu.
- **VRAM**
  Chưa kiểm chứng. Pipeline mặc định chạy CPU; chuyển lên GPU bằng pipeline.to(torch.device("cuda"))
- **Giấy phép**
  community-1: CC-BY-4.0, gated (phải chấp nhận điều kiện trên HF và có HF token để tải). Code pyannote.audio: MIT
- **Vai trò (bản gốc)**
  Gán nhãn SPK_n. Chọn span 4–10 s cho refs/SPK_n.wav. Khi options.diarize.enabled=false, registry.resolve_stage đổi sang khối disabled (single_speaker), nên không chạy venv speech
- **Kiểm chứng**
  Đã đọc README của pyannote-audio nhánh main và model card. Pipeline.from_pretrained("pyannote/speaker-diarization-community-1", token=...). Gọi pipeline(audio, num_speakers=...) hoặc truyền min_speakers/max_speakers. Kết quả có output.speaker_diarization và output.exclusive_speaker_diarization (mỗi thời điểm chỉ một người nói, dễ ghép với mốc ASR). DiarizationPipeline của WhisperX cũng mặc định dùng community-1. Nạp từ thư mục cục bộ khi offline: chưa chạy thử

single_speaker [Must] GĐ1

#### single_speaker, coi cả video chỉ có một người nói

Đây không phải model. Đây là đoạn code nhỏ nhóm tự viết trong dubcore, dùng ffmpeg để cắt mẫu giọng.

- **Trong hệ thống**
  Nhận các câu từ khâu asr. Gán SPK_0 cho mọi câu, cắt một mẫu refs/SPK_0.wav và ghép ref_text từ lời của các câu được chọn làm mẫu.
- **Khi nào dùng**
  Chạy khi người dùng tắt tách người nói, trong profile cpu_debug, và là cách chạy tạm khi chưa tải được model của pyannote (phải tắt tách người nói, hệ thống không tự đổi).
- **Điểm mạnh**
  Chạy trên CPU trong venv core, không cần model hay HF_TOKEN, nên vẫn thử được cả pipeline khi chưa có pyannote.
- **Cần lưu ý**
  Mọi câu dùng chung một mẫu giọng, nên video nhiều người nói sẽ chỉ có một giọng. Mới thử việc chọn đúng adapter trong bộ nhớ; phần cắt mẫu chưa chạy thử.
- **Cần gì để chạy**
  Không cần GPU (VRAM 0), chạy trên CPU. Văn bản mẫu được ghép tự động từ lời đã chép ở khâu asr.
- **Giấy phép**
  Code do nhóm tự viết nên không vướng giấy phép model; ffmpeg đi kèm theo LGPL hoặc GPL. Dùng cho nghiên cứu và demo được.

##### ▸ Chi tiết kỹ thuật

- **Model**
  Không có model
- **Thư viện**
  dubcore (dùng ffmpeg để cắt mẫu)
- **Ghi chú cài đặt**
  Venv core. Khai báo ở khối stages.diarize.disabled; registry.resolve_stage tự chọn khi options.diarize.enabled=false. Params ref_min_s 4.0, ref_max_s 10.0.
- **VRAM**
  0 (chạy CPU, venv core)
- **Giấy phép**
  Code của nhóm
- **Vai trò (bản gốc)**
  Dùng khi options.diarize.enabled=false (canon mục 3; khối disabled trong YAML): gán SPK_0 cho mọi câu, cắt refs/SPK_0.wav, đặt trạng thái done. Chạy ở venv core, không cần model hay HF_TOKEN. Cũng là diarizer của profile cpu_debug và dự phòng khi chưa tải được model gated
- **Kiểm chứng**
  Logic nội bộ. Đã chạy thử trong bộ nhớ: stage_command cho diarize với enabled=false trả lệnh envs/core/bin/python và adapter single_speaker

Dịch lời thoại sang tiếng Việt · translate

Khâu này dịch từng câu thoại tiếng Anh hoặc tiếng Trung sang tiếng Việt. Mỗi câu có giới hạn số ký tự theo thời lượng câu gốc (mặc định 17 ký tự mỗi giây, câu 2,68 giây được 46 ký tự) để giọng Việt đọc vừa thời gian. Mặc định chạy qwen25_hf; qwen25_gguf là cùng model ở dạng file khác, dùng dự phòng khi thiếu bộ nhớ GPU. nllb200 là model dịch nhỏ, chủ yếu làm mốc so sánh điểm dịch và chạy thử trên máy không có GPU. Khâu chỉ chạy khi job đã có `address_matrix` được duyệt; mỗi câu kèm người nói, người nghe (`segments[].addressee`), từ gọi và từ tự xưng của cặp. Sau dịch có hậu kiểm áp xưng hô: câu không dùng đúng từ của ma trận bị gắn flag `address_mismatch` ("Cần kiểm tra" ở Duyệt phụ đề).

qwen25_hf [Must] GĐ1

#### Qwen2.5 7B Instruct, bộ dịch chính có ngữ cảnh và giới hạn độ dài

Model ngôn ngữ lớn Qwen2.5 bản 7B Instruct, do nhóm Qwen phát hành trên Hugging Face. Khi nạp, trọng số được nén xuống 4 bit (kiểu NF4) để tốn ít bộ nhớ GPU hơn.

- **Trong hệ thống**
  Nhận câu gốc theo từng lô, kèm vài câu trước và sau làm ngữ cảnh, bảng thuật ngữ, tên nhân vật và ngữ cảnh xưng hô (người nói, người nghe, từ gọi, từ tự xưng). Trả ra câu tiếng Việt, được yêu cầu nằm trong số ký tự cho phép của câu (vi_max_chars).
- **Khi nào dùng**
  Chạy mặc định cho khâu dịch và cho nút Dịch giúp tôi và Rút gọn giúp tôi của từng câu, vì đây là giá trị mặc định của options.translation.adapter.
- **Điểm mạnh**
  Dịch có ngữ cảnh và đưa được thuật ngữ, tên nhân vật, cách xưng hô, giới hạn ký tự vào prompt; câu quá dài được yêu cầu rút gọn tối đa 2 lần.
- **Cần lưu ý**
  Phải đặt rõ kiểu nén "nf4", vì mặc định của thư viện là "fp4". Mức VRAM chỉ là ước tính, chưa đo.
- **Cần gì để chạy**
  Cần GPU. VRAM ước tính 5–6 GB khi dịch lô 20 câu; bảng VRAM chung của kế hoạch ghi 6–7,5 GB cho lô 8 câu. Cả hai số chưa đo. Không cần văn bản mẫu giọng.
- **Giấy phép**
  Giấy phép Apache-2.0 là giấy phép mở. Trang model trên Hugging Face không khoá truy cập (không gated) nên tải về không cần xin quyền. Đồ án dùng cho nghiên cứu và demo được.

##### ▸ Chi tiết kỹ thuật

- **Model**
  Qwen/Qwen2.5-7B-Instruct, tải trước vào /data/models/Qwen2.5-7B-Instruct, lượng tử NF4 lúc nạp
- **Thư viện**
  transformers + bitsandbytes: BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float16, bnb_4bit_use_double_quant=True)
- **Ghi chú cài đặt**
  Nạp từ /data/models/Qwen2.5-7B-Instruct với BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", compute fp16, double quant). Chạy ở venv llm; context_lines 3, temperature 0.3.
- **VRAM**
  Ước tính 5–6 GB (trọng số NF4 + KV cache cho lô 20 câu). Chưa đo
- **Giấy phép**
  Apache-2.0, không gated
- **Vai trò (bản gốc)**
  Dịch chính en/zh sang vi theo lô có ngữ cảnh (giá trị mặc định của options.translation.adapter). Prompt chứa vi_max_chars, glossary, tên nhân vật và từ gọi/tự xưng của cặp người nói–người nghe. Cùng adapter chạy address_suggest (suy người nghe, quan hệ, gợi ý từ gọi) và shorten
- **Kiểm chứng**
  HF API: license apache-2.0, gated false. Đã đối chiếu tên tham số BitsAndBytesConfig với transformers/utils/quantization_config.py nhánh main. Lưu ý: mặc định bnb_4bit_quant_type là "fp4", nên phải đặt rõ "nf4". VRAM chưa đo

qwen25_gguf [Should] GĐ1

#### Qwen2.5 7B bản GGUF chạy bằng llama.cpp, bộ dịch dự phòng

Vẫn là model Qwen2.5 7B Instruct, nhưng ở dạng file GGUF (định dạng của llama.cpp) đã nén sẵn mức Q4_K_M, tổng khoảng 4,68 GB, tách làm 2 file. Bản này chạy bằng llama-cpp-python thay cho transformers.

- **Trong hệ thống**
  Nhận và trả giống qwen25_hf: câu gốc theo lô kèm ngữ cảnh, thuật ngữ, ngữ cảnh xưng hô và giới hạn ký tự, trả ra câu tiếng Việt. Khi hạ bậc OOM cũng chạy address_suggest và shorten.
- **Khi nào dùng**
  Dự phòng: khi qwen25_hf hết bộ nhớ GPU (OOM), khâu dịch hạ một bậc sang adapter này; cũng dùng khi bitsandbytes lỗi.
- **Điểm mạnh**
  Không cần bitsandbytes, theo bảng công nghệ của kế hoạch chạy được cả trên CPU của máy phát triển, mà vẫn dùng ngữ cảnh và giới hạn ký tự như bản chính.
- **Cần lưu ý**
  Cách nạp file tách đôi bằng cách trỏ vào phần 00001 chưa kiểm chứng, chưa chạy thử. Mức VRAM cũng chỉ là ước tính, chưa đo.
- **Cần gì để chạy**
  Dùng GPU khi có, VRAM ước tính 5–6 GB khi đặt mọi lớp lên GPU, chưa đo; chạy được trên CPU. Không cần văn bản mẫu giọng.
- **Giấy phép**
  Model theo Apache-2.0, thư viện llama-cpp-python theo MIT. Cả hai là giấy phép mở, đồ án dùng cho nghiên cứu và demo được.

##### ▸ Chi tiết kỹ thuật

- **Model**
  Qwen/Qwen2.5-7B-Instruct-GGUF, bản Q4_K_M tách thành 2 file: qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf và qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf (tổng khoảng 4,68 GB). Tải trước vào /data/models/qwen2.5-7b-instruct-gguf/, sha256 ghi ở models.lock.yaml
- **Thư viện**
  llama-cpp-python (build CUDA): Llama(model_path=<file phần 00001>, n_gpu_layers=-1, n_ctx), create_chat_completion(messages). Không dùng Llama.from_pretrained(repo_id, filename, additional_files) vì hàm này tải từ HF lúc chạy, trái nguyên tắc chỉ nhận đường dẫn cục bộ
- **Ghi chú cài đặt**
  Llama(model_path=<file phần 00001>, n_gpu_layers=-1, n_ctx=8192) rồi create_chat_completion; chạy ở venv gguf. Không dùng Llama.from_pretrained vì hàm này tải từ HF lúc chạy.
- **VRAM**
  Ước tính 5–6 GB với n_gpu_layers=-1, n_ctx 8192. Chưa đo
- **Giấy phép**
  Model Apache-2.0; llama-cpp-python MIT
- **Vai trò (bản gốc)**
  Dự phòng khi OOM hoặc bitsandbytes lỗi. Là oom_fallback của khâu translate (canon mục 10), chạy ở venv gguf
- **Kiểm chứng**
  Danh sách file lấy từ HF API: Q4_K_M đúng là 2 phần. Model card ghi ngữ cảnh 32.768 token. Chữ ký Llama.__init__, from_pretrained (repo_id, filename, additional_files, local_dir...) và create_chat_completion đọc từ llama_cpp/llama.py nhánh main. Nạp file tách đôi bằng cách trỏ model_path vào phần 00001: chưa kiểm chứng, chạy thử trong GĐ1

nllb200 [Could] GĐ1

#### NLLB-200 600M, dịch từng câu riêng lẻ để làm mốc so sánh

Model dịch máy NLLB-200 bản rút gọn (distilled) 600M tham số, do Facebook phát hành trên Hugging Face. Đây là model chuyên dịch, không phải model hội thoại như Qwen.

- **Trong hệ thống**
  Nhận từng câu tiếng Anh hoặc tiếng Trung, trả ra câu tiếng Việt. Không xem các câu xung quanh, không theo giới hạn ký tự và không dùng được ma trận xưng hô (bỏ qua ngữ cảnh xưng hô).
- **Khi nào dùng**
  Chủ yếu làm mốc so sánh điểm dịch tự động (BLEU, chrF, COMET). Cũng là bộ dịch của cấu hình chạy thử trên máy không có GPU (profile cpu_debug); chọn được qua API, web không gửi.
- **Điểm mạnh**
  Nhỏ hơn nhiều so với Qwen 7B, nên là mốc rẻ để thấy dịch có ngữ cảnh và giới hạn độ dài khác dịch từng câu thế nào.
- **Cần lưu ý**
  Không kiểm soát được độ dài, nên câu dịch có thể dài hơn thời gian của câu gốc. Không theo ma trận nên hậu kiểm sẽ gắn address_mismatch nhiều; chỉ dùng làm mốc so sánh. Model card ghi tối đa 512 token, chỉ dùng cho nghiên cứu, không dùng cho sản phẩm thật hay dịch tài liệu.
- **Cần gì để chạy**
  Dùng GPU, VRAM ước tính khoảng 2 GB ở fp16, chưa đo. Cấu hình chạy thử không GPU (cpu_debug) chạy nó trên CPU. Không cần văn bản mẫu giọng.
- **Giấy phép**
  CC-BY-NC-4.0: không cho dùng thương mại, model card ghi chỉ dùng cho nghiên cứu. Đồ án dùng để đo, so sánh và demo được, nhưng không công khai video kết quả và phải ghi vào bảng giấy phép của báo cáo.

##### ▸ Chi tiết kỹ thuật

- **Model**
  facebook/nllb-200-distilled-600M, tải trước vào /data/models/nllb-200-distilled-600M
- **Thư viện**
  transformers AutoModelForSeq2SeqLM. Mã ngôn ngữ eng_Latn, zho_Hans, vie_Latn; forced_bos_token_id = tokenizer.convert_tokens_to_ids("vie_Latn")
- **Ghi chú cài đặt**
  Mã ngôn ngữ eng_Latn, zho_Hans, vie_Latn; forced_bos_token_id lấy từ mã vie_Latn. Params num_beams 4, max_length 256; chạy ở venv llm.
- **VRAM**
  Ước tính khoảng 2 GB ở fp16 (600M tham số). Chưa đo
- **Giấy phép**
  CC-BY-NC-4.0. Model card: chỉ dùng nghiên cứu, không dùng dịch tài liệu, tối đa 512 token
- **Vai trò (bản gốc)**
  Mốc so sánh BLEU/chrF/COMET: dịch từng câu, không ngữ cảnh, không giới hạn độ dài. Là bộ dịch của profile cpu_debug; chọn được qua options.translation.adapter=nllb200. uses_address=False: hậu kiểm xưng hô vẫn chạy và gắn address_mismatch, không thực hiện address_suggest/shorten (tác vụ này luôn dùng preset qwen)
- **Kiểm chứng**
  Đã đọc model card (giấy phép, giới hạn 512 token, không dùng cho production). Ba mã eng_Latn, zho_Hans, vie_Latn có trong special_tokens_map.json

Tác vụ lẻ dùng chính adapter dịch, chạy ở hàng đợi gpu_interactive như retranslate. `address_suggest` chạy khi người dùng bấm Tiếp tục ở Thông tin nhân vật: đọc lời gốc có nhãn người nói, suy ra người nghe từng câu, quan hệ giữa các nhân vật (tuổi, giới, vai), rồi gợi ý từ gọi cho từng cặp và từ tự xưng; ghi vào `address_matrix`. `shorten` ("Rút gọn giúp tôi") viết lại một hoặc nhiều câu Việt ngắn hơn, giữ xưng hô theo ma trận. Hai tác vụ này nằm ở Protocol riêng `AddressSuggester`, chỉ qwen25_hf và qwen25_gguf cài; job chọn nllb200 vẫn chạy chúng bằng preset qwen.

Đọc lời thoại tiếng Việt bằng giọng của nhân vật · tts

Khâu này biến từng câu tiếng Việt đã dịch thành giọng nói, bắt chước giọng nhân vật từ một mẫu giọng ngắn và cố nói vừa khung thời gian của câu gốc. Mặc định chạy indextts2_vi (IndexTTS2 tiếng Việt của cộng đồng); bản IndexTTS 2.5 do nhóm fine-tune (indextts25_vi) là đóng góp chính và sẽ thay mặc định ở GĐ3 nếu qua cổng kiểm tra. f5tts_vi, vixtts và mms_tts_vie dùng để so sánh, còn indextts25_base chỉ là mốc trước fine-tune.

indextts2_vi [Must] GĐ1

#### IndexTTS2 tiếng Việt cộng đồng, TTS mặc định hiện nay, clone giọng nhân vật

Bản IndexTTS2 đã được cộng đồng fine-tune cho tiếng Việt, đăng trên Hugging Face ở repo dinhthuan/index-tts-2-vietnamese. Model nền là IndexTTS-2 của IndexTeam.

- **Trong hệ thống**
  Nhận một câu tiếng Việt và file mẫu giọng của nhân vật (refs/SPK_n.wav). Trả ra file WAV đọc câu đó bằng giọng giống mẫu.
- **Khi nào dùng**
  Chạy mặc định ở GĐ1 (giá trị mặc định của options.tts.adapter) và là baseline chính để so với bản fine-tune. Nếu bản fine-tune trượt cổng kiểm tra thì vẫn giữ làm mặc định.
- **Điểm mạnh**
  Có sẵn bản tiếng Việt và clone giọng chỉ từ file mẫu, không cần văn bản của mẫu, nên được chọn làm mốc chính ở GĐ1 khi nhóm chưa fine-tune.
- **Cần lưu ý**
  Bản công khai không có núm chỉnh độ dài; phần ép dừng nhóm tự viết và bản vá tốc độ đều chưa kiểm chứng. Chưa rõ checkpoint chạy thẳng trên code gốc được hay cần code fork của tác giả.
- **Cần gì để chạy**
  Cần GPU chạy fp16, không nạp model cảm xúc Qwen 0.6B; VRAM chưa đo, plan ước lượng 5–8 GB cho nhóm IndexTTS; không cần văn bản của mẫu.
- **Clone giọng**
  Có, từ file mẫu tối đa 15 giây. Hỗ trợ clone_per_line.
- **Chỉnh độ dài câu**
  Bản gốc không có núm chỉnh độ dài. Hiện sinh ở tốc độ tự nhiên rồi tăng tốc file audio, tổng tăng tốc tối đa 1,3 lần. Ép dừng (mức 2) do nhóm tự viết, chưa kiểm chứng.
- **Giấy phép**
  Model card ghi Apache-2.0, nhưng đây là bản phái sinh của IndexTTS-2 nên nhóm coi như theo bilibili Model Use License. Dùng thương mại phải xin phép nhóm IndexTTS; đồ án chỉ dùng cho nghiên cứu.

##### ▸ Chi tiết kỹ thuật

- **Model**
  dinhthuan/index-tts-2-vietnamese, nền là IndexTeam/IndexTTS-2. Gồm gpt.pth, s2mel.pth, bpe.model, vi_bpe.vocab, config.yaml, feat1.pt, feat2.pt, wav2vec2bert_stats.pt, qwen0.6bemo4-merge/. Tải trước vào /data/models/index-tts-2-vietnamese; model phụ mà IndexTTS2 nạp từ HF cũng tải trước vào HF_HOME=/data/models/hf
- **Thư viện**
  index-tts (submodule ghim commit d9e41aa): indextts.infer_v2.IndexTTS2. Thư viện print nhiều dòng ra stdout; dubcore.run đã chuyển sang stderr
- **Ghi chú cài đặt**
  Venv indextts. model_dir /data/models/index-tts-2-vietnamese, use_fp16 true, use_qwen_emo false, forced_stop true, patch_duration_factor false; model phụ tải trước vào HF_HOME=/data/models/hf.
- **VRAM**
  Chưa kiểm chứng. Đặt use_qwen_emo=false để không nạp model cảm xúc Qwen 0.6B. Đo đỉnh VRAM trong GĐ1 bằng NVML toàn GPU trừ mức nền (canon mục 18)
- **Điều khiển thời lượng**
  Bản 2.0 công khai KHÔNG có núm thời lượng: infer_v2.py đặt cố định target_lengths = code_lens * 1.72 và use_speed = 0. Adapter khai báo NONE. TOKENS (mức 2, ép dừng) chỉ bật khi forced_stop=true; phần này nhóm tự viết qua generation_kwargs (max_mel_tokens + logits processor chặn stop token), chưa kiểm chứng. SPEED chỉ bật khi patch_duration_factor=true (vá nhân target_lengths giống cách 2.5 làm), chưa kiểm chứng; khi đó regenerate cho indextts2_vi mới chạy được. Thực tế hiện nay chạy post_stretch trong ngân sách 1,3
- **Cần ref_text**
  Không cần
- **Giấy phép**
  Model card ghi Apache-2.0, nhưng đây là bản phái sinh của IndexTTS-2 (bilibili Model Use License); dùng thương mại phải xin phép nhóm IndexTTS. Nhóm coi như theo giấy phép bilibili
- **Vai trò (bản gốc)**
  Baseline TTS chính của GĐ1 và adapter mặc định của options.tts.adapter (khoá MOS indextts2_vi_m2, canon mục 18)
- **Kiểm chứng**
  Đã đọc indextts/infer_v2.py nhánh main. IndexTTS2(cfg_path, model_dir, use_fp16, device, use_cuda_kernel, use_deepspeed, use_accel, use_torch_compile, use_qwen_emo=True, aux_paths). infer(spk_audio_prompt, text, output_path, emo_audio_prompt, emo_alpha, emo_vector, use_emo_text, emo_text, use_random, interval_silence=200, verbose, max_text_tokens_per_segment=120, stream_return, more_segment_before, **generation_kwargs); max_mel_tokens mặc định 1500. Danh sách file checkpoint lấy từ HF API. Chưa kiểm chứng: checkpoint chạy thẳng trên upstream được không, hay cần code fork của tác giả (chuẩn hoá văn bản tiếng Việt)

f5tts_vi [Must] GĐ1

#### F5-TTS tiếng Việt, TTS so sánh đặt thẳng được độ dài câu

Bản F5-TTS tiếng Việt của tác giả hynt (repo hynt/F5-TTS-Vietnamese-ViVoice), huấn luyện trên 1.000 giờ dữ liệu viVoice và VLSP 2021–2023.

- **Trong hệ thống**
  Nhận câu tiếng Việt, file mẫu giọng, văn bản của mẫu và độ dài đích. Trả ra file WAV 24 kHz giọng giống mẫu, dài gần đúng độ dài đích.
- **Khi nào dùng**
  TTS thứ hai để so sánh với IndexTTS, có trong bộ MOS chính (khoá f5tts_vi_m2). Cũng là adapter mẫu cho các adapter khác làm theo.
- **Điểm mạnh**
  Đặt thẳng được tổng thời lượng câu ngay trong model (fix_duration) mà không cần fine-tune; theo code, sai số làm tròn chỉ khoảng 11 ms mỗi đoạn.
- **Cần lưu ý**
  Bắt buộc có văn bản của mẫu, mà mẫu và văn bản đều là lời gốc tiếng Anh hoặc Trung. Vì vậy giọng Việt dễ lơ lớ, lệch thanh điệu, lặp hoặc nuốt chữ; nhóm sẽ đo riêng mẫu cùng và khác ngôn ngữ.
- **Cần gì để chạy**
  Cần GPU và bắt buộc có văn bản của mẫu giọng; VRAM chưa kiểm chứng, phần mô tả adapter ước tính 3–4 GB còn bảng VRAM của plan ghi 2–3 GB.
- **Clone giọng**
  Có, cần mẫu kèm văn bản của mẫu. Hỗ trợ clone_per_line (văn bản mẫu là lời gốc của chính câu).
- **Chỉnh độ dài câu**
  Có. Đặt thẳng tổng thời lượng câu (fix_duration) hoặc chỉnh tốc độ nói (speed).
- **Giấy phép**
  Checkpoint hynt theo CC-BY-NC-SA-4.0, chỉ dùng nghiên cứu, không dùng thương mại (model gốc CC-BY-NC vì dữ liệu Emilia, code F5-TTS theo MIT). Đồ án dùng để so sánh được.

##### ▸ Chi tiết kỹ thuật

- **Model**
  hynt/F5-TTS-Vietnamese-ViVoice: model_last.pt (5,39 GB); danh sách ký tự nằm trong file config.json (có cả âm tiết pinyin như a1, ai1, an1 kế thừa vocab gốc của F5); kiến trúc F5TTS_Base. Huấn luyện 1.000 giờ (viVoice, VLSP 2021–2023) trên RTX 3090 khoảng 1,5 tháng. Vocoder charactr/vocos-mel-24khz tải trước vào /data/models/vocos-mel-24khz
- **Thư viện**
  f5-tts==1.1.22 (ghim, canon mục 18; bản đầu tiên chia fix_duration theo đoạn): load_model, load_vocoder(is_local=True), preprocess_ref_audio_text, infer_process, chunk_text
- **Ghi chú cài đặt**
  Venv f5tts. vocab_file là config.json (danh sách ký tự), vocoder vocos-mel-24khz nạp cục bộ, nfe_step 32, cfg_strength 2.0, lowercase true; OOM thì hạ nfe_step 16.
- **VRAM**
  Chưa kiểm chứng. Ước tính 3–4 GB (DiT cỡ Base + vocoder Vocos, fp16 trên GPU compute capability >= 7)
- **Điều khiển thời lượng**
  Có hai núm. SPEED: tham số speed; khi không đặt fix_duration, F5 ước lượng thời lượng theo tỉ lệ byte của văn bản mẫu. TOTAL_DURATION: fix_duration là tổng thời lượng mẫu + câu sinh; adapter tự cộng thời lượng mẫu. Đây là native thật cho mức 2 (khoá f5tts_vi_m2), không cần fine-tune. Câu nhiều đoạn: bản 1.1.22 chia fix_duration theo byte từng đoạn và đã cộng bù cross_fade × (n - 1), nên tổng khớp đích; sai số còn lại do làm tròn khung 256 mẫu, khoảng 11 ms mỗi đoạn. Câu dưới 10 byte mà không đặt fix_duration thì F5 ép speed 0.3; adapter tự đặt fix_duration = mẫu + ước lượng âm tiết / speed ở mọi chế độ để tránh nhánh này
- **Cần ref_text**
  BẮT BUỘC. Nếu rỗng, F5 tự chạy whisper-large-v3-turbo; adapter chặn việc này bằng lỗi REF_TEXT_REQUIRED (thành TTS_FAILED). ref_text lấy từ words WhisperX của đúng các span trong refs/SPK_n.wav, nên ref_text là tiếng Anh/Trung còn câu cần sinh là tiếng Việt. ref_text đi qua cùng hàm chuẩn hoá với văn bản sinh (NFC, chữ thường; normalize_vi chỉ cho tiếng Việt) vì model card ghi văn bản huấn luyện đã đổi chữ thường. Ảnh hưởng của clone khác ngôn ngữ: (1) model được fine-tune trên cặp Việt-Việt, mẫu ngoại ngữ nằm ngoài phân phối, nên giọng dễ lơ lớ, thanh điệu tiếng Việt bị phẳng hoặc lệch; (2) chữ Hán được đổi sang pinyin; token pinyin có trong vocab nhưng hầu như không được huấn luyện lại trên dữ liệu Việt, nên mẫu tiếng Trung vẫn nằm ngoài phân phối; chỉ ký tự thật sự ngoài vocab mới map về chỉ số 0; văn bản mẫu lệch với audio gây lặp chữ, nuốt chữ hoặc rò nội dung mẫu ở đầu câu; adapter ghi meta.ref_oov_ratio để theo dõi; (3) ước lượng thời lượng theo byte bị sai vì chữ Việt có dấu và chữ Hán tốn 2–3 byte mỗi ký tự, nên dùng TOTAL_DURATION; (4) lỗi ASR trong văn bản mẫu làm hỏng trực tiếp câu sinh. Âm sắc vẫn giữ được phần lớn vì lấy từ audio. Cách giảm: chọn span có asr_confidence cao, dài 4–10 s, cắt từ stem vocals; cho phép dùng giọng thư viện tiếng Việt có kèm transcript; benchmark tách riêng mẫu cùng ngôn ngữ và mẫu khác ngôn ngữ (CER, SECS, UTMOS)
- **Giấy phép**
  Code F5-TTS: MIT. Model gốc: CC-BY-NC vì dữ liệu Emilia. Checkpoint hynt: CC-BY-NC-SA-4.0, chỉ dùng nghiên cứu
- **Vai trò (bản gốc)**
  TTS thứ hai để so sánh (khoá MOS f5tts_vi_m2). Là adapter mẫu. Có total_duration native cho mức 2
- **Kiểm chứng**
  Đã đọc trong wheel f5_tts-1.1.22 trên PyPI (07/10/2026; trùng nhánh main): infer/utils_infer.py dòng 106-118 (load_vocoder, is_local đọc config.yaml và pytorch_model.bin), 238-276 (load_model, có print), 298-378 (preprocess_ref_audio_text: cắt mẫu khoảng 12 s, tự chạy ASR khi ref_text rỗng, thêm ". " cuối ref_text), 404-405 (max_chars theo byte của ref_text), 477-487 (chia fix_duration theo đoạn, đã cộng bù cross_fade), 491-492 (speed 0.3 khi dưới 10 byte); model/utils.py dòng 19 (seed_everything), 104 (ký tự ngoài vocab về 0), 148-185 (convert_char_to_pinyin). Giá trị mặc định: nfe_step=32, cfg_strength=2.0, sway_sampling_coef=-1.0, speed=1.0, fix_duration=None, sample rate 24000. Model card và danh sách ký tự của hynt theo kết quả kiểm chứng của nhóm: văn bản huấn luyện đổi chữ thường, giữ dấu câu; config.json có âm tiết pinyin. Chưa kiểm chứng: checkpoint có chuẩn hoá số bằng vinorm không

vixtts [Should] GĐ1

#### viXTTS, XTTS tiếng Việt để so sánh A/B với một mốc phổ biến

viXTTS (repo capleaf/viXTTS) là bản XTTS-v2.0.3 của Coqui được fine-tune cho tiếng Việt trên dữ liệu viVoice, có mở rộng tokenizer cho tiếng Việt.

- **Trong hệ thống**
  Nhận câu tiếng Việt và file mẫu giọng; model tự rút đặc trưng giọng từ mẫu. Trả ra file WAV 24 kHz giọng Việt giống mẫu.
- **Khi nào dùng**
  TTS so sánh thứ ba, chỉ dùng trong so sánh A/B với hệ thống mặc định (khoá vixtts_m1), không vào bộ MOS chính.
- **Điểm mạnh**
  XTTS là mốc phổ biến trong các bài báo, nên so A/B được với mốc này mà không phải thêm hệ thống vào bộ MOS chính; clone giọng không cần văn bản của mẫu.
- **Cần lưu ý**
  README ghi câu dưới 10 từ cho kết quả thất thường và có tiếng thừa ở cuối. Không đặt thẳng được độ dài câu, chỉ chỉnh được tốc độ nói. VRAM chưa đo.
- **Cần gì để chạy**
  Cần GPU. README của vixtts-demo ghi tối thiểu 4 GB, nhóm chưa đo (bảng plan ước lượng 3–4 GB). Không cần văn bản mẫu.
- **Clone giọng**
  Có, chỉ cần file mẫu
- **Chỉnh độ dài câu**
  Chỉ chỉnh tốc độ nói (speed) rồi sinh lại, không đặt thẳng được độ dài.
- **Giấy phép**
  Coqui Public Model License, chỉ cho dùng phi thương mại. Đồ án dùng để so sánh trong nghiên cứu được, không dùng thương mại.

##### ▸ Chi tiết kỹ thuật

- **Model**
  capleaf/viXTTS: fine-tune từ XTTS-v2.0.3, tokenizer mở rộng tiếng Việt, dữ liệu viVoice. Cần model.pth, config.json, vocab.json và speakers_xtts.pth (lấy từ coqui/XTTS-v2), tất cả tải trước vào /data/models/viXTTS
- **Thư viện**
  Fork thinhlpg/TTS tag 0.1.1 (canon mục 18): submodule third_party/vixtts-TTS ghim đúng commit của tag này, vì .gitmodules của vixtts-demo chỉ theo nhánh add-vietnamese-xtts. Python 3.10 theo run.sh. Dùng vinorm==2.0.7 để chuẩn hoá văn bản
- **Ghi chú cài đặt**
  Venv xtts, Python 3.10. Submodule third_party/vixtts-TTS ghim commit của tag 0.1.1; checkpoint_dir /data/models/viXTTS (cần thêm speakers_xtts.pth); language vi, temperature 0.3, top_k 30, top_p 0.85.
- **VRAM**
  README vixtts-demo: GPU tối thiểu 4 GB. Chưa đo
- **Điều khiển thời lượng**
  SPEED: inference(..., speed=1.0) có trong fork tag 0.1.1 (length_scale = 1 / speed). Không có native. Nếu dùng calculate_keep_len của demo (cắt cứng theo số mẫu mỗi từ cho câu dưới 10 từ) thì phải chia ngưỡng cho speed
- **Cần ref_text**
  Không cần
- **Giấy phép**
  Coqui Public Model License (phi thương mại)
- **Vai trò (bản gốc)**
  TTS so sánh thứ ba, chỉ so A/B (khoá vixtts_m1, canon mục 18); XTTS là mốc phổ biến trong các bài báo
- **Kiểm chứng**
  Đã đọc vixtts_demo.py và .gitmodules. Xtts.init_from_config, load_checkpoint(config, checkpoint_dir, use_deepspeed), inference(text, language="vi", gpt_cond_latent, speaker_embedding, temperature=0.3, length_penalty=1.0, repetition_penalty=10.0, top_k=30, top_p=0.85, enable_text_splitting=True); lưu file 24000 Hz. Đã đọc TTS/tts/models/xtts.py tại tag 0.1.1 (dòng 503-522): có tham số speed và mã ngôn ngữ "vi". README nêu hạn chế: câu dưới 10 từ cho kết quả thất thường và có tiếng thừa ở cuối (demo cắt bằng calculate_keep_len, dòng 131-143)

indextts25_base [Should] GĐ1

#### IndexTTS 2.5 gốc, mốc đo trước khi nhóm fine-tune tiếng Việt

IndexTTS-2.5 bản gốc của IndexTeam, chưa được huấn luyện tiếng Việt. Bảng ngôn ngữ đã có mã 'vi' nhưng phần embedding của mã này chưa được học.

- **Trong hệ thống**
  Nhận câu tiếng Việt đã được adapter chuẩn hoá và đổi chữ thường, kèm file mẫu giọng. Trả ra file WAV, chỉ dùng làm mốc so sánh.
- **Khi nào dùng**
  Chỉ để kiểm tra API, khung adapter của 2.5 và đo tác dụng của duration_factor trước khi fine-tune. Không dùng cho job thật.
- **Điểm mạnh**
  Dùng chung code và venv với bản fine-tune, nên kiểm tra sẵn được đường chạy cho indextts25_vi; có duration_factor 0,5–2,0 để chỉnh tốc độ.
- **Cần lưu ý**
  Chưa học tiếng Việt nên không dùng cho job thật, và code công khai đã tắt phần đặt trước độ dài theo số token mà bài báo mô tả. GPU không hỗ trợ bf16 (như T4) phải chạy fp32, tốn gấp đôi VRAM.
- **Cần gì để chạy**
  Cần GPU, khoảng 6 GB theo tài liệu nghiên cứu, chưa đo. GPU dưới 10 GB thì code tự bật chế độ low_vram. Không cần văn bản mẫu.
- **Clone giọng**
  Có, chỉ cần file mẫu
- **Chỉnh độ dài câu**
  Chỉnh tốc độ đều bằng duration_factor 0,5–2,0 rồi sinh lại. Ép dừng do nhóm tự viết, chưa kiểm chứng.
- **Giấy phép**
  bilibili Model Use License. Theo plan, dùng thương mại phải xin phép nhóm IndexTTS; ở đây model chỉ dùng để đo trong nghiên cứu.

##### ▸ Chi tiết kỹ thuật

- **Model**
  IndexTeam/IndexTTS-2.5, tải trước vào /data/models/IndexTTS-2.5
- **Thư viện**
  index-tts (cùng submodule d9e41aa, cùng venv indextts): indextts.infer_v2_5.IndexTTS2. infer(spk_audio_prompt, text, output_path, lang, ..., duration_factor=1.0, text_normalization=True); lang là tham số bắt buộc
- **Ghi chú cài đặt**
  Venv indextts. infer cần lang='vi'; adapter tự gọi normalize_vi, đổi chữ thường rồi truyền text_normalization=False; use_bf16 false; duration_factor = 1 / speed.
- **VRAM**
  Khoảng 6 GB theo tài liệu nghiên cứu bước 1, chưa đo. Code tự bật low_vram khi GPU dưới 10 GB (tách câu theo 40 ký tự). Chỉ có cờ use_bf16; GPU không hỗ trợ bf16 (như T4) phải chạy fp32
- **Điều khiển thời lượng**
  SPEED qua duration_factor 0.5–2.0: co giãn đều ở S2M sau khi GPT đã sinh xong (infer_v2_5.py:829). Adapter truyền duration_factor = 1 / speed (canon mục 18). Điều khiển thời lượng theo token như bài báo KHÔNG có trong code công khai (model_v2.py:768 gán bằng 0 tại commit d9e41aa). TOKENS ép dừng do nhóm tự viết, chưa kiểm chứng
- **Cần ref_text**
  Không cần
- **Giấy phép**
  bilibili Model Use License
- **Vai trò (bản gốc)**
  Kiểm tra API và khung adapter của 2.5 trước khi fine-tune; đo tác dụng của duration_factor. Bảng LANGUAGES đã có 'vi' (chỉ số 19) nhưng hàng lang_embedding chưa được huấn luyện cho tiếng Việt, nên chạy trên tts_v1 chỉ là mốc trước fine-tune, không dùng cho job thật. Văn bản tiếng Việt: adapter tự gọi normalize_vi và đổi chữ thường rồi truyền text_normalization=False, giống indextts25_vi
- **Kiểm chứng**
  Đã đọc tại d9e41aa: infer_v2_5.py dòng 506-509 (chữ ký infer), 125-131 (low_vram), 696 (lang_prefix = f'<|{lang.lower()}|> '), 700-711 (chỉ chuẩn hoá zh/zhen/en/ja/es; chỉ đổi chữ thường cho ja/zh/zhen/en), 829 (target_lengths nhân duration_factor). README: duration_factor 0.5–2.0. pyproject: Python >=3.10,<3.12, torch 2.8.*, transformers==4.52.1 (ghim cứng, là lý do cần venv riêng)

indextts25_vi [Must] GĐ2; GĐ3

#### IndexTTS 2.5 tiếng Việt do nhóm fine-tune, đóng góp chính của đồ án

Checkpoint do chính nhóm fine-tune từ IndexTTS-2.5 cho tiếng Việt. Nhóm chỉ huấn luyện lại phần GPT (phần sinh chuỗi token âm thanh) và hàng embedding có sẵn của mã 'vi', không thêm token mới; S2M và BigVGAN giữ nguyên.

- **Trong hệ thống**
  Nhận câu tiếng Việt đã chuẩn hoá bằng đúng hàm dùng lúc chuẩn bị dữ liệu, kèm mẫu giọng và độ dài đích. Trả ra file WAV giọng Việt giống mẫu, cố nói vừa khe thời gian.
- **Khi nào dùng**
  Bản fine-tune của nhóm, thay indextts2_vi làm mặc định ở GĐ3 nếu qua cổng kiểm tra sau bản fine-tune thử. Trượt cổng thì chuyển sang fine-tune IndexTTS2 (nhánh B).
- **Điểm mạnh**
  Là adapter duy nhất sẽ có đủ 3 mức điều khiển thời lượng; mức 3 học độ dài ngay trong lần fine-tune và là phần đóng góp riêng của đồ án.
- **Cần lưu ý**
  Chưa kiểm chứng chất lượng sau fine-tune, phần ép dừng tự viết và số token mà tokenizer gốc (tiktoken) cắt ra cho mỗi âm tiết Việt (đo ở GĐ1). Nếu chuỗi quá dài thì mới mở rộng tokenizer.
- **Cần gì để chạy**
  Cần GPU, VRAM như indextts25_base (khoảng 6 GB theo tài liệu, chưa đo); GPU không hỗ trợ bf16 phải chạy fp32. Không cần văn bản mẫu.
- **Clone giọng**
  Có, như IndexTTS 2.5. Hỗ trợ clone_per_line.
- **Chỉnh độ dài câu**
  Dự kiến 3 mức: chỉnh tốc độ rồi sinh lại; ép model dừng ở độ dài đích (nhóm tự viết, chưa kiểm chứng); cho model học độ dài đích (embedding thời lượng) trong đợt fine-tune ở GĐ2.
- **Giấy phép**
  Bản phái sinh theo bilibili Model Use License: khi phát hành phải kèm giấy phép gốc và câu tuyên bố miễn trừ. Dữ liệu huấn luyện viVoice và PhoAudiobook chỉ cho dùng phi thương mại.

##### ▸ Chi tiết kỹ thuật

- **Model**
  Checkpoint GPT do nhóm fine-tune từ IndexTTS-2.5; S2M và BigVGAN giữ nguyên. Dùng tiền tố '<|vi|> ' và hàng lang_embedding chỉ số 19 đã có sẵn (bảng LANGUAGES đã có 'vi'); chỉ huấn luyện hàng này, không thêm token <VI> hay hàng embedding mới. Tokenizer giữ tiktoken byte-level gốc ('multilingual_zh_ja_yue_char_del'). Việc mở rộng tokenizer đổi thành phép đo ở GĐ1 (phần chuẩn bị dữ liệu): số token trung bình mỗi âm tiết Việt với tiktoken gốc; chỉ mở rộng (file .tiktoken và text_embedding) khi chuỗi quá dài, ngưỡng chốt khi có số đo
- **Thư viện**
  index-tts (submodule d9e41aa) kèm bản vá nhỏ của nhóm: nạp checkpoint GPT mới; ép dừng cho mức 2; embedding thời lượng cho mức 3 (huấn luyện trong GĐ2). Không cần sửa lang_to_token. Không dùng extend_bpe.py của trainer v2 vì đó là công cụ cho SentencePiece. infer_v2_5 không chuẩn hoá và không đổi chữ thường khi lang='vi', nên adapter tự gọi dubcore.text.vi_normalize rồi lowercase (đúng hàm đã dùng khi chuẩn bị dữ liệu huấn luyện) và truyền text_normalization=False
- **Ghi chú cài đặt**
  Venv indextts. model_dir /data/models/indextts25_vi/ckpt_main; lang 'vi', text_normalization=False sau vi_normalize và lowercase. Checkpoint thử là preset indextts25_vi_s<step> do scripts/register_ckpt.py ghi.
- **VRAM**
  Như indextts25_base (chưa đo)
- **Điều khiển thời lượng**
  SPEED qua duration_factor (mức 1, khoá indextts25_vi_m1 chỉ so A/B); TOKENS ép dừng (mức 2, indextts25_vi_m2); TOKENS kèm embedding thời lượng (mức 3, indextts25_vi_m3, sau đợt fine-tune trong GĐ2)
- **Cần ref_text**
  Không cần
- **Giấy phép**
  Bản phái sinh theo bilibili Model Use License: khi phát hành phải kèm giấy phép gốc và câu tuyên bố miễn trừ. Dữ liệu viVoice và PhoAudiobook chỉ cho phi thương mại
- **Vai trò (bản gốc)**
  Đóng góp chính của đồ án. Mỗi checkpoint là một preset indextts25_vi_s<step> (cùng adapter, khác model_dir) do scripts/register_ckpt.py ghi vào configs/presets.ckpt.yaml, rồi tự chạy bench smoke và gate. Preset indextts25_vi luôn trỏ checkpoint chính. GĐ3 đổi stages.tts sang preset này. Nếu trượt cổng kiểm tra sau bản fine-tune thử thì thay bằng IndexTTS2 fine-tune (nhánh B), vẫn dùng chung adapter indextts
- **Kiểm chứng**
  Đã đọc tại d9e41aa: indextts/utils/tokenizer.py (LANGUAGES có 'vi' ở chỉ số 19; LANGUAGE_DICT đánh số theo thứ tự khoá; lang_to_token đổi chữ thường; get_encoding dùng tiktoken, encoding 'multilingual_zh_ja_yue_char_del'), infer_v2_5.py:696 và 700-711, gpt/model_v2.py:390 (lang_embedding = nn.Embedding(len(LANGUAGE_DICT) + 1, ...)). Chưa kiểm chứng: số token mỗi âm tiết Việt (đo ở GĐ1), chất lượng sau fine-tune, ép dừng tự viết

mms_tts_vie [Could] GĐ1

#### MMS-TTS tiếng Việt, một giọng cố định, mốc thấp chạy được trên CPU

Model TTS tiếng Việt facebook/mms-tts-vie do Facebook phát hành, kiến trúc VITS. Model chỉ có một giọng cố định, không bắt chước được giọng khác.

- **Trong hệ thống**
  Nhận câu tiếng Việt và tốc độ nói. Trả ra file WAV bằng giọng cố định của model, không dùng mẫu giọng của nhân vật.
- **Khi nào dùng**
  Mốc thấp không clone trong bộ MOS chính (khoá mms_tts_vie_m1), và là TTS của profile cpu_debug để thử luồng đầu-cuối trên máy không GPU.
- **Điểm mạnh**
  Nhẹ và chạy được trên CPU, nên làm sớm để thử cả pipeline khi chưa có GPU.
- **Cần lưu ý**
  Không clone giọng, mọi nhân vật cùng một giọng. Cần cố định seed vì bộ dự đoán thời lượng của model có yếu tố ngẫu nhiên. Model card không ghi sample rate.
- **Cần gì để chạy**
  Không bắt buộc GPU, chạy được trên CPU; VRAM ước tính dưới 1 GB, chưa đo. Không cần văn bản mẫu vì không dùng mẫu giọng.
- **Clone giọng**
  Không, một giọng cố định. Không hỗ trợ clone_per_line.
- **Chỉnh độ dài câu**
  Chỉ chỉnh tốc độ nói (speaking_rate) rồi sinh lại (mức 1).
- **Giấy phép**
  CC-BY-NC-4.0: phải ghi nguồn và không dùng thương mại. Đồ án dùng làm mốc so sánh trong nghiên cứu được.

##### ▸ Chi tiết kỹ thuật

- **Model**
  facebook/mms-tts-vie (VITS), tải trước vào /data/models/mms-tts-vie
- **Thư viện**
  transformers: VitsModel + AutoTokenizer. Truyền speaking_rate vào forward; nếu bản transformers trong venv chưa có tham số này thì đặt model.speaking_rate trước khi gọi
- **Ghi chú cài đặt**
  Venv llm. model /data/models/mms-tts-vie, device cuda (cpu ở profile cpu_debug). Truyền speaking_rate vào forward; bản transformers cũ thì đặt model.speaking_rate trước khi gọi.
- **VRAM**
  Ước tính dưới 1 GB, chưa đo. Chạy được trên CPU
- **Điều khiển thời lượng**
  SPEED qua speaking_rate (có trong VitsConfig; là tham số forward của VitsModel trên transformers main, bản cũ chỉ đọc thuộc tính model.speaking_rate). Mức 1 là regenerate (khoá mms_tts_vie_m1)
- **Cần ref_text**
  Không áp dụng
- **Giấy phép**
  CC-BY-NC-4.0
- **Vai trò (bản gốc)**
  Mốc thấp, không clone (khoá MOS mms_tts_vie_m1, canon mục 18), dùng cho CER/UTMOS/MOS. Là TTS của profile cpu_debug nên nên có sớm để thử luồng đầu-cuối trên máy không GPU
- **Kiểm chứng**
  Model card: giấy phép, cách dùng VitsModel, cần seed cố định vì bộ dự đoán thời lượng có ngẫu nhiên. speaking_rate (forward có fallback self.speaking_rate) và sampling_rate=16000 mặc định đọc từ modeling_vits.py và configuration_vits.py nhánh main. Model card không ghi sample rate

Trộn giọng Việt với nhạc nền và xuất video · mix

Khâu cuối đặt từng câu giọng Việt vào đúng thời điểm của câu gốc, trộn với nhạc nền đã tách ở khâu tách giọng (separate), rồi ghép vào hình của video gốc thành file MP4. Khi có lời, nhạc nền được hạ nhỏ để nghe rõ tiếng, và cả bản trộn được chỉnh về cùng một độ to -16 LUFS (LUFS là đơn vị đo độ to). Khâu này chỉ có một adapter là ffmpeg_mix, chạy trên CPU và không dùng model AI.

ffmpeg_mix [Must] GĐ1

#### ffmpeg, trộn giọng Việt với nhạc nền và ghép vào video

Không phải model AI. Đây là code của nhóm gọi công cụ dòng lệnh ffmpeg để xử lý âm thanh và video.

- **Trong hệ thống**
  Nhận file giọng Việt của từng câu, nhạc nền đã tách và video gốc. Trả ra video lồng tiếng dubbed.mp4 và âm thanh vi_audio.wav trong thư mục output/r{run_no}/.
- **Khi nào dùng**
  Chạy mặc định và là adapter duy nhất của khâu mix, chạy trên worker CPU.
- **Điểm mạnh**
  Hạ nhỏ nhạc nền khi có lời (mặc định 12 dB), chỉnh độ to chung về -16 LUFS và mặc định giữ nguyên luồng hình; chỉ mã hoá lại video khi bật đốt phụ đề vào hình.
- **Cần lưu ý**
  Mỗi câu chỉ được tăng tốc trong ngân sách chung 1,3 lần, tính cả phần đã tăng ở khâu tts. Câu vẫn dài hơn thời gian câu gốc thì đã được khâu tts đánh dấu too_long để dịch lại ngắn hơn; câu ngắn hơn thì được đệm lặng.
- **Cần gì để chạy**
  Không cần GPU (VRAM 0, chạy trên CPU). Không cần văn bản mẫu giọng.
- **Giấy phép**
  ffmpeg theo LGPL hoặc GPL tuỳ bản build. Đây là giấy phép mã nguồn mở, đồ án dùng cho nghiên cứu và demo được.

##### ▸ Chi tiết kỹ thuật

- **Model**
  Không có model
- **Thư viện**
  ffmpeg CLI: adelay (đặt câu vào đúng mốc), atempo, amix (inputs, duration, normalize), sidechaincompress (threshold, ratio, attack, release) để ducking, loudnorm (I=-16, TP=-1). Dùng rubberband nếu ffmpeg build có --enable-librubberband
- **Ghi chú cài đặt**
  Filter adelay, atempo, amix, sidechaincompress (ducking), loudnorm I=-16 TP=-1; video copy, âm thanh aac 192k; venv core. Ghi atempo đã áp vào seg.tts.mix_atempo; rubberband chỉ dùng khi ffmpeg build có --enable-librubberband.
- **VRAM**
  0 (CPU)
- **Giấy phép**
  ffmpeg: LGPL hoặc GPL tuỳ bản build
- **Vai trò (bản gốc)**
  Trộn giọng Việt với bgm, chuẩn hoá -16 LUFS (canon mục 18; metric đọc mục tiêu từ mix.params.loudnorm_i), ghép vào video, xuất ra output/r{run_no}/ và ghi tts_adapter của lần chạy cho output và job_metrics (canon mục 19)
- **Kiểm chứng**
  Đã đọc doc/filters.texi của FFmpeg nhánh master. atempo nhận khoảng [0.5, 100.0]; trên 2 thì bỏ mẫu (muốn chất lượng thì xâu chuỗi nhiều atempo). rubberband cần build với --enable-librubberband. ffmpeg trên máy thử có cả hai filter

### Code khung

##### ▸ Giao diện chung (dubcore/core/interfaces.py)

```
# dubcore/types.py: hợp đồng chung cho mọi adapter (chốt ở đầu GĐ1; cả nhóm duyệt).
# Chỉ dùng thư viện chuẩn: API, orchestrator và runner import được mà không cần torch.
from __future__ import annotations

import gc
import sys
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, ClassVar, Protocol, Sequence, runtime_checkable

INTERFACE_VERSION = "1.0"
ProgressFn = Callable[[float, str], None]  # (tỉ lệ 0..1, thông điệp ngắn)

class Stage(str, Enum):
    EXTRACT = "extract"      # ffmpeg: audio/source_16k.wav, source_44k.wav, thumbnail.jpg (canon mục 2)
    SEPARATE = "separate"
    ASR = "asr"
    ALIGN = "align"          # bước con của khâu asr, chạy cùng tiến trình
    DIARIZE = "diarize"
    TRANSLATE = "translate"
    TTS = "tts"
    MIX = "mix"

class DurationControl(str, Enum):
    NONE = "none"                      # không có núm điều khiển
    SPEED = "speed"                    # hệ số tốc độ nói, > 1 là nhanh hơn; speed = 1 / duration_factor
    TOTAL_DURATION = "total_duration"  # đặt thẳng thời lượng câu sinh (giây)
    TOKENS = "tokens"                  # ép số token âm; adapter tự đổi giây sang token

class AdapterError(RuntimeError):
    """Lỗi có mã riêng của adapter. dubcore.run đổi sang mã lỗi khâu canon bằng stage_error()."""

    def __init__(self, code: str, message: str = "", **details: Any) -> None:
        super().__init__(f"{code}: {message}" if message else code)
        self.code = code
        self.details = details

# Tác vụ lẻ (canon mục 10, 13): python -m dubcore.run synthesize|retranslate|shorten --segments seg_00012,...
# address_suggest chạy cho cả job (không cần --segments), sau POST /speakers/confirm.
TASK_STAGE: dict[str, Stage] = {"synthesize": Stage.TTS, "retranslate": Stage.TRANSLATE,
                                "address_suggest": Stage.TRANSLATE, "shorten": Stage.TRANSLATE}

def as_stage(name: Stage | str) -> Stage:
    """Tên khâu hoặc tên tác vụ lẻ -> Stage."""
    if isinstance(name, Stage):
        return name
    if name in TASK_STAGE:
        return TASK_STAGE[name]
    try:
        return Stage(name)
    except ValueError:
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"không có khâu {name}") from None

# ---- Mã lỗi (canon mục 6, 18, 19) ----
# Mã lỗi khâu và mã thoát của python -m dubcore.run. WORKER_LOST (mất heartbeat) và STAGE_TIMEOUT
# (quá timeout_s của khâu) do orchestrator và runner tự đặt, tiến trình con không trả về.
STAGE_EXIT_CODES: dict[str, int] = {
    "GPU_OUT_OF_MEMORY": 10,
    "MODEL_LOAD_FAILED": 11,
    "NO_SPEECH_DETECTED": 12,
    "LANGUAGE_NOT_SUPPORTED": 13,
    "FFMPEG_FAILED": 14,
    "TTS_FAILED": 15,
}
EXIT_UNEXPECTED = 1
# ĐỀ XUẤT bổ sung canon mục 6 (chờ nhóm duyệt ở đầu GĐ1): lỗi không lường trước ở khâu khác tts.
UNEXPECTED_STAGE_CODE = "STAGE_FAILED"

# Mã riêng của adapter -> mã lỗi khâu. Mã gốc luôn giữ trong error.details.adapter_code.
ADAPTER_TO_STAGE: dict[str, str] = {
    "GPU_OUT_OF_MEMORY": "GPU_OUT_OF_MEMORY",
    "MODEL_LOAD_FAILED": "MODEL_LOAD_FAILED",
    "ADAPTER_NOT_FOUND": "MODEL_LOAD_FAILED",
    "INVALID_ADAPTER_PARAMS": "MODEL_LOAD_FAILED",
    "MODEL_NOT_LOADED": "MODEL_LOAD_FAILED",
    "NO_SPEECH_DETECTED": "NO_SPEECH_DETECTED",
    "LANGUAGE_NOT_SUPPORTED": "LANGUAGE_NOT_SUPPORTED",
    "FFMPEG_FAILED": "FFMPEG_FAILED",
    "REF_TEXT_REQUIRED": "TTS_FAILED",
    "DURATION_STRATEGY_UNSUPPORTED": "TTS_FAILED",
    "DURATION_CONTROL_UNSUPPORTED": "TTS_FAILED",
    "INVALID_TARGET_DURATION": "TTS_FAILED",
    "INVALID_DURATION_FACTOR": "TTS_FAILED",
    "EMPTY_AUDIO": "TTS_FAILED",
    "TTS_FAILED": "TTS_FAILED",
}
# Ở khâu tts, LANGUAGE_NOT_SUPPORTED nghĩa là adapter không đọc được văn bản cần sinh, không phải
# ngôn ngữ nguồn sai, nên đổi sang TTS_FAILED để web không gợi ý chọn lại ngôn ngữ nguồn.
_TTS_REMAP = {"LANGUAGE_NOT_SUPPORTED": "TTS_FAILED", "NO_SPEECH_DETECTED": "TTS_FAILED"}

def is_oom(exc: BaseException) -> bool:
    """Nhận OOM mà không import torch: torch.cuda.OutOfMemoryError hoặc thông điệp CUDA kiểu cũ."""
    return type(exc).__name__ == "OutOfMemoryError" or "CUDA out of memory" in str(exc)

def stage_error(stage: Stage | str, exc: BaseException) -> tuple[dict[str, Any], int]:
    """Ngoại lệ -> (error theo định dạng canon mục 6, mã thoát). Chỉ dubcore.run gọi hàm này."""
    st = as_stage(stage)
    details: dict[str, Any] = {}
    if is_oom(exc):
        adapter_code = "GPU_OUT_OF_MEMORY"
    elif isinstance(exc, AdapterError):
        adapter_code, details = exc.code, dict(exc.details)
    else:
        adapter_code = type(exc).__name__  # lỗi không lường trước, ví dụ KeyError
    code = ADAPTER_TO_STAGE.get(adapter_code)
    if st is Stage.TTS:
        code = _TTS_REMAP.get(code, code) if code else "TTS_FAILED"
    elif code is None:
        code = UNEXPECTED_STAGE_CODE
    details["adapter_code"] = adapter_code
    error = {"code": code, "message": str(exc)[:500], "details": details}
    return error, STAGE_EXIT_CODES.get(code, EXIT_UNEXPECTED)

@dataclass(frozen=True)
class Capabilities:
    languages: frozenset[str]          # ISO 639-1: audio vào (asr) hoặc văn bản vào (tts)
    sample_rate: int | None = None     # Hz audio ra; None nếu khâu không ra audio
    vram_gb: float = 0.0               # đỉnh VRAM ở profile gpu12; 0 = chạy CPU
    vram_measured: bool = False        # True khi đã đo: NVML toàn GPU trừ mức nền (canon mục 18)
    needs_gpu: bool = False
    license: str = "unknown"
    notes: str = ""

@dataclass(frozen=True)
class TTSCapabilities(Capabilities):
    clone: bool = False                # nhân bản giọng từ mẫu
    clone_per_line: bool = False       # voice_mode clone_per_line: mỗi câu dùng đoạn gốc của chính câu làm mẫu
    needs_ref_text: bool = False       # cần văn bản đúng của mẫu (F5-TTS)
    duration_controls: frozenset[DurationControl] = frozenset({DurationControl.NONE})
    speed_range: tuple[float, float] | None = None   # khoảng speed adapter chấp nhận
    duration_embedding: bool = False   # mức 3: chỉ checkpoint fine-tune có embedding thời lượng
    max_ref_seconds: float | None = None
    seed_deterministic: bool = True

@dataclass(frozen=True)
class TranslateCapabilities(Capabilities):
    target_languages: frozenset[str] = frozenset({"vi"})
    uses_context: bool = False         # dịch theo lô, có câu trước và sau
    respects_max_chars: bool = False   # làm theo vi_max_chars
    uses_address: bool = False         # đưa được ngữ cảnh xưng hô vào prompt (qwen: True, nllb200: False)

@dataclass
class Word:
    text: str
    start: float
    end: float
    score: float | None = None

@dataclass
class Segment:
    id: int                            # trường "id" số trong job.json
    start: float
    end: float
    text: str                          # câu gốc en/zh
    words: list[Word] = field(default_factory=list)
    speaker: str | None = None         # "SPK_0"
    vi: str | None = None
    asr_confidence: float | None = None

    @property
    def duration(self) -> float:
        return self.end - self.start

@dataclass
class ExtractResult:
    audio_16k: Path                    # audio/source_16k.wav, mono, cho ASR
    audio_44k: Path                    # audio/source_44k.wav, cho Demucs
    duration: float
    has_video: bool
    thumbnail: Path | None = None      # audio/thumbnail.jpg khi có video

@dataclass
class AsrResult:
    segments: list[Segment]
    language: str
    language_prob: float

@dataclass
class SpeakerTurn:
    start: float
    end: float
    label: str                         # nhãn thô; khâu diarize đổi về SPK_n

@dataclass
class SeparationResult:
    vocals: Path
    background: Path

@dataclass
class TranslateItem:
    id: int
    text: str
    max_chars: int                     # vi_max_chars do backend tính
    speaker: str | None = None
    addressee: str | None = None       # segments[].addressee: speaker_id hoặc "all"
    address_term: str | None = None    # từ gọi của cặp (speaker -> addressee) trong address_matrix
    self_term: str | None = None       # từ tự xưng của speaker (một giá trị mỗi nhân vật)

@dataclass
class AddressSuggestion:
    addressee: dict[int, str]          # id câu -> speaker_id hoặc "all"
    relation: dict[str, dict[str, str]]  # speaker_id -> {age_group, gender, role}
    terms: dict[tuple[str, str], str]  # (from, to) -> từ gọi gợi ý
    self_terms: dict[str, str]         # speaker_id -> từ tự xưng, mặc định "tôi"

@dataclass
class VoiceRef:
    wav_path: Path
    text: str = ""                     # văn bản đúng của mẫu, ngôn ngữ của mẫu (từ words của ASR)
    lang: str = "vi"
    duration: float = 0.0

@dataclass
class TTSRequest:
    text: str
    out_path: Path
    lang: str = "vi"
    ref: VoiceRef | None = None
    control: DurationControl = DurationControl.NONE
    speed: float = 1.0
    target_duration: float | None = None
    use_duration_embedding: bool = False
    seed: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)

@dataclass
class TTSResult:
    wav_path: Path
    duration: float
    sample_rate: int
    control: DurationControl
    speed: float = 1.0
    target_duration: float | None = None
    seed: int | None = None
    attempts: int = 1
    strategy: str = "none"
    # Khoá meta do DurationController ghi: native_target, implied_speed, stretch, total_speedup,
    # fit_error, too_long, duration_factor. Khâu tts chép vào seg["tts"] trong job.json.
    meta: dict[str, Any] = field(default_factory=dict)

@dataclass
class MixClip:
    wav_path: Path
    start: float
    target_duration: float
    pre_speedup: float = 1.0           # = tts.meta.total_speedup: phần tăng tốc đã dùng ở khâu tts

@dataclass
class MixInput:
    background: Path
    clips: list[MixClip]
    out_audio: Path
    video: Path | None = None
    out_video: Path | None = None
    ducking_db: float = -12.0
    max_total_speedup: float = 1.3     # ngân sách chung tts + mix (canon mục 18)
    loudnorm_i: float = -16.0          # LUFS (canon mục 18)
    subtitles: Path | None = None

@runtime_checkable
class Adapter(Protocol):
    name: ClassVar[str]
    stage: ClassVar[Stage]
    capabilities: Capabilities

    def load(self) -> None: ...
    def unload(self) -> None: ...

@runtime_checkable
class Extractor(Adapter, Protocol):
    def extract(self, media: Path, out_dir: Path, progress: ProgressFn) -> ExtractResult: ...

@runtime_checkable
class Separator(Adapter, Protocol):
    def separate(self, audio: Path, out_dir: Path, progress: ProgressFn) -> SeparationResult: ...

@runtime_checkable
class ASR(Adapter, Protocol):
    def transcribe(self, audio: Path, language: str | None, progress: ProgressFn) -> AsrResult: ...

@runtime_checkable
class Aligner(Adapter, Protocol):
    def align(self, audio: Path, segments: list[Segment], language: str,
              progress: ProgressFn) -> list[Segment]: ...

@runtime_checkable
class Diarizer(Adapter, Protocol):
    def diarize(self, audio: Path, min_speakers: int | None, max_speakers: int | None,
                progress: ProgressFn) -> list[SpeakerTurn]: ...

@runtime_checkable
class Translator(Adapter, Protocol):
    capabilities: TranslateCapabilities

    def translate(self, items: Sequence[TranslateItem], src_lang: str,
                  glossary: Sequence[tuple[str, str]], progress: ProgressFn) -> list[str]: ...
    # uses_address=False (nllb200) thì bỏ qua addressee/address_term/self_term.

@runtime_checkable
class AddressSuggester(Translator, Protocol):
    """Protocol riêng cho tác vụ address_suggest và shorten; chỉ qwen25_hf, qwen25_gguf cài.
    Tách khỏi Translator để nllb200 không phải cài hàm giả."""

    def suggest_address(self, items: Sequence[TranslateItem], speakers: Sequence[str], src_lang: str,
                        progress: ProgressFn) -> AddressSuggestion: ...
    def shorten(self, items: Sequence[TranslateItem], current_vi: Sequence[str],
                progress: ProgressFn) -> list[str]: ...   # giữ từ gọi/tự xưng, nằm trong max_chars

@runtime_checkable
class TTSAdapter(Adapter, Protocol):
    capabilities: TTSCapabilities

    def synthesize(self, req: TTSRequest) -> TTSResult: ...

@runtime_checkable
class Mixer(Adapter, Protocol):
    def mix(self, inp: MixInput, progress: ProgressFn) -> Path: ...

def free_cuda() -> None:
    """Dọn VRAM nếu torch đã được nạp; không tự import torch."""
    gc.collect()
    torch = sys.modules.get("torch")
    if torch is not None and torch.cuda.is_available():
        torch.cuda.empty_cache()

class AdapterBase:
    """Lớp cha tiện dụng. name và stage do @register gán. Dùng được với with."""

    name: ClassVar[str] = ""
    stage: ClassVar[Stage]

    def load(self) -> None:
        raise NotImplementedError

    def unload(self) -> None:
        free_cuda()

    def wrap_load(self, fn: Callable[[], None]) -> None:
        """Chạy phần nạp thật. Lỗi bất kỳ (RuntimeError size mismatch, ImportError...) thành
        MODEL_LOAD_FAILED; OOM giữ nguyên để dubcore.run đổi thành mã thoát 10."""
        try:
            fn()
        except Exception as e:
            self.unload()
            if is_oom(e) or isinstance(e, AdapterError):
                raise
            raise AdapterError("MODEL_LOAD_FAILED", f"{self.name}: {type(e).__name__}: {e}") from e

    def __enter__(self) -> AdapterBase:
        self.load()
        return self

    def __exit__(self, *exc: object) -> None:
        self.unload()

# Đã chạy thử trong bộ nhớ (Python 3.11): stage_error("tts", OutOfMemoryError) -> GPU_OUT_OF_MEMORY, mã 10;
# stage_error("synthesize", AdapterError("REF_TEXT_REQUIRED")) -> TTS_FAILED, mã 15, details.adapter_code giữ mã gốc;
# LANGUAGE_NOT_SUPPORTED ở asr -> mã 13, ở tts -> TTS_FAILED; KeyError ở separate -> STAGE_FAILED (đề xuất), mã 1;
# wrap_load đổi RuntimeError "size mismatch" thành MODEL_LOAD_FAILED và để OOM lọt ra nguyên lớp.
```

##### ▸ Registry (dubcore/core/registry.py)

```
# dubcore/registry.py: đăng ký adapter, nạp cấu hình, gộp profile/preset/tuỳ chọn job/
# oom_fallback, dựng lệnh tiến trình con theo venv của adapter và mô tả adapter cho
# GET /system/capabilities (canon mục 19).
from __future__ import annotations

import copy
import importlib
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence, TypeVar

from dubcore.types import TASK_STAGE, Adapter, AdapterError, Stage, as_stage

C = TypeVar("C", bound=type)

@dataclass(frozen=True)
class AdapterSpec:
    stage: Stage
    name: str
    cls: type
    venv: str                          # khoá trong mục envs của YAML
    requires_env: tuple[str, ...] = ()

_REGISTRY: dict[tuple[Stage, str], AdapterSpec] = {}

# Import lười "khâu.tên" -> module. Module adapter KHÔNG import torch ở mức module,
# nên API (venv core) đọc được capabilities mà không cần thư viện model.
MANIFEST: dict[str, str] = {
    "extract.ffmpeg_extract": "dubcore.adapters.extract.ffmpeg_extract",
    "separate.demucs": "dubcore.adapters.separate.demucs",
    "asr.faster_whisper": "dubcore.adapters.asr.faster_whisper",
    "align.whisperx_align": "dubcore.adapters.asr.whisperx_align",
    "diarize.pyannote": "dubcore.adapters.diarize.pyannote",
    "diarize.single_speaker": "dubcore.adapters.diarize.single_speaker",
    "translate.qwen25_hf": "dubcore.adapters.translate.qwen25_hf",
    "translate.qwen25_gguf": "dubcore.adapters.translate.qwen25_gguf",
    "translate.nllb200": "dubcore.adapters.translate.nllb200",
    "tts.indextts2_vi": "dubcore.adapters.tts.indextts",
    "tts.indextts25_base": "dubcore.adapters.tts.indextts",
    "tts.indextts25_vi": "dubcore.adapters.tts.indextts",
    "tts.f5tts_vi": "dubcore.adapters.tts.f5tts_vi",
    "tts.vixtts": "dubcore.adapters.tts.vixtts",
    "tts.mms_tts_vie": "dubcore.adapters.tts.mms_tts_vie",
    "mix.ffmpeg_mix": "dubcore.adapters.mix.ffmpeg_mix",
}

# Khâu mà job tự chọn adapter qua options (canon mục 19). Giá trị là tên preset; preset mặc định
# của một adapter trùng tên adapter. Các khâu khác chọn bằng cấu hình máy chủ, không lộ ra web.
JOB_OPTION_ADAPTER: dict[Stage, tuple[str, str]] = {
    Stage.TTS: ("tts", "adapter"),
    Stage.TRANSLATE: ("translation", "adapter"),
}
_SEG_ID = re.compile(r"seg_\d{5}")

def register(stage: Stage | str, name: str, *, venv: str,
             requires_env: tuple[str, ...] = ()) -> Callable[[C], C]:
    st = as_stage(stage)

    def deco(cls: C) -> C:
        old = _REGISTRY.get((st, name))
        if old is not None and old.cls.__qualname__ != cls.__qualname__:
            raise ValueError(f"trùng tên adapter {st.value}.{name}")
        cls.name = name   # type: ignore[attr-defined]
        cls.stage = st    # type: ignore[attr-defined]
        _REGISTRY[(st, name)] = AdapterSpec(st, name, cls, venv, requires_env)
        return cls

    return deco

def get_spec(stage: Stage | str, name: str, module: str | None = None) -> AdapterSpec:
    st = as_stage(stage)
    key = (st, name)
    if key not in _REGISTRY:
        mod = module or MANIFEST.get(f"{st.value}.{name}")
        if mod is None:
            raise AdapterError("ADAPTER_NOT_FOUND", f"{st.value}.{name}")
        try:
            importlib.import_module(mod)  # decorator chạy khi import
        except ImportError as e:
            raise AdapterError("ADAPTER_NOT_FOUND", f"{mod}: {e}") from e
        if key not in _REGISTRY:
            raise AdapterError("ADAPTER_NOT_FOUND", f"{mod} không đăng ký {st.value}.{name}")
    return _REGISTRY[key]

def create(stage: Stage | str, name: str, params: Mapping[str, Any] | None = None,
           module: str | None = None) -> Adapter:
    """Tạo adapter, CHƯA nạp model. load() gọi trong tiến trình con của đúng venv."""
    spec = get_spec(stage, name, module)
    missing = [k for k in spec.requires_env if not os.environ.get(k)]
    if missing:
        raise AdapterError("MODEL_LOAD_FAILED", "thiếu biến môi trường", missing=missing)
    try:
        return spec.cls(**dict(params or {}))
    except TypeError as e:  # sai tên tham số trong YAML
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"{spec.stage.value}.{name}: {e}") from e

def create_from_config(stage: Stage | str, stage_cfg: Mapping[str, Any]) -> Adapter:
    return create(stage, stage_cfg["adapter"], stage_cfg.get("params"), stage_cfg.get("module"))

def list_specs(stage: Stage | str | None = None) -> list[AdapterSpec]:
    """Mọi adapter khai báo trong MANIFEST (cho selfcheck và trang benchmark)."""
    for mod in sorted(set(MANIFEST.values())):
        try:
            importlib.import_module(mod)
        except ImportError:
            continue  # selfcheck của venv sẽ báo lỗi cụ thể
    st = as_stage(stage) if stage is not None else None
    return [s for s in _REGISTRY.values() if st is None or s.stage is st]

def deep_merge(base: Mapping[str, Any], over: Mapping[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(dict(base))
    for k, v in over.items():
        if isinstance(v, Mapping) and isinstance(out.get(k), Mapping):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out

def override_stage(st: Mapping[str, Any], over: Mapping[str, Any]) -> dict[str, Any]:
    """Đổi sang adapter khác thì bỏ params cũ, tránh truyền nhầm tham số giữa hai model."""
    if "adapter" in over and over["adapter"] != st.get("adapter"):
        st = {k: v for k, v in st.items() if k not in ("params", "oom_fallback")}
    return deep_merge(st, over)

def load_config(path: str | Path) -> dict[str, Any]:
    """Đọc pipeline.yaml rồi gộp các file trong includes (cùng thư mục; file chưa có thì bỏ qua)."""
    import yaml  # pyyaml là phụ thuộc của lõi

    path = Path(path)
    cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    for inc in cfg.pop("includes", None) or []:
        p = path.parent / inc
        if p.exists():
            cfg = deep_merge(cfg, yaml.safe_load(p.read_text(encoding="utf-8")) or {})
    return cfg

def resolve_stage(cfg: Mapping[str, Any], stage: Stage | str, profile: str, oom_level: int = 0,
                  preset: str | None = None,
                  job_options: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Cấu hình cuối = gốc -> profile -> preset (tham số CLI, hoặc options.tts.adapter /
    options.translation.adapter của job) -> chế độ tắt (diarize.enabled=false) -> oom_fallback."""
    st_enum = as_stage(stage)
    key = st_enum.value
    if key not in cfg.get("stages", {}):
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"cấu hình thiếu stages.{key}")
    if profile not in cfg.get("profiles", {}):
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"không có profile {profile}")
    base = cfg["stages"][key]
    st = copy.deepcopy(dict(base))
    prof = (cfg["profiles"][profile] or {}).get("stages", {}).get(key)
    if prof:
        st = override_stage(st, prof)
    if preset is None and job_options and st_enum in JOB_OPTION_ADAPTER:
        group, field_name = JOB_OPTION_ADAPTER[st_enum]
        preset = (job_options.get(group) or {}).get(field_name)
    presets = cfg.get("presets", {}).get(key, {})
    if preset is not None and not (preset == base.get("adapter") and preset not in presets):
        if preset not in presets:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"preset {preset} không có cho {key}")
        st = override_stage(st, presets[preset])
    if st_enum is Stage.DIARIZE and job_options is not None \
            and not (job_options.get("diarize") or {}).get("enabled", True):
        st = override_stage(st, st.get("disabled") or {"adapter": "single_speaker", "params": {}})
    if oom_level > 0 and "oom_fallback" in st:
        st = override_stage(st, st["oom_fallback"])
    for k in ("oom_fallback", "disabled"):
        st.pop(k, None)
    return st

def stage_command(cfg: Mapping[str, Any], name: Stage | str, job_dir: Path, profile: str,
                  oom_level: int = 0, preset: str | None = None, adapter: str | None = None,
                  segments: Sequence[str] | None = None,
                  job_options: Mapping[str, Any] | None = None) -> list[str]:
    """Lệnh tiến trình con, ví dụ envs/f5tts/bin/python -m dubcore.run tts --job-dir ...
    name là tên khâu (tts) hoặc tác vụ lẻ (synthesize, retranslate, address_suggest, shorten; canon mục 10). job_options đọc
    từ job.json; dubcore.run gọi resolve_stage với cùng job_options nên hai phía chọn cùng adapter."""
    stage = as_stage(name)
    label = name.value if isinstance(name, Stage) else name
    is_task = label in TASK_STAGE
    if is_task and not segments and label != "address_suggest":   # address_suggest chạy cả job
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"{label} cần danh sách segments")
    if segments and not is_task:
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"--segments chỉ dùng cho {sorted(TASK_STAGE)}")
    bad = [s for s in segments or [] if not _SEG_ID.fullmatch(s)]
    if bad:
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"id câu sai dạng: {bad}")
    st = resolve_stage(cfg, stage, profile, oom_level, preset, job_options)
    spec = get_spec(stage, adapter or st["adapter"], st.get("module"))
    for sub_stage, sub in st.items():  # bước con (asr.align) phải cùng venv để chạy chung tiến trình
        if isinstance(sub, Mapping) and "adapter" in sub:
            if get_spec(sub_stage, sub["adapter"], sub.get("module")).venv != spec.venv:
                raise AdapterError("INVALID_ADAPTER_PARAMS", f"{sub_stage} khác venv với {stage.value}")
    env = cfg.get("envs", {}).get(spec.venv)
    if not env:
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"mục envs thiếu venv {spec.venv}")
    cmd = [env["python"], "-m", "dubcore.run", label, "--job-dir", str(job_dir), "--profile", profile]
    if oom_level:
        cmd += ["--oom-level", str(oom_level)]
    if preset:
        cmd += ["--preset", preset]
    if adapter:
        cmd += ["--adapter", adapter]
    if segments:
        cmd += ["--segments", ",".join(segments)]
    return cmd

def venv_available(cfg: Mapping[str, Any], spec: AdapterSpec) -> bool:
    """available=false trên web khi venv của adapter chưa dựng (canon mục 19)."""
    env = cfg.get("envs", {}).get(spec.venv)
    return bool(env) and Path(env["python"]).exists()

def describe_stage(cfg: Mapping[str, Any], stage: Stage | str,
                   profile: str = "gpu12") -> list[dict[str, Any]]:
    """Mục "adapters" của GET /system/capabilities (canon mục 19): khối gốc và mọi preset của khâu.
    Chỉ dựng adapter để đọc capabilities, không load, nên chạy được trong venv core."""
    st_enum = as_stage(stage)
    names = [cfg["stages"][st_enum.value]["adapter"], *cfg.get("presets", {}).get(st_enum.value, {})]
    out: list[dict[str, Any]] = []
    for name in dict.fromkeys(names):  # bỏ trùng, giữ thứ tự
        try:
            st = resolve_stage(cfg, st_enum, profile, preset=name)
            spec = get_spec(st_enum, st["adapter"], st.get("module"))
            caps = create_from_config(st_enum, st).capabilities
        except AdapterError as e:
            out.append({"name": name, "available": False, "reason": e.code})
            continue
        item: dict[str, Any] = {"name": name, "adapter": spec.name, "languages": sorted(caps.languages),
                                "license": caps.license, "available": venv_available(cfg, spec)}
        if st_enum is Stage.TTS:
            from dubcore.duration import duration_factor_range, policy_from_options, supported_duration_modes
            budget = policy_from_options(st, {}).max_total_speedup
            item.update(clone=caps.clone, needs_ref_text=caps.needs_ref_text,
                        duration_modes=supported_duration_modes(caps),
                        duration_factor_range=list(duration_factor_range(caps, budget)))
        out.append(item)
    return out

# Đã chạy thử trong bộ nhớ (Python 3.11) với adapter giả và configs/pipeline.yaml bên dưới:
#   stage_command(cfg, "tts", Path("/data/jobs/job_7k2m9qxa"), "gpu12", 1, "f5tts_vi")
#   -> ['envs/f5tts/bin/python', '-m', 'dubcore.run', 'tts', '--job-dir', '/data/jobs/job_7k2m9qxa',
#       '--profile', 'gpu12', '--oom-level', '1', '--preset', 'f5tts_vi']
#   stage_command(cfg, "synthesize", ..., segments=["seg_00012", "seg_00015"],
#                 job_options={"tts": {"adapter": "f5tts_vi"}})
#   -> ['envs/f5tts/bin/python', '-m', 'dubcore.run', 'synthesize', ..., '--segments', 'seg_00012,seg_00015']
#   diarize với options.diarize.enabled=false -> envs/core, adapter single_speaker, không đòi HF_TOKEN.
#   translate --oom-level 1 -> envs/gguf; retranslate -> envs/llm; profile cpu_debug: tts -> envs/llm (mms_tts_vie).
#   Preset lạ, profile lạ, synthesize thiếu segments, --segments cho khâu thường, id "12" -> INVALID_ADAPTER_PARAMS.
#   describe_stage(cfg, "tts"): f5tts_vi duration_factor_range [0.77, 1.43]; indextts25_vi duration_modes [1, 2, 3];
#   available=false vì máy thử chưa dựng venv.
```

##### ▸ Điều khiển thời lượng (dubcore/tts/duration.py)

```
# dubcore/audio.py: đo độ dài phần có tiếng, dùng CHUNG cho DurationController, mix và
# metric (canon mục 18: speech_span(path, top_db=40) sau khi cắt lặng đầu và cuối).
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import soundfile as sf

from dubcore.types import AdapterError

FRAME_S, HOP_S = 0.025, 0.010
SILENT_PEAK = 1e-4                  # khung to nhất dưới -80 dBFS: coi cả file là im lặng
_PAUSE = re.compile(r"[,;:.!?…]+")

def speech_bounds(wav: np.ndarray, sr: int, top_db: float = 40.0) -> tuple[int, int]:
    """(mẫu đầu, mẫu cuối) của phần có tiếng: khung có RMS không thấp hơn khung to nhất quá top_db dB."""
    x = np.asarray(wav, dtype=np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    frame, hop = max(1, int(sr * FRAME_S)), max(1, int(sr * HOP_S))
    if len(x) < frame:
        return 0, 0
    n = 1 + (len(x) - frame) // hop
    idx = np.arange(frame)[None, :] + hop * np.arange(n)[:, None]
    rms = np.sqrt(np.mean(x[idx] ** 2, axis=1))
    peak = float(rms.max())
    if peak < SILENT_PEAK:
        return 0, 0
    voiced = np.flatnonzero(rms >= peak * 10 ** (-top_db / 20))
    return int(voiced[0] * hop), int(voiced[-1] * hop + frame)

def speech_span(path: Path | str, top_db: float = 40.0) -> float:
    """Độ dài (giây) từ chỗ bắt đầu có tiếng tới chỗ hết tiếng."""
    wav, sr = sf.read(str(path), dtype="float32")
    start, end = speech_bounds(wav, sr, top_db)
    return (end - start) / sr

def trim_silence(path: Path | str, top_db: float = 40.0, keep_s: float = 0.05) -> float:
    """Cắt lặng đầu và cuối ngay trên file, chừa keep_s mỗi bên. Trả độ dài file mới (giây)."""
    wav, sr = sf.read(str(path), dtype="float32")
    start, end = speech_bounds(wav, sr, top_db)
    if end <= start:
        raise AdapterError("EMPTY_AUDIO", f"{path}: không có tiếng")
    keep = int(keep_s * sr)
    wav = wav[max(0, start - keep):min(len(wav), end + keep)]
    tmp = Path(path).with_suffix(".trim.wav")
    sf.write(str(tmp), wav, sr, subtype="PCM_16")
    tmp.replace(path)
    return len(wav) / sr

def estimate_speech_seconds(text: str, sec_per_syllable: float = 0.22, pause_s: float = 0.15,
                            min_s: float = 0.3) -> float:
    """Ước lượng thời lượng nói tự nhiên của câu tiếng Việt: số âm tiết × sec_per_syllable, cộng nghỉ
    ở dấu câu giữa câu. Số, ngày, ký hiệu được đọc thành chữ trước khi đếm."""
    from dubcore.text.vi_normalize import normalize_vi

    t = normalize_vi(text)
    syllables = len(re.findall(r"\w+", t))
    pauses = len(_PAUSE.findall(t.rstrip(" .!?…")))
    return max(min_s, syllables * sec_per_syllable + pauses * pause_s)

# =====================================================================================================
# dubcore/duration.py: khớp thời lượng dùng chung cho mọi adapter TTS.
# Adapter chỉ đưa "núm" (speed, total_duration, tokens); chính sách nằm ở đây.
# Bảng chọn chiến lược:
#   có duration_factor (người dùng đặt, chỉ mức 1): sinh một lần với speed = 1 / duration_factor
#   mức 1: regenerate nếu adapter có SPEED, không thì post_stretch
#   mức 2: native nếu có TOTAL_DURATION hoặc TOKENS, không thì như mức 1
#   mức 3: native kèm embedding nếu duration_embedding, không thì hạ về mức 2
#   sau mọi chiến lược (trừ none): còn dài hơn đích quá tolerance thì post_stretch
# Ngân sách chung (canon mục 18): speed × tốc độ ngầm của native × post_stretch × atempo của mix
# không vượt max_total_speedup. Vẫn dài hơn khe thì meta.too_long = True để khâu tts đặt
# flags.too_long cho khâu dịch rút gọn. Mọi độ dài đo bằng dubcore.audio.speech_span.
from __future__ import annotations

import logging
import shutil
import subprocess
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Mapping

from dubcore.audio import estimate_speech_seconds, speech_span, trim_silence
from dubcore.types import AdapterError, DurationControl as DC
from dubcore.types import TTSAdapter, TTSCapabilities, TTSRequest, TTSResult

log = logging.getLogger(__name__)

class Strategy(str, Enum):
    NONE = "none"                  # sinh tự nhiên (benchmark tốc độ nói tự nhiên)
    REGENERATE = "regenerate"      # mức 1: sinh, đo, sinh lại với hệ số tốc độ
    NATIVE = "native"              # mức 2 và 3: total_duration (F5) hoặc tokens (IndexTTS)
    POST_STRETCH = "post_stretch"  # sinh tự nhiên rồi co bằng ffmpeg, dự phòng cuối

@dataclass(frozen=True)
class DurationPolicy:
    tolerance: float = 0.05          # lệch cho phép so với đích
    max_attempts: int = 2            # mức 1: tổng số lần sinh, gồm lần đầu
    min_speed: float = 1.0           # tự động không làm chậm (canon mục 8); duration_factor thủ công bỏ sàn này
    max_speed: float = 1.3
    max_total_speedup: float = 1.3   # ngân sách chung tts + mix (canon mục 18)
    sec_per_syllable: float = 0.22   # ước lượng tốc độ nói tự nhiên; hiệu chỉnh theo preset trong GĐ1 (chiến lược none)
    top_db: float = 40.0             # ngưỡng của speech_span (canon mục 18)
    stretch_engine: str = "atempo"   # atempo | rubberband
    fallback_post_stretch: bool = True

    def __post_init__(self) -> None:
        if not (self.max_total_speedup >= 1.0 and self.max_attempts >= 1 and self.tolerance >= 0
                and 0 < self.min_speed <= self.max_speed and self.sec_per_syllable > 0):
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"tts.duration không hợp lệ: {self}")

def policy_from_options(stage_cfg: Mapping[str, Any], job_options: Mapping[str, Any]) -> DurationPolicy:
    d = dict(stage_cfg.get("duration") or {})
    budget = float(d.get("max_total_speedup", 1.3))
    user = (job_options.get("mix") or {}).get("max_atempo")
    if user is not None:
        budget = min(budget, float(user))  # options.mix.max_atempo chỉ siết ngân sách, không nới
    d["max_total_speedup"] = max(1.0, budget)
    try:
        return DurationPolicy(**d)
    except TypeError as e:  # khoá lạ trong khối duration của YAML
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"tts.duration: {e}") from e

def supported_duration_modes(caps: TTSCapabilities) -> list[int]:
    """Cho GET /system/capabilities. Mức 1 và 2 luôn chạy được nhờ post_stretch dự phòng."""
    modes = [1, 2]
    if caps.duration_embedding and DC.TOKENS in caps.duration_controls:
        modes.append(3)
    return modes

def duration_factor_range(caps: TTSCapabilities, max_total_speedup: float = 1.3) -> tuple[float, float]:
    """duration_factor_range theo adapter (canon mục 18, 19); speed = 1 / duration_factor. Adapter không
    có SPEED thì áp bằng atempo (0,5 đến 2,0). Phía nhanh luôn bị chặn bởi ngân sách tăng tốc."""
    lo, hi = 0.5, 2.0
    if DC.SPEED in caps.duration_controls and caps.speed_range is not None:
        lo, hi = caps.speed_range
    lo, hi = max(lo, 0.5), min(hi, 2.0, max_total_speedup)
    return round(1.0 / hi, 2), round(1.0 / lo, 2)

class Stretcher:
    """Co giãn giữ cao độ bằng ffmpeg. rubberband cần ffmpeg build với --enable-librubberband."""

    def __init__(self, engine: str = "atempo", ffmpeg: str = "ffmpeg") -> None:
        self.ffmpeg = ffmpeg
        self.engine = engine
        if engine == "rubberband" and not self._has_filter("rubberband"):
            log.warning("ffmpeg không có filter rubberband, chuyển sang atempo")
            self.engine = "atempo"

    def _has_filter(self, name: str) -> bool:
        out = subprocess.run([self.ffmpeg, "-hide_banner", "-filters"],
                             capture_output=True, text=True, check=False).stdout
        for line in out.splitlines():
            parts = line.split()
            if len(parts) > 1 and parts[1] == name:
                return True
        return False

    def stretch(self, src: Path, dst: Path, tempo: float) -> None:
        # atempo nhận [0.5, 100]; trên 2.0 sẽ bỏ mẫu. Ở đây 0.5 <= tempo <= max_total_speedup.
        flt = f"rubberband=tempo={tempo:.4f}" if self.engine == "rubberband" else f"atempo={tempo:.4f}"
        tmp = dst.with_name(dst.stem + ".stretch.wav")
        proc = subprocess.run([self.ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                               "-i", str(src), "-filter:a", flt, str(tmp)],
                              capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise AdapterError("FFMPEG_FAILED", proc.stderr[-400:])
        tmp.replace(dst)

class DurationController:
    def __init__(self, adapter: TTSAdapter, policy: DurationPolicy | None = None,
                 stretcher: Stretcher | None = None,
                 measure: Callable[[Path], float] | None = None,
                 trim: Callable[[Path], object] | None = None,
                 estimate: Callable[[str], float] | None = None) -> None:
        self.adapter = adapter
        self.caps = adapter.capabilities
        self.policy = p = policy or DurationPolicy()
        self.stretcher = stretcher or Stretcher(p.stretch_engine)
        self.measure = measure or (lambda path: speech_span(path, p.top_db))
        self.trim = trim or (lambda path: trim_silence(path, p.top_db))
        self.estimate = estimate or (lambda text: estimate_speech_seconds(text, p.sec_per_syllable))

    def choose(self, duration_mode: int, override: Strategy | None = None) -> Strategy:
        ctl = self.caps.duration_controls
        has_native = bool(ctl & {DC.TOTAL_DURATION, DC.TOKENS})
        if override is not None:
            if override is Strategy.REGENERATE and DC.SPEED not in ctl:
                raise AdapterError("DURATION_STRATEGY_UNSUPPORTED", f"{self.adapter.name}: không có speed")
            if override is Strategy.NATIVE and not has_native:
                raise AdapterError("DURATION_STRATEGY_UNSUPPORTED", f"{self.adapter.name}: không tự khớp")
            return override
        if duration_mode == 3:
            if self.caps.duration_embedding:
                return Strategy.NATIVE
            log.warning("%s không có mức 3, hạ về mức 2", self.adapter.name)
            duration_mode = 2
        if duration_mode == 2 and has_native:
            return Strategy.NATIVE
        if DC.SPEED in ctl:
            return Strategy.REGENERATE
        return Strategy.POST_STRETCH

    def synthesize(self, req: TTSRequest, target: float, duration_mode: int = 2,
                   override: Strategy | None = None, duration_factor: float | None = None) -> TTSResult:
        if target <= 0:
            raise AdapterError("INVALID_TARGET_DURATION", f"target={target}")
        if duration_factor is not None:  # người dùng đặt (chỉ mức 1, canon mục 5 và 18)
            strategy = Strategy.REGENERATE if DC.SPEED in self.caps.duration_controls else Strategy.POST_STRETCH
            res = self._manual(req, duration_factor)
        else:
            strategy = self.choose(duration_mode, override)
            if strategy is Strategy.REGENERATE:
                res = self._regenerate(req, target)
            elif strategy is Strategy.NATIVE:
                res = self._native(req, target, duration_mode == 3 and self.caps.duration_embedding)
            else:
                res = self._gen(req, DC.NONE)
            if strategy is Strategy.POST_STRETCH or (
                    strategy is not Strategy.NONE and self.policy.fallback_post_stretch):
                res = self._post_stretch(res, target)
        res.strategy = strategy.value
        res.target_duration = target
        res.meta["fit_error"] = round(res.duration / target - 1.0, 4)
        res.meta["total_speedup"] = round(self._pre_speedup(res) * res.meta.get("stretch", 1.0), 4)
        res.meta["too_long"] = res.duration > target * (1.0 + self.policy.tolerance)
        return res

    def _gen(self, req: TTSRequest, control: DC, **changes: Any) -> TTSResult:
        res = self.adapter.synthesize(replace(req, control=control, **changes))
        self.trim(res.wav_path)                    # cắt lặng đầu cuối, chừa 50 ms (canon mục 18)
        res.duration = self.measure(res.wav_path)  # luôn đo lại từ file, không tin số adapter báo
        return res

    @staticmethod
    def _pre_speedup(res: TTSResult) -> float:
        """Phần tăng tốc trước post_stretch: speed của núm SPEED nhân tốc độ ngầm của native."""
        speed = res.speed if res.control is DC.SPEED else 1.0
        return speed * float(res.meta.get("implied_speed", 1.0))

    def _speed_bounds(self) -> tuple[float, float]:
        lo = self.policy.min_speed
        hi = min(self.policy.max_speed, self.policy.max_total_speedup)
        if self.caps.speed_range is not None:
            lo, hi = max(lo, self.caps.speed_range[0]), min(hi, self.caps.speed_range[1])
        return lo, max(lo, hi)

    def _manual(self, req: TTSRequest, duration_factor: float) -> TTSResult:
        """speed = 1 / duration_factor, kẹp theo capabilities và ngân sách. Bỏ min_speed vì đây là
        lựa chọn có chủ ý của người dùng. Sinh một lần, không kéo về khe."""
        if not 0.5 <= duration_factor <= 2.0:
            raise AdapterError("INVALID_DURATION_FACTOR", f"duration_factor={duration_factor}")
        has_speed = DC.SPEED in self.caps.duration_controls
        lo, hi = 0.5, 2.0
        if has_speed and self.caps.speed_range is not None:
            lo, hi = self.caps.speed_range
        speed = min(max(1.0 / duration_factor, lo), hi, self.policy.max_total_speedup)
        if has_speed:
            res = self._gen(req, DC.SPEED, speed=speed)
        else:
            res = self._gen(req, DC.NONE)
            if abs(speed - 1.0) > 1e-3:
                self._stretch(res, speed)
        res.meta["duration_factor"] = duration_factor
        return res

    def _regenerate(self, req: TTSRequest, target: float) -> TTSResult:
        lo, hi = self._speed_bounds()
        tmp_dir = req.out_path.parent / "tmp"  # tts/tmp/ theo canon mục 2
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tries: list[TTSResult] = []
        speed = min(max(1.0, lo), hi)
        for attempt in range(1, self.policy.max_attempts + 1):
            out = req.out_path if attempt == 1 else tmp_dir / f"{req.out_path.stem}.try{attempt}.wav"
            res = self._gen(req, DC.SPEED, speed=speed, out_path=out)
            tries.append(res)
            ratio = res.duration / target
            if abs(ratio - 1.0) <= self.policy.tolerance:
                break
            new_speed = min(hi, max(lo, speed * ratio))  # thời lượng tỉ lệ nghịch với tốc độ
            if abs(new_speed - speed) < 1e-3:
                break  # chạm trần hoặc sàn: sinh lại vô ích
            speed = new_speed
        best = min(tries, key=lambda r: abs(r.duration - target))
        best.attempts = len(tries)
        if best.wav_path != req.out_path:
            shutil.move(str(best.wav_path), str(req.out_path))
            best.wav_path = req.out_path
        for r in tries:
            if r is not best and r.wav_path != req.out_path:
                r.wav_path.unlink(missing_ok=True)
        return best

    def _native(self, req: TTSRequest, target: float, embedding: bool) -> TTSResult:
        # Đích của núm: câu tự nhiên ngắn hơn khe thì giữ tốc độ tự nhiên (mix đệm lặng, canon mục 8);
        # dài hơn khe thì nén, nhưng tốc độ ngầm không vượt ngân sách. Phần dư còn lại: post_stretch
        # trong phần ngân sách còn lại, rồi cờ too_long.
        natural = self.estimate(req.text)
        if natural <= target:
            native_target = natural
        else:
            native_target = max(target, natural / self.policy.max_total_speedup)
        ctl = self.caps.duration_controls
        control = DC.TOTAL_DURATION if DC.TOTAL_DURATION in ctl else DC.TOKENS
        res = self._gen(req, control, target_duration=native_target, use_duration_embedding=embedding)
        res.meta["native_target"] = round(native_target, 3)
        res.meta["implied_speed"] = round(max(1.0, natural / native_target), 4)  # ước lượng, tính vào ngân sách
        return res

    def _post_stretch(self, res: TTSResult, target: float) -> TTSResult:
        ratio = res.duration / target
        if ratio <= 1.0 + self.policy.tolerance:
            return res  # vừa hoặc ngắn hơn khe: mix đệm lặng, không làm chậm
        room = self.policy.max_total_speedup / max(1.0, self._pre_speedup(res))
        tempo = min(ratio, room)
        if tempo > 1.0 + 1e-3:
            self._stretch(res, tempo)
        return res

    def _stretch(self, res: TTSResult, tempo: float) -> None:
        self.stretcher.stretch(res.wav_path, res.wav_path, tempo)
        self.trim(res.wav_path)
        res.duration = self.measure(res.wav_path)
        res.meta["stretch"] = round(tempo, 4)

# Dùng trong dubcore/stages/tts.py (run(job_dir, cfg, progress); stage_cfg = resolve_stage(..., job_options)):
#   adapter = registry.create_from_config("tts", stage_cfg); adapter.load()
#   ctrl = DurationController(adapter, policy_from_options(stage_cfg, job["options"]))
#   res = ctrl.synthesize(
#       TTSRequest(text=seg["vi"], out_path=job_dir / "tts" / f"{seg['id']}.wav",
#                  ref=voice_ref_for(job, seg), seed=stage_cfg.get("seed")),
#       # voice_ref_for: voice_mode clone -> refs/SPK_n.wav; clone_per_line (cần capabilities.clone_per_line)
#       # -> đoạn gốc của chính câu, text = seg["text"]; câu quá ngắn hoặc ồn thì lùi về refs/SPK_n.wav.
#       target=seg["end"] - seg["start"], duration_mode=job["options"]["tts"]["duration_mode"],
#       duration_factor=task_params.get("duration_factor"))   # chỉ tác vụ synthesize ở mức 1
#   seg["tts"] nhận: duration, target_duration, duration_mode, speed, adapter (tên preset), strategy,
#   total_speedup, stretch; seg["flags"]["too_long"] = res.meta["too_long"]. Tên preset TTS của lần chạy
#   ghi vào job.json để output và job_metrics mang tts_adapter (canon mục 19).
#   Mix: MixClip(pre_speedup=seg["tts"]["total_speedup"]); atempo = min(max_total_speedup / max(1, pre_speedup),
#   max(1, duration / target)); ghi seg["tts"]["mix_atempo"] để metric đọc đúng hệ số đã áp.
#
# Đã chạy thử trong bộ nhớ (Python 3.11) với adapter giả, hàm đo giả và Stretcher giả:
#   mức 1, câu 3,0 s vào khe 2,7 s: 2 lần sinh, speed 1,111, total_speedup 1,111;
#   câu 5,0 s vào khe 2,7 s: speed chạm 1,3, không post_stretch thêm, total_speedup 1,3, too_long=True;
#   câu 2,0 s vào khe 2,7 s: 1 lần sinh, speed 1,0 (không làm chậm);
#   native với ước lượng 3,5 / 5,0 / 2,0 s và khe 2,7 s: đích của núm 2,7 / 3,846 / 2,0 s, total_speedup <= 1,3;
#   duration_factor 1,25 -> speed 0,8; 0,5 -> speed 1,3 (kẹp ngân sách); 3,0 -> INVALID_DURATION_FACTOR;
#   khoá lạ trong khối duration -> INVALID_ADAPTER_PARAMS; options.mix.max_atempo 1,2 siết ngân sách về 1,2;
#   3.000 tổ hợp ngẫu nhiên (adapter, mức, độ dài, khe, sai số ước lượng): total_speedup không vượt 1,3.
#   speech_span và trim_silence chưa chạy thử (máy thử không có numpy); kiểm ở tests/unit/test_audio.py.
```

##### ▸ Adapter mẫu F5-TTS tiếng Việt

```
# dubcore/adapters/tts/f5tts_vi.py. Chạy trong venv "f5tts" (requirements/f5tts.in ghim f5-tts==1.1.22).
# API đọc ngày 07/10/2026 trong wheel f5_tts-1.1.22 trên PyPI (trùng nhánh main), file
# f5_tts/infer/utils_infer.py và f5_tts/model/utils.py:
#   load_vocoder(vocoder_name="vocos", is_local=False, local_path="", device=..., hf_cache_dir=None)
#       is_local=True đọc {local_path}/config.yaml và {local_path}/pytorch_model.bin, không tải từ HF
#   load_model(model_cls, model_cfg, ckpt_path, mel_spec_type="vocos", vocab_file="", ode_method="euler",
#              use_ema=True, device=...); hàm này print ra stdout, dubcore.run đã chuyển stdout sang stderr
#   preprocess_ref_audio_text(ref_audio_orig, ref_text, show_info=print) -> (wav tạm, ref_text)
#       cắt mẫu về tối đa khoảng 12 s, thêm 50 ms lặng; ref_text rỗng thì TỰ chạy Whisper (ta cấm)
#   infer_process(ref_audio, ref_text, gen_text, model_obj, vocoder, mel_spec_type, show_info, progress,
#                 target_rms=0.1, cross_fade_duration=0.15, nfe_step=32, cfg_strength=2.0,
#                 sway_sampling_coef=-1.0, speed=1.0, fix_duration=None, device) -> (wave, 24000, spectrogram)
#   dòng 404-405: max_chars = byte(ref_text) / ref_sec × (22 - ref_sec) × speed, rồi chunk_text
#   dòng 477-487: fix_duration là TỔNG mẫu + câu sinh; câu nhiều đoạn được chia theo byte và ĐÃ cộng bù
#       cross_fade × (n - 1), nên adapter không cộng bù thêm; sai số còn lại do làm tròn khung 256 mẫu
#   dòng 491-492: câu dưới 10 byte mà fix_duration=None thì speed bị ép 0.3 (adapter tự tránh nhánh này)
#   model/utils.py: seed_everything (dòng 19); ký tự ngoài vocab map về chỉ số 0 (dòng 104);
#       convert_char_to_pinyin trả list ký tự, chữ Hán thành âm tiết pinyin (dòng 148-185)
# Model card hynt/F5-TTS-Vietnamese-ViVoice: văn bản huấn luyện "Normalize to lowercase format", giữ dấu câu.
from __future__ import annotations

import logging
import unicodedata
from typing import Any

from dubcore.audio import estimate_speech_seconds
from dubcore.registry import register
from dubcore.types import AdapterBase, AdapterError, DurationControl as DC
from dubcore.types import Stage, TTSCapabilities, TTSRequest, TTSResult, free_cuda

log = logging.getLogger(__name__)
SHORT_TEXT_BYTES = 10          # ngưỡng của F5 (utils_infer.py dòng 491)

def _quiet(*_args: Any, **_kwargs: Any) -> None:
    """Thay cho show_info=print của F5-TTS."""

@register(Stage.TTS, "f5tts_vi", venv="f5tts")
class F5TTSVi(AdapterBase):
    """F5-TTS tiếng Việt. Mặc định checkpoint hynt/F5-TTS-Vietnamese-ViVoice (kiến trúc F5TTS_Base)."""

    def __init__(self, ckpt_file: str, vocab_file: str, vocoder_local_path: str,
                 model_cfg: str = "F5TTS_Base", vocoder_name: str = "vocos",
                 nfe_step: int = 32, cfg_strength: float = 2.0, sway_sampling_coef: float = -1.0,
                 cross_fade_duration: float = 0.15, target_rms: float = 0.1, device: str = "cuda",
                 normalize_text: bool = True, lowercase: bool = True,
                 sec_per_syllable: float = 0.22) -> None:
        self.ckpt_file = ckpt_file
        self.vocab_file = vocab_file                  # repo hynt: danh sách ký tự nằm trong file config.json
        self.vocoder_local_path = vocoder_local_path  # thư mục cục bộ của charactr/vocos-mel-24khz
        self.model_cfg = model_cfg
        self.vocoder_name = vocoder_name
        self.nfe_step = nfe_step                      # 32 mặc định; 16 nhanh hơn, chất lượng giảm
        self.cfg_strength = cfg_strength
        self.sway_sampling_coef = sway_sampling_coef
        self.cross_fade_duration = cross_fade_duration
        self.target_rms = target_rms
        self.device = device
        self.normalize_text = normalize_text
        self.lowercase = lowercase                    # model card: 'Normalize to lowercase format'
        self.sec_per_syllable = sec_per_syllable      # chỉ cho câu dưới 10 byte; nên bằng duration.sec_per_syllable
        self.capabilities = TTSCapabilities(
            languages=frozenset({"vi"}),
            sample_rate=24_000,
            vram_gb=4.0,                              # ước tính, chưa đo
            needs_gpu=True,
            license="code MIT; checkpoint hynt CC-BY-NC-SA-4.0",
            clone=True,
            clone_per_line=True,                      # ref_text = lời gốc của chính câu
            needs_ref_text=True,
            duration_controls=frozenset({DC.NONE, DC.SPEED, DC.TOTAL_DURATION}),
            speed_range=(0.7, 1.5),                   # giới hạn tự đặt, F5 không chặn
            max_ref_seconds=12.0,
            notes=("fix_duration = mẫu + câu sinh, adapter tự cộng thời lượng mẫu. ref_text và văn bản sinh "
                   "chuẩn hoá giống nhau: NFC, chữ thường; normalize_vi chỉ cho phần tiếng Việt. Câu dưới "
                   "10 byte tự đặt fix_duration theo ước lượng âm tiết để tránh speed 0.3 của F5."),
        )
        self._model: Any = None
        self._vocoder: Any = None
        self._vocab: set[str] = set()

    def load(self) -> None:
        if self._model is None:
            self.wrap_load(self._load)  # lỗi nạp -> MODEL_LOAD_FAILED; OOM để dubcore.run đổi mã 10

    def _load(self) -> None:
        from importlib.resources import files

        from f5_tts.infer.utils_infer import load_model, load_vocoder
        from hydra.utils import get_class
        from omegaconf import OmegaConf

        cfg = OmegaConf.load(str(files("f5_tts").joinpath(f"configs/{self.model_cfg}.yaml")))
        model_cls = get_class(f"f5_tts.model.{cfg.model.backbone}")
        with open(self.vocab_file, encoding="utf-8") as f:  # đọc giống get_tokenizer(..., "custom")
            self._vocab = {line[:-1] if line.endswith("\n") else line for line in f}
        self._vocoder = load_vocoder(vocoder_name=self.vocoder_name, is_local=True,
                                     local_path=self.vocoder_local_path, device=self.device)
        self._model = load_model(model_cls, cfg.model.arch, self.ckpt_file,
                                 mel_spec_type=self.vocoder_name, vocab_file=self.vocab_file,
                                 device=self.device)

    def unload(self) -> None:
        self._model = None
        self._vocoder = None
        free_cuda()

    def synthesize(self, req: TTSRequest) -> TTSResult:
        if self._model is None:
            raise AdapterError("MODEL_NOT_LOADED", "gọi load() trước")
        if req.lang not in self.capabilities.languages:
            raise AdapterError("LANGUAGE_NOT_SUPPORTED", req.lang)
        if req.control not in self.capabilities.duration_controls:
            raise AdapterError("DURATION_CONTROL_UNSUPPORTED", req.control.value)
        if req.ref is None or not req.ref.text.strip():
            # Không để F5 tự gọi Whisper: tốn VRAM, nhận sai tiếng Trung/Việt, kết quả khó tái lập.
            raise AdapterError("REF_TEXT_REQUIRED", "f5tts_vi cần văn bản đúng của mẫu giọng")

        import numpy as np
        import soundfile as sf
        from f5_tts.infer.utils_infer import chunk_text, infer_process, preprocess_ref_audio_text
        from f5_tts.model.utils import convert_char_to_pinyin, seed_everything

        if req.seed is not None:
            seed_everything(req.seed)
        gen_text = self._prep_text(req.text, req.lang)
        ref_audio, ref_text = preprocess_ref_audio_text(
            str(req.ref.wav_path), self._prep_text(req.ref.text, req.ref.lang), show_info=_quiet)
        ref_sec = float(sf.info(ref_audio).duration)  # mẫu SAU khi F5 cắt và thêm 50 ms lặng

        speed, fix_duration, short_fix = 1.0, None, False
        if req.control is DC.SPEED:
            speed = req.speed
        if req.control is DC.TOTAL_DURATION:
            if req.target_duration is None or req.target_duration <= 0:
                raise AdapterError("INVALID_TARGET_DURATION", str(req.target_duration))
            fix_duration = ref_sec + req.target_duration  # F5 cắt phần mẫu ra khỏi kết quả
        elif len(gen_text.encode("utf-8")) < SHORT_TEXT_BYTES:
            # Tránh nhánh speed 0.3 của F5 (câu như "ừ."): tự đặt tổng thời lượng theo ước lượng âm tiết.
            fix_duration = ref_sec + estimate_speech_seconds(gen_text, self.sec_per_syllable) / speed
            short_fix = True

        # Chép công thức chia đoạn của infer_process (dòng 404-405) để ghi số đoạn vào meta.
        max_chars = int(len(ref_text.encode("utf-8")) / ref_sec * (22 - ref_sec) * speed)
        n_chunks = len(chunk_text(gen_text, max_chars=max_chars))
        ref_tokens = convert_char_to_pinyin([ref_text])[0]  # chữ Hán -> pinyin như lúc F5 mã hoá
        oov = sum(1 for t in ref_tokens if t not in self._vocab) / max(1, len(ref_tokens))

        wav, sr, _ = infer_process(
            ref_audio, ref_text, gen_text, self._model, self._vocoder,
            mel_spec_type=self.vocoder_name, show_info=_quiet, progress=None,
            target_rms=self.target_rms, cross_fade_duration=self.cross_fade_duration,
            nfe_step=self.nfe_step, cfg_strength=self.cfg_strength,
            sway_sampling_coef=self.sway_sampling_coef, speed=speed,
            fix_duration=fix_duration, device=self.device)
        if wav is None or len(wav) == 0:
            raise AdapterError("EMPTY_AUDIO", req.text[:60])

        wav = np.clip(np.asarray(wav, dtype=np.float32), -1.0, 1.0)
        req.out_path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(req.out_path), wav, sr, subtype="PCM_16")
        return TTSResult(
            wav_path=req.out_path, duration=len(wav) / sr, sample_rate=int(sr), control=req.control,
            speed=speed, target_duration=req.target_duration, seed=req.seed,
            meta={"adapter": self.name, "ref_seconds": round(ref_sec, 3), "fix_duration": fix_duration,
                  "short_text_fix": short_fix, "n_chunks": n_chunks, "ref_oov_ratio": round(oov, 4),
                  "nfe_step": self.nfe_step, "ref_lang": req.ref.lang,
                  "cross_lingual": req.ref.lang != req.lang})

    def _prep_text(self, text: str, lang: str) -> str:
        """Một cách chuẩn hoá cho cả ref_text và văn bản sinh (model card: chữ thường, giữ dấu câu)."""
        text = unicodedata.normalize("NFC", text).strip()
        if self.normalize_text and lang == "vi":
            from dubcore.text.vi_normalize import normalize_vi  # số, ngày, ký hiệu -> chữ
            text = normalize_vi(text)
        return text.lower() if self.lowercase else text

# Ví dụ: mẫu refs/SPK_0.wav tiếng Anh, ref_text lấy từ words WhisperX; giả sử sau khi F5 xử lý mẫu dài 7,05 s;
# khe 2,68 s:
#   req = TTSRequest(text="Tôi chưa từng nói cô ấy lấy tiền của tôi.", out_path=job_dir/"tts"/"12.wav",
#                    ref=VoiceRef(job_dir/"refs"/"SPK_0.wav", text="I never said she stole my money", lang="en"),
#                    control=DurationControl.TOTAL_DURATION, target_duration=2.68, seed=1234)
#   -> ref_text "i never said she stole my money. ", gen_text "tôi chưa từng nói cô ấy lấy tiền của tôi.",
#      infer_process(..., fix_duration=9.73); meta.cross_lingual=True, meta.n_chunks=1.
#   Qua DurationController ở mức 2: ước lượng tự nhiên 10 âm tiết × 0,22 = 2,2 s < 2,68 s, nên đích của núm
#   là 2,2 s (không làm chậm), fix_duration = 9,25 và mix đệm khoảng 0,48 s lặng.
#   Câu "Ừ." (4 byte) với control NONE: fix_duration = 7,05 + 0,3 = 7,35 thay vì để F5 ép speed 0.3.
# Đã chạy thử trong bộ nhớ với f5_tts, hydra, omegaconf giả lập (không có GPU): đúng đường dẫn
# configs/F5TTS_Base.yaml, load_vocoder(is_local=True, local_path=...), fix_duration = mẫu + đích (9,73),
# "ừ." ra 7,35 (SPEED 1,25 ra 7,29), ref_text và văn bản sinh đều chữ thường, normalize_vi không áp cho
# ref_text tiếng Anh, RuntimeError size mismatch và ImportError lúc nạp ra MODEL_LOAD_FAILED, OOM lọt ra
# nguyên lớp, thiếu ref_text báo REF_TEXT_REQUIRED, control TOKENS báo DURATION_CONTROL_UNSUPPORTED,
# target_duration rỗng báo INVALID_TARGET_DURATION.
```

##### ▸ File cấu hình pipeline (configs/pipeline.yaml)

```
# configs/pipeline.yaml: đổi model = đổi "adapter" + "params" (hoặc --preset), không sửa code khâu.
# Mọi model là đường dẫn cục bộ dưới /data/models (canon mục 18). scripts/fetch_models.py tải trước và
# ghi repo HF, revision, sha256 vào configs/models.lock.yaml. Lúc chạy đặt HF_HUB_OFFLINE=1.
version: 1
interface_version: "1.0"
models_dir: /data/models
includes: [presets.ckpt.yaml]          # preset checkpoint indextts25_vi_s<step> do scripts/register_ckpt.py sinh (GĐ2)

envs:                                  # venv dựng bằng scripts/make_env.sh (uv), không commit
  core:     {python: envs/core/bin/python}      # API, orchestrator, runner, extract, mix, single_speaker
  demucs:   {python: envs/demucs/bin/python}
  speech:   {python: envs/speech/bin/python}    # faster-whisper + whisperx + pyannote.audio 4
  llm:      {python: envs/llm/bin/python}       # transformers + bitsandbytes; nllb200; mms_tts_vie
  gguf:     {python: envs/gguf/bin/python}      # llama-cpp-python build CUDA
  f5tts:    {python: envs/f5tts/bin/python}     # f5-tts==1.1.22 (canon mục 18)
  indextts: {python: envs/indextts/bin/python}  # uv sync từ third_party/index-tts (2.0 và 2.5)
  xtts:     {python: envs/xtts/bin/python}      # fork thinhlpg/TTS tag 0.1.1, Python 3.10

# timeout_s là đề xuất, chỉnh sau khi đo thời gian thật trong GĐ1. Quá hạn thì runner kill và ghi STAGE_TIMEOUT.
stages:
  extract:
    adapter: ffmpeg_extract
    params: {asr_sr: 16000, sep_sr: 44100, thumbnail_at: 0.1}
    timeout_s: 300
  separate:
    adapter: demucs
    params: {model: htdemucs_ft, repo: /data/models/demucs, two_stems: vocals, segment: 7, shifts: 1,
             device: cuda}
    oom_fallback: {params: {model: htdemucs, segment: 5}}
    timeout_s: 1800
  asr:
    adapter: faster_whisper
    params: {model: /data/models/faster-whisper-large-v3, compute_type: int8_float16, batch_size: 8,
             beam_size: 5, vad_filter: true, device: cuda}
    oom_fallback: {params: {batch_size: 4}}
    timeout_s: 1800
    align:                             # bước con: cùng venv speech, nạp sau khi giải phóng whisper
      adapter: whisperx_align
      params: {model_name: null, model_dir: /data/models/whisperx_align, model_cache_only: true,
               return_char_alignments: false, device: cuda}   # model_name null = model mặc định của WhisperX
  diarize:
    adapter: pyannote
    params: {model: /data/models/speaker-diarization-community-1, device: cuda, exclusive: true,
             ref_min_s: 4.0, ref_max_s: 10.0, ref_min_confidence: 0.7}
    disabled:                          # options.diarize.enabled=false (canon mục 3): venv core, không cần model
      adapter: single_speaker
      params: {ref_min_s: 4.0, ref_max_s: 10.0}
    oom_fallback: {params: {device: cpu}}
    timeout_s: 1200
  translate:
    adapter: qwen25_hf
    params: {model: /data/models/Qwen2.5-7B-Instruct, quant: nf4, batch_lines: 20, context_lines: 3,
             temperature: 0.3, max_new_tokens: 1024}
    oom_fallback:                      # hạ 1 bậc = đổi sang GGUF (canon mục 10)
      adapter: qwen25_gguf
      params: {model_path: /data/models/qwen2.5-7b-instruct-gguf/qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf,
               n_gpu_layers: -1, n_ctx: 8192, batch_lines: 20, context_lines: 3, temperature: 0.3}
               # trỏ vào phần 00001 để nạp file tách đôi: chưa kiểm chứng, chạy thử trong GĐ1
    timeout_s: 1800
  tts:
    adapter: indextts2_vi              # baseline chính GĐ1; GĐ3 đổi sang preset indextts25_vi
    params: {model_dir: /data/models/index-tts-2-vietnamese,
             cfg_path: /data/models/index-tts-2-vietnamese/config.yaml,
             use_fp16: true, use_qwen_emo: false, forced_stop: true, patch_duration_factor: false}
    seed: 1234
    duration: {tolerance: 0.05, max_attempts: 2, min_speed: 1.0, max_speed: 1.3, max_total_speedup: 1.3,
               sec_per_syllable: 0.22, top_db: 40, stretch_engine: atempo, fallback_post_stretch: true}
    oom_fallback: {params: {max_text_tokens_per_segment: 60}}
    timeout_s: 3600
  mix:
    adapter: ffmpeg_mix
    params: {ducking: sidechaincompress, loudnorm_i: -16, loudnorm_tp: -1.0, audio_codec: aac,
             audio_bitrate: 192k, video_codec: copy, stretch_engine: atempo}   # -16 LUFS (canon mục 18)
    timeout_s: 600

presets:                               # --preset <tên>, hoặc options.tts.adapter / options.translation.adapter
  tts:                                 # (canon mục 19). Tên trùng adapter gốc thì dùng khối stages.<khâu>
    f5tts_vi:
      adapter: f5tts_vi
      params: {ckpt_file: /data/models/F5-TTS-Vietnamese-ViVoice/model_last.pt,
               vocab_file: /data/models/F5-TTS-Vietnamese-ViVoice/config.json,   # file này là danh sách ký tự
               vocoder_local_path: /data/models/vocos-mel-24khz,
               model_cfg: F5TTS_Base, vocoder_name: vocos, nfe_step: 32, cfg_strength: 2.0,
               lowercase: true, sec_per_syllable: 0.22}
      oom_fallback: {params: {nfe_step: 16}}
    vixtts:
      adapter: vixtts
      params: {checkpoint_dir: /data/models/viXTTS, language: vi, temperature: 0.3, top_k: 30, top_p: 0.85,
               repetition_penalty: 10.0, length_penalty: 1.0, enable_text_splitting: true}
    indextts25_base:                   # 'vi' có trong bảng ngôn ngữ nhưng chưa huấn luyện: mốc trước fine-tune
      adapter: indextts25_base
      params: {model_dir: /data/models/IndexTTS-2.5, cfg_path: /data/models/IndexTTS-2.5/config.yaml,
               use_bf16: false, forced_stop: true, text_normalization: false, vi_normalize: true,
               lowercase: true}
    indextts25_vi:                     # luôn trỏ checkpoint chính; checkpoint thử nằm ở presets.ckpt.yaml
      adapter: indextts25_vi
      params: {model_dir: /data/models/indextts25_vi/ckpt_main,
               cfg_path: /data/models/indextts25_vi/config.yaml,
               use_bf16: false, forced_stop: true, duration_embedding: false,
               text_normalization: false, vi_normalize: true, lowercase: true}  # giống hệt lúc chuẩn bị dữ liệu
    mms_tts_vie:
      adapter: mms_tts_vie
      params: {model: /data/models/mms-tts-vie, device: cuda}
  translate:
    nllb200:
      adapter: nllb200
      params: {model: /data/models/nllb-200-distilled-600M, src_codes: {en: eng_Latn, zh: zho_Hans},
               tgt_code: vie_Latn, num_beams: 4, max_length: 256}

profiles:                              # --profile; khối stages trên đã là gpu12
  gpu12: {}
  gpu24:
    stages:
      asr: {params: {batch_size: 16, compute_type: float16}}
  cpu_debug:                           # chỉ để thử luồng trên máy không GPU
    stages:
      separate: {params: {model: htdemucs, device: cpu}}
      asr: {params: {model: /data/models/faster-whisper-small, compute_type: int8, batch_size: 1, device: cpu},
            align: {params: {device: cpu}}}
      diarize: {adapter: single_speaker, params: {ref_min_s: 4.0, ref_max_s: 10.0}}
      translate: {adapter: nllb200, params: {model: /data/models/nllb-200-distilled-600M,
                  src_codes: {en: eng_Latn, zh: zho_Hans}, tgt_code: vie_Latn}}
      tts: {adapter: mms_tts_vie, params: {model: /data/models/mms-tts-vie, device: cpu}}

bench:                                 # một CLI (canon mục 18): python -m dubcore.bench run|score|report
  runs_dir: /data/eval/runs            #   --suite <tên> --presets <a,b,c>; kết quả ở /data/eval/runs/{run_id}/
  suites:
    tts:
      testset: /data/eval/bench/tts_v1 # manifest.jsonl kèm sha256: câu vi, target_duration, mẫu giọng en/zh/vi có ref_text
      presets: [indextts2_vi, f5tts_vi, vixtts, indextts25_base, mms_tts_vie]
      duration_modes: [1, 2, 3]        # khoá hệ thống <preset>_m<mức> (canon mục 18); mức không hỗ trợ ghi skipped
      strategies: [none, regenerate, native, post_stretch]   # ép từng chiến lược để so riêng; none = tốc độ tự nhiên
      seeds: [1234]
      asr_judge: /data/models/PhoWhisper-large               # vinai/PhoWhisper-large, chấm CER/WER
      metrics: [cer, wer, secs_wavlm, secs_ecapa, utmos, dur_error, overflow_rate, total_speedup, rtf,
                load_s, vram_peak_gb]
    # Các bộ khác (separate, asr, diarize, translate, e2e, gate, smoke) khai báo cùng dạng.

# Cách dùng:
#   python -m dubcore.run tts --job-dir /data/jobs/job_7k2m9qxa --profile gpu12      (adapter theo options.tts.adapter)
#   python -m dubcore.run tts --job-dir /data/jobs/job_7k2m9qxa --profile gpu12 --preset f5tts_vi
#   python -m dubcore.run synthesize --job-dir /data/jobs/job_7k2m9qxa --profile gpu12 --segments seg_00012,seg_00015
#   python -m dubcore.bench run --suite tts --presets indextts2_vi,f5tts_vi
#   Runner gặp mã thoát 10 (OOM) thì chạy lại khâu một lần với --oom-level 1 (áp oom_fallback).
# Đã kiểm tra trong bộ nhớ (Python 3.11, yaml.safe_load, adapter giả): YAML hợp lệ; resolve_stage cho tts +
# preset f5tts_vi + oom 1 ra {adapter: f5tts_vi, params: {..., nfe_step: 16}, seed, duration, timeout_s},
# không lẫn params của IndexTTS; diarize với options.diarize.enabled=false ra single_speaker ở venv core;
# translate --oom-level 1 ra venv gguf; profile cpu_debug cho asr.align nhận device cpu. Tham số preset
# f5tts_vi đã đối chiếu với chữ ký F5TTSVi.__init__.
```

### Cô lập môi trường

- Gom venv theo xung đột phụ thuộc, không tạo một venv cho mỗi model. Có 8 venv: core (API, orchestrator, runner, extract, mix, single_speaker), demucs, speech (faster-whisper + whisperx + pyannote.audio 4; whisperx 3.8 đã phụ thuộc pyannote-audio>=4.0 và torch~=2.8), llm (transformers + bitsandbytes, nllb200, mms_tts_vie), gguf (llama-cpp-python build CUDA), f5tts (f5-tts==1.1.22), indextts (2.0 và 2.5 chung một repo; ghim transformers==4.52.1, Python <3.12) và xtts (fork thinhlpg/TTS tag 0.1.1, Python 3.10). Adapter khai báo venv trong @register. Mục envs của YAML trỏ tới python của từng venv. Canon mục 17 đã đưa nhiều venv vào phạm vi, thay cho dòng 'nhiều venv ngoài phạm vi' ở mục 10.
- Dựng venv bằng uv qua scripts/make_env.sh <venv>. Ví dụ f5tts: uv venv -p 3.11 envs/f5tts; uv pip compile requirements/f5tts.in -o requirements/f5tts.lock (f5tts.in ghim f5-tts==1.1.22); uv pip install -p envs/f5tts/bin/python -r requirements/f5tts.lock; uv pip install -p envs/f5tts/bin/python -e . (cài lõi dubcore). IndexTTS dùng lock của chính repo: UV_PROJECT_ENVIRONMENT=$PWD/envs/indextts uv sync --project third_party/index-tts --frozen, rồi cài -e dubcore. viXTTS: uv venv -p 3.10 envs/xtts, rồi uv pip install -e third_party/vixtts-TTS vinorm==2.0.7 (submodule ghim commit của tag 0.1.1).
- Lõi dubcore chỉ phụ thuộc pyyaml, numpy, soundfile, jsonschema; riêng venv core cài thêm nvidia-ml-py để runner đo VRAM. Lõi được cài dạng -e vào mọi venv, nên python -m dubcore.run chạy được ở bất kỳ venv nào. Module adapter không import torch ở mức module, nên venv core vẫn liệt kê được adapter và capabilities (registry.describe_stage cho GET /system/capabilities; adapter có venv chưa dựng thì available=false, canon mục 19).
- Runner (Celery worker, chạy ở venv core) đọc options từ job.json, gọi registry.stage_command(cfg, khâu hoặc tác vụ, job_dir, profile, oom_level, segments=..., job_options=...) rồi chạy subprocess.Popen(cmd, stdout=PIPE, stderr=<logs/{stage}.log>, start_new_session=True, env=...). Tác vụ lẻ chạy dạng synthesize|retranslate --segments seg_00012,seg_00015 (canon mục 10); worker gom các tác vụ chờ cùng job và cùng model vào một lần chạy. Tiến trình con gọi resolve_stage với cùng job_options nên hai phía luôn chọn cùng adapter (kể cả options.tts.adapter và diarize.enabled=false). Bước con trong cùng khâu (asr + align) phải cùng venv để chạy chung một tiến trình; theo canon, align nạp sau khi đã giải phóng whisper; stage_command kiểm tra điều này.
- Kênh tiến độ tách khỏi print của thư viện (canon mục 18). Việc đầu tiên của dubcore.run: sys.stdout.flush(); prog_fd = os.dup(1); os.dup2(2, 1). Từ đó mọi print của F5, IndexTTS, viXTTS (kể cả từ code C) đi vào stderr, tức logs/{stage}.log. Chỉ dubcore.run ghi vào prog_fd, mỗi dòng một JSON: {"progress": 0.42, "msg": "..."}, {"metrics": {"load_s": ..., "vram_reserved_gb": ...}}, và khi lỗi {"error": {"code", "message", "details": {"adapter_code"}}}. Runner đọc pipe stdout để đẩy sự kiện SSE stage.progress; dòng nào không parse được thì ghi cảnh báo vào log và bỏ qua, không làm hỏng khâu.
- Giao tiếp chỉ qua file: job.json (ghi ra job.json.tmp rồi os.replace để đảm bảo nguyên tử) và các file audio trong /data/jobs/{job_id}/. Không truyền pickle hay tensor giữa các venv. Tiến trình con chỉ ghi phần dữ liệu của khâu mình. Trạng thái khâu trong DB do orchestrator cập nhật theo dòng error và mã thoát.
- Mã thoát cố định (types.STAGE_EXIT_CODES): 0 xong; 10 GPU_OUT_OF_MEMORY; 11 MODEL_LOAD_FAILED; 12 NO_SPEECH_DETECTED; 13 LANGUAGE_NOT_SUPPORTED; 14 FFMPEG_FAILED; 15 TTS_FAILED; 1 lỗi không lường trước. dubcore.run bắt mọi ngoại lệ, gọi types.stage_error(stage, exc) để có error (mã khâu canon, mã gốc trong details.adapter_code) và mã thoát, ghi dòng error lên kênh tiến độ rồi thoát. Runner ưu tiên dòng error; nếu tiến trình chết không kịp ghi (segfault, bị kill) thì suy từ mã thoát. STAGE_TIMEOUT do runner đặt khi quá timeout_s của khâu; WORKER_LOST do orchestrator đặt khi mất heartbeat quá 30 giây. Gặp mã 10, runner chạy lại khâu một lần với --oom-level 1 (áp oom_fallback trong YAML); vẫn lỗi thì đặt failed GPU_OUT_OF_MEMORY (canon mục 10).
- Huỷ: gửi SIGTERM cho cả nhóm tiến trình (os.killpg), sau 5 giây gửi SIGKILL (canon mục 4). Tiến trình con thoát là VRAM được trả hết, không cần GpuSlot giữ model.
- Biến môi trường truyền cho tiến trình con: HF_HOME=/data/models/hf và TORCH_HOME=/data/models/torch dùng chung để không tải lại; HF_HUB_OFFLINE=1 vì mọi model đã tải trước bằng scripts/fetch_models.py (canon mục 18); TMPDIR=<job_dir>/tts/tmp vì F5 tạo file tạm với delete=False, thư mục này được dọn cùng tts/tmp theo canon mục 11; INDEXTTS_DISABLE_AUTO_DOWNLOAD=1 (biến này có trong model card của dinhthuan); CUDA_VISIBLE_DEVICES; PYTHONNOUSERSITE=1 để venv không lẫn gói của người dùng; PYTHONUNBUFFERED=1. HF_TOKEN chỉ dùng khi chạy fetch_models.py để tải pyannote community-1 (gated), không truyền cho tiến trình khâu.
- Đo VRAM đỉnh (canon mục 18): runner đọc nvmlDeviceGetMemoryInfo(handle).used ngay trước khi khởi động tiến trình con (mức nền), rồi lấy mẫu mỗi 0,5 giây; đỉnh = giá trị lớn nhất trừ mức nền. Cách này đúng vì mỗi lúc chỉ một khâu GPU chạy, và không cần lọc theo PID: trong Docker, NVML trả PID của host nên lọc theo os.getpid() không khớp, còn usedGpuMemory theo tiến trình có thể là None trên WSL. Tiến trình con gửi thêm torch.cuda.max_memory_reserved() qua dòng metrics làm số dự phòng. Cả hai số ghi vào log khâu và system.csv của benchmark.
- Colab/Kaggle (chế độ zip theo lô, canon mục 10): notebook chỉ dựng venv của khâu cần chạy, từ cùng lock file, tải model theo models.lock.yaml, rồi gọi đúng lệnh dubcore.run. Benchmark TTS chạy mỗi preset trong một tiến trình riêng để đo VRAM sạch.
- Kiểm tra sau khi dựng venv: envs/<venv>/bin/python -m dubcore.selfcheck <stage>.<adapter>. Lệnh này import, load, chạy một mẫu fixture và in đỉnh VRAM theo cách đo ở trên. CI chỉ chạy venv core với adapter giả. Các venv GPU chạy contract test trên máy GPU hoặc Colab trước khi merge.

### Kiểm thử chung cho mọi adapter

- [Mọi adapter] Import nhẹ: chạy import dubcore.adapters.<stage>.<name> trong venv core thì 'torch' không xuất hiện trong sys.modules. Tạo đối tượng (chưa load) không tải gì về.
- [Mọi adapter] Đăng ký đúng: get_spec(stage, name) trả về spec có venv nằm trong mục envs của YAML. cls.name và cls.stage khớp với tên đăng ký. isinstance(adapter, <Protocol của khâu>) trả về True. Mọi khối stages, presets và profiles trong YAML tạo được adapter (create_from_config không báo INVALID_ADAPTER_PARAMS) và mọi tham số đường dẫn model trỏ vào /data/models, không có repo_id.
- [Mọi adapter] Capabilities hợp lệ: languages là mã ISO 639-1. needs_gpu thì vram_gb > 0. Khâu ra audio thì có sample_rate. Với TTS: needs_ref_text kéo theo clone=True; có SPEED thì phải có speed_range và duration_factor_range nằm trong [0,5; 2,0]; duration_embedding kéo theo TOKENS. license không rỗng.
- [Mọi adapter] Vòng đời: gọi load() hai lần không nạp lại model. unload() rồi load() vẫn chạy được. Sau unload, torch.cuda.memory_allocated() về gần mức trước khi load (chênh dưới 200 MB). Dùng được với with.
- [Mọi adapter] VRAM: đỉnh đo bằng NVML (mức dùng toàn GPU trừ mức nền, do runner lấy mẫu) khi chạy fixture không vượt 1,2 × capabilities.vram_gb ở profile gpu12; ghi kèm torch.cuda.max_memory_reserved() làm số dự phòng. Kết quả ghi vào system.csv để cập nhật vram_gb và đặt vram_measured=True.
- [Mọi adapter] Lỗi có mã: tham số sai báo INVALID_ADAPTER_PARAMS; thiếu checkpoint báo MODEL_LOAD_FAILED; checkpoint sai kích thước (RuntimeError size mismatch) hoặc thiếu gói (ImportError) cũng ra MODEL_LOAD_FAILED nhờ wrap_load; ngôn ngữ không có trong languages báo LANGUAGE_NOT_SUPPORTED. Không có Exception trần nào lọt ra tới runner (trừ OOM, vì dubcore.run đổi OOM thành mã 10). Mọi mã mà adapter ném ra (quét mã nguồn tìm AdapterError("<MÃ>") trong dubcore/) đều có dòng trong ADAPTER_TO_STAGE.
- [Tiến trình con] envs/<venv>/bin/python -m dubcore.run <stage> --job-dir tests/fixtures/job_min thoát mã 0. job.json sau khi chạy hợp lệ theo job.schema.json và được ghi nguyên tử. Chạy lần hai cho cùng kết quả (idempotent). Nhận SIGTERM thì thoát trong vòng 5 giây. Giả lập OOM bằng DUBCORE_FAKE_OOM=1 thì thoát mã 10. Chạy adapter thật: mọi dòng trên kênh tiến độ parse được JSON, các dòng print của thư viện nằm trong logs/{stage}.log. Ép lỗi REF_TEXT_REQUIRED thì thoát mã 15, dòng error có code TTS_FAILED và details.adapter_code REF_TEXT_REQUIRED. synthesize --segments seg_00012 chỉ sinh lại đúng câu đó.
- [extract] Có audio/source_16k.wav (mono, 16 kHz) và audio/source_44k.wav (44,1 kHz), dài bằng đầu vào ±10 ms. File có video thì có thumbnail.jpg và has_video=true. File chỉ có audio thì has_video=false, không có thumbnail.
- [separate] Có vocals.wav và bgm.wav, 44,1 kHz, dài bằng đầu vào ±10 ms. vocals + bgm xấp xỉ bản gốc (SNR tái tạo > 20 dB).
- [asr, align] Câu sắp xếp theo start; start < end; nằm trong độ dài audio. Mỗi word nằm trong câu chứa nó. language thuộc {en, zh}. Clip chỉ có nhạc báo NO_SPEECH_DETECTED (mã 12). Clip tiếng Pháp với source_lang=auto báo LANGUAGE_NOT_SUPPORTED (mã 13).
- [diarize] Ở chế độ exclusive, các lượt nói không chồng nhau. Nhãn đổi về SPK_0..n theo thứ tự xuất hiện. refs/SPK_n.wav dài 3–10 s và chỉ gồm span của chính người đó. speaker.ref.text khớp với words trong các span. single_speaker gán SPK_0 cho mọi câu. options.diarize.enabled=false thì stage_command chọn single_speaker ở venv core và chạy được khi không có HF_TOKEN.
- [translate] Số câu ra bằng số câu vào, đúng thứ tự và id. Không có câu rỗng. Bản dịch không còn chữ Hán (regex \p{Han}). Thuật ngữ trong glossary được giữ đúng. Ít nhất 90% câu fixture có len(vi) ≤ vi_max_chars × 1,2; câu vượt thì gắn flag too_long, không cắt.
- [tts] Ra wav mono PCM16 đúng sample_rate đã khai báo. Không có NaN, đỉnh ≤ 1,0. File adapter tự ghi có khoảng lặng đầu và cuối không quá 0,3 s; sau DurationController (trim_silence) còn khoảng 50 ms mỗi bên. Độ dài hợp lý (0,1 đến 0,6 s mỗi âm tiết) trên bộ fixture gồm câu rất ngắn ('Ừ.'), câu 200 ký tự, câu có số và câu có tên riêng tiếng Anh.
- [tts] needs_ref_text=True mà ref.text rỗng thì báo REF_TEXT_REQUIRED, không âm thầm tự chạy ASR. clone=False thì bỏ qua ref và vẫn chạy bình thường. Với f5tts_vi, ref_text và văn bản sinh truyền vào F5 đều là NFC chữ thường; meta.ref_oov_ratio (tỉ lệ token của ref_text không có trong vocab, sau khi đổi chữ Hán sang pinyin) được ghi lại trên fixture en và zh, trên 5% thì cảnh báo.
- [tts] Mỗi núm đã khai báo phải có tác dụng. SPEED 1,25 cho câu ngắn hơn ít nhất 12% so với speed 1,0. TOTAL_DURATION 3,0 s cho câu một đoạn (meta.n_chunks = 1) ra 3,0 ± 0,05 s; câu nhiều đoạn cho phép ±(0,05 + 0,011 × số đoạn) s vì mỗi đoạn làm tròn tới khung 256 mẫu (f5-tts 1.1.22 đã tự bù cross_fade, adapter không bù thêm). TOKENS lệch không quá 10%. control không khai báo thì báo DURATION_CONTROL_UNSUPPORTED. Câu 'Ừ.' với NONE hoặc SPEED trên f5tts_vi dài dưới 1,0 s (không rơi vào nhánh speed 0.3).
- [tts] Nếu seed_deterministic thì cùng seed cho cùng thời lượng (±1 khung). DurationController chạy hết với duration_mode 1, 2 và 3, ghi meta.fit_error, meta.total_speedup ≤ max_total_speedup (1,3) và meta.too_long khi câu vẫn dài hơn khe. duration_factor 1,25 cho speed 0,8.
- [tts, chậm, chạy trong benchmark] WER (PhoWhisper-large, đã chuẩn hoá) ≤ 15% trên 20 câu fixture, cùng ngưỡng với cổng kiểm tra sau bản fine-tune thử ở tài liệu bước 1. Áp cho mọi adapter TTS dùng cho tiếng Việt, trừ indextts25_base (hàng 'vi' chưa huấn luyện, chỉ là mốc trước fine-tune). SECS so với mẫu cao hơn ngưỡng tối thiểu; ngưỡng này đặt sau khi có bảng baseline cuối GĐ1.
- [mix] File ra dài bằng video ±50 ms. Không bị clip (true peak ≤ -1 dBTP). Độ to tích hợp -16 ± 1 LUFS, mục tiêu đọc từ mix.params.loudnorm_i (canon mục 18). Với mọi câu: tts.total_speedup × tts.mix_atempo ≤ max_total_speedup (1,3). Câu nói chồng được trộn bằng amix, không ép thành tuần tự.
- [unit, chạy trong CI, không cần GPU] Registry: trùng tên, sai tham số, preset đổi adapter không lẫn params cũ, preset lạ và profile lạ báo INVALID_ADAPTER_PARAMS, synthesize thiếu segments hoặc id sai dạng báo lỗi, options.tts.adapter chọn đúng preset, diarize.enabled=false ra single_speaker ở venv core, translate --oom-level 1 ra venv gguf. stage_error: mỗi mã adapter ra đúng mã khâu và mã thoát, KeyError ở tts ra TTS_FAILED. DurationController với adapter giả: mức 1 hội tụ, chạm trần thì too_long, không làm chậm câu ngắn, native không vượt ngân sách, mức 3 tự hạ bậc, duration_factor đổi đúng speed, khoá lạ trong khối duration báo INVALID_ADAPTER_PARAMS. speech_span và trim_silence trên wav tổng hợp có lặng đầu cuối biết trước.
- [Dịch] Ngữ cảnh xưng hô: job fixture có address_matrix (ví dụ Nhân vật 2 gọi Lão Trương là "ông"). Adapter có uses_address=True thì prompt chứa người nói, người nghe, từ gọi, từ tự xưng của từng câu; câu ra dùng đúng từ gọi. Hậu kiểm gắn address_mismatch cho câu lệch. nllb200 (uses_address=False) vẫn chạy, không lỗi. Thiếu ma trận đã duyệt thì khâu translate từ chối chạy. isinstance(qwen25_hf, AddressSuggester) là True, nllb200 là False; address_suggest ghi segments[].addressee, speakers[].relation và address_matrix hợp lệ theo job.schema.json; shorten trả câu ngắn hơn, giữ từ gọi.
- [TTS] clone_per_line: adapter khai báo clone_per_line=True thì nhận mẫu theo từng câu; clone_per_line kéo theo clone=True; mms_tts_vie khai báo False và job chọn chế độ này với nó bị từ chối bằng INVALID_ADAPTER_PARAMS.

### Thêm một adapter mới

1. **Kiểm chứng thư viện.** Đọc mã nguồn và model card ở đúng phiên bản sẽ ghim.▶Chi tiếtGhi tên hàm, tham số, sample rate, chỗ print ra stdout, chỗ tự tải model.Ghi giấy phép, gated hay không, danh sách file, cách chuẩn hoá văn bản lúc huấn luyện.Lưu vào docs/adapters.md kèm dòng mã nguồn; chưa chắc thì ghi "chưa kiểm chứng".
2. **Chọn venv.** Dùng lại venv sẵn có nếu phụ thuộc không xung đột.▶Chi tiếtThử bằng uv pip install --dry-run.Xung đột thì tạo requirements/<venv>.in có ghim phiên bản (ví dụ f5-tts==1.1.22), khoá bằng uv pip compile ra .lock.Thêm venv vào mục envs của YAML và vào scripts/make_env.sh.
3. **Viết adapter.** Tạo dubcore/adapters/<stage>/<name>.py theo khuôn AdapterBase.▶Chi tiếtGắn @register(stage, name, venv=...).__init__ chỉ lưu tham số và dựng capabilities; thư viện nặng chỉ import trong load(), gọi qua self.wrap_load để lỗi nạp thành MODEL_LOAD_FAILED.Hàm chính trả đúng dataclass chung; lỗi ném AdapterError có mã, mã mới thêm vào ADAPTER_TO_STAGE (cả nhóm duyệt).Chuẩn hoá văn bản đúng như lúc model được huấn luyện, cho cả văn bản mẫu và văn bản sinh.
4. **Đăng ký.** Thêm dòng "khâu.tên" -> module vào MANIFEST trong registry.py.▶Chi tiếtAdapter thử nghiệm ngoài cây thư mục thì khai báo khoá module trong YAML.
5. **Thêm preset và model.** Khai preset trong configs/pipeline.yaml và tải model về /data/models.▶Chi tiếtPreset gồm params, oom_fallback, timeout_s; thêm khối duration nếu tốc độ nói tự nhiên khác mặc định.Thêm model vào scripts/fetch_models.py, ghi repo, revision, sha256 vào configs/models.lock.yaml.params chỉ chứa đường dẫn cục bộ, không có repo_id (canon mục 18).
6. **Chạy kiểm thử.** Qua hết selfcheck và contract test trong đúng venv.▶Chi tiếtenvs/<venv>/bin/python -m dubcore.selfcheck <stage>.<name>envs/<venv>/bin/python -m pytest tests/contract -k "<stage> and <name>"Gồm cả phép thử kênh tiến độ (mọi dòng là JSON) và phép thử mã lỗi.
7. **Chạy benchmark.** Dùng CLI chung bench run, score, report (canon mục 18).▶Chi tiếtpython -m dubcore.bench run --suite tts --presets <name>, rồi score và report.Kết quả ở /data/eval/runs/{run_id}/: CER/WER, SECS, UTMOS, lệch thời lượng, tràn khe, total_speedup, RTF, thời gian nạp, đỉnh VRAM.Cập nhật vram_gb, đặt vram_measured=True, hiệu chỉnh duration.sec_per_syllable từ chiến lược none.
8. **Mở PR.** Kèm kết quả contract test, bảng benchmark và giấy phép.▶Chi tiếtKhoá hệ thống có dạng <preset>_m<mức>.Bộ MOS chính đã chốt 6 hệ thống; adapter mới chỉ vào bảng benchmark và so A/B, muốn thay thì cả nhóm duyệt.
9. **Bật trong pipeline.** Đổi model chỉ bằng cấu hình, không sửa code khâu.▶Chi tiếtDùng --preset <name>, options.tts.adapter hoặc options.translation.adapter (canon mục 19), hoặc sửa stages.<stage>.adapter.GET /system/capabilities tự cập nhật; venv chưa dựng thì adapter hiện available=false.

Cây thư mục dubcore

```
dubcore/                                   # repo lõi; cài -e vào MỌI venv
  pyproject.toml                          # lõi nhẹ: pyyaml, numpy, soundfile, jsonschema
  configs/
    pipeline.yaml                         # envs, stages, presets, profiles, bench
    presets.ckpt.yaml                     # preset checkpoint indextts25_vi_s<step>, do scripts/register_ckpt.py sinh (GĐ2)
    models.lock.yaml                      # repo HF, revision, sha256 của mọi model trong /data/models
    job.schema.json                       # hợp đồng job.json (chốt ở đầu GĐ1)
  requirements/                           # mỗi venv một cặp .in/.lock (uv pip compile)
    core.in/.lock  llm.in/.lock  gguf.in/.lock          (core.in có thêm nvidia-ml-py cho runner)
    demucs.in/.lock  speech.in/.lock
    f5tts.in/.lock  xtts.in/.lock                       (f5tts.in ghim f5-tts==1.1.22)
  third_party/
    index-tts/                            # submodule ghim d9e41aa; venv indextts dựng bằng uv sync
    vixtts-TTS/                           # submodule thinhlpg/TTS ghim commit của tag 0.1.1
  scripts/
    make_env.sh                           # uv venv + uv pip install + selfcheck
    fetch_models.py                       # tải trước mọi model vào /data/models, ghi sha256; cần HF_TOKEN cho pyannote
    register_ckpt.py                      # đăng ký checkpoint thành preset, chạy bench smoke rồi gate
  src/dubcore/
    types.py                              # dataclass, Protocol, AdapterBase, bảng mã lỗi và mã thoát (cả nhóm duyệt ở đầu GĐ1)
    registry.py                           # @register, MANIFEST, create, load_config, resolve_stage, stage_command, describe_stage
    run.py                                # python -m dubcore.run <khâu|synthesize|retranslate>: dup kênh tiến độ, gọi khâu, stage_error -> mã thoát
    runner.py                             # phía Celery: Popen, đọc kênh tiến độ, đo VRAM bằng NVML, timeout, OOM hạ bậc, huỷ
    jobio.py                              # đọc/ghi job.json nguyên tử, kiểm schema
    selfcheck.py                          # import, load, chạy 1 mẫu cho từng adapter
    audio.py                              # speech_span, trim_silence, estimate_speech_seconds; dùng chung với metric
    duration.py                           # DurationController, Stretcher, policy_from_options, duration_factor_range
    text/vi_normalize.py                  # NFC, đọc số/ngày/ký hiệu thành chữ; cùng hàm cho dữ liệu huấn luyện
    stages/
      extract.py  translate.py  mix.py
      separate.py  asr.py  diarize.py     (diarize cắt refs và ghi ref.text)
      tts.py                              (synthesize, gom tác vụ lẻ, ghi too_long và tts_adapter)
    adapters/
      extract/ffmpeg_extract.py
      separate/demucs.py
      asr/faster_whisper.py
      asr/whisperx_align.py
      diarize/pyannote.py
      diarize/single_speaker.py
      translate/qwen25_hf.py  qwen25_gguf.py  nllb200.py  prompts/
      tts/indextts.py                     (3 lớp: indextts2_vi, indextts25_base, indextts25_vi)
      tts/f5tts_vi.py  tts/vixtts.py  tts/mms_tts_vie.py
      mix/ffmpeg_mix.py
    bench/
      __main__.py                         # python -m dubcore.bench run|score|report --suite --presets
      run_bench.py  report.py             (xuất bảng baseline cuối GĐ1)
      tts_metrics.py                      # CER/WER (PhoWhisper), SECS, UTMOS, lệch thời lượng qua audio.speech_span
      asr_metrics.py                      # WER/CER, DER
      mt_metrics.py                       # BLEU/chrF, COMET, tỉ lệ vượt vi_max_chars
  tests/
    unit/test_registry.py  unit/test_errors.py  unit/test_duration.py  unit/test_audio.py   # không GPU, chạy CI
    contract/test_common.py  test_subprocess.py
    contract/test_extract.py  test_translate.py  test_mix.py
    contract/test_separate.py  test_asr.py  test_diarize.py
    contract/test_tts.py
    fixtures/en_5s.wav  zh_5s.wav  vi_ref_6s.wav  music_only.wav  fr_5s.wav  silence_pad.wav  job_min/job.json
  envs/                                   # KHÔNG commit; dựng bằng scripts/make_env.sh
    core/ demucs/ speech/ llm/ gguf/ f5tts/ indextts/ xtts/
```

Kiến trúc hệ thống dựng từ cây thư mụcdùng ở mọi lớp

Mũi tên chỉ chiều phụ thuộc: lớp trên gọi lớp dưới. Đường dẫn `web/` và `server/` lấy từ cây monorepo; mọi đường dẫn còn lại (`src/dubcore/`, `configs/`, `scripts/`, `requirements/`, `tests/`, `envs/`, `third_party/`) tính từ gốc repo dubcore, riêng `/data/models` là thư mục trên máy chạy.

1Giao diện webChạy trong trình duyệt của người dùng

`web/src/pages/`

Các trang người dùng, khu quản trị và trang chấm điểm công khai

`web/src/api/`

Client gọi API, kiểu dữ liệu sinh từ OpenAPI

`web/src/hooks/useJobEvents.ts`

Nhận tiến độ từng khâu qua SSE, hỏi lại mỗi 3 giây khi mất kết nối

Gửi video và lệnh sửa, nhận tiến độ và kết quả

2API FastAPIChạy trên CPU, không có torch, không nạp model

`server/app/main.py`

Điểm vào FastAPI, xác thực, định dạng lỗi chung

`server/app/routers/`

jobs, segments, speakers, voices, tts, eval, outputs, events, system, internal

`server/app/core/orchestrator.py`

Nơi duy nhất đổi trạng thái job, chọn khâu kế tiếp, xếp lượt

Đẩy một khâu vào hàng đợi, không chờ trong request

3Worker Celery và runnerWorker GPU chạy mỗi lúc một khâu; extract và mix chạy ở worker CPU, cùng một runner

`server/app/worker/celery_app.py`

Ba hàng đợi cpu, gpu, gpu_interactive

`server/app/worker/tasks.py`

Task run_stage nhận một khâu, kiểm khâu còn chờ và job chưa bị huỷ rồi giao cho runner

`src/dubcore/runner.py`

Chạy ở venv core: mở tiến trình con, đọc kênh tiến độ, đo VRAM bằng NVML, timeout, hết VRAM thì hạ bậc, huỷ job

`server/app/core/events.py`

Ghi sự kiện tiến độ vào Redis Stream để API đẩy qua SSE lên web

Gọi `python -m dubcore.run <khâu>` bằng python của venv mà adapter khai báo

4Lõi pipeline dubcoreChạy được không cần web, dùng chung cho notebook và bench

`src/dubcore/run.py`

Điểm vào dòng lệnh, chạy một khâu, đổi lỗi của khâu thành mã thoát

`src/dubcore/registry.py`

Tên adapter sang khâu, module, venv và khả năng của adapter

`configs/pipeline.yaml`

Chọn adapter mặc định cho từng khâu, trỏ tới python của từng venv, tham số dùng chung

`src/dubcore/jobio.py`

Đọc ghi `job.json` nguyên tử, kiểm theo schema; đây là dữ liệu chung của một job

Chạy đúng một khâu có tên trong lệnh, lấy tham số từ cấu hình

5Bảy khâuMỗi khâu đọc ghi cùng một `job.json`

`src/dubcore/stages/`

extract.pyseparate.pyasr.pydiarize.pytranslate.pytts.pymix.py

Khâu lo phần việc chung của bước đó, còn model nào chạy thì do adapter quyết.

Registry trả về một adapter cho khâu đang chạy

6Adapter của từng khâuThư mục `src/dubcore/adapters/`; mỗi adapter khai báo venv của nó, chạy bằng python của một venv trong `envs/` (8 venv gom theo xung đột thư viện)

Lấy âm thanh từ video, tách giọng khỏi nhạc nền

extract/ffmpeg_extract.pyseparate/demucs.py

Nghe ra chữ và mốc thời gian, chia câu theo nhân vật

asr/faster_whisper.pyasr/whisperx_align.pydiarize/pyannote.pydiarize/single_speaker.py

Dịch sang tiếng Việt

translate/qwen25_hf.pytranslate/qwen25_gguf.pytranslate/nllb200.py

Đọc câu tiếng Việt bằng giọng nhân vật, nơi đặt model fine-tune

tts/indextts.pytts/f5tts_vi.pytts/vixtts.pytts/mms_tts_vie.py

Ghép giọng mới với nhạc nền thành video

mix/ffmpeg_mix.py

Nạp trọng số đã tải sẵn, không gọi mạng khi chạy job

7Model trên đĩaTải trước một lần, ghim phiên bản

`/data/models`

Thư mục chứa mọi trọng số, chia sẻ cho mọi venv

`configs/models.lock.yaml`

Khoá nguồn, revision và sha256 của từng model

`scripts/fetch_models.py`

Tải trước vào `/data/models` và ghi sha256 trước khi chạy job đầu tiên

Cột phụ, dùng ở mọi lớp

Dùng chung cho mọi khâu `src/dubcore/`

- `types.py`
- `duration.py`
- `audio.py`
- `text/vi_normalize.py`

Kiểu dữ liệu và mã lỗi, lớp điều khiển thời lượng, đo khoảng có tiếng, chuẩn hoá chữ tiếng Việt

Đo đạc `src/dubcore/bench/`

- `__main__.py`
- `tts_metrics.py`
- `asr_metrics.py`
- `mt_metrics.py`

Cùng một lệnh chạy lại bộ mẫu cho mọi adapter, xuất bảng so sánh

Kiểm thử

- `tests/unit/`
- `tests/contract/`
- `tests/contract/test_tts.py`
- `tests/fixtures/`

Test không cần GPU chạy ở CI; test hợp đồng bắt mọi adapter cùng khâu qua một bộ kiểm giống nhau

Môi trường

- `requirements/core.in`
- `requirements/f5tts.in`
- `scripts/make_env.sh`
- `third_party/index-tts/`
- `third_party/vixtts-TTS/`

`envs/`

core/demucs/speech/llm/gguf/f5tts/indextts/xtts/

Mỗi venv một cặp tệp `.in` và `.lock` ghim phiên bản, submodule ghim đúng commit; 8 venv trong `envs/` dựng bằng `make_env.sh` nên không commit

**Một yêu cầu đi theo chiều mũi tên:** người dùng tải video lên ở lớp 1, API tạo job và orchestrator đẩy khâu đầu tiên vào hàng đợi; runner mở tiến trình con chạy đúng khâu đó qua lõi dubcore, khâu nhờ adapter chạy model, tiến độ đi ngược lên để web vẽ thanh tiến độ, và khâu xong thì orchestrator đẩy khâu kế tiếp. Adapter chạy trong venv riêng theo nhóm vì thư viện model ghim phiên bản torch, transformers và Python lệch nhau (index-tts ghim transformers 4.52.1, viXTTS cần Python 3.10), cài chung thì xung đột; adapter hợp nhau thì dùng chung venv, cả hệ thống có 8 venv.

### Mã lỗi adapter đổi sang mã lỗi khâu

dubcore.run đổi mã lỗi riêng của adapter sang mã lỗi khâu mà API và web dùng, và giữ mã gốc trong error.details.adapter_code.

| Mã của adapter | Mã lỗi khâu | Mã thoát |
|---|---|---|
| GPU_OUT_OF_MEMORY (torch.cuda.OutOfMemoryError, nhận theo tên lớp hoặc thông điệp 'CUDA out of memory') | GPU_OUT_OF_MEMORY | 10 (runner chạy lại một lần với --oom-level 1) |
| MODEL_LOAD_FAILED (thiếu checkpoint, size mismatch, ImportError qua wrap_load; thiếu biến môi trường) | MODEL_LOAD_FAILED | 11 |
| ADAPTER_NOT_FOUND | MODEL_LOAD_FAILED | 11 |
| INVALID_ADAPTER_PARAMS (sai tham số YAML, preset hoặc profile lạ, khoá lạ trong khối duration) | MODEL_LOAD_FAILED | 11 |
| MODEL_NOT_LOADED | MODEL_LOAD_FAILED | 11 |
| NO_SPEECH_DETECTED (khâu asr) | NO_SPEECH_DETECTED | 12 |
| LANGUAGE_NOT_SUPPORTED (khâu asr: detected_lang không phải en/zh) | LANGUAGE_NOT_SUPPORTED | 13 |
| LANGUAGE_NOT_SUPPORTED hoặc NO_SPEECH_DETECTED (khâu tts hoặc tác vụ synthesize) | TTS_FAILED | 15 |
| FFMPEG_FAILED (extract, Stretcher, mix) | FFMPEG_FAILED | 14 |
| REF_TEXT_REQUIRED | TTS_FAILED | 15 |
| DURATION_STRATEGY_UNSUPPORTED | TTS_FAILED | 15 |
| DURATION_CONTROL_UNSUPPORTED | TTS_FAILED | 15 |
| INVALID_TARGET_DURATION (thay cho SEGMENT_TIME_INVALID cũ trong DurationController) | TTS_FAILED | 15 |
| INVALID_DURATION_FACTOR (ngoài 0,5–2,0; API đã chặn bằng 422 INVALID_OPTIONS, đây là lớp phòng thủ) | TTS_FAILED | 15 |
| EMPTY_AUDIO (adapter trả audio rỗng, hoặc trim_silence không thấy tiếng) | TTS_FAILED | 15 |
| TTS_FAILED | TTS_FAILED | 15 |
| Exception khác ở khâu tts hoặc tác vụ synthesize (details.adapter_code = tên lớp) | TTS_FAILED | 15 |
| Exception khác ở các khâu còn lại (details.adapter_code = tên lớp) | STAGE_FAILED (đề xuất bổ sung canon mục 6, chờ nhóm duyệt ở đầu GĐ1) | 1 |
| Quá timeout_s của khâu (runner kill nhóm tiến trình) | STAGE_TIMEOUT | không có (runner đặt) |
| Mất heartbeat worker GPU quá 30 giây | WORKER_LOST | không có (orchestrator đặt) |

### Rủi ro của cách làm adapter

Thư viện TTS và ASR xung đột phụ thuộc: index-tts ghim transformers==4.52.1, torch 2.8 và Python <3.12; viXTTS cần fork chạy Python 3.10; whisperx ghim torch~=2.8 và pyannote 4. Cài chung một môi trường sẽ vỡ.Mỗi nhóm thư viện xung đột có venv riêng, khoá bằng lock file và ghim phiên bản (f5-tts==1.1.22, fork viXTTS tag 0.1.1), chạy selfcheck sau khi dựng. Không cài thư viện model vào venv core. Lõi dubcore chỉ phụ thuộc thư viện nhẹ.

Tốn đĩa và tốn thời gian dựng: 8 venv, mỗi venv có torch nặng vài GB, cộng checkpoint (riêng F5 tiếng Việt đã 5,39 GB).Dùng chung cache của uv (hardlink) và chung HF_HOME=/data/models/hf. Chỉ dựng venv mà cấu hình đang dùng. Trên Colab chỉ dựng venv của khâu đang chạy.

Mỗi lần chạy khâu phải nạp lại model (khoảng 30 giây), nên tác vụ lẻ như sinh lại một câu bị chậm.Gom các tác vụ lẻ cùng job và cùng model vào một lần chạy synthesize --segments (canon mục 10). Để checkpoint trên SSD. Benchmark đo load_s để có số thật khi báo eta_hint.

F5-TTS clone khác ngôn ngữ (mẫu tiếng Anh/Trung, câu sinh tiếng Việt): giọng lơ lớ, sai thanh, ref_text sai do ASR. Chữ Hán đổi sang pinyin; token pinyin có trong vocab nhưng không được huấn luyện lại trên dữ liệu Việt, nên mẫu tiếng Trung vẫn ngoài phân phối; ký tự thật sự ngoài vocab mới map về 0. Hậu quả: lặp chữ, nuốt chữ hoặc rò nội dung mẫu.Chọn span có asr_confidence cao, dài 4–10 s, cắt từ stem vocals. Ghi ref.text và ref.lang trong job.json để người dùng sửa được. Adapter ghi meta.ref_oov_ratio, contract test cảnh báo khi trên 5%. Cho phép dùng giọng thư viện tiếng Việt có transcript. Benchmark tách riêng mẫu cùng ngôn ngữ và khác ngôn ngữ, so CER, SECS, UTMOS với IndexTTS (không cần ref_text).

IndexTTS2 tiếng Việt không có núm thời lượng công khai. Ép dừng tự viết (mức 2) có thể cắt cụt cuối câu hoặc làm câu nói dồn.Chỉ bật bằng cờ forced_stop. Đo riêng CER của 20% cuối câu và so với post_stretch. Nếu kém hơn thì mức 2 của indextts2_vi chạy post_stretch, và /system/capabilities ghi rõ điều này.

Co giãn bị nhân chồng: model đã nói nhanh (speed hoặc native nén), rồi post_stretch, rồi atempo ở mix, tổng có thể tới 1,69 lần hoặc hơn, nghe rất vội.Một ngân sách chung max_total_speedup = 1,3 (canon mục 18), options.mix.max_atempo chỉ siết thêm. post_stretch chỉ dùng phần còn lại max_total_speedup / (speed × tốc độ ngầm của native); khâu tts ghi meta.total_speedup; mix lấy atempo ≤ max_total_speedup / total_speedup và ghi mix_atempo. Câu vẫn dài hơn khe thì gắn too_long để khâu dịch rút gọn. Contract test của mix kiểm tra total_speedup × mix_atempo ≤ 1,3; unit test chạy 3.000 tổ hợp ngẫu nhiên.

Ước lượng tốc độ nói tự nhiên (sec_per_syllable) lệch với adapter thật, làm native nén thừa, nén thiếu, hoặc làm chậm nhẹ câu ngắn.Hiệu chỉnh duration.sec_per_syllable theo từng preset trong GĐ1 từ kết quả chiến lược none của benchmark. Ghi meta.native_target và meta.implied_speed để theo dõi phân bố fit_error; độ dài cuối luôn đo lại bằng speech_span.

Giao diện adapter bị đổi muộn làm vỡ nhiều adapter cùng lúc, trong khi ba người code song song.Chốt types.py ở đầu GĐ1 và đánh INTERFACE_VERSION. Trường mới chỉ được thêm ở dạng có giá trị mặc định. Unit test với adapter giả chạy trong CI ở mọi PR.

Nhiều model chỉ cho phi thương mại hoặc bị gated: F5 tiếng Việt CC-BY-NC-SA, viXTTS theo CPML, NLLB và MMS CC-BY-NC, pyannote community-1 gated, IndexTTS theo giấy phép bilibili.Chỉ dùng cho nghiên cứu. Ghi bảng giấy phép vào báo cáo. Không công khai video kết quả (canon mục 16). Tải trước model gated bằng fetch_models.py và ghi đường dẫn cục bộ cho máy demo offline.

Checkpoint cộng đồng có thể bị đổi hoặc bị xoá, và có file đặt tên khó hiểu (repo hynt để danh sách ký tự trong file config.json). Thư viện tự tải model phụ lúc chạy (vocoder của F5, model phụ của IndexTTS2, GGUF qua from_pretrained).Tải mọi thứ về /data/models bằng fetch_models.py, ghi revision và sha256 vào models.lock.yaml. Adapter chỉ nhận đường dẫn cục bộ (F5 dùng load_vocoder is_local=True, GGUF dùng model_path). Tiến trình con chạy với HF_HUB_OFFLINE=1. Contract test kiểm tra vocab có dấu cách ở chỉ số 0 (F5 dùng 0 cho ký tự lạ).

Câu rất ngắn cho kết quả lỗi: F5 tự đặt speed 0.3 khi câu dưới 10 byte mà không có fix_duration, kể cả ở mức 1; viXTTS kém với câu dưới 10 từ.Adapter f5tts_vi tự đặt fix_duration = mẫu + ước lượng âm tiết / speed cho câu dưới 10 byte ở mọi chế độ. Bộ fixture có câu 'Ừ.' và contract test đòi dưới 1,0 s. Với vixtts, gộp các câu ngắn liền kề của cùng một người hoặc dùng post_stretch; nếu dùng keep_len của demo thì chia ngưỡng cho speed.

Tokenizer tiktoken byte-level của IndexTTS 2.5 có thể cắt chữ Việt có dấu thành nhiều token, làm chuỗi dài, chậm và bị tách đoạn nhiều hơn.Ở GĐ1 đo số token trung bình mỗi âm tiết Việt với tiktoken gốc. Chỉ mở rộng (file .tiktoken và text_embedding) khi chuỗi quá dài; không dùng extend_bpe.py của trainer v2. Hàng 'vi' (chỉ số 19) của lang_embedding đã có sẵn, chỉ cần huấn luyện.

Lệch chuẩn hoá văn bản giữa lúc huấn luyện và lúc suy luận: infer_v2_5 không chuẩn hoá và không đổi chữ thường khi lang='vi'; F5 tiếng Việt học trên chữ thường.Một hàm dubcore.text.vi_normalize dùng chung cho chuẩn bị dữ liệu và adapter. indextts25_* truyền text_normalization=False sau khi tự chuẩn hoá và đổi chữ thường; f5tts_vi mặc định lowercase=True cho cả ref_text và văn bản sinh.

Thư viện print thẳng ra stdout (F5, IndexTTS, viXTTS), trộn với dòng tiến độ JSON làm runner lỗi parse.dubcore.run dup fd 1 thành kênh tiến độ rồi dup2(2, 1): mọi print vào logs/{stage}.log. Runner bỏ qua dòng không parse được và ghi cảnh báo. Contract test chạy adapter thật và kiểm mọi dòng trên kênh tiến độ.

Đo VRAM sai trong Docker: NVML trả PID của host nên lọc theo PID của tiến trình con không khớp; trên WSL số theo tiến trình có thể là None.Đo mức dùng toàn GPU trừ mức nền (mỗi lúc chỉ một khâu GPU), kèm torch.cuda.max_memory_reserved() làm số dự phòng (canon mục 18). Nếu vẫn cần số theo PID thì chạy worker GPU với pid: host.

GPU không hỗ trợ bf16 (như T4 trên Colab/Kaggle), trong khi IndexTTS 2.5 chỉ có cờ use_bf16, nên phải chạy fp32 và tốn gấp đôi VRAM.Đo riêng profile gpu12 trên T4. Giữ indextts2_vi (fp16) làm mặc định ở GĐ1. Khi chạy 2.5 trên GPU nhỏ, dùng oom_fallback giảm max_text_tokens_per_segment.

So sánh các TTS thiếu công bằng vì sample rate khác nhau (MMS 16 kHz, IndexTTS 22,05 kHz, F5 và XTTS 24 kHz), độ to khác nhau và khoảng lặng đầu cuối khác nhau.Benchmark resample về 16 kHz trước khi chấm CER và SECS. Chuẩn hoá loudness trước khi chấm MOS. Mọi độ dài đo bằng cùng hàm speech_span(top_db=40). Mọi adapter dùng cùng bộ câu, cùng seed, cùng mẫu giọng.

Demucs không còn được bảo trì; torchaudio bản mới đổi backend đọc/ghi audio có thể làm demucs lỗi.Venv demucs ghim đúng phiên bản torch/torchaudio đã chạy được từ đầu GĐ1. Gọi demucs qua demucs.separate.main hoặc CLI, không dựa vào API chưa phát hành.

Lỗi xảy ra trong tiến trình con nên khó gỡ; mã lỗi adapter không khớp danh sách mã khâu của canon.stderr (kèm mọi print của thư viện) ghi vào logs/{stage}.log. Kênh tiến độ có dòng error với mã khâu canon và details.adapter_code. Bảng ADAPTER_TO_STAGE và mã thoát cố định nằm trong types.py, có unit test. Có lệnh selfcheck cho từng venv.

Mã STAGE_FAILED cho lỗi không lường trước ở khâu khác tts chưa có trong canon mục 6.Ghi là đề xuất, nhóm duyệt ở đầu GĐ1 cùng lúc chốt types.py. Trong lúc chờ, web hiện lỗi chung và đọc details.adapter_code để biết loại ngoại lệ.

ADAPTER-END

## Điều khiển thời lượng câu nói

Câu tiếng Việt phải nói vừa khung thời gian của câu gốc. Bài báo IndexTTS có cơ chế đặt trước số token cho GPT, nhưng code công khai đã tắt phần này: tại commit d9e41aa, `indextts/gpt/model_v2.py:768` gán cứng ô thời lượng bằng 0. Thứ dùng được là `duration_factor` 0,5 đến 2,0 (`infer_v2_5.py:829`), chỉ co giãn tốc độ ở khâu S2M. Nhóm làm theo 3 mức, mức 1 trước để pipeline chạy, mức 3 trong lúc fine-tune.

Mức 1 · Giai đoạn 1 · 1–2 ngày

### Sinh hai lần

Sinh một lần, đo độ dài, rồi sinh lại với factor = độ dài mục tiêu / độ dài đo được. Không cần huấn luyện.

Dùng cho bản chạy thô và làm baseline so sánh.

Mức 2 · Giai đoạn 1 · khoảng 1 ngày

### Ép độ dài khi giải mã

Chặn token dừng trước T token và ép dừng tại T, với T = số giây × 25 (codec 25 Hz). Không cần huấn luyện.

Dùng kèm mức 3 khi suy luận.

Mức 3 · Giai đoạn 2 · khoảng 1 tuần code

### Embedding thời lượng như bài báo

Thêm embedding cho số token T vào ô đang bằng 0, huấn luyện chung trong lần fine-tune tiếng Việt, bỏ embedding ở 30% mẫu để model vẫn nói tự do được.

Đóng góp riêng của đồ án. Đánh giá sai lệch thời lượng và MOS so với mức 1.

WEB-START

## Chức năng trang web

Trang web thay cho Gradio làm demo cuối. Người dùng tải video lên, theo dõi xử lý, đặt tên và chọn giọng cho từng nhân vật, chốt ma trận xưng hô, duyệt lời tiếng Việt của phụ đề, rồi xem và tải video lồng tiếng. Must là phần phải có trước khi đóng băng tính năng cuối giai đoạn 3, trong đó nhóm MVP xong cuối giai đoạn 1. Should làm nếu kịp, Could chỉ làm khi dư thời gian.

Prototype giao diện bấm thử được cho 18 màn hình, gồm trang giới thiệu công khai, khu người dùng, khu quản trị tách riêng và trang khảo sát công khai, theo phong cách Sáng gọn: [mở prototype](https://claude.ai/artifact/HtFVJ6jgn65Rz3pWiJmri5).

65 chức năng

### Nguyên tắc giao diện cho người không rành kỹ thuật

- Nói tiếng Việt dễ hiểu, gọi người dùng là 'bạn': câu ngắn, nói điều gì đang xảy ra và bạn làm gì tiếp theo.
- Không có chuỗi kỹ thuật nào trong giao diện người dùng: đường dẫn API, mã lỗi, id nội bộ, tên adapter không hiện ở bất kỳ màn hình người dùng nào. Khối 'Chi tiết kỹ thuật' chỉ có ở khu quản trị.
- Giao diện tối giản: không đặt dòng mô tả nhỏ dưới tiêu đề hay dưới từng mục; chỉ thêm một câu giải thích khi người dùng thật sự cần nó để làm tiếp.
- Mỗi màn hình một nút chính. Sau khi xử lý xong, trang của một video luôn hiện thanh hành trình 4 bước Thông tin nhân vật, Ma trận xưng hô, Duyệt phụ đề, Hoàn thành; bước nào cũng bấm được, nút chính 'Tiếp tục' ở cuối thanh mở hộp xử lý có thanh phần trăm rồi tự sang bước kế. Trang Tải lên và xử lý không có thanh bước.
- Chọn sẵn mặc định tốt có nhãn 'Khuyên dùng'; lựa chọn ít dùng nằm trong 'Tuỳ chọn nâng cao'.
- Lỗi thân thiện: tiêu đề nói chuyện gì xảy ra, một câu lý do, một hoặc hai nút để sửa; không đổ lỗi cho người dùng.
- Credit rõ ràng: thao tác lồng lại ghi chi phí trước khi bấm, ghi 'Miễn phí' khi không tốn credit, thiếu credit thì báo bằng lời kèm 'Nạp thêm credit', báo ngay khi credit được hoàn. Form tải lên không có dòng chi phí.
- Hai khu tách hẳn: giao diện người dùng không có liên kết quản trị hay khảo sát. Khu quản trị dùng chung khung sáng với khu người dùng, không còn khung tối riêng, nhưng vẫn là một khu riêng với đăng nhập riêng và vẫn dùng tiếng Việt dễ hiểu.
- Tiền ghi dạng 99.000đ; thanh toán thử luôn có nhãn 'Thanh toán thử', không dùng tên công ty thanh toán thật.

Tải lên và tạo job

| ID | Chức năng | Endpoint |
|---|---|---|
| F01 | Tải video lên và tạo job — Trang /jobs/new cho kéo thả hoặc chọn video (MP4, MKV, MOV, WEBM, tối đa 10 phút và 500 MB), chọn ngôn ngữ trong video rồi bấm 'Bắt đầu lồng tiếng'. Tracker hiện phần trăm tải lên, lỗi được báo bằng lời kèm nút xử lý, và có thể huỷ khi chưa gửi xong. — **Nghiệm thu:** Minh Anh (12 credit) bấm Lồng tiếng video mới ở Trang chủ: mở /jobs/new. Kéo phim_mau_01.mp4 (48,6 MB, dài 5:12), giữ Tự nhận biết rồi bấm Bắt đầu lồng tiếng: mục Tải video lên chạy tới 100%, qua Đang kiểm tra video, API trả 201, URL đổi thành /jobs/job_7k2m9qxa, chip còn 6. Chọn trailer.avi: form báo 'Chưa đọc được file này' ngay khi chọn, không có request nào được gửi; gửi file đó bằng curl thì nhận 415 UNSUPPORTED_MEDIA_TYPE. Ngắt mạng ở 62%: trang báo Mất kết nối khi đang tải lên, bấm Tải lên lại thì chạy lại từ 0%. Đang có 2 video chạy mà tạo video thứ ba: trang báo 'Bạn đang có 2 video đang xử lý', API trả 429 QUEUE_FULL với scope user, số dư không đổi. | POST /api/v1/jobs |
| F02 | Chọn ngôn ngữ nguồn hoặc tự nhận — Ô 'Ngôn ngữ trong video' cho chọn Tự nhận biết, Tiếng Anh hoặc Tiếng Trung. Video nói ngôn ngữ khác sẽ dừng và được báo bằng lời; từ GĐ2 có thể chọn lại ngôn ngữ khi lồng lại. — **Nghiệm thu:** Tạo job với một clip tiếng Nhật, để Tự nhận biết: job failed ở asr với LANGUAGE_NOT_SUPPORTED, Dự án của tôi ghi 'Video nói tiếng Nhật, hiện hệ thống mới nhận tiếng Anh và tiếng Trung'. Từ GĐ2, bấm Lồng lại: hộp bắt chọn ngôn ngữ trước, chọn Tiếng Trung rồi xác nhận thì rerun trả 202 và job có options.source_lang zh. | POST /api/v1/jobs — GET /api/v1/jobs/{job_id} — POST /api/v1/jobs/{job_id}/rerun |
| F03 | Tuỳ chọn xử lý và chọn adapter của job — Khi tạo video, web chỉ hỏi video và ngôn ngữ; máy chủ tự điền giọng, adapter dịch, adapter TTS và tách người nói theo mặc định. Giọng từng nhân vật chọn ở Thông tin nhân vật (F20), adapter TTS chỉ đổi khi lồng lại sau sự cố (F45). — **Nghiệm thu:** Mở /jobs/new: form không có lựa chọn giọng, ô sửa phụ đề trước, dòng chi phí, adapter, mức thời lượng hay tách người nói. Bấm Bắt đầu lồng tiếng với phim_mau_01.mp4: job tạo ra có options.tts.adapter indextts2_vi, options.translation.adapter qwen25_hf và tts.duration_mode 2. curl POST /api/v1/jobs với options.tts.adapter f5tts_vi khi adapter này có available false: 422 INVALID_OPTIONS, số dư không đổi. curl với diarize.enabled false: mọi câu có speaker spk_0 và có refs/SPK_0.wav. | POST /api/v1/jobs — GET /api/v1/system/capabilities |
| F46 | Job mẫu dựng sẵn — Script dựng sẵn job mẫu (Phim mẫu 02, 03, nhãn 'Ví dụ có sẵn', miễn phí, không xoá được) để hội đồng xem kết quả mà không chờ GPU. Script cũng tạo tài khoản demo, tài khoản quản trị, sổ credit và dữ liệu cho khu quản trị. — **Nghiệm thu:** Chạy scripts/seed_samples.py rồi đăng nhập minhanh@example.com: chip số dư 12, Dự án của tôi có 9 video, Phim mẫu 02 và 03 có nhãn Ví dụ có sẵn, Phim mẫu 01 ghi 18 credit; reconcile --check báo khớp. GET /api/v1/jobs/{job_id}/metrics?run_no=2 của Phim mẫu 01 trả số đo của r2. Khu quản trị: Tổng quan ghi 248 người dùng; xoá Phim mẫu 02 vẫn 409 SAMPLE_JOB_PROTECTED. | GET /api/v1/jobs/{job_id} — GET /api/v1/jobs/{job_id}/outputs — DELETE /api/v1/jobs/{job_id} |
| F44 | Xuất job.json qua API — Tải job.json của một job qua API để chạy module ngoài web hoặc làm fixture kiểm thử. Giao diện người dùng không có nút tải file này. | GET /api/v1/jobs/{job_id}/export |
| F47 | Nhập job từ job.json — Tạo job từ video kèm job.json, bỏ qua nhận dạng hoặc dịch khi các câu đã có sẵn lời. Chỉ gọi bằng API key hoặc phiên quản trị, không ghi sổ credit, dùng để dựng dữ liệu đánh giá. | POST /api/v1/jobs/import |

Theo dõi tiến độ

| ID | Chức năng | Endpoint |
|---|---|---|
| F05 | Tiến độ theo thời gian thực — Trang tiến độ có tracker 5 mục từ Tải video lên tới Thông tin nhân vật, mỗi mục ghi trạng thái bằng lời, kèm phần trăm tổng và thời gian còn lại. Xử lý xong, trang tự chuyển sang Thông tin nhân vật; không hiện tên khâu hay mã lỗi. — **Nghiệm thu:** Tạo job phim_mau_01: 5 mục của tracker lần lượt Xong mà không cần tải lại trang; job.status awaiting_speakers đến thì sau 1,5 giây trang mở /jobs/job_7k2m9qxa/speakers. Ngắt mạng trình duyệt 20 giây khi đang chạy asr rồi nối lại: trang tự kết nối, nhận bù sự kiện, trạng thái các mục khớp với GET /api/v1/jobs/job_7k2m9qxa. | GET /api/v1/jobs/{job_id}/events — GET /api/v1/jobs/{job_id} |
| F06 | Gợi ý xử lý khi video gặp sự cố — Khi video gặp sự cố, thẻ sự cố đổi mã lỗi thành lời dễ hiểu: tiêu đề, lý do, vị trí dừng và phần được giữ. Thẻ có nút 'Chọn đoạn mẫu khác' và 'Lồng lại bằng giọng khác'. — **Nghiệm thu:** Phim mẫu 01 lồng bằng f5tts_vi failed ở tts với adapter_code REF_TEXT_REQUIRED: thẻ ghi 'Chưa lồng được giọng cho Nhân vật 3' và '6 credit đã được hoàn lại', có Chọn đoạn mẫu khác, Lồng lại bằng giọng khác và nút chính Lồng lại bằng “Giữ giọng nhân vật”; trang không có chữ f5tts_vi hay TTS_FAILED. | GET /api/v1/jobs/{job_id} — GET /api/v1/jobs/{job_id}/events — POST /api/v1/jobs/{job_id}/rerun |

Biên tập phụ đề

| ID | Chức năng | Endpoint |
|---|---|---|
| F08 | Danh sách câu song ngữ đồng bộ video — Trang Duyệt phụ đề chia đôi: bên trái là video gốc có phụ đề và dòng thời gian theo từng nhân vật, bên phải là danh sách câu song ngữ có nhãn như 'Hơi dài', 'Cần kiểm tra'. Bấm một câu thì câu mở tại chỗ và video tua tới câu đó. — **Nghiệm thu:** Mở /jobs/job_7k2m9qxa/editor: bấm seg_00012 thì video tua tới 83.42 và dòng hiện '你怎么现在才来？' cạnh 'Sao giờ anh mới tới?'; khi video phát tới 86.40 thì dòng seg_00013 (spk_1) được tô sáng. Câu có cờ address_mismatch hiện nhãn Cần kiểm tra; bấm Đã kiểm tra xong thì nhãn mất. Với một job 400 câu, danh sách mở trong dưới 2 giây và cuộn mượt. | GET /api/v1/jobs/{job_id}/segments — GET /api/v1/jobs/{job_id}/outputs/{kind} (kind=source) — GET /api/v1/jobs/{job_id}/events |
| F70 | Tắt tiếng từng track trên dòng thời gian — Mỗi track trên dòng thời gian của Duyệt phụ đề có nút loa để tắt hoặc bật tiếng khi nghe thử, ví dụ tắt nhạc nền để nghe rõ lời. Thao tác chỉ đổi ở trình phát, không sửa job hay video xuất ra. | GET /api/v1/jobs/{job_id}/segments/{seg_id}/audio?kind=source\|tts — GET /api/v1/jobs/{job_id}/outputs/{kind} (kind=background) |
| F09 | Sửa lời tiếng Việt của câu — Sửa lời Việt trong ô 'Lời tiếng Việt' của câu đang mở; câu gốc chỉ để đọc. Trình sửa tự lưu sau 1 giây ngừng gõ, báo đỏ khi câu quá dài và có nút Hoàn tác. — **Nghiệm thu:** job_7k2m9qxa ở awaiting_review, seg_00012 có version 2 và vi máy dịch 'Sao giờ anh mới tới?': đổi vi thành 'Sao giờ này anh mới tới?' (24 ký tự), sau 1 giây hiện Đã lưu và PATCH trả version 3, vi_edited true. Gửi lại PATCH với version 2: nhận 409 VERSION_CONFLICT. Gõ vi dài hơn 46 ký tự: ô chuyển đỏ. | PATCH /api/v1/jobs/{job_id}/segments/{seg_id} — GET /api/v1/jobs/{job_id}/segments/{seg_id} |
| F12 | Duyệt xong và chạy tiếp — Ở trang Duyệt phụ đề, bấm 'Tiếp tục' để lồng giọng, ghép nhạc nền và xuất MP4 trong hộp 'Đang lồng tiếng', xong thì tự mở trang Hoàn thành. Câu thiếu lời Việt sẽ chặn và được chỉ ra; câu hơi dài chỉ được nhắc, không chặn. — **Nghiệm thu:** Ở job_7k2m9qxa (awaiting_review), xoá trống vi của seg_00013 rồi bấm Tiếp tục: nhận 422 REVIEW_INCOMPLETE với segments_missing_vi ['seg_00013'], trang báo 'Còn 1 câu chưa có lời tiếng Việt' kèm nút mở câu đó. Điền lại vi rồi bấm lần nữa: nhận 202, hộp Đang lồng tiếng chạy tới 100% theo SSE, job completed và trang tự mở /jobs/job_7k2m9qxa/result. | POST /api/v1/jobs/{job_id}/approve — GET /api/v1/jobs/{job_id}/events |
| F13 | Áp dụng thay đổi và tạo lại video — Khi video đã xong mà bạn sửa câu, đổi giọng hoặc sửa xưng hô, nút 'Tạo lại video với các thay đổi' chỉ sinh lại các câu đã đổi rồi ghép bản mới. Bản cũ vẫn xem được tới khi bản mới xong; mặc định miễn phí. — **Nghiệm thu:** Video đã xong của Minh Anh: sửa seg_00012, trang Xem và tải về hiện banner Video chưa có câu bạn vừa sửa; nút 'Tạo lại video với các thay đổi' hiện ở Duyệt phụ đề, bấm thì nhận 202 với stale_segments 1, chỉ tts/12.wav được ghi lại, khi xong trang Xem và tải về chỉ có bản mới và outputs_stale false. Số dư giữ nguyên 12 credit. | POST /api/v1/jobs/{job_id}/rerun — GET /api/v1/jobs/{job_id}/outputs |
| F15 | Dịch giúp câu chưa có lời Việt — Câu chưa có lời Việt có nút 'Dịch giúp tôi' để máy dịch riêng câu đó theo ngữ cảnh xung quanh và ma trận xưng hô. Trong lúc chờ, trang ghi 'Đang dịch câu này'; chưa ưng thì bấm Hoàn tác. | POST /api/v1/jobs/{job_id}/segments/{seg_id}/retranslate — GET /api/v1/tasks/{task_id} — GET /api/v1/jobs/{job_id}/events |
| F76 | Rút gọn giúp tôi — Câu 'Hơi dài' có nút 'Rút gọn giúp tôi' viết lại lời Việt ngắn hơn, giữ cách xưng hô; có thể rút gọn cả loạt câu cùng lúc. Kết quả báo bằng lời, mỗi câu có Hoàn tác, miễn phí. — **Nghiệm thu:** seg_00031 có vi 52 ký tự, vi_max_chars 46: bấm Rút gọn giúp tôi, nhận 202 kèm task; khi xong lời mới không quá 46 ký tự, nhãn đổi thành Vừa khít và vẫn dùng từ gọi của cặp trong ma trận; bấm Hoàn tác thì về lời cũ. Bấm 'Rút gọn giúp tôi cả 3 câu': trang gửi POST …/segments/shorten với 3 segment_ids, rồi báo số câu đã rút gọn. Số dư không đổi. | POST /api/v1/jobs/{job_id}/segments/{seg_id}/shorten — POST /api/v1/jobs/{job_id}/segments/shorten — GET /api/v1/tasks/{task_id} — GET /api/v1/jobs/{job_id}/events |

Nhân vật, xưng hô và giọng nói

| ID | Chức năng | Endpoint |
|---|---|---|
| F18 | Danh sách nhân vật và nghe mẫu giọng — Trang Thông tin nhân vật (bước 1) có mỗi nhân vật một tab; thẻ ghi số câu, tổng thời lượng nói và nút Nghe giọng gốc phát đoạn mẫu 5–10 giây. Cột 'Tóm tắt' ghi tỉ lệ lời thoại của từng nhân vật và số mục cần xem. — **Nghiệm thu:** Mở /jobs/job_7k2m9qxa/speakers: thấy tab của spk_0 (41 câu, 96.4 giây), spk_1 và spk_2; bấm phím mũi tên phải thì thẻ của spk_1 hiện thay cho spk_0; Tóm tắt ghi phần trăm lời thoại cộng lại 100%. Bấm Nghe giọng gốc của spk_0: phát đoạn 8.38 giây, không chứa khoảng 86.40 đến 88.95 của seg_00013 (spk_1). | GET /api/v1/jobs/{job_id}/speakers — GET /api/v1/jobs/{job_id}/speakers/{speaker_id}/ref-audio |
| F19 | Đặt tên nhân vật và lưu lựa chọn — Ô 'Tên nhân vật' đặt tên hiển thị, để trống thì dùng tên mặc định như 'Nhân vật 2'. Bấm 'Tiếp tục' lưu tên và giọng mọi nhân vật, hệ thống gợi ý xưng hô rồi tự mở Ma trận xưng hô. — **Nghiệm thu:** Ở job_7k2m9qxa (awaiting_speakers) đổi tên spk_0 thành Lão Trương rồi bấm Tiếp tục: confirm trả 202, hộp Đang chuẩn bị ma trận xưng hô chạy hết 3 bước rồi mở /jobs/job_7k2m9qxa/address, hàng đầu của ma trận ghi Lão Trương. Đặt spk_2 ở Chọn một giọng có sẵn mà chưa chọn giọng rồi bấm Tiếp tục: nhận 422 SPEAKER_VOICE_MISSING, trang báo Nhân vật 3 chưa có giọng nên chưa lưu được, các thay đổi khác vẫn còn trên trang. | POST /api/v1/jobs/{job_id}/speakers/confirm — PATCH /api/v1/jobs/{job_id}/speakers/{speaker_id} |
| F20 | Chọn giọng cho nhân vật — Ô 'Giọng Việt' của mỗi nhân vật có ba chế độ: Giữ giọng gốc (khuyên dùng), Giọng gốc theo từng câu và Chọn một giọng có sẵn. Đổi giọng thì các câu của nhân vật cần sinh lại; video dùng Giọng đọc chuẩn thì ba chế độ bị khoá. — **Nghiệm thu:** Ở job_7k2m9qxa, chọn Chọn một giọng có sẵn cho spk_1 và chọn voice_3h8d1x7k (Nữ miền Bắc trầm): sau Tiếp tục, GET speakers trả voice_mode voice và voice_id voice_3h8d1x7k. Ở job đã completed, PATCH spk_1 sang clone thì seg_00013 chuyển tts.stale true. Job lồng bằng mms_tts_vie: trang hiện banner Giọng đọc chuẩn; bấm Đổi sang Giữ giọng nhân vật rồi Tiếp tục thì job có options.tts.adapter indextts2_vi và số dư không đổi. | PATCH /api/v1/jobs/{job_id}/speakers/{speaker_id} — POST /api/v1/jobs/{job_id}/speakers/confirm — GET /api/v1/voices |
| F75 | Giọng gốc theo từng câu — Chế độ 'Giọng gốc theo từng câu' lấy chính đoạn gốc của mỗi câu làm mẫu, nên giọng Việt theo sát sắc thái từng câu. Câu quá ngắn hoặc ồn thì dùng mẫu chung của nhân vật; chế độ chỉ có với adapter hỗ trợ clone. — **Nghiệm thu:** Chọn Giọng gốc theo từng câu cho spk_1: GET speakers trả voice_mode clone_per_line, mọi câu của spk_1 có tts.stale true. Sau khi lồng, job.json ghi nguồn mẫu cho từng câu của spk_1: câu đủ dài dùng đoạn gốc của chính câu đó, câu quá ngắn ghi lùi về refs/SPK_1.wav. Với job dùng mms_tts_vie, lựa chọn này bị khoá. | PATCH /api/v1/jobs/{job_id}/speakers/{speaker_id} — POST /api/v1/jobs/{job_id}/speakers/confirm |
| F21 | Nghe thử giọng Việt của một câu — Câu đang mở ở Duyệt phụ đề có nút 'Nghe thử giọng Việt', hoặc 'Tạo giọng mới và nghe thử' khi câu chưa có giọng hay vừa sửa. Nghe thử không đổi video; video chỉ đổi khi bấm Tiếp tục hoặc Tạo lại video (F13). | POST /api/v1/jobs/{job_id}/segments/{seg_id}/synthesize — GET /api/v1/tasks/{task_id} — GET /api/v1/jobs/{job_id}/segments/{seg_id}/audio?kind=tts\|source — GET /api/v1/jobs/{job_id}/events |
| F22 | Chọn lại đoạn mẫu giọng — Khi đoạn mẫu tự cắt lẫn ồn hoặc chồng giọng, thẻ nhân vật báo và có nút 'Chọn đoạn mẫu khác'. Bạn chọn các câu của chính nhân vật đó, tổng 3 đến 15 giây (đẹp nhất 5 đến 10 giây), làm mẫu mới. | PUT /api/v1/jobs/{job_id}/speakers/{speaker_id}/ref-audio — GET /api/v1/jobs/{job_id}/speakers/{speaker_id}/ref-audio |
| F23 | Thư viện giọng — Trang Giọng đọc liệt kê Giọng có sẵn và Giọng của bạn, có tìm, lọc, sắp xếp và nghe thử. 'Thêm giọng của bạn' gồm 3 bước: tải đoạn mẫu 5–15 giây của một người nói, đặt tên và loại giọng, xác nhận quyền dùng giọng. — **Nghiệm thu:** Tải lên file 3 giây: trang báo 'Đoạn ghi âm quá ngắn' và API trả 422 VOICE_SAMPLE_INVALID. Tải file 12 giây, đặt tên 'Giọng nam trầm (Minh)', đánh dấu xác nhận rồi bấm Lưu giọng: giọng hiện trong Giọng của bạn với ghi chú chưa dùng được với bản nhanh vì thiếu lời của đoạn mẫu. Ở Thông tin nhân vật của Phim mẫu 01 lưu đoạn mẫu của Lão Trương: Giọng đọc có giọng Lão Trương, xoá Phim mẫu 01 thì giọng vẫn còn. | GET /api/v1/voices — POST /api/v1/voices — POST /api/v1/jobs/{job_id}/speakers/{speaker_id}/save-as-voice — PATCH /api/v1/voices/{voice_id} — GET /api/v1/voices/{voice_id}/audio — DELETE /api/v1/voices/{voice_id}?force=true\|false |
| F24 | Nghe thử giọng với câu tự nhập — Ở trang Giọng đọc, 'Nghe thử với câu của bạn' đọc một câu tiếng Việt tự gõ (tối đa 200 ký tự) bằng giọng đã chọn. Thông tin nhân vật cũng có 'Thử nghe câu' bằng giọng đang chọn của nhân vật; miễn phí. | POST /api/v1/tts/preview — GET /api/v1/tasks/{task_id} — GET /api/v1/tasks/{task_id}/audio |
| F25 | Gộp nhân vật — 'Gộp nhân vật' trong mục 'Thêm' dùng khi hệ thống tách nhầm một người thành hai: mọi câu chuyển sang nhân vật được giữ lại, vốn giữ tên, đoạn mẫu và giọng. Chỉ làm khi khu quản trị đã xong trước GĐ3. | POST /api/v1/jobs/{job_id}/speakers/merge |
| F73 | Ma trận xưng hô — Trang Ma trận xưng hô (bước 2) là bảng người ở hàng gọi người ở cột thế nào: mỗi ô là từ gọi gợi ý sửa được, đường chéo là cách tự xưng. Bấm 'Tiếp tục' thì hệ thống dịch phụ đề theo ma trận rồi mở Duyệt phụ đề. — **Nghiệm thu:** Mở /jobs/job_7k2m9qxa/address sau khi xác nhận nhân vật: bảng 3 hàng Lão Trương, Nhân vật 2, Nhân vật 3 và 4 cột; ô Lão Trương gọi Nhân vật 2 ghi 'anh', 31 câu, Gợi ý; ô Nhân vật 2 gọi Lão Trương ghi 'ông', 38 câu; ô Lão Trương gọi Cả nhóm ghi '—'; đường chéo ghi tôi. Đổi ô Nhân vật 3 gọi Nhân vật 2 từ 'cậu' thành 'anh': PUT trả version mới, ô hiện Về gợi ý. Gửi lại PUT với version cũ: 409 VERSION_CONFLICT. Bấm Tiếp tục: approve trả 202 với next_stage translate, hộp Đang dịch phụ đề chạy hết rồi mở Duyệt phụ đề, 5 câu của cặp đó dùng 'anh'. Ở job completed đổi lại ô đó: PUT trả stale_segments 5, approve chạy retranslate 5 câu, số dư không đổi. | GET /api/v1/jobs/{job_id}/address-matrix — PUT /api/v1/jobs/{job_id}/address-matrix — POST /api/v1/jobs/{job_id}/address-matrix/approve — GET /api/v1/jobs/{job_id}/events |
| F74 | Gợi ý xưng hô tự động — Sau khi xác nhận nhân vật, mô hình dịch đọc lời gốc để đoán người nghe, quan hệ giữa các nhân vật và gợi ý từ gọi, từ tự xưng cho ma trận. Bản dịch dùng ma trận đã duyệt; câu sai xưng hô được gắn 'Cần kiểm tra'. — **Nghiệm thu:** Bấm Tiếp tục ở Thông tin nhân vật của job_7k2m9qxa: task address_suggest xong, GET address-matrix trả status ready, mỗi ô có suggested_term và line_count bằng số câu có addressee tương ứng. Sau translate, một câu Nhân vật 2 nói với Lão Trương mà không dùng 'ông' có cờ address_mismatch và nhãn Cần kiểm tra. Từ GĐ2, chạy bộ test dịch có nhãn người nghe: báo cáo ghi hai số Độ đúng người nghe và Tỉ lệ câu dùng đúng xưng hô. | POST /api/v1/jobs/{job_id}/speakers/confirm — GET /api/v1/jobs/{job_id}/address-matrix — GET /api/v1/tasks/{task_id} — GET /api/v1/jobs/{job_id}/events |

Xem và tải kết quả

| ID | Chức năng | Endpoint |
|---|---|---|
| F26 | Xem video kết quả — Trang Xem và tải về (bước 4) có trình phát video lồng tiếng với phụ đề song ngữ, nút phát, tua và tắt tiếng; chỉ hiện bản mới nhất. Khi có câu sửa sau lúc tạo video, banner nhắc tạo lại video (F13). — **Nghiệm thu:** Mở /jobs/job_7k2m9qxa/result: video lồng tiếng phát được; tua tới 83.42 thì khung hiện '你怎么现在才来？' và 'Sao giờ anh mới tới?' tới 86.10; bấm Lùi 5 giây thì về 78.42. Trang không có chip bản hay thẻ chất lượng. Sửa seg_00012 ở Duyệt phụ đề rồi quay lại: banner Video chưa có câu bạn vừa sửa hiện ra. | GET /api/v1/jobs/{job_id}/outputs — GET /api/v1/jobs/{job_id}/outputs/{kind} (kind=video\|vtt) |
| F27 | Tải video MP4 — Khối 'Tải về' có một mục 'Video lồng tiếng Việt' ghi tên file, dung lượng và nút 'Tải video MP4'. Web không có nút tải phụ đề, stem hay ZIP. — **Nghiệm thu:** Ở job_7k2m9qxa completed, bấm Tải video MP4: nhận file phim_mau_01_vi.mp4 phát được. GET /api/v1/jobs/job_7k2m9qxa/outputs/vtt có dòng '00:01:23.420 --> 00:01:26.100' và 'Sao giờ anh mới tới?'. GET outputs/zip: 404 INVALID_OUTPUT_KIND. | GET /api/v1/jobs/{job_id}/outputs — GET /api/v1/jobs/{job_id}/outputs/{kind} (kind=video\|vtt) |
| F28 | Tải stem audio qua API — Tải qua API stem giọng nói, nhạc nền và audio lồng tiếng hoàn chỉnh dạng WAV để kiểm tra chất lượng tách và trộn cho chương đánh giá. Trang Xem và tải về không có nút tải stem. | GET /api/v1/jobs/{job_id}/outputs — GET /api/v1/jobs/{job_id}/outputs/{kind} (kind=vocals\|background\|dubbed_audio) |

Quản lý job

| ID | Chức năng | Endpoint |
|---|---|---|
| F30 | Dự án của tôi — Trang Dự án của tôi liệt kê video của tài khoản dạng lưới hoặc danh sách, có tìm, lọc theo trạng thái, sắp xếp và phân trang. Mỗi video ghi trạng thái bằng lời, credit, ngày tạo và các thao tác như xem, duyệt, lồng lại, xoá. — **Nghiệm thu:** Minh Anh có 9 video: ô Lọc ghi Tất cả (9), Đã xong (4), Gặp sự cố (1), Đã huỷ (2); chọn Gặp sự cố thì còn Trailer mới ghi 'Đã hoàn 5 credit'; gõ 'phim mau' ra Phim mẫu 01 (18 credit), Phim mẫu 02 và Phim mẫu 03 (Ví dụ có sẵn). Bấm Danh sách: cùng video hiện dạng bảng. Bấm nút '+': mở /jobs/new. Tài khoản khác không thấy video nào của Minh Anh. | GET /api/v1/jobs?page=&page_size=&status=&q=&sort= |
| F72 | Trang chủ người dùng — Trang chủ (/home) mở sau khi đăng nhập, có lời chào, nút 'Lồng tiếng video mới', số dư credit, số video đang xử lý và đã xong, thẻ thống kê và 4 dự án gần đây. Tài khoản chưa có video thấy hộp chào kèm 10 credit tặng. — **Nghiệm thu:** Minh Anh (12 credit, 1 video đang xử lý, 4 video đã xong) đăng nhập: trang mở /home với 'Chào Minh Anh', ô Số dư 12 credit, Đang xử lý 1 video, Đã xong 4 video; Dự án gần đây có Clip tiếng Anh 03, Phim mẫu 01, Phỏng vấn tiếng Anh, Trailer mới. Bấm Mở ở Phỏng vấn tiếng Anh (Chờ bạn duyệt): mở Thông tin nhân vật của video đó. Bấm Lồng tiếng video mới: mở /jobs/new. Tài khoản vừa đăng ký: chỉ có ô Số dư 10 credit và hộp 'Lồng tiếng video đầu tiên của bạn'. | GET /api/v1/me/dashboard |
| F77 | Thống kê ở Trang chủ — Trang chủ có hai thẻ thống kê: biểu đồ credit đã dùng 10 ngày qua kèm số credit đang giữ tạm, và số dự án theo từng trạng thái. Mỗi thẻ có liên kết tới lịch sử credit hoặc Dự án của tôi. — **Nghiệm thu:** Với dữ liệu seed của Minh Anh: thẻ Credit đã dùng 10 ngày qua ghi 23 credit, các cột 05/10, 07/10, 08/10 mỗi cột 6, cộng 10 cột ra đúng 23 bằng số Đã dùng ở trang Credit; dòng giữ tạm ghi 5 credit cho 2 video. Thẻ Dự án theo trạng thái ghi 9 dự án: Đã xong 4 (44%), Đang xử lý 1, Chờ bạn duyệt 1, Gặp sự cố 1, Đã huỷ 2 (22%). | GET /api/v1/me/dashboard |
| F31 | Huỷ job — Nút 'Huỷ tải lên' hoặc 'Huỷ lồng tiếng' mở hộp xác nhận ghi điều sẽ xảy ra. Video huỷ được hoàn credit đang giữ, phần đã sửa được giữ lại và nút chính đổi thành 'Lồng tiếng tiếp'. — **Nghiệm thu:** Huỷ một video đang ở khâu asr: nhận 202, trong 5 giây thành cancelled, asr về pending, separate vẫn done, trang ghi Đã hoàn 6 credit. Huỷ lần nữa: 409 JOB_NOT_CANCELLABLE. Lịch sử có dòng hoàn 6 credit và chip trở về như trước khi tạo video. | POST /api/v1/jobs/{job_id}/cancel |
| F32 | Chạy lại job từ khâu lỗi — Video gặp sự cố hoặc đã huỷ có nút 'Lồng lại' hoặc 'Lồng tiếng tiếp' để chạy tiếp từ bước dở, giữ kết quả các bước đã xong. Hộp xác nhận ghi làm tiếp từ đâu, phần được giữ và chi phí. — **Nghiệm thu:** Trailer mới (4:30) failed ở tts với TTS_FAILED: bấm Lồng lại, nhận 202 với from_stage tts và reset_stages ['tts','mix'], job về queued. Minh Anh có 12 credit (5 đã được hoàn): sau khi bấm chip còn 7 và lịch sử có dòng giữ tạm mới cho Trailer mới. | POST /api/v1/jobs/{job_id}/rerun |
| F45 | Lồng lại bằng giọng khác — Khi lồng giọng gặp sự cố, thẻ sự cố có 'Lồng lại bằng giọng khác' để chọn bộ giọng khác rồi sinh lại mọi câu, phụ đề đã duyệt giữ nguyên. Bản mới thay bản hiện tại khi xong; phí theo cài đặt, mặc định tính như lồng mới. — **Nghiệm thu:** Phim mẫu 01 lồng bằng f5tts_vi gặp sự cố ở Nhân vật 3: thẻ ghi 6 credit đã được hoàn lại. Mở Lồng lại bằng giọng khác, chọn Giọng đọc chuẩn rồi bấm Lồng lại: rerun trả 202 với reset_stages ['tts','mix'] và options.tts.adapter mms_tts_vie, lịch sử có dòng giữ tạm 6 credit; khi xong trang Xem và tải về chỉ có một video, GET outputs liệt kê bản mới nhất và GET metrics?run_no= của bản cũ vẫn trả số đo. Giọng mới của nhóm không bấm được. | GET /api/v1/system/capabilities — POST /api/v1/jobs/{job_id}/rerun — GET /api/v1/jobs/{job_id}/outputs |
| F33 | Xoá job — Nút xoá mở hộp xác nhận ghi những gì bị xoá vĩnh viễn và số credit được hoàn. Video đang xử lý phải huỷ trước, video mẫu không xoá được. | DELETE /api/v1/jobs/{job_id} |

Đánh giá

| ID | Chức năng | Endpoint |
|---|---|---|
| F35 | Chỉ số chất lượng của từng lần chạy — Giao diện người dùng không có trang hay thẻ chất lượng. Backend vẫn lưu số đo của từng lần chạy (sai lệch thời lượng, độ to, thời gian xử lý, UTMOS…) cho chương đánh giá và khu quản trị, xem qua API. | GET /api/v1/jobs/{job_id}/metrics?run_no= |
| F36 | Bộ bài nghe MOS — Bộ bài nghe MOS được tạo bằng script: 'Bộ chính v1' gồm 30 câu × 6 giọng, xếp theo hình vuông Latin để mỗi người nghe 30 đoạn. Trang /admin/eval liệt kê các bộ và cho chia sẻ link khảo sát. — **Nghiệm thu:** Chạy build_mos_set cho set_4m8q2x7c: /data/eval/mos/set_4m8q2x7c/ có 180 đoạn; /admin/eval ghi Bộ chính v1 · 30 câu thoại · 6 giọng và 14 người đã tham gia, cần thêm 6 người để đủ mức tối thiểu 20. Bấm Sao chép link: nhận link /eval/set_4m8q2x7c. Bộ thử nghiệm ghi Đã đóng và không có link chia sẻ. | GET /api/v1/eval/mos/sets |
| F37 | Trang chấm MOS ẩn danh — Người nghe mở link chấm MOS không cần đăng nhập, qua 4 bước: Bắt đầu, Kiểm tra tai nghe, Nghe và trả lời, Hoàn tất. Mỗi câu chấm 1–5 về độ tự nhiên, giống giọng gốc, khớp khẩu hình mà không biết hệ thống nào sinh ra; bỏ dở thì làm tiếp được. — **Nghiệm thu:** Mở /eval/set_4m8q2x7c trong cửa sổ ẩn danh, nhập biệt danh 'Hội đồng 1', qua kiểm tra tai nghe: trang ghi Câu 1/30. Chấm 7 câu rồi đóng trang, mở lại: trang mời Làm tiếp từ câu 8. Câu không kèm đoạn phim chỉ có 2 câu hỏi. Chấm hết 30 câu: màn Hoàn tất ghi Đã trả lời 30/30 câu và mã dạng XXXX-XXXX. | POST /api/v1/eval/mos/sessions — GET /api/v1/eval/mos/sessions/{session_id} — POST /api/v1/eval/mos/sessions/{session_id}/ratings — GET /api/v1/eval/mos/items/{item_id}/audio?session= |
| F38 | Kết quả MOS và xuất CSV — Tab Kết quả trên /admin/eval hiện điểm trung bình 1–5 của 6 giọng theo từng câu hỏi, ghi 'chưa đủ chắc' khi khoảng tin cậy chồng nhau, và cho tải CSV. Quản trị viên xoá được lượt chấm khi người nghe gửi mã xin rút. — **Nghiệm thu:** Với dữ liệu seed: Kết quả ghi 14 người, 420 lượt chấm, mỗi giọng 70 lượt; Tải kết quả (CSV) cho file có 6 dòng giọng và 3 cột điểm. Xoá lượt 5Q8W-2E3R: API trả 204, số người còn 13 và số lượt còn 390; mở lại link trên máy người đó thì trang báo Không tìm thấy phần bạn làm dở. | GET /api/v1/eval/mos/results?set_id=&format=json\|csv — DELETE /api/v1/admin/eval/mos/responses/{response_code} |

Hệ thống và đăng nhập

| ID | Chức năng | Endpoint |
|---|---|---|
| F39 | Kiểm tra sức khoẻ dịch vụ — Web kiểm tra sức khoẻ dịch vụ định kỳ nhưng chỉ báo khi có vấn đề, bằng banner 'Hệ thống đang chậm…' ở Dự án của tôi. Tên thành phần và lỗi cụ thể chỉ hiện ở /admin/system. — **Nghiệm thu:** Dừng worker GPU: trong 45 giây Dự án của tôi của Minh Anh hiện banner Hệ thống đang chậm (không có chữ worker hay GPU), /admin/system ghi Máy xử lý mất kết nối; /api/v1/health/live vẫn 200. Bật lại: banner tự tắt. Khi hệ thống bình thường, không trang người dùng nào có chữ 'Hệ thống sẵn sàng'. | GET /api/v1/health — GET /api/v1/health/live |
| F40 | Trang thông tin hệ thống — Trang /admin/system có các tab Tổng quan, Máy xử lý, Hàng chờ, Bộ giọng và công cụ, Lưu trữ, ghi tình trạng bằng lời có màu. Trang tự làm mới mỗi 5 giây; tên kỹ thuật nằm trong Chi tiết kỹ thuật. | GET /api/v1/system/status — GET /api/v1/system/capabilities |
| F41 | Tài khoản và đăng nhập bằng email — Tài khoản đăng nhập bằng email và mật khẩu riêng, thay cho mật khẩu quản trị chung; mỗi tài khoản có vai trò user hoặc admin. Form /login có Quên mật khẩu, Ghi nhớ 7 ngày và liên kết tạo tài khoản; sai 3 lần phải chờ, đúng thì vào Trang chủ. — **Nghiệm thu:** Mở /jobs khi chưa đăng nhập: GET /api/v1/auth/me trả 401, trang chuyển sang /login. Sai mật khẩu: form báo 'Email hoặc mật khẩu chưa đúng', API trả 401 INVALID_CREDENTIALS, trang không hiện mã lỗi; sai lần thứ ba: 429 RATE_LIMITED, nút Đăng nhập khoá 1 phút. Đúng, có ghi nhớ: cookie HttpOnly có Max-Age 604800, vào Trang chủ, chip tên Minh Anh; không ghi nhớ: cookie không có Max-Age. curl GET /api/v1/jobs với X-API-Key đúng: 200, không header: 401. GET /api/v1/health vẫn 200. | POST /api/v1/auth/login — POST /api/v1/auth/logout — GET /api/v1/auth/me |
| F42 | Dọn dẹp dung lượng — Quản trị viên dọn video cũ hơn 14, 30 hoặc 60 ngày ở tab Lưu trữ, chạy thử để xem dung lượng sẽ giải phóng rồi mới xác nhận. Dọn thường vẫn cho sửa và tạo lại video; Dọn sâu chỉ còn xem và tải, không hoàn tác được. | POST /api/v1/system/cleanup |
| F71 | Trang giới thiệu công khai — Trang / công khai giới thiệu hệ thống lồng tiếng Việt cho phim tiếng Anh và tiếng Trung, có nút Dùng thử, 6 thẻ chức năng và video demo 3 phim mẫu chuyển được tiếng Việt và tiếng gốc. Không có bảng giá; người đã đăng nhập bấm Dùng thử thì vào Trang chủ. — **Nghiệm thu:** Mở / trong cửa sổ ẩn danh: trang hiện đủ các phần, không có request nào cần đăng nhập. Chọn phim mẫu thứ hai, bấm phát rồi bấm Tiếng gốc: đoạn tiếp tục từ cùng giây, phụ đề đổi theo. Trang không có phần Bảng giá. Bấm Dùng thử: tới /login. | Không gọi API (trang tĩnh) |

Tài khoản và credit

| ID | Chức năng | Endpoint |
|---|---|---|
| F48 | Tạo tài khoản và nhận 10 credit — Người mới tạo tài khoản bằng tên, email và mật khẩu, được đăng nhập luôn và tặng 10 credit (chỉnh được trong cài đặt giá). Email trùng thì form báo và gợi ý đăng nhập; web không tạo được tài khoản quản trị. — **Nghiệm thu:** Đăng ký Minh Anh, minhanh@example.com, mật khẩu 8 ký tự: nhận 201, trang chuyển sang Trang chủ, chip số dư ghi '10', lịch sử có '+10 Tặng khi đăng ký'. Đăng ký lại bằng MinhAnh@Example.com: form báo 'Email này đã có tài khoản.' (API trả 409 EMAIL_TAKEN). Mật khẩu 6 ký tự: form báo 'Mật khẩu cần ít nhất 8 ký tự.' (422 WEAK_PASSWORD). Chưa đánh dấu đồng ý: nút Tạo tài khoản báo 'Bạn cần đồng ý với điều khoản.' | POST /api/v1/auth/register — GET /api/v1/billing/packs |
| F49 | Video và giọng đọc riêng của từng tài khoản — Mỗi video và giọng tự thêm thuộc về một tài khoản; người dùng chỉ thấy video của mình, video người khác coi như không tồn tại. Giọng có sẵn dùng chung; quản trị viên chỉ xem video người khác ở khu quản trị. — **Nghiệm thu:** Đăng nhập tài khoản khác Minh Anh: Dự án của tôi không có Phim mẫu 01; mở /jobs/job_4n8w2c5r thì trang báo 'Không tìm thấy video này' và API trả 404 JOB_NOT_FOUND. Giọng đọc có 'Nữ miền Bắc trầm' của hệ thống nhưng không có giọng Minh Anh tự thêm; sửa giọng hệ thống trả 403 FORBIDDEN. | GET /api/v1/jobs?page=&page_size=&status=&q= — GET /api/v1/jobs/{job_id} — GET /api/v1/voices |
| F50 | Sổ credit: giữ tạm, trừ và hoàn tự động — Sổ credit tính phí theo phút video: giữ tạm khi bắt đầu lồng, trừ khi video xong và tự hoàn khi gặp sự cố hoặc bị huỷ. Thiếu credit thì không tạo được video; sửa phụ đề, dịch giúp, nghe thử và các thao tác nhỏ đều miễn phí. — **Nghiệm thu:** Minh Anh có 12 credit tạo video 6 credit: nhận 201, chip còn 6, lịch sử có dòng −6 ghi Đang giữ tạm; xong thì ghi Đã trừ và số dư vẫn 6. Tạo thêm video 6 credit rồi huỷ: có dòng hoàn 6 credit, số dư về 6. Hai yêu cầu 6 credit cùng lúc khi số dư 6: một nhận 201, một nhận 402 INSUFFICIENT_CREDITS, số dư không âm. Sửa một câu rồi Tạo lại video: số dư không đổi. python -m app.billing.reconcile --check báo khớp. | POST /api/v1/jobs — POST /api/v1/jobs/{job_id}/rerun — POST /api/v1/jobs/{job_id}/cancel — DELETE /api/v1/jobs/{job_id} — GET /api/v1/credits/balance |
| F51 | Báo chi phí và chặn khi thiếu credit — Thiếu credit thì video không được tạo; trang báo cần bao nhiêu, đang có bao nhiêu và có nút Nạp thêm credit. Các thao tác lồng lại ghi rõ chi phí, còn tạo lại sau khi sửa ghi Miễn phí. — **Nghiệm thu:** Lê Thu Hà có 2 credit tạo video với phim_mau_01.mp4: API trả 402 INSUFFICIENT_CREDITS với details required 6, balance 2, shortfall 4; trang báo Video dài 5:12 cần 6 credit, bạn đang có 2 credit kèm Nạp thêm credit, Dự án của tôi không có video mới. Mua Gói Dùng thử rồi bấm Bắt đầu lồng tiếng lại: nhận 201. Ở Dự án của tôi, menu của Trailer mới ghi Lồng lại · 5 credit. | GET /api/v1/credits/estimate?duration=&job_id=&from_stage=&tts_adapter=&duration_mode= — POST /api/v1/jobs — POST /api/v1/jobs/{job_id}/rerun |
| F52 | Báo hoàn credit khi video gặp sự cố hoặc bị huỷ — Khi video gặp sự cố hoặc bị huỷ, credit giữ tạm được hoàn tự động. Trang Tiến độ, Dự án của tôi và Lịch sử đều báo số credit đã hoàn, số dư đổi ngay, người dùng không phải làm gì. — **Nghiệm thu:** Trailer mới (4:30, 5 credit) gặp sự cố ở bước lồng giọng: thẻ ghi Đã hoàn 5 credit, chip tăng 5 trong vài giây không tải lại trang, lịch sử có dòng Hoàn credit “Trailer mới” gặp sự cố. Bấm Lồng lại: hộp ghi giữ tạm 5 credit và sau khi bấm 5 credit được giữ tạm lại. | GET /api/v1/jobs/{job_id}/events — GET /api/v1/jobs/{job_id} — GET /api/v1/credits/balance |
| F53 | Số dư và lịch sử credit — Thanh trên luôn có chip số dư dẫn tới trang Credit. Trang này cho thấy số dư dùng được, credit đang giữ tạm, cách tính credit và bảng lịch sử lọc theo Nạp, Sử dụng, Hoàn; số dư thấp thì có banner nhắc nạp. — **Nghiệm thu:** Với dữ liệu seed của Minh Anh: chip và thẻ Số dư ghi 12, công thức ghi 40 đã nạp (gồm 10 tặng khi đăng ký) − 23 đã dùng − 5 đang giữ tạm = 12; lịch sử có dòng Phỏng vấn tiếng Anh ghi Đang giữ tạm, chờ bạn duyệt phụ đề và ba dòng của Phim mẫu 01 (Bản 1, Bản 2, Bản 3). Lọc Hoàn: chỉ còn các dòng hoàn credit. | GET /api/v1/credits/balance — GET /api/v1/credits/ledger?category=&from=&to=&page= |
| F54 | Mua gói credit với thanh toán thử — Người dùng chọn một trong ba gói credit, chọn cách thanh toán rồi thanh toán thử với mã QR minh hoạ, không có tiền thật. Thành công thì credit được cộng ngay và tải được hoá đơn; thất bại thì thử lại hoặc đổi cách thanh toán. — **Nghiệm thu:** Minh Anh có 12 credit chọn Gói Phổ biến, Quét mã QR ngân hàng, bấm Tôi đã thanh toán: màn Đã cộng 100 credit, chip 112, lịch sử có '+100 Mua Gói Phổ biến'. Gửi lại xác nhận cho ord_3x7m2k9q: số dư vẫn 112. Để đơn chờ quá 15 phút: đơn thành Hết hạn, bấm Tôi đã thanh toán thì trang báo Thanh toán chưa thành công, số dư không đổi. | GET /api/v1/billing/packs — POST /api/v1/billing/orders — GET /api/v1/billing/orders/{order_id} — POST /api/v1/billing/orders/{order_id}/confirm |
| F55 | Hoá đơn mua credit — Mỗi lần nạp thành công có hoá đơn HTML in được hoặc lưu PDF, ghi người mua, gói, số credit và số tiền, kèm dòng nói rõ đây là hoá đơn minh hoạ. Mở từ màn thành công, lịch sử credit hoặc chi tiết giao dịch ở khu quản trị. — **Nghiệm thu:** Ở dòng '+30 Mua Gói Dùng thử' bấm Tải hoá đơn: trang báo đã tải hoá đơn HĐ-… về máy, hoá đơn ghi Minh Anh, minhanh@example.com, 30 credit, 99.000đ, Quét mã QR ngân hàng và dòng thanh toán thử. Tài khoản khác mở ord_8c4v6b2n: 404 ORDER_NOT_FOUND. | GET /api/v1/billing/orders/{order_id}/invoice?format=json\|html |
| F57 | Xác minh email — Sau khi đăng ký, người dùng nhận thư có liên kết xác minh hạn 24 giờ. Khi bật, 10 credit tặng chỉ được cộng sau khi xác minh để chặn tài khoản ảo; máy demo dùng hộp thư thử cục bộ. — **Nghiệm thu:** Bấm liên kết trong hộp thư thử: chip số dư thành 10. Bấm lại liên kết đã dùng: trang báo liên kết hết hạn (410 TOKEN_INVALID). | POST /api/v1/auth/verify-email — POST /api/v1/auth/verify-email/resend |
| F58 | Đặt lại mật khẩu qua email — Người quên mật khẩu nhập email để nhận link đặt lại, dùng một lần trong 30 phút; đặt lại xong các phiên cũ hết hiệu lực. Mật khẩu quản trị không đặt lại qua email mà đặt bằng script. — **Nghiệm thu:** Gửi yêu cầu cho email không tồn tại: vẫn nhận 202 với cùng câu. Bấm Gửi lại link rồi dùng link đầu: 410 TOKEN_INVALID. Dùng link mới lần hai: 410 TOKEN_INVALID. Link quá 30 phút: 410 TOKEN_INVALID. | POST /api/v1/auth/password-reset/request — POST /api/v1/auth/password-reset/confirm |
| F59 | Thanh toán qua cổng sandbox — Thêm cổng thanh toán sandbox: người dùng sang trang sandbox, credit chỉ được cộng khi nhận xác nhận hợp lệ và không bao giờ cộng hai lần. Chỉ bật khi cấu hình, mặc định vẫn là thanh toán thử, không thu tiền thật. — **Nghiệm thu:** Gửi cùng một webhook thành công hai lần: số dư chỉ tăng một lần. Webhook sai chữ ký: 401 WEBHOOK_SIGNATURE_INVALID, đơn vẫn Đang chờ. | POST /api/v1/billing/orders — POST /api/v1/billing/webhook |

Khu quản trị

| ID | Chức năng | Endpoint |
|---|---|---|
| F60 | Đăng nhập quản trị và khung khu quản trị riêng — Khu quản trị /admin có trang đăng nhập và khung riêng, thanh bên gồm Tổng quan, Người dùng, Credit và giao dịch, Khảo sát chất lượng, Hệ thống. Đăng nhập cần email, mật khẩu và mã 6 số, chỉ tài khoản admin vào được; giao diện người dùng không có liên kết vào đây. — **Nghiệm thu:** Ở /admin/login nhập minhanh@example.com đúng mật khẩu: trang báo 'Email này là tài khoản người dùng, chưa có quyền vào khu quản trị.' Nhập quantri@example.com, mật khẩu và mã đúng: vào /admin với thanh bên Quản trị, cookie admin_session có Max-Age 28800 và SameSite=Strict. Gọi GET /api/v1/admin/users bằng phiên của Minh Anh: 403 FORBIDDEN; không có phiên: 401. Mở /admin/users khi chưa đăng nhập quản trị: chuyển sang /admin/login. Không trang người dùng nào có liên kết Quản trị hay Khảo sát. | POST /api/v1/admin/auth/login — POST /api/v1/admin/auth/logout — GET /api/v1/admin/auth/me |
| F61 | Danh sách và hồ sơ người dùng — Quản trị viên xem danh sách người dùng kèm số liệu tổng, tìm theo tên hoặc email, lọc theo trạng thái và sắp xếp. Hồ sơ từng người có số dư, điều chỉnh credit, lịch sử credit, trạng thái tài khoản và video gần đây ở chế độ chỉ xem. — **Nghiệm thu:** Gõ 'minh': dòng đầu là Minh Anh, minhanh@example.com, 12 credit (giữ tạm 5), 9 video, Hoạt động. Mở chi tiết: Chi tiết kỹ thuật ghi user_id usr_4k8m2q7x; lịch sử giống trang Credit của Minh Anh, cộng lại đúng 12; Video gần đây có Phim mẫu 01 (Đã xong, 18 credit · 3 bản) và Trailer mới (Gặp sự cố, Đã hoàn 5 credit), không có nút sửa. | GET /api/v1/admin/users?q=&status=&sort=&page= — GET /api/v1/admin/users/{user_id} — GET /api/v1/admin/users/{user_id}/ledger?page= — GET /api/v1/admin/jobs?user_id=&status=&page= |
| F62 | Điều chỉnh credit có lý do — Quản trị viên cộng hoặc trừ credit cho người dùng, tối đa 500 mỗi lần, bắt buộc ghi lý do và xem lại số dư trước khi lưu. Người dùng thấy dòng điều chỉnh kèm lý do; không trừ quá số dư và không điều chỉnh tài khoản quản trị. — **Nghiệm thu:** Cộng 5 credit cho Minh Anh với lý do 'Bù cho video gặp sự cố', Xem lại trước khi lưu rồi Lưu điều chỉnh: trang báo 'Đã cộng 5 credit cho Minh Anh. Số dư mới: 17 credit.', lịch sử của Minh Anh có '+5' kèm lý do. Lý do 9 ký tự: nút Xem lại trước khi lưu báo lý do hơi ngắn, API trả 400 VALIDATION_ERROR. Nhập 600: form báo mỗi lần chỉ điều chỉnh tối đa 500 credit, API trả 400 VALIDATION_ERROR. Trừ 50 khi số dư 17: 422 ADJUSTMENT_EXCEEDS_BALANCE, số dư không đổi. | POST /api/v1/admin/users/{user_id}/credits |
| F63 | Khoá và mở khoá tài khoản — Quản trị viên khoá tài khoản kèm lý do bắt buộc: người đó bị đăng xuất, không đăng nhập hay lồng tiếng được nữa, nhưng video đang chạy và số dư giữ nguyên. Mở khoá cần xác nhận; không khoá được tài khoản quản trị và tài khoản hệ thống. — **Nghiệm thu:** Khoá Minh Anh với lý do 'Kiểm tra giao dịch bất thường': bảng ghi Đã khoá; trình duyệt của Minh Anh bị chuyển về /login ở lần gọi kế tiếp, đăng nhập lại thấy 'Tài khoản đang tạm khoá'; số dư vẫn 12. Mở khoá: đăng nhập được. Khoá quantri@example.com: 403 FORBIDDEN. | POST /api/v1/admin/users/{user_id}/lock — POST /api/v1/admin/users/{user_id}/unlock |
| F64 | Chuyển Khảo sát chất lượng và Hệ thống vào khu quản trị — Trang quản lý khảo sát và trang hệ thống chuyển sang /admin/eval và /admin/system, chỉ quản trị viên dùng được. Đường cũ tự chuyển sang đường mới; trang chấm khảo sát công khai giữ nguyên. — **Nghiệm thu:** Phiên của Minh Anh gọi GET /api/v1/eval/mos/sets và GET /api/v1/system/status: 403 FORBIDDEN; GET /api/v1/system/capabilities vẫn 200. Quản trị viên mở /system: tới /admin/system. Mở /eval/set_4m8q2x7c trong cửa sổ ẩn danh: chấm được không cần đăng nhập. | GET /api/v1/eval/mos/sets — GET /api/v1/eval/mos/results?set_id=&format=json\|csv — GET /api/v1/system/status — POST /api/v1/system/cleanup — GET /api/v1/system/capabilities |
| F65 | Tổng quan quản trị — Trang /admin giúp quản trị viên nắm nhanh tình hình: người dùng, video hôm nay, credit đã dùng, doanh thu tháng, video gặp sự cố và hàng chờ xử lý. Có biểu đồ credit theo ngày, lối tắt, giao dịch cần chú ý và sự cố cần xem. — **Nghiệm thu:** Với dữ liệu seed: Người dùng 248 (+31 người mới tuần này), Video hôm nay 42, Credit đã dùng tháng này 3.120, Doanh thu tháng 10 8.640.000đ với 60 giao dịch thành công, Video gặp sự cố 24 giờ qua 2. Cộng các khoản đã chốt tháng 10 trong sổ ra đúng 3.120; bấm Xem ở Hệ thống ở một sự cố thì mở /admin/system. | GET /api/v1/admin/stats?range= |
| F66 | Gói credit và cài đặt giá — Quản trị viên sửa bảng giá (credit mỗi phút, credit tặng, giá lồng lại, hạn dùng, tự hoàn credit) và xem trước người dùng sẽ trả bao nhiêu; giá mới chỉ áp cho video bắt đầu sau khi lưu. Tab Gói credit cho thêm, sửa hoặc ngừng bán gói, không xoá được. — **Nghiệm thu:** Ngừng bán Gói Lớn: trang Credit của Minh Anh chỉ còn hai gói, hoá đơn cũ vẫn ghi 99.000đ. Đổi credit mỗi phút thành 2: Phim mẫu 01 tạo sau đó giữ 12 credit, video đang giữ 6 vẫn chốt 6. Nhập 25 credit mỗi phút: form báo 'Bạn nhập một số nguyên từ 1 đến 20.', không lưu được. Tắt cả ba gói: form báo cần ít nhất một gói đang bán. | GET /api/v1/admin/billing/settings — PUT /api/v1/admin/billing/settings — GET /api/v1/admin/billing/packs — POST /api/v1/admin/billing/packs — PATCH /api/v1/admin/billing/packs/{pack_id} |
| F67 | Giao dịch và xuất CSV — Quản trị viên xem doanh thu, tỷ lệ thành công và danh sách giao dịch có lọc, tìm và xuất CSV. Chi tiết giao dịch có tải hoá đơn, kiểm tra lại thanh toán và hoàn tiền; hoàn tiền thu lại phần credit còn lại, không hoàn tác được. — **Nghiệm thu:** Tab Tổng quan tháng 10 ghi 66 giao dịch (60 thành công, 3 thất bại, 1 đang chờ, 2 đã hoàn tiền), doanh thu 8.640.000đ, tỷ lệ thành công 91%. Lọc Thành công rồi Xuất file CSV: Excel đọc đúng tiếng Việt, có dòng Minh Anh, Gói Dùng thử, 99000, Thành công. Hoàn tiền một đơn Gói Dùng thử của người còn đủ credit: không có ô lý do, số dư người đó giảm 30, đơn ghi Đã hoàn tiền, doanh thu tháng 10 giảm 99.000đ. | GET /api/v1/admin/billing/transactions?status=&method=&pack=&q=&page=&format=json\|csv — POST /api/v1/admin/billing/transactions/{order_id}/refund |
| F68 | Xác thực hai lớp cho quản trị viên — Mọi tài khoản quản trị bắt buộc nhập mã 6 số từ ứng dụng xác thực khi đăng nhập; bật và thiết lập lại bằng script. Mã sai cũng tính vào giới hạn 3 lần sai liên tiếp. — **Nghiệm thu:** Không nhập mã: 401 TOTP_REQUIRED, form báo nhập mã 6 số. Nhập sai hoặc mã đã quá chu kỳ: 401 TOTP_INVALID, form báo 'Mã xác thực chưa đúng hoặc đã hết hạn'. Tài khoản admin chưa bật TOTP: không vào được khu quản trị cho tới khi chạy script. | POST /api/v1/admin/auth/login |

### Màn hình

| Đường dẫn | Màn hình |
|---|---|
| Khu người dùng |  |
| /login | Đăng nhập và tạo tài khoản — Đăng nhập, quên mật khẩu và tạo tài khoản dùng chung một thẻ có logo và câu giới thiệu ngắn. Sai mật khẩu báo câu chung, sai 3 lần phải chờ 1 phút; tạo tài khoản được tặng 10 credit, xong vào Trang chủ (F41, F48, F58). |
| /home | Trang chủ — Trang đầu tiên sau đăng nhập, có lời chào, nút Lồng tiếng video mới, số dư, số video đang xử lý và đã xong. Kèm biểu đồ credit 10 ngày, dự án theo trạng thái và 4 dự án gần đây; tài khoản mới thấy lời mời lồng video đầu tiên. |
| /jobs | Dự án của tôi — Danh sách video của tài khoản dạng lưới hoặc bảng, tìm theo tên, lọc theo trạng thái và sắp xếp. Mỗi video có trạng thái bằng lời, credit và các thao tác như tải về, duyệt phụ đề, lồng lại, huỷ hoặc xoá; chưa có video thì thấy hướng dẫn 3 bước. |
| /jobs/new — /jobs/:jobId | Tải lên và xử lý — Một trang để tải video lên, chọn ngôn ngữ và theo dõi tiến độ 5 mục với phần trăm và thời gian còn lại. Xong thì tự chuyển sang Thông tin nhân vật; gặp sự cố thì báo bằng lời, ghi credit đã hoàn và gợi ý cách lồng lại. |
| /jobs/:jobId/speakers | Thông tin nhân vật — Bước 1: mỗi nhân vật một tab để đặt tên, nghe giọng gốc, chọn giọng Việt (khuyên dùng giữ giọng gốc, hoặc chọn giọng có sẵn) và nghe thử câu. Bấm Tiếp tục để sang Ma trận xưng hô; nhân vật nào thiếu giọng thì được chỉ ra. |
| /jobs/:jobId/address | Ma trận xưng hô — Bước 2: bảng cho biết mỗi nhân vật gọi người khác là gì, hàng là người nói, cột là người nghe, đường chéo là cách tự xưng. Người dùng sửa từ gọi hoặc về gợi ý, rồi bấm Tiếp tục để dịch phụ đề. |
| /jobs/:jobId/editor | Duyệt phụ đề — Bước 3: sửa phụ đề tiếng Việt bên cạnh trình phát và dòng thời gian theo từng nhân vật. Mỗi câu báo độ dài vừa hay quá dài, có rút gọn giúp, dịch giúp, nghe thử giọng Việt; bấm Tiếp tục để lồng tiếng. |
| /jobs/:jobId/result | Xem và tải về — Bước 4 Hoàn thành: xem video lồng tiếng có phụ đề song ngữ và tải file MP4. Sửa câu sau khi có video thì banner nhắc tạo lại; chỉ hiện bản mới nhất. |
| /voices | Giọng đọc — Trang quản lý giọng có sẵn và giọng của người dùng: nghe, tìm, đổi tên, xoá và nghe thử với câu tự nhập. Thêm giọng mới qua 3 bước với file mẫu 5–15 giây và xác nhận quyền dùng giọng. |
| /credits | Credit và thanh toán — Trang Credit có ba tab: Số dư cho thấy credit dùng được và đang giữ tạm, Nạp credit mua gói qua thanh toán thử, Lịch sử liệt kê giao dịch kèm hoá đơn. Có banner khi số dư sắp hết hoặc thanh toán chưa thành công (F50, F53–F55). |
| Khu quản trị (tách riêng) |  |
| /admin/login | Đăng nhập quản trị — Thẻ đăng nhập riêng cho khu quản trị, bắt buộc email, mật khẩu và mã xác thực 6 số; sai 3 lần thì tạm dừng 1 phút. Tài khoản người dùng bị từ chối; phiên quản trị kéo dài 8 giờ (F60, F68). |
| /admin | Tổng quan — Trang đầu khu quản trị trong khung sáng chung, cho thấy người dùng, video hôm nay, credit đã dùng, doanh thu tháng, sự cố và hàng chờ. Có biểu đồ credit theo ngày, lối tắt, giao dịch cần chú ý và sự cố cần xem (F60, F65). |
| /admin/users | Người dùng — Danh sách người dùng có số liệu tổng, tìm, lọc và sắp xếp; hồ sơ từng người có số dư, điều chỉnh credit kèm lý do, lịch sử credit, khoá hoặc mở khoá và video gần đây chỉ xem. Không có nhật ký quản trị (F61–F63). |
| /admin/billing | Credit và giao dịch — Trang Credit và giao dịch chạy ở chế độ thanh toán thử, gồm tab Tổng quan doanh thu, Giao dịch (lọc, xuất CSV, hoàn tiền), Bảng giá và Gói credit. Gói chỉ ngừng bán, không xoá (F66, F67). |
| /admin/eval | Khảo sát chất lượng — Trang quản lý khảo sát giọng lồng tiếng: xem các bộ khảo sát và số người tham gia, chia sẻ link, xem kết quả theo câu hỏi và tải CSV. Xoá được lượt trả lời theo mã người tham gia gửi (F36, F38, F64). |
| /admin/system | Hệ thống — Trang theo dõi tình trạng hệ thống: máy xử lý, hàng chờ, bộ giọng và công cụ, dung lượng lưu trữ, có tự làm mới. Tab Lưu trữ có Dọn video cũ, chạy thử rồi xác nhận, kèm tuỳ chọn Dọn sâu (F39, F40, F42, F64). |
| Trang công khai |  |
| / | Trang giới thiệu — Trang công khai giới thiệu lồng tiếng Việt cho phim tiếng Anh và tiếng Trung, có nút Dùng thử, 6 thẻ chức năng và video demo 3 phim mẫu chuyển tiếng Việt và tiếng gốc. Cuối trang mời dùng thử và tham gia khảo sát giọng (F71). |
| /eval/:setId | Khảo sát giọng lồng tiếng — Trang khảo sát công khai, ưu tiên điện thoại, qua 4 bước: bắt đầu, kiểm tra tai nghe, nghe 30 câu thoại và chấm 3 câu hỏi thang 1–5, hoàn tất. Làm dở thì làm tiếp được; cuối có mã lượt trả lời để xin rút lại (F37). |

### Luồng người dùng chính

Người dùng thao tác, job chờRẽ nhánhNhánh phụ, xong thì quay lại luồng chính

### Luồng 1: Lồng tiếng một video từ đầu đến cuối

[hình: Trang chủ: bấm Lồng tiếng video mới | Tải lên và xử lý: chọn video, ngôn ngữ trong | video | Bắt đầu lồng tiếng: tải file lên, giữ tạm 6 | credit | Tách lời khỏi nhạc, nhận dạng lời thoại, nhận | ra nhân vật | Thông tin nhân vật: đặt tên, chọn giọng, bấm | Tiếp tục | Hệ thống phân tích quan hệ, gợi ý cách xưng hô | Ma trận xưng hô: sửa từ gọi nếu cần, bấm Tiếp | tục | Dịch phụ đề theo ma trận, kiểm tra độ dài câu | Duyệt phụ đề: sửa câu, bấm Tiếp tục | Lồng giọng Việt, ghép nhạc nền, xuất MP4 | Xem và tải về video MP4; 6 credit chuyển Đã | trừ]

Job dừng ba lần chờ người dùng (ô viền màu): Thông tin nhân vật, Ma trận xưng hô, Duyệt phụ đề; giữa các lần dừng hệ thống tự chạy.

##### ▸ Chi tiết các bước và API

1. Đăng nhập bằng email và mật khẩu ở /login (POST /api/v1/auth/login), vào Trang chủ rồi bấm 'Lồng tiếng video mới': mở /jobs/new.
2. Kéo thả phim_mau_01.mp4 vào form 'Chọn video và cách lồng tiếng': trình duyệt chỉ đọc tên, dung lượng và độ dài. Giữ 'Ngôn ngữ trong video' Tự nhận biết, 'Ngôn ngữ lồng tiếng' Tiếng Việt; adapter TTS indextts2_vi, mức thời lượng 2 và tách người nói lấy theo mặc định của máy chủ.
3. Bấm Bắt đầu lồng tiếng: trang gửi file trong một request POST /api/v1/jobs dạng multipart kèm expected_credits 6, mục Tải video lên hiện phần trăm rồi Đang kiểm tra video. Server trả 201 với Location /api/v1/jobs/job_7k2m9qxa, giữ tạm 6 credit; cùng trang đổi URL thành /jobs/job_7k2m9qxa.
4. Trang mở SSE GET /api/v1/jobs/job_7k2m9qxa/events: các mục Tách lời khỏi nhạc nền, Nhận dạng lời thoại, Nhận ra nhân vật lần lượt Xong. diarize xong thì job.status awaiting_speakers, mục Thông tin nhân vật ghi Sẵn sàng, trang ghi 'Đang tự chuyển sang Thông tin nhân vật…' và sau 1,5 giây mở /jobs/job_7k2m9qxa/speakers.
5. Ở Thông tin nhân vật (GET /api/v1/jobs/job_7k2m9qxa/speakers): tab spk_0 nghe giọng gốc, đổi tên thành Lão Trương, giữ 'Giữ giọng gốc của nhân vật'; tab spk_1 chọn 'Giọng gốc theo từng câu'; tab spk_2 chọn 'Chọn một giọng có sẵn', bấm 'Thử nghe câu' (POST /api/v1/tts/preview) rồi chọn Nữ miền Bắc trầm. Bấm Tiếp tục: POST /api/v1/jobs/job_7k2m9qxa/speakers/confirm trả 202 kèm task address_suggest, hộp 'Đang chuẩn bị ma trận xưng hô' chạy 3 bước rồi mở /jobs/job_7k2m9qxa/address.
6. Ở Ma trận xưng hô (GET /api/v1/jobs/job_7k2m9qxa/address-matrix, status ready): Lão Trương gọi Nhân vật 2 là 'anh' (31 câu), Nhân vật 2 gọi Lão Trương là 'ông' (38 câu). Đổi ô Nhân vật 3 gọi Nhân vật 2 từ 'cậu' thành 'anh': PUT /api/v1/jobs/job_7k2m9qxa/address-matrix kèm version, ô hiện 'Về gợi ý'. Bấm Tiếp tục: POST /api/v1/jobs/job_7k2m9qxa/address-matrix/approve trả 202 với next_stage translate, hộp 'Đang dịch phụ đề' chạy 4 bước; translate xong job sang awaiting_review và trang mở /jobs/job_7k2m9qxa/editor.
7. Ở Duyệt phụ đề, trang tải hết câu bằng GET /api/v1/jobs/job_7k2m9qxa/segments; bấm seg_00012 thì video tua tới 83.42, sửa vi từ 'Sao giờ anh mới tới?' thành 'Sao giờ này anh mới tới?' (PATCH kèm version). Câu có nhãn Cần kiểm tra do lệch xưng hô thì bấm Nghe đoạn gốc, sửa lời hoặc bấm Đã kiểm tra xong.
8. Bấm Tiếp tục: POST /api/v1/jobs/job_7k2m9qxa/approve trả 202 với next_stage tts, hộp 'Đang lồng tiếng' chạy 4 bước Lưu phụ đề, Lồng giọng tiếng Việt, Ghép với nhạc nền, Xuất video MP4 theo SSE; job completed, 6 credit chuyển Đã trừ, trang tự mở /jobs/job_7k2m9qxa/result.
9. Ở Xem và tải về, xem video lồng tiếng có phụ đề song ngữ rồi bấm Tải video MP4 (GET /api/v1/jobs/job_7k2m9qxa/outputs/video), nhận phim_mau_01_vi.mp4.

### Luồng 2: Sửa nhân vật và phụ đề trước khi lồng

[hình: Mở Thông tin nhân vật | Nhân vật có vấn đề? | Chọn lại đoạn mẫu | Đoạn mẫu chưa rõ | Gộp nhân vật | Tách nhầm | Ổn | Tiếp tục qua Ma trận xưng hô như luồng 1 | Câu trong Duyệt phụ đề có vấn đề? | Dịch giúp tôi | Chưa có lời Việt | Rút gọn giúp tôi (một hoặc | nhiều câu) | Hơi dài | Nghe thử giọng Việt | Muốn nghe | Ổn | Bấm Tiếp tục: còn câu thiếu lời? | Báo câu còn thiếu kèm nút mở | câu đó | Còn | Đủ | Lồng tiếng rồi mở trang Hoàn thành]

Các nút trợ giúp ở bước 1 và bước 3; chỉ khi mọi câu có lời tiếng Việt thì mới lồng tiếng được.

##### ▸ Chi tiết các bước và API

1. Ở Thông tin nhân vật, tab Nhân vật 3 có dấu 'đoạn mẫu chưa rõ': mở Thêm, Chọn lại đoạn mẫu, chọn hai câu rõ lời tổng 7 giây; trang gửi PUT /api/v1/jobs/job_7k2m9qxa/speakers/spk_2/ref-audio, thẻ báo đã đổi đoạn mẫu.
2. Hệ thống tách nhầm một người thành spk_3: mở Thêm, Gộp nhân vật, gộp spk_3 vào spk_1 (POST /api/v1/jobs/job_7k2m9qxa/speakers/merge); Tóm tắt cập nhật phần trăm lời thoại. Bấm Tiếp tục, qua Ma trận xưng hô như luồng 1.
3. Ở Duyệt phụ đề, seg_00013 có nhãn Chưa có lời Việt: bấm 'Dịch giúp tôi', POST /api/v1/jobs/job_7k2m9qxa/segments/seg_00013/retranslate trả 202 kèm task, trang ghi 'Đang dịch câu này', lời mới theo từ gọi của ma trận về qua segment.updated; chưa ưng thì bấm Hoàn tác.
4. seg_00031 có nhãn Hơi dài vì bản dịch 52 ký tự vượt vi_max_chars 46: bấm 'Rút gọn giúp tôi', POST /api/v1/jobs/job_7k2m9qxa/segments/seg_00031/shorten trả 202, lời mới vừa khít và vẫn giữ xưng hô. Còn 3 câu hơi dài thì bấm 'Rút gọn giúp tôi cả 3 câu' ở đầu danh sách (POST /api/v1/jobs/job_7k2m9qxa/segments/shorten với 3 segment_ids).
5. Bấm 'Nghe thử giọng Việt' ở một câu: POST /api/v1/jobs/job_7k2m9qxa/segments/seg_00031/synthesize trả 202, giọng thử về qua task.updated. Muốn nghe riêng một nhân vật thì tắt tiếng các track khác và Âm thanh nền trên dòng thời gian; việc này chỉ đổi ở trình phát.
6. Bấm Tiếp tục. Nếu còn câu thiếu lời thì nhận 422 REVIEW_INCOMPLETE và trang báo 'Còn 1 câu chưa có lời tiếng Việt' kèm nút mở câu đó; đủ thì nhận 202 và hộp Đang lồng tiếng chạy tới trang Hoàn thành như luồng 1.

### Luồng 3: Tinh chỉnh sau khi đã có kết quả

[hình: Dự án của tôi: Sửa phụ đề rồi tạo lại video | Muốn sửa gì? | Sửa hoặc rút gọn câu, tạo | giọng mới và nghe thử | Câu | Đổi giọng nhân vật ở bước 1 | Giọng | Sửa ô ma trận, dịch lại câu | bị ảnh hưởng | Xưng hô | Xem và tải về báo: video chưa có câu bạn vừa | sửa | Tạo lại video: chỉ sinh lại câu đã đổi, miễn | phí | Bản mới thay bản cũ, tải MP4]

Sửa sau khi xong chỉ sinh lại các câu bị đổi và không tốn credit.

##### ▸ Chi tiết các bước và API

1. Mở Phim mẫu 01 (completed, run_no 1) từ Dự án của tôi, menu Thao tác khác chọn 'Sửa phụ đề rồi tạo lại video · Miễn phí': mở Duyệt phụ đề.
2. seg_00031 nói vội và có nhãn Hơi dài: bấm 'Rút gọn giúp tôi' (POST …/segments/seg_00031/shorten); câu chuyển tts.stale true và nhãn Cần đọc lại giọng. Bấm 'Tạo giọng mới và nghe thử': trang gửi POST /api/v1/jobs/job_7k2m9qxa/segments/seg_00031/synthesize, khi task.updated báo done thì tự phát giọng mới và thanh độ dài báo Vừa khít.
3. Giọng của Nhân vật 2 chưa ổn: mở bước Thông tin nhân vật trên thanh hành trình, đổi sang 'Chọn một giọng có sẵn' với voice_9t4w6p2c (PATCH /api/v1/jobs/job_7k2m9qxa/speakers/spk_1); mọi câu của spk_1 chuyển tts.stale.
4. Lão Trương nên gọi Nhân vật 3 là 'cậu' thay vì 'sếp': mở bước Ma trận xưng hô, sửa ô đó; PUT /api/v1/jobs/job_7k2m9qxa/address-matrix trả stale_segments 4, bấm Tiếp tục thì approve chạy retranslate 4 câu (câu đã sửa tay chỉ gắn Cần kiểm tra), miễn phí.
5. Ở Xem và tải về có banner 'Video chưa có câu bạn vừa sửa'; bấm 'Xem câu đã sửa và tạo lại video' rồi 'Tạo lại video với các thay đổi': POST /api/v1/jobs/job_7k2m9qxa/rerun với from_stage tts và only_stale true trả 202 kèm stale_segments, trang báo 'Miễn phí, không trừ credit'.
6. Worker chỉ sinh lại các câu stale rồi mix ra output/r2/; khi xong bản mới thay bản cũ ở trang Xem và tải về, bấm Tải video MP4 để lấy video mới.

### Luồng 4: Chấm MOS cho chương đánh giá

[hình: Dựng bộ khảo sát: 30 câu × 6 giọng | Quản trị viên chia sẻ link khảo sát (mục tiêu | 24 người) | Người nghe mở link, nhập biệt danh, kiểm tra | tai nghe | Nghe và chấm từng câu, gửi ngay | Mở lại link: làm tiếp từ câu | đang dở | Bỏ dở | Đủ 30 câu | Hoàn tất: nhận mã lượt trả lời | Người nghe muốn rút lại? | Quản trị viên xoá lượt theo | mã | Có | Không | Nhóm xem điểm và CI 95%, xuất CSV cho báo cáo]

Người nghe không cần tài khoản; mã lượt trả lời cho phép rút lại điểm sau khi nộp.

##### ▸ Chi tiết các bước và API

1. Chạy python -m app.eval.build_mos_set để tạo 'Bộ chính v1' set_4m8q2x7c từ 30 câu thoại × 6 giọng: human_ref, indextts2_vi_m2, indextts25_vi_m2, indextts25_vi_m3, f5tts_vi_m2 và mms_tts_vie_m1 (mốc thấp); audio chuẩn hoá -16 LUFS, chép sang /data/eval/mos/set_4m8q2x7c/, xếp hình vuông Latin để mỗi người nghe 30 đoạn. indextts25_vi_m1 và vixtts_m1 không vào bộ chính.
2. Quản trị viên đăng nhập ở /admin/login, mở Khảo sát chất lượng ở /admin/eval (GET /api/v1/eval/mos/sets), tab Chia sẻ link bấm Sao chép link hoặc Chép lời mời để gửi /eval/set_4m8q2x7c, hoặc chiếu mã QR khi giới thiệu; mục tiêu 24 người, tối thiểu 20.
3. Người nghe mở link không cần đăng nhập, nhập biệt danh tuỳ chọn rồi bấm Bắt đầu: POST /api/v1/eval/mos/sessions trả session_id mos_5q8w2e3r, trang lưu vào localStorage rồi cho làm bước kiểm tra tai nghe (tiếng bíp một bên tai).
4. Người nghe nghe từng câu theo thứ tự xáo trộn (GET /api/v1/eval/mos/items/{item_id}/audio?session=mos_5q8w2e3r), so với giọng thật của nhân vật, xem đoạn phim nếu có, chấm Tự nhiên, Giống giọng gốc, Khớp khẩu hình từ 1 đến 5; mỗi câu gửi ngay POST /api/v1/eval/mos/sessions/mos_5q8w2e3r/ratings.
5. Bỏ dở rồi mở lại link: trang đọc GET /api/v1/eval/mos/sessions/mos_5q8w2e3r, mời 'Làm tiếp từ câu …' và bỏ qua các câu trong rated_item_ids. Hoàn tất 30 câu thì trang hiện mã lượt trả lời 5Q8W-2E3R.
6. Người nghe muốn rút lại thì gửi mã cho người chia sẻ link; quản trị viên xoá bằng DELETE /api/v1/admin/eval/mos/responses/5Q8W-2E3R, toàn bộ điểm của lượt đó bị bỏ khỏi kết quả.
7. Ở tab Kết quả, nhóm xem GET /api/v1/eval/mos/results?set_id=set_4m8q2x7c (điểm trung bình và ci95 theo giọng; hiện 14 người, 420 lượt), tải CSV bằng format=csv, rồi ghép với bảng python -m dubcore.bench report và chỉ số từ GET /api/v1/jobs/{job_id}/metrics theo cùng khoá <adapter>_m<mức> để viết chương đánh giá.

### Luồng 5: Lồng lại khi gặp sự cố

[hình: Lồng giọng gặp sự cố: hoàn 6 credit, báo bằng | lời | Chọn cách sửa | Chọn đoạn mẫu khác cho nhân | vật lỗi | Lồng lại bằng Giữ giọng nhân | vật | Lồng lại bằng giọng khác | Giữ tạm credit, chạy lại lồng giọng và ghép | Bản mới thay bản cũ ở Xem và tải về]

Ba cách sửa đều chạy lại từ bước lồng giọng; phụ đề đã duyệt giữ nguyên.

##### ▸ Chi tiết các bước và API

1. Phim mẫu 01 được lồng bằng 'Giữ giọng nhân vật · bản nhanh' (f5tts_vi) và failed ở tts với TTS_FAILED (adapter_code REF_TEXT_REQUIRED). Trang Tiến độ /jobs/job_7k2m9qxa hiện thẻ 'Chưa lồng được giọng cho Nhân vật 3', ghi '6 credit đã được hoàn lại' và 'Video dừng ở câu lúc 3:52 của Nhân vật 3'; trang không hiện tên adapter hay mã lỗi.
2. Cách 1: bấm 'Chọn đoạn mẫu khác', trang mở Thông tin nhân vật của Nhân vật 3; chọn đoạn rõ lời (PUT …/speakers/spk_2/ref-audio) rồi quay lại lồng tiếp.
3. Cách 2: bấm nút chính 'Lồng lại bằng “Giữ giọng nhân vật”': POST /api/v1/jobs/job_7k2m9qxa/rerun với from_stage tts, only_stale false và options.tts.adapter indextts2_vi trả 202 với reset_stages ['tts','mix'], giữ tạm 6 credit như lần đầu.
4. Cách 3: mở 'Lồng lại bằng giọng khác', danh sách Giọng lồng tiếng đọc GET /api/v1/system/capabilities (Giọng mới của nhóm ghi sắp có và bị khoá); chọn Giọng đọc chuẩn rồi bấm Lồng lại: rerun với options.tts.adapter mms_tts_vie, phụ đề đã duyệt giữ nguyên.
5. Theo dõi khâu tts và mix qua SSE; bản mới mix ra output/r2/ và thay bản cũ. Trang Xem và tải về chỉ có một video; nếu là Giọng đọc chuẩn thì Thông tin nhân vật hiện banner 'Video này dùng “Giọng đọc chuẩn”' kèm 'Đổi sang Giữ giọng nhân vật'.
6. Cho chương đánh giá, nhóm gọi GET /api/v1/jobs/job_7k2m9qxa/metrics với từng run_no để đặt cạnh nhau sai lệch thời lượng, tỉ lệ câu chạm ngân sách tăng tốc 1.3, UTMOS, độ giống giọng; giao diện người dùng không có bảng so sánh.

### Luồng 6: Tạo tài khoản, nạp credit và lồng tiếng có tính phí

[hình: Tạo tài khoản: tặng 10 credit | Lồng video 5:12: giữ tạm 6 credit, còn 4 | Video xong? | Hoàn 6 credit | Sự cố / huỷ | Xong: trừ 6 | Lồng video tiếp: đủ credit? | Báo cần bao nhiêu, nút Nạp | thêm credit | Thiếu | Đủ | Nạp credit: chọn gói, quét QR (15 phút, thanh | toán thử) | Tôi đã thanh toán: cộng credit, tải hoá đơn | Lồng tiếp; tạo lại video sau khi sửa thì miễn | phí]

Credit chỉ bị trừ khi video xong; sự cố hoặc huỷ thì hoàn ngay.

##### ▸ Chi tiết các bước và API

1. Mở /login, bấm 'Tạo tài khoản miễn phí · Tặng 10 credit': nhập tên, email, mật khẩu và đồng ý điều khoản; POST /api/v1/auth/register trả 201, đặt cookie session và cộng 10 credit (dòng 'Tặng khi đăng ký'); trang chuyển sang Trang chủ, chip số dư ghi '10' và có hộp 'Lồng tiếng video đầu tiên của bạn'.
2. Bấm Lồng tiếng video mới, chọn phim_mau_01.mp4 (5:12) ở /jobs/new: form không có dòng chi phí. Bấm Bắt đầu lồng tiếng: POST /api/v1/jobs kèm expected_credits 6 trả 201, 6 credit được giữ tạm trong cùng transaction tạo job, lịch sử có dòng Đang giữ tạm, chip còn 4. Tải lên bị gián đoạn hoặc hệ thống đang bận thì không có credit nào bị giữ.
3. Video xong: orchestrator chốt khoản giữ thành Đã trừ và phát credit.updated, số dư vẫn 4. Nếu video gặp sự cố hoặc bị huỷ thì 6 credit được hoàn, trang ghi '6 credit đã được hoàn lại' và chip tăng lại mà không cần tải lại trang.
4. Lồng tiếng video thứ hai cùng độ dài: POST /api/v1/jobs trả 402 INSUFFICIENT_CREDITS, không có job; trang báo 'Video dài 5:12 cần 6 credit, bạn đang có 4 credit. Nạp thêm để bắt đầu lồng tiếng.' kèm Nạp thêm credit.
5. Ở /credits, tab Nạp credit chọn Gói Phổ biến (100 credit, 279.000đ) và Quét mã QR ngân hàng: POST /api/v1/billing/orders tạo đơn Đang chờ, mã QR minh hoạ có hiệu lực 15 phút kèm nhãn 'Thanh toán thử'; bấm 'Tôi đã thanh toán', POST /api/v1/billing/orders/{order_id}/confirm cộng 100 credit, màn 'Đã cộng 100 credit', chip 104.
6. Bấm Tải hoá đơn: nhận hoá đơn minh hoạ mã HĐ-… ghi rõ không phải hoá đơn thuế. Bấm Về Dự án của tôi, nút '+', chọn lại video rồi Bắt đầu lồng tiếng: 6 credit được giữ tạm, chip còn 98. Sau này sửa phụ đề rồi bấm 'Tạo lại video với các thay đổi' thì trang báo 'Miễn phí, không trừ credit'.

### Luồng 7: Quản trị viên xử lý tài khoản và credit

[hình: Đăng nhập quản trị: email, mật khẩu, mã 6 số | Là tài khoản quản trị? | Báo chưa có quyền vào khu | quản trị | Không | Có | Người dùng: tìm, xem số dư và lịch sử credit | Điều chỉnh credit: lý do ≥ 10 ký tự, tối đa | 500, xem lại rồi lưu | Credit và giao dịch: lọc, xuất CSV, hoàn tiền | đơn | Hệ thống: máy xử lý, hàng chờ, ổ lưu trữ]

Khu quản trị đăng nhập riêng, bắt buộc mã 6 số; mọi điều chỉnh credit cần lý do.

##### ▸ Chi tiết các bước và API

1. Mở /admin/login, nhập quantri@example.com, mật khẩu và mã xác thực 6 số (bắt buộc): POST /api/v1/admin/auth/login trả 200 kèm cookie admin_session hạn 8 giờ, SameSite=Strict, trang mở /admin. Email của tài khoản người dùng thấy 'Email này là tài khoản người dùng, chưa có quyền vào khu quản trị.'
2. Ở Người dùng gõ 'minh': GET /api/v1/admin/users?q=minh ra Minh Anh, 12 credit, 9 video. Mở chi tiết: lịch sử credit (GET /api/v1/admin/users/usr_4k8m2q7x/ledger) cộng lại đúng 12, Video gần đây chỉ xem, không có nút sửa.
3. Tab Điều chỉnh credit: chọn Cộng, 5 credit, lý do 'Bù cho video gặp sự cố' (ít nhất 10 ký tự), bấm 'Xem lại trước khi lưu' rồi 'Lưu điều chỉnh': POST /api/v1/admin/users/usr_4k8m2q7x/credits kèm Idempotency-Key trả 201, số dư 12 thành 17; lịch sử của Minh Anh có dòng cộng 5 credit kèm lý do. Nhập quá 500 credit thì form chặn.
4. Ở Credit và giao dịch, tab Tổng quan ghi 66 giao dịch tháng 10, tỷ lệ thành công 91%; tab Giao dịch lọc Thành công rồi bấm Xuất file CSV (GET /api/v1/admin/billing/transactions?status=succeeded&format=csv). Đơn cần hoàn thì mở chi tiết, bấm Hoàn tiền rồi xác nhận, không cần lý do: credit của gói bị thu lại bằng dòng purchase_reversal, không có tiền thật nào được chuyển.
5. Ở Hệ thống xem Máy xử lý, Hàng chờ kèm chủ video và Ổ lưu trữ; không có nhật ký quản trị hay khối đối soát credit trên web, đối soát chạy bằng python -m app.billing.reconcile --check.

## Hợp đồng API

Backend FastAPI, tiền tố `/api/v1`. Bấm vào từng endpoint để xem request và response mẫu. Dữ liệu mẫu dùng chung một job: `job_7k2m9qxa`, phim tiếng Trung `phim_mau_01` của tài khoản Minh Anh `usr_4k8m2q7x`, câu `seg_00012` của nhân vật `spk_0` nói với `spk_1`. Bản này là nguồn để viết OpenAPI ở đầu giai đoạn 1.

### Quy ước chung

#### Tiền tố và OpenAPI

Mọi endpoint dưới `/api/v1`, OpenAPI là hợp đồng chung cho backend và frontend.

- OpenAPI ở `/api/v1/openapi.json`, trang thử ở `/api/v1/docs`.
- Frontend sinh kiểu TypeScript bằng openapi-typescript.
- CI chạy contract test: OpenAPI, kiểu TypeScript, `job.schema.json` phải khớp.
- Tên trường snake_case, enum viết thường, mã lỗi VIẾT_HOA nối gạch dưới.

##### ▸ Chi tiết đầy đủ

Mọi endpoint nằm dưới /api/v1. FastAPI sinh OpenAPI tại /api/v1/openapi.json và trang thử tại /api/v1/docs. Frontend sinh kiểu TypeScript từ OpenAPI bằng openapi-typescript. CI chạy contract test để OpenAPI, kiểu TypeScript và job.schema.json luôn khớp nhau. Tên trường dùng snake_case, giá trị enum viết thường, mã lỗi viết hoa nối bằng gạch dưới.

#### Xác thực

Đăng nhập email và mật khẩu, phiên lưu ở cookie ký; script dùng `X-API-Key`.

- Hai cookie: `session` (người dùng, Lax, ghi nhớ 7 ngày) và `admin_session` (8 giờ, Strict).
- Không có bảng sessions; `session_version` lệch hoặc tài khoản locked thì 401.
- Thiếu hoặc sai phiên: 401 `UNAUTHORIZED`; user vào router admin: 403 `FORBIDDEN`.
- Admin dùng `/auth/login` bị 403 (`use_admin_login`); đăng nhập quản trị luôn cần TOTP 6 số.
- Sai đăng nhập luôn trả cùng câu “Email hoặc mật khẩu chưa đúng”.
- Khoá API chỉ qua header `X-API-Key`, không nhận qua query.

##### ▸ Chi tiết đầy đủ

Tài khoản đăng nhập bằng email (TEXT chữ thường, UNIQUE) và mật khẩu argon2id 8–128 ký tự; role user hoặc admin, status active hoặc locked. Hai cookie ký bằng SECRET_KEY (itsdangerous) chứa user_id, loại phiên, session_version: session (ứng dụng người dùng, SameSite=Lax; bật remember_me “Ghi nhớ tôi trên máy này trong 7 ngày” thì Max-Age 7 ngày, tắt thì là cookie phiên, hết khi đóng trình duyệt) và admin_session (khu quản trị, 8 giờ, SameSite=Strict); HttpOnly, Secure khi chạy HTTPS. Không có bảng sessions: mỗi request đọc lại users theo khoá chính, session_version lệch hoặc status locked thì 401. Request ghi dùng cookie phải có Origin trùng host. Cột auth của endpoint nhận public (mở công khai), user hoặc admin; thiếu hoặc sai phiên thì 401 UNAUTHORIZED. Router user cần cookie session (admin_session một mình nhận 401). Router admin nhận admin_session của tài khoản admin hoặc X-API-Key; phiên user không phải admin nhận 403 FORBIDDEN, không có phiên nhận 401. X-API-Key ứng với tài khoản hệ thống usr_00000001 (service@localhost, role admin) trên cả hai router. Tài khoản admin dùng /auth/login nhận 403 FORBIDDEN (reason use_admin_login); admin chỉ tạo bằng python -m app.users.create --role admin. Đăng nhập quản trị luôn cần mã TOTP 6 số. Tài khoản user dùng /admin/auth/login nhận 403 FORBIDDEN với câu “Email này là tài khoản người dùng, chưa có quyền vào khu quản trị.”, chỉ trả sau khi mật khẩu đúng. Sai đăng nhập ở cả hai trang luôn trả cùng câu “Email hoặc mật khẩu chưa đúng”. Script gửi header X-API-Key với giá trị API_KEY; API không nhận khoá qua query, không có ?api_key. Danh sách mở công khai: /api/v1/health, /api/v1/health/live, POST /api/v1/auth/login, POST /api/v1/auth/register, POST /api/v1/admin/auth/login, GET /api/v1/billing/packs, POST /api/v1/billing/webhook (could), POST /api/v1/auth/password-reset/request và /confirm, POST /api/v1/auth/verify-email (could), POST /api/v1/eval/mos/sessions, /api/v1/eval/mos/sessions/{session_id} cùng các đường dẫn con, /api/v1/eval/mos/items/{item_id}/audio. GET /api/v1/eval/mos/sets và kết quả MOS cần vai trò admin.

#### Quyền sở hữu

Router user chỉ thấy tài nguyên của người gọi; của người khác trả 404, không trả 403.

- jobs, voices tự thêm, tasks, orders có `owner_id`.
- Không phải chủ: 404 với mã tương ứng, ví dụ `JOB_NOT_FOUND`, `VOICE_NOT_FOUND`.
- Giọng có sẵn ai cũng đọc được; ghi vào thì 403 `FORBIDDEN`.
- Endpoint con dưới `/jobs/{job_id}/` kiểm chủ job trước mọi việc khác.
- Thao tác lẻ (sửa câu, retranslate, shorten, synthesize…) không tốn credit.

##### ▸ Chi tiết đầy đủ

jobs, voices tự thêm, tasks và orders có owner_id. Router user luôn lọc theo người gọi; tài nguyên của người khác trả 404 với mã không tìm thấy tương ứng (JOB_NOT_FOUND, VOICE_NOT_FOUND, TASK_NOT_FOUND, ORDER_NOT_FOUND), không trả 403. Giọng có sẵn (owner_id NULL) đọc được bởi mọi người, ghi trả 403 FORBIDDEN. Job mẫu thuộc tài khoản demo Minh Anh như job thường. Khu quản trị đọc mọi tài nguyên qua /admin, chỉ ghi qua các endpoint quản trị đã liệt kê. Mọi endpoint con dưới /api/v1/jobs/{job_id}/ kiểm chủ job trước mọi việc khác; không phải chủ thì 404 JOB_NOT_FOUND. Thao tác lẻ (sửa câu, retranslate, shorten, synthesize, ref-audio, gộp nhân vật, xác nhận nhân vật, sửa và duyệt ma trận xưng hô, lưu mẫu thành giọng) không tốn credit.

#### Cùng origin và CORS

Nginx phục vụ React và API trên cùng origin nên backend không bật CORS.

- EventSource, thẻ audio và video tự gửi cookie phiên.
- Khi dev, Vite proxy `/api` sang `http://localhost:8000`.
- Nginx đặt `client_max_body_size 520m`, tắt proxy_buffering cho luồng events.

##### ▸ Chi tiết đầy đủ

Nginx phục vụ bản build React và chuyển /api sang FastAPI trên cùng một origin, nên backend không bật CORS. Nhờ cùng origin, EventSource và thẻ <audio>, <video> tự gửi cookie phiên mà không cần header hay query. Khi dev, Vite chuyển tiếp /api sang http://localhost:8000 bằng server.proxy để vẫn cùng origin. Nginx đặt client_max_body_size 520m và tắt proxy_buffering cho /api/v1/jobs/{job_id}/events.

#### Kiểu nội dung

Mỗi loại dữ liệu dùng đúng Content-Type; media hỗ trợ Range và ETag.

- JSON: `application/json; charset=utf-8`; upload: `multipart/form-data`; sự kiện: `text/event-stream`.
- File tải về trả đúng MIME: `video/mp4`, `audio/wav`, `application/json`.
- Tên đẹp chỉ đặt ở Content-Disposition; tên trên đĩa cố định theo `/data/jobs/{job_id}/`.
- Audio, video hỗ trợ Range (206), có ETag và `Cache-Control: no-cache`.

##### ▸ Chi tiết đầy đủ

Body JSON dùng application/json; charset=utf-8. Upload dùng multipart/form-data. Luồng sự kiện dùng text/event-stream. File tải về trả đúng MIME (video/mp4, audio/wav, application/json). Tên đẹp khi tải về, ví dụ phim_mau_01_vi.mp4, chỉ đặt ở Content-Disposition; tên file trên đĩa luôn cố định theo cấu trúc /data/jobs/{job_id}/. Endpoint audio và video hỗ trợ header Range (trả 206), có ETag và Cache-Control: no-cache để trình duyệt hỏi lại khi file đổi.

#### Định dạng lỗi

Mọi lỗi trả dạng `error: {code, message, details}`.

- `code` ổn định để frontend rẽ nhánh.
- `message` là câu tiếng Việt hiện được cho người dùng.
- `details` là object, rỗng `{}` khi không có gì thêm.
- Lỗi kiểu Pydantic (422) đổi thành 400 `VALIDATION_ERROR` kèm `details.fields`.

##### ▸ Chi tiết đầy đủ

Mọi lỗi có dạng error: {code, message, details}. code ổn định để frontend rẽ nhánh. message là câu tiếng Việt hiển thị được cho người dùng. details là object, rỗng {} khi không có gì thêm. Lỗi kiểm tra kiểu của Pydantic (FastAPI mặc định trả 422) được đổi về 400 VALIDATION_ERROR với details.fields. Ví dụ: { "error": { "code": "VALIDATION_ERROR", "message": "Dữ liệu gửi lên không hợp lệ.", "details": { "fields": [ {"field": "version", "issue": "bắt buộc phải có"} ] } } }

#### Cảnh báo

Cảnh báo không làm request thất bại, trả trong mảng `warnings` của response thành công.

- Mỗi phần tử có `code` và thông tin kèm theo.
- Hiện chỉ có `VI_TOO_LONG` (kèm `segment_id`), do approve trả về.
- Mã cảnh báo không nằm trong bảng mã lỗi.

##### ▸ Chi tiết đầy đủ

Cảnh báo không làm request thất bại. Response thành công có thể kèm mảng warnings, mỗi phần tử có code và thông tin kèm theo. Hiện có một mã cảnh báo: VI_TOO_LONG (len(vi) > vi_max_chars, kèm segment_id), do approve trả về. Mã cảnh báo không nằm trong bảng mã lỗi.

#### Phân trang

Phân trang bằng `page` (từ 1) và `page_size`; response gồm items, page, page_size, total.

- Mặc định `page_size` 20, tối đa 100; danh sách mới nhất trước.
- `GET /jobs/{job_id}/segments` mặc định và tối đa 1000, lấy hết câu một lần.
- Danh sách nhỏ như speakers không phân trang, chỉ trả items.
- Giá trị ngoài khoảng trả 400 `VALIDATION_ERROR`.
- Lọc `from`, `to` dạng 2026-10-01, trọn ngày giờ Asia/Ho_Chi_Minh.

##### ▸ Chi tiết đầy đủ

Query page bắt đầu từ 1 và page_size. GET /jobs mặc định page_size 20, tối đa 100. GET /jobs/{job_id}/segments mặc định 1000 và tối đa 1000, nên trình sửa lấy hết câu trong một lần. Response phân trang gồm items, page, page_size, total. Danh sách nhỏ (speakers) không phân trang, chỉ trả items. Giá trị ngoài khoảng trả 400 VALIDATION_ERROR. GET /credits/ledger, /admin/users, /admin/users/{user_id}/ledger, /admin/jobs, /admin/billing/transactions dùng page và page_size (mặc định 20, tối đa 100), mới nhất trước, trả items, page, page_size, total. from và to dạng 2026-10-01, trọn ngày theo giờ Asia/Ho_Chi_Minh. format=json|csv như endpoint kết quả MOS.

#### Thời gian trong media

Thời gian trong media là giây, số thực, làm tròn 2 chữ số (ví dụ 83.42).

- Câu hợp lệ khi 0 <= start < end <= độ dài video.
- Không có endpoint sửa mốc; mốc do asr ghi hoặc lấy từ job.json khi import.
- Hai câu được chồng nhau khi cùng nói; câu đó có `flags.overlap`.
- API không dùng mili giây hay dạng 00:01:23,420; dạng đó chỉ ở file VTT.

##### ▸ Chi tiết đầy đủ

start, end, duration, target_duration, total_speech, elapsed_sec và tham số at đều là giây, kiểu số thực, làm tròn 2 chữ số thập phân (10 ms), ví dụ 83.42. Một câu hợp lệ khi 0 <= start < end <= độ dài video. Không có endpoint sửa mốc: mốc do khâu asr ghi, hoặc lấy từ job.json khi import. Hai câu được phép chồng nhau khi hai người nói cùng lúc; khi đó câu có flags.overlap. API không dùng mili giây hay chuỗi 00:01:23,420; dạng đó chỉ có trong file VTT.

#### Thời điểm hệ thống

Thời điểm hệ thống dùng ISO 8601 UTC, ví dụ "2026-10-07T10:35:02Z".

- Áp cho created_at, updated_at, started_at, finished_at, computed_at, at.
- Trường chưa có giá trị trả `null`, không bỏ khỏi response.

##### ▸ Chi tiết đầy đủ

created_at, updated_at, started_at, finished_at, computed_at và at dùng ISO 8601 UTC dạng "2026-10-07T10:35:02Z". Trường chưa có giá trị trả null, không bỏ khỏi response.

#### ID

ID là tiền tố cộng 8 ký tự base32 Crockford viết thường, ví dụ `job_7k2m9qxa`.

- Tiền tố: job_, voice_, task_, set_, mi_, mos_, usr_, led_, hld_, ord_, pack_, aud_.
- Segment: `seg_` + idx đủ 5 chữ số; idx đánh từ 1, không đánh lại.
- Speaker: label `SPK_0`, id API viết thường `spk_0`; lồng dưới `/jobs/{job_id}/`.
- `response_code` MOS: 8 ký tự viết hoa tách đôi, ví dụ 5Q8W-2E3R.
- Tài khoản hệ thống cố định `usr_00000001`; không dùng ULID.
- Đơn có mã GD-10567; hoá đơn thành công cùng số, dạng HĐ-10567.

##### ▸ Chi tiết đầy đủ

job_, voice_, task_ cộng 8 ký tự base32 viết thường theo bảng chữ Crockford (chữ số 0 đến 9 và chữ a đến z bỏ i, l, o, u): job_7k2m9qxa, voice_3h8d1x7k, task_k2p9x4mz. Bộ khảo sát MOS set_ (ví dụ set_4m8q2x7c), bài nghe mi_, phiên chấm mos_ theo cùng quy tắc. Mã lượt trả lời response_code là 8 ký tự sau mos_ viết hoa, tách đôi bằng gạch nối: mos_5q8w2e3r ứng với 5Q8W-2E3R. Không dùng ULID. Segment có khoá chính (job_id, idx); id API là "seg_" + idx đủ 5 chữ số (seg_00012 ứng với idx 12 và "id": 12 trong job.json), chỉ duy nhất trong một job. idx đánh từ 1 khi asr xong và không bao giờ đánh lại. Speaker có khoá chính (job_id, label); label dạng SPK_0, id API là label viết thường (spk_0). Vì vậy mọi đường dẫn segment và speaker lồng dưới /api/v1/jobs/{job_id}/. sample_id là tên thư mục trong /data/samples/, ví dụ sample_zh_01. Thêm tiền tố usr_, led_, hld_, ord_, pack_, aud_ với 8 ký tự base32 Crockford viết thường, ví dụ usr_4k8m2q7x, led_8r2t4v6x, hld_6t2k9w4p, ord_3x7m2k9q, pack_3p5r7t9v. Tài khoản hệ thống cố định usr_00000001. Đơn có thêm code dạng GD-10567 lấy từ sequence để hiện cho người dùng; hoá đơn của đơn thành công có invoice_no cùng số, dạng HĐ-10567.

#### Mã thành công

Mã thành công theo loại thao tác: 200, 201, 202 hoặc 204.

- 200: GET, PATCH, PUT và POST xử lý xong ngay (merge, login, confirm đơn…).
- 201 kèm `Location`: tạo mới, ví dụ POST /jobs, /voices, /auth/register, /billing/orders.
- 202: việc chạy nền như rerun, approve, retranslate, shorten, synthesize.
- 204 không body: DELETE, logout, password-reset/confirm, verify-email/resend.

##### ▸ Chi tiết đầy đủ

200 cho GET, PATCH, PUT và các POST xử lý xong ngay (speakers/merge, cancel khi job queued, awaiting_speakers hoặc awaiting_review, POST /auth/login và POST /admin/auth/login kèm thông tin tài khoản, confirm đơn, khoá và mở khoá tài khoản, hoàn tiền đơn). 201 kèm header Location cho POST /jobs, POST /jobs/import, POST /voices, POST /jobs/{job_id}/speakers/{speaker_id}/save-as-voice, POST /eval/mos/sessions, POST /auth/register, POST /billing/orders, POST /admin/users/{user_id}/credits, POST /admin/billing/packs. 202 cho việc chạy nền: rerun, approve, speakers/confirm, address-matrix/approve, retranslate, shorten (một câu và theo lô), synthesize, POST /tts/preview, cancel khi job đang running, và POST /auth/password-reset/request (luôn cùng một câu). 204 không body cho DELETE (kể cả DELETE /admin/eval/mos/responses/{response_code}), POST /auth/logout, POST /admin/auth/logout, POST /auth/password-reset/confirm và POST /auth/verify-email/resend.

#### Trạng thái job và khâu

Job có 7 trạng thái, đi qua 7 khâu cố định; luôn dừng hai lần để duyệt.

- Khâu: extract, separate, asr, diarize, translate, tts, mix.
- diarize xong thì `awaiting_speakers`; `address-matrix/approve` cho chạy tiếp translate.
- translate xong thì `awaiting_review`; `approve` cho chạy tiếp tts.
- Lỗi sau khi hạ cấu hình 1 bậc thì failed; rerun đưa về queued.
- `skipped` chỉ cho asr và translate khi job tạo bằng import.
- approve sai trạng thái: 409 `JOB_BUSY` hoặc 422 `INVALID_OPTIONS`.

##### ▸ Chi tiết đầy đủ

Job có 7 trạng thái: queued, running, awaiting_speakers, awaiting_review, completed, failed, cancelled. Khâu theo thứ tự cố định: extract, separate, asr, diarize, translate, tts, mix. Khâu có 5 trạng thái: pending, running, done, failed, skipped; skipped chỉ dùng cho asr và translate khi job tạo bằng import. Duyệt luôn bật, không có tuỳ chọn bỏ qua: mọi job dừng ở Thông tin nhân vật và ở Duyệt phụ đề. Chuyển trạng thái job: tạo thì queued; orchestrator đẩy khâu đầu thì running; diarize xong thì awaiting_speakers (trang Thông tin nhân vật rồi Ma trận xưng hô); POST /jobs/{job_id}/address-matrix/approve đưa awaiting_speakers về queued, khâu kế là translate; translate xong thì luôn awaiting_review (trang Duyệt phụ đề); POST /jobs/{job_id}/approve đưa awaiting_review về queued, khâu kế là tts; mix xong thì completed; một khâu vẫn lỗi sau khi hạ cấu hình 1 bậc thì failed; rerun đưa failed, completed, cancelled, awaiting_speakers hoặc awaiting_review về queued: from_stage từ diarize trở về trước thì job chạy lại tới diarize rồi dừng ở awaiting_speakers, from_stage là translate thì cần ma trận đã duyệt; cancel đưa queued, running, awaiting_speakers, awaiting_review về cancelled. current_stage là khâu đang chạy hoặc đang chờ chạy khi job running, null ở các trạng thái khác. approve chỉ nhận job awaiting_review: job queued hoặc running trả 409 JOB_BUSY, job awaiting_speakers, completed, failed hoặc cancelled trả 422 INVALID_OPTIONS với details.field là "status". address-matrix/approve nhận job awaiting_speakers (chạy translate), awaiting_review hoặc completed (dịch lại các câu stale).

#### Tiến độ

`progress` từ 0 đến 1, là tổng có trọng số tiến độ các khâu.

- Trọng số: extract 0.03, separate 0.12, asr 0.20, diarize 0.10.
- Tiếp: translate 0.15, tts 0.30, mix 0.10.
- Khâu done hoặc skipped tính là 1.
- Dừng ở awaiting_speakers là 0.45, ở awaiting_review là 0.60.

##### ▸ Chi tiết đầy đủ

progress là số thực từ 0 đến 1. Tiến độ job = tổng (trọng số × tiến độ khâu), trọng số: extract 0.03, separate 0.12, asr 0.20, diarize 0.10, translate 0.15, tts 0.30, mix 0.10. Khâu done hoặc skipped tính 1. Ví dụ asr chạy được 0.42 thì job = 0.03 + 0.12 + 0.20 × 0.42 = 0.23; dừng ở awaiting_speakers thì job = 0.45; dừng ở awaiting_review thì job = 0.60.

#### Hàng đợi

Chỉ job active cũ nhất chạy khâu GPU; hàng đợi giới hạn theo hệ thống và tài khoản.

- `queue_position` xếp theo created_at, từ 1; trạng thái khác là null.
- Tối đa 5 job queued cộng running toàn hệ thống.
- Tối đa 2 job mỗi tài khoản; tài khoản hệ thống không giới hạn.
- Vượt thì 429 `QUEUE_FULL` với `details.scope` và `details.limit`.
- Kiểm trước khi giữ credit.

##### ▸ Chi tiết đầy đủ

Orchestrator chỉ đẩy khâu GPU của job active cũ nhất, các job khác giữ queued. queue_position là thứ tự của job trong các job queued và running, xếp theo created_at, bắt đầu từ 1; job đang chạy cũ nhất đứng thứ 1. Job ở trạng thái khác có queue_position null. Tối đa 5 job queued cộng running, awaiting_speakers và awaiting_review không tính; vượt thì POST /jobs, POST /jobs/import, rerun, address-matrix/approve (khi job còn awaiting_speakers) và approve trả 429 QUEUE_FULL. Thêm giới hạn 2 job queued cộng running mỗi tài khoản (tài khoản hệ thống không giới hạn). Vượt giới hạn nào thì 429 QUEUE_FULL với details.scope system hoặc user và details.limit; áp cho POST /jobs, import, rerun, address-matrix/approve và approve, kiểm trước khi giữ credit.

#### Giới hạn tần suất

Redis đếm cửa sổ trượt; vượt thì 429 `RATE_LIMITED` kèm `Retry-After`.

- Đăng nhập sai 3 lần liên tiếp cùng email: tạm dừng 1 phút.
- Email chưa có tài khoản vẫn bị đếm, để không lộ email.
- 20 lần sai/15 phút mỗi IP; đăng ký 5 lần/giờ mỗi IP.
- Đặt lại mật khẩu 3 lần/giờ mỗi email; tạo đơn 10 lần/giờ mỗi tài khoản.
- `POST /tts/preview` 30 lần/giờ mỗi tài khoản.

##### ▸ Chi tiết đầy đủ

Redis đếm theo cửa sổ trượt, vượt thì 429 RATE_LIMITED kèm header Retry-After và details.retry_after (giây). Đăng nhập (cả /auth/login và /admin/auth/login): sai 3 lần liên tiếp với cùng email thì tạm dừng 1 phút, kể cả khi lần sau gõ đúng; đăng nhập đúng đưa bộ đếm về 0; email chưa có tài khoản cũng bị đếm như thường để không lộ email nào tồn tại. Giữ thêm giới hạn 20 lần sai trong 15 phút theo IP; đăng ký 5 lần mỗi giờ mỗi IP; đặt lại mật khẩu 3 lần mỗi giờ mỗi email; tạo đơn 10 lần mỗi giờ mỗi tài khoản; POST /tts/preview 30 lần mỗi giờ mỗi tài khoản.

#### Giới hạn file

Video tối đa 500 MB, 10 phút, có audio; mẫu giọng tối đa 10 MB.

- Video nhận mp4, mkv, mov, webm; API chạy ffprobe ngay khi nhận.
- Lỗi: 413 `FILE_TOO_LARGE`, 415 `UNSUPPORTED_MEDIA_TYPE`, 422 `MEDIA_TOO_LONG`.
- Thêm 422 `MEDIA_PROBE_FAILED` và 507 `DISK_FULL`.
- Mẫu thư viện 5–15 giây; mẫu thay cho nhân vật 3–15 giây; nhận wav, mp3, flac, m4a.
- `job_json` khi import tối đa 5 MB.
- Frontend đọc giới hạn từ `GET /api/v1/system/capabilities`.

##### ▸ Chi tiết đầy đủ

Video đầu vào tối đa 500 MB và 600 giây (10 phút), chỉ nhận mp4, mkv, mov, webm và phải có luồng audio. API chạy ffprobe ngay khi nhận file. Mã lỗi: 413 FILE_TOO_LARGE, 415 UNSUPPORTED_MEDIA_TYPE, 422 MEDIA_TOO_LONG, 422 MEDIA_PROBE_FAILED (details.reason là no_audio_stream hoặc unreadable), 507 DISK_FULL. Mẫu giọng tải lên thư viện (POST /voices) dài 5 đến 15 giây; mẫu thay cho nhân vật (PUT ref-audio) dài 3 đến 15 giây; cả hai tối đa 10 MB, nhận wav, mp3, flac, m4a. Khi chuẩn hoá, mẫu được cắt về tối đa 10 giây, trừ giọng có ref_text (giữ nguyên để lời khớp audio). job_json khi import tối đa 5 MB. Nginx đặt client_max_body_size 520m. Frontend đọc các giới hạn này từ GET /api/v1/system/capabilities.

#### Khoá lạc quan bằng version

Segment và ma trận xưng hô dùng `version` để chống ghi đè.

- `version` bắt đầu từ 1, tăng ở mọi lần ghi.
- PATCH segment bắt buộc gửi version đã đọc.
- Lệch thì 409 `VERSION_CONFLICT`, `details.current` là bản hiện tại.
- Speaker không có version: lần ghi sau thắng.

##### ▸ Chi tiết đầy đủ

Mỗi segment có version, số nguyên bắt đầu từ 1. Mọi lần ghi đều tăng version: người dùng sửa, khâu ghi lại, task lẻ ghi vi hoặc tts. PATCH segment bắt buộc gửi version đã đọc. Nếu khác bản trong CSDL thì trả 409 VERSION_CONFLICT, details.current là segment hiện tại để frontend hiện cho người dùng chọn. Speaker không có version, lần ghi sau thắng. Ma trận xưng hô có version riêng: PUT và approve gửi version đã đọc, lệch thì 409 VERSION_CONFLICT với details.current là ma trận hiện tại.

#### Idempotency-Key

Chỉ hai endpoint tiền nhận `Idempotency-Key`; endpoint khác chống bấm trùng ở frontend.

- `POST /billing/orders` (tuỳ chọn) và `POST /admin/users/{user_id}/credits` (bắt buộc).
- Khoá 8–64 ký tự; gửi lại cùng body nhận response cũ, `Idempotent-Replayed: true`.
- Cùng khoá khác body: 422 `IDEMPOTENCY_KEY_MISMATCH`.
- Gọi trùng task lẻ cho cùng câu: 409 `TASK_ALREADY_PENDING`.
- Gửi trùng `POST /jobs` tạo hai job; huỷ job thừa thì hoàn khoản giữ.

##### ▸ Chi tiết đầy đủ

Chỉ hai endpoint tiền nhận header Idempotency-Key: POST /billing/orders (tuỳ chọn, lưu ở orders.request_key) và POST /admin/users/{user_id}/credits (bắt buộc, lưu ở credit_ledger.idempotency_key dạng adjust:<key>). Khoá 8–64 ký tự; gửi lại cùng khoá cùng body nhận response cũ kèm Idempotent-Replayed: true; cùng khoá khác body trả 422 IDEMPOTENCY_KEY_MISMATCH. Các thao tác tiền khác chống lặp bằng trạng thái và khoá duy nhất trong sổ. Endpoint khác không nhận header này: frontend khoá nút ngay khi bấm cho tới khi có response. Gọi trùng retranslate, shorten hoặc synthesize cho cùng một câu, hoặc gọi speakers/confirm khi address_suggest trước chưa xong, trả 409 TASK_ALREADY_PENDING. Gửi trùng POST /jobs sẽ tạo hai job và giữ credit hai lần; người dùng huỷ job thừa thì khoản giữ được hoàn tự động.

#### Tiền và credit

Credit và tiền là số nguyên; mọi thay đổi credit đi qua CreditService.

- Tiền tính bằng đồng, trường kết thúc `_vnd`; frontend tự hiện 279.000đ.
- `users.balance` là số dư khả dụng, đã trừ phần giữ.
- Giá video = max(1, ceil(floor(duration)/60)) × credits_per_minute.

##### ▸ Chi tiết đầy đủ

Credit và tiền là số nguyên. Tiền tính bằng đồng, tên trường kết thúc _vnd, frontend tự hiển thị 279.000đ. Mọi thay đổi credit đi qua CreditService; users.balance là số dư khả dụng (đã trừ phần giữ), held tính từ credit_holds. Giá một video = max(1, ceil(floor(duration)/60)) × credits_per_minute.

#### Thanh toán

Không có tiền thật; thanh toán qua lớp PaymentProvider, mặc định simulated.

- `PAYMENT_PROVIDER`: simulated mặc định, sandbox là could.
- Với simulated, `POST /billing/orders/{order_id}/confirm` áp kết quả.
- Provider khác: endpoint confirm trả 404 `SIMULATION_DISABLED`.
- Mọi đường thành công đi qua `complete_order`; server không nhận dữ liệu thẻ.

##### ▸ Chi tiết đầy đủ

Không có tiền thật. PAYMENT_PROVIDER chọn lớp PaymentProvider (create_payment, confirm, verify_webhook): simulated là mặc định, sandbox là could. Với simulated, POST /billing/orders/{order_id}/confirm áp kết quả; với provider khác endpoint này trả 404 SIMULATION_DISABLED. Mọi đường thành công đi qua complete_order. Cách thanh toán: bank_qr, e_wallet, card. Server không nhận dữ liệu thẻ.

#### Trạng thái cho phép sửa

Chỉ sửa được khi job không chạy; sửa câu cần job đã qua translate.

- Sửa nhân vật, ref-audio, merge, ma trận: awaiting_speakers, awaiting_review, completed, failed, cancelled.
- `speakers/confirm` chỉ nhận awaiting_speakers.
- Sửa câu khi chưa dịch: 409 `JOB_NOT_REVIEWABLE` (`translate_pending`).
- Job queued hoặc running: 409 `JOB_NOT_REVIEWABLE`; job archived: 409 `JOB_ARCHIVED`.
- Sửa vi câu đã có giọng thì `tts.stale=true`; job completed thì `outputs_stale=true`.

##### ▸ Chi tiết đầy đủ

PATCH speaker, PUT ref-audio, speakers/merge và PUT address-matrix chạy khi job ở awaiting_speakers, awaiting_review, completed, failed hoặc cancelled; speakers/confirm chỉ nhận awaiting_speakers. PATCH segment, retranslate, shorten và synthesize cần câu đã dịch nên chỉ chạy khi job đã qua translate và ở awaiting_review, completed, failed hoặc cancelled; job awaiting_speakers trả 409 JOB_NOT_REVIEWABLE với details.reason translate_pending. Job queued hoặc running trả 409 JOB_NOT_REVIEWABLE, kể cả khi đã gửi cancel mà tiến trình con chưa dừng. Job archived=true trả 409 JOB_ARCHIVED. Sửa vi của câu đã có giọng thì tts.stale=true; nếu job đã completed thì jobs.outputs_stale=true và người dùng gọi rerun từ tts để ra video mới.

#### Tác vụ lẻ

Tác vụ lẻ trả 202 kèm `task_id`, chạy ở hàng Celery ưu tiên `gpu_interactive`.

- Gồm retranslate, shorten, synthesize và address_suggest.
- Vẫn chờ khâu GPU đang chạy xong; worker gom task cùng job, cùng model.
- Dùng adapter trong options của job, không nhận adapter riêng.
- Theo dõi qua sự kiện `task.updated` hoặc `GET /api/v1/tasks/{task_id}`.
- GPU worker offline quá 30 giây: 503 `GPU_UNAVAILABLE`.
- Task lỗi ghi mã vào `task.error`; trạng thái job giữ nguyên.

##### ▸ Chi tiết đầy đủ

retranslate, shorten, synthesize và address_suggest trả 202 kèm task_id (address_suggest do POST speakers/confirm tạo). Task vào hàng đợi Celery gpu_interactive, được worker ưu tiên hơn hàng gpu, nhưng vẫn chờ khâu GPU đang chạy xong. Worker gom các task đang chờ cùng job và cùng model vào một lần chạy tiến trình con. retranslate, shorten và address_suggest chạy bằng adapter trong options.translation.adapter của job (mặc định qwen25_hf, Qwen2.5-7B), synthesize chạy bằng adapter trong options.tts.adapter; task lẻ không nhận tham số adapter riêng. address_suggest đọc lời gốc có nhãn người nói, suy ra người nghe từng câu (segments[].addressee là speaker_id hoặc "all"), quan hệ (speakers[].relation {age_group, gender, role}), gợi ý từ gọi cho từng cặp và từ tự xưng, rồi ghi address_matrix. shorten (“Rút gọn giúp tôi”) viết lại lời Việt ngắn hơn cho một câu hoặc một lô, giữ xưng hô theo ma trận, miễn phí. Prompt của retranslate và shorten có người nói, người nghe, từ gọi và từ tự xưng của cặp. eta_hint mô tả việc đang chờ, ví dụ "Đang nạp model, khoảng 30 giây". Theo dõi bằng sự kiện task.updated trên luồng SSE của job, hoặc GET /api/v1/tasks/{task_id}. GPU worker offline (heartbeat quá 30 giây) thì API không tạo task và trả 503 GPU_UNAVAILABLE. Task lỗi ghi mã lỗi khâu (ví dụ STAGE_TIMEOUT, hoặc TTS_FAILED khi synthesize lỗi) vào task.error, trạng thái job giữ nguyên.

#### SSE

Sự kiện job gửi qua SSE tại `GET /api/v1/jobs/{job_id}/events`, nguồn là Redis Stream.

- Ghi bằng XADD MAXLEN ~1000; id SSE là id của stream.
- Kết nối lại gửi `Last-Event-ID`; id quá cũ thì frontend tải lại dữ liệu.
- Ping mỗi 15 giây; lỗi liên tục thì poll job mỗi 3 giây.
- Bảng `job_events` chỉ lưu vết, không dùng gửi bù.
- Có thêm `credit.updated` và `address_matrix.updated`.

##### ▸ Chi tiết đầy đủ

Luồng sự kiện ở GET /api/v1/jobs/{job_id}/events. Worker và API ghi sự kiện vào Redis Stream events:{job_id} bằng XADD MAXLEN ~1000. id sự kiện SSE chính là id của stream, ví dụ 1791369553000-0. Khi kết nối lại, trình duyệt gửi Last-Event-ID để nhận bù các sự kiện sau id đó; nếu id quá cũ đã bị cắt khỏi stream, frontend tải lại job, segments và speakers. data là JSON trên một dòng. Server gửi ping mỗi 15 giây. Bảng job_events chỉ để lưu vết, không dùng để gửi bù. Frontend dùng EventSource tự kết nối lại; nếu lỗi liên tục thì gọi GET /api/v1/jobs/{job_id} mỗi 3 giây. Luồng events:{job_id} thêm sự kiện credit.updated, phát khi khoản giữ của job đổi trạng thái: data {job_id, run_no, kind, status, credits, hold_id, balance, held, at}. Sự kiện này không lưu vào job_events. Thêm sự kiện address_matrix.updated, data {job_id, version, status, approved_version, stale_segments, at}, phát khi address_suggest xong, khi PUT và khi approve ma trận. task.updated phát cả cho address_suggest và shorten. job.status có giá trị awaiting_speakers.

#### Schema Job

Job chứa trạng thái, tiến độ, options, khâu và thông tin billing.

- options dùng một schema chung cho POST /jobs, cột jobs.options và job.json.
- Thiếu adapter thì API điền mặc định lúc tạo; job cũ không bị ảnh hưởng.
- `duration_mode` 1, 2 hoặc 3, mặc định 2; mức 3 chỉ indextts25_vi có.
- `run_no` tăng mỗi lần rerun; mix ghi vào `output/r{run_no}/`.
- `diarize.enabled=false` thì gán `SPK_0` cho mọi câu.
- billing.kind: dub, new_version, rerender, exempt.

##### ▸ Chi tiết đầy đủ

Job gồm id, title (mặc định là tên file gốc bỏ đuôi), status, current_stage, progress, queue_position, cancel_requested, detected_lang, detected_lang_prob, run_no, outputs_stale, has_video, is_sample, archived, options, input {filename, size_bytes, duration}, counts {segments, speakers}, address_matrix {status, version, approved_version} (null trước khi gọi speakers/confirm), stages, error, thumbnail_url, created_at, started_at, finished_at, updated_at. detected_lang lưu đúng mã ngôn ngữ whisper trả về, không giới hạn giá trị (ví dụ ja); runner chỉ ghi detected_lang và detected_lang_prob khi asr xong, trước đó cả hai là null. run_no bắt đầu từ 1 và tăng 1 mỗi lần rerun; mix ghi vào output/r{run_no}/. outputs_stale=true khi có chỉnh sửa sau lần mix gần nhất. Mỗi phần tử stages gồm name, status, progress, started_at, finished_at, elapsed_sec, message, error. options dùng một schema chung cho POST /jobs, cột jobs.options và job.json; giá trị mặc định: { "source_lang": "auto", "diarize": { "enabled": true, "min_speakers": null, "max_speakers": null }, "translation": { "adapter": "qwen25_hf", "max_chars_per_second": 17, "glossary": [] }, "tts": { "adapter": "indextts2_vi", "duration_mode": 2, "default_voice": "clone" }, "mix": { "ducking_db": -12, "max_atempo": 1.3, "burn_subtitles": false } } tts.adapter và translation.adapter là tên adapter trong registry (xem quy ước Adapter và so sánh TTS). Thiếu thì API điền mặc định từ configs/pipeline.yaml ngay lúc tạo job, nên options luôn lưu tên adapter cụ thể và đổi cấu hình sau này không ảnh hưởng job cũ. duration_mode nhận 1, 2 hoặc 3, mặc định 2 vì chạy được khi chưa fine-tune. Mức 1 là regenerate (sinh, đo, sinh lại với hệ số tốc độ), mức 2 là điều khiển gốc của adapter (IndexTTS ép dừng, F5-TTS đặt tổng thời lượng), mức 3 là embedding thời lượng, chỉ indextts25_vi có. Mức hợp lệ là duration_modes của adapter TTS đã chọn trong GET /api/v1/system/capabilities, nên mức 3 chỉ nhận khi danh sách đó có 3. glossary là mảng {src, vi}. default_voice là "clone" hoặc một voice_id, quyết định giọng ban đầu của nhân vật: khâu diarize ghi cho mỗi nhân vật name mặc định “Nhân vật n+1” (SPK_2 là Nhân vật 3), voice_mode clone khi default_voice là "clone", ngược lại voice_mode voice với voice_id bằng default_voice. Không có tuỳ chọn separate vì mix luôn cần stems/bgm.wav. Không có review_before_tts: job luôn dừng ở awaiting_speakers rồi awaiting_review. Trang Tải lên và xử lý chỉ gửi source_lang; tts.adapter vẫn nhận qua API nhưng web không gửi. diarize.enabled=false thì khâu diarize chạy ở chế độ một người: gán SPK_0 cho mọi câu, cắt refs/SPK_0.wav, kết thúc done. Thêm owner_id, billing {kind, status, credits, run_no, hold_id} của lượt chạy hiện tại và credits_spent (tổng các khoản charged của video). kind: dub, new_version, rerender, exempt. status: held, charged, released, free, exempt. Ví dụ Phim mẫu 01: billing {kind new_version, status charged, credits 6, run_no 2, hold_id hld_8v3n5q2s}, credits_spent 12.

#### Adapter và so sánh TTS

Mọi khâu chạy qua adapter; API chỉ cho chọn adapter TTS và dịch.

- Chọn qua `options.tts.adapter` và `options.translation.adapter`.
- Mặc định: tts `indextts2_vi`, translation `qwen25_hf`.
- Danh sách lấy từ `GET /api/v1/system/capabilities`; chưa cài thì available=false.
- Gửi adapter không dùng được: 422 `INVALID_OPTIONS`.
- Rerun từ tts với adapter khác ra `output/r{run_no}/` riêng để so sánh.
- Mã lỗi adapter ánh xạ về mã khâu, mã gốc ở `details.adapter_code`.

##### ▸ Chi tiết đầy đủ

Mọi khâu chạy qua một adapter trong registry của dubcore, chọn bằng cấu hình. API chỉ cho chọn adapter ở hai khâu: options.tts.adapter (khâu tts và synthesize) và options.translation.adapter (khâu translate và retranslate). separate, asr, diarize chọn adapter bằng cấu hình máy chủ, không lộ ra API. Mặc định lấy từ configs/pipeline.yaml: tts là indextts2_vi, translation là qwen25_hf. Web lấy danh sách từ GET /api/v1/system/capabilities, mục adapters do registry sinh; adapter chưa cài venv có available=false và không chọn được, gửi lên thì 422 INVALID_OPTIONS với details.field là "tts.adapter" hoặc "translation.adapter". duration_modes ở cấp gốc tts của capabilities là của adapter TTS mặc định. Ví dụ mục adapters: { "adapters": { "tts": [ { "name": "indextts2_vi", "clone": true, "needs_ref_text": false, "duration_modes": [1, 2], "duration_factor_range": [0.5, 2.0], "languages": ["vi"], "available": true }, { "name": "f5tts_vi", "clone": true, "needs_ref_text": true, "duration_modes": [1, 2], "duration_factor_range": [0.5, 2.0], "languages": ["vi"], "available": true } ], "translate": [ { "name": "qwen25_hf", "available": true } ] } } Adapter TTS dự kiến: indextts2_vi (baseline chính), f5tts_vi, vixtts, indextts25_base (IndexTTS 2.5 gốc, chỉ để kiểm tra API), indextts25_vi (checkpoint fine-tune), mms_tts_vie (không clone, mốc thấp, could). Chọn adapter TTS khi tạo job, hoặc khi rerun từ tts với options.tts.adapter để sinh lại cả video bằng TTS khác. Lượt mới ra output/r{run_no}/ riêng nên so sánh được các bản trên cùng video; mỗi output và mỗi dòng job_metrics ghi tts_adapter. Khoá hệ thống trong benchmark và MOS có dạng <adapter>_m<mức>, ví dụ indextts2_vi_m2. Bộ MOS chính gồm đúng 6 hệ thống: human_ref, indextts2_vi_m2, indextts25_vi_m2, indextts25_vi_m3, f5tts_vi_m2, mms_tts_vie_m1 (mốc thấp); indextts25_vi_m1 và vixtts_m1 chỉ dùng so A/B. Mã lỗi riêng của adapter (REF_TEXT_REQUIRED, INVALID_ADAPTER_PARAMS, ADAPTER_NOT_FOUND, EMPTY_AUDIO...) không dùng làm error.code: runner ánh xạ về mã lỗi khâu (ADAPTER_NOT_FOUND về MODEL_LOAD_FAILED, lỗi sinh giọng không thuộc nhóm khác về TTS_FAILED) và giữ mã gốc trong error.details.adapter_code.

#### Schema Segment

Segment chứa mốc, lời gốc, lời Việt, cờ cảnh báo, version và thông tin giọng.

- `vi_max_chars` = round(duration × max_chars_per_second), ví dụ 46.
- flags tính khi đọc: too_long, overlap, low_confidence (dưới 0.6), address_mismatch.
- `translation.stale=true` khi xưng hô đổi sau dịch; chờ approve ma trận dịch lại.
- `tts` null khi câu chưa sinh giọng; sửa vi thì `tts.stale=true`.
- speed = min(max_atempo, max(1.0, duration / target_duration)); không làm chậm.
- Tổng tăng tốc một câu không vượt `max_total_speedup = 1.3`.

##### ▸ Chi tiết đầy đủ

Segment gồm id, idx, start, end, duration (bằng end - start), speaker (id nhân vật, null trước diarize), addressee (người nghe do address_suggest suy ra: speaker_id hoặc "all", null trước speakers/confirm), text, words [{w, start, end}], vi (null trước translate), vi_max_chars, asr_confidence, flags {too_long, overlap, low_confidence, address_mismatch}, vi_edited, timing_edited, translation {stale}, version, tts. vi_max_chars = round(duration × options.translation.max_chars_per_second) do backend tính, ví dụ round(2.68 × 17) = 46; frontend báo đỏ khi len(vi) > vi_max_chars. flags không lưu thành cột mà tính khi đọc, vì overlap phụ thuộc câu kề: too_long khi len(vi) > vi_max_chars, hoặc khi giọng đã sinh vẫn dài hơn khe dù đã dùng hết ngân sách tăng tốc; overlap khi chồng thời gian với câu kề; low_confidence khi asr_confidence dưới 0.6; address_mismatch do hậu kiểm “áp xưng hô” sau dịch ghi (lưu thành cột) khi câu không dùng đúng từ gọi hoặc tự xưng của ma trận, trang Duyệt phụ đề hiện “Cần kiểm tra”. translation.stale=true khi từ gọi của cặp hoặc tự xưng của người nói đổi sau khi dịch; câu chờ address-matrix/approve dịch lại. vi_edited chỉ bật khi người dùng sửa vi, và keep_manual_edits dựa vào cờ này. timing_edited luôn là false vì không có endpoint sửa start hoặc end. tts null khi câu chưa từng sinh giọng. Nếu có, tts gồm status (pending, running, done, failed), stale, audio_url, duration (độ dài tiếng nói của file đã sinh), target_duration (thời lượng đích của lần sinh gần nhất), duration_mode, speed. Sửa vi, hoặc chuyển câu sang nhân vật khác khi gộp nhân vật, thì tts.stale=true. Mọi độ dài giọng đo bằng một hàm chung speech_span(path, top_db=40) sau khi cắt lặng đầu và cuối. speed là hệ số atempo ở mix: min(max_atempo, max(1.0, duration / target_duration)); câu ngắn hơn khe được đệm lặng, không làm chậm. Ngân sách tăng tốc chung: tích của hệ số tốc độ lúc sinh (mức 1, bằng 1 / duration_factor), hệ số post_stretch và atempo ở mix của một câu không vượt max_total_speedup = 1.3. Câu vẫn dài hơn khe thì có flags.too_long để dịch lại ngắn hơn. Hai câu nói chồng nhau được sinh giọng riêng rồi trộn chồng bằng amix.

#### Schema Speaker

Speaker có tên, quan hệ suy ra, cách chọn giọng và mẫu giọng tham chiếu.

- relation do address_suggest suy ra, chỉ đọc; null trước speakers/confirm.
- voice_mode: clone, clone_per_line hoặc voice (giọng thư viện qua voice_id).
- voice mà thiếu voice_id: confirm trả 422 `SPEAKER_VOICE_MISSING`.
- ref.source: auto, manual hoặc upload.
- Đổi giọng hoặc mẫu thì mọi câu đã có giọng bị `tts.stale=true`.
- Adapter không clone bỏ qua voice_mode và mẫu giọng.

##### ▸ Chi tiết đầy đủ

Speaker gồm id (spk_0), label (SPK_0), name (mặc định “Nhân vật n+1”, người dùng sửa ở trang Thông tin nhân vật), relation {age_group (older, younger hoặc null), gender (male, female hoặc null), role (superior, subordinate hoặc null)}, segment_count, total_speech (giây), voice_mode, voice_id, ref {audio_url, spans [{start, end}], duration, source}. Không có trường giới tính do người dùng nhập: relation do address_suggest suy ra, chỉ đọc, dùng cho dòng mô tả ở ma trận (“Nam · lớn tuổi”, “Nam · trẻ hơn”, “Chưa rõ · cấp trên”) và cho prompt dịch; null trước speakers/confirm. voice_mode là clone (“Giữ giọng gốc của nhân vật”, dùng mẫu cắt từ phim), clone_per_line (“Giọng gốc theo từng câu”: mỗi câu dùng chính đoạn gốc của câu đó làm mẫu giọng, câu quá ngắn hoặc ồn thì lùi về mẫu của nhân vật) hoặc voice (“Chọn một giọng có sẵn”, dùng giọng trong thư viện qua voice_id). voice_mode voice mà voice_id null vẫn lưu được, nghĩa là chưa chọn giọng; speakers/confirm trả 422 SPEAKER_VOICE_MISSING, approve và synthesize coi nhân vật đó là thiếu giọng (422 REVIEW_INCOMPLETE, speakers_without_voice). ref.source là auto (khâu diarize tự cắt), manual (người dùng chọn spans hoặc câu) hoặc upload (tải file lên, spans rỗng). Spans chỉ nằm trong câu của chính nhân vật đó và không chồng lời người khác. Đổi voice_mode, voice_id, hoặc đổi ref khi đang clone hay clone_per_line, thì mọi câu đã có giọng của nhân vật bị tts.stale=true. Adapter TTS không clone (clone=false trong capabilities, ví dụ mms_tts_vie) bỏ qua voice_mode và mẫu giọng.

#### Ánh xạ sang job.json

PostgreSQL là nguồn đúng; runner xuất ra job.json trước khâu và nhập lại sau khâu.

- `seg_00012` ứng với `"id": 12`; `spk_0` ứng với `"SPK_0"`.
- `tts.stale` ứng với cờ `tts_stale`; audio là `tts/12.wav`.
- File có thêm `tts.hash` để biết khi nào cần sinh lại.
- Chỉ version, timing_edited, flags, tts.status là trường riêng của API.
- Khâu đọc file phải bỏ qua trường lạ.

##### ▸ Chi tiết đầy đủ

PostgreSQL là nguồn đúng cho API. Các khâu đọc và ghi /data/jobs/{job_id}/job.json; runner xuất CSDL ra file trước khâu và nhập kết quả sau khâu. Segment: seg_00012 ứng với "id": 12; start, end, text, words, vi, vi_edited, vi_max_chars giữ nguyên tên; speaker spk_0 ứng với "SPK_0"; tts.stale ứng với cờ cấp segment tts_stale; tts.audio_url ứng với tts.audio = "tts/12.wav"; tts.duration, tts.speed, tts.target_duration, tts.duration_mode giữ tên; file có thêm tts.hash. tts.hash = hash(vi, đường dẫn và mtime của file giọng tham chiếu, target_duration, duration_mode, adapter, checkpoint, seed). Các khâu dùng những trường này như sau: translate đọc vi_edited và ghi vi_max_chars; tts đọc tts_stale, ghi tts.target_duration, tts.duration_mode và tts.hash; mix đọc tts.target_duration để tính speed; retranslate ghi tts_stale. Speaker: label là khoá trong speakers của file; ref.audio_url ứng với ref_audio = "refs/SPK_0.wav". File có "video": "input/source.mp4", "background": "stems/bgm.wav" và options (gồm tts.adapter, translation.adapter) để runner chọn adapter. Speaker có thêm relation; segment có addressee, address_mismatch và translation.stale; file có khối address_matrix {version, approved_version, self_terms, cells} theo label SPK_n để khâu translate đọc. translate đọc address_matrix và addressee, ghi address_mismatch và đặt translation.stale=false. Chỉ version, timing_edited, flags và tts.status là trường riêng của API, nằm trong CSDL (flags tính khi đọc). Khâu đọc file phải bỏ qua trường lạ. job.schema.json và fixture job_7k2m9qxa của contract test theo đúng ánh xạ này.

#### Ưu tiên và lịch làm

Priority là phạm vi, lịch giai đoạn là thứ tự làm; dựng đầu-cuối trước, fine-tune sau.

- Đầu GĐ1 chốt OpenAPI nháp, `job.schema.json`, giao diện adapter, hợp đồng auth và credit.
- Cuối GĐ1: chạy qua web, có baseline mọi adapter TTS, chưa có credit.
- GĐ2: các endpoint còn lại, sổ credit, thanh toán thử, khu quản trị, cổng fine-tune.
- Không qua cổng thì giữ `indextts2_vi`, hợp đồng API không đổi.
- GĐ3: tích hợp, đánh giá, demo; đóng băng tính năng và API cuối GĐ3.
- F41, F48, F49, F50–F54, F60–F64 không bao giờ bị cắt.

##### ▸ Chi tiết đầy đủ

priority (must, should, could) là phạm vi chức năng, lịch làm theo giai đoạn là thứ tự làm; hai thứ độc lập. Lịch theo hướng dựng hệ thống chạy đầu-cuối trước rồi mới fine-tune. Đầu GĐ1 chốt OpenAPI nháp, job.schema.json và giao diện adapter. Tiếp theo trong GĐ1, dựng khung backend (FastAPI, PostgreSQL, Celery, runner gọi dubcore.run) và các endpoint của web MVP: auth, POST /jobs, GET /jobs, GET /jobs/{job_id}, luồng SSE events, GET và PATCH speakers ở mức clone, speakers/confirm, ba endpoint ma trận xưng hô cùng tác vụ address_suggest bản đơn giản, GET segments, PATCH segment ở mức sửa vi, approve, cùng outputs, health và capabilities, vì duyệt luôn bật nên Thông tin nhân vật và Ma trận xưng hô nằm trên đường chính; web MVP dựng theo prototype trên các endpoint đó. Cuối GĐ1, hệ thống chạy qua web và có bảng baseline cho mọi adapter TTS. GĐ2 làm các endpoint còn lại: ref-audio, merge, save-as-voice, clone_per_line, voices, retranslate, shorten, synthesize, cancel, rerun kèm đổi adapter, metrics, /me/dashboard, MOS và trang hệ thống; các trang và component web tương ứng làm song song. Cổng kiểm tra sau bản fine-tune thử nằm trong GĐ2: qua cổng thì fine-tune bản chính trong phần còn lại của GĐ2, mỗi checkpoint được đăng ký thành adapter indextts25_vi và hiện trong capabilities.adapters.tts, mức 3 chỉ có khi checkpoint kèm embedding thời lượng; GĐ3 đổi cấu hình mặc định sang checkpoint fine-tune. Không qua cổng thì tts vẫn dùng indextts2_vi và hợp đồng API không đổi. GĐ3 còn gồm tích hợp, đánh giá, job mẫu và triển khai máy demo; đóng băng tính năng và hợp đồng API cuối GĐ3. Phần tài khoản và credit theo cùng hướng. Đầu GĐ1 chốt luôn hợp đồng API của auth, credits, billing, admin cùng các bảng users, credit_ledger, credit_holds, orders, admin_audit_log trong OpenAPI nháp; nếu nhóm đã qua mốc đó thì chốt ngay khi thêm phần này và báo cả nhóm. Trong GĐ1 làm tài khoản email và owner_id (F41, F49), nên web MVP cuối GĐ1 chạy với tài khoản tạo bằng script, chưa có credit. GĐ2 làm sổ credit và đăng ký (F50, F48) ngay sau Chạy lại (F32) và Tạo lại video (F13), rồi báo chi phí, báo hoàn, lịch sử, mua gói thanh toán thử, hoá đơn (F51–F55) và khu quản trị (F60–F64). Trong GĐ3, trước đóng băng, làm tổng quan quản trị, giá và gói, giao dịch (F65–F67); F58 (quên mật khẩu bằng email) và F68 (TOTP bắt buộc cho quản trị) là should, làm trong GĐ3; F57 và F59 là could, chỉ làm khi còn thời gian. F41, F48, F49, F50–F54 và F60–F64 không bao giờ bị cắt.

### Endpoint

87 endpoint

Auth

##### ▸ POST /api/v1/auth/loginĐăng nhập ứng dụng người dùng bằng email và mật khẩu, nhận cookie session. [Must] công khai

Request

```
{
  "email": "minhanh@example.com",
  "password": "matkhau-cua-minh-anh",
  "remember_me": true
}
```

Response

```
200 OK
Set-Cookie: session=eyJ1aWQiOiJ1c3JfNGs4bTJxN3gifQ.k3Jx; Path=/; HttpOnly; SameSite=Lax; Max-Age=604800
(remember_me=false thì không có Max-Age: cookie phiên, hết khi đóng trình duyệt)
{
  "user": {
    "id": "usr_4k8m2q7x",
    "email": "minhanh@example.com",
    "display_name": "Minh Anh",
    "role": "user",
    "status": "active"
  },
  "credits": {
    "balance": 12,
    "held": 5,
    "low_balance": false
  }
}
```

Mã trả về

- 200 Đăng nhập thành công; remember_me=true thì cookie session hạn 7 ngày, false hoặc thiếu thì cookie phiên
- 400 VALIDATION_ERROR: thiếu email hoặc password
- 401 INVALID_CREDENTIALS: sai email hoặc mật khẩu, cùng một câu “Email hoặc mật khẩu chưa đúng” cho cả hai trường hợp, chậm 1 giây
- 403 ACCOUNT_LOCKED: tài khoản đang bị khoá
- 403 FORBIDDEN: tài khoản admin, details.reason use_admin_login (dùng /admin/login)
- 429 RATE_LIMITED: sai 3 lần liên tiếp với cùng email thì tạm dừng 1 phút, details {"retry_after": 60} và header Retry-After; hoặc 20 lần sai trong 15 phút theo IP

API đọc users theo email (lưu chữ thường), so mật khẩu argon2id, kiểm status và role, rồi ký cookie bằng SECRET_KEY (itsdangerous) chứa user_id, loại phiên và session_version; thêm cờ Secure khi chạy HTTPS. Sai thì API chờ 1 giây, tăng bộ đếm Redis theo email (đếm lần sai liên tiếp) và theo IP rồi trả 401 INVALID_CREDENTIALS; lần sai thứ 3 liên tiếp đặt khoá 60 giây, trong lúc khoá mọi lần thử với email đó trả 429, kể cả mật khẩu đúng. Đăng nhập đúng xoá bộ đếm của email. Trang /login hiện “Bạn đợi một chút rồi thử lại nhé” và tự mở lại nút Đăng nhập khi hết retry_after. remember_me ứng với ô “Ghi nhớ tôi trên máy này trong 7 ngày”. Endpoint này không cấp admin_session; quản trị viên dùng POST /api/v1/admin/auth/login.

##### ▸ POST /api/v1/auth/logoutĐăng xuất ứng dụng người dùng, xoá cookie session trên trình duyệt. [Must] cần đăng nhập

Request

```
Không có body.
```

Response

```
204 No Content, không có body.
Set-Cookie: session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0
```

Mã trả về

- 204 Đã xoá cookie session, kể cả khi phiên đã hết hạn

Không có bảng sessions nên đăng xuất chỉ xoá cookie. Muốn thu hồi mọi phiên thì đặt lại mật khẩu qua email (POST /api/v1/auth/password-reset/confirm tăng session_version); khoá tài khoản cũng thu hồi mọi phiên.

##### ▸ GET /api/v1/auth/meThông tin tài khoản đang đăng nhập và số dư credit. [Must] cần đăng nhập

Request

Không có body.

Response

```
{
  "id": "usr_4k8m2q7x",
  "email": "minhanh@example.com",
  "display_name": "Minh Anh",
  "role": "user",
  "status": "active",
  "email_verified": false,
  "credits": {
    "balance": 12,
    "held": 5,
    "low_balance": false
  },
  "created_at": "2026-10-01T02:14:09Z"
}
```

Mã trả về

- 200 Phiên session hợp lệ; gọi bằng X-API-Key thì trả tài khoản hệ thống usr_00000001
- 401 UNAUTHORIZED: chưa đăng nhập, cookie hết hạn, hoặc phiên đã bị thu hồi do đổi mật khẩu hay khoá tài khoản

Frontend gọi khi mở ứng dụng người dùng; nhận 401 thì chuyển sang /login. Chỉ có admin_session thì cũng nhận 401. Trang chấm MOS công khai không gọi endpoint này. Không có trang tài khoản và không có API đổi tên hay đổi mật khẩu.

##### ▸ GET /api/v1/me/dashboardSố liệu cho Trang chủ: số dư, credit đang giữ, credit đã dùng 10 ngày qua, dự án theo trạng thái và 4 dự án gần đây. [Should] cần đăng nhập

Request

```
Không có body.
```

Response

```
{
  "balance": 12,
  "held": {"credits": 5, "jobs": 2},
  "usage_by_day": [
    {"date": "2026-10-01", "credits": 0},
    {"date": "2026-10-02", "credits": 2},
    {"date": "2026-10-03", "credits": 3},
    {"date": "2026-10-04", "credits": 0},
    {"date": "2026-10-05", "credits": 6},
    {"date": "2026-10-06", "credits": 0},
    {"date": "2026-10-07", "credits": 6},
    {"date": "2026-10-08", "credits": 6},
    {"date": "2026-10-09", "credits": 0},
    {"date": "2026-10-10", "credits": 0}
  ],
  "usage_total": 23,
  "status_counts": {"queued": 0, "running": 1, "awaiting_speakers": 1, "awaiting_review": 0, "completed": 4, "failed": 1, "cancelled": 2},
  "total_jobs": 9,
  "recent_jobs": [
    {"id": "job_3t6w9y2b", "title": "Clip tiếng Anh 03", "status": "running", "duration": 95.0, "current_stage": "asr", "thumbnail_url": "/api/v1/jobs/job_3t6w9y2b/outputs/thumbnail", "created_at": "2026-10-08T07:05:00Z"},
    {"id": "job_4n8w2c5r", "title": "Phim mẫu 01", "status": "completed", "duration": 312.48, "current_stage": null, "thumbnail_url": "/api/v1/jobs/job_4n8w2c5r/outputs/thumbnail", "created_at": "2026-10-07T06:02:00Z"},
    {"id": "job_6p9r2t5v", "title": "Phỏng vấn tiếng Anh", "status": "awaiting_speakers", "duration": 146.0, "current_stage": null, "thumbnail_url": "/api/v1/jobs/job_6p9r2t5v/outputs/thumbnail", "created_at": "2026-10-06T09:20:00Z"},
    {"id": "job_5r8t2w6y", "title": "Trailer mới", "status": "failed", "duration": 270.0, "current_stage": null, "error_code": "TTS_FAILED", "thumbnail_url": "/api/v1/jobs/job_5r8t2w6y/outputs/thumbnail", "created_at": "2026-10-06T03:05:00Z"}
  ]
}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED

Một lần gọi đủ cho Trang chủ (F77). usage_by_day là 10 ngày gần nhất tính theo giờ Asia/Ho_Chi_Minh, kể cả hôm nay, mỗi ngày là tổng credit_holds charged theo settled_at; biểu đồ “Credit đã dùng 10 ngày qua” ghi “23 credit · khoảng 23 phút video”. held là khoản đang giữ tạm (5 credit cho 2 video chưa xong), không tính vào biểu đồ. status_counts đếm mọi job của người gọi như GET /jobs; ô “Dự án theo trạng thái” gộp awaiting_speakers và awaiting_review thành “Chờ bạn duyệt”, queued và running thành “Đang xử lý”. recent_jobs là 4 job mới nhất theo created_at, nút Mở dẫn theo trạng thái (Tiến độ, Thông tin nhân vật, Duyệt phụ đề hoặc Xem và tải về). Tài khoản mới chưa có job thì recent_jobs rỗng và trang hiện “Lồng tiếng video đầu tiên của bạn”. Không có trạng thái hệ thống trong response (F39).

Jobs

##### ▸ POST /api/v1/jobsTạo job lồng tiếng từ video tải lên. [Must] cần đăng nhập

Request

```
multipart/form-data
- file: phim_mau_01.mp4 (video/mp4, tối đa 500 MB và 600 giây)
- expected_credits (tuỳ chọn): 6, số credit trang đã báo cho người dùng
- options (tuỳ chọn): chuỗi JSON, trường nào thiếu thì lấy mặc định
{
  "source_lang": "auto",
  "diarize": {
    "enabled": true,
    "min_speakers": null,
    "max_speakers": 4
  },
  "translation": {
    "adapter": "qwen25_hf",
    "max_chars_per_second": 17,
    "glossary": [
      {"src": "老张", "vi": "Lão Trương"}
    ]
  },
  "tts": {
    "adapter": "indextts2_vi",
    "duration_mode": 2,
    "default_voice": "clone"
  },
  "mix": {
    "ducking_db": -12,
    "max_atempo": 1.3,
    "burn_subtitles": false
  }
}
```

Response

```
{
  "id": "job_7k2m9qxa",
  "title": "phim_mau_01",
  "owner_id": "usr_4k8m2q7x",
  "status": "queued",
  "current_stage": null,
  "progress": 0.0,
  "queue_position": 1,
  "cancel_requested": false,
  "detected_lang": null,
  "detected_lang_prob": null,
  "run_no": 1,
  "outputs_stale": false,
  "has_video": true,
  "is_sample": false,
  "archived": false,
  "options": {
    "source_lang": "auto",
    "diarize": {
      "enabled": true,
      "min_speakers": null,
      "max_speakers": 4
    },
    "translation": {
      "adapter": "qwen25_hf",
      "max_chars_per_second": 17,
      "glossary": [
        {"src": "老张", "vi": "Lão Trương"}
      ]
    },
    "tts": {
      "adapter": "indextts2_vi",
      "duration_mode": 2,
      "default_voice": "clone"
    },
    "mix": {
      "ducking_db": -12,
      "max_atempo": 1.3,
      "burn_subtitles": false
    }
  },
  "input": {
    "filename": "phim_mau_01.mp4",
    "size_bytes": 48211967,
    "duration": 312.48
  },
  "counts": {
    "segments": 0,
    "speakers": 0
  },
  "stages": [
    {
      "name": "extract",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "separate",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "asr",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "diarize",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "translate",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "tts",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "mix",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    }
  ],
  "billing": {"kind": "dub", "status": "held", "credits": 6, "run_no": 1, "hold_id": "hld_2m7q4w9c"},
  "credits_spent": 0,
  "error": null,
  "thumbnail_url": null,
  "created_at": "2026-10-07T10:35:02Z",
  "started_at": null,
  "finished_at": null,
  "updated_at": "2026-10-07T10:35:02Z"
}
```

Mã trả về

- 201 Đã tạo job; header Location: /api/v1/jobs/job_7k2m9qxa
- 400 VALIDATION_ERROR: thiếu file, options không phải JSON hợp lệ
- 401 UNAUTHORIZED
- 402 INSUFFICIENT_CREDITS: không đủ credit, details {required, balance, shortfall, suggested_pack_id}; không tạo job
- 409 PRICE_CHANGED: giá máy chủ tính cao hơn expected_credits, details {expected, actual}
- 413 FILE_TOO_LARGE: file trên 500 MB
- 415 UNSUPPORTED_MEDIA_TYPE: không phải mp4, mkv, mov, webm
- 422 INVALID_OPTIONS: ví dụ source_lang "ja"; tts.adapter hoặc translation.adapter không có trong capabilities.adapters hoặc available=false; duration_mode không thuộc duration_modes của adapter TTS đã chọn, ví dụ 3 khi chưa có indextts25_vi
- 422 MEDIA_TOO_LONG: video dài hơn 600 giây
- 422 MEDIA_PROBE_FAILED: details.reason là no_audio_stream hoặc unreadable
- 429 QUEUE_FULL: toàn hệ thống đã có 5 job queued hoặc running, hoặc tài khoản đã có 2 (details.scope system hoặc user); kiểm trước khi giữ credit
- 507 DISK_FULL: ổ /data không đủ chỗ trống

Trước khi đọc body, API kiểm hàng đợi (429 QUEUE_FULL) và chỗ trống của ổ /data (507 DISK_FULL), nên hai lỗi này trả về ngay khi file chưa được nhận. API lưu file vào /data/jobs/{job_id}/input/source.mp4, chạy ffprobe, tạo dòng jobs cùng 7 khâu pending, ghi job.json ban đầu rồi báo orchestrator. Thiếu tts.adapter hoặc translation.adapter thì API điền mặc định từ configs/pipeline.yaml (indextts2_vi, qwen25_hf) trước khi lưu vào jobs.options và job.json. Job thuộc tài khoản đang đăng nhập (owner_id). Sau ffprobe, trong một transaction: kiểm lại hàng đợi (429 QUEUE_FULL, phòng khi hàng đầy trong lúc đang tải), tính giá bằng quote, giá lớn hơn expected_credits thì 409 PRICE_CHANGED, khoá dòng users FOR UPDATE và giữ tạm credit (thiếu thì 402 INSUFFICIENT_CREDITS), rồi tạo job queued; response có billing. Lỗi file và options không giữ credit. Không có tuỳ chọn duyệt: mọi job dừng ở awaiting_speakers sau diarize, rồi ở awaiting_review sau translate. Trang Tải lên và xử lý (/jobs/new) chỉ gửi file, options.source_lang (auto, en hoặc zh theo ô “Ngôn ngữ trong video”; “Ngôn ngữ lồng tiếng” chỉ có Tiếng Việt) và expected_credits tính từ độ dài video; trang không hiện dòng chi phí và không gửi tts.adapter. Request gửi bằng XHR để mục “Tải video lên” của tracker có thanh phần trăm. Nhận 201 thì cùng trang đổi URL sang /jobs/{job_id} (Tiến độ). Nút “Huỷ tải lên” chỉ có khi request chưa xong: trình duyệt gọi abort(), API bỏ phần file đã nhận, không tạo job và không giữ credit; job đã tạo được huỷ bằng POST /api/v1/jobs/{job_id}/cancel (“Huỷ lồng tiếng”). Trang báo bằng lời, không hiện mã lỗi: 402 là thiếu credit kèm nút “Nạp thêm credit”; request đứt giữa chừng thì nút “Tải lên lại” gửi lại từ đầu; 429 QUEUE_FULL là “Hệ thống đang bận, chưa nhận thêm video” với nút “Thử lại”; 422 MEDIA_PROBE_FAILED hoặc MEDIA_TOO_LONG thì trang báo video chưa dùng được, có nút “Về Dự án của tôi”. 413 và 415 hiếm khi tới đây vì form đã kiểm đuôi (MP4, MKV, MOV, WEBM) và dung lượng trước khi gửi.

##### ▸ GET /api/v1/jobsLiệt kê lịch sử job có phân trang, lọc theo trạng thái, tìm theo tên và sắp xếp. [Must] cần đăng nhập

Request

```
Query: ?status=awaiting_speakers,completed&q=phim_mau&sort=newest&page=1&page_size=20
```

Response

```
{
  "items": [
    {
      "id": "job_7k2m9qxa",
      "title": "phim_mau_01",
      "status": "awaiting_speakers",
      "current_stage": null,
      "progress": 0.45,
      "queue_position": null,
      "source_lang": "auto",
      "detected_lang": "zh",
      "duration": 312.48,
      "has_video": true,
      "is_sample": false,
      "archived": false,
      "outputs_stale": false,
      "error_code": null,
      "billing": {"kind": "dub", "status": "held", "credits": 6, "run_no": 1, "hold_id": "hld_2m7q4w9c"},
      "credits_spent": 0,
      "thumbnail_url": "/api/v1/jobs/job_7k2m9qxa/outputs/thumbnail",
      "created_at": "2026-10-07T10:35:02Z",
      "updated_at": "2026-10-07T10:49:40Z"
    },
    {
      "id": "job_4n8w2c5r",
      "title": "Phim mẫu 01",
      "status": "completed",
      "current_stage": null,
      "progress": 1.0,
      "queue_position": null,
      "source_lang": "zh",
      "detected_lang": "zh",
      "duration": 312.48,
      "has_video": true,
      "is_sample": true,
      "archived": false,
      "outputs_stale": false,
      "error_code": null,
      "billing": {"kind": "new_version", "status": "charged", "credits": 6, "run_no": 3, "hold_id": "hld_8v3n5q2s"},
      "credits_spent": 18,
      "thumbnail_url": "/api/v1/jobs/job_4n8w2c5r/outputs/thumbnail",
      "created_at": "2026-10-07T08:12:40Z",
      "updated_at": "2026-10-07T08:41:05Z"
    }
  ],
  "page": 1,
  "page_size": 20,
  "total": 2,
  "status_counts": {"queued": 0, "running": 1, "awaiting_speakers": 1, "awaiting_review": 0, "completed": 4, "failed": 1, "cancelled": 2}
}
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR: status không thuộc 7 trạng thái (queued, running, awaiting_speakers, awaiting_review, completed, failed, cancelled), sort sai giá trị, page nhỏ hơn 1, page_size lớn hơn 100
- 401 UNAUTHORIZED

sort nhận newest (mặc định, created_at giảm dần), oldest (created_at tăng dần), title (tên từ A đến Z, không phân biệt hoa thường) hoặc longest (video dài nhất trước), ứng với ô Sắp xếp của trang Dự án của tôi; sắp ở server nên đúng trên mọi trang kết quả. status_counts đếm mọi job của người gọi theo từng trạng thái, không phụ thuộc status, q và page, để hiện số video trong ô Lọc của Dự án của tôi (Tất cả là tổng; Đang xử lý là queued cộng running, mục đó gửi status=queued,running; Chờ bạn duyệt là awaiting_speakers cộng awaiting_review). Trang chủ dùng GET /api/v1/me/dashboard. status nhận nhiều giá trị ngăn bằng dấu phẩy, q tìm không phân biệt hoa thường trong title và tên file gốc. Mục danh sách là bản rút gọn không có stages và options, error_code là jobs.error.code khi job failed. Nút trên thẻ theo trạng thái: awaiting_speakers mở Thông tin nhân vật, awaiting_review mở Duyệt phụ đề. Chỉ trả job của người gọi, kể cả job mẫu khi người gọi là chủ (tài khoản demo Minh Anh). Mỗi mục có thêm billing của lượt hiện tại và credits_spent (tổng các khoản đã trừ của video).

##### ▸ GET /api/v1/jobs/{job_id}Xem chi tiết job: trạng thái, tiến độ tổng, tuỳ chọn và 7 khâu. [Must] cần đăng nhập

Request

Không có body.

Response

```
{
  "id": "job_7k2m9qxa",
  "title": "phim_mau_01",
  "owner_id": "usr_4k8m2q7x",
  "status": "running",
  "current_stage": "asr",
  "progress": 0.23,
  "queue_position": 1,
  "cancel_requested": false,
  "detected_lang": null,
  "detected_lang_prob": null,
  "run_no": 1,
  "outputs_stale": false,
  "has_video": true,
  "is_sample": false,
  "archived": false,
  "options": {
    "source_lang": "auto",
    "diarize": {
      "enabled": true,
      "min_speakers": null,
      "max_speakers": 4
    },
    "translation": {
      "adapter": "qwen25_hf",
      "max_chars_per_second": 17,
      "glossary": [
        {"src": "老张", "vi": "Lão Trương"}
      ]
    },
    "tts": {
      "adapter": "indextts2_vi",
      "duration_mode": 2,
      "default_voice": "clone"
    },
    "mix": {
      "ducking_db": -12,
      "max_atempo": 1.3,
      "burn_subtitles": false
    }
  },
  "input": {
    "filename": "phim_mau_01.mp4",
    "size_bytes": 48211967,
    "duration": 312.48
  },
  "counts": {
    "segments": 0,
    "speakers": 0
  },
  "address_matrix": null,
  "stages": [
    {
      "name": "extract",
      "status": "done",
      "progress": 1.0,
      "started_at": "2026-10-07T10:35:04Z",
      "finished_at": "2026-10-07T10:35:10Z",
      "elapsed_sec": 6.0,
      "message": null,
      "error": null
    },
    {
      "name": "separate",
      "status": "done",
      "progress": 1.0,
      "started_at": "2026-10-07T10:35:10Z",
      "finished_at": "2026-10-07T10:37:39Z",
      "elapsed_sec": 149.0,
      "message": null,
      "error": null
    },
    {
      "name": "asr",
      "status": "running",
      "progress": 0.42,
      "started_at": "2026-10-07T10:37:40Z",
      "finished_at": null,
      "elapsed_sec": 92.0,
      "message": "Đã nhận dạng 131/312 giây âm thanh",
      "error": null
    },
    {
      "name": "diarize",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "translate",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "tts",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "mix",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    }
  ],
  "billing": {"kind": "dub", "status": "held", "credits": 6, "run_no": 1, "hold_id": "hld_2m7q4w9c"},
  "credits_spent": 0,
  "error": null,
  "thumbnail_url": "/api/v1/jobs/job_7k2m9qxa/outputs/thumbnail",
  "created_at": "2026-10-07T10:35:02Z",
  "started_at": "2026-10-07T10:35:04Z",
  "finished_at": null,
  "updated_at": "2026-10-07T10:39:12Z"
}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác, kể cả job mẫu

stages luôn đủ 7 phần tử theo thứ tự khâu, elapsed_sec của khâu đang chạy là thời gian đã chạy tới lúc đọc. Khi job failed, error của job và của khâu lỗi có dạng {code, message, details} với code là mã lỗi khâu, error của job có thêm details.stage. detected_lang và detected_lang_prob là null cho tới khi asr xong. options.tts.adapter và options.translation.adapter là adapter của lượt hiện tại; adapter của các lượt cũ xem ở outputs và GET /api/v1/jobs/{job_id}/metrics?run_no=. address_matrix là {status, version, approved_version}, null trước speakers/confirm; ví dụ job awaiting_review có {"status": "ready", "version": 4, "approved_version": 4}. Có thêm owner_id, billing (kind, status, credits, run_no, hold_id của lượt hiện tại) và credits_spent.

##### ▸ POST /api/v1/jobs/{job_id}/cancelHuỷ job đang chờ, đang chạy, đang chờ thông tin nhân vật hoặc đang chờ duyệt phụ đề. [Must] cần đăng nhập

Request

```
Không có body.
```

Response

```
{
  "id": "job_7k2m9qxa",
  "status": "running",
  "cancel_requested": true
}
```

Mã trả về

- 202 Job đang running: đã ghi cancel_requested; runner kiểm cờ cancel mỗi giây, gửi SIGTERM cho tiến trình con rồi sau 3 giây gửi SIGKILL, nên khâu dừng trong tối đa 5 giây; khâu dở về pending, rồi job chuyển cancelled và phát job.status
- 200 Job queued, awaiting_speakers hoặc awaiting_review: huỷ ngay, gỡ khỏi hàng đợi và hoàn khoản giữ, body {"id": "job_7k2m9qxa", "status": "cancelled", "cancel_requested": false, "billing": {"kind": "dub", "status": "released", "credits": 6, "run_no": 1, "hold_id": "hld_2m7q4w9c"}}
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 409 JOB_NOT_CANCELLABLE: job đã completed, failed hoặc cancelled

Gọi lại khi cancel_requested đã bật vẫn trả 202 như lần đầu. Huỷ cũng gỡ các task lẻ còn queued của job, kết quả các khâu đã done được giữ để rerun. Khi job thành cancelled, khoản giữ được hoàn (dòng release trong sổ) trong cùng transaction đổi trạng thái và phát credit.updated; trang Tiến độ ghi “6 credit đã được hoàn lại”. Công tắc auto_refund_cancelled trong cài đặt giá tắt thì khoản giữ được chốt thay vì hoàn. Trang Tiến độ dùng endpoint này cho nút “Huỷ lồng tiếng”; trang Thông tin nhân vật, Ma trận xưng hô và Duyệt phụ đề không có nút huỷ.

##### ▸ POST /api/v1/jobs/{job_id}/rerunChạy lại job từ khâu lỗi, hoặc lồng lại và tạo lại video từ khâu tts. [Must] cần đăng nhập

Request

```
{
  "from_stage": "tts",
  "only_stale": false,
  "keep_manual_edits": true,
  "expected_credits": 6,
  "options": {
    "tts": {
      "adapter": "f5tts_vi"
    },
    "mix": {
      "ducking_db": -15
    }
  }
}

Mặc định: from_stage null, only_stale false, keep_manual_edits true, options {}.
```

Response

```
{
  "id": "job_7k2m9qxa",
  "status": "queued",
  "from_stage": "tts",
  "reset_stages": ["tts", "mix"],
  "stale_segments": 142,
  "queue_position": 1,
  "run_no": 2,
  "tts_adapter": "f5tts_vi",
  "billing": {"kind": "new_version", "status": "held", "credits": 6, "run_no": 2, "hold_id": "hld_7w3k5n8r"}
}
```

Mã trả về

- 202 Đã xếp hàng chạy lại; job về queued, run_no tăng 1, jobs.error và stages[].error được xoá
- 400 VALIDATION_ERROR: from_stage không thuộc 7 khâu
- 401 UNAUTHORIZED
- 402 INSUFFICIENT_CREDITS: lượt chạy lại có tính phí mà không đủ credit, details như POST /jobs
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 409 JOB_BUSY: job đang queued hoặc running
- 409 TASK_ALREADY_PENDING: còn task lẻ queued hoặc running, details.task_ids
- 409 JOB_ARCHIVED: job đã dọn sâu, stems/, tts/ và refs/ đã bị xoá nên không đủ file để chạy lại
- 409 PRICE_CHANGED: giá máy chủ tính cao hơn expected_credits, details {expected, actual}
- 409 ADDRESS_MATRIX_NOT_APPROVED: from_stage là translate mà ma trận xưng hô chưa duyệt (approved_version null)
- 422 INVALID_OPTIONS: only_stale khi from_stage khác tts; khâu trước from_stage chưa done hoặc skipped; job awaiting_review mà from_stage đứng sau translate; job awaiting_speakers mà from_stage đứng sau diarize; from_stage null mà không còn khâu failed hoặc pending; options sai schema; tts.adapter hoặc translation.adapter không có trong capabilities.adapters hoặc available=false; duration_mode không thuộc duration_modes của adapter TTS mới; đổi tts.adapter khi from_stage là mix, hoặc đổi translation.adapter khi from_stage đứng sau translate (details.field chỉ trường lỗi)
- 429 QUEUE_FULL: kiểm trước khi giữ credit, details.scope system hoặc user

from_stage null thì chạy từ khâu failed hoặc pending đầu tiên; khâu from_stage và các khâu sau về pending, options được gộp sâu vào options cũ, run_no tăng 1 nên mix ghi ra output/r{run_no}/ mới và giữ bản cũ. Rerun từ tts với only_stale=true giữ nguyên tts/*.wav và chỉ sinh lại câu tts.stale=true hoặc tts_hash khác; tts_hash = hash(vi, đường dẫn và mtime của file giọng tham chiếu, target_duration, duration_mode, adapter, checkpoint, seed). Gửi options.tts.adapter khác adapter cũ (ví dụ f5tts_vi) thì tts_hash của mọi câu đổi, nên cả video được sinh lại bằng TTS mới kể cả khi only_stale=true; stale_segments là số câu sẽ sinh lại. Các bản output/r{n}/ cũ vẫn giữ tới khi dọn dẹp, và mỗi output cùng job_metrics ghi tts_adapter, nên chương đánh giá so được nhiều TTS trên cùng video; giao diện không có chip chọn bản và chỉ hiện bản mới nhất. Rerun từ translate với keep_manual_edits=true giữ vi của câu vi_edited=true, có thể kèm options.translation.adapter để dịch bằng model khác; rerun từ asr hoặc diarize dựng lại toàn bộ segments, nhân vật và ma trận xưng hô, rồi job dừng ở awaiting_speakers; rerun từ translate dùng ma trận đã duyệt. Giao diện không có nút chạy lại từ một khâu tự chọn: web chỉ gọi rerun với from_stage null (“Thử lại”), hoặc từ tts (“Lồng lại bằng giọng khác”, “Lồng lại bằng “Giữ giọng nhân vật”” và “Tạo lại video” với only_stale=true); các dạng khác dùng qua script. Credit theo hàm quote (xem api1.credit_flow): job chờ duyệt dùng lại khoản giữ đang mở; chạy từ tts hoặc mix (kể cả from_stage null rơi vào đó) với khoá giọng <adapter>_m<mức> đã có lượt được trừ trên video này thì tính theo cài đặt rerun_edited (mặc định miễn phí: kind rerender, billing.status free); chạy từ tts với khoá giọng mới thì tính theo cài đặt extra_version (Tính như lồng mới, Giảm một nửa hoặc Miễn phí; kind new_version); còn lại tính như video mới (kind dub). Giá lớn hơn expected_credits thì 409 PRICE_CHANGED.

##### ▸ POST /api/v1/jobs/{job_id}/approveXác nhận đã duyệt phụ đề, bản dịch và giọng, cho job chạy tiếp tts rồi mix. [Must] cần đăng nhập

Request

```
{
  "note": "Đã sửa 6 câu dịch, gán giọng thư viện cho Nhân vật 2"
}
```

Response

```
{
  "id": "job_7k2m9qxa",
  "status": "queued",
  "next_stage": "tts",
  "summary": {
    "segments": 142,
    "vi_edited_segments": 6,
    "speakers": 3,
    "speakers_using_clone": 1,
    "speakers_using_clone_per_line": 1,
    "speakers_using_voice": 1
  },
  "warnings": [
    {
      "code": "VI_TOO_LONG",
      "segment_id": "seg_00031",
      "message": "Bản dịch 52 ký tự, vượt vi_max_chars 46"
    }
  ]
}
```

Mã trả về

- 202 Đã duyệt; job về queued, khâu tts được xếp hàng
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 409 JOB_BUSY: job đang queued hoặc running
- 409 TASK_ALREADY_PENDING: còn task lẻ queued hoặc running, details.task_ids
- 422 INVALID_OPTIONS: job ở awaiting_speakers (ma trận xưng hô chưa duyệt, chưa có bản dịch), completed, failed hoặc cancelled nên không có gì để duyệt, details.field là "status"; hoặc adapter trong options.tts.adapter đã chuyển available=false, details.field là "tts.adapter"
- 422 REVIEW_INCOMPLETE: details {"segments_missing_vi": ["seg_00143"], "segments_bad_time": [], "speakers_without_voice": []}
- 429 QUEUE_FULL

Body tuỳ chọn: nút “Tiếp tục” ở trang Duyệt phụ đề gửi body rỗng vì giao diện không có ô ghi chú, rồi mở hộp “Đang lồng tiếng” (4 bước: “Lưu phụ đề”, “Lồng giọng tiếng Việt”, “Ghép với nhạc nền”, “Xuất video MP4”) theo stage.progress và tự mở trang Hoàn thành khi job completed, không qua trang Tiến độ; note chỉ dùng khi gọi bằng script và được lưu vào job_events để lưu vết. Lỗi chặn gồm câu thiếu vi, câu có start >= end hoặc ngoài độ dài video, nhân vật clone hoặc clone_per_line chưa có refs/SPK_n.wav và nhân vật voice mà voice_id null; câu có vi quá dài chỉ sinh cảnh báo VI_TOO_LONG; trang Duyệt phụ đề nhắc các câu này trước khi gọi, người dùng bấm “Rút gọn giúp tôi” (shorten) hoặc vẫn lồng tiếng. Câu có flags.address_mismatch không chặn, trang hiện “Cần kiểm tra”. Adapter TTS của job không clone (clone=false, ví dụ mms_tts_vie) thì bỏ qua kiểm tra giọng của nhân vật. Khâu tts sau đó chạy bằng options.tts.adapter của job. Không giữ thêm credit vì dùng khoản giữ lúc tạo job, nên không trả 402. Áp cả giới hạn 2 job mỗi tài khoản của hàng đợi (429 QUEUE_FULL với details.scope user).

##### ▸ DELETE /api/v1/jobs/{job_id}Xoá job cùng toàn bộ dữ liệu và thư mục file của nó. [Should] cần đăng nhập

Request

```
Không có body.
```

Response

```
204 No Content, không có body.
```

Mã trả về

- 204 Đã xoá
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 409 JOB_BUSY: job đang queued hoặc running, phải huỷ trước
- 409 TASK_ALREADY_PENDING: còn task lẻ queued hoặc running, details.task_ids
- 409 SAMPLE_JOB_PROTECTED: job mẫu (is_sample=true) không xoá được, kể cả với chủ; người khác nhận 404

Xoá dòng jobs (khâu, segments, speakers, tasks, job_metrics, job_events xoá theo CASCADE) và thư mục /data/jobs/{job_id}/, không đụng tới các bảng MOS và /data/voices/. Không có tham số force. Job awaiting_speakers hoặc awaiting_review còn khoản giữ thì khoản đó được hoàn trước khi xoá, trong cùng transaction. Dòng sổ credit vẫn giữ vì credit_holds lưu job_title lúc giữ và job_id không có khoá ngoại.

##### ▸ GET /api/v1/jobs/{job_id}/eventsLuồng Server-Sent Events đẩy trạng thái, tiến độ và thay đổi của job về trình duyệt. [Must] cần đăng nhập

Request

```
Header: Accept: text/event-stream
Header tuỳ chọn: Last-Event-ID: 1791369552000-0
Cookie phiên do trình duyệt tự gửi vì cùng origin.
```

Response

```
HTTP/1.1 200 OK
Content-Type: text/event-stream
Cache-Control: no-cache

retry: 3000

event: job.status
data: {"job_id": "job_7k2m9qxa", "status": "running", "previous": null, "progress": 0.23, "current_stage": "asr", "queue_position": 1, "cancel_requested": false, "run_no": 1, "outputs_stale": false, "error": null, "at": "2026-10-07T10:39:12Z"}

id: 1791369553000-0
event: stage.progress
data: {"job_id": "job_7k2m9qxa", "stage": "asr", "progress": 0.43, "job_progress": 0.24, "message": "Đã nhận dạng 134/312 giây âm thanh", "at": "2026-10-07T10:39:13Z"}

id: 1791370210000-0
event: address_matrix.updated
data: {"job_id": "job_7k2m9qxa", "version": 1, "status": "ready", "approved_version": null, "stale_segments": 0, "at": "2026-10-07T10:50:10Z"}

event: ping
data: {"at": "2026-10-07T10:50:25Z"}
```

Mã trả về

- 200 Mở luồng
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác

Mỗi lần kết nối, server gửi trước một job.status ảnh chụp không có id, rồi gửi bù các sự kiện sau Last-Event-ID từ Redis Stream events:{job_id}, sau đó đẩy sự kiện mới; ping cũng không có id. Luồng giữ mở ở mọi trạng thái vì task lẻ vẫn chạy khi job completed, frontend tự đóng khi rời trang và chuyển sang gọi GET /api/v1/jobs/{job_id} mỗi 3 giây nếu SSE lỗi liên tục. Kiểm chủ job trước khi mở luồng. Có thêm sự kiện credit.updated khi khoản giữ của job đổi trạng thái và address_matrix.updated khi ma trận xưng hô có gợi ý, được lưu hoặc được duyệt (xem quy ước SSE và mục sự kiện). Hộp xử lý giữa các bước (“Đang chuẩn bị ma trận xưng hô”, “Đang dịch phụ đề”, “Đang lồng tiếng”) và tracker 5 mục của trang Tiến độ đều đọc luồng này.

##### ▸ GET /api/v1/jobs/{job_id}/exportTải file JSON chung (job.json) của job để lưu, chấm điểm hoặc chạy module ngoài web. [Should] cần đăng nhập

Request

Không có body.

Response

```
{
  "schema_version": "1.0",
  "job_id": "job_7k2m9qxa",
  "video": "input/source.mp4",
  "source_lang": "zh",
  "background": "stems/bgm.wav",
  "options": {
    "source_lang": "auto",
    "diarize": {
      "enabled": true,
      "min_speakers": null,
      "max_speakers": 4
    },
    "translation": {
      "adapter": "qwen25_hf",
      "max_chars_per_second": 17,
      "glossary": [
        {"src": "老张", "vi": "Lão Trương"}
      ]
    },
    "tts": {
      "adapter": "indextts2_vi",
      "duration_mode": 2,
      "default_voice": "clone"
    },
    "mix": {
      "ducking_db": -12,
      "max_atempo": 1.3,
      "burn_subtitles": false
    }
  },
  "speakers": {
    "SPK_0": {
      "name": "Lão Trương",
      "relation": {"age_group": "older", "gender": "male", "role": null},
      "ref_audio": "refs/SPK_0.wav",
      "voice_mode": "clone",
      "voice_id": null
    },
    "SPK_1": {
      "name": "Nhân vật 2",
      "relation": {"age_group": "younger", "gender": "male", "role": null},
      "ref_audio": "refs/SPK_1.wav",
      "voice_mode": "voice",
      "voice_id": "voice_3h8d1x7k"
    },
    "SPK_2": {
      "name": "Nhân vật 3",
      "relation": {"age_group": null, "gender": null, "role": "superior"},
      "ref_audio": "refs/SPK_2.wav",
      "voice_mode": "clone",
      "voice_id": null
    }
  },
  "address_matrix": {
    "version": 4,
    "approved_version": 4,
    "self_terms": {"SPK_0": "tôi", "SPK_1": "tôi", "SPK_2": "tôi"},
    "cells": [
      {"from": "SPK_0", "to": "SPK_1", "term": "anh", "suggested_term": "anh", "edited": false, "line_count": 31},
      {"from": "SPK_1", "to": "SPK_0", "term": "ông", "suggested_term": "ông", "edited": false, "line_count": 38}
    ]
  },
  "segments": [
    {
      "id": 12,
      "start": 83.42,
      "end": 86.10,
      "speaker": "SPK_0",
      "addressee": "SPK_1",
      "text": "你怎么现在才来？",
      "words": [
        {"w": "你", "start": 83.42, "end": 83.66},
        {"w": "怎么", "start": 83.66, "end": 84.18},
        {"w": "现在", "start": 84.18, "end": 84.80},
        {"w": "才", "start": 84.80, "end": 85.12},
        {"w": "来", "start": 85.12, "end": 86.10}
      ],
      "vi": "Sao giờ anh mới tới?",
      "vi_edited": false,
      "vi_max_chars": 46,
      "address_mismatch": false,
      "translation": {"stale": false},
      "tts_stale": false,
      "tts": {
        "audio": "tts/12.wav",
        "duration": 2.61,
        "target_duration": 2.68,
        "duration_mode": 2,
        "speed": 1.0,
        "hash": "5d41a9c27e3b8f06"
      }
    },
    {
      "id": 13,
      "start": 86.40,
      "end": 88.95,
      "speaker": "SPK_1",
      "addressee": "SPK_0",
      "text": "路上堵车了，对不起。",
      "words": [
        {"w": "路上", "start": 86.40, "end": 86.82},
        {"w": "堵车", "start": 86.82, "end": 87.35},
        {"w": "了", "start": 87.35, "end": 87.50},
        {"w": "对不起", "start": 87.80, "end": 88.95}
      ],
      "vi": "Đường kẹt xe quá, xin lỗi nhé.",
      "vi_edited": false,
      "vi_max_chars": 43,
      "address_mismatch": false,
      "translation": {"stale": false},
      "tts_stale": false,
      "tts": {
        "audio": "tts/13.wav",
        "duration": 2.47,
        "target_duration": 2.55,
        "duration_mode": 2,
        "speed": 1.0,
        "hash": "a07c3e9b14d2f68e"
      }
    }
  ]
}
```

Mã trả về

- 200 Trả file; Content-Type: application/json; Content-Disposition: attachment; filename="phim_mau_01.json"
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác

API dựng job.json từ CSDL lúc gọi nên luôn có chỉnh sửa mới nhất, schema theo job.schema.json và mọi đường dẫn tương đối với /data/jobs/{job_id}/. Segment có vi_edited, vi_max_chars, tts_stale, và khối tts có target_duration, duration_mode, hash, vì các khâu đọc và ghi những trường này; version, timing_edited, flags, tts.status không xuất ra file. options gồm tts.adapter và translation.adapter của lượt hiện tại. speakers có relation, segment có addressee, address_mismatch và translation.stale, address_matrix rút gọn còn 2 trong 9 ô. Ví dụ rút gọn còn 2 trong 142 câu; khâu chưa chạy thì trường tương ứng là null (vi null, tts null). Giao diện người dùng không có nút tải job.json; endpoint này dùng qua API và script (F44).

##### ▸ POST /api/v1/jobs/importTạo job mới từ video và một job.json có sẵn, bỏ qua asr và translate khi file đã có dữ liệu. [Could] chỉ quản trị viên

Request

```
multipart/form-data
- file: phim_mau_01.mp4 (video/mp4, tối đa 500 MB và 600 giây)
- job_json: phim_mau_01.json (application/json, file JSON chung, tối đa 5 MB)
- options (tuỳ chọn): chuỗi JSON, gộp đè lên options trong file
{
  "tts": {
    "duration_mode": 1
  }
}
```

Response

```
{
  "id": "job_2b8n4r1t",
  "title": "phim_mau_01",
  "status": "queued",
  "current_stage": null,
  "progress": 0.35,
  "queue_position": 2,
  "cancel_requested": false,
  "detected_lang": "zh",
  "detected_lang_prob": null,
  "run_no": 1,
  "outputs_stale": false,
  "has_video": true,
  "is_sample": false,
  "archived": false,
  "options": {
    "source_lang": "zh",
    "diarize": {
      "enabled": true,
      "min_speakers": null,
      "max_speakers": 4
    },
    "translation": {
      "adapter": "qwen25_hf",
      "max_chars_per_second": 17,
      "glossary": [
        {"src": "老张", "vi": "Lão Trương"}
      ]
    },
    "tts": {
      "adapter": "indextts2_vi",
      "duration_mode": 1,
      "default_voice": "clone"
    },
    "mix": {
      "ducking_db": -12,
      "max_atempo": 1.3,
      "burn_subtitles": false
    }
  },
  "input": {
    "filename": "phim_mau_01.mp4",
    "size_bytes": 48211967,
    "duration": 312.48
  },
  "counts": {
    "segments": 142,
    "speakers": 3
  },
  "stages": [
    {
      "name": "extract",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "separate",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "asr",
      "status": "skipped",
      "progress": 1.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "diarize",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "translate",
      "status": "skipped",
      "progress": 1.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "tts",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "mix",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    }
  ],
  "error": null,
  "thumbnail_url": null,
  "created_at": "2026-10-07T11:02:15Z",
  "started_at": null,
  "finished_at": null,
  "updated_at": "2026-10-07T11:02:15Z"
}
```

Mã trả về

- 201 Đã tạo job; header Location: /api/v1/jobs/job_2b8n4r1t
- 400 VALIDATION_ERROR: job_json sai job.schema.json, details.fields chỉ đường dẫn trường lỗi như segments[3].start
- 401 UNAUTHORIZED
- 403 FORBIDDEN: có phiên nhưng không phải quản trị viên
- 413 FILE_TOO_LARGE: video trên 500 MB hoặc job_json trên 5 MB
- 415 UNSUPPORTED_MEDIA_TYPE
- 422 INVALID_OPTIONS
- 422 MEDIA_TOO_LONG
- 422 MEDIA_PROBE_FAILED
- 429 QUEUE_FULL
- 507 DISK_FULL

Dùng để nạp kết quả chạy ngoài web hoặc so sánh A/B trên cùng bản dịch; extract và separate luôn chạy lại để có stems, asr skipped khi mọi câu có text, translate skipped khi mọi câu có vi. diarize chỉ cắt lại refs theo speaker có sẵn trong file và kết thúc done, tts cũ trong file bị bỏ qua. Nếu translate skipped thì job bỏ qua awaiting_speakers và ma trận xưng hô, đi thẳng tới awaiting_review; nếu translate phải chạy thì job dừng ở awaiting_speakers như job thường. options trong file hoặc trong form thiếu tts.adapter, translation.adapter thì lấy mặc định từ configs/pipeline.yaml. Chỉ gọi bằng X-API-Key hoặc phiên quản trị (admin_session); job thuộc tài khoản hệ thống usr_00000001, billing_kind exempt, không ghi sổ credit.

##### ▸ GET /api/v1/jobs/{job_id}/metricsXem chỉ số tự động của một lượt chạy: adapter TTS, thời gian từng khâu, sai lệch thời lượng giọng, tốc độ atempo, độ to, UTMOS, độ giống giọng và CER tiếng Việt. [Should] cần đăng nhập

Request

```
Query tuỳ chọn: ?run_no=1 (mặc định lượt mới nhất)
```

Response

```
{
  "job_id": "job_7k2m9qxa",
  "run_no": 1,
  "tts_adapter": "indextts2_vi",
  "system": "indextts2_vi_m2",
  "segments": 142,
  "stages": {
    "extract": 6.0,
    "separate": 149.0,
    "asr": 186.4,
    "diarize": 48.2,
    "translate": 483.1,
    "tts": 655.3,
    "mix": 41.8
  },
  "duration": {
    "mean_abs_error": 0.11,
    "p95_abs_error": 0.34,
    "within_10_percent": 0.91,
    "max_atempo": 1.3,
    "max_total_speedup": 1.3,
    "atempo_applied": 17,
    "over_max_atempo": 0.04,
    "overflow_sec_mean": 0.21
  },
  "speed": {
    "min": 1.0,
    "max": 1.3,
    "mean": 1.03
  },
  "loudness": {
    "target_lufs": -16.0,
    "integrated_lufs": -16.3
  },
  "utmos": {
    "mean": 3.71
  },
  "speaker_similarity": {
    "mean": 0.61,
    "by_speaker": {
      "spk_0": 0.66,
      "spk_1": 0.58,
      "spk_2": 0.61
    }
  },
  "cer_vi": {
    "mean": 0.08
  },
  "address": {
    "term_adherence": 0.97,
    "mismatch_segments": 4
  },
  "computed_at": "2026-10-07T11:20:44Z"
}
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR: run_no không phải số nguyên dương
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác

tts_adapter là options.tts.adapter của lượt; system là khoá <adapter>_m<mức> theo options.tts.duration_mode của lượt, dùng chung với benchmark và MOS. Giao diện người dùng không gọi endpoint này (không có thẻ chất lượng trên trang Xem và tải về); chương đánh giá và script so nhiều TTS trên cùng video bằng cách gọi với từng run_no. duration so |tts.duration - target_duration| của từng câu, với tts.duration đo bằng speech_span(path, top_db=40); over_max_atempo là tỉ lệ câu cần tổng tăng tốc lớn hơn max_total_speedup (các câu này có flags.too_long) và overflow_sec_mean là số giây tràn trung bình của các câu đó. loudness.target_lufs đọc từ cấu hình mix (mặc định -16 LUFS), integrated_lufs đo trên output/r{run_no}/vi_audio.wav. stages lấy từ elapsed_sec. Thời gian và sai lệch thời lượng ghi ngay khi mix xong; utmos, speaker_similarity và cer_vi (CER giữa vi và bản nhận dạng lại giọng Việt) do python -m dubcore.bench score ghi vào job_metrics, kết quả chi tiết ở /data/eval/runs/{run_id}/. address.term_adherence là tỉ lệ câu dùng đúng từ gọi và tự xưng theo ma trận (hậu kiểm của khâu translate), mismatch_segments là số câu có flags.address_mismatch; độ đúng người nghe (addressee accuracy) cần nhãn tay nên chỉ có trong báo cáo python -m dubcore.bench report. Nhóm chưa có dữ liệu trả null. WER, BLEU, COMET cần bản chuẩn trong /data/eval/bench/{suite}/ nên chỉ có trong báo cáo python -m dubcore.bench report, không qua API.

Segments

##### ▸ GET /api/v1/jobs/{job_id}/segmentsLiệt kê câu thoại của job cho trình sửa phụ đề, mặc định trả hết tới 1000 câu. [Must] cần đăng nhập

Request

```
Query tuỳ chọn: page (mặc định 1), page_size (mặc định và tối đa 1000), speaker=spk_0, flag=too_long|overlap|low_confidence|address_mismatch, stale=true|false.
Ví dụ: ?page=1&page_size=1000
```

Response

```
{
  "items": [
    {
      "id": "seg_00012",
      "idx": 12,
      "start": 83.42,
      "end": 86.10,
      "duration": 2.68,
      "speaker": "spk_0",
      "addressee": "spk_1",
      "text": "你怎么现在才来？",
      "words": [
        {"w": "你", "start": 83.42, "end": 83.66},
        {"w": "怎么", "start": 83.66, "end": 84.18},
        {"w": "现在", "start": 84.18, "end": 84.80},
        {"w": "才", "start": 84.80, "end": 85.12},
        {"w": "来", "start": 85.12, "end": 86.10}
      ],
      "vi": "Sao giờ anh mới tới?",
      "vi_max_chars": 46,
      "asr_confidence": 0.87,
      "flags": {
        "too_long": false,
        "overlap": false,
        "low_confidence": false,
        "address_mismatch": false
      },
      "vi_edited": false,
      "timing_edited": false,
      "translation": {"stale": false},
      "version": 3,
      "tts": {
        "status": "done",
        "stale": false,
        "audio_url": "/api/v1/jobs/job_7k2m9qxa/segments/seg_00012/audio?kind=tts",
        "duration": 2.61,
        "target_duration": 2.68,
        "duration_mode": 2,
        "speed": 1.0
      }
    },
    {
      "id": "seg_00013",
      "idx": 13,
      "start": 86.40,
      "end": 88.95,
      "duration": 2.55,
      "speaker": "spk_1",
      "addressee": "spk_0",
      "text": "路上堵车了，对不起。",
      "words": [
        {"w": "路上", "start": 86.40, "end": 86.82},
        {"w": "堵车", "start": 86.82, "end": 87.35},
        {"w": "了", "start": 87.35, "end": 87.50},
        {"w": "对不起", "start": 87.80, "end": 88.95}
      ],
      "vi": "Đường kẹt xe quá, xin lỗi nhé.",
      "vi_max_chars": 43,
      "asr_confidence": 0.91,
      "flags": {
        "too_long": false,
        "overlap": false,
        "low_confidence": false,
        "address_mismatch": false
      },
      "vi_edited": false,
      "timing_edited": false,
      "translation": {"stale": false},
      "version": 2,
      "tts": {
        "status": "done",
        "stale": false,
        "audio_url": "/api/v1/jobs/job_7k2m9qxa/segments/seg_00013/audio?kind=tts",
        "duration": 2.47,
        "target_duration": 2.55,
        "duration_mode": 2,
        "speed": 1.0
      }
    }
  ],
  "page": 1,
  "page_size": 1000,
  "total": 142
}
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR: flag hoặc stale sai giá trị, page_size lớn hơn 1000
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác

Sắp theo start tăng dần; câu có sau khâu asr, trước diarize thì speaker null, trước translate thì vi null, câu chưa từng sinh giọng thì tts null, trước speakers/confirm thì addressee null. Job awaiting_speakers vẫn đọc được danh sách (vi null) để trang Thông tin nhân vật hiện lời của từng nhân vật. Ví dụ rút gọn còn 2 trong 142 câu; trình sửa tải hết một lần, hiển thị bằng danh sách ảo và áp segment.updated vào cache TanStack Query.

##### ▸ GET /api/v1/jobs/{job_id}/segments/{seg_id}Xem một câu thoại. [Should] cần đăng nhập

Request

Không có body.

Response

```
{
  "id": "seg_00013",
  "idx": 13,
  "start": 86.40,
  "end": 88.95,
  "duration": 2.55,
  "speaker": "spk_1",
  "addressee": "spk_0",
  "text": "路上堵车了，对不起。",
  "words": [
    {"w": "路上", "start": 86.40, "end": 86.82},
    {"w": "堵车", "start": 86.82, "end": 87.35},
    {"w": "了", "start": 87.35, "end": 87.50},
    {"w": "对不起", "start": 87.80, "end": 88.95}
  ],
  "vi": "Đường kẹt xe quá, xin lỗi nhé.",
  "vi_max_chars": 43,
  "asr_confidence": 0.91,
  "flags": {
    "too_long": false,
    "overlap": false,
    "low_confidence": false,
    "address_mismatch": false
  },
  "vi_edited": false,
  "timing_edited": false,
  "translation": {"stale": false},
  "version": 2,
  "tts": {
    "status": "done",
    "stale": false,
    "audio_url": "/api/v1/jobs/job_7k2m9qxa/segments/seg_00013/audio?kind=tts",
    "duration": 2.47,
    "target_duration": 2.55,
    "duration_mode": 2,
    "speed": 1.0
  }
}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SEGMENT_NOT_FOUND

Schema giống phần tử items của danh sách. Frontend gọi lại khi cần đọc một câu sau task lẻ mà luồng SSE bị gián đoạn.

##### ▸ PATCH /api/v1/jobs/{job_id}/segments/{seg_id}Sửa lời tiếng Việt (vi) của một câu. [Must] cần đăng nhập

Request

```
{
  "vi": "Sao giờ này anh mới tới?",
  "version": 3
}
```

Response

```
{
  "id": "seg_00012",
  "idx": 12,
  "start": 83.42,
  "end": 86.10,
  "duration": 2.68,
  "speaker": "spk_0",
  "addressee": "spk_1",
  "text": "你怎么现在才来？",
  "words": [
    {"w": "你", "start": 83.42, "end": 83.66},
    {"w": "怎么", "start": 83.66, "end": 84.18},
    {"w": "现在", "start": 84.18, "end": 84.80},
    {"w": "才", "start": 84.80, "end": 85.12},
    {"w": "来", "start": 85.12, "end": 86.10}
  ],
  "vi": "Sao giờ này anh mới tới?",
  "vi_max_chars": 46,
  "asr_confidence": 0.87,
  "flags": {
    "too_long": false,
    "overlap": false,
    "low_confidence": false,
    "address_mismatch": false
  },
  "vi_edited": true,
  "timing_edited": false,
  "translation": {"stale": false},
  "version": 4,
  "tts": {
    "status": "done",
    "stale": true,
    "audio_url": "/api/v1/jobs/job_7k2m9qxa/segments/seg_00012/audio?kind=tts",
    "duration": 2.61,
    "target_duration": 2.68,
    "duration_mode": 2,
    "speed": 1.0
  }
}
```

Mã trả về

- 200 Đã lưu
- 400 VALIDATION_ERROR: thiếu version, gửi trường khác ngoài vi như text, start, end, speaker hay words
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SEGMENT_NOT_FOUND
- 409 JOB_NOT_REVIEWABLE: job đang queued hoặc running, hoặc awaiting_speakers (details.reason translate_pending)
- 409 VERSION_CONFLICT: details.current là segment hiện tại
- 409 JOB_ARCHIVED

Chỉ nhận vi và version bắt buộc, vì trang Duyệt phụ đề chỉ cho sửa lời tiếng Việt; câu gốc, mốc thời gian và nhân vật của câu chỉ để đọc. Sửa vi thì vi_edited=true, translation.stale=false, tts.stale=true nếu câu đã có giọng, và nếu job đã completed thì jobs.outputs_stale=true. Trang Duyệt phụ đề tự lưu sau khi người dùng ngừng gõ; nút Hoàn tác trả lại lời cũ cũng bằng endpoint này. Route nằm ở routers/segments.py.

##### ▸ POST /api/v1/jobs/{job_id}/segments/{seg_id}/retranslateDịch một câu bằng adapter dịch của job (mặc định qwen25_hf, Qwen2.5-7B-Instruct), vừa với vi_max_chars. [Should] cần đăng nhập

Request

```
Không có body.
```

Response

```
{
  "task_id": "task_m7c3v8wq",
  "action": "retranslate",
  "status": "queued",
  "job_id": "job_7k2m9qxa",
  "segment_id": "seg_00012",
  "queue_position": 1,
  "eta_hint": "Đang chờ khâu asr của job_5r7t2v9c xong, sau đó nạp model khoảng 30 giây"
}
```

Mã trả về

- 202 Đã xếp hàng task
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SEGMENT_NOT_FOUND
- 409 JOB_NOT_REVIEWABLE: job queued, running hoặc awaiting_speakers
- 409 TASK_ALREADY_PENDING: câu đang có task retranslate chưa xong
- 409 JOB_ARCHIVED
- 503 GPU_UNAVAILABLE: GPU worker offline

Worker chạy python -m dubcore.run retranslate --job-dir /data/jobs/job_7k2m9qxa --segments seg_00012, bằng adapter trong options.translation.adapter của job, gom các task đang chờ cùng job và cùng model vào một lần; prompt có 2 câu trước và 2 câu sau làm ngữ cảnh, giới hạn vi_max_chars, người nói, người nghe (addressee), từ gọi và từ tự xưng của cặp theo ma trận đã duyệt; sau đó chạy hậu kiểm xưng hô và đặt flags.address_mismatch. Xong thì ghi đè vi, đặt vi_edited=false và translation.stale=false, tăng version, đặt tts.stale=true nếu câu đã có giọng, rồi phát segment.updated và task.updated. Trang Duyệt phụ đề gọi endpoint này khi người dùng bấm Dịch giúp tôi ở câu chưa có lời tiếng Việt (trong lúc chờ, câu hiện Đang dịch câu này); “Rút gọn giúp tôi” dùng endpoint shorten. address-matrix/approve dùng cùng tác vụ này để dịch lại các câu translation.stale=true. Có kết quả thì người dùng nghe thử, hoặc bấm Hoàn tác để trả lại lời cũ bằng PATCH segment.

##### ▸ POST /api/v1/jobs/{job_id}/segments/{seg_id}/shortenRút gọn lời tiếng Việt của một câu quá dài (“Rút gọn giúp tôi”), giữ xưng hô theo ma trận. [Should] cần đăng nhập

Request

```
Không có body.
```

Response

```
{
  "task_id": "task_6v2n8k4p",
  "action": "shorten",
  "status": "queued",
  "job_id": "job_7k2m9qxa",
  "segment_id": "seg_00031",
  "queue_position": 1,
  "eta_hint": "Đang nạp model, khoảng 30 giây"
}
```

Mã trả về

- 202 Đã xếp hàng task
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SEGMENT_NOT_FOUND
- 409 JOB_NOT_REVIEWABLE: job queued, running hoặc awaiting_speakers
- 409 TASK_ALREADY_PENDING: câu đang có task shorten hoặc retranslate chưa xong
- 409 JOB_ARCHIVED
- 422 REVIEW_INCOMPLETE: câu chưa có vi, details {"segments_missing_vi": ["seg_00031"]}
- 503 GPU_UNAVAILABLE: GPU worker offline

Trang Duyệt phụ đề gọi khi người dùng bấm “Rút gọn giúp tôi” ở câu hơi dài (flags.too_long hoặc cảnh báo VI_TOO_LONG, ví dụ seg_00031 có 52 ký tự, vi_max_chars 46). Worker chạy python -m dubcore.run shorten --job-dir /data/jobs/job_7k2m9qxa --segments seg_00031 bằng adapter trong options.translation.adapter của job; prompt có câu gốc, lời Việt hiện tại, 2 câu trước và sau, vi_max_chars, người nói, người nghe, từ gọi và từ tự xưng của cặp, yêu cầu giữ nghĩa và giữ đúng xưng hô. Xong thì ghi vi mới, đặt vi_edited=false, tăng version, tts.stale=true nếu câu đã có giọng, rồi phát segment.updated và task.updated; result {"vi": "Sao giờ mới tới?", "previous_vi": "Sao giờ này anh mới chịu tới đây vậy hả?", "still_too_long": false}. Kết quả vẫn dài hơn vi_max_chars thì giữ flags.too_long và still_too_long=true. Hoàn tác bằng PATCH segment với previous_vi. Miễn phí, không ghi sổ credit.

##### ▸ POST /api/v1/jobs/{job_id}/segments/shortenRút gọn lời tiếng Việt của nhiều câu trong một lần (“Rút gọn giúp tôi” cho các câu đang chọn). [Should] cần đăng nhập

Request

```
{
  "segment_ids": ["seg_00031", "seg_00058", "seg_00104"]
}
```

Response

```
{
  "task_id": "task_4h7k2m9q",
  "action": "shorten",
  "status": "queued",
  "job_id": "job_7k2m9qxa",
  "segment_ids": ["seg_00031", "seg_00058", "seg_00104"],
  "queue_position": 1,
  "eta_hint": "Đang nạp model, khoảng 30 giây"
}
```

Mã trả về

- 202 Đã xếp hàng một task cho cả lô
- 400 VALIDATION_ERROR: segment_ids rỗng, có id trùng hoặc hơn 200 câu
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SEGMENT_NOT_FOUND: details.segment_ids liệt kê id không có
- 409 JOB_NOT_REVIEWABLE: job queued, running hoặc awaiting_speakers
- 409 TASK_ALREADY_PENDING: có câu đang có task shorten hoặc retranslate chưa xong, details.segment_ids
- 409 JOB_ARCHIVED
- 422 REVIEW_INCOMPLETE: có câu chưa có vi, details.segments_missing_vi
- 503 GPU_UNAVAILABLE: GPU worker offline

Một task cho cả lô nên model chỉ nạp một lần. Mỗi câu xong được ghi như shorten một câu và phát segment.updated; task.updated có progress {done, total}. result {"items": [{"segment_id": "seg_00031", "vi": "Sao giờ mới tới?", "previous_vi": "Sao giờ này anh mới chịu tới đây vậy hả?", "still_too_long": false}]}. Web gọi khi người dùng chọn nhiều câu hơi dài rồi bấm “Rút gọn giúp tôi”, hoặc từ lời nhắc các câu quá dài trước khi bấm “Tiếp tục”. Câu lỗi riêng lẻ không làm hỏng cả lô: câu đó giữ lời cũ và có mặt trong result.failed. Miễn phí.

##### ▸ POST /api/v1/jobs/{job_id}/segments/{seg_id}/synthesizeTạo giọng Việt mới cho một câu bằng thiết lập giọng của job. [Should] cần đăng nhập

Request

```
Không có body.
```

Response

```
{
  "task_id": "task_k2p9x4mz",
  "action": "synthesize",
  "status": "queued",
  "job_id": "job_7k2m9qxa",
  "segment_id": "seg_00012",
  "queue_position": 1,
  "eta_hint": "Đang nạp model, khoảng 30 giây"
}
```

Mã trả về

- 202 Đã xếp hàng task
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SEGMENT_NOT_FOUND
- 409 JOB_NOT_REVIEWABLE
- 409 TASK_ALREADY_PENDING: câu đang có task synthesize chưa xong
- 409 JOB_ARCHIVED
- 422 REVIEW_INCOMPLETE: câu chưa có vi hoặc nhân vật chưa có giọng, details cùng dạng với approve
- 503 GPU_UNAVAILABLE: GPU worker offline

Không nhận tham số: duration_mode lấy từ options.tts.duration_mode, target_duration = end - start, giọng theo speaker hiện tại (mẫu clone, đoạn gốc của chính câu đó khi clone_per_line, hoặc voice_id) và sinh bằng adapter trong options.tts.adapter của job, tức là cùng thiết lập khâu tts dùng khi lồng tiếng. Tổng tăng tốc của câu vẫn theo ngân sách max_total_speedup = 1.3. Xong thì ghi đè tts/{idx}.wav, đặt tts.status=done và tts.stale=false, tăng version, job completed có outputs_stale=true. Vì vậy nút tạo lại video dựa vào outputs_stale, số câu stale có thể bằng 0 (khi đó chỉ mix lại). Muốn ra video mới thì rerun từ mix hoặc từ tts với only_stale=true. Lỗi sinh giọng không thuộc nhóm khác làm task failed với TTS_FAILED, mã gốc của adapter ở error.details.adapter_code. Trên trang Duyệt phụ đề, câu chưa có giọng hoặc có giọng đã cũ hiện nút Tạo giọng mới và nghe thử: bấm thì trang gọi endpoint này, nút quay trong lúc chờ task.updated, rồi tự phát giọng mới qua GET .../audio?kind=tts. Câu đã có giọng mới hiện nút Nghe thử giọng Việt và chỉ phát, không gọi endpoint này.

##### ▸ GET /api/v1/jobs/{job_id}/segments/{seg_id}/audioNghe audio của một câu: giọng Việt đã sinh, audio gốc hoặc stem giọng nói. [Should] cần đăng nhập

Request

```
Query: ?kind=tts (mặc định), kind=source hoặc kind=vocals
```

Response

```
200 audio/wav PCM 16-bit mono, có Range.
Content-Type: audio/wav
Accept-Ranges: bytes
ETag: "seg_00012-v3-tts"
Cache-Control: no-cache
```

Mã trả về

- 200 Trả audio
- 206 Trả một phần theo Range
- 400 VALIDATION_ERROR: kind sai
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SEGMENT_NOT_FOUND
- 404 OUTPUT_NOT_FOUND: kind=tts mà câu chưa có giọng, hoặc kind=vocals mà chưa có stems/vocals.wav

kind=tts đọc tts/{idx}.wav; kind=source cắt từ audio/source_16k.wav và kind=vocals cắt từ stems/vocals.wav theo start, end hiện tại bằng ffmpeg trong tiến trình API (timeout 15 giây). Dùng source_16k vì dọn dẹp có thể xoá audio/source_44k.wav. Trang Duyệt phụ đề dùng kind=source và kind=tts cho trình phát nhỏ của câu và cho các track nhân vật trên dòng thời gian; tắt tiếng một track chỉ đổi trình phát trên trình duyệt, không ghi gì vào job (F70).

Speakers

##### ▸ GET /api/v1/jobs/{job_id}/speakersLiệt kê nhân vật của job cùng mẫu giọng tham chiếu và giọng được gán. [Must] cần đăng nhập

Request

Không có body.

Response

```
{
  "items": [
    {
      "id": "spk_0",
      "label": "SPK_0",
      "name": "Lão Trương",
      "relation": {"age_group": "older", "gender": "male", "role": null},
      "segment_count": 41,
      "total_speech": 96.4,
      "voice_mode": "clone",
      "voice_id": null,
      "ref": {
        "audio_url": "/api/v1/jobs/job_7k2m9qxa/speakers/spk_0/ref-audio",
        "spans": [
          {"start": 83.42, "end": 86.10},
          {"start": 95.20, "end": 100.90}
        ],
        "duration": 8.38,
        "source": "auto"
      }
    },
    {
      "id": "spk_1",
      "label": "SPK_1",
      "name": "Nhân vật 2",
      "relation": {"age_group": "younger", "gender": "male", "role": null},
      "segment_count": 63,
      "total_speech": 128.7,
      "voice_mode": "voice",
      "voice_id": "voice_3h8d1x7k",
      "ref": {
        "audio_url": "/api/v1/jobs/job_7k2m9qxa/speakers/spk_1/ref-audio",
        "spans": [
          {"start": 86.40, "end": 88.95},
          {"start": 112.10, "end": 118.30}
        ],
        "duration": 8.75,
        "source": "auto"
      }
    },
    {
      "id": "spk_2",
      "label": "SPK_2",
      "name": "Nhân vật 3",
      "relation": {"age_group": null, "gender": null, "role": "superior"},
      "segment_count": 38,
      "total_speech": 61.5,
      "voice_mode": "clone_per_line",
      "voice_id": null,
      "ref": {
        "audio_url": "/api/v1/jobs/job_7k2m9qxa/speakers/spk_2/ref-audio",
        "spans": [
          {"start": 140.25, "end": 146.05}
        ],
        "duration": 5.80,
        "source": "auto"
      }
    }
  ]
}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác

Danh sách có sau khâu diarize, trước đó items rỗng, không phân trang. diarize.enabled=false thì chỉ có spk_0 cho mọi câu. relation null cho tới khi address_suggest chạy xong. Trang Thông tin nhân vật hiện mỗi nhân vật một tab; cột Tóm tắt tính phần trăm lời thoại từ total_speech. Ba chế độ giọng ứng với voice_mode clone (“Giữ giọng gốc của nhân vật”, khuyên dùng), clone_per_line (“Giọng gốc theo từng câu”) và voice (“Chọn một giọng có sẵn”).

##### ▸ PATCH /api/v1/jobs/{job_id}/speakers/{speaker_id}Đổi tên hoặc chọn giọng cho nhân vật: giữ giọng gốc (clone), giọng gốc theo từng câu (clone_per_line) hoặc giọng có sẵn (voice). [Must] cần đăng nhập

Request

```
{
  "voice_mode": "voice",
  "voice_id": "voice_3h8d1x7k"
}
```

Response

```
{
  "id": "spk_1",
  "label": "SPK_1",
  "name": "Nhân vật 2",
  "relation": {"age_group": "younger", "gender": "male", "role": null},
  "segment_count": 63,
  "total_speech": 128.7,
  "voice_mode": "voice",
  "voice_id": "voice_3h8d1x7k",
  "ref": {
    "audio_url": "/api/v1/jobs/job_7k2m9qxa/speakers/spk_1/ref-audio",
    "spans": [
      {"start": 86.40, "end": 88.95},
      {"start": 112.10, "end": 118.30}
    ],
    "duration": 8.75,
    "source": "auto"
  },
  "affected_segments": 63
}
```

Mã trả về

- 200 Đã lưu
- 400 VALIDATION_ERROR: voice_mode ngoài clone, clone_per_line, voice; name rỗng hoặc dài hơn 40 ký tự; gửi trường không nhận như gender hay relation
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SPEAKER_NOT_FOUND
- 404 VOICE_NOT_FOUND: voice_id khác null mà không phải giọng có sẵn hay giọng của người gọi
- 409 JOB_NOT_REVIEWABLE
- 409 JOB_ARCHIVED

Nhận name, voice_mode, voice_id. Không nhận giới tính: relation do address_suggest suy ra và chỉ đọc. Đặt voice_mode "clone" hoặc "clone_per_line" thì voice_id tự về null. clone_per_line (F75) dùng chính đoạn gốc của từng câu (cắt từ stems/vocals.wav theo start, end) làm mẫu giọng cho câu đó; câu quá ngắn hoặc ồn (ngưỡng chốt trong adapter) thì lùi về refs/SPK_n.wav của nhân vật; adapter có needs_ref_text=true dùng text của câu làm lời mẫu. Gửi {"voice_mode": "voice", "voice_id": null} được chấp nhận, nghĩa là chưa chọn giọng; speakers/confirm trả 422 SPEAKER_VOICE_MISSING, approve và synthesize trả 422 REVIEW_INCOMPLETE với nhân vật này trong speakers_without_voice cho tới khi có voice_id. Khi cắt thư viện giọng theo thứ tự cắt, VoicePicker ẩn lựa chọn voice. Đổi tên ảnh hưởng hiển thị, ma trận xưng hô, export và prompt của lần dịch sau; đổi giọng làm affected_segments câu đã có giọng bị tts.stale=true. Trang Thông tin nhân vật lưu từng thay đổi bằng endpoint này, còn nút “Tiếp tục” gọi speakers/confirm. Đổi giọng không tốn credit; tạo lại video sau đó cũng miễn phí vì khoá giọng <adapter>_m<mức> của lượt chạy không đổi.

##### ▸ GET /api/v1/jobs/{job_id}/speakers/{speaker_id}/ref-audioNghe mẫu giọng tham chiếu cắt từ phim dùng để clone cho nhân vật. [Must] cần đăng nhập

Request

Không có body.

Response

```
200 audio/wav mono, đọc /data/jobs/job_7k2m9qxa/refs/SPK_0.wav.
Content-Type: audio/wav
Accept-Ranges: bytes
ETag: "spk_0-ref-auto"
Cache-Control: no-cache
```

Mã trả về

- 200 Trả audio
- 206 Trả một phần theo Range
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SPEAKER_NOT_FOUND
- 404 OUTPUT_NOT_FOUND: chưa có file mẫu

Luôn trả mẫu clone của nhân vật, kể cả khi voice_mode là voice. Giọng thư viện nghe qua GET /api/v1/voices/{voice_id}/audio.

##### ▸ PUT /api/v1/jobs/{job_id}/speakers/{speaker_id}/ref-audioThay mẫu giọng tham chiếu bằng đoạn khác trong phim hoặc file tải lên. [Should] cần đăng nhập

Request

```
Cách 1, application/json, chọn khoảng thời gian:
{
  "spans": [
    {"start": 95.20, "end": 100.90},
    {"start": 121.35, "end": 124.80}
  ]
}

Cách 2, application/json, chọn câu của nhân vật:
{
  "segment_ids": ["seg_00012", "seg_00017"]
}

Cách 3, multipart/form-data:
- file: spk_0_sach.wav (audio/wav, từ 3 đến 15 giây, tối đa 10 MB)
```

Response

```
{
  "id": "spk_0",
  "label": "SPK_0",
  "name": "Lão Trương",
  "relation": {"age_group": "older", "gender": "male", "role": null},
  "segment_count": 41,
  "total_speech": 96.4,
  "voice_mode": "clone",
  "voice_id": null,
  "ref": {
    "audio_url": "/api/v1/jobs/job_7k2m9qxa/speakers/spk_0/ref-audio",
    "spans": [
      {"start": 95.20, "end": 100.90},
      {"start": 121.35, "end": 124.80}
    ],
    "duration": 9.15,
    "source": "manual"
  },
  "affected_segments": 41
}
```

Mã trả về

- 200 Đã thay mẫu (ví dụ ứng với cách 1)
- 400 VALIDATION_ERROR: gửi nhiều hơn một cách hoặc không gửi cách nào
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SPEAKER_NOT_FOUND
- 404 SEGMENT_NOT_FOUND: id trong segment_ids
- 409 JOB_NOT_REVIEWABLE
- 409 JOB_ARCHIVED
- 413 FILE_TOO_LARGE: file trên 10 MB
- 415 UNSUPPORTED_MEDIA_TYPE: file ngoài wav, mp3, flac, m4a
- 422 VOICE_SAMPLE_INVALID: tổng dưới 3 hoặc trên 15 giây, span ngoài câu của nhân vật hoặc chồng lời người khác, câu thuộc nhân vật khác, file im lặng hoặc không đọc được

ffmpeg chạy ngay trong tiến trình API (timeout 15 giây): cắt spans từ stems/vocals.wav (segment_ids được quy đổi thành spans theo start, end của từng câu), ghép, chuẩn hoá về tối đa 10 giây rồi ghi đè refs/SPK_n.wav. Nhân vật đang voice_mode clone hoặc clone_per_line thì mọi câu đã có giọng bị tts.stale=true, số câu đó trả ở affected_segments. Trang Thông tin nhân vật và thẻ sự cố ở trang Tiến độ (“Chọn đoạn mẫu khác”) dùng endpoint này.

##### ▸ POST /api/v1/jobs/{job_id}/speakers/mergeGộp các nhân vật bị diarization tách nhầm vào một nhân vật. [Could] cần đăng nhập

Request

```
{
  "source_ids": ["spk_2"],
  "target_id": "spk_0"
}
```

Response

```
{
  "target": {
    "id": "spk_0",
    "label": "SPK_0",
    "name": "Lão Trương",
    "relation": {"age_group": "older", "gender": "male", "role": null},
    "segment_count": 79,
    "total_speech": 157.9,
    "voice_mode": "clone",
    "voice_id": null,
    "ref": {
      "audio_url": "/api/v1/jobs/job_7k2m9qxa/speakers/spk_0/ref-audio",
      "spans": [
        {"start": 83.42, "end": 86.10},
        {"start": 95.20, "end": 100.90}
      ],
      "duration": 8.38,
      "source": "auto"
    }
  },
  "removed_ids": ["spk_2"],
  "affected_segments": 38
}
```

Mã trả về

- 200 Đã gộp
- 400 VALIDATION_ERROR: source_ids rỗng hoặc chứa target_id
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SPEAKER_NOT_FOUND
- 409 JOB_NOT_REVIEWABLE
- 409 JOB_ARCHIVED

Trong một transaction, mọi câu của nhân vật nguồn chuyển sang target (tăng version, câu đã có giọng bị tts.stale=true), rồi dòng speaker nguồn và refs/SPK_2.wav bị xoá; tên, mẫu và giọng của target giữ nguyên. API phát speaker.updated cho target và cho từng nhân vật bị xoá (speaker null) để frontend tải lại danh sách câu. Nếu đã có ma trận xưng hô, ô của nhân vật nguồn bị bỏ, addressee trỏ tới nhân vật nguồn chuyển sang target, ma trận tăng version và phát address_matrix.updated; job đã dịch thì câu thuộc các cặp bị ảnh hưởng có translation.stale=true. Trên trang Thông tin nhân vật, gộp nhân vật nằm trong menu “Thêm”.

##### ▸ POST /api/v1/jobs/{job_id}/speakers/{speaker_id}/assignChuyển các câu đã chọn sang một nhân vật có sẵn (sửa người nói từng câu, docs/adr/1005). [Could] cần đăng nhập

Request

```
{
  "segment_ids": ["seg_00041", "seg_00042"]
}
```

Response

```
{
  "speaker": {
    "id": "spk_0",
    "label": "SPK_0",
    "name": "Lão Trương",
    "relation": null,
    "segment_count": 3,
    "total_speech": 9.4,
    "voice_mode": "clone",
    "voice_id": null,
    "ref": {
      "audio_url": "/api/v1/jobs/job_7k2m9qxa/speakers/spk_0/ref-audio",
      "spans": [{"start": 212.30, "end": 216.10}, {"start": 230.05, "end": 234.25}],
      "duration": 8.0,
      "source": "auto"
    }
  },
  "removed_ids": [],
  "affected_segments": 2
}
```

Mã trả về

- 200 Đã chuyển câu
- 400 VALIDATION_ERROR: segment_ids rỗng, trùng hoặc quá 500 câu
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SPEAKER_NOT_FOUND
- 404 SEGMENT_NOT_FOUND: details.segment_ids là các id không thuộc job
- 409 JOB_NOT_REVIEWABLE
- 409 JOB_ARCHIVED

Trong một transaction và cùng luật với merge: câu chuyển sang nhân vật {speaker_id} (tăng version, câu đã có giọng bị tts.stale=true, job đã dịch thì câu có lời Việt bị translation.stale=true vì cặp người nói và người nghe đổi; addressee trùng nhân vật nhận câu thì về null). Câu đã thuộc nhân vật này được bỏ qua. Nhân vật cũ không còn câu nào bị xoá như nhân vật nguồn của merge (removed_ids, speaker.updated với speaker null). Mẫu giọng auto của nhân vật cũ có đoạn nằm trong câu vừa chuyển đi được cắt lại từ câu còn lại (speaker.updated có "ref"). Ma trận xưng hô (nếu có) tăng version và phát address_matrix.updated. Trên trang Duyệt phụ đề, mỗi câu có ô chọn nhân vật.

##### ▸ POST /api/v1/jobs/{job_id}/speakers/splitTách các câu đã chọn thành một nhân vật mới (sửa người nói từng câu, docs/adr/1005). [Could] cần đăng nhập

Request

```
{
  "segment_ids": ["seg_00041", "seg_00042", "seg_00050"],
  "name": "Bà chủ quán"
}

name tuỳ chọn, bỏ trống thì đặt “Nhân vật n+1” theo nhãn mới.
```

Response

```
{
  "speaker": {
    "id": "spk_2",
    "label": "SPK_2",
    "name": "Bà chủ quán",
    "relation": null,
    "segment_count": 3,
    "total_speech": 9.4,
    "voice_mode": "clone",
    "voice_id": null,
    "ref": {
      "audio_url": "/api/v1/jobs/job_7k2m9qxa/speakers/spk_2/ref-audio",
      "spans": [{"start": 212.30, "end": 216.10}, {"start": 230.05, "end": 234.25}],
      "duration": 8.0,
      "source": "auto"
    }
  },
  "removed_ids": [],
  "affected_segments": 3
}
```

Mã trả về

- 201 Đã tạo nhân vật mới
- 400 VALIDATION_ERROR: segment_ids rỗng, trùng hoặc quá 500 câu; name rỗng hoặc dài hơn 40 ký tự
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SEGMENT_NOT_FOUND: details.segment_ids là các id không thuộc job
- 409 JOB_NOT_REVIEWABLE
- 409 JOB_ARCHIVED

Nhân vật mới nhận nhãn SPK_<lớn nhất + 1>, giọng theo options.tts.default_voice như khâu diarize, relation null; các câu chuyển sang theo đúng luật của assign. Mẫu giọng auto cắt từ stems/vocals.wav, lấy câu của nhân vật mới không chồng lời người khác, dài nhất trước, tối đa 10 giây; dưới 3 giây lời thì ref.duration 0 và trang Thông tin nhân vật báo chưa có đoạn mẫu. speaker.updated của nhân vật mới có fields chứa "created".

##### ▸ POST /api/v1/jobs/{job_id}/speakers/confirmLưu tên và giọng của mọi nhân vật (nút “Tiếp tục” ở Thông tin nhân vật) rồi chạy gợi ý xưng hô address_suggest. [Must] cần đăng nhập

Request

```
{
  "speakers": [
    {"id": "spk_0", "name": "Lão Trương", "voice_mode": "clone", "voice_id": null},
    {"id": "spk_1", "name": "Nhân vật 2", "voice_mode": "voice", "voice_id": "voice_3h8d1x7k"},
    {"id": "spk_2", "name": "Nhân vật 3", "voice_mode": "clone_per_line", "voice_id": null}
  ]
}

speakers tuỳ chọn; nhân vật không có trong mảng giữ giá trị đang lưu.
```

Response

```
{
  "job_id": "job_7k2m9qxa",
  "status": "awaiting_speakers",
  "task": {
    "task_id": "task_3r6t9w2y",
    "action": "address_suggest",
    "status": "queued",
    "queue_position": 1,
    "eta_hint": "Đang nạp model dịch, khoảng 30 giây"
  },
  "address_matrix": {"status": "suggesting", "version": 1, "approved_version": null}
}
```

Mã trả về

- 202 Đã lưu nhân vật và xếp hàng task address_suggest
- 400 VALIDATION_ERROR: id trùng, voice_mode lạ, name rỗng hoặc dài hơn 40 ký tự
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SPEAKER_NOT_FOUND: id không thuộc job
- 404 VOICE_NOT_FOUND: voice_id không phải giọng có sẵn hay giọng của người gọi
- 409 JOB_NOT_AWAITING_SPEAKERS: job không ở awaiting_speakers (đã dịch thì sửa nhân vật bằng PATCH speaker và sửa ma trận bằng PUT address-matrix)
- 409 TASK_ALREADY_PENDING: address_suggest trước chưa xong, details.task_ids
- 422 SPEAKER_VOICE_MISSING: nhân vật voice mà voice_id null, hoặc clone mà chưa có refs/SPK_n.wav, details {"speakers": ["spk_2"]}; trang báo “Nhân vật 3 chưa có giọng nên chưa lưu được”
- 503 GPU_UNAVAILABLE: GPU worker offline

Một transaction ghi tên và giọng của các nhân vật trong body, kiểm mọi nhân vật đã có giọng, rồi tạo task address_suggest (hàng gpu_interactive, cùng cơ chế với retranslate). Task chạy bằng adapter dịch hiện hành (qwen25_hf, Qwen2.5-7B): đọc lời gốc có nhãn người nói, suy ra người nghe từng câu (segments[].addressee là speaker_id hoặc "all"), suy ra quan hệ (speakers[].relation), đếm số câu từng cặp, gợi ý từ gọi cho từng cặp và từ tự xưng, rồi ghi address_matrix với status ready và phát address_matrix.updated. Web mở hộp “Đang chuẩn bị ma trận xưng hô” (3 bước: “Lưu tên và giọng nhân vật”, “Phân tích quan hệ giữa các nhân vật”, “Gợi ý cách xưng hô”) theo task.updated rồi tự mở /jobs/{job_id}/address. Gọi lại khi job còn awaiting_speakers (người dùng quay về bước 1) thì chạy lại gợi ý: ô đã sửa tay (edited=true) và tự xưng đã sửa được giữ, chỉ suggested_term và line_count đổi. Job vẫn ở awaiting_speakers cho tới address-matrix/approve. Không tốn credit.

##### ▸ POST /api/v1/jobs/{job_id}/speakers/{speaker_id}/save-as-voiceLưu đoạn mẫu của một nhân vật thành giọng trong thư viện để dùng lại cho video khác. [Should] cần đăng nhập

Request

```
{
  "name": "Lão Trương (Phim mẫu 01)"
}
```

Response

```
201 Created, Location: /api/v1/voices/voice_9t4w6p2c
{
  "id": "voice_9t4w6p2c",
  "name": "Lão Trương (Phim mẫu 01)",
  "gender": "male",
  "duration": 8.38,
  "ref_text": null,
  "source": {
    "type": "speaker",
    "job_id": "job_7k2m9qxa",
    "speaker_id": "spk_0"
  },
  "consent_note": "Lưu từ Phim mẫu 01 ngày 07/10/2026, mẫu cắt từ video của chính người dùng",
  "created_at": "2026-10-07T11:25:03Z"
}
```

Mã trả về

- 201 Đã tạo giọng
- 400 VALIDATION_ERROR: name rỗng hoặc dài hơn 60 ký tự
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SPEAKER_NOT_FOUND: không có nhân vật này hoặc job chưa qua khâu diarize
- 409 JOB_ARCHIVED: refs/ đã bị dọn sâu
- 422 VOICE_SAMPLE_INVALID: refs/SPK_0.wav ngắn hơn 5 giây
- 507 DISK_FULL: ổ /data không đủ chỗ

Nút “Lưu đoạn mẫu … thành một giọng để dùng lại cho video khác” ở trang Thông tin nhân vật. Chép refs/SPK_0.wav (mẫu của nhân vật, kể cả khi nhân vật đang dùng giọng có sẵn) sang /data/voices/voice_9t4w6p2c.wav, cắt về tối đa 10 giây. gender lấy từ relation.gender của nhân vật. ref_text lấy từ text của các câu khi spans của mẫu trùng trọn câu, không thì null. consent_note do server điền (mẫu cắt từ video của chính người gọi), không cần ô xác nhận như khi tải giọng lên. Giọng có owner_id là người gọi và vẫn còn khi xoá video. Nhận job ở mọi trạng thái sau diarize. Không tốn credit.

Ma trận xưng hô

##### ▸ GET /api/v1/jobs/{job_id}/address-matrixĐọc ma trận xưng hô của job: người nói, người nghe, từ gọi gợi ý hoặc đã sửa, tự xưng và số câu của từng cặp. [Must] cần đăng nhập

Request

```
Không có body.
```

Response

```
{
  "job_id": "job_7k2m9qxa",
  "version": 3,
  "status": "ready",
  "approved_version": null,
  "speakers": [
    {"id": "spk_0", "name": "Lão Trương", "relation": {"age_group": "older", "gender": "male", "role": null}},
    {"id": "spk_1", "name": "Nhân vật 2", "relation": {"age_group": "younger", "gender": "male", "role": null}},
    {"id": "spk_2", "name": "Nhân vật 3", "relation": {"age_group": null, "gender": null, "role": "superior"}}
  ],
  "self_terms": {"spk_0": "tôi", "spk_1": "tôi", "spk_2": "tôi"},
  "suggested_self_terms": {"spk_0": "tôi", "spk_1": "tôi", "spk_2": "tôi"},
  "cells": [
    {"from": "spk_0", "to": "spk_1", "term": "anh", "suggested_term": "anh", "edited": false, "line_count": 31},
    {"from": "spk_0", "to": "spk_2", "term": "sếp", "suggested_term": "sếp", "edited": false, "line_count": 4},
    {"from": "spk_0", "to": "all", "term": "mọi người", "suggested_term": "mọi người", "edited": false, "line_count": 0},
    {"from": "spk_1", "to": "spk_0", "term": "ông", "suggested_term": "ông", "edited": false, "line_count": 38},
    {"from": "spk_1", "to": "spk_2", "term": "sếp", "suggested_term": "sếp", "edited": false, "line_count": 6},
    {"from": "spk_1", "to": "all", "term": "mọi người", "suggested_term": "mọi người", "edited": false, "line_count": 2},
    {"from": "spk_2", "to": "spk_0", "term": "ông", "suggested_term": "ông", "edited": false, "line_count": 7},
    {"from": "spk_2", "to": "spk_1", "term": "cậu", "suggested_term": "cậu", "edited": false, "line_count": 5},
    {"from": "spk_2", "to": "all", "term": "mọi người", "suggested_term": "mọi người", "edited": false, "line_count": 11}
  ]
}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 ADDRESS_MATRIX_NOT_FOUND: chưa gọi speakers/confirm

Trang Ma trận xưng hô (F73) dựng bảng từ response: hàng là người nói kèm dòng mô tả suy từ relation (“Nam · lớn tuổi”, “Nam · trẻ hơn”, “Chưa rõ · cấp trên”), cột là người nghe cộng cột “Cả nhóm” (to là "all"); caption “Người ở hàng gọi người ở cột như thế nào”. Mỗi ô một từ gọi; dưới ô là line_count và nhãn “Gợi ý” khi edited=false, nút “Về gợi ý” khi edited=true. Đường chéo là self_terms (nhãn “Tự xưng”, mặc định “tôi”), một giá trị mỗi nhân vật, chưa đổi theo người nghe (hạn chế đã biết). Ô có line_count 0 hiện “—” với lời “Hai nhân vật này không nói chuyện trực tiếp”. status "suggesting" khi address_suggest chưa xong (cells rỗng, trang chờ address_matrix.updated), "ready" khi đã có gợi ý. approved_version là version đã duyệt gần nhất, null khi chưa duyệt. Banner ví dụ theo ô đang chọn, ví dụ “Ví dụ: Nhân vật 2 gọi Lão Trương là “ông”.”, do frontend ghép từ ô và một câu của cặp.

##### ▸ PUT /api/v1/jobs/{job_id}/address-matrixLưu từ gọi của các ô và từ tự xưng; job đã dịch thì đánh dấu câu của cặp bị đổi cần dịch lại. [Must] cần đăng nhập

Request

```
{
  "version": 3,
  "self_terms": {"spk_1": "em"},
  "cells": [
    {"from": "spk_1", "to": "spk_0", "term": "bác"},
    {"from": "spk_2", "to": "spk_1", "term": null}
  ]
}

term null nghĩa là “Về gợi ý”; ô và nhân vật không gửi thì giữ nguyên.
```

Response

```
{
  "job_id": "job_7k2m9qxa",
  "version": 4,
  "status": "ready",
  "approved_version": 3,
  "self_terms": {"spk_0": "tôi", "spk_1": "em", "spk_2": "tôi"},
  "cells": [
    {"from": "spk_1", "to": "spk_0", "term": "bác", "suggested_term": "ông", "edited": true, "line_count": 38},
    {"from": "spk_2", "to": "spk_1", "term": "cậu", "suggested_term": "cậu", "edited": false, "line_count": 5}
  ],
  "stale_segments": 46
}

cells đủ 9 ô như GET, ví dụ rút gọn còn 2 ô vừa đổi. Ví dụ ứng với job đã dịch (awaiting_review).
```

Mã trả về

- 200 Đã lưu
- 400 VALIDATION_ERROR: thiếu version; from hoặc to không thuộc nhân vật của job; from bằng to (tự xưng gửi ở self_terms); term rỗng hoặc dài hơn 20 ký tự
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 ADDRESS_MATRIX_NOT_FOUND: chưa gọi speakers/confirm
- 409 VERSION_CONFLICT: details.current là ma trận hiện tại
- 409 TASK_ALREADY_PENDING: address_suggest đang chạy (status suggesting)
- 409 JOB_NOT_REVIEWABLE: job queued hoặc running
- 409 JOB_ARCHIVED

Lưu ngay, không tạo task, mỗi lần lưu tăng version và phát address_matrix.updated. Web gửi khi bấm “Tiếp tục” (bước “Lưu ma trận xưng hô” của hộp “Đang dịch phụ đề”) rồi gọi approve; có thể gửi sớm hơn khi người dùng rời ô. Job còn awaiting_speakers thì stale_segments luôn 0. Job đã qua translate (awaiting_review hoặc completed): câu thuộc cặp có từ gọi đổi và mọi câu của người nói có tự xưng đổi được đặt translation.stale=true; ví dụ đổi Nhân vật 2 gọi Lão Trương thành “bác” (38 câu) và tự xưng thành “em” (46 câu của Nhân vật 2, đã gồm 38 câu kia) cho stale_segments 46. Lời Việt và giọng của các câu đó giữ nguyên tới khi approve ma trận chạy dịch lại. Miễn phí.

##### ▸ POST /api/v1/jobs/{job_id}/address-matrix/approveDuyệt ma trận xưng hô: job chờ nhân vật chuyển sang dịch; job đã dịch thì dịch lại các câu stale. [Must] cần đăng nhập

Request

```
{
  "version": 4
}
```

Response

```
Job awaiting_speakers (202):
{
  "job_id": "job_7k2m9qxa",
  "status": "queued",
  "next_stage": "translate",
  "approved_version": 4,
  "queue_position": 1
}

Job đã dịch (202):
{
  "job_id": "job_7k2m9qxa",
  "status": "awaiting_review",
  "approved_version": 4,
  "tasks": [
    {"task_id": "task_8m2q5w7c", "action": "retranslate", "segments": 44, "status": "queued"}
  ],
  "kept_manual_edits": 2
}
```

Mã trả về

- 202 Đã duyệt
- 400 VALIDATION_ERROR: thiếu version
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 ADDRESS_MATRIX_NOT_FOUND
- 409 VERSION_CONFLICT: ma trận đã đổi sau lần đọc
- 409 TASK_ALREADY_PENDING: address_suggest chưa xong
- 409 JOB_BUSY: job queued hoặc running
- 409 JOB_ARCHIVED
- 422 INVALID_OPTIONS: job failed hoặc cancelled, details.field là "status"
- 429 QUEUE_FULL: chỉ khi job còn awaiting_speakers vì job về queued; kiểm như approve
- 503 GPU_UNAVAILABLE: chỉ khi phải dịch lại câu stale mà GPU worker offline

Job awaiting_speakers: một transaction ghi approved_version, đưa job về queued với khâu kế là translate rồi báo orchestrator. Khâu translate bắt buộc có ma trận đã duyệt; prompt dịch có người nói, người nghe, từ gọi và từ tự xưng của cặp bên cạnh glossary, tên nhân vật và vi_max_chars; sau dịch có hậu kiểm “áp xưng hô” (lệch thì flags.address_mismatch, trang Duyệt phụ đề hiện “Cần kiểm tra”) và kiểm độ dài; translate xong thì job luôn awaiting_review. Web mở hộp “Đang dịch phụ đề” (4 bước: “Lưu ma trận xưng hô”, “Dịch lời thoại sang tiếng Việt”, “Áp cách xưng hô vào từng câu”, “Kiểm tra độ dài câu”) theo stage.progress rồi tự mở /jobs/{job_id}/editor. Job awaiting_review hoặc completed: trạng thái job không đổi; API gom các câu translation.stale=true chưa sửa tay vào task retranslate (một task một lô), câu vi_edited=true không bị ghi đè mà chỉ gắn flags.address_mismatch (kept_manual_edits); không có câu stale thì tasks rỗng. Job completed có câu đổi vi thì outputs_stale=true. Không giữ thêm credit vì dùng khoản giữ lúc tạo job; dịch lại miễn phí.

Voices

##### ▸ POST /api/v1/voicesTải lên một mẫu giọng để lưu vào thư viện giọng dùng lại giữa các job. [Should] cần đăng nhập

Request

```
multipart/form-data
- file: giong_minh.wav (12.4 giây, 2.1 MB; nhận wav, mp3, flac, m4a, dài 5 đến 15 giây, tối đa 10 MB)
- name: Giọng nam trầm (Minh)
- gender: male (tuỳ chọn: male hoặc female, bỏ trống thì null)
- ref_text (tuỳ chọn): Hôm nay tôi đọc thử vài câu để nhóm lưu lại giọng của mình.
- consent_note: Anh Minh đồng ý cho nhóm dùng giọng trong đồ án, có văn bản ký ngày 30/09/2026
```

Response

```
{
  "id": "voice_3h8d1x7k",
  "name": "Giọng nam trầm (Minh)",
  "gender": "male",
  "duration": 12.4,
  "ref_text": "Hôm nay tôi đọc thử vài câu để nhóm lưu lại giọng của mình.",
  "source": {
    "type": "upload"
  },
  "consent_note": "Anh Minh đồng ý cho nhóm dùng giọng trong đồ án, có văn bản ký ngày 30/09/2026",
  "created_at": "2026-10-07T09:12:30Z"
}
```

Mã trả về

- 201 Đã tạo giọng, header Location: /api/v1/voices/voice_3h8d1x7k
- 400 VALIDATION_ERROR: thiếu file hoặc name, gender sai giá trị, ref_text dài hơn 500 ký tự
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 413 FILE_TOO_LARGE: file trên 10 MB
- 415 UNSUPPORTED_MEDIA_TYPE: không phải wav, mp3, flac, m4a
- 422 CONSENT_REQUIRED: thiếu hoặc để trống consent_note
- 422 VOICE_SAMPLE_INVALID: mẫu dưới 5 giây, trên 15 giây, gần như im lặng hoặc không đọc được
- 507 DISK_FULL: ổ /data không đủ chỗ

Ưu tiên should. API chạy ffmpeg ngay trong tiến trình (timeout 15 giây) để chuyển về WAV mono 24 kHz, bỏ lặng đầu cuối, cắt về tối đa 10 giây khi không có ref_text (có ref_text thì giữ nguyên để lời khớp audio, nên ví dụ còn 12.4 giây) và lưu /data/voices/voice_3h8d1x7k.wav. Vài giọng có sẵn được thu âm (trong GĐ2, có văn bản đồng ý) được nạp qua endpoint này bằng script dùng X-API-Key; form tải lên nằm trên VoicesPage làm trong GĐ2. Thư viện giọng là mục 15 trong thứ tự cắt. Khi cắt mục này thì VoicePicker ẩn lựa chọn voice và nhân vật chỉ dùng clone. ref_text là “Lời của đoạn mẫu (không bắt buộc, cần cho bản nhanh)”: adapter có needs_ref_text=true (f5tts_vi, “Giữ giọng nhân vật · bản nhanh”) chỉ dùng được giọng có ref_text. Form tải lên có ô xác nhận quyền dùng giọng; câu xác nhận cùng ghi chú thành consent_note. Giọng mới có owner_id là người tạo và chỉ tài khoản đó thấy. Script nạp giọng có sẵn gọi bằng X-API-Key (tài khoản hệ thống); giọng tạo theo cách này có owner_id NULL và dùng chung cho mọi tài khoản. Tạo giọng không tốn credit.

##### ▸ GET /api/v1/voicesLiệt kê giọng có sẵn (dùng chung) và giọng của chính người gọi, có lọc và phân trang. [Should] cần đăng nhập

Request

```
Query: ?gender=male&page=1&page_size=50
Tuỳ chọn thêm: q (tìm theo name), sort (mặc định -created_at)
```

Response

```
{
  "items": [
    {
      "id": "voice_9t4w6p2c",
      "is_builtin": false,
      "name": "Lão Trương (Phim mẫu 01)",
      "gender": "male",
      "duration": 8.38,
      "ref_text": null,
      "source": {
        "type": "speaker",
        "job_id": "job_7k2m9qxa",
        "speaker_id": "spk_0"
      },
      "consent_note": "Lưu từ Phim mẫu 01 ngày 07/10/2026, mẫu cắt từ video của chính người dùng",
      "created_at": "2026-10-07T11:25:03Z"
    },
    {
      "id": "voice_3h8d1x7k",
      "is_builtin": true,
      "name": "Giọng nam trầm (Minh)",
      "gender": "male",
      "duration": 12.4,
      "ref_text": "Hôm nay tôi đọc thử vài câu để nhóm lưu lại giọng của mình.",
      "source": {
        "type": "upload"
      },
      "consent_note": "Anh Minh đồng ý cho nhóm dùng giọng trong đồ án, có văn bản ký ngày 30/09/2026",
      "created_at": "2026-10-07T09:12:30Z"
    }
  ],
  "page": 1,
  "page_size": 50,
  "total": 2
}
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR: gender sai giá trị hoặc page_size lớn hơn 200
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key

Ưu tiên should. Ô “Chọn một giọng có sẵn” trên trang Thông tin nhân vật và trang Giọng đọc dùng endpoint này. Giọng có ref_text null hiện “Chưa dùng được với bản nhanh vì thiếu lời của đoạn mẫu”. Phần must của chức năng chọn giọng chỉ gồm clone; khi cắt thư viện giọng thì VoicePicker ẩn lựa chọn voice. Thư viện nhỏ nên frontend gọi một lần với page_size=200. Mẫu giọng nghe thử qua GET /voices/{voice_id}/audio. Trả giọng có sẵn (owner_id NULL, is_builtin true suy ra từ owner_id) và giọng tự thêm của người gọi; giọng tự thêm của tài khoản khác không có trong danh sách.

##### ▸ PATCH /api/v1/voices/{voice_id}Đổi tên hoặc giới tính của một giọng đã lưu. [Should] cần đăng nhập

Request

```
{
  "name": "Minh, nam trầm",
  "gender": "male"
}
```

Response

```
{
  "id": "voice_3h8d1x7k",
  "name": "Minh, nam trầm",
  "gender": "male",
  "duration": 12.4,
  "source": {
    "type": "upload"
  },
  "consent_note": "Anh Minh đồng ý cho nhóm dùng giọng trong đồ án, có văn bản ký ngày 30/09/2026",
  "created_at": "2026-10-07T09:12:30Z"
}
```

Mã trả về

- 200 Đã lưu, trả đối tượng voice
- 400 VALIDATION_ERROR: body rỗng, name rỗng hoặc gender không thuộc male, female, null
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 403 FORBIDDEN: giọng có sẵn (owner_id NULL) chỉ đọc
- 404 VOICE_NOT_FOUND: không có giọng này hoặc giọng tự thêm của tài khoản khác

Chỉ đổi thông tin hiển thị nên không đánh dấu tts_stale ở job nào. Muốn thay file audio thì tải lên giọng mới rồi xoá giọng cũ. Chỉ sửa được giọng của mình.

##### ▸ GET /api/v1/voices/{voice_id}/audioPhát hoặc tải file audio của một giọng đã lưu. [Should] cần đăng nhập

Request

```
Header tuỳ chọn: Range: bytes=0-65535
```

Response

```
200 OK, không có body JSON.
Content-Type: audio/wav (mono 24 kHz)
Accept-Ranges: bytes
Content-Length: 480044
Content-Disposition: inline; filename="voice_3h8d1x7k.wav"
Có header Range thì trả 206 kèm Content-Range: bytes 0-65535/480044.
```

Mã trả về

- 200 Trả audio
- 206 Trả một phần theo Range
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 404 VOICE_NOT_FOUND: không có giọng này

Ưu tiên should, cùng mức với thư viện giọng. Đọc /data/voices/{voice_id}.wav; thẻ <audio> cùng origin tự gửi cookie phiên nên không cần token trên URL. Dùng cho nút nghe thử trong VoicePicker và VoicesPage.

##### ▸ DELETE /api/v1/voices/{voice_id}Xoá một giọng đã lưu; giọng đang được gán chỉ xoá được khi force=true. [Should] cần đăng nhập

Request

```
Query: ?force=false (mặc định) hoặc ?force=true
```

Response

```
Không có body (204).
```

Mã trả về

- 204 Đã xoá
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 403 FORBIDDEN: giọng có sẵn (owner_id NULL) chỉ đọc
- 404 VOICE_NOT_FOUND: không có giọng này hoặc giọng tự thêm của tài khoản khác
- 409 VOICE_IN_USE: force=false mà còn nhân vật gán giọng này, details {"speakers": [{"job_id": "job_7k2m9qxa", "speaker_id": "spk_1"}]}
- 409 JOB_NOT_REVIEWABLE: force=true nhưng có job dùng giọng này đang queued hoặc running, details.job_ids liệt kê job đó

force=true chạy trong một transaction: đặt các nhân vật đó về voice_mode clone và voice_id NULL, đánh dấu tts_stale cho câu của họ (job completed thì outputs_stale=true), xoá dòng voices và file, sau đó phát speaker.updated. Khoá ngoại speakers.voice_id đặt ON DELETE RESTRICT nên mọi lần xoá giọng đều phải qua đường này. Chỉ xoá được giọng của mình; VOICE_IN_USE chỉ xét job của chính người đó.

TTS và task lẻ

##### ▸ POST /api/v1/tts/previewNghe thử một giọng đọc câu tiếng Việt tự nhập bằng một adapter TTS, chạy như một task lẻ trên GPU. [Should] cần đăng nhập

Request

```
{
  "text": "Sao giờ anh mới tới?",
  "voice_id": "voice_3h8d1x7k",
  "seed": 42,
  "adapter": "indextts2_vi"
}
```

Response

```
{
  "task_id": "task_9w3c5h7e",
  "status": "queued",
  "queue_position": 1
}
```

Mã trả về

- 202 Đã nhận: task vào hàng đợi gpu_interactive
- 400 VALIDATION_ERROR: text rỗng hoặc dài hơn 200 ký tự, gửi cả voice_id lẫn job_id, hoặc thiếu cả hai
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 404 VOICE_NOT_FOUND: không có giọng này, hoặc giọng tự thêm của tài khoản khác
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SPEAKER_NOT_FOUND: không có nhân vật này trong job
- 422 INVALID_OPTIONS: adapter không có trong GET /system/capabilities, có available=false, hoặc có needs_ref_text=true mà giọng theo voice_id chưa có ref_text; details.field là "adapter"
- 429 RATE_LIMITED: quá 30 lần mỗi giờ mỗi tài khoản
- 503 GPU_UNAVAILABLE: worker GPU mất heartbeat quá 30 giây

Dạng thứ hai thay voice_id bằng "job_id": "job_7k2m9qxa", "speaker_id": "spk_0" để nghe mẫu clone của nhân vật (refs/SPK_0.wav). Muốn nghe giọng thư viện thì gửi voice_id. Ô “Thử nghe câu” (tối đa 200 ký tự) ở trang Thông tin nhân vật dùng dạng thứ hai; nhân vật clone_per_line nghe bằng mẫu chung của nhân vật vì câu tự nhập không có đoạn gốc. adapter là tuỳ chọn. Mặc định là options.tts.adapter của job (dạng thứ hai) hoặc adapter TTS mặc định trong configs/pipeline.yaml (dạng thứ nhất). Nhờ vậy nghe thử được cùng một giọng qua nhiều TTS. Câu nghe thử sinh tự do, không ép thời lượng. queue_position bắt đầu từ 1. Frontend hỏi GET /tasks/{task_id} mỗi 2 giây vì preview theo voice_id không gắn job nên không có luồng SSE. Miễn phí, không ghi sổ credit. voice_id phải là giọng có sẵn hoặc của mình, job_id phải là job của mình; task lưu owner_id.

##### ▸ GET /api/v1/tasks/{task_id}Xem trạng thái và kết quả của một task lẻ (retranslate, shorten, synthesize, preview, address_suggest). [Should] cần đăng nhập

Request

Không có body.

Response

```
{
  "task_id": "task_9w3c5h7e",
  "action": "preview",
  "status": "done",
  "job_id": null,
  "segment_id": null,
  "result": {
    "audio_url": "/api/v1/tasks/task_9w3c5h7e/audio",
    "duration": 2.41,
    "adapter": "indextts2_vi"
  },
  "error": null,
  "eta_hint": null,
  "created_at": "2026-10-07T11:30:04Z",
  "finished_at": "2026-10-07T11:30:41Z"
}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 404 TASK_NOT_FOUND: không có task này hoặc task của tài khoản khác

eta_hint khi queued ví dụ "Chờ khâu tts của job_7k2m9qxa xong rồi nạp model, khoảng 30 giây", khi running là "Đang nạp model, khoảng 30 giây". Khi failed, error dùng mã lỗi khâu (ví dụ TTS_FAILED, GPU_OUT_OF_MEMORY), còn mã riêng của adapter nằm ở details.adapter_code. Ví dụ: { "code": "TTS_FAILED", "message": "Adapter f5tts_vi trả về audio rỗng", "details": { "adapter": "f5tts_vi", "adapter_code": "EMPTY_AUDIO" } } result của synthesize ví dụ: { "audio_url": "/api/v1/jobs/job_7k2m9qxa/segments/seg_00012/audio?kind=tts", "duration": 2.61, "adapter": "indextts2_vi" } result của retranslate ví dụ: { "vi": "Sao giờ này anh mới tới?" } result của shorten ví dụ: { "items": [ {"segment_id": "seg_00031", "vi": "Sao giờ mới tới?", "previous_vi": "Sao giờ này anh mới chịu tới đây vậy hả?", "still_too_long": false} ] } result của address_suggest ví dụ: { "version": 1, "cells": 9, "segments_with_addressee": 142 } result.adapter cho biết adapter TTS đã sinh audio. Chỉ chủ task đọc được (tasks.owner_id, kể cả task nghe thử có job_id NULL).

##### ▸ GET /api/v1/tasks/{task_id}/audioPhát file audio do task preview sinh ra. [Should] cần đăng nhập

Request

```
Header tuỳ chọn: Range: bytes=0-65535
```

Response

```
200 OK, không có body JSON.
Content-Type: audio/wav (mono 24 kHz với mọi adapter)
Accept-Ranges: bytes
Content-Length: 115724
Content-Disposition: inline; filename="task_9w3c5h7e.wav"
Có header Range thì trả 206 kèm Content-Range.
```

Mã trả về

- 200 Trả audio
- 206 Trả một phần theo Range
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 404 TASK_NOT_FOUND: không có task này hoặc task của tài khoản khác
- 404 OUTPUT_NOT_FOUND: task chưa done, không phải preview, hoặc file đã quá 24 giờ bị dọn

Preview theo voice_id ghi vào /data/voices/tmp/{task_id}.wav, ví dụ /data/voices/tmp/task_9w3c5h7e.wav. Preview theo job_id và speaker_id ghi vào /data/jobs/{job_id}/tts/tmp/{task_id}.wav. Cả hai tự xoá sau 24 giờ. Adapter ra tần số mẫu khác (mms_tts_vie ra 16 kHz) thì được chuyển về 24 kHz. Audio của task synthesize nghe qua GET /jobs/{job_id}/segments/{seg_id}/audio?kind=tts. Chỉ chủ task đọc được (tasks.owner_id, kể cả task nghe thử có job_id NULL).

Outputs

##### ▸ GET /api/v1/jobs/{job_id}/outputsLiệt kê các file kết quả hiện có của job, gồm các lần mix còn giữ và adapter TTS của từng lần. [Must] cần đăng nhập

Request

Không có body.

Response

```
{
  "job_id": "job_7k2m9qxa",
  "run_no": 2,
  "outputs_stale": false,
  "items": [
    {
      "kind": "video",
      "run_no": 2,
      "tts_adapter": "indextts2_vi",
      "filename": "phim_mau_01_vi.mp4",
      "content_type": "video/mp4",
      "size": 50331221,
      "url": "/api/v1/jobs/job_7k2m9qxa/outputs/video?run_no=2",
      "created_at": "2026-10-07T11:18:52Z"
    },
    {
      "kind": "video",
      "run_no": 1,
      "tts_adapter": "indextts2_vi",
      "filename": "phim_mau_01_vi_r1.mp4",
      "content_type": "video/mp4",
      "size": 50298710,
      "url": "/api/v1/jobs/job_7k2m9qxa/outputs/video?run_no=1",
      "created_at": "2026-10-07T11:06:49Z"
    },
    {
      "kind": "dubbed_audio",
      "run_no": 2,
      "tts_adapter": "indextts2_vi",
      "filename": "phim_mau_01_vi.wav",
      "content_type": "audio/wav",
      "size": 55121516,
      "url": "/api/v1/jobs/job_7k2m9qxa/outputs/dubbed_audio?run_no=2",
      "created_at": "2026-10-07T11:18:40Z"
    },
    {
      "kind": "dubbed_audio",
      "run_no": 1,
      "tts_adapter": "indextts2_vi",
      "filename": "phim_mau_01_vi_r1.wav",
      "content_type": "audio/wav",
      "size": 55121516,
      "url": "/api/v1/jobs/job_7k2m9qxa/outputs/dubbed_audio?run_no=1",
      "created_at": "2026-10-07T11:06:38Z"
    },
    {
      "kind": "vtt",
      "run_no": null,
      "tts_adapter": null,
      "filename": "phim_mau_01_vi.vtt",
      "content_type": "text/vtt",
      "size": null,
      "url": "/api/v1/jobs/job_7k2m9qxa/outputs/vtt",
      "created_at": null
    },
    {
      "kind": "vocals",
      "run_no": null,
      "tts_adapter": null,
      "filename": "phim_mau_01_vocals.wav",
      "content_type": "audio/wav",
      "size": 55121516,
      "url": "/api/v1/jobs/job_7k2m9qxa/outputs/vocals",
      "created_at": "2026-10-07T10:37:40Z"
    },
    {
      "kind": "background",
      "run_no": null,
      "tts_adapter": null,
      "filename": "phim_mau_01_bgm.wav",
      "content_type": "audio/wav",
      "size": 55121516,
      "url": "/api/v1/jobs/job_7k2m9qxa/outputs/background",
      "created_at": "2026-10-07T10:37:40Z"
    },
    {
      "kind": "source",
      "run_no": null,
      "tts_adapter": null,
      "filename": "phim_mau_01.mp4",
      "content_type": "video/mp4",
      "size": 48211967,
      "url": "/api/v1/jobs/job_7k2m9qxa/outputs/source",
      "created_at": "2026-10-07T10:35:02Z"
    },
    {
      "kind": "thumbnail",
      "run_no": null,
      "tts_adapter": null,
      "filename": "phim_mau_01.jpg",
      "content_type": "image/jpeg",
      "size": 48213,
      "url": "/api/v1/jobs/job_7k2m9qxa/outputs/thumbnail",
      "created_at": "2026-10-07T10:35:11Z"
    },
    {
      "kind": "job_json",
      "run_no": null,
      "tts_adapter": null,
      "filename": "phim_mau_01.json",
      "content_type": "application/json",
      "size": null,
      "url": "/api/v1/jobs/job_7k2m9qxa/outputs/job_json",
      "created_at": null
    }
  ]
}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác

Chỉ liệt kê file đã có: source và job_json luôn có, thumbnail sau extract, vocals và background sau separate, vtt khi đã có bản dịch, video và dubbed_audio sau mix. vtt và job_json sinh khi gọi nên size và created_at là null. dubbed_audio là giọng Việt đã trộn nhạc nền, chuẩn hoá độ to -16 LUFS. tts_adapter là adapter TTS đã sinh giọng cho lần mix đó, null với kind không gắn lần mix. outputs_stale=true khi đã sửa câu hoặc nhân vật sau lần mix cuối; trang Xem và tải về hiện “Video chưa có câu bạn vừa sửa” và nút tạo lại video (rerun từ tts với only_stale=true) để ra bản r{run_no + 1}. Chạy lại từ tts với options.tts.adapter khác, ví dụ f5tts_vi, sẽ ra r3 có tts_adapter f5tts_vi. r1 và r2 vẫn còn để chương đánh giá so nhiều TTS trên cùng video; giao diện không có chip chọn bản, trang Xem và tải về chỉ có nút “Tải video MP4” của bản mới nhất. Không còn kind srt và bundle vì web không có nút tải phụ đề hay gói ZIP. Dọn dẹp xoá các output/r{n} cũ và chỉ giữ bản mới nhất, nên cần tải bản so sánh về trước.

##### ▸ GET /api/v1/jobs/{job_id}/outputs/{kind}Tải hoặc phát một file kết quả theo kind: video, dubbed_audio, vtt, vocals, background, source, thumbnail, job_json. [Must] cần đăng nhập

Request

```
Ví dụ: GET /api/v1/jobs/job_7k2m9qxa/outputs/vtt?subtitle=both
Query tuỳ chọn:
- run_no: lần mix cần lấy (video, dubbed_audio), mặc định bản mới nhất; chỉ script đánh giá dùng
- subtitle=vi|source|both: phụ đề tiếng Việt, câu gốc hoặc song ngữ (vtt), mặc định vi
Header tuỳ chọn: Range (video và audio)
```

Response

```
Ví dụ kind=vtt (200):
Content-Type: text/vtt; charset=utf-8
Content-Disposition: inline; filename="phim_mau_01_vi.vtt"

WEBVTT

11
00:01:23.420 --> 00:01:26.100
你怎么现在才来？
Sao giờ anh mới tới?

12
00:01:26.400 --> 00:01:28.950
路上堵车了，对不起。
Đường kẹt xe quá, xin lỗi nhé.

Ví dụ kind=video (200 hoặc 206): Content-Type: video/mp4, Accept-Ranges: bytes, Content-Length: 50331221, Content-Disposition: attachment; filename="phim_mau_01_vi.mp4". Các kind khác trả đúng MIME: audio/wav, image/jpeg, application/json.
```

Mã trả về

- 200 Trả file
- 206 Trả một phần theo Range
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 OUTPUT_NOT_FOUND: file chưa được tạo, hoặc run_no không tồn tại hay đã bị dọn
- 404 INVALID_OUTPUT_KIND: kind không thuộc danh sách

vtt sinh động từ CSDL bằng render_subtitles mỗi lần gọi, đánh số 1..N theo start (trong ví dụ seg_00012 và seg_00013 mang số 11 và 12) và bỏ qua run_no; trình phát ở trang Xem và tải về dùng vtt cho phụ đề trên video, nên câu vừa sửa hiện ngay trên phụ đề dù video chưa tạo lại. Tên đẹp như phim_mau_01_vi.mp4 chỉ nằm ở Content-Disposition (file trên đĩa vẫn là output/r2/dubbed.mp4). Bản cũ mang hậu tố lần mix, ví dụ phim_mau_01_vi_r1.mp4. Thẻ <video>, <audio>, <track> vẫn phát được với header này. Không có kind srt và bundle (gọi thì 404 INVALID_OUTPUT_KIND). Track Âm thanh nền trên dòng thời gian của trang Duyệt phụ đề phát kind=background (F70). Kind job_json chỉ dùng qua API (F44); giao diện người dùng không có nút tải job.json.

System

##### ▸ GET /api/v1/health/liveKiểm tra tiến trình API còn sống, dùng cho Docker healthcheck. [Must] công khai

Request

Không có body.

Response

```
{
  "status": "ok"
}
```

Mã trả về

- 200 Tiến trình còn sống (luôn 200, không kiểm tra PostgreSQL hay Redis)

Không chạm PostgreSQL hay Redis để container api không bị khởi động lại khi lỗi nằm ở thành phần khác. Healthcheck của container api trong docker-compose.yml gọi endpoint này.

##### ▸ GET /api/v1/healthKiểm tra PostgreSQL, Redis, worker và dung lượng đĩa để frontend hiện thanh cảnh báo. [Must] công khai

Request

Không có body.

Response

```
{
  "status": "ok",
  "checks": {
    "database": "ok",
    "redis": "ok",
    "gpu_worker": "ok",
    "cpu_worker": "ok",
    "disk": "ok"
  },
  "gpu_last_heartbeat": "2026-10-07T10:58:20Z",
  "time": "2026-10-07T10:58:25Z"
}
```

Mã trả về

- 200 status ok: mọi thành phần hoạt động
- 200 status degraded: worker GPU hoặc CPU mất heartbeat quá 30 giây (checks ghi offline), hoặc ổ /data còn dưới 50 GB (checks.disk là low); web vẫn xem được kết quả cũ
- 503 status down: không kết nối được PostgreSQL hoặc Redis (body cùng dạng, checks ghi error)

Worker ghi heartbeat vào Redis mỗi 10 giây, quá 30 giây coi là offline. API đo chỗ trống của /data bằng shutil.disk_usage. Frontend gọi mỗi 15 giây và hiện thanh cảnh báo khi status khác ok; thanh cảnh báo thuộc web MVP (GĐ1). Endpoint mở công khai nên không trả đường dẫn, phiên bản hay thông tin job.

##### ▸ GET /api/v1/system/statusXem GPU, hàng đợi job, worker, adapter và model đang dùng, dung lượng đĩa cho trang Hệ thống. [Should] chỉ quản trị viên

Request

Không có body.

Response

```
{
  "version": "1.0.0",
  "profile": "gpu12",
  "gpu": {
    "name": "NVIDIA GeForce RTX 3060",
    "memory_total_mb": 12288,
    "memory_used_mb": 7840,
    "utilization_percent": 87,
    "online": true,
    "last_heartbeat": "2026-10-07T10:58:20Z",
    "current_job_id": "job_7k2m9qxa",
    "current_stage": "tts",
    "current_adapter": "indextts2_vi"
  },
  "cpu_worker": {
    "online": true,
    "last_heartbeat": "2026-10-07T10:58:18Z"
  },
  "queue": {
    "items": [
      {
        "job_id": "job_7k2m9qxa",
        "title": "phim_mau_01",
        "owner_id": "usr_4k8m2q7x",
        "owner_name": "Minh Anh",
        "status": "running",
        "current_stage": "tts",
        "position": 1
      },
      {
        "job_id": "job_2c8v5n1d",
        "title": "clip_en_03",
        "owner_id": "usr_6h3j8k1m",
        "owner_name": "Lê Thu Hà",
        "status": "queued",
        "current_stage": null,
        "position": 2
      }
    ],
    "tasks_queued": 1
  },
  "models": {
    "separate": {
      "adapter": "demucs",
      "model": "htdemucs"
    },
    "asr": {
      "adapter": "faster_whisper",
      "model": "large-v3 int8_float16 batch 8, căn mốc bằng whisperx_align"
    },
    "diarize": {
      "adapter": "pyannote",
      "model": "pyannote/speaker-diarization-3.1"
    },
    "translate": {
      "adapter": "qwen25_hf",
      "model": "Qwen2.5-7B-Instruct bitsandbytes NF4"
    },
    "tts": {
      "adapter": "indextts2_vi",
      "model": "dinhthuan/index-tts-2-vietnamese"
    },
    "mix": {
      "adapter": "ffmpeg_mix",
      "model": null
    }
  },
  "storage": {
    "data_dir": "/data",
    "free_gb": 182.4
  },
  "time": "2026-10-07T10:58:25Z"
}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 403 FORBIDDEN: có phiên nhưng không phải quản trị viên

Container API không cần GPU: worker GPU đọc pynvml và ghi trạng thái vào Redis mỗi 10 giây. models là adapter mặc định của từng khâu theo configs/pipeline.yaml và profile đang chạy. Job có thể chọn adapter TTS và adapter dịch khác qua options, nên gpu.current_adapter cho biết adapter thật sự đang chạy. Cổng kiểm tra sau bản fine-tune thử thất bại thì tts vẫn dùng adapter indextts2_vi; qua cổng thì ở GĐ3 cấu hình đổi sang checkpoint indextts25_vi tốt nhất. queue.items chỉ gồm job queued và running, position theo created_at và job đứng đầu là job đang được đẩy khâu GPU. Trang Hệ thống tự làm mới mỗi 5 giây. Chỉ quản trị viên (admin_session hoặc X-API-Key); trang /admin/system dùng endpoint này. Hàng chờ có owner_id và owner_name của chủ video. Không có mục đối soát credit trên trang Hệ thống; job đối soát chạy nền vẫn ghi log nếu lệch. Khu người dùng không hiện trạng thái hệ thống (F39).

##### ▸ GET /api/v1/system/capabilitiesCho frontend biết ngôn ngữ nguồn, adapter TTS và adapter dịch đang có, mức điều khiển thời lượng của từng adapter và giới hạn đầu vào. [Must] cần đăng nhập

Request

Không có body.

Response

```
{
  "source_langs": [
    "auto",
    "en",
    "zh"
  ],
  "tts": {
    "engine": "indextts2_vi",
    "duration_modes": [
      1,
      2
    ],
    "duration_factor_range": [
      0.5,
      2.0
    ]
  },
  "adapters": {
    "tts": [
      {
        "name": "indextts2_vi",
        "default": true,
        "clone": true,
        "needs_ref_text": false,
        "duration_modes": [
          1,
          2
        ],
        "duration_factor_range": [
          0.5,
          2.0
        ],
        "languages": [
          "vi"
        ],
        "available": true
      },
      {
        "name": "f5tts_vi",
        "default": false,
        "clone": true,
        "needs_ref_text": true,
        "duration_modes": [
          1,
          2
        ],
        "duration_factor_range": [
          0.5,
          2.0
        ],
        "languages": [
          "vi"
        ],
        "available": true
      },
      {
        "name": "vixtts",
        "default": false,
        "clone": true,
        "needs_ref_text": false,
        "duration_modes": [
          1
        ],
        "duration_factor_range": [
          0.8,
          1.25
        ],
        "languages": [
          "vi"
        ],
        "available": false
      },
      {
        "name": "indextts25_base",
        "default": false,
        "clone": true,
        "needs_ref_text": false,
        "duration_modes": [
          1,
          2
        ],
        "duration_factor_range": [
          0.5,
          2.0
        ],
        "languages": [
          "zh",
          "en"
        ],
        "available": true
      },
      {
        "name": "mms_tts_vie",
        "default": false,
        "clone": false,
        "needs_ref_text": false,
        "duration_modes": [
          1
        ],
        "duration_factor_range": [
          0.8,
          1.25
        ],
        "languages": [
          "vi"
        ],
        "available": false
      }
    ],
    "translate": [
      {
        "name": "qwen25_hf",
        "default": true,
        "languages": [
          "en",
          "zh"
        ],
        "uses_context": true,
        "respects_max_chars": true,
        "available": true
      },
      {
        "name": "qwen25_gguf",
        "default": false,
        "languages": [
          "en",
          "zh"
        ],
        "uses_context": true,
        "respects_max_chars": true,
        "available": true
      },
      {
        "name": "nllb200",
        "default": false,
        "languages": [
          "en",
          "zh"
        ],
        "uses_context": false,
        "respects_max_chars": false,
        "available": false
      }
    ]
  },
  "billing": {
    "credits_per_minute": 1,
    "signup_bonus": 10,
    "rounding": "ceil_minute",
    "extra_version": "same_as_new",
    "rerun_edited": "free",
    "credit_expiry": "none"
  },
  "diarize": true,
  "limits": {
    "max_upload_mb": 500,
    "max_media_duration": 600,
    "max_active_jobs": 5,
    "max_active_jobs_per_user": 2,
    "voice_sample_seconds": [5, 15],
    "preview_max_chars": 200
  }
}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key

adapters lấy từ registry (dubcore.core.registry.list_specs). Worker GPU khi khởi động gọi list_specs, kiểm tra python của venv từng adapter có tồn tại và import được (selfcheck), rồi ghi kết quả vào Redis; API đọc từ đó. Worker chưa từng chạy thì API tự gọi list_specs trong venv core (module adapter không import torch) và đặt available=false. Adapter chưa cài venv thì available=false. Cấp gốc: tts.engine là adapter TTS mặc định trong configs/pipeline.yaml; duration_modes và duration_factor_range ở cấp gốc là của adapter đó. Ở từng adapter, duration_modes có 1 khi adapter có núm tốc độ (regenerate), có 2 khi có điều khiển gốc (IndexTTS ép dừng, F5-TTS đặt tổng thời lượng), có 3 chỉ ở indextts25_vi khi checkpoint có embedding thời lượng (có sau khi fine-tune bản chính ở GĐ2). duration_factor_range đổi từ speed_range trong capabilities của adapter theo duration_factor = 1 / speed (lớn hơn 1 là dài hơn); adapter không có núm tốc độ thì null. indextts25_vi chỉ xuất hiện khi checkpoint đầu tiên được đăng ký (trong GĐ2). Số của vixtts và mms_tts_vie là giá trị tạm, chốt khi có bảng baseline cuối GĐ1. Khi rerun từ tts bằng script, chỉ chọn adapter có available=true và languages chứa vi; adapter có default=true là mặc định. Adapter có needs_ref_text=true chỉ dùng được khi mọi nhân vật ở voice_mode clone. POST /jobs và rerun trả 422 INVALID_OPTIONS khi options.tts.adapter hoặc options.translation.adapter không có trong danh sách hoặc có available=false, hay khi options.tts.duration_mode không thuộc duration_modes của adapter đã chọn. Vẫn mở cho mọi người dùng đã đăng nhập vì trang Tải lên và xử lý đọc ngôn ngữ nguồn và giới hạn file. billing là cài đặt giá hiện hành (extra_version, rerun_edited, credit_expiry như GET /admin/billing/settings), dùng để giải thích cách tính credit trên trang Credit.

##### ▸ POST /api/v1/system/cleanupDọn file trung gian của job cũ để giải phóng đĩa; tuỳ chọn lưu trữ job để dọn sâu hơn. [Could] chỉ quản trị viên

Request

```
{
  "older_than_days": 30,
  "dry_run": true,
  "archive": false
}
```

Response

```
{
  "dry_run": true,
  "older_than_days": 30,
  "archive": false,
  "jobs": 12,
  "archived_jobs": 0,
  "freed_bytes": 8123456789
}
```

Mã trả về

- 200 Thành công (dry_run=true chỉ tính, không xoá)
- 400 VALIDATION_ERROR: older_than_days nhỏ hơn 1 hoặc archive không phải boolean
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 403 FORBIDDEN: có phiên nhưng không phải quản trị viên

Trang Hệ thống cho chọn 14, 30 (khuyên dùng) hoặc 60 ngày, nút “Chạy thử” gửi dry_run=true, “Dọn sâu” ứng với archive=true. API dọn đồng bộ ngay trong tiến trình vì chỉ xoá file, không qua worker. Chỉ xét job completed, failed hoặc cancelled có updated_at cũ hơn older_than_days, bỏ qua job mẫu. archive=false (mặc định) chỉ xoá audio/source_44k.wav, tts/tmp/, mix/ và các output/r{n} cũ (giữ bản mới nhất); stems, tts, refs được giữ nên vẫn sửa và chạy lại được. archive=true xoá thêm stems/, tts/ và refs/ của các job đó rồi đặt archived=true. Job đã lưu trữ chỉ còn xem và tải output còn lại; mọi thao tác sửa hay chạy lại trả 409 JOB_ARCHIVED. archived_jobs là số job vừa được lưu trữ. Không đụng /data/voices, /data/eval/mos, /data/eval/bench và /data/eval/runs. Dọn output cũ làm mất các bản so sánh nhiều TTS (r1, r2...), nên cần tải về trước. Chỉ quản trị viên, áp cho job của mọi người dùng; sổ credit không bị đụng tới. Mỗi lần dọn thật (dry_run false) ghi một dòng system.cleanup vào admin_audit_log.

Eval MOS

##### ▸ GET /api/v1/eval/mos/setsLiệt kê các bộ khảo sát MOS (đang mở hoặc đã đóng) đã tạo bằng script. [Should] chỉ quản trị viên

Request

```
Không có body.
```

Response

```
{
  "items": [
    {
      "id": "set_4m8q2x7c",
      "name": "Bộ chính v1",
      "status": "open",
      "main": true,
      "systems": ["human_ref", "indextts2_vi_m2", "indextts25_vi_m2", "indextts25_vi_m3", "f5tts_vi_m2", "mms_tts_vie_m1"],
      "sentences": 30,
      "items": 180,
      "items_per_session": 30,
      "raters": 14,
      "ratings": 420,
      "min_raters": 20,
      "target_raters": 24,
      "link": "/eval/set_4m8q2x7c",
      "created_at": "2026-10-02T03:00:00Z",
      "closed_at": null
    },
    {
      "id": "set_9d2k5p1w",
      "name": "Bộ thử nghiệm",
      "status": "closed",
      "main": false,
      "systems": ["indextts2_vi_m2", "f5tts_vi_m2", "mms_tts_vie_m1"],
      "sentences": 10,
      "items": 30,
      "items_per_session": 10,
      "raters": 3,
      "ratings": 30,
      "min_raters": null,
      "target_raters": null,
      "link": "/eval/set_9d2k5p1w",
      "created_at": "2026-09-28T03:00:00Z",
      "closed_at": "2026-10-01T10:00:00Z"
    }
  ]
}
```

Mã trả về

- 200 Thành công; chưa có bộ nào thì items rỗng
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 403 FORBIDDEN: có phiên nhưng không phải quản trị viên

Bộ khảo sát tạo bằng script python -m app.eval.build_mos_set: lấy audio của các hệ thống TTS do dubcore.bench sinh trong /data/eval/runs/{run_id}/, lấy human_ref từ bản thu trong /data/eval/bench/{suite}/, chuẩn hoá cùng độ to -16 LUFS, chép sang /data/eval/mos/{set_id}/ và sinh mi_ ngẫu nhiên. Web không có API tạo bộ; mở hoặc đóng bộ bằng python -m app.eval.close_set {set_id} (hoặc --reopen). Bộ đóng không nhận người nghe mới (không có link để chia sẻ), phiên đang làm vẫn nộp tiếp được. Khoá hệ thống có dạng <adapter>_m<mức>. Bộ chính v1 gồm đúng 6 hệ thống trên: 30 câu thoại × 6 hệ thống = 180 bài, chia theo hình vuông Latin nên mỗi phiên nghe 30 bài, mỗi câu một lần và mỗi hệ thống 5 bài; mms_tts_vie_m1 là mốc thấp. indextts25_vi_m1 và vixtts_m1 không nằm trong bộ chính, chỉ dùng để so A/B. Bộ thử nghiệm (10 câu × 3 hệ thống, 3 người) dùng để thử trang khảo sát, không đưa vào báo cáo. min_raters và target_raters là mức tối thiểu 20 và mục tiêu 24 người cho trang /admin/eval hiện tiến độ (“Cần thêm 6 người để đủ mức tối thiểu 20 người”). Chỉ quản trị viên; các endpoint chấm điểm vẫn công khai.

##### ▸ POST /api/v1/eval/mos/sessionsTạo phiên chấm cho một người nghe và nhận 30 bài nghe đã xáo trộn cùng mã lượt trả lời. [Should] công khai

Request

```
{
  "set_id": "set_4m8q2x7c",
  "rater_name": "Hội đồng 1"
}

rater_name là biệt danh, không bắt buộc, tối đa 40 ký tự.
```

Response

```
201 Created, Location: /api/v1/eval/mos/sessions/mos_5q8w2e3r
{
  "session_id": "mos_5q8w2e3r",
  "response_code": "5Q8W-2E3R",
  "set_id": "set_4m8q2x7c",
  "criteria": [
    {"key": "naturalness", "label": "Giọng nghe có tự nhiên không?", "min": 1, "max": 5},
    {"key": "similarity", "label": "Giọng có giống giọng gốc của nhân vật không?", "min": 1, "max": 5},
    {"key": "sync", "label": "Lời nói có khớp với khẩu hình và thời gian không?", "min": 1, "max": 5, "only_with_video": true}
  ],
  "items": [
    {
      "item_id": "mi_q7w2k9ze",
      "audio_url": "/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=mos_5q8w2e3r",
      "reference_url": "/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=mos_5q8w2e3r&kind=reference",
      "video_url": "/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=mos_5q8w2e3r&kind=video",
      "text_vi": "Sao giờ anh mới tới?"
    },
    {
      "item_id": "mi_3v8n1c6x",
      "audio_url": "/api/v1/eval/mos/items/mi_3v8n1c6x/audio?session=mos_5q8w2e3r",
      "reference_url": "/api/v1/eval/mos/items/mi_3v8n1c6x/audio?session=mos_5q8w2e3r&kind=reference",
      "video_url": null,
      "text_vi": "Đường kẹt xe quá, xin lỗi nhé."
    }
  ],
  "total": 30,
  "rated_item_ids": []
}
```

Mã trả về

- 201 Đã tạo phiên
- 400 VALIDATION_ERROR: thiếu set_id, set_id không tồn tại hoặc rater_name dài hơn 40 ký tự
- 409 MOS_SET_CLOSED: bộ đã đóng, không nhận người nghe mới

Mỗi phiên nhận 30 bài theo hình vuông Latin (mỗi câu một lần, mỗi hệ thống 5 bài) với thứ tự xáo riêng, lưu ở mos_sessions.item_order. Response không lộ tên hệ thống. Ví dụ rút gọn còn 2 trong 30 bài; video_url null khi bài không kèm video, khi đó trang không hỏi câu “khớp khẩu hình” và sync gửi null. Frontend lưu session_id vào localStorage để quay lại trên cùng máy. response_code hiện ở cuối khảo sát (“Mã lượt trả lời của bạn”); người nghe muốn rút lại câu trả lời thì gửi mã này cho người chia sẻ link, quản trị viên xoá bằng DELETE /api/v1/admin/eval/mos/responses/{response_code}. Chỉ lưu biệt danh, không lưu tên thật hay email.

##### ▸ GET /api/v1/eval/mos/sessions/{session_id}Mở lại một phiên chấm để biết bài nào đã chấm và làm tiếp. [Should] công khai

Request

```
Không có body.
```

Response

```
{
  "session_id": "mos_5q8w2e3r",
  "response_code": "5Q8W-2E3R",
  "set_id": "set_4m8q2x7c",
  "rater_name": "Hội đồng 1",
  "criteria": [
    {"key": "naturalness", "label": "Giọng nghe có tự nhiên không?", "min": 1, "max": 5},
    {"key": "similarity", "label": "Giọng có giống giọng gốc của nhân vật không?", "min": 1, "max": 5},
    {"key": "sync", "label": "Lời nói có khớp với khẩu hình và thời gian không?", "min": 1, "max": 5, "only_with_video": true}
  ],
  "items": [
    {
      "item_id": "mi_q7w2k9ze",
      "audio_url": "/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=mos_5q8w2e3r",
      "reference_url": "/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=mos_5q8w2e3r&kind=reference",
      "video_url": "/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=mos_5q8w2e3r&kind=video",
      "text_vi": "Sao giờ anh mới tới?"
    },
    {
      "item_id": "mi_3v8n1c6x",
      "audio_url": "/api/v1/eval/mos/items/mi_3v8n1c6x/audio?session=mos_5q8w2e3r",
      "reference_url": "/api/v1/eval/mos/items/mi_3v8n1c6x/audio?session=mos_5q8w2e3r&kind=reference",
      "video_url": null,
      "text_vi": "Đường kẹt xe quá, xin lỗi nhé."
    }
  ],
  "total": 30,
  "rated_item_ids": [
    "mi_q7w2k9ze"
  ]
}
```

Mã trả về

- 200 Thành công, kể cả khi bộ đã đóng
- 404 MOS_SESSION_NOT_FOUND: không có phiên này hoặc phiên đã bị xoá theo mã lượt trả lời

Trang chấm gọi khi tải lại hoặc mở lại link, hiện “Bạn đang làm dở” và nhảy tới bài đầu tiên chưa có trong rated_item_ids. Không trả lại điểm đã chấm để người nghe không bị ảnh hưởng khi nghe lại. Nhận 404 thì trang báo “Không tìm thấy phần bạn làm dở” và cho bắt đầu lại từ câu 1.

##### ▸ POST /api/v1/eval/mos/sessions/{session_id}/ratingsNộp điểm cho một hoặc nhiều bài nghe trong phiên. [Should] công khai

Request

```
{
  "ratings": [
    {
      "item_id": "mi_q7w2k9ze",
      "naturalness": 4,
      "similarity": 3,
      "sync": 4,
      "comment": "Cuối câu hơi nhanh"
    },
    {
      "item_id": "mi_3v8n1c6x",
      "naturalness": 3,
      "similarity": 3,
      "sync": null,
      "comment": null
    }
  ]
}
```

Response

```
{
  "session_id": "mos_5q8w2e3r",
  "saved": 2,
  "rated": 2,
  "remaining": 28
}
```

Mã trả về

- 200 Đã lưu
- 400 VALIDATION_ERROR: điểm ngoài 1 đến 5, item_id không thuộc phiên, sync khác null ở bài không có video hoặc thiếu sync ở bài có video, comment dài hơn 500 ký tự
- 404 MOS_SESSION_NOT_FOUND: không có phiên này hoặc đã bị xoá

Ghi theo khoá (session_id, item_id) nên nộp lại sẽ ghi đè, an toàn khi mạng chập chờn; frontend nộp ngay khi bấm “Câu tiếp”. sync là null khi bài không có đoạn phim (video_url null). comment là nhận xét tuỳ chọn, tối đa 500 ký tự. Bộ đã đóng vẫn nhận điểm của phiên đã tạo trước đó.

##### ▸ GET /api/v1/eval/mos/items/{item_id}/audioPhát audio bài nghe, mẫu tham chiếu hoặc clip video trong phạm vi một phiên chấm. [Should] công khai

Request

```
Query: ?session=mos_5q8w2e3r&kind=sample
kind: sample (mặc định, bài cần chấm), reference (câu gốc để so độ giống giọng), video (clip có giọng Việt để chấm sync)
Header tuỳ chọn: Range
```

Response

```
200 OK, không có body JSON.
Content-Type: audio/wav (kind=video là video/mp4)
Accept-Ranges: bytes
Cache-Control: private, max-age=3600
Content-Disposition: inline; filename="mi_q7w2k9ze.wav"
Có header Range thì trả 206 kèm Content-Range.
```

Mã trả về

- 200 Trả file
- 206 Trả một phần theo Range
- 400 VALIDATION_ERROR: thiếu session hoặc kind sai giá trị
- 404 MOS_SESSION_NOT_FOUND: không có phiên này
- 404 OUTPUT_NOT_FOUND: bài không thuộc phiên hoặc không có file cho kind này

Header và tên file không chứa tên hệ thống để giữ chấm mù. File đọc từ /data/eval/mos/{set_id}/, đã chuẩn hoá cùng độ to -16 LUFS nên độ to không làm lệch điểm. File không phụ thuộc job nên xoá job không ảnh hưởng MOS.

##### ▸ GET /api/v1/eval/mos/resultsTổng hợp điểm MOS theo từng hệ thống của một bộ, kèm khoảng tin cậy 95%. [Should] chỉ quản trị viên

Request

```
Query: ?set_id=set_4m8q2x7c&format=json
format=csv để tải bảng đưa vào báo cáo
```

Response

```
{
  "set_id": "set_4m8q2x7c",
  "status": "open",
  "raters": 14,
  "ratings": 420,
  "min_raters": 20,
  "enough_raters": false,
  "systems": [
    {
      "system": "human_ref",
      "n": 70,
      "naturalness": {"mean": 4.52, "ci95": 0.14},
      "similarity": null,
      "sync": null
    },
    {
      "system": "indextts2_vi_m2",
      "n": 70,
      "naturalness": {"mean": 3.61, "ci95": 0.19},
      "similarity": {"mean": 3.48, "ci95": 0.21},
      "sync": {"mean": 3.72, "ci95": 0.24}
    },
    {
      "system": "indextts25_vi_m2",
      "n": 70,
      "naturalness": {"mean": 3.84, "ci95": 0.18},
      "similarity": {"mean": 3.66, "ci95": 0.20},
      "sync": {"mean": 3.79, "ci95": 0.23}
    },
    {
      "system": "indextts25_vi_m3",
      "n": 70,
      "naturalness": {"mean": 3.79, "ci95": 0.19},
      "similarity": {"mean": 3.63, "ci95": 0.21},
      "sync": {"mean": 3.95, "ci95": 0.22}
    },
    {
      "system": "f5tts_vi_m2",
      "n": 70,
      "naturalness": {"mean": 3.52, "ci95": 0.20},
      "similarity": {"mean": 3.41, "ci95": 0.22},
      "sync": {"mean": 3.88, "ci95": 0.23}
    },
    {
      "system": "mms_tts_vie_m1",
      "n": 70,
      "naturalness": {"mean": 2.86, "ci95": 0.21},
      "similarity": {"mean": 1.62, "ci95": 0.17},
      "sync": null
    }
  ]
}
```

Mã trả về

- 200 Thành công (format=csv trả text/csv; charset=utf-8 với Content-Disposition: attachment; filename="mos_set_4m8q2x7c.csv")
- 400 VALIDATION_ERROR: thiếu set_id, set_id không tồn tại hoặc format sai
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 403 FORBIDDEN: có phiên nhưng không phải quản trị viên

ci95 = 1.96 × độ lệch chuẩn / căn bậc hai của n, n là số phiếu của hệ thống. Mỗi phiên là một người nghe, ratings đếm số bài đã chấm (14 người × 30 bài = 420, mỗi hệ thống n = 14 × 5 = 70). similarity của human_ref là null vì người đọc khác người trong phim (trang ghi “Không tính”); sync là null với hệ thống có đoạn nghe không kèm video (human_ref, mms_tts_vie_m1; trang ghi “Không đo”). enough_raters=false khi raters nhỏ hơn min_raters, trang ghi kết quả chỉ để tham khảo; hai khoảng ci95 chồng nhau thì trang ghi “chưa đủ chắc” thay vì xếp hơn kém. Số trong ví dụ chỉ để minh hoạ, chưa phải kết quả đo. format=csv có một dòng mỗi hệ thống với cột system,n,naturalness_mean,naturalness_ci95,similarity_mean,similarity_ci95,sync_mean,sync_ci95, ô null để trống; ghép với python -m dubcore.bench report theo khoá <adapter>_m<mức>. Chỉ quản trị viên; xem và tải CSV ở /admin/eval.

##### ▸ DELETE /api/v1/admin/eval/mos/responses/{response_code}Xoá một lượt trả lời khảo sát theo mã người nghe gửi (ví dụ 5Q8W-2E3R). [Should] chỉ quản trị viên

Request

```
Ví dụ: DELETE /api/v1/admin/eval/mos/responses/5Q8W-2E3R
Mã không phân biệt hoa thường, nhận cả dạng không có gạch nối (5Q8W2E3R).
```

Response

```
204 No Content, không có body.
```

Mã trả về

- 204 Đã xoá phiên mos_5q8w2e3r cùng mọi điểm và nhận xét của phiên
- 400 VALIDATION_ERROR: mã không đúng dạng 4 ký tự, gạch nối, 4 ký tự
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 403 FORBIDDEN: có phiên nhưng không phải quản trị viên
- 404 MOS_SESSION_NOT_FOUND: không có lượt trả lời ứng với mã, hoặc đã xoá

response_code là 8 ký tự sau mos_ viết hoa, nên API đổi 5Q8W-2E3R thành mos_5q8w2e3r rồi xoá dòng mos_sessions trong một transaction (mos_ratings xoá theo CASCADE) và ghi admin_audit_log action mos.response_delete chỉ với mã và số điểm đã xoá. Kết quả và CSV tính lại ngay ở lần gọi sau. Người nghe mở lại link trên máy cũ thì thấy “Không tìm thấy phần bạn làm dở”. Script python -m app.eval.delete_session <session_id> vẫn dùng được khi không có web.

Tài khoản

##### ▸ POST /api/v1/auth/registerTạo tài khoản user bằng email, tặng credit theo cài đặt rồi đăng nhập luôn. [Must] công khai

Request

```
{"email": "minhanh@example.com", "password": "matkhau-cua-minh-anh", "display_name": "Minh Anh", "accept_terms": true}
```

Response

```
201 Created, Set-Cookie: session=...; HttpOnly; SameSite=Lax; Max-Age=604800
{"id": "usr_4k8m2q7x", "email": "minhanh@example.com", "display_name": "Minh Anh", "role": "user", "status": "active", "credits": {"balance": 10, "held": 0, "low_balance": false}, "created_at": "2026-10-01T02:14:09Z"}
```

Mã trả về

- 201 Đã tạo, cộng credit tặng và đặt cookie session
- 400 VALIDATION_ERROR: thiếu trường, email sai định dạng, display_name rỗng hoặc dài hơn 60 ký tự, accept_terms khác true
- 409 EMAIL_TAKEN: email đã có tài khoản, không phân biệt hoa thường
- 422 WEAK_PASSWORD: dưới 8 hoặc trên 128 ký tự, hoặc trùng email
- 429 RATE_LIMITED: quá 5 lần mỗi giờ từ một IP

Một transaction: tạo users (role user), gọi CreditService.grant_signup với số credit tặng theo signup_bonus của cài đặt giá (0 đến 500, mặc định 10) với khoá signup:usr_... nên không tặng hai lần, rồi cấp cookie. Không tạo được role admin. Cookie tạo khi đăng ký là cookie phiên như remember_me=false. accept_terms ứng với ô “Tôi đồng ý với điều khoản sử dụng”. Khi bật F57, bước tặng chuyển sang lúc xác minh email.

##### ▸ POST /api/v1/auth/password-reset/requestGửi thư đặt lại mật khẩu. [Should] công khai

Request

```
{"email": "minhanh@example.com"}
```

Response

```
202 Accepted
{"message": "Nếu email này có tài khoản, bạn sẽ nhận được thư trong vài phút."}
```

Mã trả về

- 202 Luôn cùng một câu dù email có tài khoản hay không
- 400 VALIDATION_ERROR
- 429 RATE_LIMITED: quá 3 lần mỗi giờ cho một email

F58, Should, GĐ3. Token ngẫu nhiên lưu dạng băm trong auth_tokens (purpose reset), link dùng được 30 phút, dùng một lần; gửi lại thì token cũ hết hiệu lực (“Đã gửi lại một link mới. Link cũ không còn dùng được.”); liên kết mở /login?reset=<token>. Email của tài khoản admin vẫn nhận cùng câu trả lời nhưng không có thư: mật khẩu quản trị chỉ đặt lại bằng script do trưởng nhóm chạy.

##### ▸ POST /api/v1/auth/password-reset/confirmĐặt mật khẩu mới bằng token trong thư. [Should] công khai

Request

```
{"token": "...", "new_password": "..."}
```

Response

```
204 No Content
```

Mã trả về

- 204 Đã đặt, mọi phiên cũ bị thu hồi
- 400 VALIDATION_ERROR
- 410 TOKEN_INVALID: token sai, đã dùng hoặc hết hạn
- 422 WEAK_PASSWORD

Tăng session_version; không tự đăng nhập, người dùng đăng nhập lại.

##### ▸ POST /api/v1/auth/verify-emailXác minh email bằng token trong thư và cộng credit tặng. [Could] công khai

Request

```
{"token": "..."}
```

Response

```
200 OK
{"email_verified": true, "credits": {"balance": 10, "held": 0}}
```

Mã trả về

- 200 Đã xác minh
- 400 VALIDATION_ERROR
- 410 TOKEN_INVALID: token sai, đã dùng hoặc quá 24 giờ

Chỉ có khi bật F57. Tặng credit qua CreditService với khoá signup:usr_... nên bấm lại không cộng thêm.

##### ▸ POST /api/v1/auth/verify-email/resendGửi lại thư xác minh. [Could] cần đăng nhập

Request

```
Không có body.
```

Response

```
204 No Content
```

Mã trả về

- 204 Đã gửi, hoặc email đã xác minh từ trước
- 401 UNAUTHORIZED
- 429 RATE_LIMITED: quá 3 lần mỗi giờ

Token cũ hết hiệu lực khi gửi token mới.

Credit

##### ▸ GET /api/v1/credits/balanceSố dư khả dụng và số đang giữ tạm. [Must] cần đăng nhập

Request

```
Không có body.
```

Response

```
{"balance": 12, "held": 5, "minutes_available": 12, "credits_per_minute": 1, "low_balance": false, "low_balance_threshold": 5}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED

balance đọc từ users.balance (đã trừ phần giữ), held là tổng credit_holds đang held. Chip trên thanh trên cùng dùng endpoint này và sự kiện credit.updated.

##### ▸ GET /api/v1/credits/ledgerLịch sử credit có phân trang và lọc Nạp, Sử dụng, Hoàn. [Must] cần đăng nhập

Request

```
Query: ?category=refund&from=2026-10-01&to=2026-10-08&page=1&page_size=20. category nhận topup, usage, refund, adjustment; bỏ trống là Tất cả.
```

Response

```
{"items": [{"id": "led_6c7d8e9f", "category": "refund", "type": "release", "amount": 5, "balance_after": 35, "hold_status": null, "description": "Hoàn credit “Trailer mới” gặp sự cố", "job": {"id": "job_5r8t2w6y", "title": "Trailer mới", "run_no": 1}, "order_id": null, "reason": null, "created_at": "2026-10-06T03:19:00Z"}], "page": 1, "page_size": 20, "total": 3}
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR: category lạ, from sau to, page_size lớn hơn 100
- 401 UNAUTHORIZED

Ánh xạ: topup gồm signup_bonus và purchase; usage là dòng hold kèm hold_status held, charged hoặc released; refund là release; adjustment gồm adjust và purchase_reversal. Dòng charge (amount 0) không hiện riêng mà đổi hold_status của dòng hold. Minh Anh có 14 dòng (lọc refund còn 3), dòng mới nhất balance_after 12: tặng 10, mua Gói Dùng thử 30, đã trừ 23 (Tập 2 cắt 5, Phim mẫu 01 ba bản 18), đang giữ 5 (Phỏng vấn tiếng Anh 3, Clip tiếng Anh 03 2). Sắp theo seq giảm dần.

##### ▸ GET /api/v1/credits/estimateBáo trước số credit cho video mới, lần chạy lại hoặc bản giọng khác. [Must] cần đăng nhập

Request

```
Query, đúng một trong hai: ?duration=312.48 | ?job_id=job_4n8w2c5r&from_stage=tts&tts_adapter=mms_tts_vie&duration_mode=1
```

Response

```
{"kind": "new_version", "duration": 312.48, "minutes": 6, "credits_per_minute": 1, "credits": 6, "free": false, "balance": 12, "enough": true, "shortfall": 0, "balance_after": 6, "suggested_pack_id": null}
Thiếu credit (Lê Thu Hà, 2 credit, ?duration=312.48): kind dub, credits 6, enough false, shortfall 4, suggested_pack_id pack_2d4f6h8k.
```

Mã trả về

- 200 Thành công, không ghi gì
- 400 VALIDATION_ERROR: không có hoặc có cả duration lẫn job_id; from_stage lạ
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND
- 422 MEDIA_TOO_LONG: duration lớn hơn 600
- 422 INVALID_OPTIONS: tts_adapter hoặc duration_mode không hợp lệ

Dùng chung hàm quote(job, from_stage, voice_key) với POST /jobs và rerun (xem credit_flow). kind nhận dub, new_version, rerender (free true) hoặc reuse_hold (job chờ duyệt, credits 0). suggested_pack_id là gói đang bán nhỏ nhất đủ shortfall.

Thanh toán

##### ▸ GET /api/v1/billing/packsCác gói đang bán và thông tin giá công khai. [Must] công khai

Request

```
Không có body.
```

Response

```
{"packs": [{"id": "pack_2d4f6h8k", "name": "Gói Dùng thử", "credits": 30, "price_vnd": 99000, "badge": null}, {"id": "pack_3p5r7t9v", "name": "Gói Phổ biến", "credits": 100, "price_vnd": 279000, "badge": "Tiết kiệm 15%"}, {"id": "pack_4w6x8y0z", "name": "Gói Lớn", "credits": 300, "price_vnd": 749000, "badge": null}], "pricing": {"credits_per_minute": 1, "signup_bonus": 10}, "methods": ["bank_qr", "e_wallet", "card"], "simulated": true}
```

Mã trả về

- 200 Thành công

Chỉ trả gói is_active, sắp theo sort_order. Gói Sinh viên (pack_6k8m2p4r) đã ngừng bán nên không có ở đây. Trang /login đọc pricing.signup_bonus.

##### ▸ POST /api/v1/billing/ordersTạo đơn mua gói ở trạng thái pending. [Must] cần đăng nhập

Request

```
Header tuỳ chọn: Idempotency-Key: 9f1c2a7e-4b3d-4e8a-a1f0-6c2d8b5e7a31
{"pack_id": "pack_3p5r7t9v", "method": "bank_qr"}
```

Response

```
201 Created, Location: /api/v1/billing/orders/ord_3x7m2k9q
{"id": "ord_3x7m2k9q", "code": "GD-10567", "status": "pending", "pack": {"id": "pack_3p5r7t9v", "name": "Gói Phổ biến"}, "credits": 100, "amount_vnd": 279000, "method": "bank_qr", "provider": "simulated", "next_action": {"type": "qr", "qr_payload": "LTV-DEMO|GD-10567|279000", "transfer_note": "GD10567"}, "created_at": "2026-10-08T14:35:10Z", "expires_at": "2026-10-08T14:50:10Z", "paid_at": null}
```

Mã trả về

- 201 Đã tạo; gửi lại cùng Idempotency-Key và cùng body thì nhận lại response này kèm Idempotent-Replayed: true
- 400 VALIDATION_ERROR: thiếu pack_id, method lạ
- 401 UNAUTHORIZED
- 404 PACK_NOT_FOUND
- 409 PACK_INACTIVE: gói đã ngừng bán
- 422 IDEMPOTENCY_KEY_MISMATCH: cùng khoá khác body
- 429 RATE_LIMITED: quá 10 đơn mỗi giờ

Chụp tên gói, credit, giá vào orders. Mỗi tài khoản tối đa 1 đơn pending: đơn mới làm đơn cũ thành expired. Hạn bằng order_expiry_minutes (mặc định 15): mã QR thanh toán thử hiệu lực 15 phút, quá hạn thì đơn chờ thành expired. Khoá lưu ở orders.request_key, UNIQUE(user_id, request_key). Với sandbox (F59) next_action có thể là redirect.

##### ▸ GET /api/v1/billing/orders/{order_id}Trạng thái một đơn của chính mình. [Must] cần đăng nhập

Request

```
Không có body.
```

Response

```
{"id": "ord_3x7m2k9q", "code": "GD-10567", "status": "succeeded", "credits": 100, "amount_vnd": 279000, "paid_at": "2026-10-08T14:36:02Z", "ledger_entry_id": "led_8r2t4v6x", "balance_after": 112, "invoice_no": "HĐ-10567"}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED
- 404 ORDER_NOT_FOUND: không có hoặc của người khác

Đọc đơn pending đã quá expires_at thì chuyển expired ngay trong request. status nhận pending, succeeded, failed, expired, refunded.

##### ▸ POST /api/v1/billing/orders/{order_id}/confirmNút 'Tôi đã thanh toán' hoặc 'Giả lập thanh toán thất bại' của thanh toán thử. [Must] cần đăng nhập

Request

```
{"outcome": "succeeded"}
```

Response

```
200 OK, cùng dạng GET đơn: status succeeded, ledger_entry_id led_8r2t4v6x, balance_after 112, invoice_no HĐ-10567
```

Mã trả về

- 200 Đã áp kết quả; gọi lại với cùng outcome trả kết quả cũ, không cộng thêm
- 400 VALIDATION_ERROR: outcome không phải succeeded hoặc failed
- 401 UNAUTHORIZED
- 404 ORDER_NOT_FOUND
- 404 SIMULATION_DISABLED: PAYMENT_PROVIDER không phải simulated
- 409 ORDER_NOT_PENDING: đơn đã có kết quả khác
- 410 ORDER_EXPIRED: đơn quá hạn, chọn gói lại

Gọi complete_order(order) dùng chung với webhook: khoá dòng orders FOR UPDATE, ghi dòng purchase với khoá order:ord_..., cập nhật users.balance, cấp invoice_no. Ghi provider_ref SIM-3X7M2K9Q.

##### ▸ GET /api/v1/billing/orders/{order_id}/invoiceHoá đơn của đơn thành công (nút “Tải hoá đơn”). [Should] cần đăng nhập

Request

```
Query: ?format=html (mặc định json)
```

Response

```
{"invoice_no": "HĐ-10507", "order_id": "ord_8c4v6b2n", "code": "GD-10507", "buyer": {"name": "Minh Anh", "email": "minhanh@example.com"}, "pack_name": "Gói Dùng thử", "credits": 30, "amount_vnd": 99000, "method": "bank_qr", "paid_at": "2026-10-03T02:15:00Z", "simulated": true, "note": "Hoá đơn minh hoạ của thanh toán thử, không phải hoá đơn thuế"}
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR: format lạ
- 401 UNAUTHORIZED
- 404 ORDER_NOT_FOUND
- 409 INVOICE_NOT_AVAILABLE: đơn chưa thành công

Trang Credit có nút “Tải hoá đơn” ở dòng mua gói trong lịch sử (ví dụ HĐ-10507 của Gói Dùng thử ngày 03/10). format=html trả trang in được, trình duyệt lưu PDF. Đây là hoá đơn minh hoạ của thanh toán thử, không phải hoá đơn thuế, và ghi rõ như vậy trên trang. Đơn đã hoàn tiền vẫn có hoá đơn, ghi thêm “Đã hoàn tiền”.

##### ▸ POST /api/v1/billing/webhookNhận kết quả từ cổng sandbox. [Could] công khai

Request

```
Header: X-Signature: t=1760000000,v1=<hmac-sha256>
{"event_id": "evt_...", "type": "payment.succeeded", "order_id": "ord_...", "provider_ref": "..."}
```

Response

```
200 OK {"received": true}
```

Mã trả về

- 200 Đã nhận, kể cả sự kiện trùng
- 400 VALIDATION_ERROR: body không đọc được
- 401 WEBHOOK_SIGNATURE_INVALID: sai chữ ký, timestamp lệch quá 5 phút hoặc chưa cấu hình PAYMENT_WEBHOOK_SECRET

Chỉ khi PAYMENT_PROVIDER là sandbox. Lưu payment_events UNIQUE(provider, event_id) rồi gọi complete_order; khoá order:ord_... nên không cộng hai lần.

Quản trị

##### ▸ POST /api/v1/admin/auth/loginĐăng nhập khu quản trị bằng email, mật khẩu và mã xác thực 6 số, cấp cookie admin_session riêng. [Must] công khai

Request

```
{"email": "quantri@example.com", "password": "...", "otp_code": "123456"}
```

Response

```
200 OK, Set-Cookie: admin_session=...; Path=/api/v1; HttpOnly; SameSite=Strict; Max-Age=28800
{"user": {"id": "usr_9q2w7e4r", "email": "quantri@example.com", "display_name": "Quản trị viên", "role": "admin"}, "expires_at": "2026-10-08T22:32:20Z"}
```

Mã trả về

- 200 Đăng nhập thành công, phiên 8 giờ
- 400 VALIDATION_ERROR: thiếu email, password hoặc otp_code; otp_code không phải 6 chữ số
- 401 INVALID_CREDENTIALS: sai email hoặc mật khẩu, câu chung “Email hoặc mật khẩu chưa đúng”, chậm 1 giây
- 401 TOTP_INVALID: mã sai hoặc đã quá chu kỳ 30 giây
- 403 FORBIDDEN: tài khoản user, details.reason not_admin, message “Email này là tài khoản người dùng, chưa có quyền vào khu quản trị.”
- 403 ACCOUNT_LOCKED
- 429 RATE_LIMITED: sai 3 lần liên tiếp (mật khẩu hoặc mã) với cùng email thì tạm dừng 1 phút, details {"retry_after": 60} và header Retry-After; hoặc 20 lần sai trong 15 phút theo IP

TOTP bắt buộc với mọi tài khoản admin (F68, Should): python -m app.users.create --role admin sinh totp_secret_enc và in mã QR để cài ứng dụng xác thực; mục “Không lấy được mã?” trên trang hướng dẫn nhờ trưởng nhóm đặt lại bằng python -m app.users.reset_totp. Thứ tự kiểm: mật khẩu, rồi vai trò, rồi mã; 403 not_admin chỉ trả khi mật khẩu đúng nên không lộ email nào có tài khoản. Mật khẩu quản trị không đặt lại qua email; trưởng nhóm đặt lại bằng script. Phiên quản trị 8 giờ, SameSite=Strict, không có ô ghi nhớ. Chỉ lần đăng nhập thành công ghi admin_audit_log action admin.login. Không cấp cookie session của ứng dụng người dùng.

##### ▸ POST /api/v1/admin/auth/logoutXoá cookie admin_session. [Must] chỉ quản trị viên

Request

```
Không có body.
```

Response

```
204 No Content
```

Mã trả về

- 204 Đã đăng xuất, kể cả khi phiên đã hết hạn

Chỉ xoá cookie; muốn thu hồi mọi phiên thì đổi mật khẩu.

##### ▸ GET /api/v1/admin/auth/meKiểm phiên quản trị khi mở /admin. [Must] chỉ quản trị viên

Request

```
Không có body.
```

Response

```
{"user": {"id": "usr_9q2w7e4r", "display_name": "Quản trị viên", "role": "admin"}, "expires_at": "2026-10-08T22:32:20Z"}
```

Mã trả về

- 200 Phiên hợp lệ
- 401 UNAUTHORIZED: không có admin_session hoặc hết hạn
- 403 FORBIDDEN: có phiên user nhưng không phải admin

Frontend khu quản trị gọi khi khởi động; 401 thì chuyển sang /admin/login.

##### ▸ GET /api/v1/admin/statsSố liệu trang Tổng quan. [Should] chỉ quản trị viên

Request

```
Query: ?range=14d (7d, 14d hoặc 30d)
```

Response

```
{"timezone": "Asia/Ho_Chi_Minh", "generated_at": "2026-10-08T14:32:20Z", "tiles": {"users_total": 248, "users_new_this_week": 31, "jobs_today": 42, "credits_used_this_month": 3120, "revenue_this_month_vnd": 8640000, "jobs_failed_24h": 2}, "credits_used_daily": [{"date": "2026-09-25", "credits": 236}, {"date": "2026-09-26", "credits": 251}, {"date": "2026-09-27", "credits": 198}, {"date": "2026-09-28", "credits": 274}, {"date": "2026-09-29", "credits": 289}, {"date": "2026-09-30", "credits": 305}, {"date": "2026-10-01", "credits": 312}, {"date": "2026-10-02", "credits": 356}, {"date": "2026-10-03", "credits": 401}, {"date": "2026-10-04", "credits": 377}, {"date": "2026-10-05", "credits": 428}, {"date": "2026-10-06", "credits": 455}, {"date": "2026-10-07", "credits": 539}, {"date": "2026-10-08", "credits": 252}], "queue": {"running": 1, "queued": 3, "awaiting_speakers": 3, "awaiting_review": 4, "summary": "1 video đang xử lý, 3 video đang xếp hàng"}, "recent_orders": [{"id": "ord_5h8j2k4m", "user": "Lê Thu Hà", "pack_name": "Gói Dùng thử", "amount_vnd": 99000, "status": "pending"}, {"id": "ord_7n2q4s6v", "user": "Trần Quốc Bảo", "pack_name": "Gói Phổ biến", "amount_vnd": 279000, "status": "succeeded"}, {"id": "ord_9b3d5f7h", "user": "Nguyễn Hoàng Nam", "pack_name": "Gói Lớn", "amount_vnd": 749000, "status": "refunded"}], "incidents": [{"job_id": "job_9w3e5r7t", "title": "phong_su_bien", "user": "Trần Quốc Bảo", "error_code": "GPU_OUT_OF_MEMORY", "refunded_credits": 4}, {"job_id": "job_2k4m6p8r", "title": "bai_hoc_so_3", "user": "Lê Thu Hà", "error_code": "NO_SPEECH_DETECTED", "refunded_credits": 2}]}
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR: range lạ
- 401 UNAUTHORIZED
- 403 FORBIDDEN

credits_used là tổng credit_holds charged theo settled_at; 8 ngày tháng 10 cộng lại 3120. Doanh thu là đơn succeeded trong tháng (45 Gói Dùng thử, 15 Gói Phổ biến; 60 đơn thành công trong 66 giao dịch), đơn refunded không tính. Tài khoản hệ thống và job exempt không vào số liệu.

##### ▸ GET /api/v1/admin/usersDanh sách người dùng có tìm kiếm và lọc. [Must] chỉ quản trị viên

Request

```
Query: ?q=minh&status=active&role=user&sort=created_at&page=1&page_size=20
```

Response

```
{"items": [{"id": "usr_4k8m2q7x", "display_name": "Minh Anh", "email": "minhanh@example.com", "role": "user", "status": "active", "balance": 12, "held": 5, "jobs": 9, "created_at": "2026-10-01T02:14:09Z", "last_active_at": "2026-10-08T14:30:12Z"}], "page": 1, "page_size": 20, "total": 1}
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR: status, role hoặc sort lạ
- 401 UNAUTHORIZED
- 403 FORBIDDEN

q tìm không phân biệt hoa thường trên email và display_name. Tài khoản hệ thống usr_00000001 không hiện.

##### ▸ GET /api/v1/admin/users/{user_id}Hồ sơ, số dư, tổng hợp credit và video gần đây của một người. [Must] chỉ quản trị viên

Request

```
Không có body.
```

Response

```
{"user": {"id": "usr_4k8m2q7x", "display_name": "Minh Anh", "email": "minhanh@example.com", "role": "user", "status": "active", "lock": null}, "credits": {"balance": 12, "held": 5, "bonus": 10, "purchased": 30, "adjusted": 0, "charged": 23}, "jobs": {"total": 9, "completed": 4, "failed": 1, "cancelled": 2, "in_progress": 2}, "recent_jobs": [{"id": "job_4n8w2c5r", "title": "Phim mẫu 01", "status": "completed", "runs": 3, "credits_spent": 18}, {"id": "job_5r8t2w6y", "title": "Trailer mới", "status": "failed", "credits_spent": 0, "error_code": "TTS_FAILED"}]}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED
- 403 FORBIDDEN
- 404 USER_NOT_FOUND

bonus + purchased + adjusted − charged − held = balance (10 + 30 + 0 − 23 − 5 = 12). lock khác null khi bị khoá: {locked_at, reason, locked_by}. recent_jobs 5 mục mới nhất, chỉ đọc; xem thêm bằng GET /admin/jobs?user_id=. Không có nhật ký quản trị trên trang người dùng; thao tác điều chỉnh hiện trong lịch sử credit kèm tên quản trị viên.

##### ▸ GET /api/v1/admin/users/{user_id}/ledgerLịch sử credit của một người, cùng dạng GET /credits/ledger. [Must] chỉ quản trị viên

Request

```
Query: ?category=&page=1&page_size=20
```

Response

```
Cùng dạng GET /credits/ledger, thêm actor {id, display_name} ở dòng adjust và purchase_reversal.
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR
- 401 UNAUTHORIZED
- 403 FORBIDDEN
- 404 USER_NOT_FOUND

Component bảng lịch sử của F53 dùng lại cho F61.

##### ▸ POST /api/v1/admin/users/{user_id}/creditsCộng hoặc trừ credit có lý do. [Must] chỉ quản trị viên

Request

```
Header bắt buộc: Idempotency-Key: 3b9d0c1e-7a2f-4f61-9c55-0e4a8d2b6f10
{"amount": 10, "reason": "Bù video phong_su_bien lỗi máy"}
```

Response

```
201 Created
{"entry": {"id": "led_5w7y9a2c", "type": "adjust", "amount": 10, "balance_after": 122, "reason": "Bù video phong_su_bien lỗi máy", "actor": {"id": "usr_9q2w7e4r", "display_name": "Quản trị viên"}}, "user_id": "usr_2b7q4c9k", "balance_before": 112, "balance": 122}
```

Mã trả về

- 201 Đã ghi; gửi lại cùng khoá và body nhận lại response này kèm Idempotent-Replayed: true
- 400 VALIDATION_ERROR: thiếu Idempotency-Key, amount bằng 0 hoặc trị tuyệt đối lớn hơn 500, reason ngắn hơn 10 ký tự
- 401 UNAUTHORIZED
- 403 FORBIDDEN: tài khoản đích là admin hoặc tài khoản hệ thống
- 404 USER_NOT_FOUND
- 422 ADJUSTMENT_EXCEEDS_BALANCE: trừ nhiều hơn số dư khả dụng
- 422 IDEMPOTENCY_KEY_MISMATCH

Khoá lưu ở credit_ledger.idempotency_key dạng adjust:<key>. Cùng transaction ghi admin_audit_log credit.adjust với số dư trước và sau. Tài khoản đang khoá vẫn điều chỉnh được. Mỗi lần cộng hoặc trừ tối đa 500 credit; reason bắt buộc, tối thiểu 10 ký tự, người dùng thấy lý do trong lịch sử credit. Web có bước “Xem lại trước khi lưu” rồi mới gửi request.

##### ▸ POST /api/v1/admin/users/{user_id}/lockKhoá tài khoản người dùng. [Must] chỉ quản trị viên

Request

```
{"reason": "Kiểm tra giao dịch bất thường"}
```

Response

```
{"id": "usr_8g4k2y6p", "status": "locked", "lock": {"locked_at": "2026-10-08T10:02:11Z", "reason": "Kiểm tra giao dịch bất thường", "locked_by": {"id": "usr_9q2w7e4r", "display_name": "Quản trị viên"}}, "balance": 3}
```

Mã trả về

- 200 Đã khoá; đã khoá từ trước thì trả trạng thái hiện tại
- 400 VALIDATION_ERROR: reason ngắn hơn 10 ký tự
- 401 UNAUTHORIZED
- 403 FORBIDDEN: tài khoản đích là admin (kể cả chính mình) hoặc tài khoản hệ thống
- 404 USER_NOT_FOUND

Đặt status locked, locked_by, tăng session_version nên phiên đang mở nhận 401 ở lần gọi kế tiếp. Job đang chạy vẫn chạy xong và chốt credit như thường. Ghi audit user.lock.

##### ▸ POST /api/v1/admin/users/{user_id}/unlockMở khoá tài khoản. [Must] chỉ quản trị viên

Request

```
{"reason": "Đã xác minh với người dùng"}
```

Response

```
{"id": "usr_8g4k2y6p", "status": "active", "lock": null, "balance": 3}
```

Mã trả về

- 200 Đã mở khoá; đang active thì trả trạng thái hiện tại
- 401 UNAUTHORIZED
- 403 FORBIDDEN: tài khoản hệ thống
- 404 USER_NOT_FOUND

reason tuỳ chọn. Ghi audit user.unlock.

##### ▸ GET /api/v1/admin/jobsDanh sách video của mọi người dùng, chỉ đọc. [Must] chỉ quản trị viên

Request

```
Query: ?user_id=usr_4k8m2q7x&status=failed&from=&to=&page=1&page_size=20
```

Response

```
{"items": [{"id": "job_5r8t2w6y", "title": "Trailer mới", "owner": {"id": "usr_4k8m2q7x", "display_name": "Minh Anh"}, "status": "failed", "duration": 270.0, "billing": {"kind": "dub", "status": "released", "credits": 5, "run_no": 1, "hold_id": "hld_9p3x7k2m"}, "credits_spent": 0, "error_code": "TTS_FAILED", "created_at": "2026-10-06T15:58:10Z"}], "page": 1, "page_size": 20, "total": 1}
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR: status không thuộc 7 trạng thái, from sau to
- 401 UNAUTHORIZED
- 403 FORBIDDEN

Nút 'Xem tất cả video' ở chi tiết người dùng. Không có endpoint sửa; admin_session không mở được các endpoint /jobs của người dùng.

##### ▸ GET /api/v1/admin/billing/packsMọi gói, kể cả gói ngừng bán. [Should] chỉ quản trị viên

Request

```
Không có body.
```

Response

```
{"packs": [{"id": "pack_2d4f6h8k", "name": "Gói Dùng thử", "credits": 30, "price_vnd": 99000, "badge": null, "is_active": true, "sort_order": 1, "orders_succeeded": 14}, {"id": "pack_6k8m2p4r", "name": "Gói Sinh viên", "credits": 50, "price_vnd": 129000, "badge": null, "is_active": false, "sort_order": 4, "orders_succeeded": 0}]}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED
- 403 FORBIDDEN

Ví dụ rút gọn còn 2 trong 4 gói.

##### ▸ POST /api/v1/admin/billing/packsThêm gói credit. [Should] chỉ quản trị viên

Request

```
{"name": "Gói Sinh viên", "credits": 50, "price_vnd": 129000, "badge": null, "is_active": false}
```

Response

```
201 Created, cùng dạng một gói ở GET /admin/billing/packs, id pack_6k8m2p4r
```

Mã trả về

- 201 Đã tạo
- 400 VALIDATION_ERROR: name rỗng hoặc trùng, credits ngoài 1 đến 10000, price_vnd dưới 1000
- 401 UNAUTHORIZED
- 403 FORBIDDEN

Ghi audit pack.create.

##### ▸ PATCH /api/v1/admin/billing/packs/{pack_id}Sửa gói hoặc bật tắt Đang bán. [Should] chỉ quản trị viên

Request

```
{"is_active": false}
```

Response

```
200 OK, gói sau khi sửa
```

Mã trả về

- 200 Đã lưu
- 400 VALIDATION_ERROR
- 401 UNAUTHORIZED
- 403 FORBIDDEN
- 404 PACK_NOT_FOUND

Không có DELETE: gói chỉ ngừng bán để đơn và hoá đơn cũ vẫn đúng (đơn đã chụp giá). Ghi audit pack.update với trước và sau.

##### ▸ GET /api/v1/admin/billing/settingsCài đặt giá hiện hành. [Should] chỉ quản trị viên

Request

```
Không có body.
```

Response

```
{"version": 3, "credits_per_minute": 1, "signup_bonus": 10, "extra_version": "same_as_new", "rerun_edited": "free", "credit_expiry": "none", "auto_refund_failed": true, "auto_refund_cancelled": true, "low_balance_threshold": 5, "order_expiry_minutes": 15, "updated_at": "2026-10-01T00:00:00Z"}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED
- 403 FORBIDDEN

version là id dòng pricing_settings mới nhất. credits_per_minute là số credit cho mỗi phút video. extra_version là giá khi lồng lại bằng giọng khác: same_as_new (Tính như lồng mới), half_price (Giảm một nửa) hoặc free (Miễn phí). rerun_edited là giá khi sửa phụ đề rồi tạo lại video: free (Miễn phí, khuyên dùng, chỉ câu đã sửa được đọc lại) hoặc full_price. credit_expiry là hạn dùng credit: none, 12_months hoặc 6_months, chỉ áp cho credit cộng sau khi lưu. auto_refund_failed và auto_refund_cancelled là hai công tắc tự hoàn credit khi video gặp sự cố và khi người dùng huỷ trước lúc lồng xong; tắt thì khoản giữ được chốt thay vì hoàn. Video bị xoá khi còn giữ tạm luôn được hoàn.

##### ▸ PUT /api/v1/admin/billing/settingsLưu cài đặt giá mới. [Should] chỉ quản trị viên

Request

```
{"version": 3, "credits_per_minute": 2, "signup_bonus": 10, "extra_version": "half_price", "rerun_edited": "free", "credit_expiry": "none", "auto_refund_failed": true, "auto_refund_cancelled": true, "low_balance_threshold": 5, "order_expiry_minutes": 15}
```

Response

```
200 OK, cùng dạng GET với version 4
```

Mã trả về

- 200 Đã lưu
- 400 VALIDATION_ERROR: credits_per_minute ngoài 1 đến 20, signup_bonus ngoài 0 đến 500, low_balance_threshold ngoài 0 đến 100, order_expiry_minutes ngoài 5 đến 60, extra_version, rerun_edited hoặc credit_expiry lạ
- 401 UNAUTHORIZED
- 403 FORBIDDEN
- 409 VERSION_CONFLICT: version đã cũ, details.current là cài đặt hiện tại

Thêm một dòng pricing_settings, không sửa dòng cũ; áp dụng cho video bắt đầu từ lúc lưu. Web có bước “Xem lại” (hộp “Áp dụng bảng giá mới?”) trước khi gửi. Khoản giữ đang mở và đơn đang chờ giữ giá đã chụp. Ghi audit pricing.update.

##### ▸ GET /api/v1/admin/billing/transactionsDanh sách đơn mua có lọc, tóm tắt và xuất CSV. [Should] chỉ quản trị viên

Request

```
Query: ?status=succeeded&method=bank_qr&pack_id=&from=2026-10-01&to=2026-10-31&user_id=&q=&page=1&page_size=20&format=json (format=csv xuất toàn bộ theo bộ lọc)
```

Response

```
{"summary": {"total": 66, "succeeded": 60, "pending": 1, "failed": 3, "expired": 0, "refunded": 2, "revenue_vnd": 8640000, "success_rate": 0.91}, "items": [{"id": "ord_8c4v6b2n", "code": "GD-10507", "invoice_no": "HĐ-10507", "user": {"id": "usr_4k8m2q7x", "display_name": "Minh Anh"}, "pack_name": "Gói Dùng thử", "amount_vnd": 99000, "method": "bank_qr", "status": "succeeded", "created_at": "2026-10-03T02:14:31Z"}], "page": 1, "page_size": 20, "total": 60}
format=csv: text/csv; charset=utf-8 có BOM, Content-Disposition: attachment; filename=giao-dich-2026-10.csv
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR: status, method hoặc format lạ, from sau to
- 401 UNAUTHORIZED
- 403 FORBIDDEN

summary tính trên khoảng ngày, không theo status: success_rate = succeeded / total = 60/66 ≈ 0.91. revenue chỉ tính succeeded: 45 Gói Dùng thử × 99.000đ + 15 Gói Phổ biến × 279.000đ = 8.640.000đ. Mở trang thì đơn pending quá hạn được chuyển expired trước khi đếm. CSV: số tiền là số nguyên, cột code, invoice_no, email, pack, credits, amount_vnd, method, status, created_at.

##### ▸ POST /api/v1/admin/billing/transactions/{order_id}/refundĐánh dấu hoàn tiền một đơn và thu lại credit của gói. [Should] chỉ quản trị viên

Request

```
Không có body.
```

Response

```
{"id": "ord_9b3d5f7h", "status": "refunded", "refunded_at": "2026-10-08T11:20:04Z", "reversal_entry": {"id": "led_7c9e2g4j", "type": "purchase_reversal", "amount": -300, "balance_after": 10}}
```

Mã trả về

- 200 Đã hoàn; đơn đã refunded thì trả trạng thái hiện tại
- 401 UNAUTHORIZED
- 403 FORBIDDEN
- 404 ORDER_NOT_FOUND
- 409 ORDER_NOT_REFUNDABLE: đơn không ở succeeded
- 422 ADJUSTMENT_EXCEEDS_BALANCE: số dư nhỏ hơn số credit của gói

Ghi dòng purchase_reversal với khoá reversal:ord_... nên gọi lặp không trừ hai lần, không cần Idempotency-Key. Với thanh toán thử không có tiền thật nào được chuyển. Không có ô lý do (theo prototype): web hỏi xác nhận bằng hộp “Hoàn tiền” với hai nút “Giữ nguyên” và “Hoàn tiền”. Ghi audit order.refund không kèm lý do.

### Sự kiện thời gian thực (SSE)

Trình duyệt mở `GET /api/v1/jobs/{job_id}/events`. Mỗi sự kiện có id lấy từ Redis Stream, nên khi mất kết nối trình duyệt gửi lại `Last-Event-ID` để nhận bù.

##### ▸ job.statusTrạng thái job đổi (queued, running, awaiting_speakers, awaiting_review, completed, failed, cancelled) hoặc cancel_requested bật. diarize xong thì job sang awaiting_speakers, web mở Thông tin nhân vật; translate xong thì sang awaiting_review. Mỗi lần client kết nối, server gửi trước một job.status ảnh chụp không có id, previous null. Hoàn tất job cũng báo bằng sự kiện này với status completed.

```
{
  "job_id": "job_7k2m9qxa",
  "status": "awaiting_review",
  "previous": "running",
  "progress": 0.60,
  "current_stage": null,
  "queue_position": null,
  "cancel_requested": false,
  "run_no": 1,
  "outputs_stale": false,
  "error": null,
  "at": "2026-10-07T10:49:40Z"
}
```

##### ▸ stage.startedRunner bắt đầu một khâu (khâu chuyển running). adapter là tên adapter chạy khâu, lấy từ options (tts, translate) hoặc cấu hình máy chủ (các khâu khác). Khâu GPU kèm message báo đang nạp model.

```
{
  "job_id": "job_7k2m9qxa",
  "stage": "tts",
  "run_no": 1,
  "adapter": "indextts2_vi",
  "message": "Đang nạp model, khoảng 30 giây",
  "at": "2026-10-07T10:55:12Z"
}
```

##### ▸ stage.progressTrong lúc khâu chạy. Tiến trình con gửi tiến độ dạng JSON trên một kênh riêng (fd đã dup, tách khỏi log), runner gộp lại để gửi tối đa 2 sự kiện mỗi giây.

```
{
  "job_id": "job_7k2m9qxa",
  "stage": "tts",
  "progress": 0.35,
  "job_progress": 0.71,
  "message": "Đã sinh 50/142 câu",
  "at": "2026-10-07T10:58:41Z"
}
```

##### ▸ stage.completedMột khâu kết thúc done, hoặc được đánh dấu skipped (asr, translate khi import). Khâu vừa xong là asr, diarize, translate hoặc tts thì frontend tải lại segments và speakers. Khâu translate xong thì summary có thêm address_mismatch (số câu lệch xưng hô).

```
{
  "job_id": "job_7k2m9qxa",
  "stage": "diarize",
  "status": "done",
  "elapsed_sec": 48.2,
  "job_progress": 0.45,
  "summary": {
    "speakers": 3,
    "segments": 142
  },
  "at": "2026-10-07T10:41:35Z"
}
```

##### ▸ stage.failedMột khâu vẫn lỗi sau khi runner tự hạ cấu hình 1 bậc và chạy lại một lần. Ngay sau đó có job.status failed. Huỷ job không phát sự kiện này vì khâu dở về pending. Ví dụ lấy từ một job khác. Lỗi riêng của adapter được runner ánh xạ về mã lỗi khâu, mã gốc nằm ở error.details.adapter_code, ví dụ TTS_FAILED kèm adapter_code EMPTY_AUDIO.

```
{
  "job_id": "job_8h3x6p2n",
  "stage": "translate",
  "error": {
    "code": "GPU_OUT_OF_MEMORY",
    "message": "Hết bộ nhớ GPU khi chạy Qwen2.5-7B-Instruct, kể cả sau khi hạ cấu hình",
    "details": {
      "profile": "gpu12",
      "downgraded": true,
      "vram_total_mb": 12288
    }
  },
  "at": "2026-10-06T15:22:47Z"
}
```

##### ▸ segment.updatedMột câu đổi ngoài luồng chạy hàng loạt: người dùng sửa câu (PATCH), gộp nhân vật, task lẻ ghi kết quả (retranslate, shorten, synthesize), hoặc PUT ma trận xưng hô đánh dấu câu stale (fields có "translation.stale"). segment là bản đầy đủ để áp thẳng vào cache. Khâu asr, translate, tts không phát sự kiện này cho từng câu; frontend tải lại danh sách sau stage.completed.

```
{
  "job_id": "job_7k2m9qxa",
  "segment_id": "seg_00012",
  "fields": ["tts"],
  "task_id": "task_k2p9x4mz",
  "segment": {
    "id": "seg_00012",
    "idx": 12,
    "start": 83.42,
    "end": 86.10,
    "duration": 2.68,
    "speaker": "spk_0",
    "addressee": "spk_1",
    "text": "你怎么现在才来？",
    "words": [
      {"w": "你", "start": 83.42, "end": 83.66},
      {"w": "怎么", "start": 83.66, "end": 84.18},
      {"w": "现在", "start": 84.18, "end": 84.80},
      {"w": "才", "start": 84.80, "end": 85.12},
      {"w": "来", "start": 85.12, "end": 86.10}
    ],
    "vi": "Sao giờ anh mới tới?",
    "vi_max_chars": 46,
    "asr_confidence": 0.87,
    "flags": {
      "too_long": false,
      "overlap": false,
      "low_confidence": false,
      "address_mismatch": false
    },
    "vi_edited": false,
    "timing_edited": false,
    "version": 4,
    "tts": {
      "status": "done",
      "stale": false,
      "audio_url": "/api/v1/jobs/job_7k2m9qxa/segments/seg_00012/audio?kind=tts",
      "duration": 2.66,
      "target_duration": 2.68,
      "duration_mode": 2,
      "speed": 1.0
    }
  }
}
```

##### ▸ speaker.updatedNhân vật đổi tên, giọng (voice_mode clone, clone_per_line hoặc voice), mẫu tham chiếu, quan hệ (relation do address_suggest ghi), hoặc bị gộp. Gộp nhân vật phát cho cả hai: nhân vật được giữ lại có segment_count và total_speech mới, nhân vật bị gộp có speaker null. speaker là bản đầy đủ, null khi nhân vật bị xoá do gộp.

```
{
  "job_id": "job_7k2m9qxa",
  "speaker_id": "spk_1",
  "fields": ["voice_mode", "voice_id"],
  "affected_segments": 63,
  "speaker": {
    "id": "spk_1",
    "label": "SPK_1",
    "name": "Nhân vật 2",
    "relation": {"age_group": "younger", "gender": "male", "role": null},
    "segment_count": 63,
    "total_speech": 128.7,
    "voice_mode": "voice",
    "voice_id": "voice_3h8d1x7k",
    "ref": {
      "audio_url": "/api/v1/jobs/job_7k2m9qxa/speakers/spk_1/ref-audio",
      "spans": [
        {"start": 86.40, "end": 88.95},
        {"start": 112.10, "end": 118.30}
      ],
      "duration": 8.75,
      "source": "auto"
    }
  }
}
```

##### ▸ task.updatedTask lẻ gắn với job (retranslate, shorten, synthesize, address_suggest, preview theo job_id và speaker_id) đổi trạng thái queued, running, done hoặc failed. Khi done, segment.updated được gửi trước (retranslate, shorten, synthesize). address_suggest done thì address_matrix.updated được gửi trước, result có {matrix_version, cells, speakers}; hộp "Đang chuẩn bị ma trận xưng hô" đổi % theo progress của task rồi mở trang Ma trận xưng hô. shorten done thì result có {vi, vi_max_chars}. Khi failed, error dùng mã lỗi khâu (ví dụ TTS_FAILED cho synthesize, mã gốc của adapter ở error.details.adapter_code) và trạng thái job giữ nguyên.

```
{
  "job_id": "job_7k2m9qxa",
  "task_id": "task_k2p9x4mz",
  "action": "synthesize",
  "status": "done",
  "segment_id": "seg_00012",
  "queue_position": null,
  "eta_hint": null,
  "result": {
    "audio_url": "/api/v1/jobs/job_7k2m9qxa/segments/seg_00012/audio?kind=tts",
    "duration": 2.66
  },
  "error": null,
  "at": "2026-10-07T11:31:18Z"
}
```

##### ▸ address_matrix.updatedMa trận xưng hô của job đổi: address_suggest ghi gợi ý xong (status suggesting thành ready), người dùng lưu bằng PUT, hoặc approve. matrix là bản đầy đủ như GET /address-matrix để áp thẳng vào cache. stale_segments chỉ có khi ma trận được sửa sau khi đã dịch, liệt kê câu thuộc cặp bị đổi; mỗi câu đó cũng có segment.updated riêng.

```
{
  "job_id": "job_7k2m9qxa",
  "reason": "edited",
  "version": 3,
  "status": "ready",
  "changed_cells": [
    {"from": "spk_2", "to": "spk_1", "term": "anh", "suggested_term": "cậu", "edited": true, "line_count": 5}
  ],
  "stale_segments": ["seg_00047", "seg_00052", "seg_00088", "seg_00091", "seg_00120"],
  "at": "2026-10-07T11:40:05Z"
}
```

##### ▸ credit.updatedKhoản giữ credit của job đổi trạng thái: giữ tạm khi tạo job hoặc chạy lại có tính phí, chốt khi job completed, hoàn khi failed, cancelled hoặc bị xoá. Phát sau khi transaction commit. Web cập nhật chip số dư và câu "6 credit đã được hoàn lại" mà không tải lại trang. Không lưu vào job_events. Đơn mua gói cập nhật chip bằng response, không qua sự kiện này. Ví dụ lấy từ job trailer_moi.

```
{
  "job_id": "job_5r8t2w6y",
  "run_no": 1,
  "kind": "dub",
  "status": "released",
  "credits": 6,
  "hold_id": "hld_9p3x7k2m",
  "balance": 24,
  "held": 0,
  "at": "2026-10-06T09:14:27Z"
}
```

##### ▸ pingMỗi 15 giây để giữ kết nối qua Nginx và phát hiện mất mạng. Không có id và không lưu vào Redis Stream.

```
{
  "at": "2026-10-07T10:39:28Z"
}
```

### Mã lỗi

Mọi lỗi có dạng `{"error": {"code", "message", "details"}}`. Dòng ghi "khâu" là mã lỗi của một khâu xử lý, trả trong `job.error` và sự kiện `stage.failed`. Trang người dùng không hiện mã lỗi, message hay details: web đổi mỗi mã thành một câu dễ hiểu kèm nút nên bấm. Ví dụ với video tải lên: file sai định dạng, quá 500 MB hoặc dài quá 10 phút bị chặn ngay ở trang Tải lên và xử lý (/jobs/new) trước khi tải lên ("Chưa đọc được file này"). Cũng ở trang này, INSUFFICIENT_CREDITS hiện câu báo thiếu credit kèm nút "Nạp thêm credit", QUEUE_FULL hiện "Hệ thống đang bận, chưa nhận thêm video" kèm nút "Thử lại", MEDIA_PROBE_FAILED hiện "Hệ thống không đọc được video này" kèm nút "Về Dự án của tôi", còn mất mạng giữa chừng không có mã lỗi nào, trang hiện "Mất kết nối khi đang tải lên" kèm nút "Tải lên lại".

| Mã | HTTP | Ý nghĩa |
|---|---|---|
| VALIDATION_ERROR | 400 | Body, query hoặc form sai kiểu, thiếu trường bắt buộc, giá trị enum lạ, hoặc job_json sai job.schema.json khi import. details.fields là mảng {field, issue}. Lỗi kiểm tra của Pydantic (FastAPI mặc định 422) được đổi về mã này. |
| UNAUTHORIZED | 401 | Thiếu phiên hợp lệ (cookie session cho router người dùng, admin_session hoặc X-API-Key cho router quản trị) hoặc X-API-Key sai; cũng trả khi phiên đã bị thu hồi vì đổi mật khẩu hay khoá tài khoản (session_version lệch). Sai email hoặc mật khẩu khi đăng nhập trả INVALID_CREDENTIALS. |
| JOB_NOT_FOUND | 404 | Không có job với job_id này, hoặc job thuộc tài khoản khác (không trả 403 để không lộ sự tồn tại). |
| SEGMENT_NOT_FOUND | 404 | Không có câu với seg_id này trong job. |
| SPEAKER_NOT_FOUND | 404 | Không có nhân vật với speaker_id này trong job. |
| VOICE_NOT_FOUND | 404 | Không có giọng với voice_id này, hoặc giọng tự thêm của tài khoản khác. |
| TASK_NOT_FOUND | 404 | Không có task lẻ với task_id này, hoặc task của tài khoản khác. |
| OUTPUT_NOT_FOUND | 404 | File kết quả hoặc file trung gian chưa có: khâu tương ứng chưa xong, hoặc file đã bị dọn. |
| MOS_SESSION_NOT_FOUND | 404 | Không có phiên chấm MOS với session_id này. |
| INVALID_OUTPUT_KIND | 404 | kind không thuộc video, dubbed_audio, srt, vtt, vocals, background, source, thumbnail, job_json, bundle. Chọn 404 thay cho 422. |
| JOB_NOT_REVIEWABLE | 409 | Sửa segment hoặc speaker, retranslate, shorten, synthesize, đổi mẫu tham chiếu, gộp nhân vật, lưu một nhân vật thành giọng (save-as-voice) hoặc PUT ma trận xưng hô khi job đang queued hoặc running. |
| JOB_BUSY | 409 | DELETE, rerun, approve hoặc approve ma trận xưng hô khi job đang queued hoặc running. details.status là trạng thái hiện tại. |
| JOB_NOT_CANCELLABLE | 409 | Huỷ job đã completed, failed hoặc cancelled. |
| TASK_ALREADY_PENDING | 409 | approve, rerun hoặc DELETE khi job còn task lẻ queued hoặc running; details.task_ids liệt kê các task. Cũng trả khi gọi retranslate, shorten hoặc synthesize cho câu đang có task cùng loại chưa xong, và khi gọi speakers/confirm lúc address_suggest của job còn chạy. Câu đang có retranslate thì shorten cũng bị chặn và ngược lại. |
| VERSION_CONFLICT | 409 | version gửi lên khác bản trong CSDL. details.current là segment hiện tại. Cũng trả khi PUT /admin/billing/settings gửi version đã cũ, khi đó details.current là cài đặt giá hiện tại, và khi PUT /jobs/{job_id}/address-matrix gửi version đã cũ, khi đó details.current là ma trận hiện tại. |
| JOB_NOT_AWAITING_SPEAKERS | 409 | POST /jobs/{job_id}/speakers/confirm khi job không ở awaiting_speakers. details.status là trạng thái hiện tại. Job đã qua translate thì đổi tên, giọng bằng PATCH speaker như cũ, đổi xưng hô bằng PUT ma trận. |
| ADDRESS_MATRIX_NOT_FOUND | 404 | GET, PUT hoặc approve ma trận khi chưa gọi POST /jobs/{job_id}/speakers/confirm, nên chưa có ma trận. |
| ADDRESS_MATRIX_NOT_APPROVED | 409 | Bước được gọi cần ma trận xưng hô đã duyệt mà approved_version null hoặc khác version. Trả khi: rerun với from_stage=translate; retranslate hoặc shorten khi ma trận chưa từng được duyệt. details gồm version và approved_version. Runner cũng kiểm lại trước khâu translate: thiếu ma trận đã duyệt thì job về awaiting_speakers, không chạy dịch. PUT hoặc approve lúc address_suggest chưa xong trả 409 TASK_ALREADY_PENDING. |
| VOICE_IN_USE | 409 | Xoá giọng đang được nhân vật dùng mà không có force=true. details.speakers liệt kê {job_id, speaker_id}. |
| JOB_ARCHIVED | 409 | Job đã archived=true sau khi dọn sâu (POST /system/cleanup với archive=true xoá stems/, tts/, refs/). Mọi thao tác sửa, task lẻ và rerun bị chặn. |
| SAMPLE_JOB_PROTECTED | 409 | Xoá job mẫu (is_sample=true). |
| FILE_TOO_LARGE | 413 | File vượt giới hạn: video 500 MB, audio mẫu giọng 10 MB, job_json 5 MB. details.max_bytes. |
| UNSUPPORTED_MEDIA_TYPE | 415 | Video ngoài mp4, mkv, mov, webm; audio mẫu ngoài wav, mp3, flac, m4a; hoặc Content-Type của request không được nhận. |
| INVALID_OPTIONS | 422 | options hoặc tham số chạy không hợp lệ: source_lang ngoài auto, en, zh; tts.adapter hoặc translation.adapter không có trong capabilities.adapters hoặc available=false; duration_mode không thuộc duration_modes của adapter TTS đã chọn; duration_factor gửi khi mức khác 1 hoặc ngoài duration_factor_range của adapter (mặc định 0.5 đến 2.0); only_stale khi from_stage khác tts; đổi adapter của khâu đứng trước from_stage; from_stage không chạy được ở trạng thái hiện tại; approve khi job không ở awaiting_review (details.field là "status"); voice_mode ngoài clone, clone_per_line, voice; clone hoặc clone_per_line với adapter TTS có clone=false. details.field chỉ trường lỗi, ví dụ "tts.adapter". |
| REVIEW_INCOMPLETE | 422 | Chưa đủ điều kiện sinh giọng (approve, synthesize). details gồm segments_missing_vi, segments_bad_time, speakers_without_voice. Nhân vật clone hoặc clone_per_line chưa có refs/SPK_n.wav (clone_per_line dùng file này làm mẫu dự phòng) hoặc nhân vật voice mà voice_id null tính là thiếu giọng. Adapter TTS không clone (clone=false) thì không kiểm tra giọng của nhân vật. |
| SPEAKER_VOICE_MISSING | 422 | POST /jobs/{job_id}/speakers/confirm khi còn nhân vật chưa có giọng: clone hoặc clone_per_line chưa có mẫu, voice mà voice_id null. details.speakers là mảng {speaker_id, name}. Web chặn "Tiếp tục" và hiện "… chưa có giọng nên chưa lưu được"; không giữ thêm credit, address_suggest chưa chạy. |
| MEDIA_TOO_LONG | 422 | Video dài hơn 600 giây. details.duration và details.max_duration. |
| MEDIA_PROBE_FAILED | 422 | ffprobe không đọc được file. details.reason là no_audio_stream (không có luồng audio) hoặc unreadable (file hỏng). |
| CONSENT_REQUIRED | 422 | POST /voices hoặc POST /jobs/{job_id}/speakers/{speaker_id}/save-as-voice thiếu consent_note. |
| MOS_SET_CLOSED | 409 | POST /eval/mos/sessions khi bộ khảo sát đã đóng. Phiên tạo trước lúc đóng vẫn gửi điểm được. |
| INVOICE_NOT_AVAILABLE | 409 | GET /billing/orders/{order_id}/invoice khi đơn chưa thành công. |
| VOICE_SAMPLE_INVALID | 422 | Mẫu giọng ngoài khoảng 3 đến 15 giây (trang Giọng đọc ghi 5–15 giây cho mẫu tải lên), im lặng, không đọc được, hoặc span nằm ngoài câu của nhân vật hay chồng lời người khác. details.reason. |
| QUEUE_FULL | 429 | Đã có 5 job queued cộng running toàn hệ thống, hoặc 2 job của cùng tài khoản (tài khoản hệ thống không giới hạn); awaiting_speakers và awaiting_review không tính. details.scope là system hoặc user, kèm details.limit. Trả cho POST /jobs, POST /jobs/import, rerun, approve và approve ma trận xưng hô (khi job đưa vào hàng để dịch), kiểm trước khi giữ credit. Với POST /jobs, mã này được kiểm trước khi nhận file nên video chưa được gửi lên. |
| GPU_UNAVAILABLE | 503 | Tạo task lẻ (retranslate, shorten, synthesize, tts/preview, address_suggest qua speakers/confirm) khi GPU worker offline, tức heartbeat quá 30 giây. Tạo job vẫn được, job nằm chờ trong hàng. |
| DISK_FULL | 507 | Ổ /data không đủ chỗ trống để nhận file hoặc tạo job. |
| FORBIDDEN | 403 | Có phiên nhưng không đủ quyền: phiên user gọi /admin, sửa giọng có sẵn, thao tác lên tài khoản admin hoặc hệ thống, admin đăng nhập nhầm trang. details.reason khi cần. |
| INVALID_CREDENTIALS | 401 | Sai email hoặc mật khẩu, cùng một câu cho cả hai trường hợp. |
| ACCOUNT_LOCKED | 403 | Tài khoản đang bị khoá; chỉ trả ở hai endpoint đăng nhập. |
| EMAIL_TAKEN | 409 | Email đã có tài khoản. |
| WEAK_PASSWORD | 422 | Mật khẩu dưới 8 hoặc trên 128 ký tự, hoặc trùng email. |
| TOKEN_INVALID | 410 | Token đặt lại mật khẩu (link dùng được 30 phút) hoặc xác minh email sai, đã dùng hoặc hết hạn. |
| TOTP_REQUIRED | 401 | Đăng nhập quản trị đúng mật khẩu nhưng chưa gửi mã 6 số. Mã bắt buộc với mọi tài khoản quản trị; mất mã thì nhờ trưởng nhóm đặt lại bằng script. |
| TOTP_INVALID | 401 | Mã 6 số sai hoặc hết hạn. |
| RATE_LIMITED | 429 | Vượt giới hạn tần suất; có header Retry-After và details.retry_after (giây). Sai mật khẩu 3 lần liên tiếp cho một email ở /login hoặc /admin/login thì tạm dừng 1 phút: 429 với retry_after 60, kể cả khi lần thứ tư đúng. Bộ đếm chạy cả với email chưa có tài khoản để không lộ email nào tồn tại. Trang báo tạm dừng đăng nhập 1 phút, nút Đăng nhập tự mở lại khi hết giờ chờ. Giới hạn theo IP vẫn áp thêm. |
| USER_NOT_FOUND | 404 | Không có tài khoản với user_id này trong khu quản trị. |
| INSUFFICIENT_CREDITS | 402 | Không đủ credit; details {required, balance, shortfall, suggested_pack_id}. |
| PRICE_CHANGED | 409 | Giá máy chủ tính cao hơn expected_credits; details {expected, actual}. |
| PACK_NOT_FOUND | 404 | Không có gói với pack_id này. |
| PACK_INACTIVE | 409 | Gói đã ngừng bán. |
| ORDER_NOT_FOUND | 404 | Không có đơn hoặc đơn của người khác. |
| ORDER_NOT_PENDING | 409 | Đơn đã có kết quả khác nên không áp kết quả mới. |
| ORDER_EXPIRED | 410 | Đơn quá hạn thanh toán, chọn gói lại. |
| ORDER_NOT_REFUNDABLE | 409 | Chỉ hoàn tiền được đơn succeeded. |
| RECEIPT_NOT_AVAILABLE | 409 | Đơn chưa thành công nên chưa có hoá đơn. |
| SIMULATION_DISABLED | 404 | Gọi confirm khi PAYMENT_PROVIDER không phải simulated. |
| WEBHOOK_SIGNATURE_INVALID | 401 | Webhook sai chữ ký, lệch thời gian hoặc chưa cấu hình secret. |
| ADJUSTMENT_EXCEEDS_BALANCE | 422 | Trừ credit hoặc thu lại credit của đơn hoàn tiền nhiều hơn số dư khả dụng. Điều chỉnh quá 500 credit một lần hoặc lý do dưới 10 ký tự trả VALIDATION_ERROR. |
| IDEMPOTENCY_KEY_MISMATCH | 422 | Cùng Idempotency-Key nhưng body khác. |
| INTERNAL_ERROR | 500 | Mã dự phòng cho lỗi không lường trước trong API, không có trong danh sách chốt. message chung, details.request_id để tra log. |
| GPU_OUT_OF_MEMORY | khâu | CUDA hết bộ nhớ, kể cả sau khi runner tự hạ cấu hình 1 bậc và chạy lại khâu một lần. details.profile, details.downgraded. |
| MODEL_LOAD_FAILED | khâu | Không nạp được model: thiếu checkpoint trong /data/models (tải trước bằng scripts/fetch_models.py), sha256 không khớp models.lock.yaml, file trọng số hỏng, hoặc adapter chưa có venv (details.adapter_code ADAPTER_NOT_FOUND). |
| NO_SPEECH_DETECTED | khâu | asr không ra câu nào vì video không có thoại hoặc chỉ có nhạc. Job failed ở khâu asr. |
| LANGUAGE_NOT_SUPPORTED | khâu | source_lang=auto và detected_lang khác en, zh. details {detected_lang, detected_lang_prob}; message gợi ý chọn ngôn ngữ thủ công rồi rerun. |
| WORKER_LOST | khâu | Khâu đang running mà GPU worker mất heartbeat quá 30 giây (heartbeat gửi mỗi 10 giây). Runner hoặc bước reconcile khi worker khởi động lại ghi mã này. |
| STAGE_TIMEOUT | khâu | Khâu hoặc task lẻ chạy quá thời gian tối đa trong config; tiến trình con bị kill. |
| FFMPEG_FAILED | khâu | ffmpeg trả mã lỗi ở extract, mix hoặc khi cắt audio trong khâu. details.stderr_tail là các dòng cuối của stderr. |
| TTS_FAILED | khâu | Khâu tts hoặc task synthesize lỗi khi sinh giọng mà không thuộc nhóm khác (không phải hết bộ nhớ, nạp model, quá thời gian hay ffmpeg). Ví dụ adapter trả audio rỗng (EMPTY_AUDIO), adapter cần văn bản của mẫu giọng mà không có (REF_TEXT_REQUIRED), hoặc tham số adapter sai (INVALID_ADAPTER_PARAMS). Mã gốc giữ trong details.adapter_code, details có thêm adapter và segment_id nếu xác định được. |

### Luồng credit: giữ tạm, trừ, hoàn

1. Nguyên tắc: người dùng chỉ trả cho video lồng tiếng thành công. CreditService là nơi duy nhất ghi credit_ledger, credit_holds và users.balance, luôn trong cùng transaction với thay đổi nghiệp vụ, khoá dòng users FOR UPDATE; CHECK balance ≥ 0 và balance_after ≥ 0. Mỗi dòng sổ có idempotency_key UNIQUE: signup:usr_..., order:ord_..., hold:hld_..., charge:hld_..., release:hld_..., adjust:<key>, reversal:ord_....
2. Loại dòng sổ: signup_bonus (+), purchase (+), hold (−giá), charge (0, chỉ đánh dấu đã trừ), release (+giá), adjust (±), purchase_reversal (−). Không có loại refund riêng; hoàn credit là release.
3. Đăng ký: tạo users rồi grant_signup +10 trong cùng transaction (khi bật F57 thì lúc xác minh email).
4. Mua gói: POST /billing/orders tạo đơn pending, chưa động tới sổ. confirm (thanh toán thử) hoặc webhook gọi complete_order: khoá orders FOR UPDATE, chỉ xử lý pending chưa quá hạn, ghi purchase, đặt succeeded, cấp receipt_no dạng HĐ-10507 (nút "Tải hoá đơn"; hoá đơn minh hoạ của thanh toán thử, không phải hoá đơn thuế). Minh Anh mua Gói Phổ biến: ord_3x7m2k9q, led_8r2t4v6x, 12 thành 112, HĐ-10507. Mã QR thanh toán thử hiệu lực 15 phút; đơn pending quá 15 phút chuyển expired khi được đọc, khi tạo đơn mới, khi mở trang giao dịch và lúc API khởi động; không dùng Celery beat.
5. Báo giá: quote(job, from_stage, voice_key) dùng chung cho GET /credits/estimate, POST /jobs và rerun, xét theo thứ tự: (1) job còn khoản giữ mở (awaiting_speakers hoặc awaiting_review) thì 0, dùng lại; đổi giọng ở Thông tin nhân vật trước khi lồng (ví dụ "Đổi sang Giữ giọng nhân vật") không tốn thêm credit; (2) rerun từ tts hoặc mix (kể cả from_stage null rơi vào đó) với khoá giọng <adapter>_m<mức> đã có lượt charged trên video này ("Sửa phụ đề rồi tạo lại video") thì theo cài đặt rerun_edited: free (Miễn phí, khuyên dùng) là 0, full (Tính như lồng mới) là đủ giá; kind rerender; (3) rerun từ tts với khoá giọng chưa trả trên video đã có lượt charged ("Lồng lại bằng giọng khác") thì theo cài đặt extra_version: full (Tính như lồng mới) là đủ giá, half (Giảm một nửa) là ceil(giá / 2), free (Miễn phí) là 0; kind new_version; (4) còn lại đủ giá, kind dub (video chưa từng được trừ, lượt trả tiền trước bị sự cố hoặc huỷ, chạy lại từ trước tts). Giá = ceil(phút video) × credits_per_minute, ví dụ video 5:12 với 1 credit/phút là 6 credit, 4:48 là 5 credit. Cài đặt chụp vào khoản giữ lúc tạo. Luôn miễn phí: retranslate, shorten ("Rút gọn giúp tôi"), synthesize, preview, address_suggest, và retranslate các câu stale khi approve lại ma trận xưng hô đã sửa.
6. Giữ tạm: form Tải lên và xử lý không hiện dòng chi phí, nhưng web vẫn gửi expected_credits tính từ độ dài video. POST /jobs (sau khi đã nhận đủ file và ffprobe đọc được video) hoặc rerun có giá thì tạo credit_holds (status held, purpose dub hoặc new_version, voice_key, job_title, minutes, credits_per_minute, amount) và dòng hold, giảm users.balance. UNIQUE(job_id) WHERE status = 'held' bảo đảm mỗi video một khoản mở; UNIQUE(job_id, run_no). Khoản giữ mở suốt các điểm dừng awaiting_speakers và awaiting_review, chỉ chốt khi job completed, failed hoặc cancelled. Thiếu credit thì 402 INSUFFICIENT_CREDITS, job không được tạo. Rerun có giá 0 (free) không tạo khoản giữ. Phim mẫu 01: r1 hld_6t2k9w4p 6 credit (24 thành 18), r2 new_version hld_8v3n5q2s 6 credit (18 thành 12).
7. Chốt: orchestrator gọi settle_for_job trong cùng transaction đổi trạng thái job. completed thì ghi charge (amount 0), hold thành charged, settled_reason completed; số dư không đổi. failed hoặc cancelled thì ghi release +amount, hold thành released, nếu công tắc tương ứng đang bật (auto_refund_failed, auto_refund_cancelled, cả hai mặc định bật). Công tắc tắt thì hold vẫn thành charged với settled_reason failed hoặc cancelled. Khoá charge:/release: theo hld_ nên runner gọi lại không chốt hai lần; transaction nào commit trước thắng khi huỷ và hoàn tất xảy ra cùng lúc.
8. Ví dụ hoàn: trailer_moi (312.0 giây tức 5:12, 6 credit, hld_9p3x7k2m) gặp TTS_FAILED ở khâu tts (adapter_code REF_TEXT_REQUIRED, "Chưa lồng được giọng cho Nhân vật 3"): release +6, số dư 18 thành 24, phát credit.updated, thẻ ghi '6 credit đã được hoàn lại'. Bấm "Lồng lại bằng giọng khác" sau đó là rerun từ tts kind dub (lượt trước chưa charged) nên giữ lại đủ 6 credit.
9. Xoá job awaiting_speakers hoặc awaiting_review: release trước rồi xoá. credit_holds giữ job_title và job_id không có khoá ngoại, nên lịch sử vẫn đọc được.
10. Miễn tính: job của usr_00000001 (X-API-Key, import) và job tạo trước khi bật sổ ở GĐ2 có billing_kind exempt, không ghi sổ. Job mẫu thuộc Minh Anh và có sổ seed bình thường.
11. Quản trị: điều chỉnh ghi adjust có admin_id và reason, không làm số dư âm (422 ADJUSTMENT_EXCEEDS_BALANCE), không động tới phần đang giữ. Điều chỉnh tối đa 500 credit mỗi lần, lý do tối thiểu 10 ký tự, có bước "Xem lại trước khi lưu". Hoàn tiền đơn không có ô lý do, ghi purchase_reversal −credits với khoá reversal:ord_.... Nguyễn Hoàng Nam hoàn Gói Lớn: 310 thành 10. Khoá tài khoản không huỷ job; khoản đang giữ vẫn chốt như thường.
12. Đổi giá chỉ áp cho khoản giữ và đơn tạo sau đó; khoản đang giữ chốt đúng số đã giữ. Hạn dùng credit (credit_expiry: null, 12 hoặc 6) chỉ áp cho credit cộng sau khi lưu cài đặt.
13. Đối soát: python -m app.billing.reconcile --check|--fix chạy lúc worker khởi động, trong CI và sau seed; kiểm users.balance bằng tổng amount trong sổ, không có job ở trạng thái kết thúc còn hold held, và mỗi hold held ứng với job queued, running, awaiting_speakers hoặc awaiting_review. Đây là công cụ dòng lệnh cho nhóm, khu quản trị không có màn đối soát. Số mẫu Minh Anh: tặng 10 + mua 30 − trừ 28 = 12.

### Giao diện nội bộ giữa các module

Mỗi khâu chạy trong một tiến trình con bằng python của venv thuộc adapter. Ba người chỉ cần giữ đúng các hàm và lệnh dưới đây là ghép được với nhau.

##### ▸ <venv>/bin/python -m dubcore.run <stage> --job-dir /data/jobs/{job_id} --profile gpu12 [--preset <tên>] [--degrade 1]

Đầu vào

```
<stage> là extract, separate, asr, diarize, translate, tts hoặc mix. Runner chọn adapter cho khâu theo thứ tự sau. Khâu tts lấy options.tts.adapter, khâu translate lấy options.translation.adapter của job. Không có thì lấy stages.<stage>.adapter trong configs/pipeline.yaml sau khi áp profile. diarize.enabled=false thì dùng adapter single_speaker. Adapter khác mặc định được truyền bằng --preset <tên adapter> (khối presets.<stage>.<tên> trong configs/pipeline.yaml). Runner gọi dubcore.core.registry.get_spec(stage, name) để biết venv của adapter, rồi chạy lệnh bằng python của venv đó (venv dựng bằng uv, khai báo ở mục envs của cấu hình). Ví dụ:
envs/speech/bin/python -m dubcore.run asr --job-dir /data/jobs/job_7k2m9qxa --profile gpu12
envs/f5tts/bin/python -m dubcore.run tts --job-dir /data/jobs/job_7k2m9qxa --profile gpu12 --preset f5tts_vi
envs/gguf/bin/python -m dubcore.run translate --job-dir /data/jobs/job_7k2m9qxa --profile gpu12 --preset qwen25_gguf
Worker gpu (-Q gpu_interactive,gpu) chạy separate, asr, diarize, translate, tts. Worker cpu chạy extract và mix bằng python của venv core, cùng một lệnh để huỷ bằng kill như nhau. Trước khi gọi, runner xuất CSDL ra job.json (áp các sửa đổi của người dùng) và ghi khối run:
{
  "run": {
    "run_no": 2,
    "from_stage": "tts",
    "only_stale": true,
    "keep_manual_edits": true
  }
}
Profile: gpu12 (mặc định), gpu24, dev (adapter mock chạy CPU). --degrade 1 do runner thêm khi chạy lại sau OOM, áp khối oom_fallback của adapter.
```

Đầu ra

```
Tiến trình con nạp model của adapter, gọi run() của khâu, ghi file và job.json rồi thoát, nên VRAM được giải phóng chắc chắn. Kênh tiến độ: lúc khởi động, run.py giữ pipe stdout bằng os.dup(1) làm kênh tiến độ, rồi gọi os.dup2(2, 1) để mọi print của thư viện (kể cả ở mức C) sang stderr. stderr ghi vào logs/{stage}.log. Kênh tiến độ chỉ chứa JSON lines, mỗi sự kiện một dòng, ví dụ:
{"event": "progress", "stage": "asr", "progress": 0.42, "message": "Đã nhận dạng 131/312 giây âm thanh"}
Dòng cuối là done hoặc error, ví dụ:
{"event": "done", "adapter": "faster_whisper", "elapsed_sec": 149.0, "torch_reserved_peak_mb": 5120}
{"event": "error", "code": "TTS_FAILED", "message": "Nhân vật SPK_2 không có văn bản mẫu", "details": {"adapter": "f5tts_vi", "adapter_code": "REF_TEXT_REQUIRED", "segment_id": "seg_00040"}}
Đo VRAM: runner lấy mẫu pynvml mỗi 0,5 giây, ghi job_stages.gpu_peak_mb = mức dùng toàn GPU lớn nhất trừ mức nền đo ngay trước khi khởi tiến trình con (mỗi lúc chỉ một khâu GPU chạy). torch_reserved_peak_mb (torch.cuda.max_memory_reserved()) do tiến trình con báo là số dự phòng.
Ánh xạ lỗi: adapter ném AdapterError với mã riêng; run.py đổi về mã lỗi khâu canon và giữ mã gốc ở error.details.adapter_code. ADAPTER_NOT_FOUND, INVALID_ADAPTER_PARAMS và lỗi trong load() thành MODEL_LOAD_FAILED. REF_TEXT_REQUIRED, EMPTY_AUDIO và lỗi sinh giọng khác ở khâu tts, synthesize, preview thành TTS_FAILED. Mã trùng tên canon (FFMPEG_FAILED, NO_SPEECH_DETECTED, LANGUAGE_NOT_SUPPORTED) giữ nguyên.
Mã thoát: 0 xong; 1 lỗi khâu (code lấy từ dòng error); 75 hết VRAM, runner chạy lại một lần với --degrade 1, vẫn 75 thì khâu failed với GPU_OUT_OF_MEMORY. Huỷ: runner kiểm cờ cancel:{job_id} mỗi giây, gửi SIGTERM cho nhóm tiến trình, sau 3 giây gửi SIGKILL, khâu về pending; tổng thời gian dừng không quá 5 giây. Runner báo STAGE_TIMEOUT khi quá thời gian của khâu. WORKER_LOST được gán khi reconcile lúc worker khởi động thấy khâu running mà heartbeat đã quá 30 giây.
```

##### ▸ run(job_dir: Path, cfg: dict, progress: ProgressFn) -> None, với ProgressFn = Callable[[float, str | None], None]

Đầu vào

```
Giao diện chung trong dubcore.core.stage_api mà mọi khâu tuân theo. job_dir = Path("/data/jobs/job_7k2m9qxa"). run.py dựng cfg theo thứ tự: configs/pipeline.yaml, rồi profile, rồi preset (--preset), rồi oom_fallback khi --degrade 1, cộng khối run của job.json. cfg["stages"] chỉ chứa khối của khâu đang chạy. Ví dụ cfg của khâu tts khi job chạy lại từ tts với options.tts.adapter = "f5tts_vi":
{
  "profile": "gpu12",
  "device": "cuda",
  "degrade": 0,
  "run": {
    "run_no": 3,
    "from_stage": "tts",
    "only_stale": true,
    "keep_manual_edits": true
  },
  "stages": {
    "tts": {
      "adapter": "f5tts_vi",
      "params": {
        "ckpt_file": "/data/models/F5-TTS-Vietnamese-ViVoice/model_last.pt",
        "vocab_file": "/data/models/F5-TTS-Vietnamese-ViVoice/config.json",
        "nfe_step": 32,
        "cfg_strength": 2.0
      },
      "seed": 1234,
      "duration": {
        "tolerance": 0.05,
        "max_attempts": 2,
        "max_total_speedup": 1.3,
        "speech_top_db": 40,
        "stretch_engine": "atempo"
      }
    }
  },
  "paths": {
    "voices_dir": "/data/voices",
    "models_dir": "/data/models"
  }
}
Cộng thêm cfg["options"] là nguyên khối tuỳ chọn job (source_lang, diarize, translation, tts, mix). Không có review_before_tts: mọi job dừng ở awaiting_speakers và awaiting_review. Khâu translate đọc thêm khối address_matrix của job.json. Khâu lấy st = cfg["stages"][stage] rồi tạo adapter bằng dubcore.core.registry.create(stage, st["adapter"], st["params"]). Code khâu không viết if theo tên model, chỉ đọc adapter.capabilities. progress(0.42, "Đã sinh 50/142 câu") nhận tiến độ 0 đến 1 của riêng khâu; run.py ghi ra kênh tiến độ, runner gộp còn tối đa 2 lần mỗi giây.
```

Đầu ra

```
Không trả giá trị. Hàm gọi adapter.load() một lần và adapter.unload() khi xong. Hàm đọc job.json bằng dubcore.core.jobfile.load(job_dir), chỉ sửa phần của khâu mình, ghi lại bằng dubcore.core.jobfile.save(job_dir, job) (file tạm rồi os.replace), giữ nguyên trường lạ. Đường dẫn trong job.json luôn tương đối so với job_dir. Lỗi có phân loại ném StageError(code, message, details) với code là MODEL_LOAD_FAILED, NO_SPEECH_DETECTED, LANGUAGE_NOT_SUPPORTED, FFMPEG_FAILED hoặc TTS_FAILED. Adapter ném AdapterError với mã riêng, run.py ánh xạ như mô tả ở lệnh dubcore.run. Hàm không tự bắt OOM; run.py nhận lỗi OOM theo tên lớp (torch.cuda.OutOfMemoryError, lỗi CUDA out of memory của CTranslate2) rồi thoát mã 75. Hàm không dùng PostgreSQL, Redis hay mạng. Adapter chỉ nhận đường dẫn cục bộ dưới /data/models; model tải trước bằng scripts/fetch_models.py, sha256 ghi ở models.lock.yaml. Nhờ vậy khâu chạy được trong notebook Colab và trong test với fixture.
```

##### ▸ dubcore.core.registry.create(stage: str, name: str, params: dict | None = None) -> Adapter

Đầu vào

```
Adapter tự đăng ký bằng decorator @register(stage, name, venv=..., owner=...). Bảng MANIFEST ánh xạ "khâu.tên" sang module để import lười, ví dụ "tts.f5tts_vi" sang dubcore.adapters.tts.f5tts_vi. Ví dụ gọi: create("tts", "f5tts_vi", {"nfe_step": 32}). Hàm phụ: get_spec(stage, name) trả venv và owner của adapter (runner dùng để chọn python); list_specs(stage) trả mọi adapter kèm capabilities cho GET /system/capabilities và dubcore.bench. Module adapter không import torch ở mức module, nên API ở venv core vẫn liệt kê được adapter.
```

Đầu ra

```
Đối tượng adapter chưa nạp model; load() được gọi trong tiến trình con của đúng venv. Lỗi: ADAPTER_NOT_FOUND khi tên không có trong registry, INVALID_ADAPTER_PARAMS khi params sai tên tham số. run.py ánh xạ cả hai sang MODEL_LOAD_FAILED và giữ mã gốc ở error.details.adapter_code. Đổi model chỉ cần đổi adapter và params trong configs/pipeline.yaml hoặc thêm preset, không sửa code khâu. Mỗi checkpoint indextts25_vi được đăng ký thành một preset và chạy benchmark tự động.
```

##### ▸ dubcore.audio.extract.run(job_dir, cfg, progress) -> None

Đầu vào

```
job.json có "video": "input/source.mp4" (API ghi khi tạo job). Khâu không có model nên không qua registry. Chạy trên worker cpu bằng python của venv core, chỉ dùng ffmpeg và ffprobe.
```

Đầu ra

```
Ghi audio/source_16k.wav (16 kHz mono), audio/source_44k.wav (44.1 kHz stereo) và audio/thumbnail.jpg (khung hình ở giây 5, video ngắn hơn thì giây 0). job.json thêm:
{
  "duration": 312.48,
  "has_video": true,
  "audio": {
    "source_16k": "audio/source_16k.wav",
    "source_44k": "audio/source_44k.wav",
    "thumbnail": "audio/thumbnail.jpg"
  }
}
ffmpeg lỗi thì StageError FFMPEG_FAILED.
```

##### ▸ dubcore.audio.separate.run(job_dir, cfg, progress) -> None

Đầu vào

```
audio/source_44k.wav và cfg["stages"]["separate"]. Adapter mặc định demucs (venv demucs), params model htdemucs, two_stems vocals. --degrade 1 áp oom_fallback: giảm độ dài đoạn xử lý (segment) và đặt shifts=0.
```

Đầu ra

```
Ghi stems/vocals.wav và stems/bgm.wav (44.1 kHz stereo). job.json thêm:
{
  "vocals": "stems/vocals.wav",
  "background": "stems/bgm.wav"
}
Khâu luôn chạy vì mix luôn cần stem bgm.
```

##### ▸ dubcore.audio.asr.run(job_dir, cfg, progress) -> None

Đầu vào

```
stems/vocals.wav, cfg["options"]["source_lang"] (auto, en, zh) và cfg["stages"]["asr"]: adapter faster_whisper (venv speech) cùng bước con align dùng adapter whisperx_align trong cùng venv để chạy chung một tiến trình. Gọi run_asr.
```

Đầu ra

```
job.json thêm:
{
  "source_lang": "zh",
  "detected_lang": "zh",
  "detected_lang_prob": 0.97
}
cùng segments (id từ 1 theo start, có start, end, text, words, asr_confidence, chưa có speaker và vi); chạy lại asr thì thay toàn bộ segments. Không ra câu nào thì StageError NO_SPEECH_DETECTED. source_lang=auto mà detected_lang không phải en hoặc zh thì StageError LANGUAGE_NOT_SUPPORTED, details:
{
  "detected_lang": "ja",
  "detected_lang_prob": 0.91
}
Giao diện gợi ý chọn ngôn ngữ thủ công rồi chạy lại.
```

##### ▸ dubcore.audio.diarize.run(job_dir, cfg, progress) -> None

Đầu vào

```
stems/vocals.wav, segments từ asr, cfg["options"]["diarize"] = {"enabled": true, "min_speakers": null, "max_speakers": null}, cfg["options"]["tts"]["default_voice"] và cfg["stages"]["diarize"]. enabled=true: adapter pyannote (venv speech, mặc định pyannote/speaker-diarization-3.1), gọi run_diarization rồi extract_ref_samples. enabled=false: runner chọn adapter single_speaker (venv core, không cần GPU), gán SPK_0 cho mọi câu rồi vẫn gọi extract_ref_samples, khâu vẫn done.
```

Đầu ra

```
job.json thêm segments[].speaker và speakers, kèm file refs/SPK_n.wav. Ví dụ:
{
  "speakers": {
    "SPK_0": {
      "name": "SPK_0",
      "gender": "male",
      "voice_mode": "clone",
      "voice_id": null,
      "ref_audio": "refs/SPK_0.wav",
      "ref_spans": [
        {
          "start": 83.42,
          "end": 86.10
        },
        {
          "start": 95.20,
          "end": 100.90
        }
      ],
      "ref_duration": 8.38,
      "ref_text": "你怎么现在才来？我在这儿等了你一个多小时。",
      "ref_lang": "zh",
      "ref_source": "auto"
    }
  }
}
name ban đầu bằng label. voice_mode là clone khi options.tts.default_voice là "clone"; ngược lại voice_mode là voice và voice_id = default_voice. ref_text ghép từ words của ASR nằm trong các span, ref_lang là ngôn ngữ nguồn. Hai trường này dùng cho adapter TTS có needs_ref_text=true (f5tts_vi). gender là đoán theo cao độ, chỉ làm gợi ý cho address_suggest (trang Thông tin nhân vật không có ô giới tính). Khâu xong thì orchestrator đặt job awaiting_speakers và dừng; translate chỉ chạy sau khi ma trận xưng hô được duyệt.
```

##### ▸ dubcore.translate.run(job_dir, cfg, progress) -> None

Đầu vào

```
segments (id, start, end, text, speaker, addressee, vi_edited), address_matrix (phải có approved_version bằng version, nếu không khâu ném StageError ADDRESS_MATRIX_NOT_APPROVED và runner trả job về awaiting_speakers), source_lang, cfg["run"]["keep_manual_edits"], cfg["stages"]["translate"] và cfg["options"]["translation"], ví dụ:
{
  "adapter": "qwen25_hf",
  "max_chars_per_second": 17,
  "glossary": [
    {
      "src": "老张",
      "vi": "Lão Trương"
    }
  ]
}
Tạo adapter bằng dubcore.core.registry.create("translate", st["adapter"], st["params"]). Mặc định qwen25_hf (Qwen2.5-7B-Instruct bitsandbytes NF4, venv llm); dự phòng qwen25_gguf (llama.cpp GGUF Q4_K_M, venv gguf); nllb200 làm mốc so sánh. Gọi translate_segments với keep_ids là các câu vi_edited=true khi keep_manual_edits=true và address = build_address_ctx(job) để mỗi câu có ngữ cảnh xưng hô.
```

Đầu ra

```
job.json: segments[].vi và segments[].vi_max_chars, ví dụ câu id 12 có vi "Sao giờ anh mới tới?" và vi_max_chars 46. vi_edited và vi_max_chars là trường của job.json (có trong job.schema.json), không chỉ có ở API. Ghi job.json sau mỗi lô (8 câu với gpu12, 4 câu khi --degrade 1), nên khi chạy lại sau OOM hay WORKER_LOST thì bỏ qua câu đã có vi. Rerun từ translate thì runner đã xoá vi cũ trước, trừ câu được giữ. Mỗi câu còn được ghi flags.address_mismatch (kết quả check_address) và translation = {"stale": false, "matrix_version": 3}. Câu giữ nguyên (keep_ids) vẫn được hậu kiểm, lệch thì chỉ gắn cờ, không dịch lại. Tiến độ có ba chặng theo hộp "Đang dịch phụ đề": dịch (0 đến 0,8), áp xưng hô (0,8 đến 0,9), kiểm độ dài (0,9 đến 1). Xong thì job sang awaiting_review.
```

##### ▸ dubcore.tts.run(job_dir, cfg, progress) -> None

Đầu vào

```
segments (id, vi, start, end, speaker, tts_stale, tts), speakers (ref_audio, ref_text, ref_lang, voice_mode, voice_id), cfg["stages"]["tts"] (adapter, params, seed, duration), cfg["options"]["tts"]["duration_mode"] (1, 2, 3), cfg["options"]["mix"]["max_atempo"], cfg["run"]["only_stale"]. Adapter là options.tts.adapter của job, mặc định indextts2_vi (configs/pipeline.yaml); runner đã chạy lệnh bằng python của venv adapter đó. Nguồn giọng: voice_mode clone dùng refs/SPK_0.wav kèm ref_text của nhân vật; clone_per_line dùng chính đoạn gốc của câu (line_ref ở dưới), lùi về refs/SPK_n.wav khi đoạn quá ngắn hoặc ồn; voice dùng {voices_dir}/{voice_id}.wav, ví dụ /data/voices/voice_3h8d1x7k.wav, đọc thẳng qua cfg["paths"]["voices_dir"], không chép sang refs/.
```

Đầu ra

```
Tạo adapter bằng dubcore.core.registry.create("tts", st["adapter"], st["params"]), gọi load() một lần, rồi tạo DurationController(adapter, policy) dùng chung cho mọi adapter. Gom câu theo giọng, chuẩn hoá văn bản tiếng Việt (số, ngày, ký hiệu thành chữ) rồi gọi DurationController.synthesize với target = end - start. Câu được sinh khi chưa có tts, có tts_stale=true hoặc tts.hash khác hash mới. Hash = hash(vi, voice_mode, đường dẫn và mtime của file giọng tham chiếu (với clone_per_line là file của từng câu), target_duration, duration_mode, adapter, checkpoint, seed). Đổi options.tts.adapter thì hash của mọi câu đổi, nên mọi câu được sinh lại kể cả khi only_stale=true. only_stale=false thì sinh lại mọi câu.
Ghi tts/{idx}.wav (WAV mono 24 kHz, đã cắt lặng đầu cuối; adapter ra tần số khác như mms_tts_vie 16 kHz thì chuyển mẫu) và segments[].tts, ví dụ:
{
  "audio": "tts/12.wav",
  "adapter": "indextts2_vi",
  "duration": 2.61,
  "target_duration": 2.68,
  "duration_mode": 2,
  "strategy": "native",
  "pre_speed": 1.0,
  "speed": 1.0,
  "overflow_sec": 0.0,
  "attempts": 1,
  "seed": 1234,
  "hash": "9f2c41ab"
}
Với clone_per_line, segments[].tts có thêm "ref": {"source": "line", "audio": "refs/lines/12.wav"} hoặc {"source": "speaker", "fallback": "too_short"} để benchmark so độ giống giọng. Đặt tts_stale=false, ghi job.json sau mỗi 10 câu. tts_stale, tts.target_duration, tts.duration_mode và tts.hash là trường của job.json (có trong job.schema.json). duration đo bằng speech_span. pre_speed là hệ số đã tăng tốc ở khâu tts (speed đưa vào adapter nhân hệ số post_stretch). speed là atempo dự kiến cho mix: speed = min(max_atempo, max_total_speedup / pre_speed, max(1.0, duration / target_duration)), với max_total_speedup = 1.3. Câu vẫn dài hơn khe khi đã dùng hết ngân sách thì overflow_sec > 0, API gắn flags.too_long để khâu dịch rút gọn. Không xoá tts/*.wav cũ; file tạm của mức 1 nằm trong tts/tmp/. Một câu lỗi thì khâu failed TTS_FAILED, details gồm adapter_code và segment_id; câu đã sinh xong được giữ nên lần chạy lại bỏ qua chúng.
```

##### ▸ dubcore.mix.run(job_dir, cfg, progress) -> None

Đầu vào

```
job.json: video, background (stems/bgm.wav), segments[].tts (audio, adapter, duration, target_duration, pre_speed), speakers; cfg["options"]["mix"]:
{
  "ducking_db": -12,
  "max_atempo": 1.3,
  "burn_subtitles": false
}
cfg["stages"]["mix"] dùng adapter ffmpeg_mix (venv core) với params loudnorm_i = -16; cfg["run"]["run_no"] = 2. Chạy trên worker cpu, tạo adapter bằng dubcore.core.registry.create("mix", "ffmpeg_mix", params) rồi gọi mix_and_render.
```

Đầu ra

```
Ghi output/r2/dubbed.mp4 và output/r2/vi_audio.wav (kind dubbed_audio: giọng Việt đã trộn nhạc nền, chuẩn hoá -16 LUFS); file tạm nằm trong mix/. job.json thêm:
{
  "outputs": {
    "run_no": 2,
    "tts_adapter": "indextts2_vi",
    "video": "output/r2/dubbed.mp4",
    "dubbed_audio": "output/r2/vi_audio.wav",
    "loudness_lufs": -16.0
  }
}
và cập nhật segments[].tts.speed theo atempo thực dùng. tts_adapter lấy từ segments[].tts.adapter; adapter nằm trong tts_hash nên mọi câu của một lần mix cùng một adapter. Runner ghi dòng outputs kèm tts_adapter, đặt outputs_stale=false, rồi orchestrator chuyển job sang completed.
```

##### ▸ run_asr(asr: ASR, aligner: Aligner | None, audio_path: str, lang: str = "auto", progress: ProgressFn | None = None) -> dict

Đầu vào

```
asr = dubcore.core.registry.create("asr", "faster_whisper", {"model": "large-v3", "batch_size": 8, "compute_type": "int8_float16"}); aligner = dubcore.core.registry.create("align", "whisperx_align", {}). audio_path = /data/jobs/job_7k2m9qxa/stems/vocals.wav, hàm tự đổi về 16 kHz mono trong bộ nhớ; lang là auto, en hoặc zh. Adapter faster_whisper dùng BatchedInferencePipeline. Profile gpu12 gọi asr.unload() rồi mới aligner.load() (model căn mốc của WhisperX); gpu24 dùng batch 16 float16.
```

Đầu ra

```
Ví dụ chỉ trích câu id 12:
{
  "language": "zh",
  "language_prob": 0.97,
  "segments": [
    {
      "id": 12,
      "start": 83.42,
      "end": 86.10,
      "text": "你怎么现在才来？",
      "words": [
        {
          "w": "你",
          "start": 83.42,
          "end": 83.66
        },
        {
          "w": "怎么",
          "start": 83.66,
          "end": 84.18
        },
        {
          "w": "现在",
          "start": 84.18,
          "end": 84.80
        },
        {
          "w": "才",
          "start": 84.80,
          "end": 85.12
        },
        {
          "w": "来",
          "start": 85.12,
          "end": 86.10
        }
      ],
      "asr_confidence": 0.87
    }
  ]
}
id đánh từ 1 theo start. Tiếng Trung tách theo từ, không tách được thì theo ký tự. Mảng words trùng với GET segments.
```

##### ▸ run_diarization(diarizer: Diarizer, audio_path: str, segments: list[dict], min_speakers: int | None = None, max_speakers: int | None = None, progress: ProgressFn | None = None) -> list[dict]

Đầu vào

```
diarizer = dubcore.core.registry.create("diarize", "pyannote", {"model": "pyannote/speaker-diarization-3.1"}), chạy trên GPU; audio_path = stems/vocals.wav; segments là kết quả run_asr; min_speakers, max_speakers lấy từ options.diarize.
```

Đầu ra

```
Danh sách segments như đầu vào, thêm trường speaker. Ví dụ (rút gọn trường):
[
  {
    "id": 12,
    "start": 83.42,
    "end": 86.10,
    "speaker": "SPK_0"
  },
  {
    "id": 13,
    "start": 86.40,
    "end": 88.95,
    "speaker": "SPK_1"
  }
]
Gán theo độ chồng thời gian lớn nhất. Câu chứa lời hai người được tách theo words, câu mới nhận id lớn nhất cộng 1. Nhãn SPK_0, SPK_1 đánh theo tổng thời lượng nói giảm dần.
```

##### ▸ extract_ref_samples(vocals_path: str, segments: list[dict], out_dir: str, min_len: float = 5.0, max_len: float = 10.0, spans: dict[str, list[dict]] | None = None) -> dict[str, dict]

Đầu vào

```
vocals_path = stems/vocals.wav; segments đã có speaker và words; out_dir = refs/. spans=None thì tự chọn đoạn. Truyền spans, ví dụ {"SPK_0": [{"start": 120.50, "end": 128.10}]}, thì chỉ cắt và ghép đúng các đoạn đó bằng ffmpeg. Hàm không cần GPU và không qua adapter, nên API gọi được cho PUT ref-audio (timeout 15 giây; segment_ids được API đổi thành spans trước).
```

Đầu ra

```
Ví dụ:
{
  "SPK_0": {
    "ref_audio": "refs/SPK_0.wav",
    "spans": [
      {
        "start": 83.42,
        "end": 86.10
      },
      {
        "start": 95.20,
        "end": 100.90
      }
    ],
    "duration": 8.38,
    "ref_text": "你怎么现在才来？我在这儿等了你一个多小时。",
    "gender": "male"
  },
  "SPK_1": {
    "ref_audio": "refs/SPK_1.wav",
    "spans": [
      {
        "start": 86.40,
        "end": 88.95
      },
      {
        "start": 112.10,
        "end": 118.30
      }
    ],
    "duration": 8.75,
    "ref_text": "路上堵车了，对不起。下次我一定早点出门，你别生气了好不好？",
    "gender": "male"
  }
}
Spans chỉ nằm trong câu của chính nhân vật và bỏ phần chồng với câu người khác; ưu tiên câu dài, năng lượng ổn định, ghép nhiều câu khi một câu chưa đủ 5 giây. ref_text ghép từ words nằm trong spans, dùng cho adapter TTS cần văn bản mẫu. File WAV mono 24 kHz; gender đoán theo cao độ trung bình, có thể null.
```

##### ▸ class Translator(Protocol) và AddressCtx (dubcore.translate.api)

Đầu vào

```
Hợp đồng chung cho adapter dịch (qwen25_hf, qwen25_gguf, nllb200), đăng ký bằng @register("translate", tên, venv=...). Mỗi câu gửi vào kèm ngữ cảnh xưng hô lấy từ ma trận đã duyệt:

class AddressCtx(TypedDict):
    speaker: str            # "spk_0"
    addressee: str          # "spk_1" hoặc "all" (Cả nhóm)
    term: str | None        # từ người nói gọi người nghe, ví dụ "anh"; None khi ô "—"
    self_term: str          # từ tự xưng của người nói, mặc định "tôi"

class TranslateItem(TypedDict):
    id: str
    text: str
    max_chars: int | None
    address: AddressCtx | None

class Translator(Protocol):
    capabilities: dict      # respects_max_chars, uses_address, languages
    def load(self) -> None: ...
    def unload(self) -> None: ...
    def translate(self, items: list[TranslateItem], context: list[dict], source_lang: str,
                  glossary: list[dict], names: dict[str, str]) -> list[str]: ...
    def generate(self, prompt: str, max_new_tokens: int = 512) -> str: ...

def build_address_ctx(job: dict) -> dict[str, AddressCtx]:
    m = job["address_matrix"]
    cell = {(c["from"], c["to"]): c["term"] for c in m["cells"]}
    return {
        seg["id"]: AddressCtx(
            speaker=seg["speaker"],
            addressee=seg["addressee"],
            term=cell.get((seg["speaker"], seg["addressee"])),
            self_term=m["self_terms"].get(seg["speaker"], "tôi"),
        )
        for seg in job["segments"] if seg.get("addressee")
    }

Ví dụ câu id seg_00012 gửi cho qwen25_hf:
{"id": "seg_00012", "text": "你怎么现在才来？", "max_chars": 46,
 "address": {"speaker": "spk_0", "addressee": "spk_1", "term": "anh", "self_term": "tôi"}}
names là tên nhân vật đã đặt, ví dụ {"spk_0": "Lão Trương", "spk_1": "Nhân vật 2"}.
```

Đầu ra

```
translate trả list[str] cùng thứ tự items. Prompt của qwen25_hf và qwen25_gguf ghi cho từng câu: "Người nói: Lão Trương (tự xưng: tôi). Người nghe: Nhân vật 2 (gọi là: anh)", bên cạnh glossary, tên nhân vật và vi_max_chars. addressee "all" thì ghi "Người nghe: cả nhóm (gọi là: mọi người)". Adapter có capabilities.uses_address=false (nllb200) bỏ qua address; hậu kiểm vẫn chạy nên câu lệch vẫn được gắn cờ. generate là lời gọi tự do cho address_suggest và shorten, chỉ có ở adapter LLM; adapter không có generate thì address_suggest dùng adapter qwen25_hf mặc định. Tự xưng chỉ một giá trị mỗi nhân vật, chưa đổi theo người nghe.
```

##### ▸ suggest_address(llm: Translator, segments: list[dict], speakers: dict[str, dict], source_lang: str, window: int = 8, progress: ProgressFn | None = None) -> AddressSuggestion

Đầu vào

```
Chạy trong lệnh dubcore.run address_suggest (task lẻ, hàng đợi gpu_interactive) khi POST /jobs/{job_id}/speakers/confirm. llm là adapter dịch hiện hành của job (Qwen2.5-7B, qwen25_hf). segments là lời gốc đã có speaker; speakers có name, gender đoán theo cao độ. Ba bước ứng với hộp "Đang chuẩn bị ma trận xưng hô": lưu tên và giọng (runner làm trước), phân tích quan hệ, gợi ý cách xưng hô.

class AddressSuggestion(TypedDict):
    addressee: dict[str, str]          # seg_id -> speaker_id hoặc "all"
    relation: dict[str, dict]          # speaker_id -> {age_group, gender, role}
    cells: list[dict]                  # {from, to, term, line_count}
    self_terms: dict[str, str]         # speaker_id -> "tôi"

def suggest_address(llm, segments, speakers, source_lang, window=8, progress=None):
    addressee = {}
    for chunk in sliding(segments, window, overlap=2):       # cửa sổ 8 câu
        addressee |= ask_addressee(llm, chunk, speakers)      # JSON {seg_id: spk|"all"}
    relation = ask_relation(llm, segments, speakers)         # một lượt cho cả phim
    pairs = Counter((s["speaker"], addressee[s["id"]]) for s in segments)
    cells = [{"from": a, "to": b, "line_count": n,
              "term": ask_term(llm, a, b, relation, sample_lines(segments, a, b))
                      or default_term(relation[a], relation.get(b))}
             for (a, b), n in pairs.items()]
    self_terms = {spk: "tôi" for spk in speakers}
    return AddressSuggestion(addressee=addressee, relation=relation,
                             cells=cells, self_terms=self_terms)
```

Đầu ra

```
age_group là older, younger, peer hoặc null; gender là male, female hoặc null; role là superior, subordinate, peer hoặc null. Web hiện thành meta như "Nam · lớn tuổi", "Nam · trẻ hơn", "Chưa rõ · cấp trên". LLM trả JSON sai dạng thì hỏi lại một lần rồi lùi về luật: addressee là người nói câu ngay trước hoặc ngay sau (khác người nói hiện tại), không xác định thì "all"; term lấy từ bảng default_term theo relation (ví dụ người nghe older và male thì "ông"). Lệnh ghi vào job.json:
segments[].addressee, speakers[].relation, address_matrix = {"version": 1, "status": "ready", "self_terms": {...}, "cells": [mỗi ô có suggested_term = term, edited = false], "approved_version": null, "approved_at": null}. Cặp có 0 câu vẫn có ô với line_count 0, term null (web hiện "—"). Runner nhập vào CSDL rồi phát address_matrix.updated và task.updated. Ví dụ ô: {"from": "spk_0", "to": "spk_1", "term": "anh", "suggested_term": "anh", "edited": false, "line_count": 31}. Gọi lại address_suggest (speakers/confirm lần nữa ở awaiting_speakers) giữ các ô edited=true.
```

##### ▸ check_address(src: str, vi: str, ctx: AddressCtx, other_terms: set[str], source_lang: str) -> bool

Đầu vào

```
Bước "áp xưng hô" sau dịch (dubcore.translate.address), thuần Python, không cần GPU. other_terms là mọi từ gọi và từ tự xưng khác trong ma trận cộng bảng từ xưng hô thông dụng (anh, em, chị, ông, bà, cậu, tớ, tao, mày, sếp...).

def check_address(src, vi, ctx, other_terms, source_lang):
    found = {t for t in other_terms | {ctx["term"], ctx["self_term"]}
             if t and has_phrase(vi.lower(), t)}          # khớp theo cụm từ
    if ctx["term"] and has_second_person(src, source_lang):   # 你/您/you
        if ctx["term"] not in found:
            return True                                    # thiếu từ gọi của ô
    wrong = found - {ctx["term"], ctx["self_term"]}
    return bool(wrong)                                     # dùng từ của cặp khác
```

Đầu ra

```
True là lệch. Khâu translate và retranslate gắn flags.address_mismatch=true; trang Duyệt phụ đề hiện nhãn "Cần kiểm tra". Hàm cũng dùng cho metric "Tỉ lệ câu dùng đúng xưng hô theo ma trận" (term adherence) trong dubcore.bench và job_metrics. Luật này có thể bắt nhầm khi câu nhắc tới người thứ ba ("ông ấy"), nên chỉ gắn cờ để người dùng xem, không tự sửa câu. Ví dụ: src "你怎么现在才来？", vi "Sao giờ cậu mới tới?", term "anh" thì True; vi "Sao giờ anh mới tới?" thì False.
```

##### ▸ translate_segments(translator: Translator, segments: list[dict], source_lang: str, address: dict[str, AddressCtx], glossary: list[dict] | None = None, max_cps: float = 17.0, context: int = 3, batch_size: int = 8, keep_ids: set[int] | None = None, progress: ProgressFn | None = None) -> list[dict]

Đầu vào

```
translator là adapter dịch tạo qua dubcore.core.registry.create("translate", ...), ví dụ qwen25_hf. segments có id, start, end, text, speaker; source_lang là en hoặc zh; glossary [{"src": "老张", "vi": "Lão Trương"}]; keep_ids là id các câu giữ nguyên vi, vẫn đưa vào ngữ cảnh. address ánh xạ id câu sang AddressCtx (xem Translator), ví dụ address["seg_00012"] = {speaker: "spk_0", addressee: "spk_1", term: "anh", self_term: "tôi"}. context=3 là số câu ngữ cảnh trước và sau khi dịch theo lô. Khi --degrade 1 thì lô còn 4 câu.
```

Đầu ra

```
Ví dụ:
[
  {
    "id": 12,
    "vi": "Sao giờ anh mới tới?",
    "vi_max_chars": 46
  },
  {
    "id": 13,
    "vi": "Đường kẹt xe quá, xin lỗi nhé.",
    "vi_max_chars": 43
  }
]
vi_max_chars = round((end - start) × max_cps), ví dụ round(2.68 × 17) = 46. Dịch theo lô kèm context câu trước và sau. Câu dài hơn vi_max_chars được yêu cầu rút gọn tối đa 2 lần, vẫn dài thì giữ bản ngắn nhất để frontend báo đỏ. Adapter không làm theo vi_max_chars (capabilities.respects_max_chars=false, ví dụ nllb200) thì bỏ bước rút gọn. Sau dịch, mỗi câu qua check_address; lệch thì dịch lại một lần với nhắc rõ từ gọi và từ tự xưng, vẫn lệch thì trả thêm "address_mismatch": true cho câu đó.
```

##### ▸ translate_one(translator: Translator, segment: dict, neighbors: list[dict], source_lang: str, address: AddressCtx | None, hint: str | None = None, max_chars: int | None = None, glossary: list[dict] | None = None) -> str

Đầu vào

```
segment là câu id 12 ("你怎么现在才来？"); neighbors là tối đa 2 câu trước và 2 câu sau kèm vi hiện có; hint là gợi ý tuỳ chọn của POST .../retranslate, mặc định None vì nút "Dịch giúp tôi" không gửi gợi ý; max_chars mặc định là vi_max_chars của câu (46). translator là adapter options.translation.adapter của job, được nạp một lần cho cả lô task trong tiến trình con retranslate.
```

Đầu ra

```
Chuỗi tiếng Việt, ví dụ "Sao giờ này anh mới tới?". address là ngữ cảnh xưng hô của câu lấy từ ma trận hiện tại, nên "Dịch giúp tôi" cũng theo ma trận. Lệnh retranslate ghi chuỗi này vào segments[].vi trong job.json, đặt vi_edited=false, tts_stale=true, translation.stale=false và flags.address_mismatch theo check_address (các trường này đều thuộc job.json). Runner chỉ nhập lại trường vi của các câu trong --segments.
```

##### ▸ shorten_one(translator: Translator, segment: dict, neighbors: list[dict], address: AddressCtx | None, max_chars: int, glossary: list[dict] | None = None) -> str

Đầu vào

```
Chạy trong lệnh dubcore.run shorten (task lẻ, nút "Rút gọn giúp tôi" cho một câu hoặc "Rút gọn giúp tôi cả 3 câu"). segment có text và vi hiện tại; max_chars là vi_max_chars của câu. Prompt yêu cầu viết lại lời Việt ngắn hơn, giữ nghĩa, giữ đúng từ gọi và từ tự xưng của address.

def shorten_one(translator, segment, neighbors, address, max_chars, glossary=None):
    best = segment["vi"]
    for _ in range(2):
        out = translator.generate(shorten_prompt(segment, neighbors, address,
                                                 max_chars, glossary))
        if len(out) < len(best):
            best = out
        if len(best) <= max_chars:
            break
    return best
```

Đầu ra

```
Chuỗi tiếng Việt không dài hơn bản cũ. Lệnh ghi segments[].vi, giữ nguyên vi_edited, đặt tts_stale=true, tính lại flags.too_long và flags.address_mismatch. Vẫn dài hơn max_chars thì giữ nhãn "Hơi dài". Miễn phí. Adapter không có generate (nllb200) thì task dùng adapter qwen25_hf mặc định.
```

##### ▸ TTSAdapter.synthesize(req: TTSRequest) -> TTSResult

Đầu vào

```
Hợp đồng chung cho mọi adapter TTS, đăng ký bằng @register("tts", tên, venv=...). Các adapter: indextts2_vi (venv indextts, baseline chính); indextts25_base và indextts25_vi (venv indextts); f5tts_vi (venv f5tts, f5-tts==1.1.22); vixtts (venv xtts, fork thinhlpg/TTS tag 0.1.1); mms_tts_vie (could, không clone). indextts25_base và indextts25_vi dùng tokenizer tiktoken của IndexTTS 2.5 (commit d9e41aa). Bảng LANGUAGES đã có 'vi' ở chỉ số 19 và lang_embedding đã có hàng cho tiếng Việt, nên không thêm token mới. Mỗi adapter khai báo capabilities: clone, needs_ref_text, duration_controls (none, speed, total_duration, tokens), speed_range, duration_embedding, languages, sample_rate. TTSRequest gồm text, out_path, lang, ref (wav_path, text, lang; với clone_per_line là đoạn gốc của chính câu do line_ref chọn), control, speed, target_duration, use_duration_embedding, seed. Ví dụ request mà DurationController gửi cho f5tts_vi ở mức 2:
{
  "text": "Sao giờ anh mới tới?",
  "out_path": "/data/jobs/job_7k2m9qxa/tts/12.wav",
  "lang": "vi",
  "ref": {
    "wav_path": "/data/jobs/job_7k2m9qxa/refs/SPK_0.wav",
    "text": "你怎么现在才来？我在这儿等了你一个多小时。",
    "lang": "zh"
  },
  "control": "total_duration",
  "speed": 1.0,
  "target_duration": 2.68,
  "use_duration_embedding": false,
  "seed": 1234
}
```

Đầu ra

```
TTSResult gồm wav_path, duration, sample_rate, control, speed, attempts, meta. Adapter chỉ cung cấp núm (speed, total_duration hoặc tokens), không tự quyết chính sách thời lượng. IndexTTS mức 2 đổi giây sang token: T = round(target_duration × 25), ở đây 67. F5-TTS đặt fix_duration bằng thời lượng mẫu cộng target_duration. IndexTTS 2.5 nhận speed qua tham số duration_factor = 1 / speed. Lỗi ném AdapterError có mã: REF_TEXT_REQUIRED (needs_ref_text=true mà ref.text rỗng; adapter không tự gọi Whisper), EMPTY_AUDIO, INVALID_ADAPTER_PARAMS. Thư viện nặng chỉ import trong load(), unload() trả lại VRAM. Adapter không cần biết voice_mode: clone và clone_per_line chỉ khác ref của từng request. Adapter có cache embedding giọng thì khoá cache theo đường dẫn và mtime của ref.wav_path.
```

##### ▸ line_ref(job_dir: Path, seg: dict, speaker: dict, source_lang: str, min_sec: float = 2.0, max_sec: float = 15.0, min_snr_db: float = 15.0) -> tuple[TTSRef, str | None]

Đầu vào

```
Chọn mẫu giọng cho câu khi nhân vật có voice_mode clone_per_line (dubcore.tts.refs). Đoạn gốc lấy từ stems/vocals.wav theo start, end của câu. Dùng trong khâu tts và task synthesize; preview theo nhân vật vẫn dùng mẫu của nhân vật.

def line_ref(job_dir, seg, speaker, source_lang, min_sec=2.0, max_sec=15.0, min_snr_db=15.0):
    fallback = TTSRef(wav_path=job_dir / speaker["ref_audio"],
                      text=speaker["ref_text"], lang=speaker["ref_lang"])
    dur = seg["end"] - seg["start"]
    if dur < min_sec:
        return fallback, "too_short"
    if seg["flags"].get("overlap"):
        return fallback, "overlap"
    out = job_dir / "refs" / "lines" / f"{seg['idx']}.wav"
    cut_wav(job_dir / "stems" / "vocals.wav", seg["start"],
            min(seg["end"], seg["start"] + max_sec), out, sr=24000)
    if estimate_snr(out) < min_snr_db:
        return fallback, "noisy"
    return TTSRef(wav_path=out, text=seg["text"], lang=source_lang), None
```

Đầu ra

```
(ref, fallback_reason). fallback_reason là None khi dùng đoạn của câu, hoặc too_short, overlap, noisy khi lùi về mẫu nhân vật. ref.text là lời gốc của câu nên adapter needs_ref_text=true (f5tts_vi) vẫn chạy được. Chỉ adapter có capabilities.clone=true nhận clone_per_line. File refs/lines/{idx}.wav được dùng lại nếu đã có và start, end không đổi. Mỗi câu một mẫu nên adapter không dùng lại được embedding giọng giữa các câu, khâu tts chậm hơn clone khoảng 10 đến 20%.
```

##### ▸ DurationController(adapter: TTSAdapter, policy: DurationPolicy).synthesize(req: TTSRequest, target: float | None, duration_mode: Literal[1, 2, 3] = 2, duration_factor: float | None = None) -> TTSResult

Đầu vào

```
Lớp thời lượng dùng chung cho mọi adapter (dubcore.tts.duration). Chọn chiến lược theo capabilities của adapter, không theo tên model. policy lấy từ cfg["stages"]["tts"]["duration"], max_atempo từ options.mix, max_cps từ options.translation. target = end - start, ví dụ 2.68; target=None khi nghe thử thì dùng none (sinh tự do). Bốn chiến lược:
- none: sinh tự nhiên.
- regenerate (mức 1, cần núm speed). Không có duration_factor: sinh với speed 1.0, đo bằng speech_span, lệch quá tolerance 5% thì sinh lại với speed = speed × duration / target, kẹp trong speed_range của adapter, không làm chậm (speed ≥ 1.0), tối đa max_attempts = 2 lần, giữ bản gần đích nhất. Có duration_factor (chỉ khi gọi API POST .../synthesize có tham số này, trang Duyệt phụ đề luôn gửi tham số mặc định; 0.5 đến 2.0, lớn hơn 1 là dài hơn, theo quy ước IndexTTS, phải nằm trong duration_factor_range của adapter): sinh một lần với speed = 1 / duration_factor, ví dụ 1.1 thì speed ≈ 0.91.
- native (mức 2: IndexTTS ép dừng theo token, F5-TTS đặt tổng thời lượng; mức 3: thêm embedding thời lượng, chỉ indextts25_vi). Đích native tối thiểu là len(vi) / max_cps giây, không ép câu quá dài vào khe quá ngắn. Mức 3 trên adapter không có embedding tự hạ về mức 2.
- post_stretch: co phần còn dư bằng ffmpeg atempo (hoặc rubberband), dự phòng cuối sau mọi chiến lược trừ none.
```

Đầu ra

```
TTSResult với duration đo lại từ file bằng speech_span (không tin số adapter báo), kèm strategy, attempts, meta.stretch. Ví dụ kết quả với indextts2_vi ở mức 2:
{
  "wav_path": "/data/jobs/job_7k2m9qxa/tts/12.wav",
  "duration": 2.61,
  "sample_rate": 24000,
  "control": "tokens",
  "speed": 1.0,
  "target_duration": 2.68,
  "strategy": "native",
  "attempts": 1,
  "seed": 1234,
  "meta": {
    "target_tokens": 67,
    "stretch": 1.0,
    "fit_error": -0.0261
  }
}
Ngân sách tăng tốc chung: speed đưa vào adapter × hệ số post_stretch × atempo ở mix không vượt max_total_speedup = 1.3. post_stretch chỉ dùng phần còn lại của ngân sách. Câu ngắn hơn khe thì để nguyên, mix đệm lặng chứ không làm chậm. Khâu tts ghi pre_speed = speed × meta.stretch vào segments[].tts. File tạm của regenerate nằm trong tts/tmp/.
```

##### ▸ speech_span(path: str | Path, top_db: float = 40) -> float

Đầu vào

```
Hàm chung đo độ dài câu (dubcore.core.audio). Cắt lặng đầu và cuối với ngưỡng top_db = 40 dB dưới đỉnh. Ví dụ path = /data/jobs/job_7k2m9qxa/tts/12.wav.
```

Đầu ra

```
Số giây của phần có tiếng, ví dụ 2.61. DurationController, khâu tts, khâu mix và dubcore.bench đều đo bằng hàm này, nên số lệch thời lượng ở web, job_metrics và bảng benchmark so được với nhau.
```

##### ▸ mix_and_render(mixer: Mixer, job: dict, job_dir: Path, run_no: int, ducking_db: float = -12.0, max_atempo: float = 1.3, max_total_speedup: float = 1.3, loudness_lufs: float = -16.0, burn_subtitles: bool = False, progress: ProgressFn | None = None) -> dict

Đầu vào

```
mixer là adapter ffmpeg_mix. job là nội dung job.json: video = input/source.mp4, background = stems/bgm.wav, segments[] có start, tts.audio, tts.duration, tts.target_duration, tts.pre_speed. Hàm dựng MixInput rồi gọi mixer.mix(inp, progress). Mỗi câu đặt tại start (adelay). Atempo của câu = min(max_atempo, max_total_speedup / pre_speed, max(1.0, duration / target_duration)), áp bằng atempo. Câu ngắn hơn khe thì đệm lặng, không làm chậm. Câu vẫn dài hơn khe khi đã hết ngân sách thì phần dư lấn sang sau. Hai câu của hai người nói chồng nhau được sinh riêng rồi trộn chồng bằng amix, không ép tuần tự. Nhạc nền giảm ducking_db bằng sidechaincompress theo track giọng Việt. Bản trộn chuẩn hoá về loudness_lufs = -16 bằng loudnorm. burn_subtitles=true thì gọi render_subtitles rồi ghi phụ đề vào hình.
```

Đầu ra

```
Ví dụ:
{
  "run_no": 2,
  "video": "output/r2/dubbed.mp4",
  "dubbed_audio": "output/r2/vi_audio.wav",
  "loudness_lufs": -16.0,
  "applied_speed": {
    "12": 1.0,
    "13": 1.06
  },
  "overflow": [
    {
      "id": 31,
      "overflow_sec": 0.42
    }
  ]
}
Luồng video được copy, audio mã hoá AAC; file tạm vi_voice.wav, bgm_ducked.wav nằm trong mix/. overflow liệt kê câu vẫn dài hơn khe khi đã hết ngân sách tăng tốc, dùng cho chỉ số over_max_atempo trong job_metrics. Metric độ to đọc mục tiêu -16 LUFS từ cấu hình mix.
```

##### ▸ render_subtitles(segments: list[dict], fmt: Literal["srt", "vtt"], field: Literal["vi", "text", "both"] = "vi", speaker_names: dict[str, str] | None = None) -> str

Đầu vào

```
segments lấy từ CSDL (API GET outputs/srt, outputs/vtt) hoặc từ job.json (mix khi burn_subtitles). speaker_names truyền khi speaker_labels=true, ví dụ {"SPK_0": "Lão Trương", "SPK_1": "Nhân vật 2"}. subtitle=vi|source|both của API ứng với field vi, text, both. Module thuần Python, không import torch, để image API dùng được.
```

Đầu ra

```
Chuỗi phụ đề, đánh số 1..N theo start tăng dần, không theo idx. Ví dụ khối SRT: 11 / 00:01:23,420 --> 00:01:26,100 / [Lão Trương] Sao giờ anh mới tới?. field=both ghi hai dòng: tiếng Việt rồi câu gốc; vtt có dòng WEBVTT ở đầu và dùng dấu chấm trước phần mili giây.
```

##### ▸ <venv>/bin/python -m dubcore.run retranslate|shorten|synthesize|address_suggest --job-dir /data/jobs/{job_id} [--segments seg_00012,seg_00015] --profile gpu12 [--preset <tên>]

Đầu vào

```
Runner chọn venv theo adapter của job: retranslate, shorten và address_suggest dùng options.translation.adapter (address_suggest không nhận --segments, chạy cho cả job), synthesize dùng options.tts.adapter. Approve ma trận đã sửa sau khi dịch tạo một task retranslate cho mọi câu translation.stale=true trừ câu vi_edited=true (câu đó chỉ được gắn flags.address_mismatch). Ví dụ: envs/indextts/bin/python -m dubcore.run synthesize --job-dir /data/jobs/job_7k2m9qxa --segments seg_00012 --profile gpu12. Worker gpu (-Q gpu_interactive,gpu) lấy task lẻ trước khâu của job khác nhưng vẫn chờ khâu đang chạy xong. Worker gom mọi task queued cùng job, cùng action và cùng adapter vào một lần chạy. Runner xuất CSDL ra job.json kèm tham số từng câu. Ví dụ synthesize:
{
  "task_params": {
    "seg_00012": {
      "task_id": "task_k2p9x4mz",
      "seed": 42,
      "duration_mode": 2,
      "target_duration": 2.68
    }
  }
}
Ví dụ retranslate:
{
  "task_params": {
    "seg_00015": {
      "task_id": "task_r4d8w2nc",
      "hint": null
    }
  }
}
Ví dụ shorten:
{
  "task_params": {
    "seg_00031": {
      "task_id": "task_s7h2k5qd",
      "max_chars": 38
    }
  }
}
Task mức 1 có thêm duration_factor; khâu đổi sang speed = 1 / duration_factor rồi đưa vào DurationController.
```

Đầu ra

```
Mỗi câu xong in lên kênh tiến độ {"event": "segment_done", "segment_id": "seg_00012", "task_id": "task_k2p9x4mz"}; câu lỗi in segment_failed kèm error (ví dụ TTS_FAILED với details.adapter_code). Runner chỉ nhập lại trường vi, translation, flags (retranslate, shorten) hoặc tts (synthesize) của các câu đó để không ghi đè sửa khác; address_suggest nhập addressee, relation và address_matrix, tăng version, cập nhật bảng tasks, phát task.updated và segment.updated. Trong lúc task chạy, trang Duyệt phụ đề hiện "Đang dịch câu này · Thường mất dưới 30 giây." với retranslate, nút "Rút gọn giúp tôi" thành vòng xoay rồi hiện "Đã rút gọn" với shorten; với synthesize, nút nghe thử thành vòng xoay rồi tự phát giọng mới khi xong.
```

##### ▸ <venv>/bin/python -m dubcore.run preview --task-file /data/voices/tmp/task_9w3c5h7e.json --profile gpu12 [--preset <tên>]

Đầu vào

```
Runner gom mọi preview đang chờ cùng adapter vào một file task. Preview theo voice_id ghi file task và audio vào /data/voices/tmp/; preview theo job_id và speaker_id ghi vào /data/jobs/{job_id}/tts/tmp/. Ví dụ:
{
  "adapter": "indextts2_vi",
  "items": [
    {
      "task_id": "task_9w3c5h7e",
      "text": "Sao giờ anh mới tới?",
      "ref_audio": "/data/voices/voice_3h8d1x7k.wav",
      "ref_text": null,
      "seed": 42,
      "out": "/data/voices/tmp/task_9w3c5h7e.wav"
    }
  ]
}
Preview theo nhân vật dùng mẫu clone của nhân vật (cả khi voice_mode là clone_per_line), ví dụ ref_audio /data/jobs/job_7k2m9qxa/refs/SPK_0.wav kèm ref_text, out /data/jobs/job_7k2m9qxa/tts/tmp/{task_id}.wav. Lệnh không cần --job-dir.
```

Đầu ra

```
Tạo adapter qua registry, gọi DurationController.synthesize với target=None (chiến lược none) cho từng item, in {"event": "task_done", "task_id": "task_9w3c5h7e", "duration": 2.41}. Runner ghi tasks.result:
{
  "audio_url": "/api/v1/tasks/task_9w3c5h7e/audio",
  "duration": 2.41,
  "adapter": "indextts2_vi"
}
và phát task.updated nếu task gắn job. File .wav và .json tự xoá sau 24 giờ.
```

##### ▸ GET /internal/jobs/{job_id}/bundle và POST /internal/jobs/{job_id}/results (chế độ zip theo lô cho Colab/Kaggle)

Đầu vào

```
Dùng ở phiên bản 1 khi không có GPU tại chỗ, gọi bằng X-API-Key. bundle là zip thư mục job gồm job.json đã xuất từ CSDL (có options.tts.adapter và options.translation.adapter), file các khâu cần (audio/, stems/, refs/) và voices/{voice_id}.wav cho giọng được gán. Trong notebook, paths.voices_dir trỏ về voices/ của thư mục giải nén. Notebook dựng bằng uv đúng venv của adapter cần chạy từ cùng lock file, tải model bằng scripts/fetch_models.py (kiểm sha256 theo models.lock.yaml), rồi chạy từng khâu GPU còn pending, ví dụ envs/f5tts/bin/python -m dubcore.run tts --job-dir ./job_7k2m9qxa --profile gpu12 --preset f5tts_vi.
```

Đầu ra

```
Notebook nén job.json cùng file mới (stems/, refs/, tts/) rồi POST lên results. API kiểm tra job.json theo job.schema.json, nhập vào CSDL, đánh dấu các khâu đã chạy là done rồi gọi orchestrator. Ở chế độ này tác vụ lẻ không chạy được. Chế độ worker trực tuyến qua Tailscale chỉ làm nếu dư thời gian.
```

##### ▸ python -m dubcore.bench run|score|report --suite <tên> --presets <a,b,c>

Đầu vào

```
Một CLI duy nhất cho benchmark. Bộ test nằm ở /data/eval/bench/{suite}/, ví dụ /data/eval/bench/tts_vi_v1/ gồm câu tiếng Việt, target_duration, mẫu giọng kèm ref_text và bản thu human_ref. Ví dụ: python -m dubcore.bench run --suite tts_vi_v1 --presets indextts2_vi,f5tts_vi,vixtts,mms_tts_vie. run chạy mỗi preset trong một tiến trình con bằng python của venv adapter đó, với mọi mức trong duration_modes của adapter và cùng seed; score chấm điểm; report xuất bảng. Bảng baseline cho mọi adapter TTS có vào cuối GĐ1.
```

Đầu ra

```
Kết quả nằm ở /data/eval/runs/{run_id}/, ví dụ /data/eval/runs/tts_vi_v1_20261106/. Mỗi hệ thống một thư mục theo khoá <adapter>_m<mức> (indextts2_vi_m2, f5tts_vi_m2, mms_tts_vie_m1...), kèm metrics.jsonl và report.csv. Metric: CER và WER bằng PhoWhisper, độ giống giọng (SIM), UTMOS, lệch thời lượng đo bằng speech_span, tỉ lệ tràn khe, RTF, thời gian nạp, đỉnh VRAM. Audio được chuẩn hoá độ to theo mục tiêu đọc từ cấu hình mix (-16 LUFS) trước khi chấm. Mỗi checkpoint indextts25_vi được đăng ký thành preset và chạy run tự động. Script python -m app.eval.build_mos_set lấy audio từ đây để tạo bộ MOS.
```

### Định dạng dữ liệu chung (job.json)

Mỗi video có một file JSON. Thời gian tính bằng giây. Các endpoint câu thoại, nhân vật và ma trận xưng hô ở trên đọc và ghi đúng các trường này. Không còn trường `review_before_tts`: job luôn dừng ở `awaiting_speakers` (sau diarize) và `awaiting_review` (sau translate).

```
{
  "video": "phim_mau_01.mp4",
  "status": "awaiting_review",
  "source_lang": "zh",
  "background": "stems/phim_mau_01_bgm.wav",
  "speakers": {
    "spk_0": { "name": "Lão Trương", "voice_mode": "clone", "ref_audio": "refs/SPK_0.wav",
               "relation": { "age_group": "older", "gender": "male", "role": null } },
    "spk_1": { "name": "Nhân vật 2", "voice_mode": "clone_per_line", "ref_audio": "refs/SPK_1.wav",
               "relation": { "age_group": "younger", "gender": "male", "role": null } },
    "spk_2": { "name": "Nhân vật 3", "voice_mode": "voice", "voice_id": "voice_3h8d1x7k",
               "relation": { "age_group": null, "gender": null, "role": "superior" } }
  },
  "address_matrix": {
    "version": 3,
    "status": "ready",
    "self_terms": { "spk_0": "tôi", "spk_1": "tôi", "spk_2": "tôi" },
    "cells": [
      { "from": "spk_0", "to": "spk_1", "term": "anh", "suggested_term": "anh", "edited": false, "line_count": 31 },
      { "from": "spk_0", "to": "spk_2", "term": "sếp", "suggested_term": "sếp", "edited": false, "line_count": 4 },
      { "from": "spk_0", "to": "all", "term": null, "suggested_term": null, "edited": false, "line_count": 0 },
      { "from": "spk_1", "to": "spk_0", "term": "ông", "suggested_term": "ông", "edited": false, "line_count": 38 },
      { "from": "spk_1", "to": "spk_2", "term": "sếp", "suggested_term": "sếp", "edited": false, "line_count": 6 },
      { "from": "spk_1", "to": "all", "term": "mọi người", "suggested_term": "mọi người", "edited": false, "line_count": 2 },
      { "from": "spk_2", "to": "spk_0", "term": "ông", "suggested_term": "ông", "edited": false, "line_count": 7 },
      { "from": "spk_2", "to": "spk_1", "term": "anh", "suggested_term": "cậu", "edited": true, "line_count": 5 },
      { "from": "spk_2", "to": "all", "term": "mọi người", "suggested_term": "mọi người", "edited": false, "line_count": 11 }
    ],
    "approved_version": 3,
    "approved_at": "2026-10-07T10:47:12Z"
  },
  "segments": [
    {
      "id": "seg_00012",
      "start": 83.42, "end": 86.10,
      "speaker": "spk_0",
      "addressee": "spk_1",
      "text": "你怎么现在才来？",
      "words": [ { "w": "你", "start": 83.42, "end": 83.58 } ],
      "vi": "Sao giờ anh mới tới?",
      "translation": { "stale": false, "matrix_version": 3 },
      "flags": { "too_long": false, "overlap": false, "low_confidence": false, "address_mismatch": false },
      "tts": { "audio": "tts/12.wav", "duration": 2.61, "speed": 1.0 }
    }
  ]
}
```

- `status`: queued, running, awaiting_speakers, awaiting_review, completed, failed, cancelled. Runner ghi lại khi xuất job.json, khâu chỉ đọc.
- `speakers[].voice_mode`: clone (Giữ giọng gốc của nhân vật), clone_per_line (Giọng gốc theo từng câu: mẫu là đoạn gốc của chính câu, câu ngắn hoặc ồn thì lùi về `ref_audio` của nhân vật), voice (Chọn một giọng có sẵn, kèm `voice_id`).
- `speakers[].relation`: do address_suggest suy ra. age_group older, younger, peer hoặc null; gender male, female hoặc null; role superior, subordinate, peer hoặc null.
- `address_matrix`: hàng là người nói (`from`), cột là người nghe (`to` là speaker_id hoặc "all" cho Cả nhóm). `term` null khi cặp có 0 câu (ô "—"). `edited` true khi người dùng đổi khác `suggested_term` ("Về gợi ý" đặt lại term bằng suggested_term). Đường chéo nằm ở `self_terms`, một giá trị mỗi nhân vật. status suggesting khi address_suggest đang chạy, ready khi đã có gợi ý. Ma trận đã duyệt khi approved_version bằng version; mỗi lần PUT tăng version.
- `segments[].addressee`: người nghe của câu, speaker_id hoặc "all".
- `segments[].translation.stale`: true khi ô của cặp (speaker, addressee) đổi sau lần dịch câu này; approve ma trận thì retranslate các câu stale, trừ câu vi_edited=true (chỉ gắn `flags.address_mismatch`).
- `flags.address_mismatch`: hậu kiểm thấy câu không dùng đúng từ gọi hoặc từ tự xưng của ma trận; Duyệt phụ đề hiện "Cần kiểm tra".

## Thiết kế hệ thống

Hệ thống là một ứng dụng web chạy trên một máy có GPU, đóng gói bằng Docker Compose gồm 6 dịch vụ: nginx, api, postgres, redis, worker-cpu và worker-gpu. Trình duyệt chạy SPA React và gọi REST API FastAPI dưới /api/v1 qua Nginx. API lưu metadata vào PostgreSQL, lưu file dưới /data/jobs/{job_id}/ và nhờ orchestrator đẩy từng khâu vào hàng đợi Celery trên Redis: cpu cho extract và mix, gpu cho separate, asr, diarize, translate và tts, gpu_interactive cho tác vụ lẻ như dịch giúp một câu, rút gọn câu, gợi ý xưng hô hay tạo giọng mới cho một câu. Mỗi lúc chỉ một job chạy trên pipeline, các job khác chờ ở queued theo thứ tự tạo. Duyệt luôn bật: mọi job dừng hai lần chờ người dùng, ở awaiting_speakers sau diarize (Thông tin nhân vật và Ma trận xưng hô) và ở awaiting_review sau translate (Duyệt phụ đề). Mọi khâu viết theo dạng adapter có cùng giao diện run(job_dir, cfg, progress), đăng ký trong registry và được chọn bằng configs/pipeline.yaml cộng file profile (dev, gpu12, gpu24), nên đổi model chỉ cần sửa cấu hình. Riêng adapter TTS và adapter dịch còn chọn được theo từng job qua options.tts.adapter và options.translation.adapter; web không gửi adapter khi tạo job nên máy chủ dùng mặc định; so sánh nhiều TTS trên cùng một video làm bằng rerun đổi options.tts.adapter từ CLI, script và benchmark, không có chọn bản trên web. Mỗi adapter khai báo một môi trường Python riêng (thư mục envs/<adapter>/ ghim phiên bản, venv dựng bằng uv) vì các thư viện TTS xung đột phụ thuộc. Runner gọi tiến trình con python -m dubcore.run <stage> bằng python của venv đó: nạp model, xử lý cả job, ghi file rồi thoát. Cách này giải phóng VRAM chắc chắn, cho phép huỷ bằng kill và cho phép cắm nhiều TTS (indextts2_vi, f5tts_vi, vixtts, indextts25_base, sau fine-tune thêm indextts25_vi, mms_tts_vie là could). Lớp thời lượng (none, regenerate, native, post_stretch) dùng chung cho mọi adapter TTS. job.json là hợp đồng dữ liệu giữa các khâu, còn PostgreSQL là nguồn đúng cho web. Hai bên đồng bộ ở hai điểm cố định: xuất DB ra job.json trước một khâu khi có chỉnh sửa mới, nhập job.json vào DB khi khâu xong. Tiến độ đi từ tiến trình con qua một kênh riêng tới runner, vào Redis Stream events:{job_id}, rồi API đẩy về trình duyệt bằng SSE và gửi bù theo Last-Event-ID. Worker gửi heartbeat mỗi 10 giây và chạy reconcile khi khởi động. Khi không có GPU tại chỗ, phiên bản 1 chạy các khâu GPU theo lô trên Colab hoặc Kaggle bằng file zip. Bộ benchmark dùng chung (python -m dubcore.bench, dữ liệu ở /data/eval/bench và /data/eval/runs) chạy mọi adapter trên cùng bộ test và cùng metric. Thứ tự làm: GĐ1 dựng hệ thống chạy được đầu-cuối với model có sẵn (CLI đầu-cuối trước, rồi web MVP và bảng baseline cuối GĐ1), GĐ2 fine-tune (có cổng kiểm tra sau bản fine-tune thử), GĐ3 tích hợp và đánh giá, đóng băng tính năng cuối GĐ3. Tài khoản, credit và khu quản trị nằm trong kiến trúc hiện có, không thêm dịch vụ vào Docker Compose (vẫn nginx, api, postgres, redis, worker-cpu, worker-gpu) và vẫn chạy trong LAN. Đăng nhập dùng bảng users có vai trò user hoặc admin, không còn mật khẩu quản trị chung. Job, giọng tự thêm, tác vụ lẻ và đơn mua có owner_id; tài nguyên của người khác trả 404. FastAPI vẫn là một ứng dụng với ba nhóm router: công khai, người dùng (cookie session) và quản trị (cookie admin_session hoặc X-API-Key). Mọi thay đổi credit đi qua CreditService trong cùng transaction với thay đổi nghiệp vụ; sổ chỉ thêm dòng và được đối soát khi worker khởi động. Thanh toán chỉ là mô phỏng qua lớp PaymentProvider. Frontend vẫn một bản build React với hai cây route tách nhau, / cho người dùng và /admin nạp lười cho quản trị; trang chấm MOS /eval/:setId vẫn công khai.

**Trình duyệt**React + Vite, TanStack Query, nhận SSE

**Colab hoặc Kaggle (tuỳ chọn)**chạy khâu GPU theo lô qua file zip

HTTPS, cùng origin ↓ ↑ SSE

**Nginx**phục vụ frontend, proxy /api, giới hạn upload 520 MB

↓

**FastAPI + Orchestrator**REST, kiểm tra quyền, xếp khâu vào hàng đợi, đọc ghi job.json

↓ ↑

**PostgreSQL**jobs, segments, speakers, ma trận xưng hô, voices, tasks, MOS

**Redis**hàng đợi Celery, Redis Stream sự kiện, heartbeat

**Kho file /data**video, stems, refs, tts, output, job.json

↓ hàng đợi cpu · gpu · gpu_interactive

**Celery CPU worker**extract, mix, ffmpeg

**Celery GPU worker (concurrency 1)**separate, asr, diarize, translate, tts và tác vụ lẻ; mỗi khâu một tiến trình con dubcore.run

### Thành phần

| Thành phần | Công nghệ | Nhiệm vụ | Chạy trên |
|---|---|---|---|
| Web frontend (SPA) | React 18 + Vite + TypeScript, Mantine UI, TanStack Query, @tanstack/react-virtual, EventSource; kiểu TypeScript sinh từ OpenAPI bằng openapi-typescript | Một bản build với hai cây route tách nhau. Cây / là ứng dụng người dùng: Trang giới thiệu công khai, Đăng nhập và tạo tài khoản, Trang chủ (số dư, Credit đã dùng 10 ngày qua, Dự án theo trạng thái, đọc GET /me/dashboard), Dự án của tôi, trang Tải lên và xử lý /jobs/new mở từ nút Lồng tiếng video mới ở Trang chủ và nút + ở Dự án của tôi (chọn video, Ngôn ngữ trong video, Ngôn ngữ lồng tiếng; không chọn giọng, không có dòng chi phí; gửi xong cùng trang đổi URL thành /jobs/:jobId và hiện tiến độ), các trang của một video theo thanh hành trình 4 bước (Thông tin nhân vật, Ma trận xưng hô, Duyệt phụ đề, Hoàn thành), mỗi trang có một nút chính Tiếp tục mở hộp xử lý có thanh % rồi tự mở trang kế, Giọng đọc, Credit và thanh toán; thanh trên cùng có logo Lồng Tiếng Việt về Trang chủ, menu Dự án của tôi, Giọng đọc, Credit, chip số dư có nút + mở /credits, tên người dùng và Đăng xuất, không có chấm trạng thái và không có liên kết nào vào /admin. Trang giới thiệu / mở công khai, đăng nhập xong vào Trang chủ /home. Cây /admin/* là khu quản trị (thành phần riêng bên dưới); trang chấm MOS /eval/:setId không thuộc khung nào. Nhận SSE và áp segment.updated, speaker.updated, address_matrix.updated, task.updated thẳng vào cache TanStack Query; credit.updated làm mới số dư. Gọi /health mỗi 15 giây để hiện thanh báo bằng lời. Báo câu quá dài khi len(vi) > vi_max_chars. Khoá nút ngay sau khi bấm để không gửi trùng. Trang Tải lên và xử lý gửi file bằng XHR để hiện phần trăm ở mục Tải video lên và huỷ được (Huỷ tải lên) trước khi gửi xong. Trang người dùng không hiện chuỗi kỹ thuật (đường dẫn API, mã lỗi, id nội bộ, tên adapter); khối Chi tiết kỹ thuật chỉ có ở khu quản trị. Web MVP (GĐ1): tạo job qua /jobs/new, tiến độ SSE, danh sách video, Thông tin nhân vật và Ma trận xưng hô (vì duyệt luôn bật), trình sửa ở mức sửa bản dịch, duyệt, kết quả và tải về, health, đăng nhập bằng tài khoản tạo bằng script. Phần credit (chip số dư, trang Credit và thanh toán) làm trong GĐ2; các trang còn lại làm trong GĐ2 và GĐ3. | Trình duyệt |
| Khu quản trị (frontend) | Cùng app React + Vite + TypeScript, chunk nạp lười riêng cho /admin/*; ESLint boundaries tách src/user và src/admin | Cây route /admin/* trong cùng app React/Vite nhưng là chunk nạp lười riêng, dùng chung khung sáng của ứng dụng người dùng (thanh bên trắng, viền #DDE1E7, mục đang mở chữ #2348C9 trên nền #E8EDFC), không có khung tối riêng. Quy tắc ESLint boundaries cấm src/user import src/admin và ngược lại, chỉ dùng chung src/shared (bảng lịch sử credit, định dạng tiền). /eval/:setId không thuộc khung nào. Trang: Đăng nhập quản trị, Tổng quan, Người dùng, Credit và giao dịch, Khảo sát chất lượng, Hệ thống. Mọi quyền vẫn do API kiểm. | Trình duyệt |
| Nginx | Nginx 1.27 trong container | Cổng vào duy nhất (cổng 80). Phục vụ bản build tĩnh của web, chuyển /api/ và /internal/ tới API. client_max_body_size 520m và proxy_request_buffering off cho upload. proxy_buffering off và proxy_read_timeout 1 giờ cho /api/v1/jobs/{job_id}/events. Thêm try_files cho / và /admin/* về index.html của bản build, giữ cùng origin. | CPU |
| API server | FastAPI + Uvicorn (2 worker), SQLAlchemy 2, Alembic, Pydantic v2; image nhẹ có ffmpeg, ffprobe, không có torch | REST /api/v1 theo hợp đồng chốt. Ba nhóm router: công khai (/health, đăng nhập, đăng ký, đăng nhập quản trị, GET /billing/packs, webhook, chấm MOS); người dùng (/jobs, /voices, /tasks, /tts, /credits, /billing, /auth/me, /me/dashboard, /system/capabilities) cần cookie session; quản trị (/admin/*, /system/status, /system/cleanup, /jobs/import, quản lý MOS) cần require_admin (admin_session của tài khoản admin hoặc X-API-Key). Hàm get_owned_job, get_owned_voice dùng chung để mọi route kiểm chủ trước; test tự động duyệt mọi route và khẳng định route nào cũng có dependency quyền. Nhận upload, kiểm tra bằng ffprobe, tạo job. Kiểm options.tts.adapter và options.translation.adapter theo danh sách adapter trong capabilities: adapter không có hoặc available=false thì 422 INVALID_OPTIONS. Chỉ cho sửa speaker và ma trận xưng hô khi job ở awaiting_speakers, awaiting_review, completed, failed hoặc cancelled, sửa segment khi job ở awaiting_review, completed, failed hoặc cancelled; nếu không thì 409 JOB_NOT_REVIEWABLE. Chạy ffmpeg ngay trong tiến trình (timeout 15 giây) để cắt lại mẫu giọng và chuẩn hoá giọng tải lên. Chạy dọn dẹp POST /system/cleanup đồng bộ ngay trong tiến trình (older_than_days 14, 30 hoặc 60, mặc định 30; dry_run để chạy thử; archive cho dọn sâu; chỉ xoá file, trả 200 kèm freed_bytes). GET /system/status cho trang Hệ thống: ổ lưu trữ (dung lượng 500 GB, đã dùng, còn trống, cảnh báo khi còn dưới 50 GB), máy chạy việc, hàng chờ, bộ giọng, phiên bản phần mềm (API, dubcore, git commit) và GPU (tên, VRAM, mức bận, nhiệt độ đọc qua pynvml); không có khối đối soát credit. Trả file bằng FileResponse có hỗ trợ Range. SSE đọc Redis Stream. GET /system/capabilities ghép giới hạn của API với danh sách adapter do worker GPU ghi vào Redis. /internal/jobs/{job_id}/bundle và /results cho chế độ theo lô. | CPU |
| Dịch vụ tài khoản và phiên (app/auth) | FastAPI dependency current_user và require_admin; mật khẩu băm argon2id; cookie ký bằng itsdangerous với SECRET_KEY | Đăng ký, đăng nhập, băm argon2id, ký cookie bằng itsdangerous với user_id, loại phiên và session_version. Ghi nhớ tôi trên máy này trong 7 ngày: bật thì cookie 7 ngày, tắt thì cookie phiên. Sai 3 lần liên tiếp thì tạm dừng 1 phút (bảng login_attempts, 429 RATE_LIMITED kèm retry_after) cho cả /login và /admin/login, cộng giới hạn theo IP; câu lỗi luôn chung: Email hoặc mật khẩu chưa đúng. Quên mật khẩu bằng email (F58, GĐ3) dùng auth_tokens, link dùng được 30 phút. Web không có trang đổi tên hay đổi mật khẩu. Dependency current_user đọc users theo khoá chính mỗi request, từ chối khi session_version lệch hoặc status locked, cập nhật last_active_at tối đa 5 phút một lần. Kiểm Origin cho request ghi dùng cookie. Script python -m app.users.create, app.users.set_password, app.users.totp. Phần chính làm trong GĐ1, đăng nhập quản trị kèm mã TOTP 6 số bắt buộc trong GĐ2. | CPU (trong api) |
| CreditService (app/credits) | Module Python dùng chung cho api và worker, transaction PostgreSQL với SELECT ... FOR UPDATE | Module duy nhất ghi credit_ledger, credit_holds và users.balance. Hàm: quote, hold, settle_for_job, grant_signup, purchase, adjust, reverse_purchase. Mỗi hàm nhận session DB của transaction gọi nó, khoá users FOR UPDATE, ghi dòng với idempotency_key và balance_after. Lint chặn import ghi bảng này từ module khác. Làm trong GĐ2. | CPU (trong api và worker) |
| BillingService và PaymentProvider (app/billing) | Module Python trong api; SimulatedProvider mặc định, SandboxProvider (could), chọn bằng PAYMENT_PROVIDER | Quản lý gói, đơn, hoá đơn minh hoạ (mã dạng HĐ-10507, không phải hoá đơn thuế), CSV. PaymentProvider có create_payment, confirm, verify_webhook; SimulatedProvider là mặc định, SandboxProvider là could. complete_order(order) dùng chung cho confirm và webhook. Đơn pending quá hạn (15 phút) được chuyển expired khi đọc, khi tạo đơn mới, khi mở trang giao dịch và lúc API khởi động. Gói và đơn thanh toán thử làm trong GĐ2, giao dịch, CSV và hoàn tiền đơn trong GĐ3. | CPU (trong api) |
| Nhật ký quản trị (app/admin/audit.py) | Hàm Python ghi bảng admin_audit_log chỉ thêm dòng | Hàm audit(db, actor, action, target_user, before, after, reason) được mọi endpoint quản trị làm đổi dữ liệu gọi trong cùng transaction, và khi đăng nhập quản trị thành công. Chỉ để lưu vết an toàn: web không có trang xem nhật ký, tra bằng SQL trên máy chủ khi cần. | CPU (trong api) |
| Orchestrator | Module server/app/core/orchestrator.py, transaction PostgreSQL với SELECT ... FOR UPDATE | advance_job(job_id) là nơi duy nhất đổi jobs.status. Chọn khâu pending kế tiếp theo thứ tự extract, separate, asr, diarize, translate, tts, mix và đẩy vào hàng đợi cpu hoặc gpu. Dừng ở awaiting_speakers khi diarize xong và ở awaiting_review khi translate xong (luôn luôn). Chỉ đẩy translate khi job_address_matrix đã duyệt; chưa duyệt thì dừng ở awaiting_speakers. Mỗi lúc chỉ một job running; pipeline rảnh thì lấy job queued có created_at nhỏ nhất. Xử lý address-matrix/approve (đi tiếp tới translate), approve (đi tiếp tới tts), rerun (kể cả rerun đổi options.tts.adapter), cancel và tính queue_position (đánh số từ 1). API và worker cùng gọi hàm này. Không thêm trạng thái job cho credit. Khi đặt job completed, failed hoặc cancelled (đã khoá jobs FOR UPDATE), gọi settle_for_job trong cùng transaction rồi XADD credit.updated vào events:{job_id} sau commit. Thứ tự khoá cố định jobs rồi users để tránh deadlock. Reconcile chạy lúc worker khởi động, không dùng Celery beat. | CPU (trong api và worker) |
| Redis | Redis 7, bật AOF | Broker Celery với 3 hàng đợi cpu, gpu, gpu_interactive. Stream events:{job_id} (XADD MAXLEN ~1000) cho SSE. Khoá worker:gpu:status và worker:cpu:status (TTL 30 giây, ghi mỗi 10 giây): tên GPU, VRAM, utilization, nhiệt độ GPU (pynvml), khâu đang chạy, adapter đang dùng, phiên bản dubcore. Khoá worker:gpu:capabilities: danh sách adapter từ registry (clone, needs_ref_text, duration_modes, duration_factor_range, languages, available) để API trả capabilities.adapters. Cờ cancel:{job_id} cho runner. Bộ đếm giới hạn tần suất theo IP (cửa sổ trượt). | CPU |
| Worker CPU | Celery 5, -Q cpu, concurrency 2, ffmpeg | Chạy khâu extract và mix bằng cùng CLI dubcore.run và cùng runner như khâu GPU, để huỷ bằng kill như nhau. Không chạy dọn dẹp (API làm đồng bộ). Không chạy Celery beat. | CPU |
| Worker GPU và runner | Celery 5, -Q gpu_interactive,gpu, concurrency 1, prefetch 1, acks_late; image CUDA 12 chứa venv uv của từng adapter ở /opt/venvs/<adapter>; tiến trình Celery không nạp torch; restart: unless-stopped | Chạy khâu GPU và tác vụ lẻ. Runner xuất job.json khi cần, hỏi registry adapter của khâu (TTS và dịch lấy từ options của job, khâu khác từ configs/pipeline.yaml), gọi tiến trình con bằng python của venv adapter đó. Đọc tiến độ JSON trên kênh riêng (fd đã dup), gộp còn tối đa 2 lần mỗi giây; stdout và stderr của thư viện đi vào logs/{stage}.log. Ghi heartbeat mỗi 10 giây. Đọc nhiệt độ GPU qua pynvml cho trang Hệ thống. Đo VRAM đỉnh bằng mức dùng toàn GPU (pynvml) trừ mức nền, kèm torch.cuda.max_memory_reserved() do tiến trình con báo làm số dự phòng. Ánh xạ mã lỗi riêng của adapter (REF_TEXT_REQUIRED, INVALID_ADAPTER_PARAMS, ADAPTER_NOT_FOUND, EMPTY_AUDIO...) về mã lỗi khâu canon, giữ mã gốc trong error.details.adapter_code. OOM thì hạ cấu hình 1 bậc và chạy lại một lần. Huỷ: kiểm cờ cancel mỗi giây, gửi SIGTERM, sau 3 giây gửi SIGKILL, dừng hẳn trong tối đa 5 giây. Gom tác vụ lẻ cùng job, cùng model vào một lần chạy (retranslate, shorten, address_suggest nạp Qwen; synthesize, preview nạp TTS). Khi khởi động thì reconcile các khâu running đã mất heartbeat và ghi danh sách adapter (available theo venv đã cài) vào Redis. | GPU |
| dubcore.core: giao diện, registry, CLI | Package Python dubcore: core/interfaces.py, core/registry.py, core/run.py (python -m dubcore.run), configs/pipeline.yaml, configs/dev.yaml, configs/gpu12.yaml, configs/gpu24.yaml, uv | Giao diện khâu run(job_dir, cfg, progress) -> None và giao diện riêng cho adapter TTS (sinh một câu, khai báo khả năng), đọc và ghi job.json nguyên tử. Registry ánh xạ tên adapter sang khâu, module dubcore/adapters/<stage>/<tên>.py, env trong envs/<adapter>/ và khả năng (clone, needs_ref_text, duration_modes, duration_factor_range, languages). configs/pipeline.yaml chọn adapter mặc định cho từng khâu (tts mặc định indextts2_vi, translate mặc định qwen25_hf) và các tham số dùng chung như max_total_speedup 1.3 và độ to -16 LUFS; profile chỉ đổi tham số phần cứng. Cùng một CLI dùng cho worker, notebook Colab, test và benchmark. Lỗi ném StageError với mã lỗi khâu chốt. | CPU và GPU |
| Adapter âm thanh (extract, separate, asr, diarize) | ffmpeg; Demucs htdemucs; faster-whisper large-v3 + căn mốc WhisperX; pyannote speaker-diarization-3.1; adapter mock cho máy dev | Khâu extract, separate, asr, diarize. Tạo source_16k, source_44k, thumbnail, stems, segments có words, speakers và refs. Báo NO_SPEECH_DETECTED, LANGUAGE_NOT_SUPPORTED. Chạy chế độ một người khi diarize.enabled là false. Diarize đặt name = label và voice_mode theo options.tts.default_voice (mặc định clone, web không gửi) cho từng speaker. Adapter chọn bằng configs/pipeline.yaml, không lộ ra web. | GPU (extract chạy CPU) |
| Adapter dịch | qwen25_hf: Qwen2.5-7B-Instruct, transformers + bitsandbytes NF4 (mặc định); qwen25_gguf: llama.cpp GGUF Q4_K_M (dự phòng, chạy được CPU) | Khâu translate bắt buộc có address_matrix đã duyệt. Dịch theo lô 8 câu (4 khi hạ bậc), mỗi lô kèm ngữ cảnh 3 câu trước và sau cùng glossary, tên nhân vật, theo ngân sách vi_max_chars; mỗi câu kèm người nói, người nghe (segments[].addressee), từ gọi và từ tự xưng của cặp theo ma trận. Câu vượt ngân sách được yêu cầu rút gọn tối đa 2 lần, vẫn dài thì giữ bản ngắn nhất. Sau dịch có hậu kiểm áp xưng hô: câu không dùng đúng từ của ma trận bị gắn flag address_mismatch (Duyệt phụ đề hiện Cần kiểm tra), rồi kiểm độ dài. Lệnh retranslate dịch riêng một câu theo ma trận (không nhận gợi ý), ngữ cảnh tối đa 2 câu trước và 2 câu sau. Lệnh address_suggest đọc lời gốc có nhãn người nói, suy ra người nghe từng câu, quan hệ (speakers[].relation gồm age_group, gender, role), gợi ý từ gọi cho từng cặp và từ tự xưng, ghi vào address_matrix của job.json. Lệnh shorten viết lại lời Việt của một hoặc nhiều câu cho ngắn hơn, giữ xưng hô theo ma trận. Giữ câu vi_edited khi keep_manual_edits là true. Adapter chọn theo options.translation.adapter, mặc định trong configs/pipeline.yaml. | GPU |
| Adapter TTS và lớp thời lượng | dubcore/adapters/tts/: indextts2_vi (baseline chính), f5tts_vi (f5-tts==1.1.22), vixtts (fork thinhlpg/TTS tag 0.1.1), indextts25_base (kiểm tra API), indextts25_vi (sau fine-tune), mms_tts_vie (could, không clone); dubcore/tts/duration.py dùng chung | Clone giọng từ refs/SPK_n.wav (clone), từ chính đoạn gốc của từng câu (clone_per_line, F75, GĐ2: câu quá ngắn hoặc ồn thì lùi về refs/SPK_n.wav) hoặc đọc giọng thư viện qua cfg.paths.voices_dir (/data/voices/{voice_id}.wav), sinh từng câu theo nhóm nhân vật, ghi tts/{idx}.wav và trường tts. Adapter lấy từ options.tts.adapter. Lớp thời lượng: none, regenerate (mức 1: sinh, đo, sinh lại với hệ số tốc độ; cần adapter có tham số tốc độ), native (mức 2: IndexTTS ép dừng, F5-TTS đặt tổng thời lượng; mức 3: embedding thời lượng, chỉ indextts25_vi), post_stretch (ffmpeg atempo hoặc rubberband, dự phòng cuối). Hệ số duration_factor (0.5–2.0, lớn hơn 1 là dài hơn, theo quy ước IndexTTS) không do người dùng đặt trên web; khâu tts quy đổi speed = 1 / duration_factor trước khi truyền cho adapter. Tổng speed × post_stretch × atempo của một câu không vượt max_total_speedup 1.3. Độ dài câu luôn đo bằng speech_span(path, top_db=40) sau khi cắt lặng đầu và cuối. Bỏ qua câu có tts_hash không đổi. Lỗi sinh giọng không thuộc nhóm khác báo TTS_FAILED. Lệnh synthesize và preview cho tác vụ lẻ. Mock sinh âm thanh đúng thời lượng. | GPU |
| dubcore.mix | ffmpeg filter_complex: atempo, adelay, amix, sidechaincompress, loudnorm | Áp atempo = min(max_atempo, max(1.0, duration / target_duration)), đồng thời giữ tổng speed × post_stretch × atempo của câu không vượt max_total_speedup 1.3. Câu vẫn dài hơn khe thì gắn flag too_long để khâu dịch rút gọn khi chạy lại. Đệm lặng khi câu ngắn hơn khe, trộn chồng các câu nói chồng nhau, ducking nhạc nền theo ducking_db, chuẩn hoá độ to bản mix về -16 LUFS (mục tiêu đặt trong mục mix của configs/pipeline.yaml), copy luồng hình, xuất output/r{run_no}/dubbed.mp4 và vi_audio.wav, ghi dòng outputs kèm tts_adapter. burn_subtitles là true thì đốt phụ đề vào hình (phải mã hoá lại video). | CPU |
| Benchmark và đánh giá | dubcore.bench: python -m dubcore.bench run\|score\|report --suite <tên> --presets <a,b,c>; jiwer, pyannote.metrics, sacrebleu, unbabel-comet, UTMOS, speaker embedding (WavLM hoặc ECAPA), PhoWhisper cho CER tiếng Việt; script python -m app.eval.build_mos_set | Chạy cùng bộ test 3–5 clip ở /data/eval/bench/{suite}/ cho mọi adapter, ghi kết quả vào /data/eval/runs/{run_id}/ và bảng baseline cuối GĐ1. Metric độ to đọc mục tiêu -16 LUFS từ cấu hình mix. Ghi utmos, speaker_similarity, cer_vi vào job_metrics theo (job_id, run_no) kèm tts_adapter. Khâu dịch thêm hai metric xưng hô: độ đúng người nghe (addressee accuracy trên bộ test có nhãn người nghe gán tay) và tỉ lệ câu dùng đúng xưng hô theo ma trận (term adherence). Mỗi checkpoint indextts25_vi được đăng ký thành adapter và chạy benchmark tự động. MOS: tạo bộ bằng script với khoá hệ thống dạng <adapter>_m<mức>, chép audio sang /data/eval/mos/{set_id}/, trang chấm ghi mos_sessions (kèm response_code) và mos_ratings. | GPU và CPU, ngoài luồng job |
| PostgreSQL | PostgreSQL 16, volume riêng | Nguồn đúng cho web với 23 bảng: jobs, job_stages, segments, speakers, job_address_matrix, voices, outputs, tasks, job_events, job_metrics, mos_sets, mos_items, mos_sessions, mos_ratings, users, login_attempts, auth_tokens, credit_ledger, credit_holds, credit_packs, pricing_settings, orders, admin_audit_log; payment_events chỉ tạo khi làm could. Khoá hàng khi đổi trạng thái job và khi đổi số dư (thứ tự khoá cố định jobs rồi users). Role ứng dụng dub_app chỉ có SELECT, INSERT trên credit_ledger, admin_audit_log, pricing_settings, cộng trigger chặn UPDATE và DELETE. Migration chia ba đợt: GĐ1 tạo users, login_attempts, job_address_matrix và owner_id cho jobs, voices, tasks; GĐ2 tạo credit_ledger, credit_holds, credit_packs, orders (kèm invoice_no), admin_audit_log và jobs.billing_kind; GĐ3 tạo pricing_settings (trước đó giá đọc từ configs/billing.yaml) và auth_tokens. | CPU |
| Kho file /data | Ổ đĩa cục bộ bind mount vào api và worker | Lưu thư mục job, voices, eval/mos, eval/bench, eval/runs, samples và models theo cấu trúc chốt. Model tải trước bằng scripts/fetch_models.py vào /data/models, sha256 ghi vào models.lock.yaml; adapter chỉ nhận đường dẫn cục bộ. Ghi file tạm rồi os.replace. Đường dẫn luôn suy từ ID, không nhận từ client. | Đĩa máy chủ |
| Script tài khoản và credit | python -m app.users.create \| set_password \| totp, python -m app.billing.reconcile --check\|--fix, scripts/seed_samples.py | python -m app.users.create --email --role admin\|user (cách duy nhất tạo admin), app.users.set_password, app.users.totp, app.billing.reconcile --check\|--fix; scripts/seed_samples.py ghi qua CreditService với thời gian lùi. reconcile chạy lúc worker khởi động, trong CI và sau seed. | CPU (máy chủ) |
| Chế độ zip theo lô (Colab/Kaggle) | Zip thư mục job + notebook chạy dubcore.run | Khi không có GPU tại chỗ: GET /internal/jobs/{job_id}/bundle lấy zip, notebook dựng venv của adapter cần dùng bằng uv rồi chạy các khâu GPU, POST /internal/jobs/{job_id}/results gửi kết quả về để API nhập và đi tiếp. | GPU của Colab hoặc Kaggle |

### Một job đi qua hệ thống

1. Đăng nhập (trình duyệt, API): người dùng nhập email và mật khẩu ở /login, web gọi POST /api/v1/auth/login. API trả 200 kèm thông tin tài khoản, số dư credit và cookie session HttpOnly, SameSite=Lax: hạn 7 ngày khi bật Ghi nhớ tôi trên máy này trong 7 ngày (remember_me), không thì cookie phiên. Web và API cùng origin nên EventSource, thẻ video và audio tự gửi cookie. Script dùng header X-API-Key. Chi tiết ở bước tài khoản và credit cuối danh sách.
2. Tải lên (trình duyệt, Nginx): nút Lồng tiếng video mới ở Trang chủ hoặc nút + ở Dự án của tôi mở /jobs/new (Tải lên và xử lý). Form Chọn video và cách lồng tiếng có chọn video (MP4, MKV, MOV, WEBM · tối đa 10 phút và 500 MB), Ngôn ngữ trong video (Tự nhận biết, Tiếng Anh, Tiếng Trung) và Ngôn ngữ lồng tiếng (chỉ Tiếng Việt); không chọn giọng, không có dòng chi phí. Chọn file thì trình duyệt kiểm ngay đuôi file và dung lượng; file sai được báo tại chỗ, ví dụ trailer.avi (90,4 MB), và chưa có gì được gửi đi. Bấm gửi thì trang gửi POST /api/v1/jobs dạng multipart gồm file và options theo schema tuỳ chọn chung; web chỉ gửi source_lang và expected_credits (tính từ độ dài video), các trường bỏ trống như options.tts.adapter (indextts2_vi) và options.translation.adapter (qwen25_hf) lấy mặc định từ configs/pipeline.yaml, còn CLI và script vẫn đặt được. Trang gửi bằng XHR, mục Tải video lên hiện phần trăm; chỉ huỷ được (Huỷ tải lên) khi chưa gửi xong file. Nginx cho body tới 520m và chuyển thẳng luồng upload tới API.
3. Kiểm tra (API): API kiểm tra QUEUE_FULL (đã có 5 job queued và running toàn hệ thống, hoặc 2 của tài khoản này) và DISK_FULL trước, rồi ghi file vào /data/jobs/job_7k2m9qxa/input/source.mp4.part, đổi tên khi nhận xong và chạy ffprobe. Lỗi trả theo định dạng chung: 413 FILE_TOO_LARGE, 415 UNSUPPORTED_MEDIA_TYPE, 422 MEDIA_TOO_LONG (quá 600 giây), 422 MEDIA_PROBE_FAILED (details.reason là no_audio_stream hoặc unreadable), 422 INVALID_OPTIONS (kể cả adapter không có hoặc chưa cài, mức thời lượng adapter không hỗ trợ), 429 QUEUE_FULL, 507 DISK_FULL. Trang Tải lên và xử lý đổi mọi lỗi thành lời dễ hiểu, không hiện mã lỗi.
4. Tạo job (API, PostgreSQL, Redis): trong một transaction, API tính giá và giữ tạm credit (thiếu thì 402 INSUFFICIENT_CREDITS, không tạo job), tạo dòng jobs (status queued, run_no 1, title phim_mau_01, owner_id của người gọi, options đã điền adapter mặc định), 7 dòng job_stages ở pending và ghi job.json ban đầu với speakers và segments rỗng. API XADD sự kiện job.status vào events:job_7k2m9qxa, gọi advance_job rồi trả 201 kèm Location: /api/v1/jobs/job_7k2m9qxa. Cùng trang đổi URL thành /jobs/job_7k2m9qxa (Tiến độ) và hiện tracker 5 mục: Tải video lên, Tách lời khỏi nhạc nền, Nhận dạng lời thoại, Nhận ra nhân vật, Thông tin nhân vật. Thiếu credit thì trang báo bằng lời kèm nút Nạp thêm credit.
5. Xếp lượt (orchestrator): advance_job khoá hàng bằng SELECT ... FOR UPDATE. Nếu không có job nào running, nó lấy job queued có created_at nhỏ nhất, đẩy khâu pending đầu tiên vào hàng đợi đúng loại (extract vào cpu), chuyển job sang running và phát job.status. Job khác giữ queued, queue_position tính theo created_at, đánh số từ 1.
6. Theo dõi (trình duyệt, API, Redis): trang /jobs/job_7k2m9qxa mở EventSource tới GET /api/v1/jobs/job_7k2m9qxa/events. Lần đầu, API gửi một sự kiện job.status chứa ảnh chụp job và 7 khâu, rồi đọc tiếp stream bằng XREAD BLOCK. Khi kết nối lại, trình duyệt gửi Last-Event-ID và API gửi bù bằng XRANGE từ id đó. Mỗi 15 giây có ping. SSE lỗi liên tục thì web hỏi GET /api/v1/jobs/job_7k2m9qxa mỗi 3 giây.
7. Khung chung của mỗi khâu (worker, runner): task run_stage(job_id, stage, attempt) chỉ chạy khi khâu còn pending, attempt khớp DB và job không có cancel_requested. Runner đặt khâu running, phát stage.started, xuất DB ra job.json nếu data_version > json_version, hỏi registry adapter của khâu (tts và translate theo options của job, khâu khác theo configs/pipeline.yaml), rồi gọi tiến trình con /opt/venvs/<adapter>/bin/python -m dubcore.run <stage> --job-dir /data/jobs/job_7k2m9qxa --profile gpu12. Trong tiến trình con, mọi print của thư viện chuyển sang stderr và vào logs/{stage}.log; tiến độ đi trên kênh riêng (fd đã dup) dạng JSON. Runner cập nhật progress của khâu và của job theo trọng số, phát stage.progress tối đa 2 lần mỗi giây, ghi heartbeat mỗi 10 giây. Tiến trình thoát mã 0 thì runner kiểm job.json theo schemas/job.schema.json, nhập vào PostgreSQL, ghi adapter, elapsed_sec và gpu_peak_mb, đặt khâu done, phát stage.completed rồi gọi advance_job.
8. extract (worker-cpu): ffmpeg tạo audio/source_16k.wav, audio/source_44k.wav và audio/thumbnail.jpg lấy ở giây thứ 5. API cập nhật duration và has_video.
9. separate (worker-gpu): adapter htdemucs tách hai stem stems/vocals.wav và stems/bgm.wav. job.json ghi background là stems/bgm.wav.
10. asr (worker-gpu): faster-whisper large-v3 (batch 8, int8_float16) nhận dạng, giải phóng model rồi mới nạp model căn mốc của WhisperX. source_lang là auto thì ghi detected_lang và detected_lang_prob khi khâu xong; ngôn ngữ khác en và zh thì khâu failed với LANGUAGE_NOT_SUPPORTED, web gợi ý chọn ngôn ngữ thủ công rồi rerun. Không ra câu nào (ví dụ video chỉ có nhạc) thì failed với NO_SPEECH_DETECTED. Ví dụ câu idx 12 từ 83.42 đến 86.10: 你怎么现在才来？
11. diarize (worker-gpu): pyannote 3.1 gán nhân vật cho từng câu: seg_00012 thuộc spk_0, seg_00013 (86.40 đến 88.95) thuộc spk_1. Mỗi nhân vật được cắt mẫu 5 đến 10 giây từ câu của chính mình, không chồng lời người khác, ghi vào refs/SPK_0.wav và refs/SPK_1.wav. Mỗi speaker có name bằng label và voice_mode theo options.tts.default_voice (mặc định clone). Khi diarize.enabled là false, khâu vẫn chạy ở chế độ một người: gán SPK_0 cho mọi câu, cắt refs/SPK_0.wav, trạng thái done.
12. Dừng chờ nhân vật (orchestrator): diarize done nên advance_job đặt job awaiting_speakers, phát job.status và không đẩy task nào. Job này không còn tính vào QUEUE_FULL, pipeline chuyển sang job queued kế tiếp. Tracker báo Thông tin nhân vật: Sẵn sàng và trang tự chuyển sang /jobs/job_7k2m9qxa/speakers sau 1,5 giây.
13. Thông tin nhân vật (trình duyệt, API): người dùng đặt tên (PATCH /api/v1/jobs/job_7k2m9qxa/speakers/spk_0 với name Lão Trương), chọn Giọng Việt cho từng nhân vật (clone, clone_per_line hoặc voice) và nghe thử. Bấm Tiếp tục thì web gọi POST /api/v1/jobs/job_7k2m9qxa/speakers/confirm: lưu tên và giọng mọi nhân vật, trả 202 kèm task address_suggest. Job không ở awaiting_speakers thì 409; còn nhân vật chưa có giọng thì 422 SPEAKER_VOICE_MISSING. Hộp Đang chuẩn bị ma trận xưng hô theo dõi task qua task.updated.
14. address_suggest (worker-gpu, hàng đợi gpu_interactive): runner gọi /opt/venvs/qwen25_hf/bin/python -m dubcore.run address_suggest --job-dir /data/jobs/job_7k2m9qxa. Tiến trình con nạp Qwen2.5-7B (adapter dịch hiện hành), đọc lời gốc có nhãn người nói, ghi segments[].addressee (seg_00012 có addressee SPK_1), speakers[].relation {age_group, gender, role} (Lão Trương: Nam · lớn tuổi), từ gọi gợi ý cho từng cặp và từ tự xưng (mặc định tôi) vào address_matrix của job.json rồi thoát. API nhập vào job_address_matrix với status ready, phát address_matrix.updated; web mở /jobs/job_7k2m9qxa/address.
15. Ma trận xưng hô (trình duyệt, API): GET /api/v1/jobs/job_7k2m9qxa/address-matrix trả version, speakers, self_terms và cells, ví dụ SPK_0 gọi SPK_1 là anh (31 câu), SPK_1 gọi SPK_0 là ông (38 câu); cặp có 0 câu hiện ô —. Người dùng sửa ô hay từ tự xưng bằng PUT kèm version (lệch thì 409 VERSION_CONFLICT). Bấm Tiếp tục thì web gọi POST /api/v1/jobs/job_7k2m9qxa/address-matrix/approve, API trả 202 với next_stage translate, job về queued và chờ tới lượt như bước 5. Hộp Đang dịch phụ đề theo dõi khâu translate qua SSE.
16. translate (worker-gpu): runner xuất ma trận đã duyệt ra address_matrix của job.json. Adapter qwen25_hf (Qwen2.5-7B-Instruct NF4) dịch theo lô 8 câu (4 khi hạ bậc), mỗi lô có ngữ cảnh 3 câu trước và sau cùng glossary và tên nhân vật; mỗi câu kèm người nói, người nghe, từ gọi và từ tự xưng của cặp; ghi job.json sau mỗi lô. Backend tính vi_max_chars = round(duration × max_chars_per_second); câu 12 dài 2.68 giây nên được 46 ký tự. Kết quả: Sao giờ anh mới tới? (Lão Trương nói với Nhân vật 2, từ gọi anh). Câu vượt ngân sách được yêu cầu rút gọn tối đa 2 lần, vẫn dài thì giữ bản ngắn nhất để web báo đỏ. Cuối khâu có hậu kiểm áp xưng hô: câu không dùng đúng từ của ma trận bị gắn flag address_mismatch, rồi kiểm độ dài.
17. Dừng để duyệt (orchestrator): translate done nên advance_job luôn đặt job awaiting_review, phát job.status và không đẩy task nào. Job này không còn tính vào QUEUE_FULL, pipeline chuyển sang job queued kế tiếp.
18. Sửa trên web (API): người dùng sửa lời tiếng Việt bằng PATCH /api/v1/jobs/job_7k2m9qxa/segments/seg_00012 chỉ gồm vi và version (lệch thì 409 VERSION_CONFLICT); câu gốc, mốc thời gian và nhân vật của câu chỉ để đọc. Đặt tên hay gán giọng bằng PATCH /api/v1/jobs/job_7k2m9qxa/speakers/spk_0; voice_mode voice với voice_id null được nhận và nghĩa là chưa chọn giọng. API chỉ ghi PostgreSQL, tăng data_version và version, đặt tts_stale khi vi đổi, rồi phát segment.updated; sửa nhân vật thì phát speaker.updated. Dịch giúp (retranslate, theo ma trận), Rút gọn giúp tôi (shorten, một câu hoặc nhiều câu qua POST /segments/shorten với segment_ids, miễn phí) hay tạo giọng mới (synthesize) cho một câu trả 202 kèm task_id; task chạy ở hàng đợi gpu_interactive và báo trạng thái bằng task.updated. Câu có flag address_mismatch hiện Cần kiểm tra.
19. Duyệt (API, orchestrator): nút Tiếp tục ở cuối thanh hành trình của trang Duyệt phụ đề gọi POST /api/v1/jobs/job_7k2m9qxa/approve, không kèm note. Còn task lẻ queued hoặc running thì 409 TASK_ALREADY_PENDING. Còn câu thiếu bản dịch, mốc sai hoặc nhân vật chưa có giọng (voice_mode voice mà voice_id null) thì 422 REVIEW_INCOMPLETE với details gồm segments_missing_vi, segments_bad_time, speakers_without_voice. Hợp lệ thì API trả 202 với status queued và next_stage tts; job chờ tới lượt như bước 5. Hộp Đang lồng tiếng theo dõi tts và mix qua SSE, không qua trang Tiến độ.
20. tts (worker-gpu): runner xuất DB ra job.json rồi gọi python của venv adapter ghi ở options.tts.adapter (mặc định indextts2_vi trong configs/pipeline.yaml, đổi sang indextts25_vi khi checkpoint fine-tune qua đánh giá). Nhân vật clone dùng refs/SPK_n.wav; nhân vật voice đọc thẳng /data/voices/{voice_id}.wav qua cfg.paths.voices_dir, không chép vào refs/. Lớp thời lượng chạy theo tts.duration_mode (mặc định 2: IndexTTS ép dừng khi giải mã, F5-TTS đặt tổng thời lượng). Ở mức 1, duration_factor được quy đổi speed = 1 / duration_factor rồi truyền cho adapter. Độ dài câu đo bằng speech_span(path, top_db=40). Câu không stale và có tts_hash không đổi được bỏ qua; job.json được ghi sau mỗi 10 câu. Câu 12 ghi tts/12.wav với duration 2.61, target_duration 2.68. Tiến độ báo theo câu, ví dụ câu 34/120. Lỗi riêng của adapter được ánh xạ về mã khâu (lỗi sinh giọng chung là TTS_FAILED), mã gốc giữ trong error.details.adapter_code.
21. mix (worker-cpu): atempo = min(max_atempo, max(1.0, duration / target_duration)) và tổng speed × post_stretch × atempo không vượt max_total_speedup 1.3; câu 12 có 2.61 / 2.68 < 1 nên atempo là 1.0 và phần còn lại của khe được đệm lặng. Câu vẫn dài hơn khe thì gắn flag too_long. Các câu nói chồng nhau được trộn chồng bằng amix. Nhạc nền stems/bgm.wav được hạ 12 dB khi có giọng Việt (ducking_db = -12). Bản mix được chuẩn hoá về -16 LUFS. Luồng hình được copy nguyên. Kết quả ghi vào output/r1/dubbed.mp4 và output/r1/vi_audio.wav, kèm hai dòng outputs kind video và dubbed_audio có tts_adapter indextts2_vi. Runner ghi phần thời gian và sai lệch thời lượng vào job_metrics (job_id, run_no 1) kèm tts_adapter.
22. Hoàn tất (orchestrator): advance_job đặt job completed, progress 1, finished_at, outputs_stale false, chốt khoản giữ credit trong cùng transaction, phát job.status và credit.updated, rồi chuyển lượt cho job queued kế tiếp. Hộp Đang lồng tiếng tự mở /jobs/job_7k2m9qxa/result (Xem và tải về).
23. Tải về (API): GET /api/v1/jobs/job_7k2m9qxa/outputs liệt kê kind, run_no, size, url, tts_adapter và outputs_stale. GET /api/v1/jobs/job_7k2m9qxa/outputs/video?run_no=1 trả file có hỗ trợ Range để tua, Content-Disposition đặt tên phim_mau_01_vi.mp4. Web chỉ tải video MP4; không có tải phụ đề hay ZIP trên web.
24. Sửa sau khi xong và so sánh TTS (API, orchestrator): sửa câu làm tts_stale và outputs_stale thành true. POST /api/v1/jobs/job_7k2m9qxa/rerun với from_stage tts và only_stale true trả 202 kèm reset_stages, stale_segments, queue_position; run_no tăng lên 2, tts giữ các file cũ và chỉ sinh lại câu stale, mix ghi output/r2/. Muốn so sánh TTS khác thì rerun với from_stage tts và options.tts.adapter là f5tts_vi: adapter nằm trong tts_hash nên mọi câu được sinh lại, tts/{idx}.wav bị ghi đè, mix ghi output/r3/ với tts_adapter f5tts_vi. output/r1/ và output/r2/ vẫn còn để nghe so sánh tới khi dọn dẹp; so sánh làm từ CLI và benchmark, web không có chọn bản. Trên web, Lồng lại bằng giọng khác và Lồng tiếp cũng dùng rerun.
25. Sửa ma trận sau khi đã dịch (API, worker): job ở awaiting_review hoặc completed vẫn mở được trang Ma trận xưng hô. PUT address-matrix đánh dấu vi_stale cho các câu thuộc cặp bị đổi và trả stale_segments. Approve lúc này trả 202 kèm tasks retranslate cho câu stale, chạy ở gpu_interactive; câu người dùng đã sửa tay (vi_edited) không bị ghi đè, chỉ gắn Cần kiểm tra. Miễn phí.
26. Huỷ (API, runner): POST /api/v1/jobs/job_7k2m9qxa/cancel. Job queued, awaiting_speakers hoặc awaiting_review trả 200 và chuyển cancelled ngay; job queued được gỡ khỏi hàng đợi. Job running trả 202 cancel_requested; runner kiểm cờ mỗi giây, gửi SIGTERM, sau 3 giây gửi SIGKILL, nên tiến trình con dừng trong tối đa 5 giây; khâu dở về pending, orchestrator đặt cancelled, hoàn khoản giữ credit trong cùng transaction và phát job.status cùng credit.updated. Job completed, failed hoặc cancelled trả 409 JOB_NOT_CANCELLABLE.
27. Lỗi (runner, orchestrator): gặp OOM thì runner hạ cấu hình 1 bậc và chạy lại khâu một lần. Vẫn lỗi, hoặc gặp lỗi không thử lại được, thì khâu failed, jobs.error ghi code như GPU_OUT_OF_MEMORY hoặc TTS_FAILED (mã adapter nằm trong details.adapter_code), phát stage.failed và job.status; khoản giữ credit của lượt đó được hoàn và phát credit.updated. Rerun với from_stage null chạy tiếp từ khâu lỗi và xoá error cũ.
28. Tài khoản và credit, đăng nhập (trình duyệt, API): POST /auth/login với minhanh@example.com, API đọc users, so argon2id, kiểm status và role (admin thì 403 FORBIDDEN), đặt cookie session 7 ngày chứa usr_4k8m2q7x và session_version. Cookie 7 ngày khi remember_me true, không thì cookie phiên. Sai thì chờ 1 giây, ghi login_attempts, trả 401 INVALID_CREDENTIALS với câu chung Email hoặc mật khẩu chưa đúng; sai 3 lần liên tiếp thì 429 RATE_LIMITED kèm retry_after (tạm dừng 1 phút). Quản trị viên dùng POST /admin/auth/login kèm mã TOTP 6 số, cùng quy tắc khoá tạm, nhận admin_session 8 giờ SameSite=Strict, ghi audit admin.login.
29. Tài khoản và credit, tạo video có tính phí (API, PostgreSQL): Minh Anh (12 credit) gửi POST /jobs với phim_mau_01.mp4 và expected_credits 6. API ffprobe (312.48 giây), mở transaction: kiểm hàng đợi 5 toàn hệ thống và 2 mỗi tài khoản, quote ra 6 credit kind dub, khoá users FOR UPDATE, tạo credit_holds held và dòng hold −6 (balance_after 6), tạo job queued với billing_kind dub, commit, đẩy Celery, trả 201 kèm billing. Thiếu credit thì rollback, 402 INSUFFICIENT_CREDITS, không có job.
30. Tài khoản và credit, kết thúc job (orchestrator, CreditService): runner xong mix, orchestrator khoá jobs, đặt completed, settle_for_job ghi charge 0 và hold thành charged, commit, XADD credit.updated. Nếu khâu tts lỗi TTS_FAILED (trailer_moi, hld_9p3x7k2m), orchestrator đặt failed, ghi release +5, số dư 19 thành 24, web hiện 5 credit đã được hoàn lại (video 4:48). Huỷ đi cùng đường với settled_reason cancelled.
31. Tài khoản và credit, mua gói (trình duyệt, API): POST /billing/orders tạo ord_3x7m2k9q pending (Gói Phổ biến, 100 credit, 279.000đ, hết hạn 15:05:10); người dùng bấm Tôi đã thanh toán, POST /billing/orders/ord_3x7m2k9q/confirm gọi complete_order: khoá orders, ghi purchase led_8r2t4v6x, số dư 12 thành 112, cấp hoá đơn HĐ-10507, provider_ref SIM-3X7M2K9Q; response có balance_after 112 để web cập nhật chip.
32. Tài khoản và credit, thao tác quản trị (khu quản trị, API): quản trị viên mở /admin/users/usr_2b7q4c9k (Trần Quốc Bảo, 112 credit), qua bước Xem lại trước khi lưu, gửi POST /admin/users/usr_2b7q4c9k/credits với Idempotency-Key, amount 10 (tối đa 500 mỗi lần) và lý do 'Bù video phong_su_bien lỗi máy' (tối thiểu 10 ký tự). require_admin kiểm admin_session, CreditService.adjust khoá users, ghi adjust (112 thành 122) với khoá adjust:<key>, audit ghi credit.adjust cùng transaction. Bấm lại cùng khoá nhận Idempotent-Replayed: true.

### Trạng thái job

queuedrunningawaiting_speakersawaiting_reviewcompletedfailedcancelledkhâu: pendingkhâu: runningkhâu: donekhâu: failedkhâu: skippedtask: queued, running, done, failed

| Trạng thái | Ý nghĩa |
|---|---|
| queued | Job vừa tạo, vừa được approve (ma trận xưng hô hoặc phụ đề) hoặc rerun, đang chờ tới lượt dùng pipeline. queue_position là thứ tự created_at trong các job queued và running, đánh số từ 1. Tính vào giới hạn 5 job của QUEUE_FULL. Sửa segment, speaker trả 409 JOB_NOT_REVIEWABLE; rerun, approve, DELETE trả 409 JOB_BUSY. |
| running | Job đang giữ pipeline, mỗi lúc chỉ có một job như vậy. current_stage là khâu đang chạy hoặc vừa được đẩy vào hàng đợi. progress từ 0 đến 1 theo trọng số khâu. Chặn sửa giống queued. |
| awaiting_speakers | diarize xong. Không có task nào của job trong hàng đợi, không tính vào QUEUE_FULL. Người dùng làm Thông tin nhân vật (speakers/confirm chạy address_suggest) và Ma trận xưng hô, rồi address-matrix/approve, rerun hoặc cancel. Chưa sửa được segment. |
| awaiting_review | translate xong (luôn luôn). Không có task nào của job trong hàng đợi, không tính vào QUEUE_FULL. Người dùng sửa câu, nhân vật, giọng, ma trận xưng hô, chạy tác vụ lẻ, rồi approve, rerun hoặc cancel. |
| completed | mix xong, đã có output/r{run_no}/. Vẫn sửa được; sửa thì tts_stale và outputs_stale thành true, người dùng rerun từ tts để ra lượt mới, có thể đổi options.tts.adapter để so sánh TTS khác. |
| failed | Một khâu lỗi. jobs.error có code, message, details giống error của khâu đó (lỗi do adapter thì details.adapter_code giữ mã gốc). Khâu done được giữ; rerun với from_stage null chạy tiếp từ khâu lỗi. |
| cancelled | Người dùng đã huỷ. Khâu dở về pending, file đã tạo được giữ. Vẫn sửa và rerun được. |
| khâu: pending | Chưa chạy, bị rerun đặt lại, hoặc bị huỷ hay mất worker giữa chừng. |
| khâu: running | Tiến trình con đang chạy bằng python của venv adapter; heartbeat_at cập nhật mỗi 10 giây. |
| khâu: done | Tiến trình con thoát mã 0, job.json hợp lệ theo schema và đã nhập vào PostgreSQL; job_stages.adapter ghi adapter đã chạy. |
| khâu: failed | Khâu lỗi với một trong các mã GPU_OUT_OF_MEMORY, MODEL_LOAD_FAILED, NO_SPEECH_DETECTED, LANGUAGE_NOT_SUPPORTED, WORKER_LOST, STAGE_TIMEOUT, FFMPEG_FAILED, TTS_FAILED. Mã riêng của adapter (REF_TEXT_REQUIRED, INVALID_ADAPTER_PARAMS, ADAPTER_NOT_FOUND, EMPTY_AUDIO...) được runner ánh xạ về một trong các mã này và giữ trong error.details.adapter_code. |
| khâu: skipped | Chỉ dùng cho asr và translate khi job tạo bằng import: asr skipped khi mọi câu trong file có text, translate skipped khi mọi câu có vi. diarize luôn chạy: diarize.enabled là false thì chạy chế độ một người và kết thúc ở done. |
| task: queued, running, done, failed | Trạng thái của tác vụ lẻ trong bảng tasks (retranslate, shorten, address_suggest, synthesize, preview), báo qua sự kiện task.updated và GET /api/v1/tasks/{task_id}. |

| Từ | Sang | Khi nào |
|---|---|---|
| (chưa có) | queued | POST /api/v1/jobs hoặc POST /api/v1/jobs/import hợp lệ: đã lưu file, tạo 7 khâu pending, điền adapter mặc định vào options nếu thiếu, ghi job.json, trả 201 kèm Location. Với job import, asr skipped khi mọi câu trong file có text, translate skipped khi mọi câu có vi. |
| queued | running | advance_job thấy không có job nào running và job này có created_at nhỏ nhất trong các job queued: đẩy khâu pending đầu tiên vào hàng đợi cpu hoặc gpu, phát job.status. |
| running | awaiting_speakers | diarize done. Không đẩy task nào, pipeline chuyển sang job queued kế tiếp. Cũng là điểm dừng khi rerun với from_stage đứng trước hoặc bằng diarize. |
| awaiting_speakers | queued | POST address-matrix/approve hợp lệ (202, next_stage translate): đã speakers/confirm, address_suggest xong và ma trận ở status ready. Hoặc POST rerun với from_stage đứng trước hoặc bằng diarize (202). |
| running | awaiting_review | translate done, luôn luôn. Không đẩy task nào, pipeline chuyển sang job queued kế tiếp. |
| awaiting_review | queued | POST approve hợp lệ (202, next_stage tts), hoặc POST rerun với from_stage đứng trước hoặc bằng translate (202); from_stage đứng trước hoặc bằng diarize thì job dừng lại ở awaiting_speakers sau diarize. Muốn đi tiếp tới tts từ trạng thái này thì dùng approve. Approve khi job không ở awaiting_review và không bận (completed, failed, cancelled) trả 422 INVALID_OPTIONS với details.field là status. |
| running | completed | mix done: đã có output/r{run_no}/ và dòng outputs có tts_adapter, outputs_stale đặt false. |
| running | failed | Một khâu lỗi: OOM vẫn xảy ra sau khi hạ cấu hình 1 bậc (GPU_OUT_OF_MEMORY), lỗi không thử lại được (NO_SPEECH_DETECTED, LANGUAGE_NOT_SUPPORTED, MODEL_LOAD_FAILED, FFMPEG_FAILED, STAGE_TIMEOUT, TTS_FAILED), hoặc mất heartbeat lần thứ hai (WORKER_LOST). jobs.error lấy theo lỗi của khâu. |
| failed / completed / cancelled | queued | POST rerun (202). from_stage null thì chạy từ khâu failed hoặc pending đầu tiên. Khâu from_stage và các khâu sau về pending, xoá jobs.error và error của các khâu, run_no tăng 1, options gửi kèm được gộp sâu vào options cũ (ví dụ options.tts.adapter đổi sang f5tts_vi). from_stage đứng trước hoặc bằng diarize thì job dừng lại ở awaiting_speakers; from_stage translate cần ma trận đã duyệt, chưa có thì job dừng ở awaiting_speakers thay vì dịch. Rerun từ tts không xoá tts/*.wav, chỉ sinh lại câu tts_stale là true hoặc tts_hash khác; đổi adapter TTS làm mọi tts_hash khác nên mọi câu được sinh lại. only_stale chỉ hợp lệ khi from_stage là tts. Còn task lẻ queued hoặc running thì 409 TASK_ALREADY_PENDING. |
| queued | cancelled | POST cancel trả 200: gỡ job khỏi hàng đợi (revoke task nếu đã đẩy), các khâu giữ pending. |
| awaiting_speakers / awaiting_review | cancelled | POST cancel trả 200. |
| running | cancelled | POST cancel trả 202 cancel_requested. Runner kiểm cờ mỗi giây, gửi SIGTERM, sau 3 giây gửi SIGKILL (dừng trong tối đa 5 giây), khâu dở về pending, orchestrator đặt cancelled và phát job.status. Trong lúc chờ, rerun, approve, DELETE trả 409 JOB_BUSY. |
| khâu: pending | khâu: running | Worker nhận task, khâu còn pending, attempt trong task khớp DB và job không có cancel_requested. |
| khâu: pending | khâu: skipped | Chỉ asr và translate của job import: asr khi mọi câu trong file có text, translate khi mọi câu có vi. |
| khâu: running | khâu: done | Tiến trình con thoát mã 0, job.json hợp lệ theo job.schema.json, đã nhập vào PostgreSQL. |
| khâu: running | khâu: pending | Job bị huỷ; OOM lần đầu (chạy lại ngay với cấu hình hạ 1 bậc); hoặc reconcile khi worker khởi động thấy heartbeat cũ hơn 30 giây lần đầu (đẩy lại, attempt tăng 1). |
| khâu: running | khâu: failed | Lỗi không thử lại được (kể cả lỗi adapter đã ánh xạ về TTS_FAILED hay MODEL_LOAD_FAILED), OOM lần thứ hai, hoặc mất heartbeat lần thứ hai. |
| khâu: done / failed | khâu: pending | Rerun với from_stage đứng trước hoặc bằng khâu này. |
| task: (chưa có) | task: queued | POST retranslate, shorten, synthesize, /tts/preview hoặc speakers/confirm (tạo address_suggest) trả 202 kèm task_id và queue_position (đánh số từ 1). Worker GPU offline thì 503 GPU_UNAVAILABLE và không tạo task. |
| task: queued | task: running | Worker GPU lấy task từ gpu_interactive sau khi khâu đang chạy (nếu có) xong; phát task.updated; hộp Đang chuẩn bị ma trận xưng hô chạy thanh % với address_suggest; trang Duyệt phụ đề hiện 'Đang dịch câu này' với retranslate và shorten, còn với synthesize thì nút nghe thử quay vòng cho tới khi có giọng mới. |
| task: running | task: done / failed | Tiến trình con ghi kết quả hoặc lỗi; synthesize, retranslate và shorten cập nhật segment và phát thêm segment.updated; address_suggest ghi segments.addressee, speakers.relation, job_address_matrix (status ready) và phát address_matrix.updated. |

### Cơ sở dữ liệu

##### ▸ jobsChỉ orchestrator đổi status, trong transaction có SELECT ... FOR UPDATE. Index (status, created_at) cho xếp lượt và QUEUE_FULL (đếm status queued và running, tối đa 5). progress bằng tổng trọng số các khâu done hoặc skipped cộng trọng số khâu đang chạy nhân progress của khâu; trọng số extract 0.03, separate 0.12, asr 0.20, diarize 0.10, translate 0.15, tts 0.30, mix 0.10. Khi tạo job, API điền options.tts.adapter và options.translation.adapter từ configs/pipeline.yaml nếu thiếu, nên options luôn ghi adapter thật đã chọn. Rerun gộp sâu options mới (ví dụ đổi options.tts.adapter), xoá error và tăng run_no. Không cần cột ghi thời điểm duyệt: job chỉ dừng ở awaiting_speakers và awaiting_review, thời điểm duyệt ma trận ghi ở job_address_matrix.approved_at. Migration của GĐ1 gán job cũ cho tài khoản hệ thống usr_00000001; migration của GĐ2 đặt billing_kind exempt cho mọi job tạo trước khi bật sổ credit. Job mẫu (is_sample) chuyển cho Minh Anh khi seed. Không thêm cột khoá giữ: tra credit_holds theo job_id.

id TEXT PK: 'job_' + 8 ký tự base32 thường, ví dụ job_7k2m9qxa title TEXT NOT NULL: mặc định là tên file gốc bỏ đuôi, ví dụ phim_mau_01 status TEXT NOT NULL CHECK (queued, running, awaiting_speakers, awaiting_review, completed, failed, cancelled) current_stage TEXT NULL CHECK (extract, separate, asr, diarize, translate, tts, mix) source_lang TEXT NOT NULL CHECK (auto, en, zh) detected_lang TEXT NULL: không CHECK, lưu cả mã ngoài en, zh để báo LANGUAGE_NOT_SUPPORTED detected_lang_prob FLOAT8 NULL: ví dụ 0.97 options JSONB NOT NULL: schema tuỳ chọn chung (source_lang, diarize, translation gồm adapter, tts gồm adapter, duration_mode, default_voice, mix); web chỉ gửi source_lang input_filename TEXT NOT NULL: tên file người dùng tải lên input_ext TEXT NOT NULL CHECK (mp4, mkv, mov, webm): file nằm ở input/source.{input_ext} sample_id TEXT NULL: thư mục trong /data/samples/ mà scripts/seed_samples.py dùng để dựng job mẫu, nếu có duration FLOAT8 NULL: độ dài media tính bằng giây, tối đa 600 has_video BOOLEAN NOT NULL DEFAULT true media_info JSONB NULL: width, height, fps, vcodec, acodec, size_bytes progress FLOAT8 NOT NULL DEFAULT 0: từ 0 đến 1 error JSONB NULL: code, message, details (details.adapter_code khi lỗi đến từ adapter) cancel_requested BOOLEAN NOT NULL DEFAULT false data_version INT NOT NULL DEFAULT 0: tăng mỗi lần web sửa segment hoặc speaker json_version INT NOT NULL DEFAULT 0: data_version đã xuất ra job.json run_no INT NOT NULL DEFAULT 1: lượt chạy hiện tại, mix ghi vào output/r{run_no}/ outputs_stale BOOLEAN NOT NULL DEFAULT false is_sample BOOLEAN NOT NULL DEFAULT false: job mẫu, xoá trả 409 SAMPLE_JOB_PROTECTED archived BOOLEAN NOT NULL DEFAULT false: đã dọn sâu (archive) bằng POST /system/cleanup với archive true, sửa và rerun trả 409 JOB_ARCHIVED created_at TIMESTAMPTZ NOT NULL DEFAULT now() started_at TIMESTAMPTZ NULL finished_at TIMESTAMPTZ NULL updated_at TIMESTAMPTZ NOT NULL owner_id TEXT NOT NULL FK users: chủ video, index (owner_id, created_at) billing_kind TEXT CHECK (dub, new_version, rerender, exempt): cách tính credit của lượt hiện tại

##### ▸ job_stagesLog nằm cố định ở logs/{stage}.log nên không cần cột đường dẫn. adapter, elapsed_sec và gpu_peak_mb dùng cho bảng đo VRAM và thời gian trong GĐ1, bảng baseline, ước lượng thời gian còn lại và báo cáo. skipped chỉ dùng cho asr và translate của job import.

job_id TEXT NOT NULL FK jobs ON DELETE CASCADE stage TEXT NOT NULL CHECK (extract, separate, asr, diarize, translate, tts, mix) PK (job_id, stage) seq SMALLINT NOT NULL: 1 đến 7 status TEXT NOT NULL CHECK (pending, running, done, failed, skipped) queue TEXT NOT NULL CHECK (cpu, gpu) adapter TEXT NULL: tên adapter đã chạy theo registry, ví dụ indextts2_vi hoặc qwen25_hf model TEXT NULL: tên và revision model (sha256 lấy từ models.lock.yaml) profile TEXT NULL: dev, gpu12 hoặc gpu24 config JSONB NULL: cấu hình thực dùng, có degraded true nếu đã hạ bậc celery_task_id TEXT NULL attempt SMALLINT NOT NULL DEFAULT 0: tăng mỗi lần đẩy khâu, chống chạy trùng worker_id TEXT NULL heartbeat_at TIMESTAMPTZ NULL: cập nhật mỗi 10 giây khi running progress FLOAT8 NOT NULL DEFAULT 0 message TEXT NULL: ví dụ 'Đang sinh câu 34/120' started_at TIMESTAMPTZ NULL finished_at TIMESTAMPTZ NULL elapsed_sec FLOAT8 NULL gpu_peak_mb INT NULL: mức dùng toàn GPU đo bằng pynvml trừ mức nền (mỗi lúc chỉ một khâu GPU) metrics JSONB NULL: num_segments, rtf, torch_max_reserved_mb (số dự phòng từ torch.cuda.max_memory_reserved()) error JSONB NULL: code thuộc GPU_OUT_OF_MEMORY, MODEL_LOAD_FAILED, NO_SPEECH_DETECTED, LANGUAGE_NOT_SUPPORTED, WORKER_LOST, STAGE_TIMEOUT, FFMPEG_FAILED, TTS_FAILED; details.adapter_code giữ mã riêng của adapter

##### ▸ segmentsVí dụ (job_7k2m9qxa, 12): 83.42 đến 86.10, SPK_0, text 你怎么现在才来？, vi Sao giờ anh mới tới?, vi_max_chars 46. Không có cột flags: too_long, overlap, low_confidence được lớp API tính lúc trả về, vì overlap phụ thuộc câu kề. Trường xuất ra job.json gồm vi_edited, vi_max_chars, tts_stale (cờ cấp segment), tts.target_duration, tts.duration_mode và tts.hash; version, timing_edited, flags và tts.status chỉ có ở API và CSDL. idx không đánh lại, thứ tự hiển thị theo start_sec. Index (job_id, start_sec). Mỗi lần ghi, từ web hay từ worker, đều tăng version. Web chỉ sửa vi; sửa vi thì đặt tts_stale true, vi_stale false và đặt jobs.outputs_stale true nếu job đã completed. Trường xuất ra job.json còn có addressee và translation.stale (vi_stale). keep_manual_edits dựa vào vi_edited. Câu chồng nhau được phép, khi đó câu có flags.overlap. Vì adapter nằm trong tts_hash, rerun đổi options.tts.adapter làm mọi câu được sinh lại.

job_id TEXT NOT NULL FK jobs ON DELETE CASCADE idx INT NOT NULL: bằng trường id số trong job.json PK (job_id, idx); id API = 'seg_' + idx 5 chữ số, ví dụ seg_00012 start_sec FLOAT8 NOT NULL, end_sec FLOAT8 NOT NULL, CHECK (start_sec < end_sec); API trả start, end, duration speaker_label TEXT NULL: FK (job_id, speaker_label) tới speakers (job_id, label) addressee TEXT NULL: người nghe do address_suggest suy ra, là label (SPK_1) hoặc all text TEXT NOT NULL: câu gốc words JSONB NOT NULL DEFAULT '[]': danh sách w, start, end asr_confidence FLOAT8 NULL vi TEXT NULL vi_max_chars INT NULL: round(duration × max_chars_per_second), backend tính vi_edited BOOLEAN NOT NULL DEFAULT false vi_stale BOOLEAN NOT NULL DEFAULT false: cặp xưng hô của câu đã đổi sau khi dịch, approve ma trận sẽ retranslate address_mismatch BOOLEAN NOT NULL DEFAULT false: hậu kiểm thấy câu không dùng đúng từ của ma trận, Duyệt phụ đề hiện Cần kiểm tra timing_edited BOOLEAN NOT NULL DEFAULT false version INT NOT NULL DEFAULT 1: khoá lạc quan tts_status TEXT NULL CHECK (pending, running, done, failed) tts_stale BOOLEAN NOT NULL DEFAULT false tts_audio TEXT NULL: ví dụ tts/12.wav tts_duration FLOAT8 NULL: đo bằng speech_span(path, top_db=40) tts_target_duration FLOAT8 NULL: thời lượng đích của lần sinh gần nhất tts_duration_mode SMALLINT NULL CHECK (1, 2, 3) tts_speed FLOAT8 NULL: hệ số atempo mix đã áp tts_seed INT NULL tts_hash TEXT NULL: hash(vi, đường dẫn và mtime của file giọng tham chiếu, target_duration, duration_mode, adapter, checkpoint, seed) updated_at TIMESTAMPTZ NOT NULL

##### ▸ speakersVí dụ spk_0 có ref_spans gồm 83.42 đến 86.10 (seg_00012) và 95.20 đến 100.90, tổng 8.38 giây; đoạn 86.40 đến 88.95 thuộc spk_1 nên không được lấy. PUT ref-audio có span ngoài câu của nhân vật hoặc chồng lời người khác trả 422 VOICE_SAMPLE_INVALID. segment_count và total_speech cập nhật khi nhập job.json và khi gộp nhân vật; khi đó phát speaker.updated. PATCH nhận voice_mode voice với voice_id null, nghĩa là chưa chọn giọng; speaker như vậy bị tính là thiếu giọng trong REVIEW_INCOMPLETE (speakers_without_voice). Đổi voice_mode hoặc voice_id thì đặt tts_stale true cho mọi câu đã có giọng của nhân vật; đổi mẫu giọng chỉ đánh dấu khi nhân vật đang ở voice_mode clone. POST speakers/confirm kiểm mọi nhân vật đã có giọng (thiếu thì 422 SPEAKER_VOICE_MISSING). Web không có ô giới tính; giới tính chỉ nằm trong relation do address_suggest suy ra. Gộp nhân vật (could) chuyển câu sang target rồi xoá speaker nguồn.

job_id TEXT NOT NULL FK jobs ON DELETE CASCADE label TEXT NOT NULL: SPK_0, khớp khoá trong job.json PK (job_id, label); id API = label.lower(), ví dụ spk_0 name TEXT NULL: ví dụ Lão Trương; diarize đặt mặc định bằng label relation JSONB NULL: age_group, gender, role do address_suggest suy ra, ví dụ Nam · lớn tuổi hoặc Chưa rõ · cấp trên voice_mode TEXT NOT NULL DEFAULT 'clone' CHECK (clone, clone_per_line, voice): diarize đặt theo options.tts.default_voice voice_id TEXT NULL FK voices ON DELETE RESTRICT ref_audio TEXT NOT NULL: ví dụ refs/SPK_0.wav ref_spans JSONB NOT NULL: danh sách start, end nằm trong câu của chính nhân vật ref_duration FLOAT8 NOT NULL: ví dụ 8.38 ref_source TEXT NOT NULL CHECK (auto, manual, upload) segment_count INT NOT NULL DEFAULT 0 total_speech FLOAT8 NOT NULL DEFAULT 0: tổng giây nói, ví dụ 96.4 updated_at TIMESTAMPTZ NOT NULL

##### ▸ job_address_matrixMột dòng mỗi job, tạo với status suggesting khi POST speakers/confirm, chuyển ready khi address_suggest xong. Hàng là người nói, cột là người nghe cộng cột all (Cả nhóm); đường chéo là từ tự xưng, một giá trị mỗi nhân vật, chưa đổi theo người nghe. PUT kèm version, lệch thì 409 VERSION_CONFLICT. Orchestrator chỉ đẩy translate khi approved_version bằng version. PUT sau khi đã dịch đặt vi_stale cho các câu thuộc cặp bị đổi và trả stale_segments; approve lúc đó tạo task retranslate cho câu stale, câu vi_edited chỉ gắn Cần kiểm tra. Runner xuất bảng này ra trường address_matrix của job.json trước translate.

job_id TEXT PK FK jobs ON DELETE CASCADE status TEXT NOT NULL CHECK (suggesting, ready) version INT NOT NULL DEFAULT 1: khoá lạc quan, tăng mỗi lần PUT hoặc address_suggest ghi self_terms JSONB NOT NULL: từ tự xưng theo label, mặc định tôi cells JSONB NOT NULL: danh sách from, to (label hoặc all), term, suggested_term, edited, line_count; ví dụ SPK_1 gọi SPK_0 là ông, 38 câu; line_count 0 thì ô — suggest_task_id TEXT NULL: task address_suggest gần nhất approved_version INT NULL approved_at TIMESTAMPTZ NULL updated_at TIMESTAMPTZ NOT NULL

##### ▸ voicesMẫu tải lên dài 3 đến 15 giây (sai thì 422 VOICE_SAMPLE_INVALID), chuẩn hoá về wav mono rồi cắt còn tối đa 10 giây, khuyến nghị 5 đến 10 giây. Thiếu consent_note thì 422 CONSENT_REQUIRED. Khâu tts đọc thẳng file này qua cfg.paths.voices_dir, không chép vào refs/. Xoá không force mà còn speaker dùng thì 409 VOICE_IN_USE. Xoá có force: trong một transaction đặt các speaker đó về voice_mode clone, voice_id NULL, đánh dấu tts_stale cho câu của họ, rồi mới xoá voice. is_builtin suy ra từ owner_id, không lưu cột. Giọng có sẵn ai cũng đọc được, chỉ chủ sửa hoặc xoá được giọng tự thêm.

id TEXT PK: 'voice_' + 8 ký tự base32 thường, ví dụ voice_3h8d1x7k owner_id TEXT NULL FK users: NULL là giọng có sẵn dùng chung, chỉ thêm bằng script name TEXT NOT NULL gender TEXT NULL CHECK (male, female) audio_path TEXT NOT NULL: /data/voices/{voice_id}.wav duration FLOAT8 NOT NULL: sau chuẩn hoá, tối đa 10 giây source_type TEXT NOT NULL CHECK (upload, speaker) source_job_id TEXT NULL: không FK, voice vẫn còn khi job bị xoá source_speaker_label TEXT NULL consent_note TEXT NOT NULL created_at TIMESTAMPTZ NOT NULL

##### ▸ outputsChỉ lưu file do mix tạo. dubbed_audio (vi_audio.wav) là audio lồng tiếng hoàn chỉnh, giọng Việt đã trộn nhạc nền và chuẩn hoá -16 LUFS. tts_adapter cho phép nghe so sánh các lượt r{n} sinh bằng TTS khác nhau trên cùng một video. Các kind khác của API đọc từ đường dẫn cố định: vocals (stems/vocals.wav), background (stems/bgm.wav), source (input/source.{ext}), thumbnail (audio/thumbnail.jpg). job_json lấy từ export cho script; web không tải phụ đề hay ZIP. Mặc định trả bản run_no mới nhất. Dọn dẹp xoá output/r{n} cũ cùng dòng tương ứng, giữ bản mới nhất. kind lạ trả 404 INVALID_OUTPUT_KIND.

job_id TEXT NOT NULL FK jobs ON DELETE CASCADE run_no INT NOT NULL kind TEXT NOT NULL CHECK (video, dubbed_audio) PK (job_id, run_no, kind) path TEXT NOT NULL: tương đối trong thư mục job, ví dụ output/r1/dubbed.mp4 tts_adapter TEXT NOT NULL: adapter TTS đã sinh giọng cho lượt này, ví dụ indextts2_vi mime TEXT NOT NULL size_bytes BIGINT NOT NULL duration FLOAT8 NULL created_at TIMESTAMPTZ NOT NULL

##### ▸ tasksTask vào hàng đợi gpu_interactive. Worker gom các task queued cùng job và cùng model thành một lần chạy (retranslate và shorten cùng nạp Qwen; address_suggest một task cho cả job, tạo bởi speakers/confirm; shorten miễn phí), ví dụ python -m dubcore.run synthesize --job-dir /data/jobs/job_7k2m9qxa --segments seg_00012,seg_00015. synthesize không nhận tham số từ web: dùng adapter TTS và duration_mode của job (options.tts), target_duration bằng end trừ start. Preview theo job_id và speaker_id nghe mẫu clone của nhân vật (refs/SPK_n.wav) bằng adapter của job; preview theo voice_id dùng adapter TTS mặc định trong configs/pipeline.yaml. Audio nghe thử gắn job lưu ở /data/jobs/{job_id}/tts/tmp/{task_id}.wav, nghe thử theo voice_id lưu ở /data/voices/tmp/{task_id}.wav, cả hai xoá sau 24 giờ. GET /api/v1/tasks/{task_id} trả kèm eta_hint. Còn task queued hoặc running thì approve, rerun, DELETE của job trả 409 TASK_ALREADY_PENDING.

id TEXT PK: 'task_' + 8 ký tự base32 thường, ví dụ task_k2p9x4mz (synthesize của seg_00012) job_id TEXT NULL FK jobs ON DELETE CASCADE: NULL khi nghe thử theo voice_id owner_id TEXT NOT NULL FK users: lấy từ chủ job, hoặc người gọi khi nghe thử (job_id NULL) segment_idx INT NULL: NULL với address_suggest và shorten nhiều câu action TEXT NOT NULL CHECK (retranslate, shorten, address_suggest, synthesize, preview) status TEXT NOT NULL CHECK (queued, running, done, failed) params JSONB NOT NULL: rỗng với retranslate và address_suggest; segment_ids với shorten; duration_mode và target_duration lấy từ job với synthesize; text, voice_id, speaker_id với preview result JSONB NULL: vi, hoặc audio_url và duration, hoặc matrix_version với address_suggest error JSONB NULL created_at TIMESTAMPTZ NOT NULL finished_at TIMESTAMPTZ NULL

##### ▸ job_eventsChỉ để lưu vết. SSE gửi bù từ Redis Stream, không đọc bảng này. Không lưu stage.progress, ping, segment.updated, speaker.updated, task.updated để bảng gọn. credit.updated chỉ đi qua Redis Stream events:{job_id}, không lưu vào bảng.

id BIGSERIAL PK job_id TEXT NOT NULL FK jobs ON DELETE CASCADE stream_id TEXT NOT NULL: id của sự kiện trong Redis Stream type TEXT NOT NULL: job.status, stage.started, stage.completed, stage.failed stage TEXT NULL data JSONB NOT NULL: nội dung sự kiện, ví dụ note khi approve created_at TIMESTAMPTZ NOT NULL

##### ▸ job_metricsPhần segments, stages, duration, speed và loudness_lufs ghi ngay khi mix xong; utmos, speaker_similarity, cer_vi do python -m dubcore.bench score ghi sau. tts_adapter cho phép so các lượt r{n} sinh bằng TTS khác nhau trên cùng job. GET /api/v1/jobs/{job_id}/metrics đọc bảng này.

job_id TEXT NOT NULL FK jobs ON DELETE CASCADE run_no INT NOT NULL PK (job_id, run_no) tts_adapter TEXT NOT NULL: adapter TTS của lượt này, ví dụ indextts2_vi data JSONB NOT NULL: segments (số câu); stages (giây từng khâu); duration (mean_abs_error, p95_abs_error, within_10_percent, max_atempo, atempo_applied, over_max_atempo, overflow_sec_mean); speed (min, max, mean); loudness_lufs (đo so với mục tiêu -16 LUFS); utmos; speaker_similarity; cer_vi (null khi chưa chạy) computed_at TIMESTAMPTZ NOT NULL

##### ▸ mos_setsTạo bằng python -m app.eval.build_mos_set, web chỉ đọc. GET /api/v1/eval/mos/sets cần vai trò admin (khu quản trị /admin/eval). Link chấm công khai có dạng /eval/{set_id}, ví dụ /eval/set_4m8q2x7c (Bộ chính v1: 30 câu thoại × 6 giọng, tối thiểu 20 người, mục tiêu 24). Bộ closed không nhận người nghe mới và không có link chia sẻ, ví dụ Bộ thử nghiệm.

id TEXT PK: 'set_' + 8 ký tự base32 thường, ví dụ set_4m8q2x7c name TEXT NOT NULL status TEXT NOT NULL DEFAULT 'open' CHECK (open, closed) min_respondents INT NOT NULL: ví dụ 20 target_respondents INT NOT NULL: ví dụ 24 closed_at TIMESTAMPTZ NULL criteria JSONB NOT NULL: naturalness, similarity, sync, thang 1 đến 5 created_at TIMESTAMPTZ NOT NULL

##### ▸ mos_itemsMức 1 = regenerate, mức 2 = điều khiển gốc của adapter (IndexTTS ép dừng, F5-TTS đặt tổng thời lượng), mức 3 = embedding thời lượng (chỉ indextts25_vi). Bộ MOS chính có đúng 6 hệ thống; mms_tts_vie_m1 là mốc thấp. indextts25_vi_m1 và vixtts_m1 chỉ dùng cho bộ so A/B riêng. Audio được chép vào /data/eval/mos/{set_id}/ nên xoá job không ảnh hưởng MOS. system không CHECK để thêm adapter khác mà không cần migration. Người chấm không thấy system.

id TEXT PK: 'mi_' + 8 ký tự base32 thường, ví dụ mi_q7w2k9ze set_id TEXT NOT NULL FK mos_sets ON DELETE CASCADE system TEXT NOT NULL: khoá dạng <adapter>_m<mức> hoặc human_ref; bộ chính gồm human_ref, indextts2_vi_m2, indextts25_vi_m2, indextts25_vi_m3, f5tts_vi_m2, mms_tts_vie_m1 audio_path TEXT NOT NULL: /data/eval/mos/{set_id}/{item_id}.wav reference_path TEXT NOT NULL: giọng gốc để chấm similarity video_path TEXT NULL: clip để chấm sync text_vi TEXT NOT NULL src_job_id TEXT NULL: không FK src_seg_idx INT NULL: không FK

##### ▸ mos_sessionsTạo công khai qua POST /api/v1/eval/mos/sessions (201 kèm Location). Frontend lưu session_id vào localStorage để quay lại chấm tiếp. Trang chấm hiện response_code cho người nghe. Người nghe muốn xoá thì đưa mã cho quản trị viên, quản trị viên gọi DELETE /api/v1/admin/eval/mos/responses/{response_code} (mos_ratings xoá theo CASCADE); script python -m app.eval.delete_session vẫn dùng được trên máy chủ. Chấm vẫn công khai, mos_sessions không gắn tài khoản; quản lý và kết quả chỉ cho admin.

id TEXT PK: 'mos_' + 8 ký tự base32 thường, ví dụ mos_5q8w2e3r set_id TEXT NOT NULL FK mos_sets response_code TEXT NOT NULL UNIQUE: mã trả lời dạng 5Q8W-2E3R rater_name TEXT NULL: biệt danh tối đa 40 ký tự, không bắt buộc, không lưu thông tin cá nhân item_order JSONB NOT NULL: thứ tự bài nghe đã trộn ngẫu nhiên created_at TIMESTAMPTZ NOT NULL

##### ▸ mos_ratingsChấm lại cùng bài thì ghi đè theo PK. GET /api/v1/eval/mos/results?set_id=set_4m8q2x7c&format=csv tổng hợp điểm trung bình và khoảng tin cậy 95% theo system.

session_id TEXT NOT NULL FK mos_sessions ON DELETE CASCADE item_id TEXT NOT NULL FK mos_items ON DELETE CASCADE PK (session_id, item_id) naturalness SMALLINT NOT NULL CHECK (1 đến 5) similarity SMALLINT NULL CHECK (1 đến 5) sync SMALLINT NULL CHECK (1 đến 5): NULL khi bài nghe không kèm video comment TEXT NULL created_at TIMESTAMPTZ NOT NULL

##### ▸ usersKhông xoá dòng vì sổ và đơn tham chiếu; xoá dữ liệu bằng script ẩn danh hoá. Không có cột held: held là tổng credit_holds đang held.

id TEXT PK usr_ (usr_4k8m2q7x Minh Anh, usr_9q2w7e4r quản trị viên, usr_00000001 tài khoản hệ thống) email TEXT NOT NULL UNIQUE, lưu chữ thường display_name TEXT NOT NULL (1–60 ký tự) password_hash TEXT NULL (argon2id; NULL với tài khoản hệ thống) role TEXT NOT NULL CHECK (user, admin) status TEXT NOT NULL CHECK (active, locked) balance INT NOT NULL DEFAULT 0 CHECK (balance >= 0): số dư khả dụng session_version INT NOT NULL DEFAULT 1 email_verified_at TIMESTAMPTZ NULL locked_at TIMESTAMPTZ NULL, locked_reason TEXT NULL, locked_by TEXT NULL FK users totp_secret_enc TEXT NULL (F68, bắt buộc với admin) last_active_at TIMESTAMPTZ NULL created_at TIMESTAMPTZ NOT NULL

##### ▸ login_attemptsKhoá tạm: cùng email sai 3 lần liên tiếp ở cùng khu (user hoặc admin) thì 429 RATE_LIMITED kèm retry_after tới hết 1 phút tính từ lần sai thứ ba. Đăng nhập đúng cắt chuỗi sai. Ghi cả email không có tài khoản để câu lỗi luôn chung. Giới hạn theo IP vẫn dùng bộ đếm Redis. Dòng cũ hơn 30 ngày bị xoá khi API khởi động.

id BIGSERIAL PK email TEXT NOT NULL: chữ thường scope TEXT NOT NULL CHECK (user, admin) ip TEXT NOT NULL ok BOOLEAN NOT NULL created_at TIMESTAMPTZ NOT NULL index (email, scope, created_at DESC)

##### ▸ credit_ledgerChỉ thêm dòng. SUM(amount) theo user bằng users.balance. Index (user_id, seq DESC) cho trang lịch sử.

id TEXT PK led_ seq BIGSERIAL UNIQUE: thứ tự ghi user_id TEXT NOT NULL FK users type TEXT NOT NULL CHECK (signup_bonus, purchase, hold, charge, release, adjust, purchase_reversal, expire): expire chỉ có khi Hạn dùng credit khác Không hết hạn amount INT NOT NULL: thay đổi số dư khả dụng (charge là 0) balance_after INT NOT NULL CHECK (>= 0) hold_id TEXT NULL FK credit_holds job_id TEXT NULL (không FK) order_id TEXT NULL FK orders admin_id TEXT NULL FK users reason TEXT NULL memo TEXT NULL: nội dung hiển thị idempotency_key TEXT NOT NULL UNIQUE created_at TIMESTAMPTZ NOT NULL

##### ▸ credit_holdsUNIQUE(job_id) WHERE status = 'held'; UNIQUE(job_id, run_no). held sang charged khi completed, sang released khi failed, cancelled hoặc xoá. Quy tắc miễn phí tra theo (job_id, voice_key, status charged).

id TEXT PK hld_ (hld_6t2k9w4p, hld_8v3n5q2s, hld_9p3x7k2m) user_id TEXT NOT NULL FK users job_id TEXT NOT NULL (không FK) run_no INT NOT NULL purpose TEXT NOT NULL CHECK (dub, new_version) voice_key TEXT NOT NULL: <adapter>_m<mức>, ví dụ indextts2_vi_m2 job_title TEXT NOT NULL: chụp lúc giữ minutes INT NOT NULL, credits_per_minute INT NOT NULL, amount INT NOT NULL CHECK (> 0) status TEXT NOT NULL CHECK (held, charged, released) settled_reason TEXT NULL CHECK (completed, failed, cancelled, deleted) created_at TIMESTAMPTZ NOT NULL, settled_at TIMESTAMPTZ NULL

##### ▸ credit_packsKhông xoá, chỉ tắt is_active. Seed từ configs/billing.yaml.

id TEXT PK pack_ (pack_2d4f6h8k Gói Dùng thử, pack_3p5r7t9v Gói Phổ biến, pack_4w6x8y0z Gói Lớn, pack_6k8m2p4r Gói Sinh viên đã ngừng bán) name TEXT NOT NULL UNIQUE credits INT NOT NULL CHECK (1–10000) price_vnd INT NOT NULL CHECK (>= 1000) badge TEXT NULL is_active BOOLEAN NOT NULL sort_order INT NOT NULL created_at, updated_at TIMESTAMPTZ

##### ▸ pricing_settingsChỉ thêm dòng. Giá trị mặc định 1, 10, 5, 15, half, true, NULL, true, true.

id SERIAL PK: version, dòng lớn nhất là hiện hành credits_per_minute INT NOT NULL CHECK (1–20) signup_bonus INT NOT NULL CHECK (0–500): Tặng khi đăng ký low_balance_threshold INT NOT NULL CHECK (0–100) order_expiry_minutes INT NOT NULL DEFAULT 15 CHECK (5–60): mã QR thanh toán thử hiệu lực 15 phút new_voice_policy TEXT NOT NULL CHECK (full, half, free): Lồng lại bằng giọng khác (Tính như lồng mới / Giảm một nửa / Miễn phí) rerender_free BOOLEAN NOT NULL DEFAULT true: Sửa phụ đề rồi tạo lại video miễn phí credit_expiry SMALLINT NULL CHECK (6, 12): NULL là Không hết hạn auto_refund_failed BOOLEAN NOT NULL: Tự hoàn credit khi video gặp sự cố auto_refund_cancelled BOOLEAN NOT NULL: Tự hoàn credit khi người dùng huỷ video created_by TEXT NULL FK users created_at TIMESTAMPTZ NOT NULL

##### ▸ ordersIndex một phần UNIQUE(user_id) WHERE status = 'pending' bảo đảm mỗi tài khoản một đơn chờ. Đơn pending hết hạn sau 15 phút.

id TEXT PK ord_ (ord_3x7m2k9q, ord_8c4v6b2n) user_id TEXT NOT NULL FK users pack_id TEXT NOT NULL FK credit_packs pack_name TEXT, credits INT, amount_vnd INT: chụp lúc tạo method TEXT CHECK (bank_qr, e_wallet, card) provider TEXT NOT NULL (simulated, sandbox) provider_ref TEXT NULL (SIM-3X7M2K9Q) status TEXT CHECK (pending, succeeded, failed, expired, refunded) request_key TEXT NULL, UNIQUE(user_id, request_key) invoice_no TEXT NULL UNIQUE (sequence, HĐ-10507): hoá đơn minh hoạ của thanh toán thử, không phải hoá đơn thuế expires_at, paid_at, refunded_at, created_at TIMESTAMPTZ failure_reason TEXT NULL; hoàn tiền đơn không có ô lý do

##### ▸ admin_audit_logChỉ thêm dòng, cùng cơ chế REVOKE và trigger như credit_ledger. Giữ để lưu vết an toàn, không có trang xem trên web.

id TEXT PK aud_ actor_id TEXT NOT NULL FK users action TEXT NOT NULL (credit.adjust, order.refund, user.lock, user.unlock, pricing.update, pack.create, pack.update, system.cleanup, admin.login) target_user_id TEXT NULL FK users target TEXT NULL (pack_id, order_id) before JSONB NULL, after JSONB NULL reason TEXT NULL ledger_id TEXT NULL ip TEXT NULL created_at TIMESTAMPTZ NOT NULL

##### ▸ auth_tokensTạo ở GĐ3 cho quên mật khẩu bằng email (F58, Should), link dùng được 30 phút; verify_email chỉ dùng khi làm F57. payment_events (provider, event_id UNIQUE, payload JSONB) chỉ tạo khi làm F59.

id BIGSERIAL PK user_id TEXT NOT NULL FK users purpose TEXT CHECK (verify_email, reset_password) token_hash TEXT NOT NULL UNIQUE expires_at TIMESTAMPTZ NOT NULL used_at TIMESTAMPTZ NULL

### Thư mục dữ liệu và repo

Kho file /data

```
/data/
  jobs/
    job_7k2m9qxa/                  # một thư mục cho mỗi job (ví dụ phim_mau_01)
      job.json                     # file JSON chung giữa các khâu; "background": "stems/bgm.wav"; mọi đường dẫn bên trong là tương đối
      input/
        source.mp4                 # video gốc; đuôi theo file tải lên: mp4 | mkv | mov | webm
      audio/
        source_16k.wav             # extract: 16 kHz mono cho asr, diarize
        source_44k.wav             # extract: 44.1 kHz stereo cho separate (bị dọn)
        thumbnail.jpg              # extract: khung hình ở giây thứ 5
      stems/
        vocals.wav                 # separate: giọng nói, dùng cắt mẫu giọng và tải kind vocals
        bgm.wav                    # separate: nhạc nền và tiếng động, mix luôn cần
      refs/
        SPK_0.wav                  # diarize: mẫu 5-10 giây của spk_0, chỉ lấy từ câu của chính spk_0
        SPK_1.wav                  # diarize: mẫu của spk_1 (giọng thư viện không chép vào đây, tts đọc thẳng /data/voices)
      tts/
        12.wav                     # tts: seg_00012 (idx 12), dài 2.61 giây cho khe 2.68 giây; bị ghi đè khi rerun đổi adapter TTS
        13.wav                     # tts: seg_00013 (86.40 đến 88.95, spk_1)
        tmp/                       # bản sinh lần 1 của mức 1; audio nghe thử {task_id}.wav gắn job, xoá sau 24 giờ (bị dọn)
      mix/                         # file tạm của mix: vi_voice.wav (chỉ giọng), bgm_ducked.wav (bị dọn)
      output/
        r1/
          dubbed.mp4               # video lồng tiếng lượt 1; tải về với tên phim_mau_01_vi.mp4
          vi_audio.wav             # audio lồng tiếng hoàn chỉnh (giọng Việt đã trộn nhạc nền, -16 LUFS), kind dubbed_audio
        r2/                        # lượt rerun từ tts (có thể bằng adapter TTS khác); dọn dẹp chỉ giữ lượt mới nhất
          dubbed.mp4
          vi_audio.wav
      logs/
        extract.log                # stderr của tiến trình con (mọi print của thư viện) cộng log JSON lines của runner
        separate.log
        asr.log
        diarize.log
        translate.log
        tts.log
        mix.log
  voices/
    voice_3h8d1x7k.wav             # giọng thư viện đã chuẩn hoá, tối đa 10 giây; tts đọc qua cfg.paths.voices_dir
    tmp/                           # audio nghe thử theo voice_id: {task_id}.wav, xoá sau 24 giờ
  models/                          # scripts/fetch_models.py tải trước; sha256 ghi vào models.lock.yaml trong repo
    indextts2-vi/                  # checkpoint IndexTTS2 tiếng Việt cộng đồng (adapter indextts2_vi)
    indextts25/                    # IndexTTS 2.5 gốc, commit d9e41aa (adapter indextts25_base)
    indextts25-vi/
      ckpt-2026-09-28/             # mỗi checkpoint fine-tune đăng ký thành adapter indextts25_vi
    f5tts-vi/                      # checkpoint F5-TTS tiếng Việt cộng đồng
    vixtts/                        # XTTS-v2 fine-tune tiếng Việt
    faster-whisper-large-v3/
    qwen2.5-7b-instruct/
    hf/                            # HF_HOME cho model còn lại (pyannote, wav2vec2 căn mốc, htdemucs)
  eval/
    mos/
      set_4m8q2x7c/                # một bộ MOS; audio được chép vào đây nên xoá job không ảnh hưởng
        mi_q7w2k9ze.wav            # bài nghe
        mi_q7w2k9ze_ref.wav        # giọng gốc để chấm similarity
        mi_q7w2k9ze.mp4            # clip để chấm sync (nếu có)
    bench/
      {suite}/                     # bộ test 3-5 clip: video, transcript chuẩn Anh/Trung, bản dịch tham chiếu, nhãn người nghe từng câu
    runs/
      {run_id}/                    # kết quả một lần python -m dubcore.bench run|score|report: audio sinh ra, metric, bảng báo cáo
  samples/
    sample_zh_01/                  # video gốc để scripts/seed_samples.py dựng job mẫu (F46)
      source.mp4
      sample.json                  # title, source_lang, duration, demo_job_id
  traces/                          # chỉ có trên máy dev, không sao lưu, dọn cùng job
    jobs/
      job_7k2m9qxa/
        translate.json             # viztracer của một khâu khi DUB_TRACE=1, mở bằng vizviewer
    api/
      test_approve_address_matrix.json  # viztracer của một endpoint, sinh khi chạy contract test với DUB_TRACE=1

Quy tắc:
- Ghi file tạm (.part) rồi os.replace, nên huỷ hay worker chết đều không để lại file dở.
- Trên đĩa luôn dùng tên cố định. Tên đẹp khi tải về (phim_mau_01_vi.mp4) chỉ đặt ở Content-Disposition.
- Dọn dẹp (POST /system/cleanup, API chạy đồng bộ) nhận older_than_days 14, 30 (mặc định, khuyên dùng) hoặc 60 và dry_run để chạy thử. Dọn thường chỉ xoá audio/source_44k.wav, tts/tmp/, mix/ và output/r{n} cũ (giữ bản mới nhất). Giữ stems, tts, refs để vẫn sửa và rerun được.
- Dọn sâu: gửi "archive": true (mặc định false) trong body của POST /system/cleanup. API xoá thêm stems/, tts/ và refs/ của các job thoả older_than_days, đặt archived = true và trả thêm "archived_jobs": n. Job đã archived bị chặn sửa và rerun bằng 409 JOB_ARCHIVED.
- Job mẫu không xoá được (409 SAMPLE_JOB_PROTECTED) và không bị dọn sâu.
- Adapter chỉ nhận đường dẫn cục bộ dưới /data/models, không tự tải model lúc chạy.
- Ngoài /data: venv của adapter ở /opt/venvs/<adapter> trong image worker-gpu (dựng bằng uv từ envs/<adapter>/), bản sao lưu ở ./backups trên máy chủ.
```

Repo

```
dubbing-vi/                                  # monorepo
  README.md
  docker-compose.yml                         # nginx, api, worker-cpu, worker-gpu, redis, postgres
  docker-compose.gpu.yml                     # cấp GPU cho worker-gpu
  docker-compose.dev.yml                     # máy không GPU, DUB_PROFILE=dev
  .env.example                               # DATABASE_URL, REDIS_URL, API_KEY, SECRET_KEY, PAYMENT_PROVIDER, PAYMENT_WEBHOOK_SECRET (could), HF_TOKEN, DUB_PROFILE, GPU_MODE, DUB_TRACE
  Makefile                                   # make dev | test | demo | backup | restore | envs | bench | diagrams | trace-api
  models.lock.yaml                           # tên model, nguồn, revision, sha256; scripts/fetch_models.py ghi và kiểm
  .github/
    pull_request_template.md                 # checklist nghiệm thu
    workflows/ci.yml                         # lint, test, contract test, build
  docs/
    adr/                                     # mỗi quyết định kỹ thuật một file
    acceptance/                              # kịch bản nghiệm thu
    debug.md                                 # cách dùng viztracer và code2flow
    diagrams/                                # code2flow, sinh bằng make diagrams, không vẽ trong CI
      orchestrator.svg
      runner.svg
      api/                                   # mỗi endpoint một sơ đồ <method>_<path>.svg, ví dụ post_jobs_job_id_address_matrix_approve.svg
  schemas/
    job.schema.json                          # chốt đầu GĐ1
    fixtures/                                # job.json mẫu job_7k2m9qxa cho contract test
  configs/
    pipeline.yaml                            # adapter mặc định từng khâu (tts: indextts2_vi, translate: qwen25_hf), max_total_speedup 1.3, mix -16 LUFS
    dev.yaml                                 # adapter mock, model nhỏ
    gpu12.yaml
    gpu24.yaml
    billing.yaml                             # gói credit và giá mặc định để seed; nguồn giá khi cắt cài đặt giá trên web
  envs/                                      # mỗi adapter một thư mục, requirements ghim phiên bản; uv dựng thành /opt/venvs/<adapter>
    audio/requirements.txt                   # htdemucs, faster_whisper, whisperx, pyannote31 dùng chung
    qwen25_hf/requirements.txt               # transformers, bitsandbytes
    qwen25_gguf/requirements.txt             # llama-cpp-python
    indextts2_vi/requirements.txt
    indextts25/requirements.txt              # IndexTTS 2.5 commit d9e41aa, dùng cho indextts25_base và indextts25_vi
    f5tts_vi/requirements.txt                # f5-tts==1.1.22
    vixtts/requirements.txt                  # fork thinhlpg/TTS tag 0.1.1
    mms_tts_vie/requirements.txt             # could
    bench/requirements.txt                   # jiwer, sacrebleu, unbabel-comet, UTMOS, speaker embedding
  dubcore/                                   # thư viện pipeline, chạy được không cần web
    pyproject.toml
    dubcore/
      run.py                                 # điểm vào python -m dubcore.run, chuyển sang core/run.py
      core/
        interfaces.py                        # run(job_dir, cfg, progress) -> None, giao diện adapter TTS, StageError (chốt đầu GĐ1)
        registry.py                          # tên adapter -> khâu, module, env, khả năng (clone, needs_ref_text, duration_modes, duration_factor_range, languages, available)
        run.py                               # <stage>|retranslate|shorten|address_suggest|synthesize|preview; dựng cfg từ pipeline.yaml + profile + options
        jobfile.py                           # đọc, ghi job.json nguyên tử
        progress.py                          # tiến độ JSON trên fd riêng; print của thư viện sang stderr
        errors.py                            # ánh xạ mã lỗi adapter về mã khâu canon, giữ details.adapter_code
        audio_utils.py                       # speech_span(path, top_db=40) dùng chung cho tts, mix và bench
      adapters/
        extract/ffmpeg.py
        separate/htdemucs.py
        asr/faster_whisper.py                # faster-whisper + căn mốc WhisperX
        diarize/pyannote31.py                # kèm cắt refs, chế độ một người
        translate/qwen25_hf.py               # ngân sách ký tự, prompt theo ma trận xưng hô, hậu kiểm address_mismatch, address_suggest, shorten
        translate/qwen25_gguf.py
        tts/indextts2_vi.py                  # kèm clone_per_line
        tts/indextts25.py                    # indextts25_base và indextts25_vi (mỗi checkpoint một mục registry)
        tts/f5tts_vi.py
        tts/vixtts.py
        tts/mms_tts_vie.py                   # could
        mix/ffmpeg_mix.py                    # timeline, atempo, ducking, loudnorm -16 LUFS
        mock/                                # mock cho từng khâu
      tts/
        duration.py                          # none, regenerate, native, post_stretch; speed = 1 / duration_factor; ngân sách max_total_speedup
      bench/                                 # python -m dubcore.bench run|score|report --suite <tên> --presets <a,b,c>
        asr_metrics.py                       # WER, CER, DER
        mt_metrics.py                        # BLEU, chrF++, COMET, độ đúng người nghe, tỉ lệ dùng đúng xưng hô
        tts_metrics.py                       # CER bằng PhoWhisper, độ giống giọng, UTMOS, sai lệch thời lượng, độ to so với cấu hình mix
    tests/
      contract/                              # OpenAPI khớp kiểu TypeScript, job.json khớp schema; mỗi adapter qua cùng bộ test giao diện
      fixtures/                              # clip_30s_zh.mp4, clip_30s_en.mp4, clip_music_only.mp4
      test_audio/
      test_translate/
      test_mix/
      test_tts/
  server/
    pyproject.toml
    alembic/                                 # migration cho 23 bảng, ba đợt GĐ1, GĐ2, GĐ3
    Dockerfile.api
    Dockerfile.worker-cpu
    Dockerfile.worker-gpu                    # dựng mọi venv từ envs/ bằng uv
    app/
      main.py
      auth/                                  # đăng ký, đăng nhập, cookie session và admin_session, X-API-Key, current_user, require_admin
      users/                                 # python -m app.users.create | set_password | totp
      credits/                               # CreditService (quote, hold, settle_for_job, grant_signup, purchase, adjust, reverse_purchase)
      billing/                               # gói, đơn, hoá đơn, PaymentProvider; python -m app.billing.reconcile
      admin/audit.py                         # ghi admin_audit_log (không có trang xem)
      errors.py                              # định dạng lỗi chung
      routers/
        auth.py                              # /auth (đăng ký, đăng nhập, ghi nhớ 7 ngày, khoá tạm 1 phút, quên mật khẩu bằng email)
        me.py                                # /me/dashboard cho Trang chủ
        credits.py                           # /credits (số dư, lịch sử, báo giá)
        billing.py                           # /billing (gói, đơn, hoá đơn, webhook)
        admin.py                             # /admin (đăng nhập quản trị, người dùng, điều chỉnh, khoá, video, gói, giá, giao dịch, số liệu, xoá lượt trả lời MOS)
        jobs.py                              # tạo, danh sách, chi tiết, huỷ, rerun (kể cả đổi options.tts.adapter), approve, xoá, export, import
        segments.py                          # danh sách, PATCH lời tiếng Việt (vi) của một câu, retranslate, shorten
        speakers.py                          # danh sách, PATCH, ref-audio, merge, confirm, save-as-voice
        address.py                           # GET, PUT, approve ma trận xưng hô
        voices.py                            # thư viện giọng
        tts.py                               # synthesize, tts/preview, tasks
        eval.py                              # MOS, metrics
        outputs.py
        events.py                            # SSE
        system.py                            # health, status (ổ lưu trữ, worker, phiên bản, nhiệt độ GPU), capabilities (kèm adapters), cleanup
        internal.py                          # bundle, results cho chế độ theo lô
      schemas/                               # Pydantic; mỗi router một file
      db/models.py
      core/
        orchestrator.py                      # advance_job
        jobfile_sync.py                      # xuất, nhập job.json và DB
        events.py                            # XADD events:{job_id}
        storage.py                           # đường dẫn trong /data
        cleanup.py                           # dọn dẹp đồng bộ 14/30/60 ngày, chạy thử, archive
      worker/
        celery_app.py                        # hàng đợi cpu, gpu, gpu_interactive
        tasks.py
        runner.py                            # chọn venv theo adapter, tiến trình con, heartbeat, đo VRAM, OOM, huỷ, reconcile; DUB_TRACE=1 thì bọc tiến trình con bằng viztracer
      eval/
        build_mos_set.py                     # python -m app.eval.build_mos_set
        delete_session.py                    # python -m app.eval.delete_session <session_id> (dự phòng cho API xoá theo response_code)
    tests/
      conftest.py                            # fixture trace_api: DUB_TRACE=1 thì ghi viztracer cho từng test endpoint vào /data/traces/api/
      contract/                              # mỗi endpoint một test gọi qua TestClient
  web/
    package.json
    src/
      api/                                   # client, schema.d.ts sinh bằng openapi-typescript
      shared/                                # dùng chung cho hai khu: hooks/useJobEvents.ts (SSE, Last-Event-ID, polling 3 giây khi lỗi), bảng lịch sử credit, định dạng tiền
      user/                                  # cây route / của ứng dụng người dùng, không import src/admin
        pages/
          LoginPage.tsx                      # Đăng nhập và Tạo tài khoản
          HomePage.tsx                       # Trang giới thiệu (/), công khai: chức năng, video demo tĩnh, không gọi API
          DashboardPage.tsx                  # Trang chủ (/home): lời chào, số dư, Credit đã dùng 10 ngày qua, Dự án theo trạng thái, Dự án gần đây
          JobsPage.tsx                       # Dự án của tôi: Lưới và Danh sách, ô Lọc theo trạng thái có số video, tìm, sắp xếp
          JobUploadPage.tsx                  # Tải lên và xử lý (/jobs/new, /jobs/:jobId): form, XHR, tracker 5 mục, nút theo trạng thái, tự chuyển sang Thông tin nhân vật sau 1,5 giây
          SpeakersPage.tsx                   # Thông tin nhân vật (bước 1): tab mỗi nhân vật, Giọng Việt 3 chế độ, Tóm tắt, Tiếp tục
          AddressPage.tsx                    # Ma trận xưng hô (bước 2): bảng người nói × người nghe, Tự xưng, Về gợi ý
          EditorPage.tsx                     # Duyệt phụ đề (bước 3), Rút gọn giúp tôi, Cần kiểm tra, Tiếp tục
          ResultPage.tsx                     # Hoàn thành (bước 4), tiêu đề Xem và tải về: xem và tải video
          VoicesPage.tsx                     # Giọng đọc
          CreditsPage.tsx                    # Credit và thanh toán, thanh toán thử
        components/
          SegmentTable.tsx                   # danh sách ảo
          StageProgress.tsx
          JourneyBar.tsx                     # thanh hành trình 4 bước dùng chung cho trang của một video, nút Tiếp tục ở cuối
          ProcessingDialog.tsx               # hộp xử lý có thanh % giữa các bước (Đang chuẩn bị ma trận xưng hô, Đang dịch phụ đề, Đang lồng tiếng)
          UsageCharts.tsx                    # hai biểu đồ ở Trang chủ
          TrackTimeline.tsx                  # dòng thời gian dưới video ở trang Duyệt phụ đề: mỗi nhân vật một track, track Âm thanh nền, tắt tiếng từng track
          VoicePicker.tsx
          SynthesizePanel.tsx                # nút Nghe thử giọng Việt, tạo giọng mới khi câu chưa có hoặc giọng đã cũ, trình phát nhỏ
      admin/                                 # cây route /admin/*, chunk nạp lười riêng, không import src/user
        pages/
          AdminLoginPage.tsx                 # Đăng nhập quản trị
          AdminDashboardPage.tsx             # Tổng quan
          AdminUsersPage.tsx                 # Người dùng, điều chỉnh credit, khoá tài khoản
          AdminBillingPage.tsx               # Credit và giao dịch
          MosResultsPage.tsx                 # Khảo sát chất lượng
          SystemPage.tsx                     # Hệ thống
      public/MosPage.tsx                     # trang chấm công khai /eval/:setId
  notebooks/
    colab_batch_runner.ipynb                 # cell dựng venv TTS, venv audio và dịch
  scripts/
    fetch_models.py                          # tải model vào /data/models, ghi và kiểm sha256 trong models.lock.yaml
    build_envs.sh                            # uv venv + uv pip sync cho từng envs/<adapter>/
    seed_samples.py                          # job mẫu is_sample, quantri@example.com, Minh Anh (12 credit) và dữ liệu khu quản trị; ghi sổ qua CreditService rồi chạy reconcile --check
    backup.sh                                # pg_dump + nén /data
    restore.sh
    diagrams.py                              # duyệt app.routes, chạy code2flow --target-function cho từng endpoint ra docs/diagrams/api/
  training/
    tts_finetune/                            # port trainer sang IndexTTS 2.5; đo token mỗi âm tiết với tiktoken gốc, chỉ mở rộng .tiktoken và text_embedding khi chuỗi quá dài
    data_prep/                               # đăng ký, lọc, chuẩn hoá dữ liệu tiếng Việt (GĐ1, chưa huấn luyện)
    asr_experiments/
    mt_prompts/
```

### Chạy model trên GPU

- Một GPU chạy một việc tại một thời điểm. worker-gpu chạy celery -Q gpu_interactive,gpu với concurrency 1, worker_prefetch_multiplier 1, acks_late, và broker_transport_options queue_order_strategy priority để tác vụ lẻ được lấy trước khâu của job. Orchestrator chỉ cho một job running; job khác giữ queued, queue_position theo created_at.
- Mỗi khâu là một tiến trình con: /opt/venvs/<adapter>/bin/python -m dubcore.run <stage> --job-dir /data/jobs/job_7k2m9qxa --profile gpu12. Tiến trình nạp model, chạy hết job, ghi file rồi thoát, nên driver CUDA thu hồi toàn bộ VRAM. Không có GpuSlot giữ model giữa các lần chạy. Huỷ là kill tiến trình con. Chi phí nạp model 10 đến 40 giây mỗi khâu.
- Adapter và venv: configs/pipeline.yaml chọn adapter mặc định cho từng khâu; adapter TTS và adapter dịch còn lấy được từ options.tts.adapter và options.translation.adapter của job. Registry (dubcore/core/registry.py) cho biết adapter thuộc env nào. Mỗi env là thư mục envs/<adapter>/ có requirements ghim phiên bản (ví dụ f5-tts==1.1.22; viXTTS dùng fork thinhlpg/TTS tag 0.1.1), được dựng bằng uv thành /opt/venvs/<adapter> trong image worker-gpu. Runner gọi python của venv đó. Hai adapter không xung đột có thể khai báo cùng một env (ví dụ các adapter âm thanh dùng chung env audio). Adapter chưa cài venv thì registry báo available=false và /system/capabilities không cho chọn.
- Kênh tiến độ: trong tiến trình con, mọi print của thư viện chuyển sang stderr và vào logs/{stage}.log; tiến độ đi trên một fd riêng đã dup, mỗi dòng một JSON. Runner gộp còn tối đa 2 sự kiện stage.progress mỗi giây. Nhờ vậy thư viện in ra stdout không làm hỏng tiến độ.
- Tác vụ lẻ: retranslate, shorten, address_suggest, synthesize, preview vào hàng đợi gpu_interactive. Worker gom các task queued cùng job và cùng model vào một lần chạy, ví dụ python -m dubcore.run synthesize --job-dir /data/jobs/job_7k2m9qxa --segments seg_00012,seg_00015 hoặc python -m dubcore.run shorten --segments seg_00012,seg_00013. retranslate, shorten và address_suggest nạp Qwen2.5-7B (adapter dịch hiện hành, venv qwen25_hf) trong tiến trình con rồi thoát, như khâu translate; address_suggest chạy một lần cho cả job khi speakers/confirm. Vì ma trận phải có trước khâu dịch, address_suggest nằm trên đường chính: thêm một lần nạp Qwen (10 đến 40 giây) cộng thời gian suy luận, hộp Đang chuẩn bị ma trận xưng hô hiện thanh %. Task vẫn chờ khâu đang chạy xong; API trả eta_hint; trang Duyệt phụ đề chỉ báo bằng lời, ví dụ 'Đang dịch câu này' kèm 'Thường mất dưới 30 giây', không nhắc tới model. Worker GPU offline thì tạo task trả 503 GPU_UNAVAILABLE.
- Profile gpu12 (mặc định, GPU 12 GB): faster-whisper large-v3 batch 8, compute_type int8_float16, nạp model căn mốc sau khi giải phóng whisper; Qwen2.5-7B-Instruct bitsandbytes NF4 (adapter qwen25_hf), dự phòng llama.cpp GGUF Q4_K_M (qwen25_gguf); IndexTTS fp16 (cfg tts.fp16=true), áp cho cả IndexTTS2 và 2.5 vì T4 của Colab không hỗ trợ bf16 bằng phần cứng; cần đo lại chất lượng và VRAM của 2.5 ở fp16 trên T4. Profile gpu24: asr batch 16, float16; các khâu khác giữ như gpu12 cho tới khi có số đo.
- Bảng dưới là ƯỚC LƯỢNG cho gpu12, chưa đo. Nguồn: README faster-whisper (large-v2 int8 batch 8 khoảng 4,5 GB trên RTX 3070 Ti), README Demucs (tối thiểu 3 GB, khoảng 7 GB với tham số mặc định) và kích thước model. Trong GĐ1, lúc dựng bộ benchmark, chạy các adapter không phải TTS và các adapter TTS trên clip 2 phút và 10 phút. Runner đo VRAM đỉnh bằng mức dùng toàn GPU qua pynvml mỗi 0,5 giây trừ mức nền đo trước khi gọi tiến trình con (mỗi lúc chỉ một khâu GPU), kèm torch.cuda.max_memory_reserved() do tiến trình con báo làm số dự phòng; ghi job_stages.gpu_peak_mb và elapsed_sec, rồi chốt số vào configs/gpu12.yaml. Ngưỡng chấp nhận: đỉnh mỗi khâu ≤ 10 GB, còn khoảng 2 GB cho CUDA context và phân mảnh.
- | Khâu | Adapter và cấu hình gpu12 | Đỉnh VRAM ước lượng | Bậc hạ khi OOM | |---|---|---|---| | extract | ffmpeg, chạy CPU | 0 | không cần | | separate | htdemucs, shifts 0 | 3–7 GB | giảm segment | | asr | faster-whisper large-v3, batch 8, int8_float16 | 4,5–5,5 GB | batch 4 | | asr (căn mốc) | wav2vec2 của WhisperX, nạp sau khi giải phóng whisper | 1–2 GB | căn mốc trên CPU | | diarize | pyannote speaker-diarization-3.1 | 1–2 GB | giảm batch embedding | | translate | qwen25_hf: Qwen2.5-7B-Instruct NF4, lô 8 câu | 6–7,5 GB | lô 4 câu | | address_suggest, shorten, retranslate (tác vụ lẻ) | qwen25_hf, như translate | 6–7,5 GB | lô 4 câu | | tts | indextts2_vi, indextts25_base, indextts25_vi (fp16) | 5–8 GB | sinh từng câu, xoá cache CUDA sau mỗi câu | | tts | f5tts_vi | 2–3 GB | như trên | | tts | vixtts | 3–4 GB | như trên | | tts | mms_tts_vie (could) | dưới 1 GB | như trên | | mix | ffmpeg, chạy CPU | 0 | không cần |
- OOM: tiến trình con bắt torch.cuda.OutOfMemoryError và lỗi CUDA out of memory của CTranslate2, thoát mã 75. Runner hạ cấu hình 1 bậc theo cột cuối của bảng (khai báo trong profile), chạy lại khâu một lần và ghi config.degraded = true. Vẫn lỗi thì khâu failed với GPU_OUT_OF_MEMORY, details gồm stage, adapter, vram_total_mb và cấu hình đã thử. Lỗi riêng của adapter (REF_TEXT_REQUIRED, INVALID_ADAPTER_PARAMS, ADAPTER_NOT_FOUND, EMPTY_AUDIO...) được ánh xạ về mã khâu canon (lỗi sinh giọng chung là TTS_FAILED), mã gốc giữ trong error.details.adapter_code.
- Khâu dài và mất worker: translate ghi job.json sau mỗi lô (8 câu với gpu12, 4 câu khi hạ bậc), tts ghi sau mỗi 10 câu; chạy lại thì bỏ qua câu đã có kết quả hợp lệ (câu đã có vi; tts/{idx}.wav tồn tại và tts_hash khớp), nên translate mất tối đa 1 lô, tts tối đa 10 câu. Runner kill tiến trình con khi vượt thời gian tối đa của khâu (3 lần độ dài video cộng 10 phút) và báo STAGE_TIMEOUT. Heartbeat mỗi 10 giây vào job_stages.heartbeat_at và worker:gpu:status; quá 30 giây coi là offline. Khi worker khởi động, reconcile đưa khâu running mất heartbeat về pending và đẩy lại một lần; lần hai thì failed với WORKER_LOST.
- Máy dev không GPU: profile dev chọn adapter mock hoặc model nhỏ chạy CPU (whisper base int8, Qwen2.5-0.5B-Instruct hoặc qwen25_gguf, diarize mock, TTS mock sinh âm thanh đúng target_duration). Cùng giao diện adapter nên web và cả luồng chạy được trên laptop.
- Không có GPU tại chỗ: phiên bản 1 dùng chế độ zip theo lô cho Colab hoặc Kaggle. GET /internal/jobs/{job_id}/bundle lấy zip, notebook dựng venv của adapter cần dùng bằng uv từ envs/<adapter>/ rồi chạy dubcore.run cho các khâu GPU liên tiếp với profile gpu12 (T4 16 GB vừa profile này, IndexTTS chạy fp16), POST /internal/jobs/{job_id}/results gửi kết quả về. Ở chế độ này tác vụ lẻ không chạy được. Worker trực tuyến qua Tailscale chỉ làm nếu dư thời gian.

### Truy vết bằng viztracer

Dùng khi gỡ lỗi hoặc tìm chỗ chậm: viztracer ghi lại mọi hàm một job thực sự đi qua, xem dạng dòng thời gian. Không thay metric; thời gian chính thức vẫn lấy từ `elapsed_sec`.

- **Một khâu:** `viztracer -o /data/traces/job_7k2m9qxa_translate.json -m dubcore.run translate --job-dir /data/jobs/job_7k2m9qxa --profile dev`, mở bằng `vizviewer`.
- **Cả job:** đặt `DUB_TRACE=1` thì runner bọc mỗi tiến trình con `dubcore.run` bằng viztracer, mỗi khâu một file. Chỉ bật trên máy dev, không bật ở máy demo.
- **Giữ file nhỏ:** `--include_files dubcore server`, `--max_stack_depth 15`, `--ignore_c_function`; không ghi vết bên trong torch.
- **Từng endpoint:** `make trace-api` chạy `DUB_TRACE=1 pytest server/tests/contract`; fixture trong `conftest.py` ghi một file trace cho mỗi test. Không gắn viztracer làm middleware trên server thật vì request song song sẽ lẫn vào nhau.
- **Lưu trữ:** file trace ở `/data/traces/`, không commit, dọn cùng job.
- **Dùng để:** kiểm flow chart trong kế hoạch có khớp code không, tìm khâu hoặc hàm chậm, xem tác vụ lẻ chờ ở đâu.

### Sơ đồ gọi hàm bằng code2flow

Dùng khi đọc code: code2flow phân tích tĩnh mã Python và vẽ hàm nào gọi hàm nào. Bổ sung cho viztracer: code2flow thấy mọi nhánh nhưng không cần chạy, viztracer chỉ thấy nhánh đã chạy.

- **Cài đặt:** `pip install code2flow` và Graphviz (`apt install graphviz`) để xuất PNG, SVG.
- **Một file hoặc thư mục nhỏ:** `code2flow server/app/core/orchestrator.py -o docs/diagrams/orchestrator.svg`. Không chạy cho cả repo vì hình quá rối.
- **Xoay quanh một hàm:** `code2flow server/app dubcore --target-function advance_job --upstream-depth 1 --downstream-depth 2 -o docs/diagrams/advance_job.svg`.
- **Lọc bớt:** `--exclude-namespaces tests`, `--exclude-functions __init__,__repr__`; gặp file lỗi cú pháp thì thêm `--skip-parse-errors`.
- **Giới hạn:** không lần theo registry adapter, tiến trình con `dubcore.run`, task Celery hay `getattr`, nên sơ đồ đứt ở các chỗ đó. Vẽ riêng từng phía rồi đối chiếu với flow chart trong kế hoạch.
- **Từng endpoint:** `make diagrams` chạy `scripts/diagrams.py`, duyệt `app.routes` và gọi code2flow với `--target-function` cho hàm xử lý của từng endpoint. Tên hàm xử lý phải duy nhất trong repo (ví dụ `approve_address_matrix`, không đặt chung là `approve`).
- **Lưu trữ:** sơ đồ ở `docs/diagrams/`, vẽ lại khi đổi API hoặc cấu trúc lớn; không vẽ trong CI.

### Triển khai

| Môi trường | Cách dựng |
|---|---|
| Máy dev không GPU (laptop từng người) | docker compose -f docker-compose.yml -f docker-compose.dev.yml up chạy postgres, redis, api (uvicorn --reload), worker-cpu và worker-gpu ở chế độ CPU với DUB_PROFILE=dev. configs/dev.yaml chọn adapter mock hoặc model nhỏ: whisper base int8, Qwen2.5-0.5B-Instruct hoặc qwen25_gguf trên CPU, diarize mock, TTS mock sinh âm thanh đúng target_duration. Web chạy npm run dev, Vite proxy /api tới localhost:8000. Dữ liệu ở ./data. Người làm model dựng venv adapter của mình bằng uv từ envs/<adapter>/ và chạy riêng khâu mình: python -m dubcore.run asr --job-dir ./data/jobs/job_7k2m9qxa --profile dev. |
| CI (GitHub Actions) | Mỗi PR: ruff, eslint, tsc, pytest với profile dev chạy đủ 7 khâu mock trên clip 30 giây. Contract test (dubcore/tests/contract): xuất OpenAPI từ FastAPI, sinh lại web/src/api/schema.d.ts bằng openapi-typescript và báo lỗi nếu git diff khác rỗng; kiểm mọi fixture job.json theo schemas/job.schema.json; mọi adapter mock qua cùng bộ test giao diện và registry trả đúng khả năng. Build image api và bản build web. Không tải model thật, không dựng venv TTS. Chạy test credit (mọi nhánh của quote, chuỗi thao tác ngẫu nhiên) rồi python -m app.billing.reconcile --check; test duyệt mọi route khẳng định route nào cũng có dependency quyền. |
| Máy demo có GPU (Docker Compose) | Ubuntu 22.04, driver NVIDIA ≥ 535, Docker và NVIDIA Container Toolkit, GPU 12 đến 24 GB, ổ dữ liệu 500 GB (trống ≥ 200 GB khi dựng). Chạy python scripts/fetch_models.py (cần HF_TOKEN cho pyannote) để tải model vào /data/models và kiểm sha256 theo models.lock.yaml. Image worker-gpu dựng sẵn venv uv của từng adapter từ envs/<adapter>/ ở /opt/venvs/<adapter>. docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d gồm nginx (cổng 80), api, worker-cpu, worker-gpu (reservations.devices gpu), redis, postgres; DUB_PROFILE=gpu12 hoặc gpu24, GPU_MODE=local. Chạy alembic upgrade head, kiểm GET /api/v1/system/capabilities thấy mọi adapter TTS available=true, rồi chạy thử một clip 10 giây qua mọi khâu. Tạo tài khoản quản trị bằng python -m app.users.create --email <email> --role admin vì web không tạo được tài khoản admin; PAYMENT_PROVIDER để mặc định simulated. |
| Colab hoặc Kaggle theo lô (khi không có GPU tại chỗ) | Máy chủ đặt GPU_MODE=batch: orchestrator không đẩy khâu GPU vào Celery mà để job running với thông báo chờ chạy theo lô. Notebook notebooks/colab_batch_runner.ipynb: clone repo, dựng bằng uv venv của adapter cần dùng từ envs/<adapter>/, cache /data/models trên Drive (kiểm sha256 theo models.lock.yaml), tải zip từ GET /internal/jobs/{job_id}/bundle bằng X-API-Key (hoặc lấy zip người vận hành đã chép lên Drive), chạy python -m dubcore.run cho các khâu GPU liên tiếp với --profile gpu12 (IndexTTS fp16 trên T4), rồi gửi zip kết quả về POST /internal/jobs/{job_id}/results. API kiểm job.json theo schema, nhập DB, đặt các khâu done và gọi advance_job. |
| Máy chạy benchmark | Dùng chính máy demo GPU hoặc Colab. Bộ test đặt ở /data/eval/bench/{suite}/. Chạy python -m dubcore.bench run --suite <tên> --presets indextts2_vi,f5tts_vi,vixtts rồi score và report; kết quả ghi vào /data/eval/runs/{run_id}/. Bảng baseline mọi adapter TTS ra ở cuối GĐ1; từ khi fine-tune bản chính trong GĐ2, mỗi checkpoint indextts25_vi chạy benchmark tự động. |
| Sao lưu và chuyển máy | scripts/backup.sh: pg_dump -Fc ra backups/db_YYYYMMDD.dump và tar --zstd /data ra backups/data_YYYYMMDD.tar.zst (bỏ qua source_44k.wav, tts/tmp, mix và /data/models vì tải lại được bằng fetch_models.py), kèm file sha256. scripts/restore.sh: giải nén /data, pg_restore --clean, alembic upgrade head, chạy fetch_models.py, rồi gọi /api/v1/health. Dùng để chuyển job mẫu từ máy dev sang máy GPU ngày bảo vệ; chạy hằng tuần từ cuối GĐ2. |
| Ngày bảo vệ | Dựng máy demo trước ít nhất 1 ngày bằng restore.sh hoặc scripts/seed_samples.py. Có sẵn 3 đến 5 job mẫu completed (is_sample true): tiếng Trung nhiều nhân vật (có ma trận xưng hô đã duyệt), tiếng Anh, và một job có nhiều lượt r{n} sinh bằng các adapter TTS khác nhau để nghe so sánh từ file output. Kiểm tra /api/v1/health trước giờ trình bày, chuẩn bị clip 30 đến 60 giây để chạy trực tiếp và video quay màn hình làm dự phòng. scripts/seed_samples.py dựng sẵn quantri@example.com, Minh Anh (12 credit, sở hữu job mẫu) và dữ liệu cho khu quản trị, rồi chạy python -m app.billing.reconcile --check. Mọi đơn mua là thanh toán thử, giao diện ghi rõ. |

### Yêu cầu phi chức năng

| Khía cạnh | Mục tiêu | Cách làm |
|---|---|---|
| Tốc độ xử lý | Mỗi phút phim xử lý ≤ 6 phút trên GPU 12 GB và ≤ 3 phút trên GPU 24 GB với adapter TTS mặc định và duration_mode 2, không tính thời gian chờ hàng đợi. Clip demo 1 phút xong dưới 5 phút. | Nạp model tốn 10 đến 40 giây mỗi khâu GPU, khoảng 2 phút mỗi job. tts là khâu chậm nhất nên mặc định mức 2 (sinh một lần); mức 1 sinh hai lần. Ghi elapsed_sec từng khâu kèm adapter; đo thật trong GĐ1 và chỉnh mục tiêu nếu cần; bảng baseline cuối GĐ1 ghi thời gian của từng adapter TTS. |
| Giới hạn đầu vào | File ≤ 500 MB, media ≤ 600 giây, chỉ mp4, mkv, mov, webm, phải có luồng audio. Tối đa 5 job queued và running toàn hệ thống và 2 job mỗi tài khoản; awaiting_speakers và awaiting_review không tính. | Nginx client_max_body_size 520m. API kiểm tra QUEUE_FULL và DISK_FULL trước khi nhận file, chạy ffprobe ngay sau khi nhận. Trang Tải lên và xử lý kiểm tra đuôi và dung lượng ngay trong trình duyệt, trước khi gửi. |
| Độ phản hồi API | GET thường p95 < 200 ms; GET segments 1000 câu < 500 ms; PATCH segment < 300 ms; sự kiện tới trình duyệt chậm < 2 giây. | API không chạy việc nặng, trừ ffmpeg cắt mẫu giọng có timeout 15 giây và dọn dẹp chỉ xoá file. Index (job_id, start_sec). SSE đọc XREAD BLOCK, Nginx tắt buffering, stage.progress tối đa 2 lần mỗi giây. |
| Trình sửa với video dài | 300 đến 400 câu (tối đa 1000) hiện trong < 2 giây, cuộn mượt, cập nhật một câu không tải lại cả danh sách. | Tải hết segments một lần, dùng danh sách ảo, áp segment.updated vào cache TanStack Query theo từng câu. Mỗi lần sửa chỉ PATCH lời tiếng Việt của một câu. |
| Huỷ job | Job running dừng hẳn trong ≤ 5 giây sau khi API trả 202. | Runner kiểm tra cờ cancel:{job_id} mỗi giây, gửi SIGTERM, sau 3 giây gửi SIGKILL. File ghi nguyên tử nên không để lại file dở. |
| Phục hồi khi worker chết | Worker tự khởi động lại trong ≤ 1 phút; job đi tiếp từ khâu dở, translate mất tối đa 1 lô, tts tối đa 10 câu. /health báo GPU offline sau 30 giây không có heartbeat. | Docker restart unless-stopped, acks_late, heartbeat 10 giây. Reconcile khi khởi động: khâu running có heartbeat cũ hơn 30 giây về pending và được đẩy lại một lần, lần hai thì failed với WORKER_LOST. attempt khớp DB để không chạy trùng. |
| Bộ nhớ GPU | Đỉnh mỗi khâu, với mọi adapter, ≤ 10 GB ở profile gpu12; chỉ một model trong VRAM tại một thời điểm. | Tiến trình con cho mỗi khâu; trong GĐ1 đo gpu_peak_mb thật bằng mức dùng toàn GPU trừ mức nền, kèm torch.cuda.max_memory_reserved() làm số dự phòng, rồi chốt cấu hình; OOM tự hạ 1 bậc rồi chạy lại một lần. |
| Chất lượng âm thanh và thời lượng | Bản mix đạt -16 LUFS ± 1 LU; tổng speed × post_stretch × atempo của mỗi câu ≤ 1.3; ≥ 90% câu có sai lệch thời lượng trong 10%. | loudnorm ở mix với mục tiêu đặt trong configs/pipeline.yaml, metric đọc cùng giá trị. Lớp thời lượng dùng chung cho mọi adapter, độ dài đo bằng speech_span(path, top_db=40). Câu vẫn dài hơn khe thì gắn too_long để khâu dịch rút gọn. Số đo ghi vào job_metrics theo tts_adapter. |
| Dung lượng lưu trữ | Mỗi job 10 phút chiếm khoảng 1 đến 2 GB; /data/models khoảng 60 đến 80 GB cho mọi adapter. Ổ dữ liệu 500 GB. Từ chối upload khi đĩa trống < 20 GB (507 DISK_FULL); khi < 50 GB, /health trả checks.disk là low, status degraded và trang Hệ thống cảnh báo. | Dọn video cũ hơn 14, 30 (mặc định) hoặc 60 ngày, chạy thử trước để xem dung lượng sẽ giải phóng. Dọn thường chỉ xoá source_44k.wav, tts/tmp/, mix/ và output cũ, giữ stems, tts, refs để vẫn sửa được. Dọn sâu = archive: POST /system/cleanup với archive true xoá thêm stems/, tts/, refs/ và đặt archived. |
| Lưu vết | 100% khâu có logs/{stage}.log và dòng job_stages ghi adapter, model, config, elapsed_sec, gpu_peak_mb. Mọi lỗi có code, message, details; lỗi do adapter có details.adapter_code. | Print của thư viện đi vào stderr và logs/{stage}.log, tiến độ đi kênh riêng. Log của runner dạng JSON lines có job_id, stage, idx; log chỉ xem trên máy chủ, giao diện không có trang xem log. job_events lưu các lần chuyển trạng thái. |
| Tái lập kết quả | Cùng video, cấu hình và adapter thì ra cùng câu thoại và bản dịch; thời lượng câu TTS giữa hai lần chạy lệch ≤ 5%. | requirements ghim phiên bản trong envs/<adapter>/, model ghim sha256 trong models.lock.yaml, seed cố định, temperature dịch 0.2 đến 0.3, cấu hình thực dùng và adapter lưu vào job_stages.config và job_stages.adapter. |
| Bảo mật và quyền riêng tư | Mọi route ngoài danh sách công khai (/health, /health/live, POST /auth/login, POST /auth/register, POST /admin/auth/login, GET /billing/packs, webhook thanh toán, các route chấm MOS) cần cookie phiên hoặc X-API-Key; router quản trị cần vai trò admin; tài nguyên của người khác trả 404; không có path traversal; chỉ chạy trong LAN. | Đường dẫn file suy từ ID. consent_note bắt buộc cho voices. MOS chỉ lưu biệt danh, xoá theo mã trả lời người nghe đưa (DELETE /admin/eval/mos/responses/{response_code}). Clip phim chỉ dùng đoạn ngắn cho nghiên cứu, không công khai video kết quả. |
| Kiểm thử | CI xanh trên mọi PR trước khi merge; 7 khâu chạy profile dev trên clip 30 giây trong < 3 phút; mỗi chức năng must có kịch bản nghiệm thu ngắn; adapter mới phải qua contract test trước khi vào registry. | Mock từng khâu; contract test OpenAPI khớp kiểu TypeScript, job.schema.json khớp fixture và giao diện adapter; kịch bản trong docs/acceptance/ chạy lại trước các mốc CLI đầu-cuối (trong GĐ1), web MVP (cuối GĐ1), cổng kiểm tra sau bản fine-tune thử (trong GĐ2) và đóng băng (cuối GĐ3). |
| Ổn định cho demo | Từ GĐ3, ≥ 90% job thành công trên bộ test; đóng băng tính năng cuối GĐ3; ngày bảo vệ có ≥ 3 job mẫu completed; khôi phục máy demo từ bản sao lưu trong < 1 giờ. | Chạy benchmark cả bộ test hằng tuần từ cuối GĐ2; seed_samples.py; thử restore.sh ít nhất một lần trước ngày bảo vệ; video quay màn hình làm dự phòng. |
| Toàn vẹn sổ credit | Với mọi tài khoản, users.balance bằng SUM(credit_ledger.amount) và bằng balance_after của dòng mới nhất. | python -m app.billing.reconcile --check chạy lúc worker khởi động, trong CI và sau seed; lệch thì CI đỏ và log worker ghi cảnh báo. Trang Hệ thống không có khối đối soát credit. |
| Số dư không âm | balance và balance_after không dưới 0, kể cả khi 20 yêu cầu tạo video cùng lúc. | Khoá dòng users FOR UPDATE trong transaction giữ credit, cộng CHECK balance >= 0 và balance_after >= 0. |
| Mỗi sự kiện tiền ghi một lần | Celery giao lặp, runner gọi lại, bấm hai lần hay webhook lặp đều không ghi sổ hai lần. | idempotency_key UNIQUE trong credit_ledger (hold:, charge:, release:, order:, adjust:, reversal:) cùng trạng thái của khoản giữ và đơn. |
| Sổ chỉ thêm dòng | credit_ledger, admin_audit_log, pricing_settings không bị sửa hay xoá. | Role ứng dụng dub_app chỉ có SELECT, INSERT trên ba bảng này, cộng trigger chặn UPDATE và DELETE. |
| Phân quyền | User không gọi được /admin, không đọc được tài nguyên của người khác; frontend người dùng không chứa mã quản trị. | Dependency quyền theo router, get_owned_job và get_owned_voice dùng chung, test duyệt mọi route; ESLint boundaries tách src/user và src/admin, khu quản trị là chunk nạp lười. |
| Mật khẩu | Mật khẩu băm argon2id (khoảng 100–200 ms mỗi lần), không ghi mật khẩu vào log. | Đăng nhập sai chậm 1 giây, câu lỗi chung Email hoặc mật khẩu chưa đúng; sai 3 lần liên tiếp thì tạm dừng 1 phút (login_attempts), cộng giới hạn theo IP; đặt lại mật khẩu (script hoặc link email 30 phút) hay khoá tài khoản tăng session_version để thu hồi mọi phiên. |
| Hiệu năng credit | Giữ credit làm POST /jobs chậm thêm dưới 20 ms; GET /credits/balance p95 dưới 50 ms; trang lịch sử 20 dòng dưới 100 ms. | Transaction ngắn, khoá theo thứ tự cố định jobs rồi users; index (user_id, seq DESC) cho credit_ledger. |
| Tiền và thời điểm | Tiền và credit là số nguyên; thời điểm lưu UTC, 'hôm nay' và 'tháng này' tính theo Asia/Ho_Chi_Minh. | Trường tiền kết thúc bằng _vnd, frontend tự hiển thị 279.000đ. |
| Độ trễ ma trận xưng hô | address_suggest cho video 10 phút xong trong ≤ 2 phút khi GPU rảnh; PUT ô ma trận < 300 ms. | Chạy ở gpu_interactive nên đi trước khâu của job khác; một lần nạp Qwen cho cả job; hộp xử lý báo tiến độ bằng lời. Đo thật trong GĐ1. |
| Kiểm thử credit | Có bảng test cho mọi nhánh của quote và test chuỗi thao tác ngẫu nhiên (tạo, huỷ, lỗi, chạy lại, mua, điều chỉnh), sau mỗi chuỗi reconcile báo khớp. | Chạy trong CI với profile dev; trước khi đóng băng cuối GĐ3, kiểm thử chéo luồng credit và khu quản trị. |

### Lựa chọn công nghệ

| Chọn | Phương án khác | Lý do |
|---|---|---|
| React 18 + Vite + TypeScript cho web | Gradio, Streamlit, Next.js | Trình sửa phụ đề cần danh sách ảo, trình phát đồng bộ và cập nhật realtime, Gradio và Streamlit làm khó. Vite build ra file tĩnh cho Nginx, không cần SSR. Gradio chỉ còn là công cụ thử nội bộ nếu cần trước khi web MVP chạy được trong GĐ1. |
| Mantine + TanStack Query + @tanstack/react-virtual | MUI, Ant Design; Redux | Mantine có sẵn bảng, form, thông báo. TanStack Query lo cache và nhận cập nhật từ SSE nên không cần Redux. Danh sách ảo giữ trình sửa mượt với 1000 câu. |
| Kiểu TypeScript sinh bằng openapi-typescript | Viết tay kiểu TypeScript | Backend và frontend làm song song mà không lệch hợp đồng; CI so file sinh ra với file trong repo. |
| FastAPI + Uvicorn + Pydantic v2 | Flask, Django REST Framework | Async hợp với SSE và upload lớn, tự sinh OpenAPI, cùng Python với code ML. |
| Celery 5 + Redis 7 với 3 hàng đợi cpu, gpu, gpu_interactive | RQ, Dramatiq, arq | Định tuyến nhiều hàng đợi, acks_late, queue_order_strategy priority để tác vụ lẻ đi trước; tài liệu nhiều. |
| SSE + Redis Stream | WebSocket, Redis pub/sub, polling | Chỉ cần một chiều. Stream giữ 1000 sự kiện để gửi bù theo Last-Event-ID, pub/sub mất sự kiện khi rớt kết nối. Polling 3 giây làm dự phòng. |
| PostgreSQL 16 + SQLAlchemy 2 + Alembic | SQLite, MongoDB | API và hai worker cùng ghi nên cần khoá hàng FOR UPDATE; JSONB cho options, words, error; Alembic quản lý thay đổi lược đồ khi cả nhóm cùng sửa. |
| Mỗi khâu chạy trong tiến trình con | Giữ model trong worker (GpuSlot), dịch vụ model riêng như Triton | Giải phóng VRAM chắc chắn, huỷ bằng kill, cô lập crash, chạy được bằng python của venv khác nhau, cùng một CLI cho worker, Colab, test và benchmark. Đổi lại tốn 10 đến 40 giây nạp model mỗi khâu. |
| Adapter + registry + configs/pipeline.yaml và profile | Gọi thẳng model trong code khâu | Thay model bằng cấu hình, cắm nhiều TTS, checkpoint fine-tune chỉ là thêm một mục registry, mọi adapter chạy chung bộ benchmark. Hệ thống chạy được đầu-cuối với model có sẵn trước khi fine-tune xong. Chỉ adapter TTS và dịch lộ ra web qua options, các khâu khác chọn bằng cấu hình máy chủ. |
| uv, mỗi adapter khai báo env trong envs/<adapter>/ | pip + requirements.txt trong một venv chung, conda, poetry | Thư viện TTS xung đột phụ thuộc với nhau (IndexTTS, F5-TTS, fork XTTS); uv dựng venv nhanh, requirements ghim phiên bản giúp tái lập trên máy demo và Colab. |
| Model tải trước vào /data/models, ghim sha256 trong models.lock.yaml | Để thư viện tự tải từ Hugging Face lúc chạy | Máy demo không phụ thuộc mạng, biết chắc checkpoint nào đã chạy, adapter chỉ nhận đường dẫn cục bộ. |
| Qwen2.5-7B-Instruct, bitsandbytes NF4 (adapter qwen25_hf) | vLLM, AWQ, Ollama, llama.cpp | Nạp và giải phóng gọn trong tiến trình con, khoảng 6 GB. vLLM giữ trước phần lớn VRAM và khởi động lâu. llama.cpp GGUF Q4_K_M (qwen25_gguf) là dự phòng và chạy được trên CPU cho máy dev. |
| Ma trận xưng hô do người dùng duyệt trước khi dịch | Để LLM tự chọn xưng hô từng câu; sửa xưng hô từng câu sau khi dịch | Tiếng Việt cần từ gọi theo quan hệ; một bảng nhỏ theo cặp nhân vật dễ sửa hơn hàng trăm câu. Gợi ý tự động (address_suggest) dùng chính Qwen của khâu dịch nên không thêm model. Hậu kiểm gắn Cần kiểm tra khi câu lệch ma trận. |
| FileResponse có hỗ trợ Range | X-Accel-Redirect, MinIO | Đủ cho một máy và vài người dùng, ít cấu hình. X-Accel-Redirect nằm ngoài phạm vi phiên bản 1. |
| Tài khoản email, cookie ký (session, admin_session) + X-API-Key | Một mật khẩu quản trị chung cho cả nhóm, bảng sessions, OAuth, basic auth ở Nginx, tham số ?api_key | Mỗi người dùng có video và credit riêng nên cần tài khoản có vai trò user và admin. Cookie ký bằng itsdangerous kèm session_version nên không cần bảng sessions mà vẫn thu hồi được mọi phiên khi đổi mật khẩu hoặc khoá. Cookie quản trị tách riêng, hạn ngắn, SameSite=Strict. Cùng origin nên EventSource và thẻ video tự gửi cookie. Key trên URL bị ghi vào log. |
| Sổ credit chỉ thêm dòng + khoản giữ tạm (CreditService) | Cột số dư sửa trực tiếp; trừ credit khi video xong | Giữ tạm lúc tạo video chặn số dư âm khi nhiều yêu cầu cùng lúc; người dùng chỉ trả cho video thành công vì sự cố hay huỷ thì hoàn đúng số đã giữ. Sổ có balance_after và idempotency_key nên đối soát và giải thích được từng thay đổi. |
| Thanh toán mô phỏng qua lớp PaymentProvider | Tích hợp cổng thanh toán thật ngay từ đầu | Đồ án không thu tiền thật; giao diện luôn ghi 'Thanh toán thử'. Mọi đường thành công đi qua complete_order nên thêm cổng sandbox (could) không phải đổi sổ credit. |
| ID tiền tố + 8 ký tự base32 thường | ULID, UUID4, số tự tăng | Ngắn, dễ đọc trong log và URL, không lộ số lượng bản ghi. Dùng bảng chữ Crockford (0-9 và chữ cái trừ i, l, o, u), 40 bit ngẫu nhiên, kiểm tra trùng khi tạo. |
| Docker Compose + NVIDIA Container Toolkit | Kubernetes, cài thẳng bằng venv hoặc conda | Một máy, cần môi trường CUDA giống nhau giữa máy dev, máy demo và máy thuê. Kubernetes thừa với nhóm 3 người. |
| Nginx làm reverse proxy | Caddy, Traefik | Xử lý tốt upload lớn và SSE, tài liệu nhiều. |
| Zip theo lô cho Colab, Kaggle | Worker trực tuyến qua Tailscale, ngrok | Colab hay ngắt phiên và khó mở kết nối vào; zip không cần mạng riêng. Tailscale để làm nếu dư thời gian. |
| Log ra file (stderr tiến trình con + JSON lines của runner) + bảng job_events | ELK, Loki + Grafana, Sentry | Đủ cho một máy, đọc thẳng file trên máy chủ, không thêm dịch vụ phải vận hành. |

### Rủi ro phần hệ thống

Xung đột thư viện giữa các adapter (WhisperX, pyannote, IndexTTS, F5-TTS, XTTS, transformers) làm không cài chung được.Mỗi adapter khai báo env riêng trong envs/<adapter>/ với requirements ghim phiên bản (f5-tts==1.1.22, fork thinhlpg/TTS tag 0.1.1), venv dựng bằng uv; dựng image worker-gpu đủ venv sớm trong GĐ1; CLI đầu-cuối phải chạy được sớm trong GĐ1, trước khi nối web MVP với API thật.

Thư viện TTS in ra stdout làm hỏng kênh tiến độ, hoặc mỗi adapter báo lỗi theo kiểu riêng.Mọi print chuyển sang stderr vào logs/{stage}.log, tiến độ đi trên fd riêng; runner ánh xạ mã lỗi adapter về mã khâu canon (thêm TTS_FAILED) và giữ mã gốc trong error.details.adapter_code; contract test bắt mọi adapter tuân theo giao diện.

Thiếu VRAM hoặc OOM trên GPU 12 GB, nhất là translate và tts.Một model trong VRAM tại một thời điểm, Qwen NF4, IndexTTS fp16, profile gpu12, hạ 1 bậc khi OOM, đo thật trong GĐ1 cho từng adapter; dự phòng thuê GPU 24 GB theo giờ.

Không có GPU ổn định đúng lúc (Colab ngắt phiên, hết hạn mức Kaggle, máy lab bận).Chế độ zip theo lô; máy dev chạy được cả luồng bằng mock; thuê máy GPU chạy Docker Compose cho ngày demo; sao lưu và khôi phục bằng backup.sh, restore.sh.

Celery giao trùng task dài hoặc mất task khi worker chết.acks_late, visibility_timeout 6 giờ, task chỉ chạy khi khâu pending và attempt khớp DB, reconcile khi worker khởi động, ghi file nguyên tử.

Lệch dữ liệu giữa job.json và PostgreSQL.Một bên ghi tại một thời điểm: web chỉ sửa khi job không queued hay running (409 JOB_NOT_REVIEWABLE). Xuất DB ra job.json trước khâu khi data_version > json_version, nhập sau khâu, kiểm JSON Schema ở cả hai chiều. Danh sách trường xuất ra job.json (vi_edited, vi_max_chars, tts_stale, addressee, translation.stale, address_matrix, tts.target_duration, tts.duration_mode, tts.hash) ghi rõ trong job.schema.json và fixture.

Tích hợp muộn vì ba người làm song song.Chốt job.json, OpenAPI và giao diện adapter ở đầu GĐ1; CLI đầu-cuối chạy được trong GĐ1; hệ thống chạy qua web cùng bảng baseline cuối GĐ1; contract test trong CI; merge vào main hằng tuần và chạy clip mẫu.

Cổng kiểm tra sau bản fine-tune thử thất bại hoặc checkpoint fine-tune kém.indextts2_vi và các adapter có sẵn (f5tts_vi, vixtts) vẫn chạy cả hệ thống; mức 3 chỉ hiện khi /system/capabilities liệt kê; benchmark tự động cho từng checkpoint để phát hiện sớm; nếu trễ thì cắt web theo MVP tối thiểu.

Câu tiếng Việt thành chuỗi token quá dài với tokenizer tiktoken gốc của IndexTTS 2.5, làm chậm hoặc giảm chất lượng fine-tune.IndexTTS 2.5 (commit d9e41aa) đã có 'vi' trong LANGUAGES (chỉ số 19) và hàng lang_embedding cho tiếng Việt, nên không thêm token hay hàng embedding mới. Đo số token trung bình mỗi âm tiết Việt với tiktoken gốc trong GĐ1; chỉ mở rộng file .tiktoken và text_embedding khi chuỗi quá dài.

Video không thoại, chỉ có nhạc, hoặc ngôn ngữ khác en và zh làm các khâu sau ra rác.asr báo NO_SPEECH_DETECTED hoặc LANGUAGE_NOT_SUPPORTED, web gợi ý chọn ngôn ngữ thủ công; bộ test có clip chỉ có nhạc; điểm dừng awaiting_speakers, awaiting_review và cờ low_confidence, overlap để sửa tay.

Phạm vi web phình to, lấn thời gian nghiên cứu.Làm web MVP trong GĐ1 trước (tạo job, tiến độ, danh sách, Thông tin nhân vật, Ma trận xưng hô, sửa bản dịch, duyệt, kết quả, health, đăng nhập); phần còn lại (web theo prototype và API tương ứng) làm trong GĐ2; cắt theo thứ tự cắt, bắt đầu từ các could mới của tài khoản và thanh toán (cổng sandbox, xác thực hai lớp, email) rồi tới tắt tiếng từng track, gộp nhân vật, Rút gọn giúp tôi, biểu đồ Trang chủ, dọn dẹp, import, hoá đơn, các trang quản trị phụ, thư viện giọng, trang hệ thống.

Hết đĩa vì file WAV trung gian, các lượt r{n} so sánh adapter và model của nhiều adapter.Dọn dẹp có giới hạn, dọn sâu bằng archive; từ chối upload khi đĩa trống < 20 GB; /health trả checks.disk low khi < 50 GB; /data/models không đưa vào bản sao lưu.

Lạm dụng clone giọng, bản quyền clip phim, lộ dữ liệu người chấm.Chỉ chạy trong LAN có đăng nhập; consent_note bắt buộc; chỉ dùng đoạn ngắn cho nghiên cứu, không công khai video kết quả; MOS chỉ lưu biệt danh và xoá bằng script theo yêu cầu.

Model bị giới hạn truy cập hoặc giấy phép (pyannote cần HF token, giấy phép Qwen, IndexTTS, checkpoint cộng đồng tiếng Việt, dữ liệu phi thương mại) và tải chậm khi dựng máy demo.scripts/fetch_models.py tải trước vào /data/models và kiểm sha256 theo models.lock.yaml; HF_TOKEN trong .env, không commit; ghi giấy phép từng model vào báo cáo; giữ bản sao /data/models trên ổ ngoài.

Chế độ theo lô thủ công chậm và dễ nhầm job.Notebook một luồng chạy hết các khâu GPU; API kiểm job_id và job.json theo schema khi nhận results; chỉ dùng khi thiếu GPU, demo chính chạy GPU tại chỗ.

Thời gian xử lý dài làm hội đồng phải chờ.Clip demo 30 đến 60 giây, job mẫu đã xong, mặc định duration_mode 2, hiện tiến độ từng khâu và vị trí hàng đợi.

Credit được ghi ở nhiều chỗ làm số dư lệch sổ.Chỉ CreditService ghi; quyền DB và lint chặn; reconcile --check trong CI.

Khoản giữ kẹt ở held vì worker chết hoặc job đứng.Reconcile lúc worker khởi động đánh dấu job mồ côi failed theo luồng hiện có và release; --fix cho trường hợp còn lại; reconcile --check trong CI và log worker.

Trừ hoặc hoàn hai lần.idempotency_key UNIQUE theo hld_ và ord_, khoá jobs và orders FOR UPDATE.

Deadlock giữa orchestrator và API.Thứ tự khoá cố định jobs rồi users; transaction ngắn.

Route mới quên kiểm quyền.Dependency theo router, get_owned_job dùng chung, test duyệt mọi route.

Tạo nhiều tài khoản để lấy credit tặng.Giới hạn đăng ký theo IP; bật F57 thì chỉ tặng khi xác minh email; signup_bonus chỉnh được.

Lợi dụng tạo lại miễn phí để có bản lồng tiếng khác.Miễn phí chỉ khi từ tts hoặc mix với khoá giọng đã trả; đổi giọng hay chạy từ trước tts đều tính giá.

Hội đồng hiểu nhầm là thu tiền thật hoặc giao diện giống công ty thanh toán.Nhãn 'Thanh toán thử' khắp nơi, hoá đơn ghi rõ là hoá đơn minh hoạ, không phải hoá đơn thuế, không dùng tên hay logo thật. Báo cáo ghi rõ đây là thanh toán mô phỏng.

Phần tài khoản, credit và khu quản trị thêm khoảng 22 ngày công cho web và backend, có thể đè lên fine-tune.Lịch fine-tune giữ nguyên; không dời cổng kiểm tra sau bản fine-tune thử và đóng băng cuối GĐ3; could mới đứng đầu thứ tự cắt; F41, F48, F49, F50–F54 và F60–F64 không bao giờ bị cắt.

Thời lượng trình duyệt đọc khác ffprobe làm giá lệch.expected_credits; chỉ báo 409 PRICE_CHANGED khi giá máy chủ cao hơn.

Cookie quản trị bị lộ hoặc dò mật khẩu quản trị.admin_session 8 giờ SameSite=Strict, tạm dừng 1 phút sau 3 lần sai và giới hạn theo IP, TOTP 6 số bắt buộc, audit admin.login.

address_suggest suy luận sai người nghe hoặc quan hệ (cảnh nhiều người, câu nói với cả nhóm, nhân vật chưa rõ tuổi), làm cả cặp dùng sai từ gọi.Người dùng xem và sửa ma trận trước khi dịch, mỗi ô có số câu và nút Về gợi ý; hậu kiểm gắn address_mismatch để Duyệt phụ đề hiện Cần kiểm tra; đo độ đúng người nghe và tỉ lệ dùng đúng xưng hô trên bộ test có nhãn tay.

Ma trận xưng hô chặn khâu dịch: job không dịch được khi address_suggest lỗi hay chậm, và mỗi job thêm một lần nạp Qwen.Làm awaiting_speakers, endpoint ma trận và address_suggest sớm trong GĐ1 (bản đơn giản), hoàn thiện trong GĐ2; address_suggest lỗi thì ma trận vẫn ready với từ mặc định (tôi, bạn) để người dùng tự điền; chạy ở gpu_interactive để đi trước khâu của job khác.

### Ngoài phạm vi phiên bản 1

- Worker GPU trực tuyến qua Tailscale (cùng STORAGE_MODE=http và WORKER_TOKEN): chỉ làm nếu dư thời gian, ghi lại trong ADR.
- X-Accel-Redirect; file trả qua FileResponse có Range.
- Idempotency-Key cho endpoint không liên quan tiền và bảng idempotency_keys chung; các endpoint đó dựa vào việc web khoá nút ngay sau khi bấm.
- Watchdog, hết hạn đơn và đối soát credit chạy theo Celery beat; thay bằng reconcile khi worker khởi động, xử lý theo sự kiện và script. Không dùng Celery beat.
- Nhân bản job và POST /jobs/{job_id}/clone; so sánh cấu hình và adapter TTS bằng rerun và output/r{n}.
- GpuSlot giữ model trong tiến trình worker và check_cancel kiểu hợp tác.
- Hạ cấu hình nhiều bậc khi OOM; chỉ hạ 1 bậc rồi chạy lại một lần.
- Tuỳ chọn options.separate; mix luôn cần stems/bgm.wav.
- Chọn adapter cho extract, separate, asr, diarize và mix trên web; các khâu này chọn adapter bằng cấu hình máy chủ.
- Các endpoint /system/queue, /outputs/{output_id}/download, /voices/{id}/preview, /retry, /resume.
- Tham số ?api_key, basic auth ở Nginx, AUTH_ENABLED.
- Đầu vào audio thuần (wav, mp3), video dài hơn 10 phút hoặc lớn hơn 500 MB, ngôn ngữ nguồn ngoài Anh và Trung.
- Chạy nhiều job song song trên GPU, nhiều GPU, Kubernetes, MinIO hoặc S3.
- Tạo bộ MOS trên web; bộ MOS chỉ tạo bằng script. Lượt trả lời xoá theo mã người nghe đưa.
- Snapshot job.json sau từng khâu, Flower, ELK, Grafana.
- Mở dịch vụ ra Internet, HTTPS công khai, công bố video kết quả, gửi email thật ra Internet (máy demo dùng hộp thư thử cục bộ).
- Lip-sync, chỉnh khẩu hình, lồng tiếng thời gian thực.
- Thu tiền thật, cổng thanh toán production, lưu hay xử lý số thẻ; sandbox chỉ là could (F59).
- Hoá đơn giá trị gia tăng, hoá đơn điện tử, kế toán; hoá đơn chỉ là hoá đơn minh hoạ của thanh toán thử.
- Hoàn tiền thật về thẻ hoặc ví, chargeback; 'Đã hoàn tiền' chỉ là trạng thái ghi sổ.
- Nhiều loại tiền, thuế, mã giảm giá, thuê bao, chuyển credit giữa tài khoản.
- Đăng nhập Google hoặc Facebook, SSO, đổi email trên web, tự xoá tài khoản trên web.
- Trang Tài khoản: đổi tên và đổi mật khẩu trên web; đổi mật khẩu bằng script set_password hoặc quên mật khẩu qua email.
- Chọn nhiều bản giọng (chip Bản theo run_no) trên web; các lượt r{n} chỉ so sánh từ CLI và benchmark.
- Tải phụ đề (SRT, VTT) và ZIP trên web; web chỉ tải video MP4.
- Thẻ chất lượng trên web; GET /jobs/{job_id}/metrics và run_no nội bộ chỉ phục vụ chương đánh giá.
- Tab Xem trước, Thông tin video và Làm lại một bước trên web; rerun vẫn có ở API cho Lồng lại.
- Công tắc xưng hô Tự động hay Tự chỉnh; ma trận luôn được duyệt.
- Tự xưng đổi theo người nghe; mỗi nhân vật chỉ một từ tự xưng.
- Bảng sessions và thu hồi từng phiên; chỉ thu hồi tất cả bằng session_version.
- Vai trò chi tiết hơn user và admin, nhóm dùng chung credit; quản trị viên sửa video hay đăng nhập thay người dùng.

WEB-END

## Checklist theo giai đoạn

Tick vào việc đã xong. Trạng thái được lưu cho cả nhóm.

Đang kết nối…

METRIC-START

## Bộ metric đo hệ thống

42 metric chất lượng và 13 metric hệ thống. Mũi tên ↑ là cao hơn tốt hơn, ↓ là thấp hơn tốt hơn, ◎ là càng gần mục tiêu càng tốt. Mục tiêu là đề xuất ban đầu, sẽ chỉnh sau khi có bảng baseline cuối giai đoạn 1.

### Chất lượng từng khâu

separate

| Metric | Công cụ | Dữ liệu | Mục tiêu | Khi đo | Ưu tiên |
|---|---|---|---|---|---|
| SI-SDR và SI-SDRi của stem vocals ↑ — SI-SDR(ŝ,s) = 10·log10(‖αs‖² / ‖αs − ŝ‖²), với α = ⟨ŝ,s⟩/‖s‖². ŝ là stems/vocals.wav, s là giọng sạch đã dùng để trộn. SI-SDRi = SI-SDR(ŝ,s) − SI-SDR(hỗn hợp,s). Đo ở 16 kHz mono, báo tách theo SNR trộn và theo ngôn ngữ. | torchmetrics ScaleInvariantSignalDistortionRatio(zero_mean=True) (Apache 2.0) hoặc tự viết bằng numpy. Đối tượng đo: demucs --two-stems=vocals với -n htdemucs và htdemucs_ft. | sep_v1: 30 hỗn hợp tổng hợp dài 20 giây. Giọng sạch từ LibriSpeech test-clean (en, CC BY 4.0) và AISHELL-1 test (zh, Apache 2.0). Nhạc từ phần music của MUSAN (CC BY 4.0). Trộn ở SNR -5, 0, +5 dB. Không dùng MUSDB18 vì stem vocals của bộ này là giọng hát, không đại diện cho thoại phim. | Đề xuất: SI-SDR vocals ≥ 10 dB và SI-SDRi ≥ 8 dB ở SNR 0 dB. Hiệu chỉnh sau baseline. | Mỗi lần chạy bench run --suite separate. Baseline trong GĐ1, chốt cuối GĐ1, đo lại cuối GĐ3. | [Should] |
| SI-SDR của stem bgm ↑ — Cùng công thức SI-SDR, áp cho stems/bgm.wav so với nhạc nền gốc trước khi trộn. Chỉ số này quan trọng vì bgm đi thẳng vào bản lồng tiếng: bgm bẩn thì tiếng thoại gốc lọt ra. | torchmetrics ScaleInvariantSignalDistortionRatio hoặc numpy. | sep_v1. | Đề xuất: ≥ 10 dB ở SNR 0 dB. | Mỗi lần chạy bench run --suite separate. | [Should] |
| Thoại gốc lọt vào bgm trên phim thật ↓ — Số từ ASR nhận được trên stems/bgm.wav mỗi phút. Chỉ đếm từ có word.probability ≥ 0.5. Không cần nhãn, dùng được trên clip thật. | faster-whisper large-v3 với word_timestamps=True. | e2e_v1 (3 đến 5 clip phim thật). | Đề xuất: ≤ 5 từ mỗi phút. | Mỗi lần bench run --suite e2e. | [Could] |
| ΔWER do tách nguồn ↓ — WER(ASR trên stems/vocals.wav) − WER(ASR trên audio gốc). Kiểm tra tách nguồn không làm ASR kém đi. | jiwer + faster-whisper large-v3. | asr_v1. | Đề xuất: ≤ 0 điểm %. | Khi đổi model tách nguồn hoặc cấu hình ASR. | [Could] |

asr

| Metric | Công cụ | Dữ liệu | Mục tiêu | Khi đo | Ưu tiên |
|---|---|---|---|---|---|
| WER tiếng Anh ↓ — WER = (S + D + I) / N trên từ. Chuẩn hoá cả hai phía bằng EnglishTextNormalizer của openai-whisper. Ghép mọi câu của một clip thành một chuỗi rồi tính, để kết quả không phụ thuộc cách chia câu. Báo WER gộp toàn bộ và theo clip. | jiwer (Apache 2.0), whisper.normalizers.EnglishTextNormalizer. Đối tượng đo: faster-whisper large-v3, int8_float16, batch 8 (profile gpu12). | asr_v1 phần tiếng Anh: transcript chuẩn gán tay (canon mục 16). | Đề xuất: ≤ 12%. Hiệu chỉnh sau baseline. | Mỗi lần bench run --suite asr. Baseline trong GĐ1, chốt cuối GĐ1, đo lại cuối GĐ3. | [Must] |
| CER tiếng Trung ↓ — CER = (S + D + I) / N trên ký tự. Chuẩn hoá: đổi phồn thể sang giản thể, bỏ dấu câu và khoảng trắng, thống nhất cách viết số. Ghép theo clip như WER. | jiwer.cer. Đổi phồn thể sang giản thể bằng OpenCC (tên gói pip chưa kiểm chứng). | asr_v1 phần tiếng Trung. | Đề xuất: ≤ 12%. | Mỗi lần bench run --suite asr. | [Must] |
| Sai số mốc thời gian từ và câu ↓ — Ghép từ giả thuyết với từ tham chiếu bằng căn chỉnh của jiwer.process_words. Với từ khớp đúng: MAE của \|start_hyp − start_ref\| và \|end_hyp − end_ref\| (ms), cùng tỉ lệ ranh giới lệch ≤ 200 ms. Tiếng Trung tính theo ký tự. Báo thêm sai số mốc câu: ghép câu theo độ chồng lớn nhất, MAE của \|Δstart\| và \|Δend\|, vì mốc câu là khe lồng tiếng. | WhisperX whisperx.load_align_model và whisperx.align. Model căn chỉnh mặc định đã kiểm chứng trong whisperx/alignment.py: en WAV2VEC2_ASR_BASE_960H, zh jonatasgrosman/wav2vec2-large-xlsr-53-chinese-zh-cn. | Tập con 300 từ của asr_v1 (150 en, 150 zh) có ranh giới từ gán tay bằng nhãn Audacity hoặc Praat. | Đề xuất: MAE từ ≤ 100 ms, ≥ 85% ranh giới trong 200 ms. MAE mốc câu ≤ 150 ms. | Khi đổi model căn chỉnh hoặc VAD. Đo chính thức cuối GĐ1 và cuối GĐ3. | [Should] |
| Độ chính xác nhận diện ngôn ngữ ↑ — Tỉ lệ clip có detected_lang đúng khi source_lang=auto. Kiểm tra thêm clip ngôn ngữ khác phải ra failed LANGUAGE_NOT_SUPPORTED. | Trường detected_lang và detected_lang_prob trong jobs; script so với nhãn. | asr_v1 cộng 10 clip ngắn (4 en, 4 zh, 2 ngôn ngữ khác). | Đề xuất: 100% với en và zh. | Mỗi lần bench run --suite asr. | [Could] |

diarize

| Metric | Công cụ | Dữ liệu | Mục tiêu | Khi đo | Ưu tiên |
|---|---|---|---|---|---|
| DER thô và DER theo câu ↓ — DER = (false alarm + missed detection + confusion) / tổng thời lượng thoại tham chiếu. Trong pyannote.metrics, collar là tổng độ rộng, chia đôi trước và sau mỗi ranh giới. Vì vậy tính hai bản: (a) collar=0.5, tức bỏ qua ±0.25 s quanh ranh giới tham chiếu (bản chính); (b) collar=0.0 để so với model card. Cả hai đặt skip_overlap=False (tính cả đoạn nói chồng). Báo từng thành phần. DER thô tính trên đầu ra pyannote. DER theo câu tính trên segment trong job.json (mốc ASR cộng nhãn người nói), là thứ lồng tiếng thực sự dùng. | pyannote.metrics.diarization.DiarizationErrorRate(collar=0.5, skip_overlap=False) và DiarizationErrorRate(collar=0.0, skip_overlap=False); compute_components() để lấy thành phần. Viết trong dubcore.bench.asr_metrics. Đối tượng đo: pyannote/speaker-diarization-community-1 (CC-BY-4.0, gated, cần token HF). | diar_v1: các clip của asr_v1 kèm RTTM gán tay. | Đề xuất: DER theo câu (collar=0.5) ≤ 25%. Tham khảo: model card community-1 báo DER từ 7.4% (REPRE phase2) đến 51.2% (Ego4D dev), không collar, có tính chồng lời; chỉ so trực tiếp với bản collar=0.0. Phim có nhạc thường khó hơn. | Mỗi lần bench run --suite diarize. Baseline trong GĐ1, chốt cuối GĐ1, đo lại cuối GĐ3. | [Must] |
| Sai số số người nói ↓ — \|N_hyp − N_ref\| mỗi clip. N_ref chỉ đếm người có ≥ 3 giây thoại. Báo trung bình và tỉ lệ clip đúng số người. | Script tự viết trong dubcore.bench.asr_metrics, đọc RTTM và job.json. | diar_v1. | Đề xuất: trung bình ≤ 0.5 và ≥ 80% clip đúng số người. | Mỗi lần bench run --suite diarize. | [Should] |

translate

| Metric | Công cụ | Dữ liệu | Mục tiêu | Khi đo | Ưu tiên |
|---|---|---|---|---|---|
| BLEU ↑ — BLEU mức corpus, một tham chiếu, tokenize 13a, ghi kèm chữ ký sacreBLEU. Chạy hai chế độ: nguồn là transcript chuẩn (đo riêng chất lượng dịch) và nguồn là đầu ra ASR (đo đầu cuối). | sacrebleu (corpus_bleu, tokenize 13a). | mt_v1: 300 đến 500 câu từ các clip test, bản dịch tham chiếu viết tay (canon mục 16). | Không đặt ngưỡng tuyệt đối. Chỉ dùng để so sánh và báo cáo. | Mỗi lần bench run --suite translate. | [Should] |
| chrF++ ↑ — chrF với n-gram ký tự và thêm n-gram từ bậc 2 (word_order=2). | sacrebleu CHRF(word_order=2), hoặc CLI --chrf-word-order 2. | mt_v1, hai chế độ nguồn như BLEU. | Đề xuất: không thấp hơn baseline Qwen2.5-7B-Instruct NF4 đã chốt cuối GĐ1. | Mỗi lần bench run --suite translate. | [Must] |
| COMET ↑ — Điểm COMET mức câu từ bộ ba src, mt, ref. Điểm hệ thống là trung bình. | Unbabel/wmt22-comet-da qua gói unbabel-comet (Apache 2.0, nền XLM-R large, có tiếng Việt trong 94 ngôn ngữ): download_model, load_from_checkpoint, predict(data, batch_size=8, gpus=1). VRAM chưa kiểm chứng. | mt_v1. | Đề xuất: ≥ 0.80. Hiệu chỉnh sau bảng baseline cuối GĐ1. | Mỗi lần bench run --suite translate. | [Must] |
| Tỉ lệ câu vượt vi_max_chars ↓ — Số câu có len(vi) > vi_max_chars chia tổng số câu. vi_max_chars do backend tính từ max_chars_per_second (mặc định 17) và end − start. Đo trên bản dịch máy, trước khi người dùng sửa. | dubcore.bench.mt_metrics (tự viết) đọc job.json. | mt_v1 và mọi job thật (ghi vào job_metrics). | Đề xuất: ≤ 10%. | Mỗi job sau khâu translate và mỗi lần bench run --suite translate. | [Must] |
| Nhất quán tên riêng và tuân thủ glossary ↑ — Với mỗi thực thể e trong danh sách gán tay: lấy cách dịch xuất hiện nhiều nhất r*. Nhất quán = Σ số lần dùng r* / Σ số lần e xuất hiện trong nguồn. Tuân thủ glossary = số lần dùng đúng bản dịch trong glossary / số lần thuật ngữ glossary xuất hiện. | Script tự viết trong dubcore.bench.mt_metrics, so khớp chuỗi trên nguồn và bản dịch. | mt_v1 với danh sách tên riêng gán tay, cộng glossary của job. | Đề xuất: nhất quán ≥ 95%, tuân thủ glossary 100%. | Mỗi lần bench run --suite translate. | [Should] |
| Tỉ lệ câu dịch hỏng ↓ — Câu bị coi là hỏng khi: rỗng, còn nguyên văn nguồn (hơn 50% ký tự Hán hoặc trùng câu tiếng Anh), lặp chuỗi, hoặc có lời giải thích chen vào bản dịch. | Luật kiểm tra tự viết trong dubcore.bench.mt_metrics. | mt_v1 và mọi job thật. | Đề xuất: ≤ 1%. | Mỗi job và mỗi lần bench run --suite translate. | [Could] |
| Độ đúng người nghe (addressee accuracy) ↑ — Tỉ lệ câu có segments[].addressee do address_suggest suy ra trùng nhãn tay (speaker_id hoặc "all"). Người nói lấy theo nhãn tay để tách khỏi lỗi diarize. Báo kèm ma trận nhầm lẫn, tách en và zh, tách câu nhãn "all". | dubcore.bench.mt_metrics (tự viết) đọc job.json sau address_suggest. Đối tượng đo: address_suggest trên qwen25_hf. | mt_v1 có nhãn người nghe từng câu gán tay. | Đề xuất: ≥ 80%. Hiệu chỉnh sau bảng baseline cuối GĐ1. | Mỗi lần bench run --suite translate; báo chính thức cuối GĐ2. | [Must] |
| Tỉ lệ câu dùng đúng xưng hô theo ma trận (term adherence) ↑ — Câu đạt khi bản dịch dùng đúng từ gọi của cặp người nói–người nghe và từ tự xưng của người nói trong address_matrix, không dùng từ của cặp khác. So khớp theo từ sau NFC, chữ thường. Tỉ lệ = câu đạt / câu cần xưng hô. Đo trên bản dịch máy, trước khi người dùng sửa. Hai chế độ: ma trận chuẩn (đo riêng khâu dịch) và ma trận gợi ý (đầu cuối). Cùng luật với hậu kiểm gắn address_mismatch. | dubcore.bench.mt_metrics, dùng chung hàm hậu kiểm xưng hô của khâu translate. | mt_v1 với nhãn người nghe và ma trận chuẩn; mọi job thật (job_metrics, đếm flag address_mismatch). | Đề xuất: ≥ 90% với qwen25_hf. nllb200 chỉ báo làm mốc. | Mỗi job sau khâu translate và mỗi lần bench run --suite translate. | [Must] |

tts

| Metric | Công cụ | Dữ liệu | Mục tiêu | Khi đo | Ưu tiên |
|---|---|---|---|---|---|
| CER tiếng Việt (độ dễ hiểu) ↓ — Nhận dạng lại audio TTS (resample 16 kHz), CER = khoảng cách sửa ký tự / số ký tự tham chiếu. Chuẩn hoá cả hai phía: Unicode NFC, chữ thường, bỏ dấu câu, đọc số thành chữ bằng cùng bộ chuẩn hoá đã dùng trước TTS (dubcore.text.vi_normalize). Báo kèm sàn ASR: CER của cùng ASR trên ghi âm thật của cùng câu. Báo theo khoá hệ thống <adapter>_m<mức>. | vinai/PhoWhisper-large (BSD-3-Clause, fine-tune từ Whisper trên 844 giờ tiếng Việt) qua transformers pipeline. Đối chứng openai/whisper-large-v3. jiwer.cer. PhoWhisper có tự viết số và dấu câu hay không: chưa kiểm chứng, nên chuẩn hoá cả hai phía. | tts_v1 (120 câu, mỗi câu ghép cố định với một mẫu giọng). | Đề xuất: ≤ 5% cho hệ thống mặc định. | Mỗi lần bench run --suite tts. Bảng baseline cuối GĐ1, mỗi checkpoint GĐ2, đo lại cuối GĐ3. | [Must] |
| WER tiếng Việt (chỉ số của cổng kiểm tra sau bản fine-tune thử) ↓ — Như CER nhưng tính trên đơn vị tách bằng khoảng trắng. Tiếng Việt viết tách âm tiết nên đây gần với tỉ lệ lỗi âm tiết. Báo kèm CI 95% bootstrap theo câu và sàn ASR. Cổng kiểm tra sau bản fine-tune thử dùng WER, không dùng CER; contract test chậm của adapter TTS cũng dùng cùng ngưỡng WER ≤ 15% (PhoWhisper-large, đã chuẩn hoá). | vinai/PhoWhisper-large + jiwer.wer. | gate_v1 cho cổng kiểm tra sau bản fine-tune thử. tts_v1 cho so sánh hệ thống. | Cổng kiểm tra sau bản fine-tune thử: WER ≤ 15% (theo kế hoạch fine-tune, chi tiết ở decision_rules). Đề xuất cho hệ thống mặc định: ≤ 10%. | Mỗi lần bench run --suite tts và --suite gate. Mỗi checkpoint GĐ2. | [Must] |
| SECS (độ giống giọng) ↑ — cos(e(ŷ), e(r)), e là embedding người nói đã chuẩn hoá L2, ŷ là audio sinh ra, r là đúng mẫu tham chiếu đã đưa vào adapter (refs/SPK_x.wav hoặc voice). Resample 16 kHz trước khi tính. Báo tách theo ngôn ngữ mẫu (vi, en, zh) và giới tính. Điểm của các model embedding khác nhau không so được với nhau. | Chính: microsoft/wavlm-base-plus-sv (transformers WavLMForXVector, 16 kHz), cột secs_wavlm. Đối chứng: speechbrain/spkrec-ecapa-voxceleb (Apache 2.0, EER 0.80% trên VoxCeleb1), cột secs_ecapa. Để so với bài báo: WavLM-large fine-tune (wavlm_large_finetune.pth) của seed-tts-eval, could. | tts_v1. | Đề xuất: ≥ 0.86 với wavlm-base-plus-sv (ngưỡng xác minh ghi trên model card) và không thấp hơn baseline indextts2_vi_m2 quá 0.02. | Mỗi lần bench run --suite tts. | [Must] |
| UTMOS (MOS tự động) ↑ — Điểm MOS dự đoán 1 đến 5 cho từng câu, trung bình theo khoá hệ thống. Chỉ dùng so sánh tương đối giữa các hệ thống trên cùng bộ câu. Hạn chế: dữ liệu huấn luyện của utmos22_strong chưa kiểm chứng (README SpeechMOS không nêu; xem bài báo UTMOS, Saeki và cộng sự 2022), không có bằng chứng model đã thấy tiếng Việt; không chấm được phát âm sai hay sai thanh điệu; có thể thiên vị âm sạch kiểu phòng thu. Chưa tìm thấy model MOS tự động huấn luyện cho tiếng Việt. | torch.hub.load('tarepan/SpeechMOS:v1.2.0', 'utmos22_strong', trust_repo=True) (MIT). Luôn resample về 16 kHz rồi gọi predictor(wave, sr=16000), vì README chỉ minh hoạ sr=16000 và không nói có tự resample. Phương án thay: UTMOSv2 (sarulab-speech/UTMOSv2, MIT, dữ liệu huấn luyện chưa kiểm chứng). | tts_v1. | Đề xuất: không thấp hơn baseline quá 0.1. Mức ≥ 3.0 chỉ để tham khảo. | Mỗi lần bench run --suite tts. Kiểm tra tương quan với MOS người nghe trong GĐ3. | [Should] |
| Tỉ lệ câu TTS hỏng ↓ — Câu hỏng khi có một trong các điều kiện: adapter lỗi (mã khâu như TTS_FAILED; mã gốc của adapter như EMPTY_AUDIO nằm ở error.details.adapter_code); audio rỗng hoặc hơn 80% là lặng; R_i > 2.5 × T_i hoặc R_i < 0.3 × T_i (R_i là độ dài speech_span của audio adapter trả về, trước post_stretch, xem nhóm đồng bộ thời lượng); CER > 50%; hoặc, khi mẫu tham chiếu là tiếng Việt, CER so với ref_text thấp hơn CER so với văn bản đích (model đọc lại audio tham chiếu, lỗi đã gặp ở trainer IndexTTS2). | dubcore.bench.tts_metrics (tự viết), PhoWhisper-large, hàm chung speech_span(path, top_db=40) của dubcore. | tts_v1, gate_v1. | Đề xuất: ≤ 2% (cổng kiểm tra sau bản fine-tune thử cho phép ≤ 5%). | Mỗi lần bench run --suite tts và --suite gate. | [Must] |
| RTF của adapter TTS ↓ — RTF = thời gian sinh (không tính nạp model) / tổng độ dài audio sinh ra. Gọi torch.cuda.synchronize() trước khi bấm giờ. Với chiến lược regenerate tính mọi lượt sinh. Báo riêng load_s. | time.perf_counter trong tiến trình con của adapter. | tts_v1, profile gpu12. | Đề xuất: ≤ 1.0 trên gpu12. | Mỗi lần bench run --suite tts. | [Must] |
| VRAM đỉnh của adapter TTS ↓ — VRAM đỉnh = max(used) − nền. used là bộ nhớ đã dùng của cả GPU (nvmlDeviceGetMemoryInfo(handle).used), lấy mẫu mỗi 100 ms trong lúc tiến trình con của adapter chạy; nền là used đo ngay trước khi khởi động tiến trình con. Cách này đúng vì mỗi lúc chỉ một khâu GPU chạy (canon mục 10), và số đo gồm cả CUDA context. Không lọc theo PID: trong container Docker, NVML trả PID của host nên không khớp PID trong container, và usedGpuMemory theo tiến trình có thể là None (WSL, một số driver). Số dự phòng: torch.cuda.max_memory_reserved() do tiến trình con ghi khi kết thúc (không gồm CUDA context). Trong bench, lượt score chạy sau lượt gen để không đo lẫn model chấm. | nvidia-ml-py (pynvml) nvmlDeviceGetMemoryInfo trong luồng giám sát của runner; torch.cuda.max_memory_reserved trong tiến trình con. | tts_v1, profile gpu12. | Đề xuất: ≤ 11 GB trên thẻ 12 GB (theo số toàn GPU trừ nền). | Mỗi lần bench run --suite tts. | [Must] |
| Độ ổn định theo seed ↓ — Độ lệch chuẩn của CER và SECS qua 3 seed trên cùng 20 câu. | python -m dubcore.bench run --suite smoke --presets <preset> --seeds 1234,1235,1236. | smoke_v1 (20 câu của tts_v1). | Đề xuất: độ lệch chuẩn CER ≤ 1 điểm %, SECS ≤ 0.01. | Một lần cho mỗi adapter ở cuối GĐ1 và cho checkpoint chính ở cuối GĐ2. | [Could] |
| Số token trung bình mỗi âm tiết tiếng Việt (tokenizer IndexTTS 2.5) ↓ — Mã hoá văn bản tiếng Việt đã chuẩn hoá giống adapter indextts25_* (NFC, dubcore.text.vi_normalize, chữ thường) bằng tokenizer tiktoken gốc của IndexTTS 2.5 tại commit d9e41aa (encoding multilingual_zh_ja_yue_char_del), không tính tiền tố '<\|vi\|> '. Token mỗi âm tiết = tổng số token / tổng số âm tiết (tách theo khoảng trắng, bỏ dấu câu). Báo trung bình, p95 theo câu và số token của câu dài nhất trong tts_v1. Theo canon mục 18, 2.5 đã có 'vi' (chỉ số 19) và hàng lang_embedding tương ứng, nên metric này chỉ quyết định có cần mở rộng tokenizer hay không. | Script nhỏ chạy trong venv indextts, gọi tokenizer của third_party/index-tts. | Mẫu 10.000 câu từ dữ liệu fine-tune đã lọc, cộng 120 câu tts_v1. | Không phải chỉ số chất lượng mà là đầu vào cho quyết định. Ngưỡng đề xuất, cần nhóm duyệt khi có số đo: chỉ mở rộng (file .tiktoken và text_embedding) khi trung bình trên 4 token mỗi âm tiết, hoặc khi câu dài nhất của tts_v1 vượt giới hạn token văn bản của GPT (gpt.max_text_tokens trong config.yaml; tên trường ở bản 2.5 chưa kiểm chứng). | Một lần trong GĐ1 khi chuẩn bị dữ liệu, trước khi port trainer ở đầu GĐ2. Đo lại nếu đổi bộ chuẩn hoá. | [Should] |

đồng bộ thời lượng

| Metric | Công cụ | Dữ liệu | Mục tiêu | Khi đo | Ưu tiên |
|---|---|---|---|---|---|
| Sai lệch thời lượng tuyệt đối (giây): trung bình và p95 ↓ — T_i = end − start (target_duration). Mọi độ dài audio đo bằng một hàm chung speech_span(path, top_db=40) của dubcore, cùng hàm mà DurationController dùng, sau khi cắt lặng đầu và cuối. R_i là độ dài audio adapter trả về, trước post_stretch. D'_i là độ dài tts/{idx}.wav sau lớp thời lượng. p_i = speed_i × stretch_i là phần đã tăng tốc ở khâu tts: speed_i là tốc độ model (bằng 1 / duration_factor khi người dùng đặt duration_factor), stretch_i là hệ số post_stretch (bằng 1 nếu không co); khâu tts ghi p_i vào tts.meta.total_speedup. a_i là atempo mix đã áp, đọc từ job.json (mix ghi vào tts.meta.atempo). Bench tts không chạy mix nên tính a_i bằng cùng quy tắc của mix: a_i = min(max_atempo, max_total_speedup / p_i, max(1, D'_i / T_i)), với max_total_speedup = 1.3 (canon mục 18). F_i = D'_i / a_i là độ dài thoại cuối cùng trong bản lồng tiếng. MAE = mean\|F_i − T_i\|, báo thêm p95. Báo thêm bản tính trên lượt none của bench (sinh tự nhiên, không khớp thời lượng) để thấy năng lực gốc của adapter. | dubcore.bench.tts_metrics (tự viết), soundfile, hàm chung speech_span(path, top_db=40). | tts_v1 (60 câu có khe thật từ clip) và mọi job thật (job_metrics). | Đề xuất: MAE ≤ 0.15 s, p95 ≤ 0.5 s. | Mỗi lần bench run --suite tts và mỗi job sau mix. | [Must] |
| Sai lệch thời lượng tương đối (%) ↓ — e_i = (F_i − T_i) / T_i, với F_i và T_i như metric trên. Báo mean\|e_i\| và p95\|e_i\|, kèm phân bố có dấu (âm là câu ngắn hơn khe, được đệm lặng). | dubcore.bench.tts_metrics. | tts_v1 và mọi job thật. | Đề xuất: mean\|e_i\| ≤ 8%, p95\|e_i\| ≤ 20%. | Mỗi lần bench run --suite tts và mỗi job. | [Must] |
| Tỉ lệ câu trong ±10% ↑ — Tỉ lệ câu có \|e_i\| ≤ 0.10, tính trên F_i (sau lớp thời lượng và atempo của mix). Báo theo khoá hệ thống <adapter>_m<mức> kèm chiến lược thực dùng, và theo lượt chẩn đoán ép chiến lược (none, regenerate, native, post_stretch). | dubcore.bench.tts_metrics. | tts_v1 và mọi job thật. | Đề xuất: ≥ 85%. | Mỗi lần bench run --suite tts và mỗi job. | [Must] |
| Tỉ lệ câu tràn khe (flag too_long) ↓ — Câu tràn khe khi D'_i / T_i > a_max_i, với a_max_i = min(max_atempo, max_total_speedup / p_i). Nghĩa là câu vẫn dài hơn khe sau khi đã dùng hết ngân sách tăng tốc, nên tràn sang câu sau. Đây cũng là điều kiện khâu tts gắn flags.too_long để khâu dịch rút gọn (canon mục 18). Metric dùng cùng điều kiện và tolerance như khâu tts, rồi so số câu tính lại với số câu có flags.too_long trong job.json; hai số lệch nhau là lỗi code. | dubcore.bench.tts_metrics. | tts_v1 và mọi job thật. | Đề xuất: ≤ 3%. | Mỗi lần bench run --suite tts và mỗi job. | [Must] |
| Tổng hệ số tăng tốc total_speedup ↓ — total_speedup_i = speed_i × stretch_i × a_i = p_i × a_i: tổng mức nói nhanh hơn giọng tự nhiên của câu i, gộp tốc độ model, post_stretch ở khâu tts và atempo ở mix. Báo mean, p95, max và số câu vi phạm ngân sách (total_speedup_i > max_total_speedup + 0.005, phần cộng thêm là sai số làm tròn). Lưu ý: tts.meta.total_speedup do khâu tts ghi mới chỉ là p_i; metric nhân thêm a_i của mix. | dubcore.bench.tts_metrics, đọc tts.speed, tts.meta.stretch, tts.meta.atempo trong job.json, hoặc các cột speed, stretch, atempo của items.csv. | tts_v1 và mọi job thật. | Bắt buộc: max ≤ max_total_speedup (1.3), số câu vi phạm = 0 (kiểm thêm trong contract test của mix). Đề xuất: p95 ≤ 1.2. | Mỗi lần bench run --suite tts và mỗi job sau mix. | [Must] |
| Tỉ lệ câu tăng tốc rõ ↓ — Tỉ lệ câu có total_speedup_i > 1.15. Câu tăng tốc nhiều nghe vội dù vẫn vừa khe. Tính trên tổng hệ số, không chỉ atempo của mix, vì speed của model và post_stretch cũng làm câu nhanh hơn. | dubcore.bench.tts_metrics. | tts_v1 và mọi job thật. | Đề xuất: ≤ 10%. | Mỗi lần bench run --suite tts. | [Could] |

mix (âm thanh tổng)

| Metric | Công cụ | Dữ liệu | Mục tiêu | Khi đo | Ưu tiên |
|---|---|---|---|---|---|
| Độ to tích hợp (LUFS) so với mục tiêu mix ◎ — Integrated loudness theo ITU-R BS.1770-4 (phép đo EBU R128 dùng) của output/r{run_no}/vi_audio.wav. Mục tiêu L_target đọc từ cấu hình mix (stages.mix.params.loudnorm_i trong configs/pipeline.yaml, hiện là -16 LUFS cho nghe trên web, canon mục 18), để metric và mix không lệch nhau. Báo lệch LUFS − L_target và LRA. ΔLUFS = LUFS(vi_audio) − LUFS(audio/source_44k.wav) chỉ ghi để tham khảo, không đặt ngưỡng, vì bản mix đã chuẩn hoá về mục tiêu. Đo ngay sau mix, trước khi dọn dẹp xoá source_44k.wav. | pyloudnorm (MIT): Meter(rate).integrated_loudness. LRA lấy từ filter ebur128 của ffmpeg, filter này cũng dùng để đối chứng integrated loudness. | Mọi job (ghi job_metrics) và e2e_v1. | Đề xuất: \|LUFS − L_target\| ≤ 1 LU, tức -16 ± 1 LUFS với cấu hình hiện tại. Nếu lệch thường xuyên quá 1 LU thì chuyển loudnorm của mix sang chạy hai lượt (đo rồi áp). | Mỗi job sau khâu mix và mỗi lần bench run --suite e2e. | [Must] |
| True peak ↓ — Đỉnh thật (dBTP) của vi_audio.wav. pyloudnorm không tính true peak. | ffmpeg filter ebur128=peak=true. | Mọi job và e2e_v1. | Đề xuất: ≤ -1 dBTP. | Mỗi job sau mix. | [Should] |
| Số mẫu bị clip ↓ — Số mẫu có \|x\| ≥ 0.999 (float) hoặc bằng 32767 hay -32768 (int16) trong vi_audio.wav, đo trước khi mã hoá vào video. | soundfile + numpy. | Mọi job và e2e_v1. | Đề xuất: 0. | Mỗi job sau mix. | [Must] |
| Lệch độ dài audio đầu ra ↓ — \|độ dài audio của dubbed.mp4 − độ dài audio nguồn\|. | ffprobe. | Mọi job. | Đề xuất: ≤ 0.1 s. | Mỗi job sau mix. | [Should] |

người nghe

| Metric | Công cụ | Dữ liệu | Mục tiêu | Khi đo | Ưu tiên |
|---|---|---|---|---|---|
| MOS tự nhiên (naturalness) ↑ — Điểm 1 đến 5 (5 rất tự nhiên, 1 rất không tự nhiên) cho từng bài nghe. Trung bình theo khoá hệ thống, kèm CI 95% bootstrap hai tầng (người chấm, câu). | Trang MosPage, GET /eval/mos/results?format=csv, numpy, scipy.stats. | Bộ MOS chính (set_...) dựng bằng python -m app.eval.build_mos_set từ mos_v1: 30 câu × 6 hệ thống theo canon mục 18 (human_ref, indextts2_vi_m2, indextts25_vi_m2, indextts25_vi_m3, f5tts_vi_m2, mms_tts_vie_m1 làm mốc thấp). | Đề xuất: hệ thống mặc định ≥ 3.5 và thấp hơn human_ref không quá 0.8. | Đánh giá chính trong GĐ3. | [Must] |
| SMOS (độ giống giọng) ↑ — Điểm 1 đến 5 cho mức giống giọng giữa bài nghe và mẫu tham chiếu, bỏ qua khác biệt ngôn ngữ (mẫu có thể là tiếng Anh hoặc Trung). human_ref không tính vào SMOS vì người đọc khác người trong mẫu. mms_tts_vie_m1 không clone nên là mốc thấp của tiêu chí này. | MosPage (tiêu chí similarity), scipy.stats. | Cùng bộ MOS chính. | Đề xuất: hệ thống mặc định ≥ 3.5. | Trong GĐ3. | [Must] |
| MOS đồng bộ ↑ — Điểm 1 đến 5 cho mức khớp của lời Việt với khẩu hình và khe thoại khi xem đoạn video 10 đến 20 giây đã lồng tiếng. | MosPage (tiêu chí sync, mos_items.video_path). | 8 đoạn video từ e2e_v1 × 4 hệ thống TTS của bộ chính (indextts2_vi_m2, indextts25_vi_m2, indextts25_vi_m3, f5tts_vi_m2). Không gồm human_ref và mốc thấp. | Đề xuất: ≥ 3.5. | Trong GĐ3. | [Should] |
| A/B ưu tiên giữa hai hệ thống ↑ — Hai bài cùng câu, cùng giọng, khác hệ thống, thứ tự ngẫu nhiên. Ba lựa chọn: A hay hơn, B hay hơn, không phân biệt. Tỉ lệ ưu tiên = thắng / (thắng + thua), báo riêng tỉ lệ hoà. | Trang chấm (cần thêm tiêu chí preference hoặc bảng ab_ratings, chưa có trong canon), scipy.stats.binomtest. | 30 câu của mos_v1 cho mỗi cặp. AB1: indextts25_vi_m2 với indextts2_vi_m2 (giá trị của fine-tune). AB2: indextts25_vi_m1 với indextts25_vi_m2 (regenerate so với ép dừng, cùng checkpoint). AB3: vixtts_m1 với hệ thống mặc định. indextts25_vi_m1 và vixtts_m1 chỉ có trong A/B (canon mục 18). | Đề xuất: hệ thống được chọn làm mặc định thắng có ý nghĩa (p < 0.05) hoặc không thua có ý nghĩa. | Cuối GĐ3, sau MOS. | [Should] |
| Tương quan metric tự động với người nghe ↑ — Spearman ρ giữa UTMOS và MOS tự nhiên, SECS và SMOS, \|e_i\| và MOS đồng bộ, ở mức câu và mức hệ thống. | scipy.stats.spearmanr. | Bộ MOS cùng điểm tự động của đúng các bài nghe đó. | Đề xuất: ρ ≥ 0.5 ở mức câu thì metric tự động còn được dùng để ra quyết định. | Sau đợt MOS của GĐ3, đưa vào chương đánh giá. | [Should] |

### Hiệu năng và vận hành

hiệu năng

| Metric | Công cụ | Dữ liệu | Mục tiêu | Khi đo | Ưu tiên |
|---|---|---|---|---|---|
| Thời gian xử lý mỗi phút phim ↓ — (thời điểm completed − thời điểm running đầu tiên − thời gian awaiting_speakers và awaiting_review − thời gian chờ hàng đợi giữa các khâu) / độ dài media tính bằng phút. Báo kèm phần nạp model. | Mốc stage.started và stage.completed trong job_events, script tổng hợp; bench run --suite e2e. | e2e_v1 (3 đến 5 clip, 2 đến 10 phút) và mọi job thật. | Đề xuất: ≤ 3 phút xử lý cho mỗi phút phim trên gpu12. | Mỗi job (job_metrics). Báo chính thức cuối GĐ1 và cuối GĐ3. | [Must] |
| RTF từng khâu ↓ — RTF_khâu = compute_s / độ dài media, không tính nạp model. Khâu TTS báo thêm RTF theo độ dài audio sinh ra. | dubcore.runner (tự viết) ghi stages[].metrics {load_s, compute_s, vram_peak_mb, vram_reserved_mb} vào job.json, API chép sang job_metrics, đọc qua GET /jobs/{job_id}/metrics. | e2e_v1 và mọi job thật. | Đề xuất trên gpu12: extract ≤ 0.02, separate ≤ 0.15, asr ≤ 0.15, diarize ≤ 0.1, translate ≤ 0.5, tts ≤ 1.0, mix ≤ 0.05. | Mỗi job. Trong GĐ1 ghi số đo vào config (canon mục 10). | [Must] |
| Thời gian nạp model mỗi khâu ↓ — load_s từ lúc tiến trình con khởi động tới khi model sẵn sàng. | dubcore.runner, time.perf_counter. | e2e_v1 và mọi job thật. | Đề xuất: ≤ 30 s mỗi khâu, khớp câu báo trên giao diện. | Mỗi job. | [Should] |

tài nguyên

| Metric | Công cụ | Dữ liệu | Mục tiêu | Khi đo | Ưu tiên |
|---|---|---|---|---|---|
| VRAM đỉnh từng khâu ↓ — VRAM đỉnh = max(used) − nền. used là bộ nhớ đã dùng của cả GPU (nvmlDeviceGetMemoryInfo(handle).used), lấy mẫu mỗi 100 ms trong lúc tiến trình con của khâu chạy; nền là used đo ngay trước khi khởi động tiến trình con. Cách này đúng vì mỗi lúc chỉ một khâu GPU chạy (canon mục 10), và số đo gồm cả CUDA context. Không lọc theo PID: worker chạy trong Docker Compose (canon mục 14), NVML trả PID của host nên không khớp PID trong container, và usedGpuMemory theo tiến trình có thể là None (WSL, một số driver). Số dự phòng: torch.cuda.max_memory_reserved() do tiến trình con ghi khi kết thúc (không gồm CUDA context). Ghi cả hai vào stages[].metrics (vram_peak_mb, vram_reserved_mb). | nvidia-ml-py (pynvml, gói thuần Python, thêm vào venv core) chạy trong luồng giám sát của dubcore.runner; torch.cuda.max_memory_reserved trong tiến trình con. | e2e_v1 (gồm clip 10 phút) và mọi job thật. | Đề xuất: ≤ 11 GB mọi khâu trên thẻ 12 GB. | Mỗi job. Báo chính thức trong GĐ1 (ghi config) và cuối GĐ3. | [Must] |
| Tỉ lệ khâu phải hạ cấu hình do OOM ↓ — Số lần runner tự hạ cấu hình 1 bậc / tổng số lần chạy khâu GPU. Báo riêng số lần hạ cấu hình xong vẫn lỗi. | Log runner, stages[].metrics.downgraded. | Mọi job. | Đề xuất: 0 trên e2e_v1 với profile gpu12. | Mỗi job, tổng hợp hằng tuần. | [Should] |
| Dung lượng đĩa mỗi phút phim ↓ — Tổng dung lượng /data/jobs/{job_id} / độ dài media (MB mỗi phút), trước và sau dọn dẹp. | du hoặc os.scandir trong script. | e2e_v1 và job thật. | Đề xuất: ghi nhận để đặt chính sách dọn dẹp, chưa đặt ngưỡng. | Cuối GĐ1 và cuối GĐ3. | [Could] |

hàng đợi

| Metric | Công cụ | Dữ liệu | Mục tiêu | Khi đo | Ưu tiên |
|---|---|---|---|---|---|
| Thời gian chờ hàng đợi của job ↓ — t(stage.started đầu tiên) − t(job vào queued). Báo p50, p95 và tách theo queue_position lúc tạo. | Mốc trong Redis Stream events:{job_id} và bảng job_events. | Mọi job thật và kịch bản tải 5 job liên tiếp. | Đề xuất: p95 ≤ 5 s khi không có job nào phía trước. | Mỗi job; kịch bản tải chạy cuối GĐ1 và cuối GĐ3. | [Should] |
| Độ trễ tác vụ lẻ (synthesize, retranslate, preview, address_suggest, shorten) ↓ — wait = started − created; total = finished − created. Báo p50, p95 theo action. | Bảng tasks (created_at, finished_at) và sự kiện task.updated. | Mọi tác vụ lẻ thật và kịch bản thử 20 lần synthesize. | Đề xuất: total p95 ≤ 60 s khi GPU rảnh (gồm khoảng 30 s nạp model). | Liên tục; báo trong GĐ2 và cuối GĐ3. | [Should] |

độ tin cậy

| Metric | Công cụ | Dữ liệu | Mục tiêu | Khi đo | Ưu tiên |
|---|---|---|---|---|---|
| Tỉ lệ job lỗi theo mã lỗi ↓ — Số job failed theo từng mã / tổng job. Tách hai nhóm. Lỗi hệ thống: GPU_OUT_OF_MEMORY, MODEL_LOAD_FAILED, TTS_FAILED, WORKER_LOST, STAGE_TIMEOUT, FFMPEG_FAILED. Lỗi do đầu vào: NO_SPEECH_DETECTED, LANGUAGE_NOT_SUPPORTED. Báo thêm phân bố mã gốc của adapter (error.details.adapter_code, ví dụ REF_TEXT_REQUIRED, EMPTY_AUDIO) để biết adapter nào gây lỗi; runner đã ánh xạ các mã này về mã lỗi khâu canon (canon mục 18). | SQL trên bảng jobs (jobs.error.code và jobs.error.details.adapter_code), script tổng hợp. | Mọi job thật, e2e_v1, job mẫu. | Đề xuất: lỗi hệ thống ≤ 2% job, bằng 0 trên job mẫu và e2e_v1. | Tổng hợp hằng tuần; báo cuối GĐ1 và cuối GĐ3. | [Must] |

API

| Metric | Công cụ | Dữ liệu | Mục tiêu | Khi đo | Ưu tiên |
|---|---|---|---|---|---|
| Độ trễ p95 API không dùng GPU ↓ — p95 thời gian phản hồi theo route: GET /jobs, GET /jobs/{job_id}, GET /jobs/{job_id}/segments (tới 1000 câu), PATCH một segment, POST approve. | Middleware FastAPI ghi duration_ms vào log truy cập; locust để tải thử 10 người dùng đồng thời. | Job có 400 câu và job có 1000 câu (giả lập). | Đề xuất: p95 ≤ 200 ms cho đọc và sửa đơn, ≤ 500 ms cho GET segments 1000 câu. | Mỗi đợt tải thử: một đợt trong GĐ2 và một đợt trong GĐ3. | [Should] |

SSE

| Metric | Công cụ | Dữ liệu | Mục tiêu | Khi đo | Ưu tiên |
|---|---|---|---|---|---|
| Độ trễ sự kiện SSE và số sự kiện mất ↓ — Độ trễ = thời điểm client nhận − phần ms trong id Redis Stream (phần trước dấu '-' là thời điểm XADD). Đo trên cùng máy để tránh lệch đồng hồ. Báo thêm số sự kiện mất sau khi ngắt và nối lại với Last-Event-ID. | Script client httpx đọc luồng /jobs/{job_id}/events. | Kịch bản chạy một job e2e_v1 và ngắt kết nối 3 lần. | Đề xuất: p95 ≤ 1 s, số sự kiện mất = 0. | Một lần trong GĐ2 và một lần trong GĐ3. | [Should] |

người dùng

| Metric | Công cụ | Dữ liệu | Mục tiêu | Khi đo | Ưu tiên |
|---|---|---|---|---|---|
| Tỉ lệ câu người dùng sửa trong bước duyệt ↓ — Tại thời điểm approve: tỉ lệ câu vi_edited=true (trang Duyệt phụ đề chỉ cho sửa lời tiếng Việt). Thêm HTER xấp xỉ = TER(bản dịch máy, bản sau sửa). | Truy vấn bảng segments khi approve, lưu vào job_metrics; sacrebleu TER. | Job thật của người dùng thử nghiệm (tối thiểu 10 job). | Đề xuất: ≤ 30% câu bị sửa bản dịch. | Mỗi lần approve; báo cuối GĐ3. | [Should] |
| Tỉ lệ câu phải sinh lại giọng ↓ — Số tác vụ synthesize sau lần chạy tts đầu / số câu của job. | Bảng tasks lọc action=synthesize. | Job thật của người dùng thử nghiệm. | Đề xuất: ≤ 10%. | Báo cuối GĐ3. | [Could] |

### Bộ benchmark

```
Một CLI duy nhất (canon mục 18):
python -m dubcore.bench run|score|report --suite <tên> --presets <a,b,c>
Trong bảng metric, 'bench run --suite X' là viết tắt của python -m dubcore.bench run --suite X. Không có lệnh bench nào khác: bỏ dạng 'python -m dubcore.bench <stage> --preset <name>' và thư mục bench/results/.

Bảng baseline TTS (cuối GĐ1):
python -m dubcore.bench run --suite tts --presets default,f5tts_vi,vixtts,indextts25_base,mms_tts_vie --modes 1,2 --strategies none --seeds 1234 --profile gpu12

Tham số:
- --suite: tên loại (separate, asr, diarize, translate, tts, gate, mos, e2e, smoke) hoặc tên bộ có phiên bản (tts_v1). Tên loại được đổi sang bộ đang chốt trong khối bench.<loại> của configs/pipeline.yaml, ví dụ bench.tts.testset: /data/eval/bench/tts_v1.
- --presets: tên preset trong presets.<khâu> của configs/pipeline.yaml; default là stages.<khâu> (với tts hiện là indextts2_vi). Dùng --presets thay cho --adapters vì một adapter có thể có nhiều preset hoặc checkpoint; manifest ghi sha256 checkpoint để phân biệt.
- --modes: các mức thời lượng (duration_mode). Mỗi lượt theo mức chạy DurationController như job thật và ra khoá hệ thống <adapter>_m<mức> (ví dụ default ở mức 2 ra indextts2_vi_m2). Mức 1 = regenerate, mức 2 = điều khiển gốc của adapter, mức 3 = embedding thời lượng. Mức 3 chỉ chạy với preset có duration_embedding (indextts25_vi sau khi huấn luyện embedding thời lượng ở GĐ2); preset khác ghi skipped thay vì tự hạ về mức 2, để khoá _m3 không bị gán nhầm.
- --strategies: lượt chẩn đoán ép chiến lược (none, regenerate, native, post_stretch). Dòng kết quả mang tên <adapter>/<chiến lược>, không mang khoá _m. Lượt none là mốc năng lực gốc. Cặp preset và chiến lược không được hỗ trợ thì ghi skipped.
- --seeds, --profile, --baseline: như tên. Giá trị mặc định của --modes, --strategies, --seeds và danh sách metric đọc từ bench.<loại> (ví dụ bench.tts.strategies: [none, regenerate, native, post_stretch]); cờ dòng lệnh ghi đè.
- Kết quả ghi vào /data/eval/runs/{run_id}/, run_id dạng brun_ + 8 ký tự base32 thường.

Chấm lại mà không sinh lại audio:
python -m dubcore.bench score --suite tts --run brun_xxxxxxxx --metrics cer,wer,secs_wavlm,secs_ecapa,utmos,sync,fail
So sánh nhiều lần chạy:
python -m dubcore.bench report --suite tts --runs brun_aaaaaaaa,brun_bbbbbbbb --baseline brun_xxxxxxxx --format md,csv,json
Cổng kiểm tra sau bản fine-tune thử và mỗi checkpoint GĐ2:
python -m dubcore.bench run --suite smoke --presets indextts25_vi
python -m dubcore.bench run --suite gate --presets indextts25_vi --strategies none
Bộ MOS và A/B:
python -m dubcore.bench run --suite mos --presets default,indextts25_vi,f5tts_vi,vixtts,mms_tts_vie --modes 1,2,3
python -m dubcore.bench report --suite mos --runs brun_xxxxxxxx --mos-candidates
rồi python -m app.eval.build_mos_set.

Luồng chạy:
(1) gen: với mỗi preset, runner gọi tiến trình con bằng python trong venv riêng của adapter (canon mục 17), nạp model một lần, sinh hết các câu qua DurationController (cùng code với khâu tts), ghi audio và timing.jsonl (T_i, R_i, D'_i, speed, stretch, a_i, total_speedup, too_long, attempts), rồi thoát. Mọi độ dài đo bằng speech_span(path, top_db=40). Mọi print của thư viện sang stderr (vào logs/{preset}.log); tiến độ đi trên kênh riêng (fd đã dup) dạng JSON. VRAM đo trong lượt này bằng mức dùng toàn GPU trừ mức nền, kèm torch.cuda.max_memory_reserved() làm số dự phòng.
Tình trạng kiểm chứng của núm thời lượng:
- indextts25_*: có duration_factor (infer_v2_5.py:829), adapter đặt duration_factor = 1 / speed, nên mức 1 chạy regenerate được. Với lang='vi', infer_v2_5 không tự chuẩn hoá văn bản, nên adapter chuẩn hoá trước bằng dubcore.text.vi_normalize và chữ thường; bench dùng cùng bộ chuẩn hoá.
- indextts2_vi: infer_v2.py nhánh main không có duration_factor (target_lengths = code_lens * 1.72), nên ở mức 1 DurationController đi post_stretch; regenerate cần tự vá (patch_duration_factor), chưa kiểm chứng. Mức 2 ép dừng (forced_stop) do nhóm tự viết, chưa kiểm chứng.
- f5tts_vi (ghim f5-tts==1.1.22): có speed và fix_duration (tổng giây của ref cộng phần sinh), nên native đặt fix_duration = độ dài ref + T_i. Câu dưới 10 byte mà không đặt fix_duration thì F5 tự dùng speed 0.3; tts_v1 có 10 câu rất ngắn để bắt lỗi này. Câu bị chia nhiều đoạn thì cross_fade 0.15 s ở mỗi chỗ nối làm tổng ngắn hơn đích.
- vixtts: đã kiểm chứng Xtts.inference ở fork thinhlpg/TTS tag 0.1.1 có speed=1.0 (length_scale = 1 / speed). Submodule ghim vào commit của tag 0.1.1, vì vixtts-demo chỉ theo nhánh add-vietnamese-xtts. Nếu dùng keep_len như demo thì chia ngưỡng cho speed.
- mms_tts_vie: đã kiểm chứng VitsModel.forward trên transformers main có speaking_rate (không truyền thì lấy self.speaking_rate). Ở bản transformers cũ, speaking_rate chỉ là thuộc tính model.speaking_rate lấy từ config, nên adapter đặt model.speaking_rate trước khi gọi nếu forward không nhận tham số này.
(2) score: một venv eval riêng. Mỗi model chấm (PhoWhisper-large, wavlm-base-plus-sv, ECAPA, utmos22_strong, COMET) chạy trong một tiến trình con riêng, dùng chung cho mọi preset để kết quả so được. Audio được resample về 16 kHz trước ASR, SECS và UTMOS. score chạy sau gen để không đo lẫn VRAM.
(3) report: tổng hợp, CI 95% bootstrap ghép cặp theo câu, so với baseline, gắn cờ guardrail, từ chối ghép các run có manifest không khớp.
Thư mục /data/eval/bench/{suite}/ và /data/eval/runs/{run_id}/ đã chốt ở canon mục 18.
```

**Bộ test:** Mọi bộ đặt dưới /data/eval/bench/{suite}/ (canon mục 18), với {suite} là tên bộ có phiên bản dạng {loại}_v{n}, ví dụ /data/eval/bench/tts_v1/. Mỗi bộ có manifest.jsonl ghi sha256 từng file. Bộ đã chốt thì không sửa, chỉ ra phiên bản mới. Không phân phối lại audio PhoAudiobook (điều khoản chỉ nghiên cứu, không phân phối). - sep_v1 (GĐ1): 30 hỗn hợp 20 giây. Giọng sạch LibriSpeech test-clean (en, CC BY 4.0) và AISHELL-1 test (zh, Apache 2.0) trộn với nhạc MUSAN (CC BY 4.0) ở SNR -5, 0, +5 dB. Không dùng MUSDB18 vì stem vocals của bộ này là giọng hát, không đại diện cho thoại phim. - asr_v1 và diar_v1 (gán tay transcript, mốc câu và người nói; ranh giới từ gán bằng Audacity hoặc Praat): 3 đến 5 clip phim (en và zh, có clip nhiều người nói, có clip nhạc nền mạnh, có đoạn nói chồng), transcript chuẩn, RTTM gán tay, 300 từ có ranh giới gán tay. Canon mục 16 đặt bộ này ở GĐ2; đề xuất làm bản v0 1 đến 2 clip sớm trong GĐ1 để có bảng baseline cuối GĐ1. - mt_v1: 300 đến 500 câu từ chính các clip đó, bản dịch tham chiếu tiếng Việt, danh sách tên riêng và glossary, nhãn người nghe từng câu (speaker_id hoặc "all", gán tay) và ma trận xưng hô chuẩn cho mỗi clip. - tts_v1 (chốt trong GĐ1, trước bảng baseline): 120 câu tiếng Việt. 60 câu là bản dịch của clip test, có khe thật T_i = end − start. 40 câu từ PhoAudiobook test unseen có ghi âm thật, dùng tính sàn ASR và làm dòng human_ref (sàn) trong bảng benchmark. 20 câu khó: số, ngày, viết tắt, tên riêng Anh và Trung, 10 câu rất ngắn (code F5-TTS ép speed 0.3 khi văn bản dưới 10 byte và không đặt fix_duration), 5 câu dài trên 30 âm tiết. 12 mẫu giọng tham chiếu 5 đến 10 giây (6 nam, 6 nữ; 4 tiếng Việt từ PhoAudiobook, 4 tiếng Anh, 4 tiếng Trung cắt từ stems/vocals của clip test), mỗi mẫu có ref_text chuẩn vì f5tts_vi cần ref_text. Mỗi câu ghép cố định với một giọng, 10 câu mỗi giọng. - gate_v1 (đầu GĐ2): toàn bộ PhoAudiobook test unseen (khoảng 0.4 giờ, 20 người nói), mẫu tham chiếu là một câu khác của cùng người nói, cộng 60 câu thoại phim của tts_v1. Kiểm tra không có người nói nào của bộ test nằm trong dữ liệu fine-tune. - mos_v1 (chốt trong GĐ2): 30 câu giữ riêng, lấy bản dịch tham chiếu của clip test (mt_v1), dài 3 đến 10 giây, có khe thật, không thuộc smoke_v1 và gate_v1 vì hai bộ này dùng để chọn checkpoint. Ghép với 12 mẫu giọng của tts_v1, mỗi mẫu 2 câu: 8 câu có mẫu tiếng Việt, 8 tiếng Anh, 8 tiếng Trung; 12 câu giọng nam, 12 câu giọng nữ. human_ref là ghi âm người Việt đọc đúng 24 câu này, có văn bản đồng ý (canon mục 16, thu trong GĐ2). - e2e_v1: chính các clip của asr_v1 chạy đầu cuối, dùng đo thời gian xử lý, VRAM, LUFS, MOS đồng bộ. - smoke_v1: 20 câu của tts_v1 và 1 clip 60 giây, chạy dưới 10 phút, dùng cho mỗi checkpoint và kiểm tra hồi quy. - Văn bản đo tokenizer (không phải suite): mẫu 10.000 câu từ dữ liệu fine-tune đã lọc, cộng 120 câu tts_v1.

**Kết quả ghi ra:**

- /data/eval/runs/{run_id}/manifest.json: git commit, suite và testset_version kèm sha256, preset, adapter, sha256 checkpoint (theo models.lock.yaml), hash cấu hình, profile, tên GPU, driver, CUDA, phiên bản thư viện (ví dụ f5-tts==1.1.22, commit tag 0.1.1 của fork viXTTS), seed, model chấm, cấu hình thời lượng (max_atempo, max_total_speedup, top_db của speech_span)
- /data/eval/runs/{run_id}/items.csv và items.jsonl: một dòng cho mỗi (item, preset, mức hoặc chiến lược ép, seed) với system_key, strategy_used, attempts, target_s (T_i), raw_s (R_i), final_s (D'_i), speed, stretch, atempo (a_i), total_speedup, fit_s (F_i), too_long, cer, wer, secs_wavlm, secs_ecapa, utmos, failed, fail_reason, adapter_code, rtf
- /data/eval/runs/{run_id}/summary.csv và summary.json: trung bình, trung vị, p95, CI 95% bootstrap cho mỗi khoá hệ thống và mỗi lượt chẩn đoán
- /data/eval/runs/{run_id}/system.csv: load_s, compute_s, RTF, vram_peak_mb (toàn GPU trừ nền), vram_reserved_mb (torch.cuda.max_memory_reserved) theo preset và theo khâu
- /data/eval/runs/{run_id}/report.md: bảng so sánh, hiệu so với baseline kèm CI, cờ guardrail, ghi chú skipped, quyết định cập nhật baseline nếu có
- /data/eval/runs/{run_id}/audio/{system_key}/{item_id}.wav (lượt chẩn đoán: audio/{adapter}/{chiến lược}/{item_id}.wav): audio để nghe và dựng bộ MOS
- /data/eval/runs/{run_id}/logs/{preset}.log: stderr của tiến trình con, gồm mọi print của thư viện
- /data/eval/runs/{run_id}/mos_candidates.csv: chỉ có khi report chạy với --mos-candidates, là đầu vào của python -m app.eval.build_mos_set

run_idtestset_versionsystem_keyadapterpresetcheckpoint_sha8duration_modestrategy_usedseedn_itemsfail_rate_pctcer_pct (CI 95%)wer_pct (CI 95%)asr_floor_wer_pctsecs_wavlmsecs_ecapautmosdur_mae_sdur_p95_abs_sdur_mean_abs_rel_pctdur_p95_abs_rel_pctwithin_10pcttoo_long_pcttotal_speedup_meantotal_speedup_p95total_speedup_maxspeedup_gt_1_15_pctrtfload_svram_peak_gbvram_reserved_gbneeds_ref_textlicensedelta_vs_baselineguardrail_flags

Bảng mẫu dưới đây chỉ minh hoạ cách trình bày, số liệu chưa đo.

| khoá hệ thống | chiến lược thực dùng | n | hỏng % | CER % [CI 95%] | WER % | SECS (wavlm) | UTMOS | MAE s | trong ±10% | too_long % | total_speedup p95 | RTF | VRAM GB | cần ref_text | giấy phép |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| human_ref (ghi âm thật, sàn ASR) | n/a | 40 | 0.0 | 2.1 [1.4; 2.9] | 4.0 | 0.93 | 3.9 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| indextts2_vi/none | none | 120 | 1.7 | 4.4 [3.6; 5.3] | 8.5 | 0.89 | 3.5 | 0.46 | 31% | 14.2 | 1.30 | 0.68 | 7.6 | không | bilibili Model Use License (model card ghi Apache-2.0, nhóm theo giấy phép gốc) |
| indextts2_vi_m1 | post_stretch | 120 | 1.7 | 4.6 [3.8; 5.5] | 8.7 | 0.89 | 3.4 | 0.12 | 84% | 5.0 | 1.30 | 0.70 | 7.6 | không | như trên |
| indextts2_vi_m2 | native (ép dừng) + post_stretch | 120 | 1.7 | 4.9 [4.0; 5.8] | 9.0 | 0.89 | 3.4 | 0.09 | 88% | 2.9 | 1.24 | 0.69 | 7.6 | không | như trên |
| f5tts_vi/none | none | 120 | 2.5 | 5.1 [4.2; 6.1] | 9.6 | 0.87 | 3.3 | 0.41 | 35% | 12.5 | 1.30 | 0.33 | 4.1 | có | CC-BY-NC-SA-4.0 |
| f5tts_vi_m2 | native (fix_duration) | 120 | 1.7 | 4.8 [4.0; 5.7] | 9.9 | 0.87 | 3.3 | 0.04 | 97% | 0.8 | 1.10 | 0.35 | 4.1 | có | CC-BY-NC-SA-4.0 |
| vixtts_m1 | regenerate (speed) | 120 | 6.7 | 9.1 [7.6; 10.8] | 16.4 | 0.84 | 3.0 | 0.21 | 74% | 3.3 | 1.28 | 0.62 | 5.3 | không | Coqui Public Model License |
| indextts25_base_m1 | regenerate (duration_factor) | 120 | 58.3 | 61.0 | 92.0 | 0.80 | 2.1 | 0.20 | 70% | 4.0 | 1.27 | 0.45 | 6.2 | không | bilibili Model Use License |
| mms_tts_vie_m1 | regenerate (speaking_rate) | 120 | 0.8 | 5.9 [5.0; 6.9] | 11.2 | 0.41 (không clone) | 2.9 | 0.08 | 90% | 2.5 | 1.21 | 0.04 | 0.6 | không | CC-BY-NC 4.0 |
| khoá hệ thống | ΔWER điểm % [CI 95%] | ΔSECS | Δ trong ±10% (điểm %) | Δ too_long (điểm %) | kết luận |  |  |  |  |  |  |  |  |  |  |
| --- | --- | --- | --- | --- | --- |  |  |  |  |  |  |  |  |  |  |
| indextts25_vi_m2 (ckpt step12000) so với indextts2_vi_m2 | -2.1 [-3.4; -0.9] | +0.01 | +2 | -0.5 | cải thiện về WER, không vi phạm guardrail |  |  |  |  |  |  |  |  |  |  |

### Đánh giá người nghe

- Tiêu chí theo canon mục 5 và 12: naturalness, similarity, sync, thang 1 đến 5 kiểu ACR. Nhãn tiếng Việt: 5 Rất tốt, 4 Tốt, 3 Khá, 2 Kém, 1 Rất kém. Similarity chấm khi nghe cạnh mẫu tham chiếu, dặn người chấm bỏ qua khác biệt ngôn ngữ.
- Hệ thống (canon mục 18, thay danh sách khoá cũ ở mục 5 và 12): khoá có dạng <adapter>_m<mức>; mức 1 = regenerate, mức 2 = điều khiển gốc của adapter (IndexTTS ép dừng, F5-TTS đặt tổng thời lượng), mức 3 = embedding thời lượng (chỉ indextts25_vi). Bộ MOS chính gồm đúng 6 hệ thống: human_ref, indextts2_vi_m2 (baseline GĐ1), indextts25_vi_m2 (checkpoint chính), indextts25_vi_m3, f5tts_vi_m2, mms_tts_vie_m1 (mốc thấp, không clone). indextts25_vi_m1 và vixtts_m1 chỉ vào A/B. human_ref là ghi âm người Việt đọc đúng các câu đó, có văn bản đồng ý (canon mục 16); human_ref chỉ tính cho naturalness, không tính similarity vì người đọc khác người trong mẫu. Nếu checkpoint mức 3 chưa sẵn sàng ở cuối GĐ2, nhóm quyết định ô thay thế ngay lúc đó để giữ thiết kế 6 hệ thống (đề xuất: indextts25_vi_m1) và ghi rõ trong báo cáo.
- Bộ câu: 30 câu của mos_v1 (xem test_set), dài 3 đến 10 giây, giữ riêng, không thuộc smoke_v1 và gate_v1 vì hai bộ này dùng để chọn checkpoint. Ghép với 12 mẫu giọng của tts_v1, mỗi mẫu dùng cho 2 câu: 8 câu có mẫu tiếng Việt, 8 tiếng Anh, 8 tiếng Trung; 12 câu giọng nam, 12 câu giọng nữ. Vì vậy 4 mẫu tiếng Việt của tts_v1 là đủ, không cần thêm mẫu.
- Thiết kế audio (naturalness và similarity): 6 hệ thống × 24 câu = 144 bài. Chia 6 nhóm theo hình vuông Latin: mỗi người chấm nghe 24 bài, mỗi câu đúng một lần, mỗi hệ thống 4 bài. Thứ tự ngẫu nhiên lưu trong mos_sessions.item_order. Cộng 3 bài làm quen không tính điểm và 2 bài kiểm tra chú ý. Điểm similarity của bài human_ref không đưa vào phân tích. Khoảng 15 phút mỗi phiên.
- Số người chấm: tối thiểu 20, mục tiêu 24 (4 người mỗi nhóm Latin), người Việt bản ngữ, đeo tai nghe, phòng yên tĩnh. Khi đủ 24 người: mỗi hệ thống có 120 điểm cho mỗi tiêu chí. Với độ lệch chuẩn điểm khoảng 0.9, nửa độ rộng CI 95% ước khoảng 0.2 đến 0.25 sau khi tính tương quan theo người chấm (ước lượng, chưa kiểm chứng), đủ thấy chênh lệch từ 0.3 điểm.
- MOS đồng bộ: 8 đoạn video 10 đến 20 giây từ e2e_v1 × 4 hệ thống TTS của bộ chính (indextts2_vi_m2, indextts25_vi_m2, indextts25_vi_m3, f5tts_vi_m2) = 32 video. Mỗi người xem 8 video, mỗi đoạn một lần, mỗi hệ thống 2 video, theo hình vuông Latin. Khoảng 6 phút. Bốn hệ thống này khác nhau chủ yếu ở cách khớp thời lượng, nên tiêu chí sync so được trực tiếp mức 2 và mức 3.
- A/B: ba so sánh, mỗi so sánh dùng 30 câu của mos_v1. AB1: indextts25_vi_m2 với indextts2_vi_m2 (chứng minh giá trị fine-tune). AB2: indextts25_vi_m1 với indextts25_vi_m2 (regenerate so với ép dừng, cùng checkpoint). AB3: vixtts_m1 với hệ thống mặc định (đưa XTTS, mốc phổ biến trong các bài báo, vào so sánh mà không thêm ô MOS). Nếu sau MOS ứng viên mặc định và á quân vẫn hoà mà không phải cặp AB1 thì thêm AB4 cho cặp đó. Mỗi người chấm 24 cặp (8 cho mỗi so sánh), vị trí A và B đảo ngẫu nhiên và cân bằng. Ba lựa chọn: A hay hơn, B hay hơn, không phân biệt. Với 24 người có 192 phán đoán mỗi so sánh, mỗi câu được khoảng 6 người chấm. Canon chưa có bảng cho A/B: cần thêm tiêu chí preference vào mos_sets.criteria hoặc bảng ab_ratings.
- Kiểm soát chất lượng: trang chấm bắt nghe hết bài trước khi cho chấm. Loại phiên nếu điểm similarity trung bình của mms_tts_vie_m1 ≥ 4 (giọng cố định, không thể giống mẫu), hoặc naturalness trung bình của human_ref ≤ 2, hoặc sai bài kiểm tra chú ý, hoặc thời gian chấm trung bình dưới 3 giây mỗi bài. Báo số phiên bị loại trong báo cáo. Chỉ lưu biệt danh người chấm, xoá theo yêu cầu (canon mục 16).
- Thống kê MOS: trung bình mỗi hệ thống kèm CI 95% bằng bootstrap hai tầng (lấy lại người chấm, rồi lấy lại câu), 10.000 lần, viết bằng numpy. Báo thêm CI theo phân phối t (mean ± t·sd/√n) để đối chiếu. Báo n, số người chấm, số phiên bị loại.
- So sánh hai hệ thống: tính điểm trung bình mỗi câu cho từng hệ thống, ghép cặp theo câu, kiểm định Wilcoxon signed-rank (scipy.stats.wilcoxon). Hiệu chỉnh nhiều cặp bằng Holm (statsmodels.stats.multitest.multipletests, method='holm'), α = 0.05. Báo hiệu trung bình kèm CI bootstrap. Phân tích phụ: mô hình hỗn hợp score ~ system + (1|rater) bằng statsmodels mixedlm.
- Thống kê A/B: tỉ lệ ưu tiên = thắng / (thắng + thua), báo riêng tỉ lệ hoà. Kiểm định nhị thức hai phía H0: p = 0.5 bằng scipy.stats.binomtest, CI 95% Wilson qua proportion_ci(method='wilson'). Kiểm định phụ ở mức người chấm (sign test trên lựa chọn đa số của từng người) để tránh coi các phán đoán của cùng một người là độc lập.
- Liên kết với metric tự động: Spearman ρ giữa UTMOS và MOS, SECS và SMOS, |e_i| và MOS đồng bộ, ở mức câu và mức hệ thống (scipy.stats.spearmanr). Dùng kết quả này để bàn về hạn chế của UTMOS với tiếng Việt trong chương đánh giá (dữ liệu huấn luyện của utmos22_strong chưa kiểm chứng).
- Lịch theo giai đoạn: trong GĐ2 chốt mos_v1, thu human_ref (canon mục 16) và thử trang chấm nội bộ; cuối GĐ2, khi đã có checkpoint chính, dựng bộ MOS bằng bench run --suite mos rồi python -m app.eval.build_mos_set; đợt MOS và A/B chính diễn ra trong GĐ3: tổ chức đợt chấm trên web (mời người chấm, theo dõi tiến độ), rồi phân tích kết quả. Ở cổng kiểm tra sau bản fine-tune thử chỉ nghe nhanh nội bộ 3 thành viên × 20 câu, không tính là MOS chính thức.
- Xuất và phân tích: GET /eval/mos/results?set_id=...&format=csv, rồi script phân tích (đề xuất tên python -m app.eval.analyze_mos --set set_xxxxxxxx) sinh bảng và biểu đồ cho báo cáo, theo đúng khoá hệ thống <adapter>_m<mức>.

### Dùng metric để ra quyết định

- So sánh chỉ hợp lệ khi cùng testset_version, cùng profile GPU, cùng model chấm (PhoWhisper-large, wavlm-base-plus-sv, utmos22_strong, wmt22-comet-da), cùng bộ chuẩn hoá văn bản và cùng cấu hình thời lượng (speech_span top_db=40, max_atempo, max_total_speedup). Nếu manifest khác nhau, dubcore.bench report từ chối ghép vào cùng một bảng.
- Ngưỡng cứng cho hệ thống muốn làm mặc định (đề xuất), xét theo khoá <adapter>_m<mức>: tỉ lệ hỏng ≤ 2%, CER ≤ 5% và WER ≤ 10%, VRAM đỉnh ≤ 11 GB trên gpu12 (đo theo toàn GPU trừ nền), RTF ≤ 1.0, không câu nào có total_speedup vượt max_total_speedup (1.3), clone được giọng, giấy phép cho phép dùng nghiên cứu. Không qua ngưỡng cứng thì không được chọn, dù metric khác tốt.
- Chọn hệ thống mặc định (bảng baseline cuối GĐ1, chọn lại cuối GĐ3): trong các khoá qua ngưỡng cứng, xét lần lượt (a) WER thấp hơn, coi là hoà khi chênh dưới 1 điểm % hoặc CI 95% của hiệu chứa 0; (b) SECS cao hơn, hoà khi chênh dưới 0.01; (c) tỉ lệ trong ±10% cao hơn; (d) RTF thấp hơn. Từ khi có MOS trong GĐ3: MOS tự nhiên và SMOS thay cho (b), A/B quyết định khi vẫn hoà. Khoá thắng quyết định adapter của stages.tts và mức đề xuất cho options.tts.duration_mode; nếu mức đề xuất khác 2 thì phải sửa mặc định ở canon mục 3.
- Chọn mức thời lượng cho từng adapter: lấy mức có tỉ lệ trong ±10% cao nhất, với điều kiện WER không tăng quá 1 điểm % và UTMOS không giảm quá 0.1 so với lượt none; hoà thì lấy mức có total_speedup p95 thấp hơn. post_stretch chỉ là dự phòng cuối. Tỉ lệ câu tràn khe (flag too_long) trên 3% thì phải xem lại max_chars_per_second ở khâu dịch trước khi đổi TTS.
- Cổng kiểm tra sau bản fine-tune thử (python -m dubcore.bench run --suite gate --presets indextts25_vi --strategies none, trên gate_v1): qua khi đồng thời có WER (PhoWhisper-large, đã chuẩn hoá) ≤ 15% và cận trên CI 95% ≤ 18%; sàn ASR trên ghi âm thật ≤ 6%, nếu sàn cao hơn thì ngưỡng là sàn cộng 10 điểm %; tỉ lệ hỏng ≤ 5%; tỉ lệ câu đọc lại audio tham chiếu ≤ 2%; 3 thành viên nghe 20 câu, ít nhất 80% câu nghe hiểu. Cổng dùng WER, không dùng CER. Không qua thì chuyển nhánh B (fine-tune IndexTTS2 bằng trainer cộng đồng) với cùng dữ liệu đã chuẩn hoá, giữ indextts2_vi làm mặc định. Nhánh B dùng tokenizer của IndexTTS2, không dùng chung tokenizer tiktoken của 2.5.
- Chọn checkpoint trong GĐ2: mỗi checkpoint đăng ký thành adapter indextts25_vi (preset trỏ tới checkpoint, ghi sha256 vào models.lock.yaml) và tự chạy bench run --suite smoke rồi --suite gate. Giữ checkpoint có WER thấp nhất, hoà thì lấy SECS cao hơn. Dừng sớm khi 3 lần đánh giá liên tiếp WER không giảm thêm ít nhất 0.5 điểm %.
- Một thay đổi (model, prompt, tham số, checkpoint) được coi là cải thiện khi đủ ba điều kiện: metric chính của khâu tốt hơn mức tối thiểu có ý nghĩa thực tế; CI 95% của hiệu (bootstrap ghép cặp theo câu hoặc theo clip, 10.000 lần) không chứa 0; không vi phạm guardrail. Mức tối thiểu đề xuất: WER hoặc CER giảm 1 điểm %, SECS tăng 0.01, UTMOS tăng 0.1, tỉ lệ trong ±10% tăng 3 điểm %, DER giảm 2 điểm %, COMET tăng 0.01, chrF++ tăng 1, SI-SDR tăng 0.5 dB, RTF giảm 10% với thay đổi hiệu năng. Guardrail: các metric khác của khâu không xấu đi quá mức tối thiểu tương ứng, VRAM không vượt 11 GB.
- Quy tắc riêng từng khâu: separate giữ htdemucs_ft làm mặc định như configs/pipeline.yaml chỉ khi SI-SDR vocals hơn htdemucs ít nhất 0.5 dB và WER ASR trên stem không tăng, vì README Demucs ghi htdemucs_ft chậm khoảng 4 lần; nếu không thì đổi stages.separate về htdemucs. asr chọn cấu hình (batch, compute_type, VAD) có WER hoặc CER thấp nhất mà vẫn trong ngân sách VRAM. diarize xét DER theo câu (collar=0.5, tức ±0.25 s) trước, rồi sai số số người nói. translate xét COMET trước, rồi chrF++, kèm ràng buộc tỉ lệ vượt vi_max_chars ≤ 10%, tuân thủ glossary 100% và tỉ lệ dùng đúng xưng hô theo ma trận không giảm.
- Metric tự động và người nghe: nếu Spearman ρ mức hệ thống giữa UTMOS và MOS dưới 0.5, hoặc thứ hạng bị đảo, thì báo cáo chỉ trình bày UTMOS như tham khảo và quyết định cuối dựa trên MOS và A/B.
- Hồi quy: chạy bench run --suite smoke mỗi khi merge thay đổi trong dubcore hoặc cấu hình adapter. Đánh dấu đỏ khi vi phạm guardrail so với baseline đã chốt. Baseline chỉ được cập nhật bằng quyết định ghi trong report.md.
- Đóng băng cuối GĐ3: không đóng băng nếu thời gian xử lý trên 3 phút mỗi phút phim, có OOM trên e2e_v1, lỗi hệ thống trên 2% job, hoặc p95 API vượt ngưỡng. Khi đó ưu tiên sửa hiệu năng và độ tin cậy trước tính năng mới.
- Báo cáo: mọi số trong chương đánh giá ghi n, CI 95%, testset_version, run_id và khoá hệ thống. Số đo trước khi chốt bộ test không đưa vào bảng chính. Điều chưa kiểm chứng phải ghi rõ trong phần hạn chế: VRAM của COMET, regenerate cho indextts2_vi cần tự vá, ép dừng (mức 2) của IndexTTS do nhóm tự viết, nạp GGUF tách đôi, dữ liệu huấn luyện của utmos22_strong, hành vi NVML trong container trên máy của nhóm. Đã kiểm chứng, không còn ghi là hạn chế: tham số speed của Xtts.inference ở fork thinhlpg/TTS tag 0.1.1 (length_scale = 1 / speed) và speaking_rate của VitsModel.forward trên transformers main (bản cũ chỉ có thuộc tính model.speaking_rate).
- Tokenizer của indextts25_vi (canon mục 18): IndexTTS 2.5 đã có 'vi' trong LANGUAGES (chỉ số 19) và hàng lang_embedding tương ứng, nên chỉ huấn luyện hàng có sẵn, không thêm token hay hàng embedding mới. Chỉ mở rộng tokenizer (file .tiktoken và text_embedding, không dùng extend_bpe.py) khi metric số token mỗi âm tiết vượt ngưỡng đã duyệt. Quyết định ghi trong report.md trước khi port trainer ở đầu GĐ2.
- Độ to: mục tiêu là -16 LUFS (nghe trên web, canon mục 18). Metric đọc mục tiêu từ stages.mix.params.loudnorm_i, nên muốn đổi mục tiêu (ví dụ -23 LUFS theo EBU R128 cho phát sóng) thì chỉ sửa cấu hình mix, không sửa metric.

METRIC-END

## Rủi ro và cách xử lý

IndexTTS 2.5 chưa hỗ trợ tiếng Việt và không có code huấn luyện chính thứcPort trainer cộng đồng của IndexTTS2 sang 2.5. Cổng kiểm tra sau bản fine-tune thử: WER trên khoảng 15% thì chuyển sang IndexTTS2, bản đã có người fine-tune tiếng Việt thành công. Dữ liệu, chuẩn hoá văn bản và đánh giá dùng chung nên không mất công. Riêng tokenizer khác nhau: 2.5 dùng tiktoken, IndexTTS2 dùng SentencePiece.

Thiếu GPU 24 GB cho fine-tune đầy đủColab hoặc Kaggle (T4 16 GB) chỉ đủ cho bản thử 20 đến 30 giờ bằng LoRA. Bản chính cần RTX 3090/4090 hoặc thuê A100 theo giờ, khoảng 1 đến 4 ngày cho 200 giờ dữ liệu (ước lượng).

Dữ liệu viVoice, PhoAudiobook cần đăng ký bằng email trườngĐăng ký ngay đầu giai đoạn 1. Cả hai chỉ cho phép phi thương mại, đủ cho đồ án nhưng phải ghi rõ nếu công bố trọng số.

Khớp thời lượng chính xác của IndexTTS 2.5 không có trong code công khaiTại commit d9e41aa, `model_v2.py:768` gán cứng ô thời lượng bằng 0, chỉ còn `duration_factor` 0,5 đến 2,0 (co giãn tốc độ ở S2M). Làm mức 1 ngay trong giai đoạn 1 để pipeline chạy được, rồi tự xây mức 3 trong lúc fine-tune.

Ít dữ liệu, model có thể bỏ qua embedding TTheo dõi sai lệch thời lượng trên tập valid theo từng checkpoint. Nếu mức 3 không tốt hơn mức 1 thì giữ mức 1 cho demo và báo cáo kết quả so sánh như một phát hiện.

Câu dịch tiếng Việt dài hơn câu gốcPrompt yêu cầu dịch ngắn theo số âm tiết ước tính từ thời lượng, cho phép tràn nhẹ sang khoảng lặng kế tiếp, giới hạn co giãn tốc độ trong khoảng 0,85 đến 1,25.

Dồn nhiều việc backend ở giai đoạn 1Cắm model có sẵn nguyên bản trước, tối ưu sau. Giao diện web làm trên API giả lập sinh từ OpenAPI nên không phải chờ backend; adapter TTS được cắm và kiểm thử song song.

Ma trận xưng hô chặn khâu dịchKhâu translate chỉ chạy khi ma trận đã duyệt, nên trạng thái awaiting_speakers, endpoint ma trận, address_suggest bản đơn giản và trang Ma trận xưng hô phải làm sớm trong GĐ1. API giả lập trả ma trận mẫu để giao diện web không phải chờ.

Suy luận người nghe hoặc quan hệ nhân vật saiNgười dùng sửa ô trong Ma trận xưng hô; hậu kiểm gắn "Cần kiểm tra" cho câu lệch ma trận. Đo Độ đúng người nghe trên mt_v1 để biết mức sai. Tự xưng chỉ một giá trị mỗi nhân vật, ghi rõ là hạn chế.

Phim nhiều người nói chồng lên nhauChọn bộ test chủ yếu hội thoại lần lượt, ghi rõ giới hạn trong báo cáo.