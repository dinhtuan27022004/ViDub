# 0194. Kiểm thử đầu-cuối profile dev: giả lập API và runner, preset TTS thứ hai chỉ trong cấu hình tạm

- Trạng thái: chấp nhận
- Phạm vi: dubcore/tests/test_e2e_dev_pipeline.py, dubcore/tests/contract/contract_support.py

## Bối cảnh

E2E cần đi đúng đường của hệ thống (07-thiết-kế-hệ-thống, "Một job đi qua hệ thống") mà không có CSDL, API hay
Celery trong dubcore. Phần runner xuất job.json từ CSDL, phần API ghi job.json ban đầu chưa có ở server lúc viết test.
Rerun "với preset TTS khác" trong profile dev chỉ có adapter mock; mọi preset của configs/pipeline.yaml trỏ adapter
thật (f5tts_vi...) cần GPU và model.

## Quyết định

- job.json ban đầu như POST /jobs: các thư mục con của job, input/source.mp4 ghi .part rồi đổi tên, status queued,
  run_no 1, options là options mặc định của configs/pipeline.yaml (tts.adapter indextts2_vi, translation.adapter
  qwen25_hf) gộp với options gửi lên, speakers {}, segments [], address_matrix null; không ghi duration và
  has_video (khâu extract ghi).
- Trước mỗi khâu runner ghi status running và khối run {run_no, from_stage, only_stale, keep_manual_edits}; lệnh
  dựng bằng registry.stage_command với options của job (như runner), tiến trình con có stdout là kênh tiến độ,
  stderr ghi vào logs/{khâu}.log; sau khâu kiểm job.json theo schema. Trạng thái awaiting_speakers,
  awaiting_review, completed do test đặt như orchestrator. speakers/confirm, PUT và approve ma trận, PATCH câu,
  approve, task_params của tác vụ lẻ và rerun được ghi thẳng vào job.json như runner xuất từ CSDL.
- Preset thứ hai `mock_alt` (adapter mock, sec_per_syllable 0,2) chỉ thêm vào bản cấu hình tạm của test, không thêm
  vào configs/pipeline.yaml (không thêm thứ ngoài kế hoạch vào cấu hình chạy thật). Rerun r2 đổi luôn Nhân vật 2
  sang giọng thư viện (voices/{voice_id}.wav, voice_ref_text) để đi qua cả ba chế độ giọng.

## Hệ quả

- Khi server có phần tạo job và xuất job.json thật, test nên được đối chiếu với định dạng server ghi (đặc biệt
  khối run, task_params và voice_ref_text).
