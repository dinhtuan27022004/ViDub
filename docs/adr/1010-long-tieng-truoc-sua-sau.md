# 1010. Lồng tiếng trước, sửa sau

- Trạng thái: chấp nhận (24/11/2026, theo yêu cầu người dùng: "ra phim lồng tiếng luôn rồi mới vào chỉnh"; bỏ
  hẳn luồng duyệt từng bước trước khi lồng)
- Phạm vi: dubcore (khâu translate), server (orchestrator, JobDetail, speakers, credit), web (trang tiến độ,
  trang video, ngăn kéo Cài đặt, Thông tin nhân vật, Duyệt phụ đề); thay ADR 1007, phần lớn ADR 1009; sửa
  đổi luồng 1, 2, 3 (docs/spec/05-chức-năng-trang-web--*), "Trạng thái job"
  (docs/spec/07-thiết-kế-hệ-thống--03-trạng-thái-job.md), Luồng credit mục 5

## Bối cảnh

Một video phải qua các bước Thông tin nhân vật (dừng `awaiting_speakers`) và Duyệt phụ đề (dừng
`awaiting_review`) mới ra phim lồng tiếng. Người dùng muốn có phim lồng tiếng ngay sau khi tải lên, xem thử rồi
mới chỉnh những chỗ chưa ưng. Phần sửa sau khi đã có video (Luồng 3: sửa câu, giọng, xưng hô rồi "Tạo lại
video", chỉ đọc lại câu đổi) đã có sẵn.

## Quyết định

1. **Job chạy một mạch** extract → separate → asr → diarize → translate → tts → mix → completed, không dừng chờ
   người dùng.
   - Không còn tuỳ chọn duyệt trước.
   - Cờ `run_params.review_approved` và trường `JobDetail.review_approved` bị bỏ.
   - Endpoint `POST /jobs/{id}/speakers/confirm` bị bỏ.
2. **Xưng hô do máy tự quyết trong khâu translate**:
   - Chưa có ma trận (job mới, vừa nhận lại nhân vật) hoặc còn đang gợi ý dở: khâu gợi ý như tác vụ
     `address_suggest` (chặng 0–0,1 của khâu, "Chọn cách các nhân vật xưng hô") rồi duyệt.
   - Có ma trận `ready` mà chưa duyệt bản hiện tại (người dùng sửa ô rồi chạy lại từ translate): duyệt
     nguyên bản đó.
   - Server nhập ma trận sau khâu translate (`jobfile_sync._import_translate_matrix`) và phát
     `address_matrix.updated` (reason `approved`).
   - Khâu translate không còn trả `ADDRESS_MATRIX_NOT_APPROVED`.
3. **Chỉ dừng khi không lồng tiếp được.** Ngay trước khâu tts, orchestrator kiểm (`_dub_blocker`):
   - adapter TTS chưa sẵn sàng (`tts_unavailable`);
   - có câu sai thời gian (`segments_bad_time`);
   - có nhân vật chưa có giọng (`speakers_without_voice`).

   Gặp một trong ba thì job dừng ở `awaiting_review`, ghi `run_params.pause_reason`; API trả
   `JobDetail.pause_reason`. Người dùng sửa rồi bấm Tiếp tục (`POST /approve`); approve không còn chặn câu
   thiếu lời Việt.
4. **Giọng dự phòng.** diarize xong, nhân vật chưa có giọng (không cắt được đoạn mẫu, hoặc giọng mặc định đã
   bị xoá) được gán giọng có sẵn đầu tiên (từ 10/12/2026 không chọn theo giới tính, ADR 1036). Thư viện không có
   giọng có sẵn nào thì để nguyên, job dừng theo mục 3.
5. **Câu thiếu lời Việt không làm hỏng video.** Khâu tts bỏ qua câu đó; khâu mix phát tiếng gốc ở khoảng đó
   thay vì im lặng (ADR 1013).
6. **Credit.**
   - Vẫn giữ tạm lúc tải lên và trừ khi ghép xong video lần đầu.
   - Chạy lại một video đã trả với cùng khoá giọng là `rerender` (miễn phí theo `rerun_edited: free`), chạy
     lại từ khâu nào cũng vậy (trước đây chỉ tts, mix). Lý do: người dùng trả tiền trước khi kịp sửa nhân vật
     hay bản dịch.
   - Đổi giọng khác là `new_version`, cũng từ khâu nào cũng vậy.
7. **Job cũ.**
   - Job đang `awaiting_speakers`: rerun cho phép from_stage tới translate (khâu translate tự gợi ý xưng hô).
   - Job đang `awaiting_review`: Tiếp tục như cũ.
8. **Web.**
   - Trang tiến độ theo đủ các khâu tới Ghép video và tự mở trang video khi xong.
   - Trang video có nút "Cài đặt" mở ngăn kéo gom các chức năng chỉnh sửa: Nhân vật và giọng, Sửa phụ đề,
     Cách xưng hô, Nhận lại nhân vật, Tạo lại video.
   - Thanh hành trình 4 bước bị bỏ. Trang Thông tin nhân vật và Duyệt phụ đề là công cụ mở từ ngăn kéo, có
     nút quay về video.

## Hệ quả

- Thời gian tới khi thấy kết quả đầu tiên dài hơn: phải chờ hết khâu tts (khoảng 1,95 lần độ dài video, ADR
  0999). Đổi lại người dùng không phải thao tác giữa chừng. Tổng thời gian GPU không đổi; job giữ pipeline liền
  một mạch.
- Không còn khoản giữ tạm treo vì người dùng bỏ dở ở bước duyệt.
- Không có người duyệt trước nên độ chính xác phải do máy tự kiểm:
  - đọc hiểu kịch bản và vai vế (ADR 1011);
  - LLM soát lại bản dịch (ADR 1012);
  - không bỏ sót lời thoại (ADR 1013);
  - nghe lại giọng Việt (ADR 1014).

  Câu máy chưa chắc được gắn cờ để người dùng xem ở ngăn kéo Cài đặt.

## Hiển thị kết quả máy tự kiểm (bổ sung 24/11/2026)

- **Migration 0008** thêm:
  - `jobs.story`: đọc hiểu kịch bản, ADR 1011;
  - `jobs.uncovered_speech`: đoạn lời chưa nhận ra, ADR 1013;
  - `segments.translation_reviewed` và `segments.translation_review`: soát bản dịch, ADR 1012.
- **Nghe lại giọng Việt** (ADR 1014) nằm trong `segments.tts_meta.verify`. Không cần cột mới; job.json xuất lại
  nguyên khối.
- **Server:** nhập các khối này sau khâu asr, translate, tts và sau tác vụ lẻ, rồi xuất ngược ra job.json để lượt
  chạy sau không mất.
  - Nhân vật còn tên mặc định nhận tên máy đọc được từ lời thoại; tên người dùng đã đặt giữ nguyên.
  - Người dùng tự sửa lời một câu thì bỏ đề nghị của lượt soát.
- **API:**
  - `JobDetail.story`: nhãn nhân vật dạng `spk_n`.
  - `JobDetail.uncovered_speech`.
  - `Segment.translation.reviewed` và `Segment.translation.review`.
  - `Segment.tts.verify {ok, cer, asr_text, attempts}`.
  - `Segment.flags.voice_mismatch`: suy từ verify, false khi giọng đã cũ. Lọc được bằng `?flag=voice_mismatch`.
- **Web:**
  - Nhãn câu "Giọng đọc chưa khớp lời" (nút tạo giọng mới), "Máy đã sửa" (nút "Dùng lại bản trước"), "Máy gợi ý
    sửa" (nút "Dùng gợi ý").
  - Ngăn kéo Cài đặt đếm câu nên xem lại theo các lý do đó và báo số giây lời máy chưa nhận ra.
  - Trang Nhân vật và giọng có thẻ "Máy hiểu kịch bản": tóm tắt, bối cảnh, hồ sơ nhân vật, quan hệ và vai vế.
