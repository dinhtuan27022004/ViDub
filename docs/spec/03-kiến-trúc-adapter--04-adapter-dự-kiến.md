## Kiến trúc adapter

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

