# 1038. Bù câu Whisper nhảy cóc, ngân sách âm tiết theo nhịp diễn viên

- Trạng thái: chấp nhận (16/12/2026, người dùng báo "câu nói bị mất từ, người nói chưa hết mà đã hết thoại")
- Phạm vi: `dubcore/audio/skips.py` (mới), `adapters/asr/faster_whisper.py`, `translate/budget.py`,
  `audio/attribution.py`, configs (`stages.asr.params.check_skips`). Sửa ADR 0998 mục 3, 4 và ADR 1008 mục 5;
  bổ sung ADR 0702, 1021.

## Bối cảnh

job_80kb0q0t (28 giây, tiếng Anh, phiên toà):

1. Whisper ở chế độ có token mốc (ADR 0702) nhảy cóc: bỏ 31 từ liền ở 8,3–16,8 s rồi chép tiếp lời phía sau, gán
   cả đoạn cho một câu 8,31–22,29 s. Mốc câu trùm cả chỗ bị bỏ nên các lượt lấp lỗ không thấy đủ, còn căn mốc CTC
   dán lời sau đè lên đoạn bị bỏ. Kết quả: mất câu, lồng sai lời, câu bị cắt vụn giữa hai người nói.
2. Ngân sách âm tiết tính theo 0,24 s/âm tiết cố định, và câu nói kín khe bị kẹp ở nhịp đó dù ADR 0998 cho phép theo
   diễn viên tới 1,3 lần. Giọng Việt lại bám cảm xúc câu gốc (ADR 1020) nên đọc nhanh theo. Đo 139 câu của 9 thư
   mục job (có bản sao eval của cùng một phim):

| Nhịp câu gốc (âm tiết/giây) | Nhịp giọng Việt (trung vị) | Âm tiết Việt / gốc | Giọng Việt / đoạn nói |
|---|---|---|---|
| 4–5 | 4,1 | 0,83 | 1,00 |
| 5–6 | 4,5 | 0,74 | 0,95 |
| 6–7 | 5,0 | 0,68 | 0,91 |
| trên 7 | 6,1 | 0,63 | 0,75 |

## Quyết định

1. **Lượt kiểm nhảy cóc** (`check_skips`, mặc định bật): chép lại cùng các cửa sổ VAD với
   `without_timestamps=True` và so từng từ. Lượt chính thiếu một chuỗi từ 4 từ (tiếng Trung 5 chữ), dài từ 1 giây,
   xác suất trung bình từ 0,5, không phải lời ảo giác, thì lấy lời lượt kiểm cho cửa sổ đó, chia theo dấu câu. Các
   cửa sổ khác giữ nguyên. Trên 12 job có sẵn chỉ job_80kb0q0t bị phát hiện.
2. **Ngân sách theo nhịp diễn viên**: tối đa = `speech / sec_per_syllable × gain` (gain tới 1,3), không kẹp ở nhịp tự
   nhiên khi câu nói kín khe. Mục tiêu và tối thiểu nhân `pace_gain = 1 + 0,1 × (nhịp gốc − 4,5)`, trong [1; 1,3].
3. **Mẩu lời dưới 0,25 giây** dính liền lời kề trong cùng mệnh đề theo người nói của lời đó ("You | coerced the
   doctor!"). Không áp cho tiếng Trung: hay thiếu dấu câu, và "是", "好" là câu đáp thật.

## Hệ quả

- Khâu asr thêm một lượt Whisper (khoảng 2 giây cho clip 28 giây trên GPU dev, gần gấp đôi phần chép lời).
- Job cũ giữ kết quả cũ tới khi chạy lại từ khâu asr.
- Preset TTS không bám cảm xúc câu gốc không tự đọc nhanh theo diễn viên; phần dư đi qua ngân sách nén 1,3.
- Chưa giải quyết: giọng Việt đọc sai một số từ khi diễn viên gắt, và tên riêng tiếng Anh.

## Đo đầu cuối

`bench sync`, job_80kb0q0t trước và sau: coverage 84% → 92%; dứt lệch trong ±0,3 s 11/16 → 16/18; dứt sớm hơn 1 s
1 → 0; giọng Việt lúc diễn viên im 4% → 7%.
