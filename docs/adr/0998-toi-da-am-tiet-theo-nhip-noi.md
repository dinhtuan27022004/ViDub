# 0998. Số âm tiết tối đa theo thời gian nói thật và nhịp nói của hai ngôn ngữ

- Trạng thái: chấp nhận (13/10/2026, theo yêu cầu "so sánh bằng số âm tiết/giây của 2 ngôn ngữ, ép LLM dịch
  đúng")
- Sửa: ADR 0993 mục 2 (`vi_max_syllables`)
- Phạm vi: `dubcore.translate.budget`, server (mô tả Segment), web (Duyệt phụ đề: dòng nhịp nói)

## Bối cảnh

ADR 0993 lấy tối đa theo cả khe: `floor(độ dài khe / sec_per_syllable)`. Khe của một câu gồm cả khoảng lặng hay
nhạc sau lời, nên tối đa phình gấp đôi, gấp ba lời gốc và nhãn "Vừa khít" không còn nghĩa là khớp khẩu hình.
Trailer job_0qqd8d05 (tiếng Anh, llm_api, indextts25_vi):

| Câu | Khe | Nói thật | Câu gốc | Tối đa cũ | Bản dịch | Giọng đọc |
|---|---|---|---|---|---|---|
| "Something we fought this day is done." | 6,24 s | 2,18 s | 9 âm tiết (4,1/s) | 26 | 13 | 3,01 s |
| "I've fought with many warriors in my time." | 9,76 s | 2,12 s | 10 (4,7/s) | 40 | 13 | 3,25 s |
| "But mark my words, we are going to need a miracle." | 10,88 s | 2,94 s | 13 (4,4/s) | 45 | 16 | 3,93 s |

9/14 câu có lời Việt dài hơn mức giọng đọc hết trong thời gian nhân vật nói, mà vẫn "Vừa khít". Nhịp nói đo
được: diễn viên 3,4–7,9 âm tiết/giây (trung vị khoảng 4,5); giọng indextts25_vi đọc thật trung vị 0,237 giây mỗi
âm tiết (4,2 âm tiết/giây), khớp `sec_per_syllable` 0,24.

## Quyết định

1. Thời gian nói `speech` là `speech_seconds` như ADR 0993 (mốc từng từ, gộp từ cách nhau dưới 1 giây, không có
   mốc từ thì là cả khe).
2. So nhịp nói của hai ngôn ngữ trên cùng thời gian đó: nhịp tự nhiên của giọng Việt `r_vi = 1 / sec_per_syllable`,
   nhịp câu gốc `r_src = số âm tiết câu gốc / speech` (cùng bộ đếm `count_syllables`: từ Latin theo cụm nguyên
   âm, chữ Hán mỗi chữ một âm tiết).
3. `vi_max_syllables = min(floor(khe / sec_per_syllable), floor(speech × r_vi × gain))`, ít nhất 1, với
   `gain = clamp(r_src / r_vi, 1, MAX_RATE_GAIN = 1,3)`: diễn viên nói chậm hơn giọng thì lời Việt vẫn được đọc ở
   nhịp tự nhiên trong thời gian nói; diễn viên nói nhanh hơn thì lời Việt được nhanh theo, tới 1,3 lần nhịp tự
   nhiên (bằng `max_total_speedup` mặc định của mix); không bao giờ vượt khe.
4. `vi_min_syllables` giữ công thức ADR 0993 (`min_fill` phần `floor(speech / sec_per_syllable)`, không quá 1,5
   lần câu gốc), và không vượt tối đa.
5. LLM bị ép theo ngân sách mới bằng prompt và hậu kiểm sẵn có (ADR 0993 mục 3, 4: "tuyệt đối không vượt tối
   đa", vượt thì rút gọn tối đa 2 lần). Chạy thật lại trailer trên với ngân sách mới
   (dungcsnd113/gemini-flash-3.8): 14/14 câu nằm trong khoảng, ví dụ "Tôi cứ ngỡ hôm nay đã xong rồi." (8),
   "Nhưng ông cứ nhớ lời tôi, ta sẽ cần phép màu." (11).
6. Web, Duyệt phụ đề: dưới ô lời Việt thêm dòng "Nhịp nói: gốc 4,1 · tiếng Việt 6,0 âm tiết/giây" (cả hai chia
   cho thời gian nhân vật nói; `speechSeconds` trong `editorModel.ts` là bản TypeScript của `speech_seconds`),
   đỏ khi câu quá dài.

## Hệ quả

- Câu có khe dài vì lặng hay nhạc có tối đa nhỏ lại; giọng Việt kết thúc gần lúc nhân vật ngừng nói, không đọc
  tràn vào khoảng lặng.
- Câu nói kín khe, hoặc không có mốc từ: tối đa như cũ.
- Ngân sách đã lưu (`segments[].vi_max_syllables` trong job.json và cột CSDL) giữ số cũ tới khi chạy lại khâu
  translate (khâu ghi lại ngân sách của mọi câu, kể cả câu không dịch lại).
- `MAX_RATE_GAIN` là hằng số; đổi `stages.mix.max_total_speedup` không tự đổi theo.
- Bộ đếm âm tiết tiếng Anh theo cụm nguyên âm có sai số nhỏ ("Something" ra 3); chỉ ảnh hưởng `gain` khi diễn
  viên nói nhanh hơn giọng.
