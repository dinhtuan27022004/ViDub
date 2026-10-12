# 0703. Adapter align.whisperx_align: giữ số câu, nới mốc câu theo từ đã căn, nạp model theo ngôn ngữ, gom chữ Hán thành từ

- Trạng thái: chấp nhận
- Phạm vi: dubcore/dubcore/adapters/asr/whisperx_align.py, khối stages.asr.align của configs/pipeline.yaml

## Bối cảnh

- Protocol Aligner nhận câu và trả câu kèm words; contract test đòi số câu ra bằng số câu vào và mỗi từ nằm
  trong câu của nó. `whisperx.alignment.align` (3.8.6) luôn tách câu bằng nltk punkt_tab (thiếu dữ liệu thì
  `nltk.download` qua mạng; máy dev và image không có punkt_tab) và trả mỗi câu con một mục, câu không căn
  được thì trả words rỗng.
- Model căn mốc phụ thuộc ngôn ngữ (en: bundle torchaudio WAV2VEC2_ASR_BASE_960H, zh: wav2vec2-large-xlsr-53
  chinese), mà load() không có tham số ngôn ngữ. Bundle torchaudio thiếu file thì tự tải về model_dir.
- Tiếng Trung được căn theo từng ký tự (LANGUAGES_WITHOUT_SPACES); ký tự ngoài từ điển (số, dấu câu) căn bằng
  cột wildcard.
- `align` chỉ nhìn audio trong [start, end] của câu đưa vào: mốc câu của ASR cắt vào từ (đầu câu trễ, cuối câu
  sớm) thì CTC buộc phải nhét từ vào cửa sổ hẹp đó. Đo ngày 12/10/2026 trên clip_30s_en (model en mặc định):
  dời đầu cửa sổ trễ 0,6 s thì mốc từ đầu của cả 6 câu lệch đúng 0,6 s khi không nới; nới 1 s thì mốc từ trùng
  với lúc căn trong cửa sổ đúng (chênh tới 0,02 s); cuối cửa sổ sớm 0,4 s cũng vậy. faster-whisper-small (theo
  lô, VAD) trên hai clip 30 s và hai video mẫu 60 s (`data/samples`) lệch mốc câu so với ground truth tới 0,7 s
  ở đầu câu và 0,5 đến 1,2 s ở cuối câu. Một phần lệch đó là do ground truth đo theo năng lượng (ngưỡng 40 dB),
  tính cả tiếng thở, tiếng ồn micro: căn trong đúng cửa sổ ground truth thì từ đầu câu 2 bắt đầu sau mốc 0,74 s.

## Quyết định

- Trong lúc gọi `align`, thay `whisperx.alignment.nltk_load` bằng bộ tách "cả đoạn là một câu" (context manager,
  trả lại hàm gốc sau khi gọi): một câu vào ra một câu, không cần punkt_tab, không gọi mạng. Từ không căn được
  lấy mốc của từ liền trước.
- Căn mỗi câu trong cửa sổ nới thêm tối đa 1 s mỗi bên, nhưng không quá nửa khoảng trống tới câu kề (xếp theo
  start; câu đang chồng câu khác thì không nới phía đó), nên cửa sổ hai câu kề không chồng nhau. Sau khi căn,
  mốc câu chỉ được NỚI cho chứa trọn các từ (start = min(start ASR, từ đầu), end = max(end ASR, từ cuối)), không
  thu hẹp: đầu cuối từ do CTC căn hay sớm hơn đuôi âm thật, thu hẹp dễ cắt mất lời. Từ luôn nằm trong câu.
- Gọi `align` từng câu; câu không căn được giữ words sẵn có (mốc theo từ của Whisper, ADR 0702) và ghi cảnh báo.
- load() kiểm thư mục model (thiếu thư mục, hoặc không có model của ngôn ngữ nào: MODEL_LOAD_FAILED; kiểm tên
  file .pth của bundle torchaudio và cache HF `models--org--name/snapshots/*` trước khi gọi, để không tải ngầm),
  import thư viện và jieba. Model wav2vec2 nạp ở lần align đầu tiên theo ngôn ngữ của câu, giữ một model
  (đổi ngôn ngữ thì giải phóng model cũ). Vì run_asr gọi asr.unload() trước aligner.load(), model căn mốc luôn
  nạp sau khi Whisper đã giải phóng.
- Tiếng Trung: gom ký tự thành từ bằng `jieba.lcut` trên câu gốc (mốc từ = chữ đầu đến chữ cuối, điểm = trung
  bình), bỏ token chỉ là dấu câu; không có jieba thì chữ Hán giữ từng chữ, chuỗi chữ Latin/số liền nhau thành
  một từ. group_zh_words của khâu asr thấy từ nhiều chữ thì để nguyên.
- HF_HUB_OFFLINE mặc định 1 trong tiến trình khi model_cache_only (runner cũng đặt).

## Hệ quả

- Không đổi số câu, nên câu nhiều câu nói (Whisper gộp) vẫn là một câu; khâu diarize tách theo words khi hai
  người nói.
- Khe thời gian của câu sát lời thật hơn (đầu câu sớm lại, cuối câu dài thêm tới 1 s); câu kề nhau không
  chồng lên nhau vì cửa sổ chỉ dùng tới nửa khoảng trống.
- Thời gian nạp model căn mốc tính vào lần align đầu tiên, không vào load().
