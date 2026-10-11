## Điều khiển thời lượng câu nói

Câu tiếng Việt phải nói vừa khung thời gian của câu gốc. Bài báo IndexTTS có cơ chế đặt trước số token cho GPT, nhưng code công khai đã tắt phần này: tại commit d9e41aa, `indextts/gpt/model_v2.py:768` gán cứng ô thời lượng bằng 0. Thứ dùng được là `duration_factor` 0,5 đến 2,0 (`infer_v2_5.py:829`), chỉ co giãn tốc độ ở khâu S2M. Nhóm làm theo 3 mức, mức 1 trước để pipeline chạy, mức 3 trong lúc fine-tune.

Mức 1 · Giai đoạn 1 · 1–2 ngày

### Sinh hai lần

Sinh một lần, đo độ dài, rồi sinh lại với factor = độ dài mục tiêu / độ dài đo được. Không cần huấn luyện.

Dùng cho bản chạy thô và làm baseline so sánh.

Mức 2 · Giai đoạn 1 · khoảng 1 ngày

### Ép độ dài khi giải mã

Chặn token dừng trước T token và ép dừng tại T, với T = số giây × 25 (codec 25 Hz). Không cần huấn luyện.

Dùng kèm mức 3 khi suy luận.

Mức 3 · Giai đoạn 2 · khoảng 1 tuần code

### Embedding thời lượng như bài báo

Thêm embedding cho số token T vào ô đang bằng 0, huấn luyện chung trong lần fine-tune tiếng Việt, bỏ embedding ở 30% mẫu để model vẫn nói tự do được.

Đóng góp riêng của đồ án. Đánh giá sai lệch thời lượng và MOS so với mức 1.

WEB-START

