# 0911. Chọn lại đoạn mẫu: chọn nhiều câu rồi bấm "Dùng làm đoạn mẫu"

- Trạng thái: chấp nhận
- Phạm vi: web/src/user/components/Speakers/SamplePicker.tsx, speakerModel.ts

## Bối cảnh

Artboard Speakers.dc.html chỉ cho chọn đúng một câu và áp ngay khi bấm "Chọn". F22 và Luồng 2 ghi chọn "các câu của
chính nhân vật đó, tổng 3 đến 15 giây (đẹp nhất 5 đến 10 giây)", và PUT ref-audio trả 422 VOICE_SAMPLE_INVALID khi
tổng dưới 3 hoặc trên 15 giây, trong khi phần lớn câu thoại ngắn hơn 3 giây. Prototype còn ghi "dài hơn 15 giây thì
hệ thống chỉ dùng 10 giây đầu", trái với mã 422 của hợp đồng.

## Quyết định

- Theo F22: danh sách câu là các nút chọn nhiều (role checkbox, "Chọn"/"Đã chọn"); dưới danh sách hiện "Đoạn mẫu
  mới: n đoạn · x giây" kèm lời nhận xét của prototype và nút "Dùng làm đoạn mẫu" gửi `{"segment_ids": [...]}`.
- Nút bị khoá khi tổng dưới 3 giây ("Đoạn mẫu cần dài ít nhất 3 giây…"), trên 15 giây ("…Bạn bỏ bớt câu nhé") hoặc
  trùng đoạn đang dùng; câu "Hai người nói cùng lúc", "Lời chưa rõ" chỉ nhắc, không chặn.
- 422 VOICE_SAMPLE_INVALID báo "Chưa tạo được đoạn mẫu mới" bằng lời, đoạn mẫu cũ giữ nguyên.
- Nghe từng câu bằng GET segments/{id}/audio?kind=vocals (đúng nguồn cắt mẫu), không có stem thì tự lùi về
  kind=source.
- Banner "Đoạn mẫu có tiếng ồn, lời chưa rõ" hiện khi một câu `low_confidence` của nhân vật nằm trong `ref.spans`;
  nút "Chọn đoạn mẫu khác" đưa focus tới phần "Chọn giọng mẫu".
