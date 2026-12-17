# 1024. Prompt dịch coi lời gốc là chữ ASR, giữ đủ ý khi ngân sách chật

- Trạng thái: chấp nhận (27/11/2026, theo phản hồi "phần dịch cho video gần nhất đang sai nội dung")
- Phạm vi: dubcore (`translate/prompts.py`, `translate/review.py`, `adapters/translate/llm_api.py`)
- Nối tiếp: ADR 0997 (văn nói), ADR 1011 (đọc hiểu kịch bản), ADR 1012 (soát bản dịch), ADR 1017 (sửa chép
  đồng âm khi gán người nói)

## Bối cảnh

`job_8ky1qjcr` là clip 27 giây của một phim Hồng Kông nói tiếng Quảng Đông: cảnh "bán thân chôn cha", người
cầm biển rao bán chính mình, còn ông già được thuê nằm giả xác. Video có phụ đề cứng tiếng Trung và tiếng Anh,
nên biết được lời thật. Job tạo với `source_lang: zh`. Whisper large-v3 tự nhận ngôn ngữ là `zh` (p = 0,93;
`yue` chỉ 0,017), nên chép tiếng Quảng Đông thành chữ Hán gần âm:

| Câu | ASR chép | Phụ đề cứng | Bản dịch cũ |
|---|---|---|---|
| 1 | 你死人也別動 | 等一下打死你都不能動 | cô đừng có nhúc nhích nhé |
| 3 | 你以為買到的錢全都給我，你別露點 | 你說將賣得的錢都全給我，你不要賴皮呀 | Anh nghĩ tiền đó tôi mua hết à, mơ đi. |
| 4 | 以你的智慧，哪有人能點到你 | 以你的智慧，那裡有人騙到你呀 | Ai lừa được cô chứ? (sót ý) |
| 2 | 好靚厚紙大便宜賣 | 好靚的孝子大平賣 | giấy dày đẹp mới tinh 100% giá rẻ bèo |

Khâu dịch (`llm_api`, `google/gemini-2.5-flash` qua OpenRouter) dịch nguyên chữ chép nhầm, vì prompt coi lời
gốc là kịch bản chuẩn. Câu 4 còn có lỗi thứ hai: bước soát đề nghị đúng bản đủ ý ("Với trí thông minh của cô, ai
lừa được cô chứ?", 12 âm tiết), nhưng bị `validate_correction` từ chối `too_long` (tối đa 6) và bị bỏ. Đây là
mẫu lặp lại: model lấp đủ âm tiết bằng tiểu từ ("đó nha") mà bỏ ý của câu gốc.

## Quyết định

### 1. Prompt nói rõ lời gốc là chữ ASR (`ASR_NOTE`, `ZH_ASR_NOTE`, `asr_note`)

Prompt dịch, prompt soát và prompt đọc hiểu kịch bản có thêm một khối:

- lời gốc do máy nghe chép, hay nhầm chữ đồng âm hoặc gần âm, sót chữ, ngắt câu sai;
- đọc hết cả đoạn trước khi dịch;
- chữ vô nghĩa hoặc trái mạch truyện thì đoán lời thật (đọc gần giống, hợp vai người nói) rồi dịch theo lời đó,
  không dịch nguyên chữ sai, không bịa thêm ý.

Với tiếng Trung, khối này nhắc thêm rằng phim có thể nói tiếng Quảng Đông, kèm vài từ chức năng tiếng Quảng
(唔, 係, 嘅, 佢, 咁, 冇, 喺, 嚟, 睇, 畀, 咪).

Prompt soát coi việc "dịch theo đúng chữ chép nhầm" là lỗi `meaning`. Ví dụ trong prompt là câu tự đặt, không
lấy từ phim thật, để khỏi lệch đánh giá.

### 2. Thứ tự ưu tiên và nói gọn mà đủ ý (`PRIORITY_RULE`, `COMPACT_RULE`)

Quy tắc độ dài của prompt dịch có thêm hai phần:

- **Thứ tự ưu tiên**: đủ ý, rồi xưng hô, rồi số âm tiết, rồi độ tự nhiên. Tiểu từ chỉ thêm khi đã đủ ý mà còn
  dư âm tiết.
- **Nói gọn khi ngân sách chật**: bỏ chủ ngữ, từ đệm, chọn từ ngắn, không bỏ ý.

Ví dụ trả lời của prompt có thêm câu `[10]` cho thấy cách nén ba ý vào 8 âm tiết. Quy tắc 2 của prompt soát nhắc
rằng bản sửa vượt tối đa sẽ bị bỏ.

### 3. Bản sửa đúng nghĩa mà quá dài thì rút gọn, không vứt (`review.fit_long_proposals`)

Trong một cửa sổ soát, bản sửa loại `meaning`, `omission` hoặc `terminology` mà `validate_correction` trả
`too_long` được gửi qua `translator.shorten` (prompt "Rút gọn giúp tôi" sẵn có), gộp một lần cho cả cửa sổ và
gọi ngoài khoá job.json.

- Bản rút gọn qua được `validate_correction` thì thay bản sửa, note thêm "đã rút gọn cho vừa thời lượng".
- Không qua được thì vẫn ghi từ chối như cũ.
- Lỗi `naturalness` quá dài vẫn bị bỏ như trước.
- Adapter không có `shorten` (nllb200, mock) thì bỏ qua bước này.
- Số liệu có thêm `review_fitted`.

### 4. Model suy luận bị cắt câu trả lời (`llm_api`)

Lỗi này lộ ra khi thử `google/gemini-3.8-flash`. Model bắt buộc suy luận, và token suy luận tiêu hết
`max_tokens` của lô (64 + 64 × số câu), nên câu trả lời chỉ còn ```` ```json {"1": ````. Đường lùi "câu đơn trả
lời trần" của `parse_id_map` lại nhận chuỗi cụt đó làm lời dịch, và chuỗi rác này đi tiếp sang TTS. Hai sửa:

- `llm_api.chat`: `finish_reason == "length"` thì gửi lại với trần `max_tokens × 4 + 1024`, tối đa
  `LENGTH_RETRY_CAP` 16384, không tính là một lần thử.
- `parse_id_map`: không nhận câu trả lời trần bắt đầu bằng rào ```` ``` ````, `{`, `[` hay chứa mảnh `{"khoá":`.

## Đo

Bản sao eval `/data2t/ViDub/data/eval/jobs/job_8ky1qjcr_tr`; job thật không bị đụng. Mỗi ô chạy cả khâu dịch
(đọc hiểu, ma trận, dịch, soát) hai lần. Đầu vào là lời ASR thật, vẫn chép nhầm.

| Cấu hình | Câu 1 "đánh chết cũng không được động" | Câu 4 giữ ý "khôn như…" | Câu 2 "giấy" (sai) |
|---|---|---|---|
| prompt cũ, gemini-2.5-flash | 0/2 | 0/2 | 2/2 |
| prompt mới, gemini-2.5-flash | 0/2 | 0/2 | 2/2 |
| prompt cũ, gemini-3.8-flash (suy luận low) | 2/2 | 2/2 | 2/2 |
| prompt mới, gemini-3.8-flash (suy luận low) | 1/2 | 2/2 | 1/2 |

Với lời gốc đúng theo phụ đề cứng (bản sao eval với chữ đúng và giới tính đúng), cả hai model dịch đúng nghĩa câu
2, 3, 5, 6. Gemini 2.5 Flash vẫn bỏ ý ở câu 1 và câu 4 phần lớn các lần.

Kết luận:

- **Model là đòn bẩy lớn nhất.** Gemini 3.8 Flash đắt hơn khoảng 2 lần mỗi lô (khoảng 0,0023 $ so với
  0,001 $).
- **Prompt mới giúp ít trên clip này.** Có một lần bước soát nghe ra đúng nghĩa câu 3 ("Nói kiếm được đưa hết
  cho tao, cấm lừa đấy!") nhưng bị luật xưng hô chặn. Phần nhắc ASR có tác dụng khi chữ chép sai nhẹ (một chữ
  đồng âm). Nó không cứu được chỗ sai sâu như 孝子 → 厚紙.
- **Lời gốc sai sâu thì phải nghe lại âm thanh.** Thử chép lại bằng `yue` (Whisper large-v3) thì đúng hơn ở vài
  câu (你話…, 以你嘅智慧邊人點到你) nhưng vẫn sai 孝子 → 後製. Cho Gemini 3.8 Flash nghe stem giọng (mp3 16 kHz)
  kèm lời ASR thì nó chép đúng gần như phụ đề cứng: 各位街坊, 好靚孝子大平賣, 你話籌埋到啲錢畀晒我, 你咪點我. Chi
  phí khoảng 0,02 $ cho 27 giây khi để suy luận mặc định. Đây là hướng làm tiếp, cần ADR riêng: cấu hình, cắt
  audio theo lô, adapter gửi `input_audio`, lùi về chữ khi nhà cung cấp không nhận audio.

## Hệ quả

- Prompt dài thêm khoảng 900 ký tự (khoảng 300 token) mỗi lô dịch, lô soát và lượt đọc hiểu.
- Bước soát có thể gọi thêm một lượt `shorten` mỗi cửa sổ, chỉ khi có bản sửa nghĩa quá dài.
- Model suy luận qua OpenRouter dùng được với `llm_api` mà không phải nâng `max_new_tokens`.
- Chưa đổi model mặc định. Muốn dùng 3.8 Flash thì đặt trong `override.yaml` của máy:
  `model: google/gemini-3.8-flash` và `extra_body: {reasoning: {effort: low}}`.
