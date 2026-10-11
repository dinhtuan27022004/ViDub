## Kiến trúc pipeline

Bảy khâu chạy nối tiếp phía backend, giao diện web gọi vào pipeline qua API. Các khâu trao đổi với nhau qua một file JSON chung, và mỗi khâu là một adapter nên đổi model chỉ cần sửa file cấu hình. Job luôn dừng hai lần chờ người dùng (ô viền đứt): sau khâu 4 và trước khâu 6.

1Tách audioffmpeg, 16 kHz mono cho ASR

2Tách giọng và nhạc nềnDemucs htdemucs

3Nhận dạng lời thoạifaster-whisper large-v3, WhisperX căn mốc theo từ

4Phân biệt người nóipyannote, cắt mẫu giọng từng nhân vật

Dừng · awaiting_speakersThông tin nhân vật + Ma trận xưng hôNgười dùng đặt tên, chọn giọng, duyệt cách xưng hô gợi ý

5Dịch sang tiếng ViệtQwen2.5 7B Instruct, theo ma trận xưng hô, giới hạn độ dài theo thời lượng

Dừng · awaiting_reviewDuyệt phụ đềNgười dùng sửa câu dịch rồi bấm Tiếp tục

6Tổng hợp giọng ViệtAdapter IndexTTS2, F5-TTS, viXTTS; sau fine-tune thêm IndexTTS 2.5 tiếng Việt

7Trộn và ghép videoffmpeg atempo, ducking nhạc nền, xuất MP4

