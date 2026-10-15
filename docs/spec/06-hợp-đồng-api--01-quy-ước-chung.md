## Hợp đồng API

### Quy ước chung

#### Tiền tố và OpenAPI

Mọi endpoint dưới `/api/v1`, OpenAPI là hợp đồng chung cho backend và frontend.

- OpenAPI ở `/api/v1/openapi.json`, trang thử ở `/api/v1/docs`.
- Frontend sinh kiểu TypeScript bằng openapi-typescript.
- CI chạy contract test: OpenAPI, kiểu TypeScript, `job.schema.json` phải khớp.
- Tên trường snake_case, enum viết thường, mã lỗi VIẾT_HOA nối gạch dưới.

##### ▸ Chi tiết đầy đủ

Mọi endpoint nằm dưới /api/v1. FastAPI sinh OpenAPI tại /api/v1/openapi.json và trang thử tại /api/v1/docs. Frontend sinh kiểu TypeScript từ OpenAPI bằng openapi-typescript. CI chạy contract test để OpenAPI, kiểu TypeScript và job.schema.json luôn khớp nhau. Tên trường dùng snake_case, giá trị enum viết thường, mã lỗi viết hoa nối bằng gạch dưới.

#### Xác thực

Đăng nhập email và mật khẩu, phiên lưu ở cookie ký; script dùng `X-API-Key`.

- Hai cookie: `session` (người dùng, Lax, ghi nhớ 7 ngày) và `admin_session` (8 giờ, Strict).
- Không có bảng sessions; `session_version` lệch hoặc tài khoản locked thì 401.
- Thiếu hoặc sai phiên: 401 `UNAUTHORIZED`; user vào router admin: 403 `FORBIDDEN`.
- Admin dùng `/auth/login` bị 403 (`use_admin_login`); đăng nhập quản trị luôn cần TOTP 6 số.
- Sai đăng nhập luôn trả cùng câu “Email hoặc mật khẩu chưa đúng”.
- Khoá API chỉ qua header `X-API-Key`, không nhận qua query.

##### ▸ Chi tiết đầy đủ

Tài khoản đăng nhập bằng email (TEXT chữ thường, UNIQUE) và mật khẩu argon2id 8–128 ký tự; role user hoặc admin, status active hoặc locked. Hai cookie ký bằng SECRET_KEY (itsdangerous) chứa user_id, loại phiên, session_version: session (ứng dụng người dùng, SameSite=Lax; bật remember_me “Ghi nhớ tôi trên máy này trong 7 ngày” thì Max-Age 7 ngày, tắt thì là cookie phiên, hết khi đóng trình duyệt) và admin_session (khu quản trị, 8 giờ, SameSite=Strict); HttpOnly, Secure khi chạy HTTPS. Không có bảng sessions: mỗi request đọc lại users theo khoá chính, session_version lệch hoặc status locked thì 401. Request ghi dùng cookie phải có Origin trùng host. Cột auth của endpoint nhận public (mở công khai), user hoặc admin; thiếu hoặc sai phiên thì 401 UNAUTHORIZED. Router user cần cookie session (admin_session một mình nhận 401). Router admin nhận admin_session của tài khoản admin hoặc X-API-Key; phiên user không phải admin nhận 403 FORBIDDEN, không có phiên nhận 401. X-API-Key ứng với tài khoản hệ thống usr_00000001 (service@localhost, role admin) trên cả hai router. Tài khoản admin dùng /auth/login nhận 403 FORBIDDEN (reason use_admin_login); admin chỉ tạo bằng python -m app.users.create --role admin. Đăng nhập quản trị luôn cần mã TOTP 6 số. Tài khoản user dùng /admin/auth/login nhận 403 FORBIDDEN với câu “Email này là tài khoản người dùng, chưa có quyền vào khu quản trị.”, chỉ trả sau khi mật khẩu đúng. Sai đăng nhập ở cả hai trang luôn trả cùng câu “Email hoặc mật khẩu chưa đúng”. Script gửi header X-API-Key với giá trị API_KEY; API không nhận khoá qua query, không có ?api_key. Danh sách mở công khai: /api/v1/health, /api/v1/health/live, POST /api/v1/auth/login, POST /api/v1/auth/register, POST /api/v1/admin/auth/login, GET /api/v1/billing/packs, POST /api/v1/billing/webhook (could), POST /api/v1/auth/password-reset/request và /confirm, POST /api/v1/auth/verify-email (could), POST /api/v1/eval/mos/sessions, /api/v1/eval/mos/sessions/{session_id} cùng các đường dẫn con, /api/v1/eval/mos/items/{item_id}/audio. GET /api/v1/eval/mos/sets và kết quả MOS cần vai trò admin.

#### Quyền sở hữu

Router user chỉ thấy tài nguyên của người gọi; của người khác trả 404, không trả 403.

- jobs, voices tự thêm, tasks, orders có `owner_id`.
- Không phải chủ: 404 với mã tương ứng, ví dụ `JOB_NOT_FOUND`, `VOICE_NOT_FOUND`.
- Giọng có sẵn ai cũng đọc được; ghi vào thì 403 `FORBIDDEN`.
- Endpoint con dưới `/jobs/{job_id}/` kiểm chủ job trước mọi việc khác.
- Thao tác lẻ (sửa câu, retranslate, shorten, synthesize…) không tốn credit.

##### ▸ Chi tiết đầy đủ

jobs, voices tự thêm, tasks và orders có owner_id. Router user luôn lọc theo người gọi; tài nguyên của người khác trả 404 với mã không tìm thấy tương ứng (JOB_NOT_FOUND, VOICE_NOT_FOUND, TASK_NOT_FOUND, ORDER_NOT_FOUND), không trả 403. Giọng có sẵn (owner_id NULL) đọc được bởi mọi người, ghi trả 403 FORBIDDEN. Job mẫu thuộc tài khoản demo Minh Anh như job thường. Khu quản trị đọc mọi tài nguyên qua /admin, chỉ ghi qua các endpoint quản trị đã liệt kê. Mọi endpoint con dưới /api/v1/jobs/{job_id}/ kiểm chủ job trước mọi việc khác; không phải chủ thì 404 JOB_NOT_FOUND. Thao tác lẻ (sửa câu, retranslate, shorten, synthesize, ref-audio, gộp nhân vật, xác nhận nhân vật, sửa và duyệt ma trận xưng hô, lưu mẫu thành giọng) không tốn credit.

#### Cùng origin và CORS

Nginx phục vụ React và API trên cùng origin nên backend không bật CORS.

- EventSource, thẻ audio và video tự gửi cookie phiên.
- Khi dev, Vite proxy `/api` sang `http://localhost:8000`.
- Nginx đặt `client_max_body_size 520m`, tắt proxy_buffering cho luồng events.

##### ▸ Chi tiết đầy đủ

Nginx phục vụ bản build React và chuyển /api sang FastAPI trên cùng một origin, nên backend không bật CORS. Nhờ cùng origin, EventSource và thẻ <audio>, <video> tự gửi cookie phiên mà không cần header hay query. Khi dev, Vite chuyển tiếp /api sang http://localhost:8000 bằng server.proxy để vẫn cùng origin. Nginx đặt client_max_body_size 520m và tắt proxy_buffering cho /api/v1/jobs/{job_id}/events.

#### Kiểu nội dung

Mỗi loại dữ liệu dùng đúng Content-Type; media hỗ trợ Range và ETag.

- JSON: `application/json; charset=utf-8`; upload: `multipart/form-data`; sự kiện: `text/event-stream`.
- File tải về trả đúng MIME: `video/mp4`, `audio/wav`, `application/json`.
- Tên đẹp chỉ đặt ở Content-Disposition; tên trên đĩa cố định theo `/data/jobs/{job_id}/`.
- Audio, video hỗ trợ Range (206), có ETag và `Cache-Control: no-cache`.

##### ▸ Chi tiết đầy đủ

Body JSON dùng application/json; charset=utf-8. Upload dùng multipart/form-data. Luồng sự kiện dùng text/event-stream. File tải về trả đúng MIME (video/mp4, audio/wav, application/json). Tên đẹp khi tải về, ví dụ phim_mau_01_vi.mp4, chỉ đặt ở Content-Disposition; tên file trên đĩa luôn cố định theo cấu trúc /data/jobs/{job_id}/. Endpoint audio và video hỗ trợ header Range (trả 206), có ETag và Cache-Control: no-cache để trình duyệt hỏi lại khi file đổi.

#### Định dạng lỗi

Mọi lỗi trả dạng `error: {code, message, details}`.

- `code` ổn định để frontend rẽ nhánh.
- `message` là câu tiếng Việt hiện được cho người dùng.
- `details` là object, rỗng `{}` khi không có gì thêm.
- Lỗi kiểu Pydantic (422) đổi thành 400 `VALIDATION_ERROR` kèm `details.fields`.

##### ▸ Chi tiết đầy đủ

Mọi lỗi có dạng error: {code, message, details}. code ổn định để frontend rẽ nhánh. message là câu tiếng Việt hiển thị được cho người dùng. details là object, rỗng {} khi không có gì thêm. Lỗi kiểm tra kiểu của Pydantic (FastAPI mặc định trả 422) được đổi về 400 VALIDATION_ERROR với details.fields. Ví dụ: { "error": { "code": "VALIDATION_ERROR", "message": "Dữ liệu gửi lên không hợp lệ.", "details": { "fields": [ {"field": "version", "issue": "bắt buộc phải có"} ] } } }

#### Cảnh báo

Cảnh báo không làm request thất bại, trả trong mảng `warnings` của response thành công.

- Mỗi phần tử có `code` và thông tin kèm theo.
- Hiện chỉ có `VI_TOO_LONG` (kèm `segment_id`), do approve trả về.
- Mã cảnh báo không nằm trong bảng mã lỗi.

##### ▸ Chi tiết đầy đủ

Cảnh báo không làm request thất bại. Response thành công có thể kèm mảng warnings, mỗi phần tử có code và thông tin kèm theo. Hiện có một mã cảnh báo: VI_TOO_LONG (len(vi) > vi_max_chars, kèm segment_id), do approve trả về. Mã cảnh báo không nằm trong bảng mã lỗi.

#### Phân trang

Phân trang bằng `page` (từ 1) và `page_size`; response gồm items, page, page_size, total.

- Mặc định `page_size` 20, tối đa 100; danh sách mới nhất trước.
- `GET /jobs/{job_id}/segments` mặc định và tối đa 1000, lấy hết câu một lần.
- Danh sách nhỏ như speakers không phân trang, chỉ trả items.
- Giá trị ngoài khoảng trả 400 `VALIDATION_ERROR`.
- Lọc `from`, `to` dạng 2026-10-01, trọn ngày giờ Asia/Ho_Chi_Minh.

##### ▸ Chi tiết đầy đủ

Query page bắt đầu từ 1 và page_size. GET /jobs mặc định page_size 20, tối đa 100. GET /jobs/{job_id}/segments mặc định 1000 và tối đa 1000, nên trình sửa lấy hết câu trong một lần. Response phân trang gồm items, page, page_size, total. Danh sách nhỏ (speakers) không phân trang, chỉ trả items. Giá trị ngoài khoảng trả 400 VALIDATION_ERROR. GET /credits/ledger, /admin/users, /admin/users/{user_id}/ledger, /admin/jobs, /admin/billing/transactions dùng page và page_size (mặc định 20, tối đa 100), mới nhất trước, trả items, page, page_size, total. from và to dạng 2026-10-01, trọn ngày theo giờ Asia/Ho_Chi_Minh. format=json|csv như endpoint kết quả MOS.

#### Thời gian trong media

Thời gian trong media là giây, số thực, làm tròn 2 chữ số (ví dụ 83.42).

- Câu hợp lệ khi 0 <= start < end <= độ dài video.
- Không có endpoint sửa mốc; mốc do asr ghi hoặc lấy từ job.json khi import.
- Hai câu được chồng nhau khi cùng nói; câu đó có `flags.overlap`.
- API không dùng mili giây hay dạng 00:01:23,420; dạng đó chỉ ở file VTT.

##### ▸ Chi tiết đầy đủ

start, end, duration, target_duration, total_speech, elapsed_sec và tham số at đều là giây, kiểu số thực, làm tròn 2 chữ số thập phân (10 ms), ví dụ 83.42. Một câu hợp lệ khi 0 <= start < end <= độ dài video. Không có endpoint sửa mốc: mốc do khâu asr ghi, hoặc lấy từ job.json khi import. Hai câu được phép chồng nhau khi hai người nói cùng lúc; khi đó câu có flags.overlap. API không dùng mili giây hay chuỗi 00:01:23,420; dạng đó chỉ có trong file VTT.

#### Thời điểm hệ thống

Thời điểm hệ thống dùng ISO 8601 UTC, ví dụ "2026-10-07T10:35:02Z".

- Áp cho created_at, updated_at, started_at, finished_at, computed_at, at.
- Trường chưa có giá trị trả `null`, không bỏ khỏi response.

##### ▸ Chi tiết đầy đủ

created_at, updated_at, started_at, finished_at, computed_at và at dùng ISO 8601 UTC dạng "2026-10-07T10:35:02Z". Trường chưa có giá trị trả null, không bỏ khỏi response.

#### ID

ID là tiền tố cộng 8 ký tự base32 Crockford viết thường, ví dụ `job_7k2m9qxa`.

- Tiền tố: job_, voice_, task_, set_, mi_, mos_, usr_, led_, hld_, ord_, pack_, aud_.
- Segment: `seg_` + idx đủ 5 chữ số; idx đánh từ 1, không đánh lại.
- Speaker: label `SPK_0`, id API viết thường `spk_0`; lồng dưới `/jobs/{job_id}/`.
- `response_code` MOS: 8 ký tự viết hoa tách đôi, ví dụ 5Q8W-2E3R.
- Tài khoản hệ thống cố định `usr_00000001`; không dùng ULID.
- Đơn có mã GD-10567; hoá đơn thành công cùng số, dạng HĐ-10567.

##### ▸ Chi tiết đầy đủ

job_, voice_, task_ cộng 8 ký tự base32 viết thường theo bảng chữ Crockford (chữ số 0 đến 9 và chữ a đến z bỏ i, l, o, u): job_7k2m9qxa, voice_3h8d1x7k, task_k2p9x4mz. Bộ khảo sát MOS set_ (ví dụ set_4m8q2x7c), bài nghe mi_, phiên chấm mos_ theo cùng quy tắc. Mã lượt trả lời response_code là 8 ký tự sau mos_ viết hoa, tách đôi bằng gạch nối: mos_5q8w2e3r ứng với 5Q8W-2E3R. Không dùng ULID. Segment có khoá chính (job_id, idx); id API là "seg_" + idx đủ 5 chữ số (seg_00012 ứng với idx 12 và "id": 12 trong job.json), chỉ duy nhất trong một job. idx đánh từ 1 khi asr xong và không bao giờ đánh lại. Speaker có khoá chính (job_id, label); label dạng SPK_0, id API là label viết thường (spk_0). Vì vậy mọi đường dẫn segment và speaker lồng dưới /api/v1/jobs/{job_id}/. sample_id là tên thư mục trong /data/samples/, ví dụ sample_zh_01. Thêm tiền tố usr_, led_, hld_, ord_, pack_, aud_ với 8 ký tự base32 Crockford viết thường, ví dụ usr_4k8m2q7x, led_8r2t4v6x, hld_6t2k9w4p, ord_3x7m2k9q, pack_3p5r7t9v. Tài khoản hệ thống cố định usr_00000001. Đơn có thêm code dạng GD-10567 lấy từ sequence để hiện cho người dùng; hoá đơn của đơn thành công có invoice_no cùng số, dạng HĐ-10567.

#### Mã thành công

Mã thành công theo loại thao tác: 200, 201, 202 hoặc 204.

- 200: GET, PATCH, PUT và POST xử lý xong ngay (merge, login, confirm đơn…).
- 201 kèm `Location`: tạo mới, ví dụ POST /jobs, /voices, /auth/register, /billing/orders.
- 202: việc chạy nền như rerun, approve, retranslate, shorten, synthesize.
- 204 không body: DELETE, logout, password-reset/confirm, verify-email/resend.

##### ▸ Chi tiết đầy đủ

200 cho GET, PATCH, PUT và các POST xử lý xong ngay (speakers/merge, cancel khi job queued, awaiting_speakers hoặc awaiting_review, POST /auth/login và POST /admin/auth/login kèm thông tin tài khoản, confirm đơn, khoá và mở khoá tài khoản, hoàn tiền đơn). 201 kèm header Location cho POST /jobs, POST /jobs/import, POST /voices, POST /jobs/{job_id}/speakers/{speaker_id}/save-as-voice, POST /eval/mos/sessions, POST /auth/register, POST /billing/orders, POST /admin/users/{user_id}/credits, POST /admin/billing/packs. 202 cho việc chạy nền: rerun, approve, speakers/confirm, address-matrix/approve, retranslate, shorten (một câu và theo lô), synthesize, POST /tts/preview, cancel khi job đang running, và POST /auth/password-reset/request (luôn cùng một câu). 204 không body cho DELETE (kể cả DELETE /admin/eval/mos/responses/{response_code}), POST /auth/logout, POST /admin/auth/logout, POST /auth/password-reset/confirm và POST /auth/verify-email/resend.

#### Trạng thái job và khâu

Job có 7 trạng thái, đi qua 7 khâu cố định; luôn dừng hai lần để duyệt.

- Khâu: extract, separate, asr, diarize, translate, tts, mix.
- diarize xong thì `awaiting_speakers`; `address-matrix/approve` cho chạy tiếp translate.
- translate xong thì `awaiting_review`; `approve` cho chạy tiếp tts.
- Lỗi sau khi hạ cấu hình 1 bậc thì failed; rerun đưa về queued.
- `skipped` chỉ cho asr và translate khi job tạo bằng import.
- approve sai trạng thái: 409 `JOB_BUSY` hoặc 422 `INVALID_OPTIONS`.

##### ▸ Chi tiết đầy đủ

Job có 7 trạng thái: queued, running, awaiting_speakers, awaiting_review, completed, failed, cancelled. Khâu theo thứ tự cố định: extract, separate, asr, diarize, translate, tts, mix. Khâu có 5 trạng thái: pending, running, done, failed, skipped; skipped chỉ dùng cho asr và translate khi job tạo bằng import. Duyệt luôn bật, không có tuỳ chọn bỏ qua: mọi job dừng ở Thông tin nhân vật và ở Duyệt phụ đề. Chuyển trạng thái job: tạo thì queued; orchestrator đẩy khâu đầu thì running; diarize xong thì awaiting_speakers (trang Thông tin nhân vật rồi Ma trận xưng hô); POST /jobs/{job_id}/address-matrix/approve đưa awaiting_speakers về queued, khâu kế là translate; translate xong thì luôn awaiting_review (trang Duyệt phụ đề); POST /jobs/{job_id}/approve đưa awaiting_review về queued, khâu kế là tts; mix xong thì completed; một khâu vẫn lỗi sau khi hạ cấu hình 1 bậc thì failed; rerun đưa failed, completed, cancelled, awaiting_speakers hoặc awaiting_review về queued: from_stage từ diarize trở về trước thì job chạy lại tới diarize rồi dừng ở awaiting_speakers, from_stage là translate thì cần ma trận đã duyệt; cancel đưa queued, running, awaiting_speakers, awaiting_review về cancelled. current_stage là khâu đang chạy hoặc đang chờ chạy khi job running, null ở các trạng thái khác. approve chỉ nhận job awaiting_review: job queued hoặc running trả 409 JOB_BUSY, job awaiting_speakers, completed, failed hoặc cancelled trả 422 INVALID_OPTIONS với details.field là "status". address-matrix/approve nhận job awaiting_speakers (chạy translate), awaiting_review hoặc completed (dịch lại các câu stale).

#### Tiến độ

`progress` từ 0 đến 1, là tổng có trọng số tiến độ các khâu.

- Trọng số: extract 0.03, separate 0.12, asr 0.20, diarize 0.10.
- Tiếp: translate 0.15, tts 0.30, mix 0.10.
- Khâu done hoặc skipped tính là 1.
- Dừng ở awaiting_speakers là 0.45, ở awaiting_review là 0.60.

##### ▸ Chi tiết đầy đủ

progress là số thực từ 0 đến 1. Tiến độ job = tổng (trọng số × tiến độ khâu), trọng số: extract 0.03, separate 0.12, asr 0.20, diarize 0.10, translate 0.15, tts 0.30, mix 0.10. Khâu done hoặc skipped tính 1. Ví dụ asr chạy được 0.42 thì job = 0.03 + 0.12 + 0.20 × 0.42 = 0.23; dừng ở awaiting_speakers thì job = 0.45; dừng ở awaiting_review thì job = 0.60.

#### Hàng đợi

Chỉ job active cũ nhất chạy khâu GPU; hàng đợi giới hạn theo hệ thống và tài khoản.

- `queue_position` xếp theo created_at, từ 1; trạng thái khác là null.
- Tối đa 5 job queued cộng running toàn hệ thống.
- Tối đa 2 job mỗi tài khoản; tài khoản hệ thống không giới hạn.
- Vượt thì 429 `QUEUE_FULL` với `details.scope` và `details.limit`.
- Kiểm trước khi giữ credit.

##### ▸ Chi tiết đầy đủ

Orchestrator chỉ đẩy khâu GPU của job active cũ nhất, các job khác giữ queued. queue_position là thứ tự của job trong các job queued và running, xếp theo created_at, bắt đầu từ 1; job đang chạy cũ nhất đứng thứ 1. Job ở trạng thái khác có queue_position null. Tối đa 5 job queued cộng running, awaiting_speakers và awaiting_review không tính; vượt thì POST /jobs, POST /jobs/import, rerun, address-matrix/approve (khi job còn awaiting_speakers) và approve trả 429 QUEUE_FULL. Thêm giới hạn 2 job queued cộng running mỗi tài khoản (tài khoản hệ thống không giới hạn). Vượt giới hạn nào thì 429 QUEUE_FULL với details.scope system hoặc user và details.limit; áp cho POST /jobs, import, rerun, address-matrix/approve và approve, kiểm trước khi giữ credit.

#### Giới hạn tần suất

Redis đếm cửa sổ trượt; vượt thì 429 `RATE_LIMITED` kèm `Retry-After`.

- Đăng nhập sai 3 lần liên tiếp cùng email: tạm dừng 1 phút.
- Email chưa có tài khoản vẫn bị đếm, để không lộ email.
- 20 lần sai/15 phút mỗi IP; đăng ký 5 lần/giờ mỗi IP.
- Đặt lại mật khẩu 3 lần/giờ mỗi email; tạo đơn 10 lần/giờ mỗi tài khoản.
- `POST /tts/preview` 30 lần/giờ mỗi tài khoản.

##### ▸ Chi tiết đầy đủ

Redis đếm theo cửa sổ trượt, vượt thì 429 RATE_LIMITED kèm header Retry-After và details.retry_after (giây). Đăng nhập (cả /auth/login và /admin/auth/login): sai 3 lần liên tiếp với cùng email thì tạm dừng 1 phút, kể cả khi lần sau gõ đúng; đăng nhập đúng đưa bộ đếm về 0; email chưa có tài khoản cũng bị đếm như thường để không lộ email nào tồn tại. Giữ thêm giới hạn 20 lần sai trong 15 phút theo IP; đăng ký 5 lần mỗi giờ mỗi IP; đặt lại mật khẩu 3 lần mỗi giờ mỗi email; tạo đơn 10 lần mỗi giờ mỗi tài khoản; POST /tts/preview 30 lần mỗi giờ mỗi tài khoản.

#### Giới hạn file

Video tối đa 2048 MB, 30 phút, có audio; mẫu giọng tối đa 10 MB.

- Video nhận mp4, mkv, mov, webm; API chạy ffprobe ngay khi nhận.
- Lỗi: 413 `FILE_TOO_LARGE`, 415 `UNSUPPORTED_MEDIA_TYPE`, 422 `MEDIA_TOO_LONG`.
- Thêm 422 `MEDIA_PROBE_FAILED` và 507 `DISK_FULL`.
- Mẫu thư viện 5–15 giây; mẫu thay cho nhân vật 3–15 giây; nhận wav, mp3, flac, m4a.
- `job_json` khi import tối đa 5 MB.
- Frontend đọc giới hạn từ `GET /api/v1/system/capabilities`.

##### ▸ Chi tiết đầy đủ

Video đầu vào tối đa 2048 MB và 1800 giây (30 phút, ADR 0999), chỉ nhận mp4, mkv, mov, webm và phải có luồng audio. API chạy ffprobe ngay khi nhận file. Mã lỗi: 413 FILE_TOO_LARGE, 415 UNSUPPORTED_MEDIA_TYPE, 422 MEDIA_TOO_LONG, 422 MEDIA_PROBE_FAILED (details.reason là no_audio_stream hoặc unreadable), 507 DISK_FULL. Mẫu giọng tải lên thư viện (POST /voices) dài 5 đến 15 giây; mẫu thay cho nhân vật (PUT ref-audio) dài 3 đến 15 giây; cả hai tối đa 10 MB, nhận wav, mp3, flac, m4a. Khi chuẩn hoá, mẫu được cắt về tối đa 10 giây, trừ giọng có ref_text (giữ nguyên để lời khớp audio). job_json khi import tối đa 5 MB. Nginx đặt client_max_body_size 2100m. Frontend đọc các giới hạn này từ GET /api/v1/system/capabilities.

#### Khoá lạc quan bằng version

Segment và ma trận xưng hô dùng `version` để chống ghi đè.

- `version` bắt đầu từ 1, tăng ở mọi lần ghi.
- PATCH segment bắt buộc gửi version đã đọc.
- Lệch thì 409 `VERSION_CONFLICT`, `details.current` là bản hiện tại.
- Speaker không có version: lần ghi sau thắng.

##### ▸ Chi tiết đầy đủ

Mỗi segment có version, số nguyên bắt đầu từ 1. Mọi lần ghi đều tăng version: người dùng sửa, khâu ghi lại, task lẻ ghi vi hoặc tts. PATCH segment bắt buộc gửi version đã đọc. Nếu khác bản trong CSDL thì trả 409 VERSION_CONFLICT, details.current là segment hiện tại để frontend hiện cho người dùng chọn. Speaker không có version, lần ghi sau thắng. Ma trận xưng hô có version riêng: PUT và approve gửi version đã đọc, lệch thì 409 VERSION_CONFLICT với details.current là ma trận hiện tại.

#### Idempotency-Key

Chỉ hai endpoint tiền nhận `Idempotency-Key`; endpoint khác chống bấm trùng ở frontend.

- `POST /billing/orders` (tuỳ chọn) và `POST /admin/users/{user_id}/credits` (bắt buộc).
- Khoá 8–64 ký tự; gửi lại cùng body nhận response cũ, `Idempotent-Replayed: true`.
- Cùng khoá khác body: 422 `IDEMPOTENCY_KEY_MISMATCH`.
- Gọi trùng task lẻ cho cùng câu: 409 `TASK_ALREADY_PENDING`.
- Gửi trùng `POST /jobs` tạo hai job; huỷ job thừa thì hoàn khoản giữ.

##### ▸ Chi tiết đầy đủ

Chỉ hai endpoint tiền nhận header Idempotency-Key: POST /billing/orders (tuỳ chọn, lưu ở orders.request_key) và POST /admin/users/{user_id}/credits (bắt buộc, lưu ở credit_ledger.idempotency_key dạng adjust:<key>). Khoá 8–64 ký tự; gửi lại cùng khoá cùng body nhận response cũ kèm Idempotent-Replayed: true; cùng khoá khác body trả 422 IDEMPOTENCY_KEY_MISMATCH. Các thao tác tiền khác chống lặp bằng trạng thái và khoá duy nhất trong sổ. Endpoint khác không nhận header này: frontend khoá nút ngay khi bấm cho tới khi có response. Gọi trùng retranslate, shorten hoặc synthesize cho cùng một câu, hoặc gọi speakers/confirm khi address_suggest trước chưa xong, trả 409 TASK_ALREADY_PENDING. Gửi trùng POST /jobs sẽ tạo hai job và giữ credit hai lần; người dùng huỷ job thừa thì khoản giữ được hoàn tự động.

#### Tiền và credit

Credit và tiền là số nguyên; mọi thay đổi credit đi qua CreditService.

- Tiền tính bằng đồng, trường kết thúc `_vnd`; frontend tự hiện 279.000đ.
- `users.balance` là số dư khả dụng, đã trừ phần giữ.
- Giá video = max(1, ceil(floor(duration)/60)) × credits_per_minute.

##### ▸ Chi tiết đầy đủ

Credit và tiền là số nguyên. Tiền tính bằng đồng, tên trường kết thúc _vnd, frontend tự hiển thị 279.000đ. Mọi thay đổi credit đi qua CreditService; users.balance là số dư khả dụng (đã trừ phần giữ), held tính từ credit_holds. Giá một video = max(1, ceil(floor(duration)/60)) × credits_per_minute.

#### Thanh toán

Không có tiền thật; thanh toán qua lớp PaymentProvider, mặc định simulated.

- `PAYMENT_PROVIDER`: simulated mặc định, sandbox là could.
- Với simulated, `POST /billing/orders/{order_id}/confirm` áp kết quả.
- Provider khác: endpoint confirm trả 404 `SIMULATION_DISABLED`.
- Mọi đường thành công đi qua `complete_order`; server không nhận dữ liệu thẻ.

##### ▸ Chi tiết đầy đủ

Không có tiền thật. PAYMENT_PROVIDER chọn lớp PaymentProvider (create_payment, confirm, verify_webhook): simulated là mặc định, sandbox là could. Với simulated, POST /billing/orders/{order_id}/confirm áp kết quả; với provider khác endpoint này trả 404 SIMULATION_DISABLED. Mọi đường thành công đi qua complete_order. Cách thanh toán: bank_qr, e_wallet, card. Server không nhận dữ liệu thẻ.

#### Trạng thái cho phép sửa

Chỉ sửa được khi job không chạy; sửa câu cần job đã qua translate.

- Sửa nhân vật, ref-audio, merge, ma trận: awaiting_speakers, awaiting_review, completed, failed, cancelled.
- `speakers/confirm` chỉ nhận awaiting_speakers.
- Sửa câu khi chưa dịch: 409 `JOB_NOT_REVIEWABLE` (`translate_pending`).
- Job queued hoặc running: 409 `JOB_NOT_REVIEWABLE`; job archived: 409 `JOB_ARCHIVED`.
- Sửa vi câu đã có giọng thì `tts.stale=true`; job completed thì `outputs_stale=true`.

##### ▸ Chi tiết đầy đủ

PATCH speaker, PUT ref-audio, speakers/merge và PUT address-matrix chạy khi job ở awaiting_speakers, awaiting_review, completed, failed hoặc cancelled; speakers/confirm chỉ nhận awaiting_speakers. PATCH segment, retranslate, shorten và synthesize cần câu đã dịch nên chỉ chạy khi job đã qua translate và ở awaiting_review, completed, failed hoặc cancelled; job awaiting_speakers trả 409 JOB_NOT_REVIEWABLE với details.reason translate_pending. Job queued hoặc running trả 409 JOB_NOT_REVIEWABLE, kể cả khi đã gửi cancel mà tiến trình con chưa dừng. Job archived=true trả 409 JOB_ARCHIVED. Sửa vi của câu đã có giọng thì tts.stale=true; nếu job đã completed thì jobs.outputs_stale=true và người dùng gọi rerun từ tts để ra video mới.

#### Tác vụ lẻ

Tác vụ lẻ trả 202 kèm `task_id`, chạy ở hàng Celery ưu tiên `gpu_interactive`.

- Gồm retranslate, shorten, synthesize và address_suggest.
- Vẫn chờ khâu GPU đang chạy xong; worker gom task cùng job, cùng model.
- Dùng adapter trong options của job, không nhận adapter riêng.
- Theo dõi qua sự kiện `task.updated` hoặc `GET /api/v1/tasks/{task_id}`.
- GPU worker offline quá 30 giây: 503 `GPU_UNAVAILABLE`.
- Task lỗi ghi mã vào `task.error`; trạng thái job giữ nguyên.

##### ▸ Chi tiết đầy đủ

retranslate, shorten, synthesize và address_suggest trả 202 kèm task_id (address_suggest do POST speakers/confirm tạo). Task vào hàng đợi Celery gpu_interactive, được worker ưu tiên hơn hàng gpu, nhưng vẫn chờ khâu GPU đang chạy xong. Worker gom các task đang chờ cùng job và cùng model vào một lần chạy tiến trình con. retranslate, shorten và address_suggest chạy bằng adapter trong options.translation.adapter của job (mặc định qwen25_hf, Qwen2.5-7B), synthesize chạy bằng adapter trong options.tts.adapter; task lẻ không nhận tham số adapter riêng. address_suggest đọc lời gốc có nhãn người nói, suy ra người nghe từng câu (segments[].addressee là speaker_id hoặc "all"), quan hệ (speakers[].relation {age_group, gender, role}), gợi ý từ gọi cho từng cặp và từ tự xưng, rồi ghi address_matrix. shorten (“Rút gọn giúp tôi”) viết lại lời Việt ngắn hơn cho một câu hoặc một lô, giữ xưng hô theo ma trận, miễn phí. Prompt của retranslate và shorten có người nói, người nghe, từ gọi và từ tự xưng của cặp. eta_hint mô tả việc đang chờ, ví dụ "Đang nạp model, khoảng 30 giây". Theo dõi bằng sự kiện task.updated trên luồng SSE của job, hoặc GET /api/v1/tasks/{task_id}. GPU worker offline (heartbeat quá 30 giây) thì API không tạo task và trả 503 GPU_UNAVAILABLE. Task lỗi ghi mã lỗi khâu (ví dụ STAGE_TIMEOUT, hoặc TTS_FAILED khi synthesize lỗi) vào task.error, trạng thái job giữ nguyên.

#### SSE

Sự kiện job gửi qua SSE tại `GET /api/v1/jobs/{job_id}/events`, nguồn là Redis Stream.

- Ghi bằng XADD MAXLEN ~1000; id SSE là id của stream.
- Kết nối lại gửi `Last-Event-ID`; id quá cũ thì frontend tải lại dữ liệu.
- Ping mỗi 15 giây; lỗi liên tục thì poll job mỗi 3 giây.
- Bảng `job_events` chỉ lưu vết, không dùng gửi bù.
- Có thêm `credit.updated` và `address_matrix.updated`.

##### ▸ Chi tiết đầy đủ

Luồng sự kiện ở GET /api/v1/jobs/{job_id}/events. Worker và API ghi sự kiện vào Redis Stream events:{job_id} bằng XADD MAXLEN ~1000. id sự kiện SSE chính là id của stream, ví dụ 1791369553000-0. Khi kết nối lại, trình duyệt gửi Last-Event-ID để nhận bù các sự kiện sau id đó; nếu id quá cũ đã bị cắt khỏi stream, frontend tải lại job, segments và speakers. data là JSON trên một dòng. Server gửi ping mỗi 15 giây. Bảng job_events chỉ để lưu vết, không dùng để gửi bù. Frontend dùng EventSource tự kết nối lại; nếu lỗi liên tục thì gọi GET /api/v1/jobs/{job_id} mỗi 3 giây. Luồng events:{job_id} thêm sự kiện credit.updated, phát khi khoản giữ của job đổi trạng thái: data {job_id, run_no, kind, status, credits, hold_id, balance, held, at}. Sự kiện này không lưu vào job_events. Thêm sự kiện address_matrix.updated, data {job_id, version, status, approved_version, stale_segments, at}, phát khi address_suggest xong, khi PUT và khi approve ma trận. task.updated phát cả cho address_suggest và shorten. job.status có giá trị awaiting_speakers.

#### Schema Job

Job chứa trạng thái, tiến độ, options, khâu và thông tin billing.

- options dùng một schema chung cho POST /jobs, cột jobs.options và job.json.
- Thiếu adapter thì API điền mặc định lúc tạo; job cũ không bị ảnh hưởng.
- `duration_mode` 1, 2 hoặc 3, mặc định 2; mức 3 chỉ indextts25_vi có.
- `run_no` tăng mỗi lần rerun; mix ghi vào `output/r{run_no}/`.
- `diarize.enabled=false` thì gán `SPK_0` cho mọi câu.
- billing.kind: dub, new_version, rerender, exempt.

##### ▸ Chi tiết đầy đủ

Job gồm id, title (mặc định là tên file gốc bỏ đuôi), status, current_stage, progress, queue_position, cancel_requested, detected_lang, detected_lang_prob, run_no, outputs_stale, has_video, is_sample, archived, options, input {filename, size_bytes, duration}, counts {segments, speakers}, address_matrix {status, version, approved_version} (null trước khi gọi speakers/confirm), stages, error, thumbnail_url, created_at, started_at, finished_at, updated_at. detected_lang lưu đúng mã ngôn ngữ whisper trả về, không giới hạn giá trị (ví dụ ja); runner chỉ ghi detected_lang và detected_lang_prob khi asr xong, trước đó cả hai là null. run_no bắt đầu từ 1 và tăng 1 mỗi lần rerun; mix ghi vào output/r{run_no}/. outputs_stale=true khi có chỉnh sửa sau lần mix gần nhất. Mỗi phần tử stages gồm name, status, progress, started_at, finished_at, elapsed_sec, message, error. options dùng một schema chung cho POST /jobs, cột jobs.options và job.json; giá trị mặc định: { "source_lang": "auto", "diarize": { "enabled": true, "min_speakers": null, "max_speakers": null }, "translation": { "adapter": "qwen25_hf", "max_chars_per_second": 17, "glossary": [] }, "tts": { "adapter": "indextts2_vi", "duration_mode": 2, "default_voice": "clone" }, "mix": { "ducking_db": -12, "max_atempo": 1.3, "burn_subtitles": false } } tts.adapter và translation.adapter là tên adapter trong registry (xem quy ước Adapter và so sánh TTS). Thiếu thì API điền mặc định từ configs/pipeline.yaml ngay lúc tạo job, nên options luôn lưu tên adapter cụ thể và đổi cấu hình sau này không ảnh hưởng job cũ. duration_mode nhận 1, 2 hoặc 3, mặc định 2 vì chạy được khi chưa fine-tune. Mức 1 là regenerate (sinh, đo, sinh lại với hệ số tốc độ), mức 2 là điều khiển gốc của adapter (IndexTTS ép dừng, F5-TTS đặt tổng thời lượng), mức 3 là embedding thời lượng, chỉ indextts25_vi có. Mức hợp lệ là duration_modes của adapter TTS đã chọn trong GET /api/v1/system/capabilities, nên mức 3 chỉ nhận khi danh sách đó có 3. glossary là mảng {src, vi}. default_voice là "clone" hoặc một voice_id, quyết định giọng ban đầu của nhân vật: khâu diarize ghi cho mỗi nhân vật name mặc định “Nhân vật n+1” (SPK_2 là Nhân vật 3), voice_mode clone khi default_voice là "clone", ngược lại voice_mode voice với voice_id bằng default_voice. Không có tuỳ chọn separate vì mix luôn cần stems/bgm.wav. Không có review_before_tts: job luôn dừng ở awaiting_speakers rồi awaiting_review. Trang Tải lên và xử lý chỉ gửi source_lang; tts.adapter vẫn nhận qua API nhưng web không gửi. diarize.enabled=false thì khâu diarize chạy ở chế độ một người: gán SPK_0 cho mọi câu, cắt refs/SPK_0.wav, kết thúc done. Thêm owner_id, billing {kind, status, credits, run_no, hold_id} của lượt chạy hiện tại và credits_spent (tổng các khoản charged của video). kind: dub, new_version, rerender, exempt. status: held, charged, released, free, exempt. Ví dụ Phim mẫu 01: billing {kind new_version, status charged, credits 6, run_no 2, hold_id hld_8v3n5q2s}, credits_spent 12.

#### Adapter và so sánh TTS

Mọi khâu chạy qua adapter; API chỉ cho chọn adapter TTS và dịch.

- Chọn qua `options.tts.adapter` và `options.translation.adapter`.
- Mặc định: tts `indextts2_vi`, translation `qwen25_hf`.
- Danh sách lấy từ `GET /api/v1/system/capabilities`; chưa cài thì available=false.
- Gửi adapter không dùng được: 422 `INVALID_OPTIONS`.
- Rerun từ tts với adapter khác ra `output/r{run_no}/` riêng để so sánh.
- Mã lỗi adapter ánh xạ về mã khâu, mã gốc ở `details.adapter_code`.

##### ▸ Chi tiết đầy đủ

Mọi khâu chạy qua một adapter trong registry của dubcore, chọn bằng cấu hình. API chỉ cho chọn adapter ở hai khâu: options.tts.adapter (khâu tts và synthesize) và options.translation.adapter (khâu translate và retranslate). separate, asr, diarize chọn adapter bằng cấu hình máy chủ, không lộ ra API. Mặc định lấy từ configs/pipeline.yaml: tts là indextts2_vi, translation là qwen25_hf. Web lấy danh sách từ GET /api/v1/system/capabilities, mục adapters do registry sinh; adapter chưa cài venv có available=false và không chọn được, gửi lên thì 422 INVALID_OPTIONS với details.field là "tts.adapter" hoặc "translation.adapter". duration_modes ở cấp gốc tts của capabilities là của adapter TTS mặc định. Ví dụ mục adapters: { "adapters": { "tts": [ { "name": "indextts2_vi", "clone": true, "needs_ref_text": false, "duration_modes": [1, 2], "duration_factor_range": [0.5, 2.0], "languages": ["vi"], "available": true }, { "name": "f5tts_vi", "clone": true, "needs_ref_text": true, "duration_modes": [1, 2], "duration_factor_range": [0.5, 2.0], "languages": ["vi"], "available": true } ], "translate": [ { "name": "qwen25_hf", "available": true } ] } } Adapter TTS dự kiến: indextts2_vi (baseline chính), f5tts_vi, vixtts, indextts25_base (IndexTTS 2.5 gốc, chỉ để kiểm tra API), indextts25_vi (checkpoint fine-tune), mms_tts_vie (không clone, mốc thấp, could). Chọn adapter TTS khi tạo job, hoặc khi rerun từ tts với options.tts.adapter để sinh lại cả video bằng TTS khác. Lượt mới ra output/r{run_no}/ riêng nên so sánh được các bản trên cùng video; mỗi output và mỗi dòng job_metrics ghi tts_adapter. Khoá hệ thống trong benchmark và MOS có dạng <adapter>_m<mức>, ví dụ indextts2_vi_m2. Bộ MOS chính gồm đúng 6 hệ thống: human_ref, indextts2_vi_m2, indextts25_vi_m2, indextts25_vi_m3, f5tts_vi_m2, mms_tts_vie_m1 (mốc thấp); indextts25_vi_m1 và vixtts_m1 chỉ dùng so A/B. Mã lỗi riêng của adapter (REF_TEXT_REQUIRED, INVALID_ADAPTER_PARAMS, ADAPTER_NOT_FOUND, EMPTY_AUDIO...) không dùng làm error.code: runner ánh xạ về mã lỗi khâu (ADAPTER_NOT_FOUND về MODEL_LOAD_FAILED, lỗi sinh giọng không thuộc nhóm khác về TTS_FAILED) và giữ mã gốc trong error.details.adapter_code.

#### Schema Segment

Segment chứa mốc, lời gốc, lời Việt, cờ cảnh báo, version và thông tin giọng.

- `vi_max_chars` = round(duration × max_chars_per_second), ví dụ 46.
- flags tính khi đọc: too_long, overlap, low_confidence (dưới 0.6), address_mismatch.
- `translation.stale=true` khi xưng hô đổi sau dịch; chờ approve ma trận dịch lại.
- `tts` null khi câu chưa sinh giọng; sửa vi thì `tts.stale=true`.
- speed = min(max_atempo, max(1.0, duration / target_duration)); không làm chậm.
- Tổng tăng tốc một câu không vượt `max_total_speedup = 1.3`.

##### ▸ Chi tiết đầy đủ

Segment gồm id, idx, start, end, duration (bằng end - start), speaker (id nhân vật, null trước diarize), addressee (người nghe do address_suggest suy ra: speaker_id hoặc "all", null trước speakers/confirm), text, words [{w, start, end}], vi (null trước translate), vi_max_chars, asr_confidence, flags {too_long, overlap, low_confidence, address_mismatch}, vi_edited, timing_edited, translation {stale}, version, tts. vi_max_chars = round(duration × options.translation.max_chars_per_second) do backend tính, ví dụ round(2.68 × 17) = 46; frontend báo đỏ khi len(vi) > vi_max_chars. flags không lưu thành cột mà tính khi đọc, vì overlap phụ thuộc câu kề: too_long khi len(vi) > vi_max_chars, hoặc khi giọng đã sinh vẫn dài hơn khe dù đã dùng hết ngân sách tăng tốc; overlap khi chồng thời gian với câu kề; low_confidence khi asr_confidence dưới 0.6; address_mismatch do hậu kiểm “áp xưng hô” sau dịch ghi (lưu thành cột) khi câu không dùng đúng từ gọi hoặc tự xưng của ma trận, trang Duyệt phụ đề hiện “Cần kiểm tra”. translation.stale=true khi từ gọi của cặp hoặc tự xưng của người nói đổi sau khi dịch; câu chờ address-matrix/approve dịch lại. vi_edited chỉ bật khi người dùng sửa vi, và keep_manual_edits dựa vào cờ này. timing_edited luôn là false vì không có endpoint sửa start hoặc end. tts null khi câu chưa từng sinh giọng. Nếu có, tts gồm status (pending, running, done, failed), stale, audio_url, duration (độ dài tiếng nói của file đã sinh), target_duration (thời lượng đích của lần sinh gần nhất), duration_mode, speed. Sửa vi, hoặc chuyển câu sang nhân vật khác khi gộp nhân vật, thì tts.stale=true. Mọi độ dài giọng đo bằng một hàm chung speech_span(path, top_db=40) sau khi cắt lặng đầu và cuối. speed là hệ số atempo ở mix: min(max_atempo, max(1.0, duration / target_duration)); câu ngắn hơn khe được đệm lặng, không làm chậm. Ngân sách tăng tốc chung: tích của hệ số tốc độ lúc sinh (mức 1, bằng 1 / duration_factor), hệ số post_stretch và atempo ở mix của một câu không vượt max_total_speedup = 1.3. Câu vẫn dài hơn khe thì có flags.too_long để dịch lại ngắn hơn. Hai câu nói chồng nhau được sinh giọng riêng rồi trộn chồng bằng amix.

#### Schema Speaker

Speaker có tên, quan hệ suy ra, cách chọn giọng và mẫu giọng tham chiếu.

- relation do address_suggest suy ra, chỉ đọc; null trước speakers/confirm.
- voice_mode: clone, clone_per_line hoặc voice (giọng thư viện qua voice_id).
- voice mà thiếu voice_id: confirm trả 422 `SPEAKER_VOICE_MISSING`.
- ref.source: auto, manual hoặc upload.
- Đổi giọng hoặc mẫu thì mọi câu đã có giọng bị `tts.stale=true`.
- Adapter không clone bỏ qua voice_mode và mẫu giọng.

##### ▸ Chi tiết đầy đủ

Speaker gồm id (spk_0), label (SPK_0), name (mặc định “Nhân vật n+1”, người dùng sửa ở trang Thông tin nhân vật), relation {age_group (older, younger hoặc null), gender (male, female hoặc null), role (superior, subordinate hoặc null)}, segment_count, total_speech (giây), voice_mode, voice_id, ref {audio_url, spans [{start, end}], duration, source}. Không có trường giới tính do người dùng nhập: relation do address_suggest suy ra, chỉ đọc, dùng cho dòng mô tả ở ma trận (“Nam · lớn tuổi”, “Nam · trẻ hơn”, “Chưa rõ · cấp trên”) và cho prompt dịch; null trước speakers/confirm. voice_mode là clone (“Giữ giọng gốc của nhân vật”, dùng mẫu cắt từ phim), clone_per_line (“Giọng gốc theo từng câu”: mỗi câu dùng chính đoạn gốc của câu đó làm mẫu giọng, câu quá ngắn hoặc ồn thì lùi về mẫu của nhân vật) hoặc voice (“Chọn một giọng có sẵn”, dùng giọng trong thư viện qua voice_id). voice_mode voice mà voice_id null vẫn lưu được, nghĩa là chưa chọn giọng; speakers/confirm trả 422 SPEAKER_VOICE_MISSING, approve và synthesize coi nhân vật đó là thiếu giọng (422 REVIEW_INCOMPLETE, speakers_without_voice). ref.source là auto (khâu diarize tự cắt), manual (người dùng chọn spans hoặc câu) hoặc upload (tải file lên, spans rỗng). Spans chỉ nằm trong câu của chính nhân vật đó và không chồng lời người khác. Đổi voice_mode, voice_id, hoặc đổi ref khi đang clone hay clone_per_line, thì mọi câu đã có giọng của nhân vật bị tts.stale=true. Adapter TTS không clone (clone=false trong capabilities, ví dụ mms_tts_vie) bỏ qua voice_mode và mẫu giọng.

#### Ánh xạ sang job.json

PostgreSQL là nguồn đúng; runner xuất ra job.json trước khâu và nhập lại sau khâu.

- `seg_00012` ứng với `"id": 12`; `spk_0` ứng với `"SPK_0"`.
- `tts.stale` ứng với cờ `tts_stale`; audio là `tts/12.wav`.
- File có thêm `tts.hash` để biết khi nào cần sinh lại.
- Chỉ version, timing_edited, flags, tts.status là trường riêng của API.
- Khâu đọc file phải bỏ qua trường lạ.

##### ▸ Chi tiết đầy đủ

PostgreSQL là nguồn đúng cho API. Các khâu đọc và ghi /data/jobs/{job_id}/job.json; runner xuất CSDL ra file trước khâu và nhập kết quả sau khâu. Segment: seg_00012 ứng với "id": 12; start, end, text, words, vi, vi_edited, vi_max_chars giữ nguyên tên; speaker spk_0 ứng với "SPK_0"; tts.stale ứng với cờ cấp segment tts_stale; tts.audio_url ứng với tts.audio = "tts/12.wav"; tts.duration, tts.speed, tts.target_duration, tts.duration_mode giữ tên; file có thêm tts.hash. tts.hash = hash(vi, đường dẫn và mtime của file giọng tham chiếu, target_duration, duration_mode, adapter, checkpoint, seed). Các khâu dùng những trường này như sau: translate đọc vi_edited và ghi vi_max_chars; tts đọc tts_stale, ghi tts.target_duration, tts.duration_mode và tts.hash; mix đọc tts.target_duration để tính speed; retranslate ghi tts_stale. Speaker: label là khoá trong speakers của file; ref.audio_url ứng với ref_audio = "refs/SPK_0.wav". File có "video": "input/source.mp4", "background": "stems/bgm.wav" và options (gồm tts.adapter, translation.adapter) để runner chọn adapter. Speaker có thêm relation; segment có addressee, address_mismatch và translation.stale; file có khối address_matrix {version, approved_version, self_terms, cells} theo label SPK_n để khâu translate đọc. translate đọc address_matrix và addressee, ghi address_mismatch và đặt translation.stale=false. Chỉ version, timing_edited, flags và tts.status là trường riêng của API, nằm trong CSDL (flags tính khi đọc). Khâu đọc file phải bỏ qua trường lạ. job.schema.json và fixture job_7k2m9qxa của contract test theo đúng ánh xạ này.

#### Ưu tiên và lịch làm

Priority là phạm vi, lịch giai đoạn là thứ tự làm; dựng đầu-cuối trước, fine-tune sau.

- Đầu GĐ1 chốt OpenAPI nháp, `job.schema.json`, giao diện adapter, hợp đồng auth và credit.
- Cuối GĐ1: chạy qua web, có baseline mọi adapter TTS, chưa có credit.
- GĐ2: các endpoint còn lại, sổ credit, thanh toán thử, khu quản trị, cổng fine-tune.
- Không qua cổng thì giữ `indextts2_vi`, hợp đồng API không đổi.
- GĐ3: tích hợp, đánh giá, demo; đóng băng tính năng và API cuối GĐ3.
- F41, F48, F49, F50–F54, F60–F64 không bao giờ bị cắt.

##### ▸ Chi tiết đầy đủ

priority (must, should, could) là phạm vi chức năng, lịch làm theo giai đoạn là thứ tự làm; hai thứ độc lập. Lịch theo hướng dựng hệ thống chạy đầu-cuối trước rồi mới fine-tune. Đầu GĐ1 chốt OpenAPI nháp, job.schema.json và giao diện adapter. Tiếp theo trong GĐ1, dựng khung backend (FastAPI, PostgreSQL, Celery, runner gọi dubcore.run) và các endpoint của web MVP: auth, POST /jobs, GET /jobs, GET /jobs/{job_id}, luồng SSE events, GET và PATCH speakers ở mức clone, speakers/confirm, ba endpoint ma trận xưng hô cùng tác vụ address_suggest bản đơn giản, GET segments, PATCH segment ở mức sửa vi, approve, cùng outputs, health và capabilities, vì duyệt luôn bật nên Thông tin nhân vật và Ma trận xưng hô nằm trên đường chính; web MVP dựng theo prototype trên các endpoint đó. Cuối GĐ1, hệ thống chạy qua web và có bảng baseline cho mọi adapter TTS. GĐ2 làm các endpoint còn lại: ref-audio, merge, save-as-voice, clone_per_line, voices, retranslate, shorten, synthesize, cancel, rerun kèm đổi adapter, metrics, /me/dashboard, MOS và trang hệ thống; các trang và component web tương ứng làm song song. Cổng kiểm tra sau bản fine-tune thử nằm trong GĐ2: qua cổng thì fine-tune bản chính trong phần còn lại của GĐ2, mỗi checkpoint được đăng ký thành adapter indextts25_vi và hiện trong capabilities.adapters.tts, mức 3 chỉ có khi checkpoint kèm embedding thời lượng; GĐ3 đổi cấu hình mặc định sang checkpoint fine-tune. Không qua cổng thì tts vẫn dùng indextts2_vi và hợp đồng API không đổi. GĐ3 còn gồm tích hợp, đánh giá, job mẫu và triển khai máy demo; đóng băng tính năng và hợp đồng API cuối GĐ3. Phần tài khoản và credit theo cùng hướng. Đầu GĐ1 chốt luôn hợp đồng API của auth, credits, billing, admin cùng các bảng users, credit_ledger, credit_holds, orders, admin_audit_log trong OpenAPI nháp; nếu nhóm đã qua mốc đó thì chốt ngay khi thêm phần này và báo cả nhóm. Trong GĐ1 làm tài khoản email và owner_id (F41, F49), nên web MVP cuối GĐ1 chạy với tài khoản tạo bằng script, chưa có credit. GĐ2 làm sổ credit và đăng ký (F50, F48) ngay sau Chạy lại (F32) và Tạo lại video (F13), rồi báo chi phí, báo hoàn, lịch sử, mua gói thanh toán thử, hoá đơn (F51–F55) và khu quản trị (F60–F64). Trong GĐ3, trước đóng băng, làm tổng quan quản trị, giá và gói, giao dịch (F65–F67); F58 (quên mật khẩu bằng email) và F68 (TOTP bắt buộc cho quản trị) là should, làm trong GĐ3; F57 và F59 là could, chỉ làm khi còn thời gian. F41, F48, F49, F50–F54 và F60–F64 không bao giờ bị cắt.

