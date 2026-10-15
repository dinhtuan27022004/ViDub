## Hợp đồng API

### Mã lỗi

Mọi lỗi có dạng `{"error": {"code", "message", "details"}}`. Dòng ghi "khâu" là mã lỗi của một khâu xử lý, trả trong `job.error` và sự kiện `stage.failed`. Trang người dùng không hiện mã lỗi, message hay details: web đổi mỗi mã thành một câu dễ hiểu kèm nút nên bấm. Ví dụ với video tải lên: file sai định dạng, quá 2048 MB hoặc dài quá 30 phút bị chặn ngay ở trang Tải lên và xử lý (/jobs/new) trước khi tải lên ("Chưa đọc được file này"). Cũng ở trang này, INSUFFICIENT_CREDITS hiện câu báo thiếu credit kèm nút "Nạp thêm credit", QUEUE_FULL hiện "Hệ thống đang bận, chưa nhận thêm video" kèm nút "Thử lại", MEDIA_PROBE_FAILED hiện "Hệ thống không đọc được video này" kèm nút "Về Dự án của tôi", còn mất mạng giữa chừng không có mã lỗi nào, trang hiện "Mất kết nối khi đang tải lên" kèm nút "Tải lên lại".

| Mã | HTTP | Ý nghĩa |
|---|---|---|
| VALIDATION_ERROR | 400 | Body, query hoặc form sai kiểu, thiếu trường bắt buộc, giá trị enum lạ, hoặc job_json sai job.schema.json khi import. details.fields là mảng {field, issue}. Lỗi kiểm tra của Pydantic (FastAPI mặc định 422) được đổi về mã này. |
| UNAUTHORIZED | 401 | Thiếu phiên hợp lệ (cookie session cho router người dùng, admin_session hoặc X-API-Key cho router quản trị) hoặc X-API-Key sai; cũng trả khi phiên đã bị thu hồi vì đổi mật khẩu hay khoá tài khoản (session_version lệch). Sai email hoặc mật khẩu khi đăng nhập trả INVALID_CREDENTIALS. |
| JOB_NOT_FOUND | 404 | Không có job với job_id này, hoặc job thuộc tài khoản khác (không trả 403 để không lộ sự tồn tại). |
| SEGMENT_NOT_FOUND | 404 | Không có câu với seg_id này trong job. |
| SPEAKER_NOT_FOUND | 404 | Không có nhân vật với speaker_id này trong job. |
| VOICE_NOT_FOUND | 404 | Không có giọng với voice_id này, hoặc giọng tự thêm của tài khoản khác. |
| TASK_NOT_FOUND | 404 | Không có task lẻ với task_id này, hoặc task của tài khoản khác. |
| OUTPUT_NOT_FOUND | 404 | File kết quả hoặc file trung gian chưa có: khâu tương ứng chưa xong, hoặc file đã bị dọn. |
| MOS_SESSION_NOT_FOUND | 404 | Không có phiên chấm MOS với session_id này. |
| INVALID_OUTPUT_KIND | 404 | kind không thuộc video, dubbed_audio, srt, vtt, vocals, background, source, thumbnail, job_json, bundle. Chọn 404 thay cho 422. |
| JOB_NOT_REVIEWABLE | 409 | Sửa segment hoặc speaker, retranslate, shorten, synthesize, đổi mẫu tham chiếu, gộp nhân vật, lưu một nhân vật thành giọng (save-as-voice) hoặc PUT ma trận xưng hô khi job đang queued hoặc running. |
| JOB_BUSY | 409 | DELETE, rerun, approve hoặc approve ma trận xưng hô khi job đang queued hoặc running. details.status là trạng thái hiện tại. |
| JOB_NOT_CANCELLABLE | 409 | Huỷ job đã completed, failed hoặc cancelled. |
| TASK_ALREADY_PENDING | 409 | approve, rerun hoặc DELETE khi job còn task lẻ queued hoặc running; details.task_ids liệt kê các task. Cũng trả khi gọi retranslate, shorten hoặc synthesize cho câu đang có task cùng loại chưa xong, và khi gọi speakers/confirm lúc address_suggest của job còn chạy. Câu đang có retranslate thì shorten cũng bị chặn và ngược lại. |
| VERSION_CONFLICT | 409 | version gửi lên khác bản trong CSDL. details.current là segment hiện tại. Cũng trả khi PUT /admin/billing/settings gửi version đã cũ, khi đó details.current là cài đặt giá hiện tại, và khi PUT /jobs/{job_id}/address-matrix gửi version đã cũ, khi đó details.current là ma trận hiện tại. |
| JOB_NOT_AWAITING_SPEAKERS | 409 | POST /jobs/{job_id}/speakers/confirm khi job không ở awaiting_speakers. details.status là trạng thái hiện tại. Job đã qua translate thì đổi tên, giọng bằng PATCH speaker như cũ, đổi xưng hô bằng PUT ma trận. |
| ADDRESS_MATRIX_NOT_FOUND | 404 | GET, PUT hoặc approve ma trận khi chưa gọi POST /jobs/{job_id}/speakers/confirm, nên chưa có ma trận. |
| ADDRESS_MATRIX_NOT_APPROVED | 409 | Bước được gọi cần ma trận xưng hô đã duyệt mà approved_version null hoặc khác version. Trả khi: rerun với from_stage=translate; retranslate hoặc shorten khi ma trận chưa từng được duyệt. details gồm version và approved_version. Runner cũng kiểm lại trước khâu translate: thiếu ma trận đã duyệt thì job về awaiting_speakers, không chạy dịch. PUT hoặc approve lúc address_suggest chưa xong trả 409 TASK_ALREADY_PENDING. |
| VOICE_IN_USE | 409 | Xoá giọng đang được nhân vật dùng mà không có force=true. details.speakers liệt kê {job_id, speaker_id}. |
| JOB_ARCHIVED | 409 | Job đã archived=true sau khi dọn sâu (POST /system/cleanup với archive=true xoá stems/, tts/, refs/). Mọi thao tác sửa, task lẻ và rerun bị chặn. |
| SAMPLE_JOB_PROTECTED | 409 | Xoá job mẫu (is_sample=true). |
| FILE_TOO_LARGE | 413 | File vượt giới hạn: video 2048 MB, audio mẫu giọng 10 MB, job_json 5 MB. details.max_bytes. |
| UNSUPPORTED_MEDIA_TYPE | 415 | Video ngoài mp4, mkv, mov, webm; audio mẫu ngoài wav, mp3, flac, m4a; hoặc Content-Type của request không được nhận. |
| INVALID_OPTIONS | 422 | options hoặc tham số chạy không hợp lệ: source_lang ngoài auto, en, zh; tts.adapter hoặc translation.adapter không có trong capabilities.adapters hoặc available=false; duration_mode không thuộc duration_modes của adapter TTS đã chọn; duration_factor gửi khi mức khác 1 hoặc ngoài duration_factor_range của adapter (mặc định 0.5 đến 2.0); only_stale khi from_stage khác tts; đổi adapter của khâu đứng trước from_stage; from_stage không chạy được ở trạng thái hiện tại; approve khi job không ở awaiting_review (details.field là "status"); voice_mode ngoài clone, clone_per_line, voice; clone hoặc clone_per_line với adapter TTS có clone=false. details.field chỉ trường lỗi, ví dụ "tts.adapter". |
| REVIEW_INCOMPLETE | 422 | Chưa đủ điều kiện sinh giọng (approve, synthesize). details gồm segments_missing_vi, segments_bad_time, speakers_without_voice. Nhân vật clone hoặc clone_per_line chưa có refs/SPK_n.wav (clone_per_line dùng file này làm mẫu dự phòng) hoặc nhân vật voice mà voice_id null tính là thiếu giọng. Adapter TTS không clone (clone=false) thì không kiểm tra giọng của nhân vật. |
| SPEAKER_VOICE_MISSING | 422 | POST /jobs/{job_id}/speakers/confirm khi còn nhân vật chưa có giọng: clone hoặc clone_per_line chưa có mẫu, voice mà voice_id null. details.speakers là mảng {speaker_id, name}. Web chặn "Tiếp tục" và hiện "… chưa có giọng nên chưa lưu được"; không giữ thêm credit, address_suggest chưa chạy. |
| MEDIA_TOO_LONG | 422 | Video dài hơn 600 giây. details.duration và details.max_duration. |
| MEDIA_PROBE_FAILED | 422 | ffprobe không đọc được file. details.reason là no_audio_stream (không có luồng audio) hoặc unreadable (file hỏng). |
| CONSENT_REQUIRED | 422 | POST /voices hoặc POST /jobs/{job_id}/speakers/{speaker_id}/save-as-voice thiếu consent_note. |
| MOS_SET_CLOSED | 409 | POST /eval/mos/sessions khi bộ khảo sát đã đóng. Phiên tạo trước lúc đóng vẫn gửi điểm được. |
| INVOICE_NOT_AVAILABLE | 409 | GET /billing/orders/{order_id}/invoice khi đơn chưa thành công. |
| VOICE_SAMPLE_INVALID | 422 | Mẫu giọng ngoài khoảng 3 đến 15 giây (trang Giọng đọc ghi 5–15 giây cho mẫu tải lên), im lặng, không đọc được, hoặc span nằm ngoài câu của nhân vật hay chồng lời người khác. details.reason. |
| QUEUE_FULL | 429 | Đã có 5 job queued cộng running toàn hệ thống, hoặc 2 job của cùng tài khoản (tài khoản hệ thống không giới hạn); awaiting_speakers và awaiting_review không tính. details.scope là system hoặc user, kèm details.limit. Trả cho POST /jobs, POST /jobs/import, rerun, approve và approve ma trận xưng hô (khi job đưa vào hàng để dịch), kiểm trước khi giữ credit. Với POST /jobs, mã này được kiểm trước khi nhận file nên video chưa được gửi lên. |
| GPU_UNAVAILABLE | 503 | Tạo task lẻ (retranslate, shorten, synthesize, tts/preview, address_suggest qua speakers/confirm) khi GPU worker offline, tức heartbeat quá 30 giây. Tạo job vẫn được, job nằm chờ trong hàng. |
| DISK_FULL | 507 | Ổ /data không đủ chỗ trống để nhận file hoặc tạo job. |
| FORBIDDEN | 403 | Có phiên nhưng không đủ quyền: phiên user gọi /admin, sửa giọng có sẵn, thao tác lên tài khoản admin hoặc hệ thống, admin đăng nhập nhầm trang. details.reason khi cần. |
| INVALID_CREDENTIALS | 401 | Sai email hoặc mật khẩu, cùng một câu cho cả hai trường hợp. |
| ACCOUNT_LOCKED | 403 | Tài khoản đang bị khoá; chỉ trả ở hai endpoint đăng nhập. |
| EMAIL_TAKEN | 409 | Email đã có tài khoản. |
| WEAK_PASSWORD | 422 | Mật khẩu dưới 8 hoặc trên 128 ký tự, hoặc trùng email. |
| TOKEN_INVALID | 410 | Token đặt lại mật khẩu (link dùng được 30 phút) hoặc xác minh email sai, đã dùng hoặc hết hạn. |
| TOTP_REQUIRED | 401 | Đăng nhập quản trị đúng mật khẩu nhưng chưa gửi mã 6 số. Mã bắt buộc với mọi tài khoản quản trị; mất mã thì nhờ trưởng nhóm đặt lại bằng script. |
| TOTP_INVALID | 401 | Mã 6 số sai hoặc hết hạn. |
| RATE_LIMITED | 429 | Vượt giới hạn tần suất; có header Retry-After và details.retry_after (giây). Sai mật khẩu 3 lần liên tiếp cho một email ở /login hoặc /admin/login thì tạm dừng 1 phút: 429 với retry_after 60, kể cả khi lần thứ tư đúng. Bộ đếm chạy cả với email chưa có tài khoản để không lộ email nào tồn tại. Trang báo tạm dừng đăng nhập 1 phút, nút Đăng nhập tự mở lại khi hết giờ chờ. Giới hạn theo IP vẫn áp thêm. |
| USER_NOT_FOUND | 404 | Không có tài khoản với user_id này trong khu quản trị. |
| INSUFFICIENT_CREDITS | 402 | Không đủ credit; details {required, balance, shortfall, suggested_pack_id}. |
| PRICE_CHANGED | 409 | Giá máy chủ tính cao hơn expected_credits; details {expected, actual}. |
| PACK_NOT_FOUND | 404 | Không có gói với pack_id này. |
| PACK_INACTIVE | 409 | Gói đã ngừng bán. |
| ORDER_NOT_FOUND | 404 | Không có đơn hoặc đơn của người khác. |
| ORDER_NOT_PENDING | 409 | Đơn đã có kết quả khác nên không áp kết quả mới. |
| ORDER_EXPIRED | 410 | Đơn quá hạn thanh toán, chọn gói lại. |
| ORDER_NOT_REFUNDABLE | 409 | Chỉ hoàn tiền được đơn succeeded. |
| RECEIPT_NOT_AVAILABLE | 409 | Đơn chưa thành công nên chưa có hoá đơn. |
| SIMULATION_DISABLED | 404 | Gọi confirm khi PAYMENT_PROVIDER không phải simulated. |
| WEBHOOK_SIGNATURE_INVALID | 401 | Webhook sai chữ ký, lệch thời gian hoặc chưa cấu hình secret. |
| ADJUSTMENT_EXCEEDS_BALANCE | 422 | Trừ credit hoặc thu lại credit của đơn hoàn tiền nhiều hơn số dư khả dụng. Điều chỉnh quá 500 credit một lần hoặc lý do dưới 10 ký tự trả VALIDATION_ERROR. |
| IDEMPOTENCY_KEY_MISMATCH | 422 | Cùng Idempotency-Key nhưng body khác. |
| INTERNAL_ERROR | 500 | Mã dự phòng cho lỗi không lường trước trong API, không có trong danh sách chốt. message chung, details.request_id để tra log. |
| GPU_OUT_OF_MEMORY | khâu | CUDA hết bộ nhớ, kể cả sau khi runner tự hạ cấu hình 1 bậc và chạy lại khâu một lần. details.profile, details.downgraded. |
| MODEL_LOAD_FAILED | khâu | Không nạp được model: thiếu checkpoint trong /data/models (tải trước bằng scripts/fetch_models.py), sha256 không khớp models.lock.yaml, file trọng số hỏng, hoặc adapter chưa có venv (details.adapter_code ADAPTER_NOT_FOUND). |
| NO_SPEECH_DETECTED | khâu | asr không ra câu nào vì video không có thoại hoặc chỉ có nhạc. Job failed ở khâu asr. |
| LANGUAGE_NOT_SUPPORTED | khâu | source_lang=auto và detected_lang khác en, zh. details {detected_lang, detected_lang_prob}; message gợi ý chọn ngôn ngữ thủ công rồi rerun. |
| WORKER_LOST | khâu | Khâu đang running mà GPU worker mất heartbeat quá 30 giây (heartbeat gửi mỗi 10 giây). Runner hoặc bước reconcile khi worker khởi động lại ghi mã này. |
| STAGE_TIMEOUT | khâu | Khâu hoặc task lẻ chạy quá thời gian tối đa trong config; tiến trình con bị kill. |
| FFMPEG_FAILED | khâu | ffmpeg trả mã lỗi ở extract, mix hoặc khi cắt audio trong khâu. details.stderr_tail là các dòng cuối của stderr. |
| TTS_FAILED | khâu | Khâu tts hoặc task synthesize lỗi khi sinh giọng mà không thuộc nhóm khác (không phải hết bộ nhớ, nạp model, quá thời gian hay ffmpeg). Ví dụ adapter trả audio rỗng (EMPTY_AUDIO), adapter cần văn bản của mẫu giọng mà không có (REF_TEXT_REQUIRED), hoặc tham số adapter sai (INVALID_ADAPTER_PARAMS). Mã gốc giữ trong details.adapter_code, details có thêm adapter và segment_id nếu xác định được. |

