# 1007. Lồng tiếng Việt sẵn trước khi duyệt phụ đề

- Trạng thái: thay bằng ADR 1010 (24/11/2026); trước đó chấp nhận (21/10/2026, theo yêu cầu người dùng "chỗ duyệt phụ đề phải tự chạy lồng tiếng Việt luôn")
- Phạm vi: server (orchestrator, JobDetail), web (trang Duyệt phụ đề), migration 0007; sửa đổi "Trạng thái job"
  (docs/spec/07-thiết-kế-hệ-thống--03-trạng-thái-job.md)

## Bối cảnh

Trước đây dịch xong thì job luôn dừng ở `awaiting_review` khi chưa có câu nào có giọng Việt. Muốn nghe giọng Việt,
người dùng phải bấm "Tạo giọng mới và nghe thử" ở từng câu, hoặc bấm Tiếp tục để lồng cả video (khi đó trang chỉ
còn xem được). Người dùng muốn vào Duyệt phụ đề là đã có giọng Việt sẵn, không phải bấm mới lồng tiếng.

## Quyết định

1. Dịch xong (hoặc job import đã có lời Việt xong diarize), orchestrator đẩy luôn khâu `tts` thay vì dừng. `tts`
   xong mà lượt chạy chưa được duyệt thì job mới dừng ở `awaiting_review` (progress 0,90). Cờ duyệt nằm ở
   `jobs.run_params.review_approved`, API trả ở `JobDetail.review_approved`.
2. Không lồng sẵn được thì dừng chờ duyệt ngay như trước: adapter TTS chưa sẵn sàng, có câu sai thời gian, hoặc
   có nhân vật chưa có giọng (cùng điều kiện mà approve kiểm). Người dùng sửa xong rồi Tiếp tục thì lồng như cũ.
   Câu thiếu lời Việt không chặn vì khâu tts bỏ qua câu đó.
3. Approve ghi `review_approved` và đặt khâu `tts` về pending. Khâu tts bỏ qua câu còn khớp hash (cùng run_no),
   nên chỉ đọc lại câu người dùng đã sửa. Không còn câu nào cần đọc lại thì khâu thoát trước khi nạp model, chạy
   tiếp mix. Hợp đồng approve giữ nguyên (`next_stage` vẫn là `tts`).
4. Rerun từ tts hoặc mix của job đã duyệt (cờ của lượt trước, hoặc khâu mix từng xong) giữ cờ, nên không dừng chờ
   duyệt lại. Rerun từ translate trở về trước thì xoá cờ: dịch lại, lồng sẵn rồi chờ duyệt lại.
5. Migration 0007 ghi cờ cho mọi job có khâu tts khác pending. Trước thay đổi này tts chỉ chạy sau khi đã duyệt,
   nên các job đó (đang lồng, lồng lỗi, đã xong) không bị dừng chờ duyệt lại.
6. Web có giai đoạn mới `voicing` (đang lồng tiếng sẵn, `review_approved` false):
   - trang hiện thông báo "Đang lồng tiếng Việt cho phụ đề" kèm phần trăm;
   - xem được phụ đề và video, chưa sửa được, nút Tiếp tục tắt.
   Khi duyệt, trình phát có nút Tiếng Việt / Tiếng gốc:
   - Tiếng Việt: trình trộn phát giọng Việt từng câu trên Âm thanh nền;
   - câu chưa có giọng, giọng đã cũ hoặc giữ tiếng gốc thì phát giọng gốc.
   Mỗi khi `job.status` đổi, web đọc lại chi tiết job để có `review_approved` mới.

## Hệ quả

- Tác vụ lẻ synthesize và nút "Tạo giọng mới và nghe thử" vẫn dùng được cho câu vừa sửa.
- Credit không đổi: vẫn giữ tạm lúc tải lên, trừ khi ghép xong video. Người dùng bỏ dở ở bước duyệt thì khoản giữ
  tạm vẫn treo như trước.
- Thời gian tới lúc duyệt được tăng thêm thời gian khâu tts (khoảng 1,95 lần độ dài video, ADR 0999). Đổi lại,
  sau Tiếp tục chỉ còn đọc lại câu đã sửa và ghép video.
- GPU giữ job lâu hơn trước khi chuyển lượt cho job khác, nhưng tổng việc của GPU không đổi.
