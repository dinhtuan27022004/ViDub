## Rủi ro và cách xử lý

IndexTTS 2.5 chưa hỗ trợ tiếng Việt và không có code huấn luyện chính thứcPort trainer cộng đồng của IndexTTS2 sang 2.5. Cổng kiểm tra sau bản fine-tune thử: WER trên khoảng 15% thì chuyển sang IndexTTS2, bản đã có người fine-tune tiếng Việt thành công. Dữ liệu, chuẩn hoá văn bản và đánh giá dùng chung nên không mất công. Riêng tokenizer khác nhau: 2.5 dùng tiktoken, IndexTTS2 dùng SentencePiece.

Thiếu GPU 24 GB cho fine-tune đầy đủColab hoặc Kaggle (T4 16 GB) chỉ đủ cho bản thử 20 đến 30 giờ bằng LoRA. Bản chính cần RTX 3090/4090 hoặc thuê A100 theo giờ, khoảng 1 đến 4 ngày cho 200 giờ dữ liệu (ước lượng).

Dữ liệu viVoice, PhoAudiobook cần đăng ký bằng email trườngĐăng ký ngay đầu giai đoạn 1. Cả hai chỉ cho phép phi thương mại, đủ cho đồ án nhưng phải ghi rõ nếu công bố trọng số.

Khớp thời lượng chính xác của IndexTTS 2.5 không có trong code công khaiTại commit d9e41aa, `model_v2.py:768` gán cứng ô thời lượng bằng 0, chỉ còn `duration_factor` 0,5 đến 2,0 (co giãn tốc độ ở S2M). Làm mức 1 ngay trong giai đoạn 1 để pipeline chạy được, rồi tự xây mức 3 trong lúc fine-tune.

Ít dữ liệu, model có thể bỏ qua embedding TTheo dõi sai lệch thời lượng trên tập valid theo từng checkpoint. Nếu mức 3 không tốt hơn mức 1 thì giữ mức 1 cho demo và báo cáo kết quả so sánh như một phát hiện.

Câu dịch tiếng Việt dài hơn câu gốcPrompt yêu cầu dịch ngắn theo số âm tiết ước tính từ thời lượng, cho phép tràn nhẹ sang khoảng lặng kế tiếp, giới hạn co giãn tốc độ trong khoảng 0,85 đến 1,25.

Dồn nhiều việc backend ở giai đoạn 1Cắm model có sẵn nguyên bản trước, tối ưu sau. Giao diện web làm trên API giả lập sinh từ OpenAPI nên không phải chờ backend; adapter TTS được cắm và kiểm thử song song.

Ma trận xưng hô chặn khâu dịchKhâu translate chỉ chạy khi ma trận đã duyệt, nên trạng thái awaiting_speakers, endpoint ma trận, address_suggest bản đơn giản và trang Ma trận xưng hô phải làm sớm trong GĐ1. API giả lập trả ma trận mẫu để giao diện web không phải chờ.

Suy luận người nghe hoặc quan hệ nhân vật saiNgười dùng sửa ô trong Ma trận xưng hô; hậu kiểm gắn "Cần kiểm tra" cho câu lệch ma trận. Đo Độ đúng người nghe trên mt_v1 để biết mức sai. Tự xưng chỉ một giá trị mỗi nhân vật, ghi rõ là hạn chế.

Phim nhiều người nói chồng lên nhauChọn bộ test chủ yếu hội thoại lần lượt, ghi rõ giới hạn trong báo cáo.