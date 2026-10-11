## Kiến trúc adapter

Mỗi khâu của pipeline là một adapter có cùng giao diện. Đổi model chỉ cần sửa file cấu hình, không sửa code pipeline. Nhờ vậy hệ thống chạy được ngay bằng model có sẵn, rồi checkpoint fine-tune chỉ là thêm một adapter TTS nữa để so sánh trên cùng bộ metric.

