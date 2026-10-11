# 0151. Thời điểm lấy ảnh đại diện (thumbnail.jpg)

- Trạng thái: chấp nhận
- Phạm vi: dubcore.adapters.extract.ffmpeg_extract

## Bối cảnh

Mục Giao diện nội bộ và Thiết kế hệ thống ghi khung hình "ở giây 5, video ngắn hơn thì giây 0". Code khung
(configs/pipeline.yaml, ưu tiên cao hơn theo conventions) cho adapter tham số `thumbnail_at: 0.1`, và thẻ adapter
ffmpeg_extract giải thích là "khung hình ở 10 % thời lượng". Một tham số 0,1 không thể mang nghĩa "giây 5".

## Quyết định

- `thumbnail_at` là tỉ lệ thời lượng (0..1): khung ở `thumbnail_at × độ dài luồng hình`, kẹp để không lấy khung
  sát cuối (chừa 0,1 s); video quá ngắn thì giây 0; khung ở thời điểm đó không giải mã được thì thử lại ở giây 0.
- Ảnh thu về rộng tối đa `thumbnail_width` (mặc định 640 px, giữ tỉ lệ), JPEG chất lượng q=3, để API trả ảnh nhỏ.
- File chỉ có tiếng (kể cả có ảnh bìa attached_pic) thì không có thumbnail: `has_video=false`,
  `audio.thumbnail=null`, file thumbnail của lần chạy trước bị xoá.

## Hệ quả

- Phim 312 giây lấy khung ở giây 31,2 thay vì giây 5. Muốn đúng "giây 5" chỉ cần đổi tham số (không đổi code)
  nếu nhóm thống nhất lại.
