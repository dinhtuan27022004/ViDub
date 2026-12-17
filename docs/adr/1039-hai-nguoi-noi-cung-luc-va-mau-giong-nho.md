# 1039. Hai người nói cùng lúc: giọng Việt được đè lên nhau; câu nói khẽ có mẫu giọng riêng

- Trạng thái: chấp nhận (16/12/2026, theo phản hồi của người dùng trên job_hgc9wknb: "2 người cùng nói thì lại để 2
  người đó phát âm khác thời điểm", "đoạn đầu là cảnh nói thầm, đoạn sau mới hét lên")
- Phạm vi: dubcore (`audio/overlap.py`, `core/crosstalk.py` mới; `audio/asr`, `attribution`, `diarize`, `refs`;
  `translate/budget`, `stage`; `tts/stage`, `emotion`, `intensity`, `ref_condition`), configs, schemas/job.schema.json
- Sửa: ADR 1030 (LLM chọn người nói: bật lại chỉ ở vùng nói chồng), ADR 1022 (không dựng mẫu giọng nhẹ), ADR 1025
  (câu chỉ lấn khoảng trống, không lấn câu kế tiếp)

## Bối cảnh

Cảnh tòa án A Few Good Men (0:28): Kaffee hét liên tục, Ross và thẩm phán chen vào giữa chừng.

- Whisper chép cả phim thành một dòng lời, MOSS gán mỗi thời điểm cho một người. Hai người nói cùng lúc vì thế thành
  các câu nối đuôi nhau. Khe của người đang nói bị cắt đúng chỗ người kia chen vào, nên giọng Việt bị nén tới 1,3 lần
  mà vẫn tràn (câu 5, 7, 8, 18).
- Ở chỗ lẫn hai giọng, MOSS gán sai 5 trên 18 đơn vị lời. LLM đọc kịch bản đoán đúng cả 5 nhưng bị bỏ qua (ADR 1030).
- Mẫu giọng của Kaffee chỉ ghép từ lời hét, nên hai câu đầu nói gần như thì thầm (nhỏ hơn mẫu khoảng 13 dB) vẫn ra
  giọng gắng.

## Quyết định

1. **Dò vùng hai người nói cùng lúc.** Cuối khâu asr chạy model phân đoạn của pyannote community-1 (đã cài sẵn, dưới 1
   giây mỗi phim), ghi `overlap_speech` vào job.json. Thiếu model hay lỗi thì coi như không có vùng nào.
2. **Giọng Việt được đè lên nhau ở đó.** Câu chạm vùng nói chồng được nói dư sau chỗ câu gốc dứt (`talk_room_s`, tối
   đa 1,2 giây), đè lên câu của người khác, chỉ dừng trước câu kế tiếp của chính người đó. Ngân sách âm tiết và khe TTS
   cùng dùng số này. Khâu mix vốn đã trộn câu chồng nhau trên nhiều làn. Câu ngoài vùng giữ luật cũ.
3. **Người nói ở vùng đó có xét LLM** (`attribute.llm_crosstalk`): câu được chia thêm ở dấu câu, và người nói LLM chọn
   được tính. Ngoài vùng, LLM chỉ được tính khi embedding cũng nghiêng về cùng người, hoặc khi nhãn của máy là nhãn "ma"
   (cả phim dưới 1 giây). Không bao giờ nhận nhãn mới hay gộp nhãn. `llm_speaker` vẫn tắt.
4. **Mẫu giọng tránh vùng nói chồng**, trừ khi nhân vật không còn đoạn nào khác.
5. **Mẫu giọng nhỏ** (`refs/SPK_n.soft.cond.wav`): câu nhỏ hơn mẫu thường từ 9 dB dùng mẫu ghép từ các câu nhỏ của
   chính nhân vật, câu to nhất trong số đó trước. Câu đọc sai thì lần sinh lại thử mẫu thường.
6. **Mẫu lặp làm dự phòng** (`refs/SPK_n.loop.cond.wav`): nhân vật có dưới 2 giây lời mẫu, câu đọc sai thì lần sinh lại
   thử mẫu lặp hai lần. Không dùng làm mẫu chính.

## Đã cân nhắc

- **Tách hai giọng thành hai file tiếng** (MossFormer2, SepFormer, TIGER): chưa chạy thử. Chỉ cách này mới lấy lại được
  lời bị giọng người kia che hẳn, mà cả Whisper lẫn MOSS đều không chép ra.
- **Bật lại `llm_speaker` toàn bộ**: không. Trên các phim khác LLM khác máy gần như chỉ ở nhãn mới hoặc khi không chắc.
- **Lặp mẫu ngắn cho mọi câu**: không, xem bảng dưới.

## Số đo

job_hgc9wknb, hai bản đặt cạnh nhau (bản mới giữ nguyên lời dịch cũ ở các câu không đổi):

| | Trước | Sau |
| --- | --- | --- |
| Đơn vị gán sai người | 5/18 | 0/19 |
| Câu ở chỗ nói chồng bị nén từ 1,25 lần | 5, 7, 8, 18 | 8, 18 |
| Câu 18 (bị nhét giữa hai người) đọc sai | 7/7 âm tiết | 3/7 âm tiết |
| Âm tiết đọc sai cả phim | 23/100 | 23/104 |

Nhãn đúng sai người nói do đối chiếu kịch bản phim, chưa có nhãn tay. Độ rõ chữ cả phim không đổi: phần được là đúng
người, đúng lúc, không bị nén.

Câu 3 và câu 8 nay tràn khe 0,26 và 0,47 giây. Câu 8 đè lên lời thẩm phán, đúng như phim.

Mẫu giọng nhỏ (2 câu, mỗi câu 5 hạt giống): cao độ giọng hạ từ khoảng 140 xuống 95 Hz, phần rung thanh giảm gần nửa
(0,64 còn 0,35 và 0,46 còn 0,23; tiếng gốc 0,11). Đổi lại một câu đọc sai nhiều hơn (0,2 lên 1,2 trên 10 âm tiết), câu
kia không đổi.

Mẫu lặp, số âm tiết sai trung bình:

| | Mẫu thường | Lặp hai lần |
| --- | --- | --- |
| Ross, 1,6 giây ghép từ 4 câu cụt (5 câu thử, 14 âm tiết) | 12,0 | 7,0 |
| 7 nhân vật phim khác, mẫu 1–3 giây, câu 2 âm tiết | 0,64 | 0,93 |
| như trên, câu 4 âm tiết | 0,29 | 0,39 |
| như trên, câu 10 âm tiết | 0,29 | 0,21 |

Vùng nói chồng trên 12 job: 3 vùng ở job này, 1 tới 3 vùng ở bốn job khác, 7 job còn lại không có, nên đa số phim
không đổi.

## Hệ quả

- Job cũ không có `overlap_speech`: phải tạo job mới (chạy lại từ asr) mới có thay đổi ở mục 1 tới 4.
- Lời bị che hẳn (thẩm phán gõ búa quanh giây 6 và 8–10) vẫn không được lồng tiếng.
- Đã thử kỹ trên một cảnh. Cần nghe thêm phim có cãi nhau, nói chen khác trước khi chỉnh ngưỡng.
