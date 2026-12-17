# 0828. Nhập diarize khi câu bị tách, outputs của lượt cũ, address_suggest lỗi, job import giữ nhân vật

- Trạng thái: chấp nhận
- Phạm vi: server/app/core/jobfile_sync.py (_import_diarize, _import_mix, seed_job_from_document,
  build_job_document), server/app/core/orchestrator.py (on_task_finished, reconcile)

## Bối cảnh

- Khâu diarize của dubcore tách câu chứa lời hai người: phần đầu giữ id cũ nhưng mốc, lời gốc, words đổi và
  chỉ còn phần của asr (bản dịch, giọng cũ bị bỏ), phần sau thành câu mới id lớn nhất + 1. Bản nhập cũ chỉ đổi
  nhãn người nói của câu đã có nên câu mới bị bỏ mất và câu bị tách giữ mốc cũ trong CSDL.
- job.json giữ nguyên trường lạ giữa các lần xuất, nên khối outputs của lượt trước vẫn còn trong file khi lượt
  mới chạy mix. Khâu mix thoát mã 0 mà không ghi outputs mới thì bản nhập cũ sẽ nhận outputs cũ làm kết quả.
- address_suggest lỗi khi người dùng gọi lại speakers/confirm (ma trận đã có gợi ý, đang suggesting) làm ma
  trận kẹt ở suggesting: GET trả cells rỗng, PUT và approve trả TASK_ALREADY_PENDING.
- Hợp đồng ghi với POST /jobs/import: “diarize chỉ cắt lại refs theo speaker có sẵn trong file”, nhưng chưa có
  cách nào báo cho khâu diarize biết job đang ở trường hợp đó.

## Quyết định

- Nhập diarize dựng câu theo đúng danh sách của file: câu mới được thêm (version 1), câu có mốc hoặc lời gốc
  khác CSDL (lệch quá 1e-6 giây) lấy lại phần asr từ file và bỏ bản dịch, cờ dịch, khối tts; câu không còn trong
  file bị xoá. Mọi câu của file tăng version và có trong changed_segments.
- Nhập mix chỉ nhận outputs có run_no bằng jobs.run_no; khác thì khâu failed STAGE_FAILED với
  details.fields [{field: "outputs.run_no"}].
- address_suggest lỗi (on_task_finished ok=false, hoặc reconcile đánh WORKER_LOST) khi ma trận đang suggesting
  cho đúng task đó và đã có ô từ lần gợi ý trước: ma trận về ready với các ô cũ, phát address_matrix.updated
  (reason suggested, matrix đầy đủ) ngay sau task.updated failed, để hộp “Đang chuẩn bị ma trận xưng hô” nhận
  lỗi trước khi thấy ma trận ready. Lần gợi ý đầu tiên lỗi thì ma trận giữ suggesting; người dùng bấm Tiếp tục
  ở Thông tin nhân vật để chạy lại.
- POST /jobs/import với mọi câu đã có speaker: jobs.run_params có keep_speakers true và khối run của job.json
  (bản cho runner) có "keep_speakers": true. Khâu diarize khi thấy cờ này cần giữ khối speakers và nhãn người nói
  của từng câu, chỉ cắt lại refs (việc của dubcore, xem mục Hệ quả). Khi nhập diarize của job có cờ này mà bộ
  nhãn và người nói từng câu không đổi, ma trận xưng hô trong file được giữ; ngược lại xoá như job thường. Rerun
  thay run_params nên cờ mất: rerun từ diarize dựng lại nhân vật như Hợp đồng.
- Thư mục của job đang tạo dở (POST /jobs, POST /jobs/import) được xoá trong vùng không bị huỷ của anyio để
  request bị huỷ giữa chừng vẫn dọn hết file đã nhận.

## Hệ quả

- dubcore/audio/diarize.py hiện chưa đọc run.keep_speakers nên job import vẫn được tách người nói lại (tên nhân
  vật trong file mất, ma trận bị xoá vì nhãn lệch). Cần chủ dubcore thêm nhánh: có cờ và mọi câu có speaker thì
  bỏ qua bộ tách người nói, giữ segments[].speaker, addressee và khối speakers (name, voice_mode, voice_id,
  relation), chỉ cắt lại refs/SPK_n.wav và cập nhật ref_*, segment_count, total_speech.
