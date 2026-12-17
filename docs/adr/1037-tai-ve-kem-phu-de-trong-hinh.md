# 1037. Tải về video kèm phụ đề tiếng Việt trong hình hoặc không, chọn ngay ở thẻ Tải về

- Trạng thái: chấp nhận (11/12/2026, theo yêu cầu "video tạo ra có thể ghép luôn phụ đề tiếng Việt ở dưới không?
  tạo option cho điều đó", rồi "để option khi tải là video kèm phụ đề hay không")
- Phạm vi:
  - dubcore: jobfile (`OUTPUT_VIDEO_SUBTITLED`), mix/render (`subtitled_copy`, `RenderInput.out_subtitled`,
    `subtitled_srt`, kết quả `video_subtitled`), mix/stage (`outputs.video_subtitled`), adapter ffmpeg_mix
    (bước 8, `_subtitled`);
  - configs/pipeline.yaml: `stages.mix.subtitled_copy: true`, `stages.mix.params.subtitle_style`;
  - schemas/job.schema.json: `outputs.video_subtitled`;
  - server: enums (`OutputKind.VIDEO_SUBTITLED`, `ApiOutputKind.VIDEO_SUBTITLED`), alembic 0012 (CHECK
    `ck_outputs_kind`), jobfile_sync (`_sync_optional_row`), routers/outputs (liệt kê, tải về
    `<tên>_vi_phude.mp4`);
  - web: openapi.json và schema.d.ts sinh lại, ResultParts (`DownloadCard` có lựa chọn "Không phụ đề / Kèm phụ
    đề"), ResultPage;
  - spec 06 và _full: GET outputs, GET outputs/{kind}.

## Bối cảnh

Video lồng tiếng chỉ có tiếng Việt. Phụ đề tiếng Việt chỉ hiện trên trình phát của web (lớp phủ bật/tắt được),
còn file tải về không có. Người dùng muốn video tải về có thể có phụ đề tiếng Việt ở cuối khung hình, nhưng
vẫn muốn tải được bản sạch.

Khâu mix đã có sẵn `options.mix.burn_subtitles` (đốt phụ đề vào chính dubbed.mp4) nhưng web không gửi cờ này.
Cách đầu tiên được thử là bật cờ ở trang tải lên và trong Cài đặt của trang video (chạy lại khâu mix). Người dùng
đổi ý: chọn lúc tải về, không chọn trước.

## Các cách đã cân nhắc

1. **Luôn xuất cả hai bản** (chọn). Khâu mix ghi thêm bản có phụ đề, thẻ Tải về cho chọn bản nào. Tải ngay, không
   chờ. Đổi lại, mỗi lần mix mã hoá lại hình thêm một lượt (CPU, vài phút với video 30 phút 1080p).
2. Tạo bản có phụ đề khi bấm tải. Không tốn thời gian cho ai không cần, nhưng phải thêm task, tiến độ và chỗ giữ
   file, và người dùng phải chờ ở trang video.
3. Phụ đề mềm (track mov_text trong MP4). Gần như tức thì, nhưng phụ đề không nằm cứng trong hình: nhiều trình
   phát và mạng xã hội không hiện.

Công tắc ở trang tải lên và nút trong Cài đặt bị bỏ để không có hai chỗ cùng làm một việc.

## Quyết định

1. **Khâu mix luôn ghi thêm `output/r{n}/dubbed_subtitled.mp4`** khi job có hình (`stages.mix.subtitled_copy`,
   mặc định true). Bản này lấy từ dubbed.mp4 vừa ghép: mã hoá lại hình với filter subtitles (libass, kiểu chữ
   `subtitle_style`, mặc định Noto Sans đậm, viền 1,5), copy tiếng. Phụ đề là SRT tiếng Việt dựng từ job.json
   (`render_subtitles(..., "srt", "vi")`, file `mix/subtitles.srt`), nên luôn khớp bản dịch của chính lượt đó,
   kể cả sau khi sửa phụ đề rồi tạo lại video.
2. **Bản có phụ đề chỉ là tiện ích**, như bản xem trước 480p: ffmpeg không có libass hoặc lỗi thì ghi cảnh báo
   và bỏ qua, dubbed.mp4 vẫn là kết quả. Không ghi bản này khi tắt `subtitled_copy`, khi job không có hình, hoặc
   khi `options.mix.burn_subtitles` đã đốt phụ đề vào bản chính.
3. **dubbed.mp4 và bản xem trước giữ hình sạch**, nên lớp phụ đề của trình phát web không bị hiện hai lần.
4. **CSDL và API:** `outputs.kind` thêm `video_subtitled` (alembic 0012). Runner nhập dòng này như dòng preview: có
   file thì thêm hoặc cập nhật, không có thì xoá dòng cũ của lượt. GET outputs liệt kê mục `video_subtitled` (tên
   `<tên>_vi_phude.mp4`, bản cũ có hậu tố `_r{n}`), GET outputs/video_subtitled tải về dạng attachment.
5. **Web:** thẻ Tải về có lựa chọn "Không phụ đề / Kèm phụ đề" (mặc định Không phụ đề) khi bản mới nhất có
   video_subtitled cùng lượt. Dòng file và nút "Tải video MP4" đổi theo lựa chọn. Lượt không có bản này (job cũ,
   ffmpeg lỗi) thì thẻ giữ như trước.

## Hệ quả

- Khâu mix lâu hơn khoảng một lượt mã hoá H.264 (preset veryfast, CRF 20) ở độ phân giải gốc. Ổ đĩa mỗi lượt thêm
  khoảng một video. Dọn dẹp xoá cả thư mục output/r{n} cũ nên không cần thêm gì.
- Job cũ chưa có bản kèm phụ đề cho tới lần tạo lại video tiếp theo.
- Máy dev đang chạy: cần `alembic upgrade head` (0012) trước khi khởi động lại API và worker bằng mã mới. Nếu
  chưa nâng CSDL, lần nhập kết quả mix có video_subtitled sẽ vướng CHECK `ck_outputs_kind`.
