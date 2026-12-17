# 0159. Chi tiết render_subtitles

- Trạng thái: chấp nhận
- Phạm vi: dubcore.mix.subtitles, dubcore.mix (nạp lười)

## Bối cảnh

Mục Giao diện nội bộ cho định dạng chung (đánh số 1..N theo start, nhãn "[Tên] ", field both hai dòng, VTT có
WEBVTT và dấu chấm) nhưng không nói câu thiếu chữ, khoá của speaker_names (job.json dùng SPK_0, CSDL dùng spk_0),
ký tự đặc biệt của VTT, và đòi module thuần Python.

## Quyết định

- Câu không có chữ ở trường cần lấy thì bỏ (không có khối rỗng); cùng start thì câu kết thúc sớm trước, rồi theo
  idx. Khoảng trắng và xuống dòng trong lời gộp thành một dấu cách (dòng trống sẽ cắt khối).
- Nhãn chỉ đặt ở dòng đầu; tra tên theo khoá nguyên dạng, viết hoa, viết thường; nhân vật thiếu tên dùng tên mặc
  định của API "Nhân vật n+1".
- VTT thoát &, <, > thành thực thể HTML. Mốc làm tròn tới mili giây, end luôn sau start.
- dubcore/mix/__init__.py chỉ nạp ngay subtitles (thư viện chuẩn); run, mix_and_render và tiện ích kế hoạch nạp
  lười qua `__getattr__`, nên `from dubcore.mix import render_subtitles` không kéo numpy/soundfile.

## Hệ quả

- API dùng được cùng hàm cho GET outputs/srt, outputs/vtt với segment lấy từ CSDL.
