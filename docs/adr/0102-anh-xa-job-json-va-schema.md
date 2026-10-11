# 0102. job.json theo "Ánh xạ sang job.json"; schema cho phép trường lạ

- Trạng thái: chấp nhận
- Phạm vi: schemas/job.schema.json, schemas/fixtures, dubcore.core.jobfile

## Bối cảnh

Ví dụ ở mục "Định dạng dữ liệu chung (job.json)" dùng `"id": "seg_00012"`, nhân vật `spk_0`, `"video":
"phim_mau_01.mp4"`, `"background": "stems/phim_mau_01_bgm.wav"`. Code khung (`Segment.id: int`, speaker
"SPK_0") và mục "Ánh xạ sang job.json" lại ghi `seg_00012` ứng với `"id": 12`, `spk_0` ứng với `"SPK_0"`,
`"video": "input/source.mp4"`, `"background": "stems/bgm.wav"`, và nói fixture job_7k2m9qxa theo đúng ánh xạ
này. Cờ của câu cũng có hai dạng: khối `flags` (ví dụ job.json, khâu tts và translate ghi `flags.too_long`,
`flags.address_mismatch`) và trường `address_mismatch` ở cấp segment (ví dụ của GET /export).

## Quyết định

- job.json dùng id số (`"id": 12`), nhãn nhân vật `SPK_n` làm khoá `speakers`, `speaker`, `addressee`
  (hoặc "all"), `address_matrix.cells[].from/to` và `self_terms`; đường dẫn tương đối với thư mục job.
- Fixture `schemas/fixtures/job_7k2m9qxa.json` là ví dụ của kế hoạch đổi theo ánh xạ trên; thêm bốn fixture
  trạng thái: `_after_extract`, `_after_diarize`, `_after_translate`, `_completed` (dữ liệu lấy từ các ví dụ
  khác của kế hoạch: câu 12 và 13, nhân vật Lão Trương và Nhân vật 2).
- Khâu ghi cờ vào khối `flags` (`jobfile.set_flag`); schema vẫn nhận `address_mismatch` ở cấp segment, và
  `jobfile.get_flag` đọc được cả hai.
- Mọi object của schema cho phép trường lạ ("khâu đọc file phải bỏ qua trường lạ"); chỉ bắt buộc
  `video`, `segments` ở cấp gốc, `id/start/end/text` cho câu, `voice_mode` cho nhân vật, `version/self_terms/
  cells` cho ma trận, `audio` cho khối tts, `run_no/tts_adapter` cho outputs.
- Luật không viết được bằng JSON Schema nằm ở `jobfile.validation_errors(job)`: id câu trùng, start < end,
  end không vượt độ dài media (dung sai 0,05 s), từ nằm trong câu, nhân vật/người nghe/ô ma trận tham chiếu
  nhân vật có thật, khoá task_params trỏ tới câu có thật. Lỗi dạng `{"field": "segments[3].start", "issue"}`
  như `details.fields` của VALIDATION_ERROR.

## Hệ quả

- API (export/import) và runner phải đổi `seg_00012` <-> 12 và `spk_0` <-> `SPK_0` khi xuất/nhập
  (`jobfile.seg_id`, `seg_idx`, `speaker_id`, `speaker_label`).
- Các trường chỉ có ở API (version, timing_edited, tts.status) không cần có trong file nhưng có cũng không lỗi.
