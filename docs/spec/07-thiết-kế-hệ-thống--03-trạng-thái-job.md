## Thiết kế hệ thống

### Trạng thái job

queuedrunningawaiting_speakersawaiting_reviewcompletedfailedcancelledkhâu: pendingkhâu: runningkhâu: donekhâu: failedkhâu: skippedtask: queued, running, done, failed

| Trạng thái | Ý nghĩa |
|---|---|
| queued | Job vừa tạo, vừa được approve (Tiếp tục lồng tiếng sau khi dừng chờ sửa) hoặc rerun, đang chờ tới lượt dùng pipeline. queue_position là thứ tự created_at trong các job queued và running, đánh số từ 1. Tính vào giới hạn 5 job của QUEUE_FULL. Sửa segment, speaker trả 409 JOB_NOT_REVIEWABLE; rerun, approve, DELETE trả 409 JOB_BUSY. |
| running | Job đang giữ pipeline, mỗi lúc chỉ có một job như vậy. current_stage là khâu đang chạy hoặc vừa được đẩy vào hàng đợi. progress từ 0 đến 1 theo trọng số khâu. Chặn sửa giống queued. |
| awaiting_speakers | Chỉ còn ở job cũ (trước docs/adr/1010: diarize xong thì dừng chờ Thông tin nhân vật). Job mới không vào trạng thái này. Người dùng bấm “Lồng tiếng tiếp” (rerun, from_stage tới translate), address-matrix/approve hoặc cancel. Chưa sửa được segment. |
| awaiting_review | Lồng tiếng trước, sửa sau (docs/adr/1010): job chỉ dừng ở đây khi sắp tới khâu tts mà chưa lồng tiếng được, run_params.pause_reason (API: JobDetail.pause_reason) là tts_unavailable (adapter TTS chưa sẵn sàng), segments_bad_time (câu sai thời gian) hoặc speakers_without_voice (nhân vật chưa có giọng). Không có task nào của job trong hàng đợi, không tính vào QUEUE_FULL. Người dùng sửa chỗ chặn rồi approve (“Tiếp tục lồng tiếng”), rerun hoặc cancel. |
| completed | mix xong, đã có output/r{run_no}/. Vẫn sửa được; sửa thì tts_stale và outputs_stale thành true, người dùng rerun từ tts để ra lượt mới, có thể đổi options.tts.adapter để so sánh TTS khác. |
| failed | Một khâu lỗi. jobs.error có code, message, details giống error của khâu đó (lỗi do adapter thì details.adapter_code giữ mã gốc). Khâu done được giữ; rerun với from_stage null chạy tiếp từ khâu lỗi. |
| cancelled | Người dùng đã huỷ. Khâu dở về pending, file đã tạo được giữ. Vẫn sửa và rerun được. |
| khâu: pending | Chưa chạy, bị rerun đặt lại, hoặc bị huỷ hay mất worker giữa chừng. |
| khâu: running | Tiến trình con đang chạy bằng python của venv adapter; heartbeat_at cập nhật mỗi 10 giây. |
| khâu: done | Tiến trình con thoát mã 0, job.json hợp lệ theo schema và đã nhập vào PostgreSQL; job_stages.adapter ghi adapter đã chạy. |
| khâu: failed | Khâu lỗi với một trong các mã GPU_OUT_OF_MEMORY, MODEL_LOAD_FAILED, NO_SPEECH_DETECTED, LANGUAGE_NOT_SUPPORTED, WORKER_LOST, STAGE_TIMEOUT, FFMPEG_FAILED, TTS_FAILED. Mã riêng của adapter (REF_TEXT_REQUIRED, INVALID_ADAPTER_PARAMS, ADAPTER_NOT_FOUND, EMPTY_AUDIO...) được runner ánh xạ về một trong các mã này và giữ trong error.details.adapter_code. |
| khâu: skipped | Còn trong enum của CSDL và hợp đồng nhưng không khâu nào vào trạng thái này (POST /jobs/import đã bỏ, ADR 1019). diarize luôn chạy: diarize.enabled là false thì chạy chế độ một người và kết thúc ở done. |
| task: queued, running, done, failed | Trạng thái của tác vụ lẻ trong bảng tasks (retranslate, shorten, address_suggest, synthesize, preview), báo qua sự kiện task.updated và GET /api/v1/tasks/{task_id}. |

| Từ | Sang | Khi nào |
|---|---|---|
| (chưa có) | queued | POST /api/v1/jobs hợp lệ: đã lưu file, tạo 7 khâu pending, điền adapter mặc định vào options nếu thiếu, ghi job.json, trả 201 kèm Location. |
| queued | running | advance_job thấy không có job nào running và job này có created_at nhỏ nhất trong các job queued: đẩy khâu pending đầu tiên vào hàng đợi cpu hoặc gpu, phát job.status. |
| running | (khâu kế) | Lồng tiếng trước, sửa sau (docs/adr/1010): khâu nào xong cũng đẩy khâu pending kế tiếp, không dừng chờ người dùng. diarize xong thì nhân vật chưa có giọng được gán giọng có sẵn đầu tiên (nếu thư viện có; không chọn theo giới tính). Khâu translate tự gợi ý ma trận xưng hô khi chưa có (job mới, vừa nhận lại nhân vật), hoặc tự duyệt bản hiện tại khi người dùng đã sửa, rồi dịch. |
| awaiting_speakers | queued | Job cũ: POST rerun với from_stage đứng trước hoặc bằng translate (202, “Lồng tiếng tiếp”), hoặc POST address-matrix/approve khi ma trận ở status ready. |
| running | awaiting_review | Khâu kế là tts mà chưa lồng tiếng được (pause_reason, docs/adr/1010). Không đẩy task nào, pipeline chuyển sang job queued kế tiếp. |
| awaiting_review | queued | POST approve hợp lệ (202, next_stage tts; xoá pause_reason; câu thiếu lời Việt không chặn), hoặc POST rerun với from_stage đứng trước hoặc bằng translate (202). Muốn đi tiếp tới tts từ trạng thái này thì dùng approve. Approve khi job không ở awaiting_review và không bận (completed, failed, cancelled) trả 422 INVALID_OPTIONS với details.field là status. |
| running | completed | mix done: đã có output/r{run_no}/ và dòng outputs có tts_adapter, outputs_stale đặt false. |
| running | failed | Một khâu lỗi: OOM vẫn xảy ra sau khi hạ cấu hình 1 bậc (GPU_OUT_OF_MEMORY), lỗi không thử lại được (NO_SPEECH_DETECTED, LANGUAGE_NOT_SUPPORTED, MODEL_LOAD_FAILED, FFMPEG_FAILED, STAGE_TIMEOUT, TTS_FAILED), hoặc mất heartbeat lần thứ hai (WORKER_LOST). jobs.error lấy theo lỗi của khâu. |
| failed / completed / cancelled | queued | POST rerun (202). from_stage null thì chạy từ khâu failed hoặc pending đầu tiên. Khâu from_stage và các khâu sau về pending, xoá jobs.error và error của các khâu, run_no tăng 1, options gửi kèm được gộp sâu vào options cũ (ví dụ options.tts.adapter đổi sang f5tts_vi). Job chạy một mạch tới completed (docs/adr/1010); from_stage translate thì khâu translate tự duyệt ma trận hiện tại (hoặc tự gợi ý khi chưa có). Video đã trả mà chạy lại cùng giọng thì miễn phí từ khâu nào cũng vậy (rerender). Rerun từ tts không xoá tts/*.wav, chỉ sinh lại câu tts_stale là true hoặc tts_hash khác; đổi adapter TTS làm mọi tts_hash khác nên mọi câu được sinh lại. only_stale chỉ hợp lệ khi from_stage là tts. Còn task lẻ queued hoặc running thì 409 TASK_ALREADY_PENDING. |
| queued | cancelled | POST cancel trả 200: gỡ job khỏi hàng đợi (revoke task nếu đã đẩy), các khâu giữ pending. |
| awaiting_speakers / awaiting_review | cancelled | POST cancel trả 200. |
| running | cancelled | POST cancel trả 202 cancel_requested. Runner kiểm cờ mỗi giây, gửi SIGTERM, sau 3 giây gửi SIGKILL (dừng trong tối đa 5 giây), khâu dở về pending, orchestrator đặt cancelled và phát job.status. Trong lúc chờ, rerun, approve, DELETE trả 409 JOB_BUSY. |
| khâu: pending | khâu: running | Worker nhận task, khâu còn pending, attempt trong task khớp DB và job không có cancel_requested. |
| khâu: running | khâu: done | Tiến trình con thoát mã 0, job.json hợp lệ theo job.schema.json, đã nhập vào PostgreSQL. |
| khâu: running | khâu: pending | Job bị huỷ; OOM lần đầu (chạy lại ngay với cấu hình hạ 1 bậc); hoặc reconcile khi worker khởi động thấy heartbeat cũ hơn 30 giây lần đầu (đẩy lại, attempt tăng 1). |
| khâu: running | khâu: failed | Lỗi không thử lại được (kể cả lỗi adapter đã ánh xạ về TTS_FAILED hay MODEL_LOAD_FAILED), OOM lần thứ hai, hoặc mất heartbeat lần thứ hai. |
| khâu: done / failed | khâu: pending | Rerun với from_stage đứng trước hoặc bằng khâu này. |
| task: (chưa có) | task: queued | POST retranslate, shorten, synthesize, /tts/preview hoặc speakers/confirm (tạo address_suggest) trả 202 kèm task_id và queue_position (đánh số từ 1). Worker GPU offline thì 503 GPU_UNAVAILABLE và không tạo task. |
| task: queued | task: running | Worker GPU lấy task từ gpu_interactive sau khi khâu đang chạy (nếu có) xong; phát task.updated; trang Duyệt phụ đề hiện 'Đang dịch câu này' với retranslate và shorten, còn với synthesize thì nút nghe thử quay vòng cho tới khi có giọng mới. |
| task: running | task: done / failed | Tiến trình con ghi kết quả hoặc lỗi; synthesize, retranslate và shorten cập nhật segment và phát thêm segment.updated; address_suggest ghi segments.addressee, speakers.relation, job_address_matrix (status ready) và phát address_matrix.updated. |

