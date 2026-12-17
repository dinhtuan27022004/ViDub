## Kiến trúc adapter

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

