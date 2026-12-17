# 0408. Media test và video mẫu dựng từ FLEURS, nhạc tổng hợp

- Trạng thái: chấp nhận
- Phạm vi: dubcore/tests/fixtures/media, $DUB_DATA_DIR/samples (data/samples trên máy dev)

## Bối cảnh

Kế hoạch cần `clip_30s_zh.mp4`, `clip_30s_en.mp4`, `clip_music_only.mp4` cho test và CI, các file ngắn
`en_5s.wav zh_5s.wav vi_ref_6s.wav music_only.wav fr_5s.wav silence_pad.wav`, và `/data/samples/sample_zh_01/`
(source.mp4 + sample.json: title, source_lang, duration, demo_job_id) cho scripts/seed_samples.py. Không được
dùng phim có bản quyền. FLEURS (CC-BY-4.0) có trong cache HF của máy nhưng không có nhãn người nói; mức to giữa
các bản ghi chênh tới 15 dB; cache không có `fr_fr`, và câu `ja_jp` ngắn nhất cũng khoảng 6 giây.
Kế hoạch ghi hai job_id cho "Phim mẫu 01": `job_7k2m9qxa` (job mẫu dùng chung của Hợp đồng API) và
`job_4n8w2c5r` (ví dụ dashboard).

## Quyết định

- `dubcore/tests/fixtures/media/build_media.py` dựng lại toàn bộ (tất định, seed 1234, FLEURS revision ghim):
  câu FLEURS của cùng một người chọn bằng cụm ECAPA (gộp cụm có tâm giống nhau >= 0,5, hai người khác nhau
  phải < 0,35); mỗi câu chuẩn hoá -23 LUFS, track lời -20 LUFS, nhạc nền tổng hợp bằng numpy (CC0) thấp hơn lời
  15 LU; hình 640x360 25 fps nền màu, chú thích "Nhân vật n (nam/nữ)" đúng lúc người đó nói; H.264 + AAC 44,1 kHz.
- Clip test 30 giây dùng phần test, một nam (spk_0) và một nữ (spk_1) xen kẽ; file `.json` cùng tên ghi mốc
  start/end (lời thật, ngưỡng 40 dB), người nói, lời FLEURS. `clip_music_only.json` ghi
  `expected_error: NO_SPEECH_DETECTED`. `manifest.json` ghi sha256 và nguồn của mọi file.
- `ja_6s.wav` thay `fr_5s.wav` (vai trò: ngôn ngữ không hỗ trợ). Các wav ngắn là 16 kHz mono PCM16.
- Video mẫu 60 giây ở `$DUB_DATA_DIR/samples/` từ phần validation + test, không lặp câu của clip test:
  `sample_zh_01` "Phim mẫu 01" (3 người nói: 2 nam, 1 nữ; demo_job_id `job_7k2m9qxa` theo Hợp đồng API),
  `sample_en_01` "Phim mẫu 02" (2 người nói; demo_job_id mới `job_2h7k4m9p`). sample.json đúng 4 trường của kế
  hoạch; thêm `ground_truth.json` (cùng định dạng file .json của clip) để chấm e2e.
- Giấy phép và ghi công ở `dubcore/tests/fixtures/media/LICENSES.md` (chép sang thư mục samples).

## Hệ quả

- Media test nặng khoảng 3 MB, commit cùng repo; video mẫu nằm trong data/ (không commit), dựng lại bằng
  `build_media.py --skip-fixtures`.
- Nhãn spk_n chỉ dùng để chấm; so với diarize phải ghép nhãn tối ưu (DER). Kiểm thử thật trên máy dev:
  pyannote community-1 ra 2 người nói trên cả hai clip.
- Người viết seed_samples.py có thể đổi `demo_job_id` của sample_zh_01 sang `job_4n8w2c5r` nếu theo dữ liệu
  dashboard; sửa sample.json và ghi ADR của phần đó.
