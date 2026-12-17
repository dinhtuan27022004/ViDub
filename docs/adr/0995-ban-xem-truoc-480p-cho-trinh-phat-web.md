# 0995. Bản xem trước 480p cho trình phát web

- Trạng thái: chấp nhận
- Phạm vi: dubcore/dubcore/core/preview.py, adapters/extract/ffmpeg_extract.py, adapters/mix/ffmpeg_mix.py,
  mix/render.py, mix/stage.py, audio/extract.py, schemas/job.schema.json, configs/pipeline.yaml,
  server/app/routers/outputs.py, app/core/jobfile_sync.py, app/core/previews.py, alembic 0004_preview,
  web/src/api/outputs.ts, ResultPage, EditorPage, MediaPanel

## Bối cảnh

Người dùng thường vào trang qua đường truyền chậm (khoảng 1 MB/s, ví dụ chuyển cổng của VS Code). Khâu mix copy
nguyên luồng hình gốc nên `dubbed.mp4` của một video 1080p dài 2:38 nặng 52 MB (khoảng 2,6 Mbps), trang Duyệt phụ đề
còn phát video gốc 1080p. Trình phát trên web giật và chờ lâu, trong khi file tải về cần giữ nguyên chất lượng.
Kế hoạch không có bản xem trước.

## Quyết định

- `dubcore.core.preview.render_preview`: H.264 cao 480 (giữ tỉ lệ, rộng chẵn, không phóng to video thấp hơn), CRF 28,
  trần 900 kbps (bufsize 1800k), preset veryfast, khung khoá mỗi 2 giây để tua nhanh, AAC 96 kbps stereo,
  `-movflags +faststart`; ghi `.part` rồi đổi tên.
- Khâu extract (đã đọc file tải lên, CPU) ghi `input/source_preview.mp4` (hình và tiếng gốc), job.json
  `audio.source_preview`; khâu mix ghi `output/r{n}/preview.mp4` từ hình của `dubbed.mp4` (kể cả phụ đề đã đốt) và
  `vi_audio.wav`, job.json `outputs.preview`. Bật bằng `stages.extract.params.preview` và
  `stages.mix.params.preview` (mặc định true); thông số chỉnh được bằng `preview_height`, `preview_crf`,
  `preview_maxrate`, `preview_preset`, `preview_audio_bitrate`. Bản xem trước là tiện ích: ffmpeg lỗi khi tạo thì ghi
  cảnh báo, khâu vẫn thành công.
- Server: `outputs.kind` thêm `preview` (migration 0004_preview nới CHECK), runner nhập `outputs.preview` thành dòng
  outputs của lượt; `source_preview` không có dòng outputs, đường dẫn suy từ ID như ảnh đại diện. Router outputs có
  thêm kind `preview` và `source_preview` (Range như mọi kind, `inline`, tên `<title>_vi_480p.mp4`,
  `<title>_480p.mp4`), chỉ liệt kê khi file đã có; job cũ chưa có bản xem trước thì GET trả file đầy đủ.
- Web: trình phát của trang Xem và tải về và Duyệt phụ đề dùng `preview` (cùng lượt với video mới nhất) và
  `source_preview` khi có, không thì file đầy đủ (`playbackUrl`); nút Tải video MP4 vẫn là `video`. Đổi nguồn khi bấm
  Tiếng Việt / Tiếng gốc bỏ qua sự kiện thời gian lúc video chưa nạp (readyState 0) để giữ đúng chỗ đang xem.
- Job cũ: `python -m app.core.previews --owner <email> | --job <id> | --all` tạo file còn thiếu rồi nhập vào CSDL
  bằng `jobfile_sync.sync_previews`.

## Hệ quả

Video 1080p dài 2:38 trên máy dev (Intel Core Ultra 7 265KF): mỗi bản xem trước khoảng 6 đến 8 giây CPU, 8,7 MB
(khoảng 440 kbps, 854x480) thay vì 52 MB; khâu extract và mix chậm thêm chừng đó. Đĩa mỗi job thêm khoảng 1/6 dung
lượng video cho mỗi bản. File tải về không đổi.
