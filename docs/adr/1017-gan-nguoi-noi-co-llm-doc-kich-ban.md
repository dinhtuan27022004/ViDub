# 1017. Gán người nói có LLM đọc kịch bản; câu không lời luôn giữ tiếng gốc

- Trạng thái: chấp nhận (25/11/2026, theo đề xuất của người dùng và kế hoạch sửa chất lượng ngày 24/11/2026; góp ý
  trên kế hoạch: "các câu không mang nội dung thì không cần text to speech, giữ cho film hay nhất có thể")
- Phạm vi: dubcore (`audio/attribution.py`, `audio/speaker_embed.py`, `audio/diarize.py`,
  `translate/attribution.py`, `translate/llm.py`, `translate/nonverbal.py`, `translate/stage.py`, `core/run.py`,
  `adapters/translate/llm_api.py`), configs (stages.diarize.attribute, evidence), schemas, server, web; sửa ADR
  1004 (gộp lượt ngắn), 1011 (story chỉ mô tả, không sửa nhãn), 0997 (câu không lời)
- Sửa bởi ADR 1030 (09/12/2026): mục 4 chỉ áp dụng khi bật `llm_speaker`; mặc định người nói theo nhãn âm học.

## Bối cảnh

Trên job_jqnqddf3 (MOSS, 16 người nói, 15 nhân vật cho 5 phút):

- Tiếng hét của tù nhân bị gán cho Tần Vương.
- Tiếng cười "哈哈哈哈" nằm cuối câu nên bị dịch "Ha ha ha ha!" rồi đọc bằng TTS.
- "你什么意思" của tù nhân bị dính vào lời Tần Vương.
- Hai câu kết thúc bằng "是" (thuộc hạ đáp) vẫn đọc bằng giọng Tần Vương.
- Một câu 17,9 s gộp lời nhiều người.

Nguyên nhân:

- Whisper chép tiếng Trung gần như không dấu câu nên câu chỉ chia theo khoảng lặng.
- Lượt dưới 1 s hoặc dưới 2 từ bị gộp vào lượt kề (ADR 1004), đúng loại "是", "那" và tiếng cười.
- Câu nhận nhãn có độ chồng thời gian lớn nhất, không xét nội dung.

## Quyết định

1. **Đơn vị lời**: chia câu asr tại MỌI chỗ đổi nhãn diarizer theo từng từ và tại chỗ ngừng từ 0,3 s.
2. **Chứng cứ âm học** (`stages.diarize.evidence`): embedding WavLM x-vector (microsoft/wavlm-base-plus-sv, đã có
   trên máy) và cao độ cho đơn vị từ 0,4 s. Nhãn âm học luôn là nhãn diarizer, vì nó đã nghe cả phim. Embedding chỉ
   đo nhãn đó chắc tới đâu: biên = độ giống tới tâm nhãn của nó (bỏ-một-ra) trừ độ giống lớn nhất tới tâm khác.
   Lệch so với kế hoạch (ECAPA): WavLM chạy được trong venv moss của khâu diarize, không cần thêm thư viện. Trên
   job này nó phân biệt kém giọng nữ (độ giống giữa các nhân vật 0,85–0,93), nên nó chỉ dùng để đo độ chắc.
3. **LLM** (adapter dịch của job, `llm_api`; `run.py` đưa cấu hình translate đã phân giải vào khâu diarize, adapter
   chạy được không cần httpx) nhận danh sách đơn vị (nhãn đổi thành P1, P2…, mức chắc, giới tính giọng). Nó trả cho
   từng đơn vị: người nói (nhãn có sẵn hoặc NEW), độ tin, có phải không lời, có kết thúc câu, lời có dấu câu (chỉ
   nhận khi bỏ dấu ra đúng bằng lời gốc), lý do. Kèm theo: cặp nhãn nên gộp, lỗi chép đồng âm, mô tả nhân vật. Cửa sổ
   80 đơn vị, chồng 15.
4. **Luật hợp nhất**:
   - Âm học chắc (từ 1,5 s, ít nhất 90 % nằm trong lượt, biên từ 0,15) mà LLM nói khác: giữ âm học, gắn
     `flags.speaker_conflict`.
   - Âm học yếu: theo LLM khi LLM tin từ 0,6.
   - NEW chỉ khi embedding không giống tâm nào quá 0,45.
   - Gộp nhân vật chỉ khi LLM đề xuất, cùng giới tính, và cả hai chiều giọng giống tâm bên kia gần bằng tâm của
     chính nó (kém không quá 0,03).
   - Ghi `speaker_source` (acoustic/llm/user), `speaker_confidence`, `speaker_reason`.
5. **Chia lại câu**:
   - Câu là chuỗi đơn vị liền nhau cùng người nói, cắt thêm tại dấu kết câu của LLM khi phần đang gom đã dài từ 4 s.
   - Đơn vị không lời thành câu `keep_original` riêng (by "rule" hoặc "llm"). Câu đó phát giọng thật của diễn viên
     nên luôn đúng người.
   - Đơn vị lẻ cuối câu này thuộc câu sau (hoặc ngược lại) thì được nối sang: cùng người nói, câu trước chưa kết
     thúc, cách dưới 0,5 s; đơn vị ngắn dưới 0,5 s như "那," thì dưới 2 s.
   - Lời gốc nhận thêm dấu câu của LLM, giúp khâu dịch.
6. **Câu không lời không bao giờ qua TTS**, ba lớp:
   - luật thán từ cũ;
   - LLM đánh dấu đơn vị không lời, kể cả giữa câu;
   - câu dịch chỉ toàn thán từ ("Ha ha ha!", "A a a!", `is_vi_interjection`) được chuyển về giữ tiếng gốc khi câu gốc
     ngắn hoặc cũng là âm thanh (`vi_keep_allowed`). Câu gốc dài mà dịch ra "Hả?" là dịch hỏng, không phải câu không
     lời.
7. Lỗi chép đồng âm ghi ở `attribution.corrections`. Khâu dịch thay chúng trong lời đưa đi dịch, không đổi lời gốc.
8. Adapter dịch không có LLM (nllb200, mock), LLM hay mạng lỗi: gán theo lượt như cũ (ADR 1004). Chế độ một người
   nói tắt bước này.

## Hệ quả

- Khâu diarize gọi LLM: phim 30 phút (khoảng 900 đơn vị) thêm khoảng 12 lượt gọi. Job 5 phút: 124 đơn vị, khâu
  chạy 106 s (MOSS 67 s).
- Trên job_jqnqddf3:
  - "你什么意思" về tù nhân, hai chữ "是" tách ra cho thuộc hạ;
  - tiếng cười và tiếng hét thành câu giữ tiếng gốc;
  - lời gốc có dấu câu;
  - 5 lỗi chép đồng âm được chỉ ra (大汤→大唐, 前进点饭→闺范…).
- Phần lớn cải thiện đến từ việc chia theo đơn vị lời mà không gộp lượt ngắn: nhãn từng từ của MOSS vốn đúng ở các
  chỗ đó. Lần chạy đầu lấy nhãn "giống nhất" theo embedding làm nhãn âm học, nên LLM "quyết" 49/124 đơn vị, phần
  lớn chỉ là đồng ý với MOSS. Từ khi lấy nhãn diarizer làm nhãn âm học và chặn LLM dưới 0,6 độ tin, LLM chỉ đổi
  1 đơn vị, không có mâu thuẫn.
- Chi tiết từng đơn vị ở diarize/evidence.json, để soát và chỉnh ngưỡng bằng nhãn tay.
- Server lưu speaker_source, speaker_confidence, speaker_conflict, speaker_reason. Người dùng đổi người nói thì
  speaker_source = user, bỏ cờ. Duyệt phụ đề hiện cờ "Người nói chưa chắc".
- Ngưỡng hiện chỉnh trên một job. Cần thêm nhãn tay theo từ (lệnh `bench sync --write-label-template`) ở ít nhất
  hai clip khác thể loại trước khi chốt.
