## Kiến trúc adapter

### Một khâu gọi adapter như thế nào

Ví dụ dưới đây lấy khâu tts. Các khâu khác đi đúng bốn bước này, chỉ khác tên khâu và tên hàm chung.

1 · File cấu hình

#### Chọn adapter cho từng khâu

configs/pipeline.yaml `stages: tts: adapter: **indextts2_vi**` Sửa ở đây khi đổi model

tên adapter

2 · Registry

#### Tìm adapter theo tên

dubcore/registry.py

Tra tên trong danh sách adapter đã đăng ký rồi tạo adapter đó.

Bước này chưa nạp model.

adapter đã tạo

3 · Khâu

#### Đọc, gọi, ghi

dubcore/stages/tts.py

Đọc `job.json`, gọi giao diện chung, ghi kết quả vào `job.json`.

Khâu tts chỉ gọi hàm `synthesize` và không biết tên model.

Code giữ nguyên

gọi hàm chung

4 · Adapter cụ thể

#### Bọc một model

dubcore/adapters/tts/

Mọi adapter của khâu tts có cùng hàm `synthesize`, nên thay cho nhau được.

- indextts2_vi đang chọn
- f5tts_vi
- vixtts

**Đổi model chỉ cần đổi một dòng cấu hình, code khâu giữ nguyên.** Ví dụ chọn `f5tts_vi` thay cho `indextts2_vi` thì khâu tts chạy F5-TTS tiếng Việt. Tham số riêng của F5-TTS đã khai sẵn thành một preset cùng tên trong file cấu hình, nên chỉ cần chọn tên.

