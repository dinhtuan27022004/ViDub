# 1028. Giới tính theo model giọng thay cao độ; từ bị dồn mốc ở chỗ đổi lượt theo người nói trước

- Trạng thái: chấp nhận (01/12/2026, theo phản hồi "sao lại có câu dịch là cô giải thích tôi nghe bất ngờ là
  gì? fix đi")
- Phạm vi: dubcore (`audio/gender.py` mới, `audio/speaker_embed.py`, `audio/diarize.py`, `audio/attribution.py`,
  `translate/prompts.py`), `configs/pipeline.yaml`, `models.lock.yaml`
- Nối tiếp: ADR 1017 (gán người nói có LLM), ADR 1024 (gợi ý giới tính theo cao độ hay sai)

## Bối cảnh

`job_mf0ecd1r` là clip 22 giây của phim *Nhường viên đạn bay*: hai người đàn ông quát nhau "翻译翻译，什么叫惊喜".
Có phụ đề cứng tiếng Trung. Bản dịch xưng "cô" suốt clip ("Tôi bảo cô giải thích cho tôi nghe bất ngờ là gì!").

**Giới tính.** Khâu diarize đoán giới tính theo cao độ trung vị: trên 165 Hz là nữ (`speaker_embed.gender_of`,
`refs.guess_gender`). Khi quát, giọng hai người lên 200–372 Hz, nên 9/11 đơn vị lời bị tính là nữ. Danh sách
nhân vật của LLM gán người nói ghi "Người phụ nữ 1/2/3". Phần đọc hiểu kịch bản viết "Một người phụ nữ liên tục
yêu cầu…", và ma trận xưng hô chọn "tôi – cô". Gợi ý của ADR 1024 ("giới tính theo cao độ hay sai với giọng hét")
không cứu được, vì lời thoại không có đại từ hay danh xưng nào để LLM tự sửa.

**Ranh giới câu.** WhisperX không đặt được mốc cho chữ 惊喜 cuối câu và dồn nó vào 60 ms ngay đầu lượt sau
(9,36–9,42 và 10,44–10,50). Khi chia câu theo người nói, chữ này rơi sang người kia: "不用翻译，就是 | 惊喜，难道你听不懂
什么叫 | 惊喜？我就想…". Kết quả là thêm một nhân vật SPK_2 không có thật và hai câu cụt ("Không cần dịch, là...").

## Quyết định

### 1. Giới tính theo model phân loại giọng (`dubcore.audio.gender`)

- Model là `JaesungHuh/voice-gender-classifier`: ECAPA-TDNN, giấy phép MIT, huấn luyện trên VoxCeleb2, 62 MB.
  Model nằm ở `${DUB_DATA_DIR}/models/voice-gender-classifier` và đã ghi vào `models.lock.yaml`. Kiến trúc chép
  từ `model.py` của repo gốc (MIT) nên không cần `huggingface_hub` lúc chạy.
- Cấu hình ở `stages.diarize.evidence.gender_model`, chạy trong venv moss cùng embedding WavLM.
- `add_evidence` gắn `Unit.female_p` (xác suất giọng nữ) và `Unit.gender` theo model. Từ 0,7 trở lên là nữ, từ
  0,3 trở xuống là nam, ở giữa là null. LLM gán người nói và luật gộp nhãn dùng giới tính này.
- `speakers[].gender` lấy theo model sau khi đã chia lại câu (`speaker_genders`). Cách gộp: trung bình log-odds
  của từng câu, trọng số là thời lượng (cắt ở 4 giây), bỏ câu giữ tiếng gốc. Nhân vật có dưới 0,8 giây chứng cứ,
  hoặc rơi vào vùng không chắc, thì để null thay vì đoán theo cao độ.
- Thiếu model, thiếu torch (profile dev) hay model lỗi thì quay về cao độ như cũ.
- Prompt đọc hiểu kịch bản ghi "giới tính máy đoán theo giọng, có thể sai", không còn nói "theo cao độ".

### 2. Từ bị dồn mốc ở chỗ đổi lượt theo người nói trước (`attribution._fix_collapsed`)

Trong `build_units`, một từ được coi là bị dồn mốc khi thỏa cả hai điều kiện:

- có từ 2 chữ Hán trở lên (hoặc từ 4 chữ cái Latin trở lên);
- dài dưới `COLLAPSED_S` = 0,1 giây.

Từ như vậy nằm đúng chỗ nhãn diarizer đổi thì lấy nhãn của từ trước, khi có dấu câu ngay sau nó trong lời ASR,
hoặc khi nó sát từ trước hơn từ sau. Từ một âm tiết ("是") và từ có mốc bình thường giữ nguyên nhãn.

## Đo

Bản sao eval `/data2t/ViDub/data/eval/jobs/job_mf0ecd1r_fix` chạy lại asr, diarize và translate (gemini-flash-3.8
qua xah); job thật không bị đụng.

| | Trước | Sau |
|---|---|---|
| Nhân vật | 3, cả ba "nữ" | 2, cả hai "nam" |
| Xưng hô | tôi – cô | tôi – anh |
| Câu 5–6 | "不用翻译，就是" / "惊喜，难道你听不懂什么叫" (SPK_2) | "不用翻译就是惊喜。难道你听不懂什么叫惊喜？" |

Bốn lần dịch lại đều ra "anh". Model giới tính chạy trên các job cũ:

- Các nhân vật rõ giọng: kết quả trùng cao độ (job_vre7q7hm, job_ne30fq5x, job_821f067v, phần lớn job_jqnqddf3).
- Các chỗ hai cách lệch nhau mà xem được hình: model đúng. Đó là Châu Tinh Trì ở job_8ky1qjcr (cao độ ra "nữ"
  cho SPK_0 và SPK_2) và nhân vật Giận Dữ ở job_2vvtd5nk (cao độ ra "nữ" cho SPK_1 và SPK_2).
- job_jqnqddf3 SPK_2: cao độ ra nữ, model ra nam; khung hình không đủ để kết luận.

## Chưa giải quyết

- **Từ khoá lặp lại dịch hai kiểu.** 翻译 thành "giải thích" ở lời hỏi nhưng "dịch" ở lời đáp ("Cần dịch à?" chỉ
  được 3 âm tiết). Đã thử thêm luật "từ khoá nhắc lại dịch một kiểu, chọn cách ngắn nhất" vào prompt dịch và
  prompt soát. Sau 6 lần chạy kết quả vẫn lẫn lộn, nên đã gỡ ra. Hướng tiếp theo: tự tìm từ khoá lặp ở nhiều câu
  của nhiều người nói và đưa thành thuật ngữ cụ thể trong lô, thay vì một luật chung chung.
- **Câu 5 sai nghĩa.** "不用翻译就是惊喜" (thiếu dấu phẩy) bị hiểu là "không dịch mới là bất ngờ".
- **Whisper bỏ sót chữ.** Whisper bỏ chữ 惊喜 cuối clip ("什么他妈的叫他妈的"). Cả lỗi này lẫn câu 5 cần nguồn đối
  chiếu như phụ đề cứng hoặc cho LLM nghe audio (ADR 1024).

## Hệ quả

- Khâu diarize nạp thêm một model 62 MB. Trên CPU mỗi câu mất khoảng 0,1 giây.
- `diarize/evidence.json` có thêm trường `female_p` cho từng đơn vị.
- Job cũ giữ giới tính cũ cho tới khi chạy lại từ khâu diarize.
