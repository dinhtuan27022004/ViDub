## Hợp đồng API

### Endpoint

87 endpoint

Auth

##### ▸ POST /api/v1/auth/loginĐăng nhập ứng dụng người dùng bằng email và mật khẩu, nhận cookie session. [Must] công khai

Request

```
{
  "email": "minhanh@example.com",
  "password": "matkhau-cua-minh-anh",
  "remember_me": true
}
```

Response

```
200 OK
Set-Cookie: session=eyJ1aWQiOiJ1c3JfNGs4bTJxN3gifQ.k3Jx; Path=/; HttpOnly; SameSite=Lax; Max-Age=604800
(remember_me=false thì không có Max-Age: cookie phiên, hết khi đóng trình duyệt)
{
  "user": {
    "id": "usr_4k8m2q7x",
    "email": "minhanh@example.com",
    "display_name": "Minh Anh",
    "role": "user",
    "status": "active"
  },
  "credits": {
    "balance": 12,
    "held": 5,
    "low_balance": false
  }
}
```

Mã trả về

- 200 Đăng nhập thành công; remember_me=true thì cookie session hạn 7 ngày, false hoặc thiếu thì cookie phiên
- 400 VALIDATION_ERROR: thiếu email hoặc password
- 401 INVALID_CREDENTIALS: sai email hoặc mật khẩu, cùng một câu “Email hoặc mật khẩu chưa đúng” cho cả hai trường hợp, chậm 1 giây
- 403 ACCOUNT_LOCKED: tài khoản đang bị khoá
- 403 FORBIDDEN: tài khoản admin, details.reason use_admin_login (dùng /admin/login)
- 429 RATE_LIMITED: sai 3 lần liên tiếp với cùng email thì tạm dừng 1 phút, details {"retry_after": 60} và header Retry-After; hoặc 20 lần sai trong 15 phút theo IP

API đọc users theo email (lưu chữ thường), so mật khẩu argon2id, kiểm status và role, rồi ký cookie bằng SECRET_KEY (itsdangerous) chứa user_id, loại phiên và session_version; thêm cờ Secure khi chạy HTTPS. Sai thì API chờ 1 giây, tăng bộ đếm Redis theo email (đếm lần sai liên tiếp) và theo IP rồi trả 401 INVALID_CREDENTIALS; lần sai thứ 3 liên tiếp đặt khoá 60 giây, trong lúc khoá mọi lần thử với email đó trả 429, kể cả mật khẩu đúng. Đăng nhập đúng xoá bộ đếm của email. Trang /login hiện “Bạn đợi một chút rồi thử lại nhé” và tự mở lại nút Đăng nhập khi hết retry_after. remember_me ứng với ô “Ghi nhớ tôi trên máy này trong 7 ngày”. Endpoint này không cấp admin_session; quản trị viên dùng POST /api/v1/admin/auth/login.

##### ▸ POST /api/v1/auth/logoutĐăng xuất ứng dụng người dùng, xoá cookie session trên trình duyệt. [Must] cần đăng nhập

Request

```
Không có body.
```

Response

```
204 No Content, không có body.
Set-Cookie: session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0
```

Mã trả về

- 204 Đã xoá cookie session, kể cả khi phiên đã hết hạn

Không có bảng sessions nên đăng xuất chỉ xoá cookie. Muốn thu hồi mọi phiên thì đặt lại mật khẩu qua email (POST /api/v1/auth/password-reset/confirm tăng session_version); khoá tài khoản cũng thu hồi mọi phiên.

##### ▸ GET /api/v1/auth/meThông tin tài khoản đang đăng nhập và số dư credit. [Must] cần đăng nhập

Request

Không có body.

Response

```
{
  "id": "usr_4k8m2q7x",
  "email": "minhanh@example.com",
  "display_name": "Minh Anh",
  "role": "user",
  "status": "active",
  "email_verified": false,
  "credits": {
    "balance": 12,
    "held": 5,
    "low_balance": false
  },
  "created_at": "2026-10-01T02:14:09Z"
}
```

Mã trả về

- 200 Phiên session hợp lệ; gọi bằng X-API-Key thì trả tài khoản hệ thống usr_00000001
- 401 UNAUTHORIZED: chưa đăng nhập, cookie hết hạn, hoặc phiên đã bị thu hồi do đổi mật khẩu hay khoá tài khoản

Frontend gọi khi mở ứng dụng người dùng; nhận 401 thì chuyển sang /login. Chỉ có admin_session thì cũng nhận 401. Trang chấm MOS công khai không gọi endpoint này. Không có trang tài khoản và không có API đổi tên hay đổi mật khẩu.

##### ▸ GET /api/v1/me/dashboardSố liệu cho Trang chủ: số dư, credit đang giữ, credit đã dùng 10 ngày qua, dự án theo trạng thái và 4 dự án gần đây. [Should] cần đăng nhập

Request

```
Không có body.
```

Response

```
{
  "balance": 12,
  "held": {"credits": 5, "jobs": 2},
  "usage_by_day": [
    {"date": "2026-10-01", "credits": 0},
    {"date": "2026-10-02", "credits": 2},
    {"date": "2026-10-03", "credits": 3},
    {"date": "2026-10-04", "credits": 0},
    {"date": "2026-10-05", "credits": 6},
    {"date": "2026-10-06", "credits": 0},
    {"date": "2026-10-07", "credits": 6},
    {"date": "2026-10-08", "credits": 6},
    {"date": "2026-10-09", "credits": 0},
    {"date": "2026-10-10", "credits": 0}
  ],
  "usage_total": 23,
  "status_counts": {"queued": 0, "running": 1, "awaiting_speakers": 1, "awaiting_review": 0, "completed": 4, "failed": 1, "cancelled": 2},
  "total_jobs": 9,
  "recent_jobs": [
    {"id": "job_3t6w9y2b", "title": "Clip tiếng Anh 03", "status": "running", "duration": 95.0, "current_stage": "asr", "thumbnail_url": "/api/v1/jobs/job_3t6w9y2b/outputs/thumbnail", "created_at": "2026-10-08T07:05:00Z"},
    {"id": "job_4n8w2c5r", "title": "Phim mẫu 01", "status": "completed", "duration": 312.48, "current_stage": null, "thumbnail_url": "/api/v1/jobs/job_4n8w2c5r/outputs/thumbnail", "created_at": "2026-10-07T06:02:00Z"},
    {"id": "job_6p9r2t5v", "title": "Phỏng vấn tiếng Anh", "status": "awaiting_speakers", "duration": 146.0, "current_stage": null, "thumbnail_url": "/api/v1/jobs/job_6p9r2t5v/outputs/thumbnail", "created_at": "2026-10-06T09:20:00Z"},
    {"id": "job_5r8t2w6y", "title": "Trailer mới", "status": "failed", "duration": 270.0, "current_stage": null, "error_code": "TTS_FAILED", "thumbnail_url": "/api/v1/jobs/job_5r8t2w6y/outputs/thumbnail", "created_at": "2026-10-06T03:05:00Z"}
  ]
}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED

Một lần gọi đủ cho Trang chủ (F77). usage_by_day là 10 ngày gần nhất tính theo giờ Asia/Ho_Chi_Minh, kể cả hôm nay, mỗi ngày là tổng credit_holds charged theo settled_at; biểu đồ “Credit đã dùng 10 ngày qua” ghi “23 credit · khoảng 23 phút video”. held là khoản đang giữ tạm (5 credit cho 2 video chưa xong), không tính vào biểu đồ. status_counts đếm mọi job của người gọi như GET /jobs; ô “Dự án theo trạng thái” gộp awaiting_speakers và awaiting_review thành “Chờ bạn duyệt”, queued và running thành “Đang xử lý”. recent_jobs là 4 job mới nhất theo created_at, nút Mở dẫn theo trạng thái (Tiến độ, Thông tin nhân vật, Duyệt phụ đề hoặc Xem và tải về). Tài khoản mới chưa có job thì recent_jobs rỗng và trang hiện “Lồng tiếng video đầu tiên của bạn”. Không có trạng thái hệ thống trong response (F39).

Jobs

##### ▸ POST /api/v1/jobsTạo job lồng tiếng từ video tải lên. [Must] cần đăng nhập

Request

```
multipart/form-data
- file: phim_mau_01.mp4 (video/mp4, tối đa 500 MB và 600 giây)
- expected_credits (tuỳ chọn): 6, số credit trang đã báo cho người dùng
- options (tuỳ chọn): chuỗi JSON, trường nào thiếu thì lấy mặc định
{
  "source_lang": "auto",
  "diarize": {
    "enabled": true,
    "min_speakers": null,
    "max_speakers": 4
  },
  "translation": {
    "adapter": "qwen25_hf",
    "max_chars_per_second": 17,
    "glossary": [
      {"src": "老张", "vi": "Lão Trương"}
    ]
  },
  "tts": {
    "adapter": "indextts2_vi",
    "duration_mode": 2,
    "default_voice": "clone"
  },
  "mix": {
    "ducking_db": -12,
    "max_atempo": 1.3,
    "burn_subtitles": false
  }
}
```

Response

```
{
  "id": "job_7k2m9qxa",
  "title": "phim_mau_01",
  "owner_id": "usr_4k8m2q7x",
  "status": "queued",
  "current_stage": null,
  "progress": 0.0,
  "queue_position": 1,
  "cancel_requested": false,
  "detected_lang": null,
  "detected_lang_prob": null,
  "run_no": 1,
  "outputs_stale": false,
  "review_approved": true,
  "has_video": true,
  "is_sample": false,
  "archived": false,
  "options": {
    "source_lang": "auto",
    "diarize": {
      "enabled": true,
      "min_speakers": null,
      "max_speakers": 4
    },
    "translation": {
      "adapter": "qwen25_hf",
      "max_chars_per_second": 17,
      "glossary": [
        {"src": "老张", "vi": "Lão Trương"}
      ]
    },
    "tts": {
      "adapter": "indextts2_vi",
      "duration_mode": 2,
      "default_voice": "clone"
    },
    "mix": {
      "ducking_db": -12,
      "max_atempo": 1.3,
      "burn_subtitles": false
    }
  },
  "input": {
    "filename": "phim_mau_01.mp4",
    "size_bytes": 48211967,
    "duration": 312.48
  },
  "counts": {
    "segments": 0,
    "speakers": 0
  },
  "stages": [
    {
      "name": "extract",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "separate",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "asr",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "diarize",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "translate",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "tts",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "mix",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    }
  ],
  "billing": {"kind": "dub", "status": "held", "credits": 6, "run_no": 1, "hold_id": "hld_2m7q4w9c"},
  "credits_spent": 0,
  "error": null,
  "thumbnail_url": null,
  "created_at": "2026-10-07T10:35:02Z",
  "started_at": null,
  "finished_at": null,
  "updated_at": "2026-10-07T10:35:02Z"
}
```

Mã trả về

- 201 Đã tạo job; header Location: /api/v1/jobs/job_7k2m9qxa
- 400 VALIDATION_ERROR: thiếu file, options không phải JSON hợp lệ
- 401 UNAUTHORIZED
- 402 INSUFFICIENT_CREDITS: không đủ credit, details {required, balance, shortfall, suggested_pack_id}; không tạo job
- 409 PRICE_CHANGED: giá máy chủ tính cao hơn expected_credits, details {expected, actual}
- 413 FILE_TOO_LARGE: file trên 500 MB
- 415 UNSUPPORTED_MEDIA_TYPE: không phải mp4, mkv, mov, webm
- 422 INVALID_OPTIONS: ví dụ source_lang "ja"; tts.adapter hoặc translation.adapter không có trong capabilities.adapters hoặc available=false; duration_mode không thuộc duration_modes của adapter TTS đã chọn, ví dụ 3 khi chưa có indextts25_vi
- 422 MEDIA_TOO_LONG: video dài hơn 600 giây
- 422 MEDIA_PROBE_FAILED: details.reason là no_audio_stream hoặc unreadable
- 429 QUEUE_FULL: toàn hệ thống đã có 5 job queued hoặc running, hoặc tài khoản đã có 2 (details.scope system hoặc user); kiểm trước khi giữ credit
- 507 DISK_FULL: ổ /data không đủ chỗ trống

Trước khi đọc body, API kiểm hàng đợi (429 QUEUE_FULL) và chỗ trống của ổ /data (507 DISK_FULL), nên hai lỗi này trả về ngay khi file chưa được nhận. API lưu file vào /data/jobs/{job_id}/input/source.mp4, chạy ffprobe, tạo dòng jobs cùng 7 khâu pending, ghi job.json ban đầu rồi báo orchestrator. Thiếu tts.adapter hoặc translation.adapter thì API điền mặc định từ configs/pipeline.yaml (indextts2_vi, qwen25_hf) trước khi lưu vào jobs.options và job.json. Job thuộc tài khoản đang đăng nhập (owner_id). Sau ffprobe, trong một transaction: kiểm lại hàng đợi (429 QUEUE_FULL, phòng khi hàng đầy trong lúc đang tải), tính giá bằng quote, giá lớn hơn expected_credits thì 409 PRICE_CHANGED, khoá dòng users FOR UPDATE và giữ tạm credit (thiếu thì 402 INSUFFICIENT_CREDITS), rồi tạo job queued; response có billing. Lỗi file và options không giữ credit. Không có tuỳ chọn duyệt: mọi job dừng ở awaiting_speakers sau diarize, rồi ở awaiting_review sau translate. Trang Tải lên và xử lý (/jobs/new) chỉ gửi file, options.source_lang (auto, en hoặc zh theo ô “Ngôn ngữ trong video”; “Ngôn ngữ lồng tiếng” chỉ có Tiếng Việt) và expected_credits tính từ độ dài video; trang không hiện dòng chi phí và không gửi tts.adapter. Request gửi bằng XHR để mục “Tải video lên” của tracker có thanh phần trăm. Nhận 201 thì cùng trang đổi URL sang /jobs/{job_id} (Tiến độ). Nút “Huỷ tải lên” chỉ có khi request chưa xong: trình duyệt gọi abort(), API bỏ phần file đã nhận, không tạo job và không giữ credit; job đã tạo được huỷ bằng POST /api/v1/jobs/{job_id}/cancel (“Huỷ lồng tiếng”). Trang báo bằng lời, không hiện mã lỗi: 402 là thiếu credit kèm nút “Nạp thêm credit”; request đứt giữa chừng thì nút “Tải lên lại” gửi lại từ đầu; 429 QUEUE_FULL là “Hệ thống đang bận, chưa nhận thêm video” với nút “Thử lại”; 422 MEDIA_PROBE_FAILED hoặc MEDIA_TOO_LONG thì trang báo video chưa dùng được, có nút “Về Dự án của tôi”. 413 và 415 hiếm khi tới đây vì form đã kiểm đuôi (MP4, MKV, MOV, WEBM) và dung lượng trước khi gửi.

##### ▸ GET /api/v1/jobsLiệt kê lịch sử job có phân trang, lọc theo trạng thái, tìm theo tên và sắp xếp. [Must] cần đăng nhập

Request

```
Query: ?status=awaiting_speakers,completed&q=phim_mau&sort=newest&page=1&page_size=20
```

Response

```
{
  "items": [
    {
      "id": "job_7k2m9qxa",
      "title": "phim_mau_01",
      "status": "awaiting_speakers",
      "current_stage": null,
      "progress": 0.45,
      "queue_position": null,
      "source_lang": "auto",
      "detected_lang": "zh",
      "duration": 312.48,
      "has_video": true,
      "is_sample": false,
      "archived": false,
      "outputs_stale": false,
      "error_code": null,
      "billing": {"kind": "dub", "status": "held", "credits": 6, "run_no": 1, "hold_id": "hld_2m7q4w9c"},
      "credits_spent": 0,
      "thumbnail_url": "/api/v1/jobs/job_7k2m9qxa/outputs/thumbnail",
      "created_at": "2026-10-07T10:35:02Z",
      "updated_at": "2026-10-07T10:49:40Z"
    },
    {
      "id": "job_4n8w2c5r",
      "title": "Phim mẫu 01",
      "status": "completed",
      "current_stage": null,
      "progress": 1.0,
      "queue_position": null,
      "source_lang": "zh",
      "detected_lang": "zh",
      "duration": 312.48,
      "has_video": true,
      "is_sample": true,
      "archived": false,
      "outputs_stale": false,
      "error_code": null,
      "billing": {"kind": "new_version", "status": "charged", "credits": 6, "run_no": 3, "hold_id": "hld_8v3n5q2s"},
      "credits_spent": 18,
      "thumbnail_url": "/api/v1/jobs/job_4n8w2c5r/outputs/thumbnail",
      "created_at": "2026-10-07T08:12:40Z",
      "updated_at": "2026-10-07T08:41:05Z"
    }
  ],
  "page": 1,
  "page_size": 20,
  "total": 2,
  "status_counts": {"queued": 0, "running": 1, "awaiting_speakers": 1, "awaiting_review": 0, "completed": 4, "failed": 1, "cancelled": 2}
}
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR: status không thuộc 7 trạng thái (queued, running, awaiting_speakers, awaiting_review, completed, failed, cancelled), sort sai giá trị, page nhỏ hơn 1, page_size lớn hơn 100
- 401 UNAUTHORIZED

sort nhận newest (mặc định, created_at giảm dần), oldest (created_at tăng dần), title (tên từ A đến Z, không phân biệt hoa thường) hoặc longest (video dài nhất trước), ứng với ô Sắp xếp của trang Dự án của tôi; sắp ở server nên đúng trên mọi trang kết quả. status_counts đếm mọi job của người gọi theo từng trạng thái, không phụ thuộc status, q và page, để hiện số video trong ô Lọc của Dự án của tôi (Tất cả là tổng; Đang xử lý là queued cộng running, mục đó gửi status=queued,running; Chờ bạn duyệt là awaiting_speakers cộng awaiting_review). Trang chủ dùng GET /api/v1/me/dashboard. status nhận nhiều giá trị ngăn bằng dấu phẩy, q tìm không phân biệt hoa thường trong title và tên file gốc. Mục danh sách là bản rút gọn không có stages và options, error_code là jobs.error.code khi job failed. Nút trên thẻ theo trạng thái: awaiting_speakers mở Thông tin nhân vật, awaiting_review mở Duyệt phụ đề. Chỉ trả job của người gọi, kể cả job mẫu khi người gọi là chủ (tài khoản demo Minh Anh). Mỗi mục có thêm billing của lượt hiện tại và credits_spent (tổng các khoản đã trừ của video).

##### ▸ GET /api/v1/jobs/{job_id}Xem chi tiết job: trạng thái, tiến độ tổng, tuỳ chọn và 7 khâu. [Must] cần đăng nhập

Request

Không có body.

Response

```
{
  "id": "job_7k2m9qxa",
  "title": "phim_mau_01",
  "owner_id": "usr_4k8m2q7x",
  "status": "running",
  "current_stage": "asr",
  "progress": 0.23,
  "queue_position": 1,
  "cancel_requested": false,
  "detected_lang": null,
  "detected_lang_prob": null,
  "run_no": 1,
  "outputs_stale": false,
  "has_video": true,
  "is_sample": false,
  "archived": false,
  "options": {
    "source_lang": "auto",
    "diarize": {
      "enabled": true,
      "min_speakers": null,
      "max_speakers": 4
    },
    "translation": {
      "adapter": "qwen25_hf",
      "max_chars_per_second": 17,
      "glossary": [
        {"src": "老张", "vi": "Lão Trương"}
      ]
    },
    "tts": {
      "adapter": "indextts2_vi",
      "duration_mode": 2,
      "default_voice": "clone"
    },
    "mix": {
      "ducking_db": -12,
      "max_atempo": 1.3,
      "burn_subtitles": false
    }
  },
  "input": {
    "filename": "phim_mau_01.mp4",
    "size_bytes": 48211967,
    "duration": 312.48
  },
  "counts": {
    "segments": 0,
    "speakers": 0
  },
  "address_matrix": null,
  "stages": [
    {
      "name": "extract",
      "status": "done",
      "progress": 1.0,
      "started_at": "2026-10-07T10:35:04Z",
      "finished_at": "2026-10-07T10:35:10Z",
      "elapsed_sec": 6.0,
      "message": null,
      "error": null
    },
    {
      "name": "separate",
      "status": "done",
      "progress": 1.0,
      "started_at": "2026-10-07T10:35:10Z",
      "finished_at": "2026-10-07T10:37:39Z",
      "elapsed_sec": 149.0,
      "message": null,
      "error": null
    },
    {
      "name": "asr",
      "status": "running",
      "progress": 0.42,
      "started_at": "2026-10-07T10:37:40Z",
      "finished_at": null,
      "elapsed_sec": 92.0,
      "message": "Đã nhận dạng 131/312 giây âm thanh",
      "error": null
    },
    {
      "name": "diarize",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "translate",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "tts",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "mix",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    }
  ],
  "billing": {"kind": "dub", "status": "held", "credits": 6, "run_no": 1, "hold_id": "hld_2m7q4w9c"},
  "credits_spent": 0,
  "error": null,
  "thumbnail_url": "/api/v1/jobs/job_7k2m9qxa/outputs/thumbnail",
  "created_at": "2026-10-07T10:35:02Z",
  "started_at": "2026-10-07T10:35:04Z",
  "finished_at": null,
  "updated_at": "2026-10-07T10:39:12Z"
}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác, kể cả job mẫu

stages luôn đủ 7 phần tử theo thứ tự khâu, elapsed_sec của khâu đang chạy là thời gian đã chạy tới lúc đọc. Khi job failed, error của job và của khâu lỗi có dạng {code, message, details} với code là mã lỗi khâu, error của job có thêm details.stage. detected_lang và detected_lang_prob là null cho tới khi asr xong. options.tts.adapter và options.translation.adapter là adapter của lượt hiện tại; adapter của các lượt cũ xem ở outputs và GET /api/v1/jobs/{job_id}/metrics?run_no=. address_matrix là {status, version, approved_version}, null trước speakers/confirm; ví dụ job awaiting_review có {"status": "ready", "version": 4, "approved_version": 4}. Có thêm owner_id, billing (kind, status, credits, run_no, hold_id của lượt hiện tại) và credits_spent.

##### ▸ POST /api/v1/jobs/{job_id}/cancelHuỷ job đang chờ, đang chạy, đang chờ thông tin nhân vật hoặc đang chờ duyệt phụ đề. [Must] cần đăng nhập

Request

```
Không có body.
```

Response

```
{
  "id": "job_7k2m9qxa",
  "status": "running",
  "cancel_requested": true
}
```

Mã trả về

- 202 Job đang running: đã ghi cancel_requested; runner kiểm cờ cancel mỗi giây, gửi SIGTERM cho tiến trình con rồi sau 3 giây gửi SIGKILL, nên khâu dừng trong tối đa 5 giây; khâu dở về pending, rồi job chuyển cancelled và phát job.status
- 200 Job queued, awaiting_speakers hoặc awaiting_review: huỷ ngay, gỡ khỏi hàng đợi và hoàn khoản giữ, body {"id": "job_7k2m9qxa", "status": "cancelled", "cancel_requested": false, "billing": {"kind": "dub", "status": "released", "credits": 6, "run_no": 1, "hold_id": "hld_2m7q4w9c"}}
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 409 JOB_NOT_CANCELLABLE: job đã completed, failed hoặc cancelled

Gọi lại khi cancel_requested đã bật vẫn trả 202 như lần đầu. Huỷ cũng gỡ các task lẻ còn queued của job, kết quả các khâu đã done được giữ để rerun. Khi job thành cancelled, khoản giữ được hoàn (dòng release trong sổ) trong cùng transaction đổi trạng thái và phát credit.updated; trang Tiến độ ghi “6 credit đã được hoàn lại”. Công tắc auto_refund_cancelled trong cài đặt giá tắt thì khoản giữ được chốt thay vì hoàn. Trang Tiến độ dùng endpoint này cho nút “Huỷ lồng tiếng”; trang Thông tin nhân vật, Ma trận xưng hô và Duyệt phụ đề không có nút huỷ.

##### ▸ POST /api/v1/jobs/{job_id}/rerunChạy lại job từ khâu lỗi, hoặc lồng lại và tạo lại video từ khâu tts. [Must] cần đăng nhập

Request

```
{
  "from_stage": "tts",
  "only_stale": false,
  "keep_manual_edits": true,
  "expected_credits": 6,
  "options": {
    "tts": {
      "adapter": "f5tts_vi"
    },
    "mix": {
      "ducking_db": -15
    }
  }
}

Mặc định: from_stage null, only_stale false, keep_manual_edits true, options {}.
```

Response

```
{
  "id": "job_7k2m9qxa",
  "status": "queued",
  "from_stage": "tts",
  "reset_stages": ["tts", "mix"],
  "stale_segments": 142,
  "queue_position": 1,
  "run_no": 2,
  "tts_adapter": "f5tts_vi",
  "billing": {"kind": "new_version", "status": "held", "credits": 6, "run_no": 2, "hold_id": "hld_7w3k5n8r"}
}
```

Mã trả về

- 202 Đã xếp hàng chạy lại; job về queued, run_no tăng 1, jobs.error và stages[].error được xoá
- 400 VALIDATION_ERROR: from_stage không thuộc 7 khâu
- 401 UNAUTHORIZED
- 402 INSUFFICIENT_CREDITS: lượt chạy lại có tính phí mà không đủ credit, details như POST /jobs
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 409 JOB_BUSY: job đang queued hoặc running
- 409 TASK_ALREADY_PENDING: còn task lẻ queued hoặc running, details.task_ids
- 409 JOB_ARCHIVED: job đã dọn sâu, stems/, tts/ và refs/ đã bị xoá nên không đủ file để chạy lại
- 409 PRICE_CHANGED: giá máy chủ tính cao hơn expected_credits, details {expected, actual}
- 409 ADDRESS_MATRIX_NOT_APPROVED: from_stage là translate mà ma trận xưng hô chưa duyệt (approved_version null)
- 422 INVALID_OPTIONS: only_stale khi from_stage khác tts; khâu trước from_stage chưa done hoặc skipped; job awaiting_review mà from_stage đứng sau translate; job awaiting_speakers mà from_stage đứng sau diarize; from_stage null mà không còn khâu failed hoặc pending; options sai schema; tts.adapter hoặc translation.adapter không có trong capabilities.adapters hoặc available=false; duration_mode không thuộc duration_modes của adapter TTS mới; đổi tts.adapter khi from_stage là mix, hoặc đổi translation.adapter khi from_stage đứng sau translate (details.field chỉ trường lỗi)
- 429 QUEUE_FULL: kiểm trước khi giữ credit, details.scope system hoặc user

from_stage null thì chạy từ khâu failed hoặc pending đầu tiên; khâu from_stage và các khâu sau về pending, options được gộp sâu vào options cũ, run_no tăng 1 nên mix ghi ra output/r{run_no}/ mới và giữ bản cũ. Rerun từ tts với only_stale=true giữ nguyên tts/*.wav và chỉ sinh lại câu tts.stale=true hoặc tts_hash khác; tts_hash = hash(vi, đường dẫn và mtime của file giọng tham chiếu, target_duration, duration_mode, adapter, checkpoint, seed). Gửi options.tts.adapter khác adapter cũ (ví dụ f5tts_vi) thì tts_hash của mọi câu đổi, nên cả video được sinh lại bằng TTS mới kể cả khi only_stale=true; stale_segments là số câu sẽ sinh lại. Các bản output/r{n}/ cũ vẫn giữ tới khi dọn dẹp, và mỗi output cùng job_metrics ghi tts_adapter, nên chương đánh giá so được nhiều TTS trên cùng video; giao diện không có chip chọn bản và chỉ hiện bản mới nhất. Rerun từ translate với keep_manual_edits=true giữ vi của câu vi_edited=true, có thể kèm options.translation.adapter để dịch bằng model khác; rerun từ asr hoặc diarize dựng lại toàn bộ segments, nhân vật và ma trận xưng hô, rồi job dừng ở awaiting_speakers; rerun từ translate dùng ma trận đã duyệt. Giao diện không có nút chạy lại từ một khâu tự chọn: web chỉ gọi rerun với from_stage null (“Thử lại”), hoặc từ tts (“Lồng lại bằng giọng khác”, “Lồng lại bằng “Giữ giọng nhân vật”” và “Tạo lại video” với only_stale=true); các dạng khác dùng qua script. Credit theo hàm quote (xem api1.credit_flow): job chờ duyệt dùng lại khoản giữ đang mở; chạy từ tts hoặc mix (kể cả from_stage null rơi vào đó) với khoá giọng <adapter>_m<mức> đã có lượt được trừ trên video này thì tính theo cài đặt rerun_edited (mặc định miễn phí: kind rerender, billing.status free); chạy từ tts với khoá giọng mới thì tính theo cài đặt extra_version (Tính như lồng mới, Giảm một nửa hoặc Miễn phí; kind new_version); còn lại tính như video mới (kind dub). Giá lớn hơn expected_credits thì 409 PRICE_CHANGED.

##### ▸ POST /api/v1/jobs/{job_id}/approveXác nhận đã duyệt phụ đề, bản dịch và giọng, cho job chạy tiếp tts rồi mix. [Must] cần đăng nhập

Request

```
{
  "note": "Đã sửa 6 câu dịch, gán giọng thư viện cho Nhân vật 2"
}
```

Response

```
{
  "id": "job_7k2m9qxa",
  "status": "queued",
  "next_stage": "tts",
  "summary": {
    "segments": 142,
    "vi_edited_segments": 6,
    "speakers": 3,
    "speakers_using_clone": 1,
    "speakers_using_clone_per_line": 1,
    "speakers_using_voice": 1
  },
  "warnings": [
    {
      "code": "VI_TOO_LONG",
      "segment_id": "seg_00031",
      "message": "Bản dịch 52 ký tự, vượt vi_max_chars 46"
    }
  ]
}
```

Mã trả về

- 202 Đã duyệt; job về queued, khâu tts được xếp hàng
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 409 JOB_BUSY: job đang queued hoặc running
- 409 TASK_ALREADY_PENDING: còn task lẻ queued hoặc running, details.task_ids
- 422 INVALID_OPTIONS: job ở awaiting_speakers (ma trận xưng hô chưa duyệt, chưa có bản dịch), completed, failed hoặc cancelled nên không có gì để duyệt, details.field là "status"; hoặc adapter trong options.tts.adapter đã chuyển available=false, details.field là "tts.adapter"
- 422 REVIEW_INCOMPLETE: details {"segments_missing_vi": ["seg_00143"], "segments_bad_time": [], "speakers_without_voice": []}
- 429 QUEUE_FULL

Body tuỳ chọn: nút “Tiếp tục” ở trang Duyệt phụ đề gửi body rỗng vì giao diện không có ô ghi chú, rồi mở hộp “Đang lồng tiếng” (4 bước: “Lưu phụ đề”, “Lồng giọng tiếng Việt”, “Ghép với nhạc nền”, “Xuất video MP4”) theo stage.progress và tự mở trang Hoàn thành khi job completed, không qua trang Tiến độ; note chỉ dùng khi gọi bằng script và được lưu vào job_events để lưu vết. Lỗi chặn gồm câu thiếu vi, câu có start >= end hoặc ngoài độ dài video, nhân vật clone hoặc clone_per_line chưa có refs/SPK_n.wav và nhân vật voice mà voice_id null; câu có vi quá dài chỉ sinh cảnh báo VI_TOO_LONG; trang Duyệt phụ đề nhắc các câu này trước khi gọi, người dùng bấm “Rút gọn giúp tôi” (shorten) hoặc vẫn lồng tiếng. Câu có flags.address_mismatch không chặn, trang hiện “Cần kiểm tra”. Adapter TTS của job không clone (clone=false, ví dụ mms_tts_vie) thì bỏ qua kiểm tra giọng của nhân vật. Khâu tts sau đó chạy bằng options.tts.adapter của job. Không giữ thêm credit vì dùng khoản giữ lúc tạo job, nên không trả 402. Áp cả giới hạn 2 job mỗi tài khoản của hàng đợi (429 QUEUE_FULL với details.scope user).

##### ▸ DELETE /api/v1/jobs/{job_id}Xoá job cùng toàn bộ dữ liệu và thư mục file của nó. [Should] cần đăng nhập

Request

```
Không có body.
```

Response

```
204 No Content, không có body.
```

Mã trả về

- 204 Đã xoá
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 409 JOB_BUSY: job đang queued hoặc running, phải huỷ trước
- 409 TASK_ALREADY_PENDING: còn task lẻ queued hoặc running, details.task_ids
- 409 SAMPLE_JOB_PROTECTED: job mẫu (is_sample=true) không xoá được, kể cả với chủ; người khác nhận 404

Xoá dòng jobs (khâu, segments, speakers, tasks, job_metrics, job_events xoá theo CASCADE) và thư mục /data/jobs/{job_id}/, không đụng tới các bảng MOS và /data/voices/. Không có tham số force. Job awaiting_speakers hoặc awaiting_review còn khoản giữ thì khoản đó được hoàn trước khi xoá, trong cùng transaction. Dòng sổ credit vẫn giữ vì credit_holds lưu job_title lúc giữ và job_id không có khoá ngoại.

##### ▸ GET /api/v1/jobs/{job_id}/eventsLuồng Server-Sent Events đẩy trạng thái, tiến độ và thay đổi của job về trình duyệt. [Must] cần đăng nhập

Request

```
Header: Accept: text/event-stream
Header tuỳ chọn: Last-Event-ID: 1791369552000-0
Cookie phiên do trình duyệt tự gửi vì cùng origin.
```

Response

```
HTTP/1.1 200 OK
Content-Type: text/event-stream
Cache-Control: no-cache

retry: 3000

event: job.status
data: {"job_id": "job_7k2m9qxa", "status": "running", "previous": null, "progress": 0.23, "current_stage": "asr", "queue_position": 1, "cancel_requested": false, "run_no": 1, "outputs_stale": false, "error": null, "at": "2026-10-07T10:39:12Z"}

id: 1791369553000-0
event: stage.progress
data: {"job_id": "job_7k2m9qxa", "stage": "asr", "progress": 0.43, "job_progress": 0.24, "message": "Đã nhận dạng 134/312 giây âm thanh", "at": "2026-10-07T10:39:13Z"}

id: 1791370210000-0
event: address_matrix.updated
data: {"job_id": "job_7k2m9qxa", "version": 1, "status": "ready", "approved_version": null, "stale_segments": 0, "at": "2026-10-07T10:50:10Z"}

event: ping
data: {"at": "2026-10-07T10:50:25Z"}
```

Mã trả về

- 200 Mở luồng
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác

Mỗi lần kết nối, server gửi trước một job.status ảnh chụp không có id, rồi gửi bù các sự kiện sau Last-Event-ID từ Redis Stream events:{job_id}, sau đó đẩy sự kiện mới; ping cũng không có id. Luồng giữ mở ở mọi trạng thái vì task lẻ vẫn chạy khi job completed, frontend tự đóng khi rời trang và chuyển sang gọi GET /api/v1/jobs/{job_id} mỗi 3 giây nếu SSE lỗi liên tục. Kiểm chủ job trước khi mở luồng. Có thêm sự kiện credit.updated khi khoản giữ của job đổi trạng thái và address_matrix.updated khi ma trận xưng hô có gợi ý, được lưu hoặc được duyệt (xem quy ước SSE và mục sự kiện). Hộp xử lý giữa các bước (“Đang chuẩn bị ma trận xưng hô”, “Đang dịch phụ đề”, “Đang lồng tiếng”) và tracker 5 mục của trang Tiến độ đều đọc luồng này.

##### ▸ GET /api/v1/jobs/{job_id}/exportTải file JSON chung (job.json) của job để lưu, chấm điểm hoặc chạy module ngoài web. [Should] cần đăng nhập

Request

Không có body.

Response

```
{
  "schema_version": "1.0",
  "job_id": "job_7k2m9qxa",
  "video": "input/source.mp4",
  "source_lang": "zh",
  "background": "stems/bgm.wav",
  "options": {
    "source_lang": "auto",
    "diarize": {
      "enabled": true,
      "min_speakers": null,
      "max_speakers": 4
    },
    "translation": {
      "adapter": "qwen25_hf",
      "max_chars_per_second": 17,
      "glossary": [
        {"src": "老张", "vi": "Lão Trương"}
      ]
    },
    "tts": {
      "adapter": "indextts2_vi",
      "duration_mode": 2,
      "default_voice": "clone"
    },
    "mix": {
      "ducking_db": -12,
      "max_atempo": 1.3,
      "burn_subtitles": false
    }
  },
  "speakers": {
    "SPK_0": {
      "name": "Lão Trương",
      "relation": {"age_group": "older", "gender": "male", "role": null},
      "ref_audio": "refs/SPK_0.wav",
      "voice_mode": "clone",
      "voice_id": null
    },
    "SPK_1": {
      "name": "Nhân vật 2",
      "relation": {"age_group": "younger", "gender": "male", "role": null},
      "ref_audio": "refs/SPK_1.wav",
      "voice_mode": "voice",
      "voice_id": "voice_3h8d1x7k"
    },
    "SPK_2": {
      "name": "Nhân vật 3",
      "relation": {"age_group": null, "gender": null, "role": "superior"},
      "ref_audio": "refs/SPK_2.wav",
      "voice_mode": "clone",
      "voice_id": null
    }
  },
  "address_matrix": {
    "version": 4,
    "approved_version": 4,
    "self_terms": {"SPK_0": "tôi", "SPK_1": "tôi", "SPK_2": "tôi"},
    "cells": [
      {"from": "SPK_0", "to": "SPK_1", "term": "anh", "suggested_term": "anh", "edited": false, "line_count": 31},
      {"from": "SPK_1", "to": "SPK_0", "term": "ông", "suggested_term": "ông", "edited": false, "line_count": 38}
    ]
  },
  "segments": [
    {
      "id": 12,
      "start": 83.42,
      "end": 86.10,
      "speaker": "SPK_0",
      "addressee": "SPK_1",
      "text": "你怎么现在才来？",
      "words": [
        {"w": "你", "start": 83.42, "end": 83.66},
        {"w": "怎么", "start": 83.66, "end": 84.18},
        {"w": "现在", "start": 84.18, "end": 84.80},
        {"w": "才", "start": 84.80, "end": 85.12},
        {"w": "来", "start": 85.12, "end": 86.10}
      ],
      "vi": "Sao giờ anh mới tới?",
      "vi_edited": false,
      "vi_max_chars": 46,
      "address_mismatch": false,
      "translation": {"stale": false},
      "tts_stale": false,
      "tts": {
        "audio": "tts/12.wav",
        "duration": 2.61,
        "target_duration": 2.68,
        "duration_mode": 2,
        "speed": 1.0,
        "hash": "5d41a9c27e3b8f06"
      }
    },
    {
      "id": 13,
      "start": 86.40,
      "end": 88.95,
      "speaker": "SPK_1",
      "addressee": "SPK_0",
      "text": "路上堵车了，对不起。",
      "words": [
        {"w": "路上", "start": 86.40, "end": 86.82},
        {"w": "堵车", "start": 86.82, "end": 87.35},
        {"w": "了", "start": 87.35, "end": 87.50},
        {"w": "对不起", "start": 87.80, "end": 88.95}
      ],
      "vi": "Đường kẹt xe quá, xin lỗi nhé.",
      "vi_edited": false,
      "vi_max_chars": 43,
      "address_mismatch": false,
      "translation": {"stale": false},
      "tts_stale": false,
      "tts": {
        "audio": "tts/13.wav",
        "duration": 2.47,
        "target_duration": 2.55,
        "duration_mode": 2,
        "speed": 1.0,
        "hash": "a07c3e9b14d2f68e"
      }
    }
  ]
}
```

Mã trả về

- 200 Trả file; Content-Type: application/json; Content-Disposition: attachment; filename="phim_mau_01.json"
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác

API dựng job.json từ CSDL lúc gọi nên luôn có chỉnh sửa mới nhất, schema theo job.schema.json và mọi đường dẫn tương đối với /data/jobs/{job_id}/. Segment có vi_edited, vi_max_chars, tts_stale, và khối tts có target_duration, duration_mode, hash, vì các khâu đọc và ghi những trường này; version, timing_edited, flags, tts.status không xuất ra file. options gồm tts.adapter và translation.adapter của lượt hiện tại. speakers có relation, segment có addressee, address_mismatch và translation.stale, address_matrix rút gọn còn 2 trong 9 ô. Ví dụ rút gọn còn 2 trong 142 câu; khâu chưa chạy thì trường tương ứng là null (vi null, tts null). Giao diện người dùng không có nút tải job.json; endpoint này dùng qua API và script (F44).

##### ▸ POST /api/v1/jobs/importTạo job mới từ video và một job.json có sẵn, bỏ qua asr và translate khi file đã có dữ liệu. [Could] chỉ quản trị viên

Request

```
multipart/form-data
- file: phim_mau_01.mp4 (video/mp4, tối đa 500 MB và 600 giây)
- job_json: phim_mau_01.json (application/json, file JSON chung, tối đa 5 MB)
- options (tuỳ chọn): chuỗi JSON, gộp đè lên options trong file
{
  "tts": {
    "duration_mode": 1
  }
}
```

Response

```
{
  "id": "job_2b8n4r1t",
  "title": "phim_mau_01",
  "status": "queued",
  "current_stage": null,
  "progress": 0.35,
  "queue_position": 2,
  "cancel_requested": false,
  "detected_lang": "zh",
  "detected_lang_prob": null,
  "run_no": 1,
  "outputs_stale": false,
  "has_video": true,
  "is_sample": false,
  "archived": false,
  "options": {
    "source_lang": "zh",
    "diarize": {
      "enabled": true,
      "min_speakers": null,
      "max_speakers": 4
    },
    "translation": {
      "adapter": "qwen25_hf",
      "max_chars_per_second": 17,
      "glossary": [
        {"src": "老张", "vi": "Lão Trương"}
      ]
    },
    "tts": {
      "adapter": "indextts2_vi",
      "duration_mode": 1,
      "default_voice": "clone"
    },
    "mix": {
      "ducking_db": -12,
      "max_atempo": 1.3,
      "burn_subtitles": false
    }
  },
  "input": {
    "filename": "phim_mau_01.mp4",
    "size_bytes": 48211967,
    "duration": 312.48
  },
  "counts": {
    "segments": 142,
    "speakers": 3
  },
  "stages": [
    {
      "name": "extract",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "separate",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "asr",
      "status": "skipped",
      "progress": 1.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "diarize",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "translate",
      "status": "skipped",
      "progress": 1.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "tts",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    },
    {
      "name": "mix",
      "status": "pending",
      "progress": 0.0,
      "started_at": null,
      "finished_at": null,
      "elapsed_sec": null,
      "message": null,
      "error": null
    }
  ],
  "error": null,
  "thumbnail_url": null,
  "created_at": "2026-10-07T11:02:15Z",
  "started_at": null,
  "finished_at": null,
  "updated_at": "2026-10-07T11:02:15Z"
}
```

Mã trả về

- 201 Đã tạo job; header Location: /api/v1/jobs/job_2b8n4r1t
- 400 VALIDATION_ERROR: job_json sai job.schema.json, details.fields chỉ đường dẫn trường lỗi như segments[3].start
- 401 UNAUTHORIZED
- 403 FORBIDDEN: có phiên nhưng không phải quản trị viên
- 413 FILE_TOO_LARGE: video trên 500 MB hoặc job_json trên 5 MB
- 415 UNSUPPORTED_MEDIA_TYPE
- 422 INVALID_OPTIONS
- 422 MEDIA_TOO_LONG
- 422 MEDIA_PROBE_FAILED
- 429 QUEUE_FULL
- 507 DISK_FULL

Dùng để nạp kết quả chạy ngoài web hoặc so sánh A/B trên cùng bản dịch; extract và separate luôn chạy lại để có stems, asr skipped khi mọi câu có text, translate skipped khi mọi câu có vi. diarize chỉ cắt lại refs theo speaker có sẵn trong file và kết thúc done, tts cũ trong file bị bỏ qua. Nếu translate skipped thì job bỏ qua awaiting_speakers và ma trận xưng hô, đi thẳng tới awaiting_review; nếu translate phải chạy thì job dừng ở awaiting_speakers như job thường. options trong file hoặc trong form thiếu tts.adapter, translation.adapter thì lấy mặc định từ configs/pipeline.yaml. Chỉ gọi bằng X-API-Key hoặc phiên quản trị (admin_session); job thuộc tài khoản hệ thống usr_00000001, billing_kind exempt, không ghi sổ credit.

##### ▸ GET /api/v1/jobs/{job_id}/metricsXem chỉ số tự động của một lượt chạy: adapter TTS, thời gian từng khâu, sai lệch thời lượng giọng, tốc độ atempo, độ to, UTMOS, độ giống giọng và CER tiếng Việt. [Should] cần đăng nhập

Request

```
Query tuỳ chọn: ?run_no=1 (mặc định lượt mới nhất)
```

Response

```
{
  "job_id": "job_7k2m9qxa",
  "run_no": 1,
  "tts_adapter": "indextts2_vi",
  "system": "indextts2_vi_m2",
  "segments": 142,
  "stages": {
    "extract": 6.0,
    "separate": 149.0,
    "asr": 186.4,
    "diarize": 48.2,
    "translate": 483.1,
    "tts": 655.3,
    "mix": 41.8
  },
  "duration": {
    "mean_abs_error": 0.11,
    "p95_abs_error": 0.34,
    "within_10_percent": 0.91,
    "max_atempo": 1.3,
    "max_total_speedup": 1.3,
    "atempo_applied": 17,
    "over_max_atempo": 0.04,
    "overflow_sec_mean": 0.21
  },
  "speed": {
    "min": 1.0,
    "max": 1.3,
    "mean": 1.03
  },
  "loudness": {
    "target_lufs": -16.0,
    "integrated_lufs": -16.3
  },
  "utmos": {
    "mean": 3.71
  },
  "speaker_similarity": {
    "mean": 0.61,
    "by_speaker": {
      "spk_0": 0.66,
      "spk_1": 0.58,
      "spk_2": 0.61
    }
  },
  "cer_vi": {
    "mean": 0.08
  },
  "address": {
    "term_adherence": 0.97,
    "mismatch_segments": 4
  },
  "computed_at": "2026-10-07T11:20:44Z"
}
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR: run_no không phải số nguyên dương
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác

tts_adapter là options.tts.adapter của lượt; system là khoá <adapter>_m<mức> theo options.tts.duration_mode của lượt, dùng chung với benchmark và MOS. Giao diện người dùng không gọi endpoint này (không có thẻ chất lượng trên trang Xem và tải về); chương đánh giá và script so nhiều TTS trên cùng video bằng cách gọi với từng run_no. duration so |tts.duration - target_duration| của từng câu, với tts.duration đo bằng speech_span(path, top_db=40); over_max_atempo là tỉ lệ câu cần tổng tăng tốc lớn hơn max_total_speedup (các câu này có flags.too_long) và overflow_sec_mean là số giây tràn trung bình của các câu đó. loudness.target_lufs đọc từ cấu hình mix (mặc định -16 LUFS), integrated_lufs đo trên output/r{run_no}/vi_audio.wav. stages lấy từ elapsed_sec. Thời gian và sai lệch thời lượng ghi ngay khi mix xong; utmos, speaker_similarity và cer_vi (CER giữa vi và bản nhận dạng lại giọng Việt) do python -m dubcore.bench score ghi vào job_metrics, kết quả chi tiết ở /data/eval/runs/{run_id}/. address.term_adherence là tỉ lệ câu dùng đúng từ gọi và tự xưng theo ma trận (hậu kiểm của khâu translate), mismatch_segments là số câu có flags.address_mismatch; độ đúng người nghe (addressee accuracy) cần nhãn tay nên chỉ có trong báo cáo python -m dubcore.bench report. Nhóm chưa có dữ liệu trả null. WER, BLEU, COMET cần bản chuẩn trong /data/eval/bench/{suite}/ nên chỉ có trong báo cáo python -m dubcore.bench report, không qua API.

Segments

##### ▸ GET /api/v1/jobs/{job_id}/segmentsLiệt kê câu thoại của job cho trình sửa phụ đề, mặc định trả hết tới 1000 câu. [Must] cần đăng nhập

Request

```
Query tuỳ chọn: page (mặc định 1), page_size (mặc định và tối đa 1000), speaker=spk_0, flag=too_long|overlap|low_confidence|address_mismatch, stale=true|false.
Ví dụ: ?page=1&page_size=1000
```

Response

```
{
  "items": [
    {
      "id": "seg_00012",
      "idx": 12,
      "start": 83.42,
      "end": 86.10,
      "duration": 2.68,
      "speaker": "spk_0",
      "addressee": "spk_1",
      "text": "你怎么现在才来？",
      "words": [
        {"w": "你", "start": 83.42, "end": 83.66},
        {"w": "怎么", "start": 83.66, "end": 84.18},
        {"w": "现在", "start": 84.18, "end": 84.80},
        {"w": "才", "start": 84.80, "end": 85.12},
        {"w": "来", "start": 85.12, "end": 86.10}
      ],
      "vi": "Sao giờ anh mới tới?",
      "vi_max_chars": 46,
      "asr_confidence": 0.87,
      "flags": {
        "too_long": false,
        "overlap": false,
        "low_confidence": false,
        "address_mismatch": false
      },
      "vi_edited": false,
      "timing_edited": false,
      "translation": {"stale": false},
      "version": 3,
      "tts": {
        "status": "done",
        "stale": false,
        "audio_url": "/api/v1/jobs/job_7k2m9qxa/segments/seg_00012/audio?kind=tts",
        "duration": 2.61,
        "target_duration": 2.68,
        "duration_mode": 2,
        "speed": 1.0
      }
    },
    {
      "id": "seg_00013",
      "idx": 13,
      "start": 86.40,
      "end": 88.95,
      "duration": 2.55,
      "speaker": "spk_1",
      "addressee": "spk_0",
      "text": "路上堵车了，对不起。",
      "words": [
        {"w": "路上", "start": 86.40, "end": 86.82},
        {"w": "堵车", "start": 86.82, "end": 87.35},
        {"w": "了", "start": 87.35, "end": 87.50},
        {"w": "对不起", "start": 87.80, "end": 88.95}
      ],
      "vi": "Đường kẹt xe quá, xin lỗi nhé.",
      "vi_max_chars": 43,
      "asr_confidence": 0.91,
      "flags": {
        "too_long": false,
        "overlap": false,
        "low_confidence": false,
        "address_mismatch": false
      },
      "vi_edited": false,
      "timing_edited": false,
      "translation": {"stale": false},
      "version": 2,
      "tts": {
        "status": "done",
        "stale": false,
        "audio_url": "/api/v1/jobs/job_7k2m9qxa/segments/seg_00013/audio?kind=tts",
        "duration": 2.47,
        "target_duration": 2.55,
        "duration_mode": 2,
        "speed": 1.0
      }
    }
  ],
  "page": 1,
  "page_size": 1000,
  "total": 142
}
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR: flag hoặc stale sai giá trị, page_size lớn hơn 1000
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác

Sắp theo start tăng dần; câu có sau khâu asr, trước diarize thì speaker null, trước translate thì vi null, câu chưa từng sinh giọng thì tts null, trước speakers/confirm thì addressee null. Job awaiting_speakers vẫn đọc được danh sách (vi null) để trang Thông tin nhân vật hiện lời của từng nhân vật. Ví dụ rút gọn còn 2 trong 142 câu; trình sửa tải hết một lần, hiển thị bằng danh sách ảo và áp segment.updated vào cache TanStack Query.

##### ▸ GET /api/v1/jobs/{job_id}/segments/{seg_id}Xem một câu thoại. [Should] cần đăng nhập

Request

Không có body.

Response

```
{
  "id": "seg_00013",
  "idx": 13,
  "start": 86.40,
  "end": 88.95,
  "duration": 2.55,
  "speaker": "spk_1",
  "addressee": "spk_0",
  "text": "路上堵车了，对不起。",
  "words": [
    {"w": "路上", "start": 86.40, "end": 86.82},
    {"w": "堵车", "start": 86.82, "end": 87.35},
    {"w": "了", "start": 87.35, "end": 87.50},
    {"w": "对不起", "start": 87.80, "end": 88.95}
  ],
  "vi": "Đường kẹt xe quá, xin lỗi nhé.",
  "vi_max_chars": 43,
  "asr_confidence": 0.91,
  "flags": {
    "too_long": false,
    "overlap": false,
    "low_confidence": false,
    "address_mismatch": false
  },
  "vi_edited": false,
  "timing_edited": false,
  "translation": {"stale": false},
  "version": 2,
  "tts": {
    "status": "done",
    "stale": false,
    "audio_url": "/api/v1/jobs/job_7k2m9qxa/segments/seg_00013/audio?kind=tts",
    "duration": 2.47,
    "target_duration": 2.55,
    "duration_mode": 2,
    "speed": 1.0
  }
}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SEGMENT_NOT_FOUND

Schema giống phần tử items của danh sách. Frontend gọi lại khi cần đọc một câu sau task lẻ mà luồng SSE bị gián đoạn.

##### ▸ PATCH /api/v1/jobs/{job_id}/segments/{seg_id}Sửa lời tiếng Việt (vi) của một câu. [Must] cần đăng nhập

Request

```
{
  "vi": "Sao giờ này anh mới tới?",
  "version": 3
}
```

Response

```
{
  "id": "seg_00012",
  "idx": 12,
  "start": 83.42,
  "end": 86.10,
  "duration": 2.68,
  "speaker": "spk_0",
  "addressee": "spk_1",
  "text": "你怎么现在才来？",
  "words": [
    {"w": "你", "start": 83.42, "end": 83.66},
    {"w": "怎么", "start": 83.66, "end": 84.18},
    {"w": "现在", "start": 84.18, "end": 84.80},
    {"w": "才", "start": 84.80, "end": 85.12},
    {"w": "来", "start": 85.12, "end": 86.10}
  ],
  "vi": "Sao giờ này anh mới tới?",
  "vi_max_chars": 46,
  "asr_confidence": 0.87,
  "flags": {
    "too_long": false,
    "overlap": false,
    "low_confidence": false,
    "address_mismatch": false
  },
  "vi_edited": true,
  "timing_edited": false,
  "translation": {"stale": false},
  "version": 4,
  "tts": {
    "status": "done",
    "stale": true,
    "audio_url": "/api/v1/jobs/job_7k2m9qxa/segments/seg_00012/audio?kind=tts",
    "duration": 2.61,
    "target_duration": 2.68,
    "duration_mode": 2,
    "speed": 1.0
  }
}
```

Mã trả về

- 200 Đã lưu
- 400 VALIDATION_ERROR: thiếu version, gửi trường khác ngoài vi như text, start, end, speaker hay words
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SEGMENT_NOT_FOUND
- 409 JOB_NOT_REVIEWABLE: job đang queued hoặc running, hoặc awaiting_speakers (details.reason translate_pending)
- 409 VERSION_CONFLICT: details.current là segment hiện tại
- 409 JOB_ARCHIVED

Chỉ nhận vi và version bắt buộc, vì trang Duyệt phụ đề chỉ cho sửa lời tiếng Việt; câu gốc, mốc thời gian và nhân vật của câu chỉ để đọc. Sửa vi thì vi_edited=true, translation.stale=false, tts.stale=true nếu câu đã có giọng, và nếu job đã completed thì jobs.outputs_stale=true. Trang Duyệt phụ đề tự lưu sau khi người dùng ngừng gõ; nút Hoàn tác trả lại lời cũ cũng bằng endpoint này. Route nằm ở routers/segments.py.

##### ▸ POST /api/v1/jobs/{job_id}/segments/{seg_id}/retranslateDịch một câu bằng adapter dịch của job (mặc định qwen25_hf, Qwen2.5-7B-Instruct), vừa với vi_max_chars. [Should] cần đăng nhập

Request

```
Không có body.
```

Response

```
{
  "task_id": "task_m7c3v8wq",
  "action": "retranslate",
  "status": "queued",
  "job_id": "job_7k2m9qxa",
  "segment_id": "seg_00012",
  "queue_position": 1,
  "eta_hint": "Đang chờ khâu asr của job_5r7t2v9c xong, sau đó nạp model khoảng 30 giây"
}
```

Mã trả về

- 202 Đã xếp hàng task
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SEGMENT_NOT_FOUND
- 409 JOB_NOT_REVIEWABLE: job queued, running hoặc awaiting_speakers
- 409 TASK_ALREADY_PENDING: câu đang có task retranslate chưa xong
- 409 JOB_ARCHIVED
- 503 GPU_UNAVAILABLE: GPU worker offline

Worker chạy python -m dubcore.run retranslate --job-dir /data/jobs/job_7k2m9qxa --segments seg_00012, bằng adapter trong options.translation.adapter của job, gom các task đang chờ cùng job và cùng model vào một lần; prompt có 2 câu trước và 2 câu sau làm ngữ cảnh, giới hạn vi_max_chars, người nói, người nghe (addressee), từ gọi và từ tự xưng của cặp theo ma trận đã duyệt; sau đó chạy hậu kiểm xưng hô và đặt flags.address_mismatch. Xong thì ghi đè vi, đặt vi_edited=false và translation.stale=false, tăng version, đặt tts.stale=true nếu câu đã có giọng, rồi phát segment.updated và task.updated. Trang Duyệt phụ đề gọi endpoint này khi người dùng bấm Dịch giúp tôi ở câu chưa có lời tiếng Việt (trong lúc chờ, câu hiện Đang dịch câu này); “Rút gọn giúp tôi” dùng endpoint shorten. address-matrix/approve dùng cùng tác vụ này để dịch lại các câu translation.stale=true. Có kết quả thì người dùng nghe thử, hoặc bấm Hoàn tác để trả lại lời cũ bằng PATCH segment.

##### ▸ POST /api/v1/jobs/{job_id}/segments/{seg_id}/shortenRút gọn lời tiếng Việt của một câu quá dài (“Rút gọn giúp tôi”), giữ xưng hô theo ma trận. [Should] cần đăng nhập

Request

```
Không có body.
```

Response

```
{
  "task_id": "task_6v2n8k4p",
  "action": "shorten",
  "status": "queued",
  "job_id": "job_7k2m9qxa",
  "segment_id": "seg_00031",
  "queue_position": 1,
  "eta_hint": "Đang nạp model, khoảng 30 giây"
}
```

Mã trả về

- 202 Đã xếp hàng task
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SEGMENT_NOT_FOUND
- 409 JOB_NOT_REVIEWABLE: job queued, running hoặc awaiting_speakers
- 409 TASK_ALREADY_PENDING: câu đang có task shorten hoặc retranslate chưa xong
- 409 JOB_ARCHIVED
- 422 REVIEW_INCOMPLETE: câu chưa có vi, details {"segments_missing_vi": ["seg_00031"]}
- 503 GPU_UNAVAILABLE: GPU worker offline

Trang Duyệt phụ đề gọi khi người dùng bấm “Rút gọn giúp tôi” ở câu hơi dài (flags.too_long hoặc cảnh báo VI_TOO_LONG, ví dụ seg_00031 có 52 ký tự, vi_max_chars 46). Worker chạy python -m dubcore.run shorten --job-dir /data/jobs/job_7k2m9qxa --segments seg_00031 bằng adapter trong options.translation.adapter của job; prompt có câu gốc, lời Việt hiện tại, 2 câu trước và sau, vi_max_chars, người nói, người nghe, từ gọi và từ tự xưng của cặp, yêu cầu giữ nghĩa và giữ đúng xưng hô. Xong thì ghi vi mới, đặt vi_edited=false, tăng version, tts.stale=true nếu câu đã có giọng, rồi phát segment.updated và task.updated; result {"vi": "Sao giờ mới tới?", "previous_vi": "Sao giờ này anh mới chịu tới đây vậy hả?", "still_too_long": false}. Kết quả vẫn dài hơn vi_max_chars thì giữ flags.too_long và still_too_long=true. Hoàn tác bằng PATCH segment với previous_vi. Miễn phí, không ghi sổ credit.

##### ▸ POST /api/v1/jobs/{job_id}/segments/shortenRút gọn lời tiếng Việt của nhiều câu trong một lần (“Rút gọn giúp tôi” cho các câu đang chọn). [Should] cần đăng nhập

Request

```
{
  "segment_ids": ["seg_00031", "seg_00058", "seg_00104"]
}
```

Response

```
{
  "task_id": "task_4h7k2m9q",
  "action": "shorten",
  "status": "queued",
  "job_id": "job_7k2m9qxa",
  "segment_ids": ["seg_00031", "seg_00058", "seg_00104"],
  "queue_position": 1,
  "eta_hint": "Đang nạp model, khoảng 30 giây"
}
```

Mã trả về

- 202 Đã xếp hàng một task cho cả lô
- 400 VALIDATION_ERROR: segment_ids rỗng, có id trùng hoặc hơn 200 câu
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SEGMENT_NOT_FOUND: details.segment_ids liệt kê id không có
- 409 JOB_NOT_REVIEWABLE: job queued, running hoặc awaiting_speakers
- 409 TASK_ALREADY_PENDING: có câu đang có task shorten hoặc retranslate chưa xong, details.segment_ids
- 409 JOB_ARCHIVED
- 422 REVIEW_INCOMPLETE: có câu chưa có vi, details.segments_missing_vi
- 503 GPU_UNAVAILABLE: GPU worker offline

Một task cho cả lô nên model chỉ nạp một lần. Mỗi câu xong được ghi như shorten một câu và phát segment.updated; task.updated có progress {done, total}. result {"items": [{"segment_id": "seg_00031", "vi": "Sao giờ mới tới?", "previous_vi": "Sao giờ này anh mới chịu tới đây vậy hả?", "still_too_long": false}]}. Web gọi khi người dùng chọn nhiều câu hơi dài rồi bấm “Rút gọn giúp tôi”, hoặc từ lời nhắc các câu quá dài trước khi bấm “Tiếp tục”. Câu lỗi riêng lẻ không làm hỏng cả lô: câu đó giữ lời cũ và có mặt trong result.failed. Miễn phí.

##### ▸ POST /api/v1/jobs/{job_id}/segments/{seg_id}/synthesizeTạo giọng Việt mới cho một câu bằng thiết lập giọng của job. [Should] cần đăng nhập

Request

```
Không có body.
```

Response

```
{
  "task_id": "task_k2p9x4mz",
  "action": "synthesize",
  "status": "queued",
  "job_id": "job_7k2m9qxa",
  "segment_id": "seg_00012",
  "queue_position": 1,
  "eta_hint": "Đang nạp model, khoảng 30 giây"
}
```

Mã trả về

- 202 Đã xếp hàng task
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SEGMENT_NOT_FOUND
- 409 JOB_NOT_REVIEWABLE
- 409 TASK_ALREADY_PENDING: câu đang có task synthesize chưa xong
- 409 JOB_ARCHIVED
- 422 REVIEW_INCOMPLETE: câu chưa có vi hoặc nhân vật chưa có giọng, details cùng dạng với approve
- 503 GPU_UNAVAILABLE: GPU worker offline

Không nhận tham số: duration_mode lấy từ options.tts.duration_mode, target_duration = end - start, giọng theo speaker hiện tại (mẫu clone, đoạn gốc của chính câu đó khi clone_per_line, hoặc voice_id) và sinh bằng adapter trong options.tts.adapter của job, tức là cùng thiết lập khâu tts dùng khi lồng tiếng. Tổng tăng tốc của câu vẫn theo ngân sách max_total_speedup = 1.3. Xong thì ghi đè tts/{idx}.wav, đặt tts.status=done và tts.stale=false, tăng version, job completed có outputs_stale=true. Vì vậy nút tạo lại video dựa vào outputs_stale, số câu stale có thể bằng 0 (khi đó chỉ mix lại). Muốn ra video mới thì rerun từ mix hoặc từ tts với only_stale=true. Lỗi sinh giọng không thuộc nhóm khác làm task failed với TTS_FAILED, mã gốc của adapter ở error.details.adapter_code. Trên trang Duyệt phụ đề, câu chưa có giọng hoặc có giọng đã cũ hiện nút Tạo giọng mới và nghe thử: bấm thì trang gọi endpoint này, nút quay trong lúc chờ task.updated, rồi tự phát giọng mới qua GET .../audio?kind=tts. Câu đã có giọng mới hiện nút Nghe thử giọng Việt và chỉ phát, không gọi endpoint này.

##### ▸ GET /api/v1/jobs/{job_id}/segments/{seg_id}/audioNghe audio của một câu: giọng Việt đã sinh, audio gốc hoặc stem giọng nói. [Should] cần đăng nhập

Request

```
Query: ?kind=tts (mặc định), kind=source hoặc kind=vocals
```

Response

```
200 audio/wav PCM 16-bit mono, có Range.
Content-Type: audio/wav
Accept-Ranges: bytes
ETag: "seg_00012-v3-tts"
Cache-Control: no-cache
```

Mã trả về

- 200 Trả audio
- 206 Trả một phần theo Range
- 400 VALIDATION_ERROR: kind sai
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SEGMENT_NOT_FOUND
- 404 OUTPUT_NOT_FOUND: kind=tts mà câu chưa có giọng, hoặc kind=vocals mà chưa có stems/vocals.wav

kind=tts đọc tts/{idx}.wav; kind=source cắt từ audio/source_16k.wav và kind=vocals cắt từ stems/vocals.wav theo start, end hiện tại bằng ffmpeg trong tiến trình API (timeout 15 giây). Dùng source_16k vì dọn dẹp có thể xoá audio/source_44k.wav. Trang Duyệt phụ đề dùng kind=source và kind=tts cho trình phát nhỏ của câu và cho các track nhân vật trên dòng thời gian; tắt tiếng một track chỉ đổi trình phát trên trình duyệt, không ghi gì vào job (F70).

Speakers

##### ▸ GET /api/v1/jobs/{job_id}/speakersLiệt kê nhân vật của job cùng mẫu giọng tham chiếu và giọng được gán. [Must] cần đăng nhập

Request

Không có body.

Response

```
{
  "items": [
    {
      "id": "spk_0",
      "label": "SPK_0",
      "name": "Lão Trương",
      "relation": {"age_group": "older", "gender": "male", "role": null},
      "segment_count": 41,
      "total_speech": 96.4,
      "voice_mode": "clone",
      "voice_id": null,
      "ref": {
        "audio_url": "/api/v1/jobs/job_7k2m9qxa/speakers/spk_0/ref-audio",
        "spans": [
          {"start": 83.42, "end": 86.10},
          {"start": 95.20, "end": 100.90}
        ],
        "duration": 8.38,
        "source": "auto"
      }
    },
    {
      "id": "spk_1",
      "label": "SPK_1",
      "name": "Nhân vật 2",
      "relation": {"age_group": "younger", "gender": "male", "role": null},
      "segment_count": 63,
      "total_speech": 128.7,
      "voice_mode": "voice",
      "voice_id": "voice_3h8d1x7k",
      "ref": {
        "audio_url": "/api/v1/jobs/job_7k2m9qxa/speakers/spk_1/ref-audio",
        "spans": [
          {"start": 86.40, "end": 88.95},
          {"start": 112.10, "end": 118.30}
        ],
        "duration": 8.75,
        "source": "auto"
      }
    },
    {
      "id": "spk_2",
      "label": "SPK_2",
      "name": "Nhân vật 3",
      "relation": {"age_group": null, "gender": null, "role": "superior"},
      "segment_count": 38,
      "total_speech": 61.5,
      "voice_mode": "clone_per_line",
      "voice_id": null,
      "ref": {
        "audio_url": "/api/v1/jobs/job_7k2m9qxa/speakers/spk_2/ref-audio",
        "spans": [
          {"start": 140.25, "end": 146.05}
        ],
        "duration": 5.80,
        "source": "auto"
      }
    }
  ]
}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác

Danh sách có sau khâu diarize, trước đó items rỗng, không phân trang. diarize.enabled=false thì chỉ có spk_0 cho mọi câu. relation null cho tới khi address_suggest chạy xong. Trang Thông tin nhân vật hiện mỗi nhân vật một tab; cột Tóm tắt tính phần trăm lời thoại từ total_speech. Ba chế độ giọng ứng với voice_mode clone (“Giữ giọng gốc của nhân vật”, khuyên dùng), clone_per_line (“Giọng gốc theo từng câu”) và voice (“Chọn một giọng có sẵn”).

##### ▸ PATCH /api/v1/jobs/{job_id}/speakers/{speaker_id}Đổi tên hoặc chọn giọng cho nhân vật: giữ giọng gốc (clone), giọng gốc theo từng câu (clone_per_line) hoặc giọng có sẵn (voice). [Must] cần đăng nhập

Request

```
{
  "voice_mode": "voice",
  "voice_id": "voice_3h8d1x7k"
}
```

Response

```
{
  "id": "spk_1",
  "label": "SPK_1",
  "name": "Nhân vật 2",
  "relation": {"age_group": "younger", "gender": "male", "role": null},
  "segment_count": 63,
  "total_speech": 128.7,
  "voice_mode": "voice",
  "voice_id": "voice_3h8d1x7k",
  "ref": {
    "audio_url": "/api/v1/jobs/job_7k2m9qxa/speakers/spk_1/ref-audio",
    "spans": [
      {"start": 86.40, "end": 88.95},
      {"start": 112.10, "end": 118.30}
    ],
    "duration": 8.75,
    "source": "auto"
  },
  "affected_segments": 63
}
```

Mã trả về

- 200 Đã lưu
- 400 VALIDATION_ERROR: voice_mode ngoài clone, clone_per_line, voice; name rỗng hoặc dài hơn 40 ký tự; gửi trường không nhận như gender hay relation
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SPEAKER_NOT_FOUND
- 404 VOICE_NOT_FOUND: voice_id khác null mà không phải giọng có sẵn hay giọng của người gọi
- 409 JOB_NOT_REVIEWABLE
- 409 JOB_ARCHIVED

Nhận name, voice_mode, voice_id. Không nhận giới tính: relation do address_suggest suy ra và chỉ đọc. Đặt voice_mode "clone" hoặc "clone_per_line" thì voice_id tự về null. clone_per_line (F75) dùng chính đoạn gốc của từng câu (cắt từ stems/vocals.wav theo start, end) làm mẫu giọng cho câu đó; câu quá ngắn hoặc ồn (ngưỡng chốt trong adapter) thì lùi về refs/SPK_n.wav của nhân vật; adapter có needs_ref_text=true dùng text của câu làm lời mẫu. Gửi {"voice_mode": "voice", "voice_id": null} được chấp nhận, nghĩa là chưa chọn giọng; speakers/confirm trả 422 SPEAKER_VOICE_MISSING, approve và synthesize trả 422 REVIEW_INCOMPLETE với nhân vật này trong speakers_without_voice cho tới khi có voice_id. Khi cắt thư viện giọng theo thứ tự cắt, VoicePicker ẩn lựa chọn voice. Đổi tên ảnh hưởng hiển thị, ma trận xưng hô, export và prompt của lần dịch sau; đổi giọng làm affected_segments câu đã có giọng bị tts.stale=true. Trang Thông tin nhân vật lưu từng thay đổi bằng endpoint này, còn nút “Tiếp tục” gọi speakers/confirm. Đổi giọng không tốn credit; tạo lại video sau đó cũng miễn phí vì khoá giọng <adapter>_m<mức> của lượt chạy không đổi.

##### ▸ GET /api/v1/jobs/{job_id}/speakers/{speaker_id}/ref-audioNghe mẫu giọng tham chiếu cắt từ phim dùng để clone cho nhân vật. [Must] cần đăng nhập

Request

Không có body.

Response

```
200 audio/wav mono, đọc /data/jobs/job_7k2m9qxa/refs/SPK_0.wav.
Content-Type: audio/wav
Accept-Ranges: bytes
ETag: "spk_0-ref-auto"
Cache-Control: no-cache
```

Mã trả về

- 200 Trả audio
- 206 Trả một phần theo Range
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SPEAKER_NOT_FOUND
- 404 OUTPUT_NOT_FOUND: chưa có file mẫu

Luôn trả mẫu clone của nhân vật, kể cả khi voice_mode là voice. Giọng thư viện nghe qua GET /api/v1/voices/{voice_id}/audio.

##### ▸ PUT /api/v1/jobs/{job_id}/speakers/{speaker_id}/ref-audioThay mẫu giọng tham chiếu bằng đoạn khác trong phim hoặc file tải lên. [Should] cần đăng nhập

Request

```
Cách 1, application/json, chọn khoảng thời gian:
{
  "spans": [
    {"start": 95.20, "end": 100.90},
    {"start": 121.35, "end": 124.80}
  ]
}

Cách 2, application/json, chọn câu của nhân vật:
{
  "segment_ids": ["seg_00012", "seg_00017"]
}

Cách 3, multipart/form-data:
- file: spk_0_sach.wav (audio/wav, từ 3 đến 15 giây, tối đa 10 MB)
```

Response

```
{
  "id": "spk_0",
  "label": "SPK_0",
  "name": "Lão Trương",
  "relation": {"age_group": "older", "gender": "male", "role": null},
  "segment_count": 41,
  "total_speech": 96.4,
  "voice_mode": "clone",
  "voice_id": null,
  "ref": {
    "audio_url": "/api/v1/jobs/job_7k2m9qxa/speakers/spk_0/ref-audio",
    "spans": [
      {"start": 95.20, "end": 100.90},
      {"start": 121.35, "end": 124.80}
    ],
    "duration": 9.15,
    "source": "manual"
  },
  "affected_segments": 41
}
```

Mã trả về

- 200 Đã thay mẫu (ví dụ ứng với cách 1)
- 400 VALIDATION_ERROR: gửi nhiều hơn một cách hoặc không gửi cách nào
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SPEAKER_NOT_FOUND
- 404 SEGMENT_NOT_FOUND: id trong segment_ids
- 409 JOB_NOT_REVIEWABLE
- 409 JOB_ARCHIVED
- 413 FILE_TOO_LARGE: file trên 10 MB
- 415 UNSUPPORTED_MEDIA_TYPE: file ngoài wav, mp3, flac, m4a
- 422 VOICE_SAMPLE_INVALID: tổng dưới 3 hoặc trên 15 giây, span ngoài câu của nhân vật hoặc chồng lời người khác, câu thuộc nhân vật khác, file im lặng hoặc không đọc được

ffmpeg chạy ngay trong tiến trình API (timeout 15 giây): cắt spans từ stems/vocals.wav (segment_ids được quy đổi thành spans theo start, end của từng câu), ghép, chuẩn hoá về tối đa 10 giây rồi ghi đè refs/SPK_n.wav. Nhân vật đang voice_mode clone hoặc clone_per_line thì mọi câu đã có giọng bị tts.stale=true, số câu đó trả ở affected_segments. Trang Thông tin nhân vật và thẻ sự cố ở trang Tiến độ (“Chọn đoạn mẫu khác”) dùng endpoint này.

##### ▸ POST /api/v1/jobs/{job_id}/speakers/mergeGộp các nhân vật bị diarization tách nhầm vào một nhân vật. [Could] cần đăng nhập

Request

```
{
  "source_ids": ["spk_2"],
  "target_id": "spk_0"
}
```

Response

```
{
  "target": {
    "id": "spk_0",
    "label": "SPK_0",
    "name": "Lão Trương",
    "relation": {"age_group": "older", "gender": "male", "role": null},
    "segment_count": 79,
    "total_speech": 157.9,
    "voice_mode": "clone",
    "voice_id": null,
    "ref": {
      "audio_url": "/api/v1/jobs/job_7k2m9qxa/speakers/spk_0/ref-audio",
      "spans": [
        {"start": 83.42, "end": 86.10},
        {"start": 95.20, "end": 100.90}
      ],
      "duration": 8.38,
      "source": "auto"
    }
  },
  "removed_ids": ["spk_2"],
  "affected_segments": 38
}
```

Mã trả về

- 200 Đã gộp
- 400 VALIDATION_ERROR: source_ids rỗng hoặc chứa target_id
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SPEAKER_NOT_FOUND
- 409 JOB_NOT_REVIEWABLE
- 409 JOB_ARCHIVED

Trong một transaction, mọi câu của nhân vật nguồn chuyển sang target (tăng version, câu đã có giọng bị tts.stale=true), rồi dòng speaker nguồn và refs/SPK_2.wav bị xoá; tên, mẫu và giọng của target giữ nguyên. API phát speaker.updated cho target và cho từng nhân vật bị xoá (speaker null) để frontend tải lại danh sách câu. Nếu đã có ma trận xưng hô, ô của nhân vật nguồn bị bỏ, addressee trỏ tới nhân vật nguồn chuyển sang target, ma trận tăng version và phát address_matrix.updated; job đã dịch thì câu thuộc các cặp bị ảnh hưởng có translation.stale=true. Trên trang Thông tin nhân vật, gộp nhân vật nằm trong menu “Thêm”.

##### ▸ POST /api/v1/jobs/{job_id}/speakers/{speaker_id}/assignChuyển các câu đã chọn sang một nhân vật có sẵn (sửa người nói từng câu, docs/adr/1005). [Could] cần đăng nhập

Request

```
{
  "segment_ids": ["seg_00041", "seg_00042"]
}
```

Response

```
{
  "speaker": {
    "id": "spk_0",
    "label": "SPK_0",
    "name": "Lão Trương",
    "relation": null,
    "segment_count": 3,
    "total_speech": 9.4,
    "voice_mode": "clone",
    "voice_id": null,
    "ref": {
      "audio_url": "/api/v1/jobs/job_7k2m9qxa/speakers/spk_0/ref-audio",
      "spans": [{"start": 212.30, "end": 216.10}, {"start": 230.05, "end": 234.25}],
      "duration": 8.0,
      "source": "auto"
    }
  },
  "removed_ids": [],
  "affected_segments": 2
}
```

Mã trả về

- 200 Đã chuyển câu
- 400 VALIDATION_ERROR: segment_ids rỗng, trùng hoặc quá 500 câu
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SPEAKER_NOT_FOUND
- 404 SEGMENT_NOT_FOUND: details.segment_ids là các id không thuộc job
- 409 JOB_NOT_REVIEWABLE
- 409 JOB_ARCHIVED

Trong một transaction và cùng luật với merge: câu chuyển sang nhân vật {speaker_id} (tăng version, câu đã có giọng bị tts.stale=true, job đã dịch thì câu có lời Việt bị translation.stale=true vì cặp người nói và người nghe đổi; addressee trùng nhân vật nhận câu thì về null). Câu đã thuộc nhân vật này được bỏ qua. Nhân vật cũ không còn câu nào bị xoá như nhân vật nguồn của merge (removed_ids, speaker.updated với speaker null). Mẫu giọng auto của nhân vật cũ có đoạn nằm trong câu vừa chuyển đi được cắt lại từ câu còn lại (speaker.updated có "ref"). Ma trận xưng hô (nếu có) tăng version và phát address_matrix.updated. Trên trang Duyệt phụ đề, mỗi câu có ô chọn nhân vật.

##### ▸ POST /api/v1/jobs/{job_id}/speakers/splitTách các câu đã chọn thành một nhân vật mới (sửa người nói từng câu, docs/adr/1005). [Could] cần đăng nhập

Request

```
{
  "segment_ids": ["seg_00041", "seg_00042", "seg_00050"],
  "name": "Bà chủ quán"
}

name tuỳ chọn, bỏ trống thì đặt “Nhân vật n+1” theo nhãn mới.
```

Response

```
{
  "speaker": {
    "id": "spk_2",
    "label": "SPK_2",
    "name": "Bà chủ quán",
    "relation": null,
    "segment_count": 3,
    "total_speech": 9.4,
    "voice_mode": "clone",
    "voice_id": null,
    "ref": {
      "audio_url": "/api/v1/jobs/job_7k2m9qxa/speakers/spk_2/ref-audio",
      "spans": [{"start": 212.30, "end": 216.10}, {"start": 230.05, "end": 234.25}],
      "duration": 8.0,
      "source": "auto"
    }
  },
  "removed_ids": [],
  "affected_segments": 3
}
```

Mã trả về

- 201 Đã tạo nhân vật mới
- 400 VALIDATION_ERROR: segment_ids rỗng, trùng hoặc quá 500 câu; name rỗng hoặc dài hơn 40 ký tự
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SEGMENT_NOT_FOUND: details.segment_ids là các id không thuộc job
- 409 JOB_NOT_REVIEWABLE
- 409 JOB_ARCHIVED

Nhân vật mới nhận nhãn SPK_<lớn nhất + 1>, giọng theo options.tts.default_voice như khâu diarize, relation null; các câu chuyển sang theo đúng luật của assign. Mẫu giọng auto cắt từ stems/vocals.wav, lấy câu của nhân vật mới không chồng lời người khác, dài nhất trước, tối đa 10 giây; dưới 3 giây lời thì ref.duration 0 và trang Thông tin nhân vật báo chưa có đoạn mẫu. speaker.updated của nhân vật mới có fields chứa "created".

##### ▸ POST /api/v1/jobs/{job_id}/speakers/confirmLưu tên và giọng của mọi nhân vật (nút “Tiếp tục” ở Thông tin nhân vật) rồi chạy gợi ý xưng hô address_suggest. [Must] cần đăng nhập

Request

```
{
  "speakers": [
    {"id": "spk_0", "name": "Lão Trương", "voice_mode": "clone", "voice_id": null},
    {"id": "spk_1", "name": "Nhân vật 2", "voice_mode": "voice", "voice_id": "voice_3h8d1x7k"},
    {"id": "spk_2", "name": "Nhân vật 3", "voice_mode": "clone_per_line", "voice_id": null}
  ]
}

speakers tuỳ chọn; nhân vật không có trong mảng giữ giá trị đang lưu.
```

Response

```
{
  "job_id": "job_7k2m9qxa",
  "status": "awaiting_speakers",
  "task": {
    "task_id": "task_3r6t9w2y",
    "action": "address_suggest",
    "status": "queued",
    "queue_position": 1,
    "eta_hint": "Đang nạp model dịch, khoảng 30 giây"
  },
  "address_matrix": {"status": "suggesting", "version": 1, "approved_version": null}
}
```

Mã trả về

- 202 Đã lưu nhân vật và xếp hàng task address_suggest
- 400 VALIDATION_ERROR: id trùng, voice_mode lạ, name rỗng hoặc dài hơn 40 ký tự
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SPEAKER_NOT_FOUND: id không thuộc job
- 404 VOICE_NOT_FOUND: voice_id không phải giọng có sẵn hay giọng của người gọi
- 409 JOB_NOT_AWAITING_SPEAKERS: job không ở awaiting_speakers (đã dịch thì sửa nhân vật bằng PATCH speaker và sửa ma trận bằng PUT address-matrix)
- 409 TASK_ALREADY_PENDING: address_suggest trước chưa xong, details.task_ids
- 422 SPEAKER_VOICE_MISSING: nhân vật voice mà voice_id null, hoặc clone mà chưa có refs/SPK_n.wav, details {"speakers": ["spk_2"]}; trang báo “Nhân vật 3 chưa có giọng nên chưa lưu được”
- 503 GPU_UNAVAILABLE: GPU worker offline

Một transaction ghi tên và giọng của các nhân vật trong body, kiểm mọi nhân vật đã có giọng, rồi tạo task address_suggest (hàng gpu_interactive, cùng cơ chế với retranslate). Task chạy bằng adapter dịch hiện hành (qwen25_hf, Qwen2.5-7B): đọc lời gốc có nhãn người nói, suy ra người nghe từng câu (segments[].addressee là speaker_id hoặc "all"), suy ra quan hệ (speakers[].relation), đếm số câu từng cặp, gợi ý từ gọi cho từng cặp và từ tự xưng, rồi ghi address_matrix với status ready và phát address_matrix.updated. Web mở hộp “Đang chuẩn bị ma trận xưng hô” (3 bước: “Lưu tên và giọng nhân vật”, “Phân tích quan hệ giữa các nhân vật”, “Gợi ý cách xưng hô”) theo task.updated rồi tự mở /jobs/{job_id}/address. Gọi lại khi job còn awaiting_speakers (người dùng quay về bước 1) thì chạy lại gợi ý: ô đã sửa tay (edited=true) và tự xưng đã sửa được giữ, chỉ suggested_term và line_count đổi. Job vẫn ở awaiting_speakers cho tới address-matrix/approve. Không tốn credit.

##### ▸ POST /api/v1/jobs/{job_id}/speakers/{speaker_id}/save-as-voiceLưu đoạn mẫu của một nhân vật thành giọng trong thư viện để dùng lại cho video khác. [Should] cần đăng nhập

Request

```
{
  "name": "Lão Trương (Phim mẫu 01)"
}
```

Response

```
201 Created, Location: /api/v1/voices/voice_9t4w6p2c
{
  "id": "voice_9t4w6p2c",
  "name": "Lão Trương (Phim mẫu 01)",
  "gender": "male",
  "duration": 8.38,
  "ref_text": null,
  "source": {
    "type": "speaker",
    "job_id": "job_7k2m9qxa",
    "speaker_id": "spk_0"
  },
  "consent_note": "Lưu từ Phim mẫu 01 ngày 07/10/2026, mẫu cắt từ video của chính người dùng",
  "created_at": "2026-10-07T11:25:03Z"
}
```

Mã trả về

- 201 Đã tạo giọng
- 400 VALIDATION_ERROR: name rỗng hoặc dài hơn 60 ký tự
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SPEAKER_NOT_FOUND: không có nhân vật này hoặc job chưa qua khâu diarize
- 409 JOB_ARCHIVED: refs/ đã bị dọn sâu
- 422 VOICE_SAMPLE_INVALID: refs/SPK_0.wav ngắn hơn 5 giây
- 507 DISK_FULL: ổ /data không đủ chỗ

Nút “Lưu đoạn mẫu … thành một giọng để dùng lại cho video khác” ở trang Thông tin nhân vật. Chép refs/SPK_0.wav (mẫu của nhân vật, kể cả khi nhân vật đang dùng giọng có sẵn) sang /data/voices/voice_9t4w6p2c.wav, cắt về tối đa 10 giây. gender lấy từ relation.gender của nhân vật. ref_text lấy từ text của các câu khi spans của mẫu trùng trọn câu, không thì null. consent_note do server điền (mẫu cắt từ video của chính người gọi), không cần ô xác nhận như khi tải giọng lên. Giọng có owner_id là người gọi và vẫn còn khi xoá video. Nhận job ở mọi trạng thái sau diarize. Không tốn credit.

Ma trận xưng hô

##### ▸ GET /api/v1/jobs/{job_id}/address-matrixĐọc ma trận xưng hô của job: người nói, người nghe, từ gọi gợi ý hoặc đã sửa, tự xưng và số câu của từng cặp. [Must] cần đăng nhập

Request

```
Không có body.
```

Response

```
{
  "job_id": "job_7k2m9qxa",
  "version": 3,
  "status": "ready",
  "approved_version": null,
  "speakers": [
    {"id": "spk_0", "name": "Lão Trương", "relation": {"age_group": "older", "gender": "male", "role": null}},
    {"id": "spk_1", "name": "Nhân vật 2", "relation": {"age_group": "younger", "gender": "male", "role": null}},
    {"id": "spk_2", "name": "Nhân vật 3", "relation": {"age_group": null, "gender": null, "role": "superior"}}
  ],
  "self_terms": {"spk_0": "tôi", "spk_1": "tôi", "spk_2": "tôi"},
  "suggested_self_terms": {"spk_0": "tôi", "spk_1": "tôi", "spk_2": "tôi"},
  "cells": [
    {"from": "spk_0", "to": "spk_1", "term": "anh", "suggested_term": "anh", "edited": false, "line_count": 31},
    {"from": "spk_0", "to": "spk_2", "term": "sếp", "suggested_term": "sếp", "edited": false, "line_count": 4},
    {"from": "spk_0", "to": "all", "term": "mọi người", "suggested_term": "mọi người", "edited": false, "line_count": 0},
    {"from": "spk_1", "to": "spk_0", "term": "ông", "suggested_term": "ông", "edited": false, "line_count": 38},
    {"from": "spk_1", "to": "spk_2", "term": "sếp", "suggested_term": "sếp", "edited": false, "line_count": 6},
    {"from": "spk_1", "to": "all", "term": "mọi người", "suggested_term": "mọi người", "edited": false, "line_count": 2},
    {"from": "spk_2", "to": "spk_0", "term": "ông", "suggested_term": "ông", "edited": false, "line_count": 7},
    {"from": "spk_2", "to": "spk_1", "term": "cậu", "suggested_term": "cậu", "edited": false, "line_count": 5},
    {"from": "spk_2", "to": "all", "term": "mọi người", "suggested_term": "mọi người", "edited": false, "line_count": 11}
  ]
}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 ADDRESS_MATRIX_NOT_FOUND: chưa gọi speakers/confirm

Trang Ma trận xưng hô (F73) dựng bảng từ response: hàng là người nói kèm dòng mô tả suy từ relation (“Nam · lớn tuổi”, “Nam · trẻ hơn”, “Chưa rõ · cấp trên”), cột là người nghe cộng cột “Cả nhóm” (to là "all"); caption “Người ở hàng gọi người ở cột như thế nào”. Mỗi ô một từ gọi; dưới ô là line_count và nhãn “Gợi ý” khi edited=false, nút “Về gợi ý” khi edited=true. Đường chéo là self_terms (nhãn “Tự xưng”, mặc định “tôi”), một giá trị mỗi nhân vật, chưa đổi theo người nghe (hạn chế đã biết). Ô có line_count 0 hiện “—” với lời “Hai nhân vật này không nói chuyện trực tiếp”. status "suggesting" khi address_suggest chưa xong (cells rỗng, trang chờ address_matrix.updated), "ready" khi đã có gợi ý. approved_version là version đã duyệt gần nhất, null khi chưa duyệt. Banner ví dụ theo ô đang chọn, ví dụ “Ví dụ: Nhân vật 2 gọi Lão Trương là “ông”.”, do frontend ghép từ ô và một câu của cặp.

##### ▸ PUT /api/v1/jobs/{job_id}/address-matrixLưu từ gọi của các ô và từ tự xưng; job đã dịch thì đánh dấu câu của cặp bị đổi cần dịch lại. [Must] cần đăng nhập

Request

```
{
  "version": 3,
  "self_terms": {"spk_1": "em"},
  "cells": [
    {"from": "spk_1", "to": "spk_0", "term": "bác"},
    {"from": "spk_2", "to": "spk_1", "term": null}
  ]
}

term null nghĩa là “Về gợi ý”; ô và nhân vật không gửi thì giữ nguyên.
```

Response

```
{
  "job_id": "job_7k2m9qxa",
  "version": 4,
  "status": "ready",
  "approved_version": 3,
  "self_terms": {"spk_0": "tôi", "spk_1": "em", "spk_2": "tôi"},
  "cells": [
    {"from": "spk_1", "to": "spk_0", "term": "bác", "suggested_term": "ông", "edited": true, "line_count": 38},
    {"from": "spk_2", "to": "spk_1", "term": "cậu", "suggested_term": "cậu", "edited": false, "line_count": 5}
  ],
  "stale_segments": 46
}

cells đủ 9 ô như GET, ví dụ rút gọn còn 2 ô vừa đổi. Ví dụ ứng với job đã dịch (awaiting_review).
```

Mã trả về

- 200 Đã lưu
- 400 VALIDATION_ERROR: thiếu version; from hoặc to không thuộc nhân vật của job; from bằng to (tự xưng gửi ở self_terms); term rỗng hoặc dài hơn 20 ký tự
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 ADDRESS_MATRIX_NOT_FOUND: chưa gọi speakers/confirm
- 409 VERSION_CONFLICT: details.current là ma trận hiện tại
- 409 TASK_ALREADY_PENDING: address_suggest đang chạy (status suggesting)
- 409 JOB_NOT_REVIEWABLE: job queued hoặc running
- 409 JOB_ARCHIVED

Lưu ngay, không tạo task, mỗi lần lưu tăng version và phát address_matrix.updated. Web gửi khi bấm “Tiếp tục” (bước “Lưu ma trận xưng hô” của hộp “Đang dịch phụ đề”) rồi gọi approve; có thể gửi sớm hơn khi người dùng rời ô. Job còn awaiting_speakers thì stale_segments luôn 0. Job đã qua translate (awaiting_review hoặc completed): câu thuộc cặp có từ gọi đổi và mọi câu của người nói có tự xưng đổi được đặt translation.stale=true; ví dụ đổi Nhân vật 2 gọi Lão Trương thành “bác” (38 câu) và tự xưng thành “em” (46 câu của Nhân vật 2, đã gồm 38 câu kia) cho stale_segments 46. Lời Việt và giọng của các câu đó giữ nguyên tới khi approve ma trận chạy dịch lại. Miễn phí.

##### ▸ POST /api/v1/jobs/{job_id}/address-matrix/approveDuyệt ma trận xưng hô: job chờ nhân vật chuyển sang dịch; job đã dịch thì dịch lại các câu stale. [Must] cần đăng nhập

Request

```
{
  "version": 4
}
```

Response

```
Job awaiting_speakers (202):
{
  "job_id": "job_7k2m9qxa",
  "status": "queued",
  "next_stage": "translate",
  "approved_version": 4,
  "queue_position": 1
}

Job đã dịch (202):
{
  "job_id": "job_7k2m9qxa",
  "status": "awaiting_review",
  "approved_version": 4,
  "tasks": [
    {"task_id": "task_8m2q5w7c", "action": "retranslate", "segments": 44, "status": "queued"}
  ],
  "kept_manual_edits": 2
}
```

Mã trả về

- 202 Đã duyệt
- 400 VALIDATION_ERROR: thiếu version
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 ADDRESS_MATRIX_NOT_FOUND
- 409 VERSION_CONFLICT: ma trận đã đổi sau lần đọc
- 409 TASK_ALREADY_PENDING: address_suggest chưa xong
- 409 JOB_BUSY: job queued hoặc running
- 409 JOB_ARCHIVED
- 422 INVALID_OPTIONS: job failed hoặc cancelled, details.field là "status"
- 429 QUEUE_FULL: chỉ khi job còn awaiting_speakers vì job về queued; kiểm như approve
- 503 GPU_UNAVAILABLE: chỉ khi phải dịch lại câu stale mà GPU worker offline

Job awaiting_speakers: một transaction ghi approved_version, đưa job về queued với khâu kế là translate rồi báo orchestrator. Khâu translate bắt buộc có ma trận đã duyệt; prompt dịch có người nói, người nghe, từ gọi và từ tự xưng của cặp bên cạnh glossary, tên nhân vật và vi_max_chars; sau dịch có hậu kiểm “áp xưng hô” (lệch thì flags.address_mismatch, trang Duyệt phụ đề hiện “Cần kiểm tra”) và kiểm độ dài; translate xong thì job luôn awaiting_review. Web mở hộp “Đang dịch phụ đề” (4 bước: “Lưu ma trận xưng hô”, “Dịch lời thoại sang tiếng Việt”, “Áp cách xưng hô vào từng câu”, “Kiểm tra độ dài câu”) theo stage.progress rồi tự mở /jobs/{job_id}/editor. Job awaiting_review hoặc completed: trạng thái job không đổi; API gom các câu translation.stale=true chưa sửa tay vào task retranslate (một task một lô), câu vi_edited=true không bị ghi đè mà chỉ gắn flags.address_mismatch (kept_manual_edits); không có câu stale thì tasks rỗng. Job completed có câu đổi vi thì outputs_stale=true. Không giữ thêm credit vì dùng khoản giữ lúc tạo job; dịch lại miễn phí.

Voices

##### ▸ POST /api/v1/voicesTải lên một mẫu giọng để lưu vào thư viện giọng dùng lại giữa các job. [Should] cần đăng nhập

Request

```
multipart/form-data
- file: giong_minh.wav (12.4 giây, 2.1 MB; nhận wav, mp3, flac, m4a, dài 5 đến 15 giây, tối đa 10 MB)
- name: Giọng nam trầm (Minh)
- gender: male (tuỳ chọn: male hoặc female, bỏ trống thì null)
- ref_text (tuỳ chọn): Hôm nay tôi đọc thử vài câu để nhóm lưu lại giọng của mình.
- consent_note: Anh Minh đồng ý cho nhóm dùng giọng trong đồ án, có văn bản ký ngày 30/09/2026
```

Response

```
{
  "id": "voice_3h8d1x7k",
  "name": "Giọng nam trầm (Minh)",
  "gender": "male",
  "duration": 12.4,
  "ref_text": "Hôm nay tôi đọc thử vài câu để nhóm lưu lại giọng của mình.",
  "source": {
    "type": "upload"
  },
  "consent_note": "Anh Minh đồng ý cho nhóm dùng giọng trong đồ án, có văn bản ký ngày 30/09/2026",
  "created_at": "2026-10-07T09:12:30Z"
}
```

Mã trả về

- 201 Đã tạo giọng, header Location: /api/v1/voices/voice_3h8d1x7k
- 400 VALIDATION_ERROR: thiếu file hoặc name, gender sai giá trị, ref_text dài hơn 500 ký tự
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 413 FILE_TOO_LARGE: file trên 10 MB
- 415 UNSUPPORTED_MEDIA_TYPE: không phải wav, mp3, flac, m4a
- 422 CONSENT_REQUIRED: thiếu hoặc để trống consent_note
- 422 VOICE_SAMPLE_INVALID: mẫu dưới 5 giây, trên 15 giây, gần như im lặng hoặc không đọc được
- 507 DISK_FULL: ổ /data không đủ chỗ

Ưu tiên should. API chạy ffmpeg ngay trong tiến trình (timeout 15 giây) để chuyển về WAV mono 24 kHz, bỏ lặng đầu cuối, cắt về tối đa 10 giây khi không có ref_text (có ref_text thì giữ nguyên để lời khớp audio, nên ví dụ còn 12.4 giây) và lưu /data/voices/voice_3h8d1x7k.wav. Vài giọng có sẵn được thu âm (trong GĐ2, có văn bản đồng ý) được nạp qua endpoint này bằng script dùng X-API-Key; form tải lên nằm trên VoicesPage làm trong GĐ2. Thư viện giọng là mục 15 trong thứ tự cắt. Khi cắt mục này thì VoicePicker ẩn lựa chọn voice và nhân vật chỉ dùng clone. ref_text là “Lời của đoạn mẫu (không bắt buộc, cần cho bản nhanh)”: adapter có needs_ref_text=true (f5tts_vi, “Giữ giọng nhân vật · bản nhanh”) chỉ dùng được giọng có ref_text. Form tải lên có ô xác nhận quyền dùng giọng; câu xác nhận cùng ghi chú thành consent_note. Giọng mới có owner_id là người tạo và chỉ tài khoản đó thấy. Script nạp giọng có sẵn gọi bằng X-API-Key (tài khoản hệ thống); giọng tạo theo cách này có owner_id NULL và dùng chung cho mọi tài khoản. Tạo giọng không tốn credit.

##### ▸ GET /api/v1/voicesLiệt kê giọng có sẵn (dùng chung) và giọng của chính người gọi, có lọc và phân trang. [Should] cần đăng nhập

Request

```
Query: ?gender=male&page=1&page_size=50
Tuỳ chọn thêm: q (tìm theo name), sort (mặc định -created_at)
```

Response

```
{
  "items": [
    {
      "id": "voice_9t4w6p2c",
      "is_builtin": false,
      "name": "Lão Trương (Phim mẫu 01)",
      "gender": "male",
      "duration": 8.38,
      "ref_text": null,
      "source": {
        "type": "speaker",
        "job_id": "job_7k2m9qxa",
        "speaker_id": "spk_0"
      },
      "consent_note": "Lưu từ Phim mẫu 01 ngày 07/10/2026, mẫu cắt từ video của chính người dùng",
      "created_at": "2026-10-07T11:25:03Z"
    },
    {
      "id": "voice_3h8d1x7k",
      "is_builtin": true,
      "name": "Giọng nam trầm (Minh)",
      "gender": "male",
      "duration": 12.4,
      "ref_text": "Hôm nay tôi đọc thử vài câu để nhóm lưu lại giọng của mình.",
      "source": {
        "type": "upload"
      },
      "consent_note": "Anh Minh đồng ý cho nhóm dùng giọng trong đồ án, có văn bản ký ngày 30/09/2026",
      "created_at": "2026-10-07T09:12:30Z"
    }
  ],
  "page": 1,
  "page_size": 50,
  "total": 2
}
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR: gender sai giá trị hoặc page_size lớn hơn 200
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key

Ưu tiên should. Ô “Chọn một giọng có sẵn” trên trang Thông tin nhân vật và trang Giọng đọc dùng endpoint này. Giọng có ref_text null hiện “Chưa dùng được với bản nhanh vì thiếu lời của đoạn mẫu”. Phần must của chức năng chọn giọng chỉ gồm clone; khi cắt thư viện giọng thì VoicePicker ẩn lựa chọn voice. Thư viện nhỏ nên frontend gọi một lần với page_size=200. Mẫu giọng nghe thử qua GET /voices/{voice_id}/audio. Trả giọng có sẵn (owner_id NULL, is_builtin true suy ra từ owner_id) và giọng tự thêm của người gọi; giọng tự thêm của tài khoản khác không có trong danh sách.

##### ▸ PATCH /api/v1/voices/{voice_id}Đổi tên hoặc giới tính của một giọng đã lưu. [Should] cần đăng nhập

Request

```
{
  "name": "Minh, nam trầm",
  "gender": "male"
}
```

Response

```
{
  "id": "voice_3h8d1x7k",
  "name": "Minh, nam trầm",
  "gender": "male",
  "duration": 12.4,
  "source": {
    "type": "upload"
  },
  "consent_note": "Anh Minh đồng ý cho nhóm dùng giọng trong đồ án, có văn bản ký ngày 30/09/2026",
  "created_at": "2026-10-07T09:12:30Z"
}
```

Mã trả về

- 200 Đã lưu, trả đối tượng voice
- 400 VALIDATION_ERROR: body rỗng, name rỗng hoặc gender không thuộc male, female, null
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 403 FORBIDDEN: giọng có sẵn (owner_id NULL) chỉ đọc
- 404 VOICE_NOT_FOUND: không có giọng này hoặc giọng tự thêm của tài khoản khác

Chỉ đổi thông tin hiển thị nên không đánh dấu tts_stale ở job nào. Muốn thay file audio thì tải lên giọng mới rồi xoá giọng cũ. Chỉ sửa được giọng của mình.

##### ▸ GET /api/v1/voices/{voice_id}/audioPhát hoặc tải file audio của một giọng đã lưu. [Should] cần đăng nhập

Request

```
Header tuỳ chọn: Range: bytes=0-65535
```

Response

```
200 OK, không có body JSON.
Content-Type: audio/wav (mono 24 kHz)
Accept-Ranges: bytes
Content-Length: 480044
Content-Disposition: inline; filename="voice_3h8d1x7k.wav"
Có header Range thì trả 206 kèm Content-Range: bytes 0-65535/480044.
```

Mã trả về

- 200 Trả audio
- 206 Trả một phần theo Range
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 404 VOICE_NOT_FOUND: không có giọng này

Ưu tiên should, cùng mức với thư viện giọng. Đọc /data/voices/{voice_id}.wav; thẻ <audio> cùng origin tự gửi cookie phiên nên không cần token trên URL. Dùng cho nút nghe thử trong VoicePicker và VoicesPage.

##### ▸ DELETE /api/v1/voices/{voice_id}Xoá một giọng đã lưu; giọng đang được gán chỉ xoá được khi force=true. [Should] cần đăng nhập

Request

```
Query: ?force=false (mặc định) hoặc ?force=true
```

Response

```
Không có body (204).
```

Mã trả về

- 204 Đã xoá
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 403 FORBIDDEN: giọng có sẵn (owner_id NULL) chỉ đọc
- 404 VOICE_NOT_FOUND: không có giọng này hoặc giọng tự thêm của tài khoản khác
- 409 VOICE_IN_USE: force=false mà còn nhân vật gán giọng này, details {"speakers": [{"job_id": "job_7k2m9qxa", "speaker_id": "spk_1"}]}
- 409 JOB_NOT_REVIEWABLE: force=true nhưng có job dùng giọng này đang queued hoặc running, details.job_ids liệt kê job đó

force=true chạy trong một transaction: đặt các nhân vật đó về voice_mode clone và voice_id NULL, đánh dấu tts_stale cho câu của họ (job completed thì outputs_stale=true), xoá dòng voices và file, sau đó phát speaker.updated. Khoá ngoại speakers.voice_id đặt ON DELETE RESTRICT nên mọi lần xoá giọng đều phải qua đường này. Chỉ xoá được giọng của mình; VOICE_IN_USE chỉ xét job của chính người đó.

TTS và task lẻ

##### ▸ POST /api/v1/tts/previewNghe thử một giọng đọc câu tiếng Việt tự nhập bằng một adapter TTS, chạy như một task lẻ trên GPU. [Should] cần đăng nhập

Request

```
{
  "text": "Sao giờ anh mới tới?",
  "voice_id": "voice_3h8d1x7k",
  "seed": 42,
  "adapter": "indextts2_vi"
}
```

Response

```
{
  "task_id": "task_9w3c5h7e",
  "status": "queued",
  "queue_position": 1
}
```

Mã trả về

- 202 Đã nhận: task vào hàng đợi gpu_interactive
- 400 VALIDATION_ERROR: text rỗng hoặc dài hơn 200 ký tự, gửi cả voice_id lẫn job_id, hoặc thiếu cả hai
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 404 VOICE_NOT_FOUND: không có giọng này, hoặc giọng tự thêm của tài khoản khác
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 SPEAKER_NOT_FOUND: không có nhân vật này trong job
- 422 INVALID_OPTIONS: adapter không có trong GET /system/capabilities, có available=false, hoặc có needs_ref_text=true mà giọng theo voice_id chưa có ref_text; details.field là "adapter"
- 429 RATE_LIMITED: quá 30 lần mỗi giờ mỗi tài khoản
- 503 GPU_UNAVAILABLE: worker GPU mất heartbeat quá 30 giây

Dạng thứ hai thay voice_id bằng "job_id": "job_7k2m9qxa", "speaker_id": "spk_0" để nghe mẫu clone của nhân vật (refs/SPK_0.wav). Muốn nghe giọng thư viện thì gửi voice_id. Ô “Thử nghe câu” (tối đa 200 ký tự) ở trang Thông tin nhân vật dùng dạng thứ hai; nhân vật clone_per_line nghe bằng mẫu chung của nhân vật vì câu tự nhập không có đoạn gốc. adapter là tuỳ chọn. Mặc định là options.tts.adapter của job (dạng thứ hai) hoặc adapter TTS mặc định trong configs/pipeline.yaml (dạng thứ nhất). Nhờ vậy nghe thử được cùng một giọng qua nhiều TTS. Câu nghe thử sinh tự do, không ép thời lượng. queue_position bắt đầu từ 1. Frontend hỏi GET /tasks/{task_id} mỗi 2 giây vì preview theo voice_id không gắn job nên không có luồng SSE. Miễn phí, không ghi sổ credit. voice_id phải là giọng có sẵn hoặc của mình, job_id phải là job của mình; task lưu owner_id.

##### ▸ GET /api/v1/tasks/{task_id}Xem trạng thái và kết quả của một task lẻ (retranslate, shorten, synthesize, preview, address_suggest). [Should] cần đăng nhập

Request

Không có body.

Response

```
{
  "task_id": "task_9w3c5h7e",
  "action": "preview",
  "status": "done",
  "job_id": null,
  "segment_id": null,
  "result": {
    "audio_url": "/api/v1/tasks/task_9w3c5h7e/audio",
    "duration": 2.41,
    "adapter": "indextts2_vi"
  },
  "error": null,
  "eta_hint": null,
  "created_at": "2026-10-07T11:30:04Z",
  "finished_at": "2026-10-07T11:30:41Z"
}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 404 TASK_NOT_FOUND: không có task này hoặc task của tài khoản khác

eta_hint khi queued ví dụ "Chờ khâu tts của job_7k2m9qxa xong rồi nạp model, khoảng 30 giây", khi running là "Đang nạp model, khoảng 30 giây". Khi failed, error dùng mã lỗi khâu (ví dụ TTS_FAILED, GPU_OUT_OF_MEMORY), còn mã riêng của adapter nằm ở details.adapter_code. Ví dụ: { "code": "TTS_FAILED", "message": "Adapter f5tts_vi trả về audio rỗng", "details": { "adapter": "f5tts_vi", "adapter_code": "EMPTY_AUDIO" } } result của synthesize ví dụ: { "audio_url": "/api/v1/jobs/job_7k2m9qxa/segments/seg_00012/audio?kind=tts", "duration": 2.61, "adapter": "indextts2_vi" } result của retranslate ví dụ: { "vi": "Sao giờ này anh mới tới?" } result của shorten ví dụ: { "items": [ {"segment_id": "seg_00031", "vi": "Sao giờ mới tới?", "previous_vi": "Sao giờ này anh mới chịu tới đây vậy hả?", "still_too_long": false} ] } result của address_suggest ví dụ: { "version": 1, "cells": 9, "segments_with_addressee": 142 } result.adapter cho biết adapter TTS đã sinh audio. Chỉ chủ task đọc được (tasks.owner_id, kể cả task nghe thử có job_id NULL).

##### ▸ GET /api/v1/tasks/{task_id}/audioPhát file audio do task preview sinh ra. [Should] cần đăng nhập

Request

```
Header tuỳ chọn: Range: bytes=0-65535
```

Response

```
200 OK, không có body JSON.
Content-Type: audio/wav (mono 24 kHz với mọi adapter)
Accept-Ranges: bytes
Content-Length: 115724
Content-Disposition: inline; filename="task_9w3c5h7e.wav"
Có header Range thì trả 206 kèm Content-Range.
```

Mã trả về

- 200 Trả audio
- 206 Trả một phần theo Range
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 404 TASK_NOT_FOUND: không có task này hoặc task của tài khoản khác
- 404 OUTPUT_NOT_FOUND: task chưa done, không phải preview, hoặc file đã quá 24 giờ bị dọn

Preview theo voice_id ghi vào /data/voices/tmp/{task_id}.wav, ví dụ /data/voices/tmp/task_9w3c5h7e.wav. Preview theo job_id và speaker_id ghi vào /data/jobs/{job_id}/tts/tmp/{task_id}.wav. Cả hai tự xoá sau 24 giờ. Adapter ra tần số mẫu khác (mms_tts_vie ra 16 kHz) thì được chuyển về 24 kHz. Audio của task synthesize nghe qua GET /jobs/{job_id}/segments/{seg_id}/audio?kind=tts. Chỉ chủ task đọc được (tasks.owner_id, kể cả task nghe thử có job_id NULL).

Outputs

##### ▸ GET /api/v1/jobs/{job_id}/outputsLiệt kê các file kết quả hiện có của job, gồm các lần mix còn giữ và adapter TTS của từng lần. [Must] cần đăng nhập

Request

Không có body.

Response

```
{
  "job_id": "job_7k2m9qxa",
  "run_no": 2,
  "outputs_stale": false,
  "items": [
    {
      "kind": "video",
      "run_no": 2,
      "tts_adapter": "indextts2_vi",
      "filename": "phim_mau_01_vi.mp4",
      "content_type": "video/mp4",
      "size": 50331221,
      "url": "/api/v1/jobs/job_7k2m9qxa/outputs/video?run_no=2",
      "created_at": "2026-10-07T11:18:52Z"
    },
    {
      "kind": "video",
      "run_no": 1,
      "tts_adapter": "indextts2_vi",
      "filename": "phim_mau_01_vi_r1.mp4",
      "content_type": "video/mp4",
      "size": 50298710,
      "url": "/api/v1/jobs/job_7k2m9qxa/outputs/video?run_no=1",
      "created_at": "2026-10-07T11:06:49Z"
    },
    {
      "kind": "dubbed_audio",
      "run_no": 2,
      "tts_adapter": "indextts2_vi",
      "filename": "phim_mau_01_vi.wav",
      "content_type": "audio/wav",
      "size": 55121516,
      "url": "/api/v1/jobs/job_7k2m9qxa/outputs/dubbed_audio?run_no=2",
      "created_at": "2026-10-07T11:18:40Z"
    },
    {
      "kind": "dubbed_audio",
      "run_no": 1,
      "tts_adapter": "indextts2_vi",
      "filename": "phim_mau_01_vi_r1.wav",
      "content_type": "audio/wav",
      "size": 55121516,
      "url": "/api/v1/jobs/job_7k2m9qxa/outputs/dubbed_audio?run_no=1",
      "created_at": "2026-10-07T11:06:38Z"
    },
    {
      "kind": "vtt",
      "run_no": null,
      "tts_adapter": null,
      "filename": "phim_mau_01_vi.vtt",
      "content_type": "text/vtt",
      "size": null,
      "url": "/api/v1/jobs/job_7k2m9qxa/outputs/vtt",
      "created_at": null
    },
    {
      "kind": "vocals",
      "run_no": null,
      "tts_adapter": null,
      "filename": "phim_mau_01_vocals.wav",
      "content_type": "audio/wav",
      "size": 55121516,
      "url": "/api/v1/jobs/job_7k2m9qxa/outputs/vocals",
      "created_at": "2026-10-07T10:37:40Z"
    },
    {
      "kind": "background",
      "run_no": null,
      "tts_adapter": null,
      "filename": "phim_mau_01_bgm.wav",
      "content_type": "audio/wav",
      "size": 55121516,
      "url": "/api/v1/jobs/job_7k2m9qxa/outputs/background",
      "created_at": "2026-10-07T10:37:40Z"
    },
    {
      "kind": "source",
      "run_no": null,
      "tts_adapter": null,
      "filename": "phim_mau_01.mp4",
      "content_type": "video/mp4",
      "size": 48211967,
      "url": "/api/v1/jobs/job_7k2m9qxa/outputs/source",
      "created_at": "2026-10-07T10:35:02Z"
    },
    {
      "kind": "thumbnail",
      "run_no": null,
      "tts_adapter": null,
      "filename": "phim_mau_01.jpg",
      "content_type": "image/jpeg",
      "size": 48213,
      "url": "/api/v1/jobs/job_7k2m9qxa/outputs/thumbnail",
      "created_at": "2026-10-07T10:35:11Z"
    },
    {
      "kind": "job_json",
      "run_no": null,
      "tts_adapter": null,
      "filename": "phim_mau_01.json",
      "content_type": "application/json",
      "size": null,
      "url": "/api/v1/jobs/job_7k2m9qxa/outputs/job_json",
      "created_at": null
    }
  ]
}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác

Chỉ liệt kê file đã có: source và job_json luôn có, thumbnail sau extract, vocals và background sau separate, vtt khi đã có bản dịch, video và dubbed_audio sau mix. vtt và job_json sinh khi gọi nên size và created_at là null. dubbed_audio là giọng Việt đã trộn nhạc nền, chuẩn hoá độ to -16 LUFS. tts_adapter là adapter TTS đã sinh giọng cho lần mix đó, null với kind không gắn lần mix. outputs_stale=true khi đã sửa câu hoặc nhân vật sau lần mix cuối; trang Xem và tải về hiện “Video chưa có câu bạn vừa sửa” và nút tạo lại video (rerun từ tts với only_stale=true) để ra bản r{run_no + 1}. Chạy lại từ tts với options.tts.adapter khác, ví dụ f5tts_vi, sẽ ra r3 có tts_adapter f5tts_vi. r1 và r2 vẫn còn để chương đánh giá so nhiều TTS trên cùng video; giao diện không có chip chọn bản, trang Xem và tải về chỉ có nút “Tải video MP4” của bản mới nhất. Không còn kind srt và bundle vì web không có nút tải phụ đề hay gói ZIP. Dọn dẹp xoá các output/r{n} cũ và chỉ giữ bản mới nhất, nên cần tải bản so sánh về trước.

##### ▸ GET /api/v1/jobs/{job_id}/outputs/{kind}Tải hoặc phát một file kết quả theo kind: video, dubbed_audio, vtt, vocals, background, source, thumbnail, job_json. [Must] cần đăng nhập

Request

```
Ví dụ: GET /api/v1/jobs/job_7k2m9qxa/outputs/vtt?subtitle=both
Query tuỳ chọn:
- run_no: lần mix cần lấy (video, dubbed_audio), mặc định bản mới nhất; chỉ script đánh giá dùng
- subtitle=vi|source|both: phụ đề tiếng Việt, câu gốc hoặc song ngữ (vtt), mặc định vi
Header tuỳ chọn: Range (video và audio)
```

Response

```
Ví dụ kind=vtt (200):
Content-Type: text/vtt; charset=utf-8
Content-Disposition: inline; filename="phim_mau_01_vi.vtt"

WEBVTT

11
00:01:23.420 --> 00:01:26.100
你怎么现在才来？
Sao giờ anh mới tới?

12
00:01:26.400 --> 00:01:28.950
路上堵车了，对不起。
Đường kẹt xe quá, xin lỗi nhé.

Ví dụ kind=video (200 hoặc 206): Content-Type: video/mp4, Accept-Ranges: bytes, Content-Length: 50331221, Content-Disposition: attachment; filename="phim_mau_01_vi.mp4". Các kind khác trả đúng MIME: audio/wav, image/jpeg, application/json.
```

Mã trả về

- 200 Trả file
- 206 Trả một phần theo Range
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 404 JOB_NOT_FOUND: không có job này hoặc job thuộc tài khoản khác
- 404 OUTPUT_NOT_FOUND: file chưa được tạo, hoặc run_no không tồn tại hay đã bị dọn
- 404 INVALID_OUTPUT_KIND: kind không thuộc danh sách

vtt sinh động từ CSDL bằng render_subtitles mỗi lần gọi, đánh số 1..N theo start (trong ví dụ seg_00012 và seg_00013 mang số 11 và 12) và bỏ qua run_no; trình phát ở trang Xem và tải về dùng vtt cho phụ đề trên video, nên câu vừa sửa hiện ngay trên phụ đề dù video chưa tạo lại. Tên đẹp như phim_mau_01_vi.mp4 chỉ nằm ở Content-Disposition (file trên đĩa vẫn là output/r2/dubbed.mp4). Bản cũ mang hậu tố lần mix, ví dụ phim_mau_01_vi_r1.mp4. Thẻ <video>, <audio>, <track> vẫn phát được với header này. Không có kind srt và bundle (gọi thì 404 INVALID_OUTPUT_KIND). Track Âm thanh nền trên dòng thời gian của trang Duyệt phụ đề phát kind=background (F70). Kind job_json chỉ dùng qua API (F44); giao diện người dùng không có nút tải job.json.

System

##### ▸ GET /api/v1/health/liveKiểm tra tiến trình API còn sống, dùng cho Docker healthcheck. [Must] công khai

Request

Không có body.

Response

```
{
  "status": "ok"
}
```

Mã trả về

- 200 Tiến trình còn sống (luôn 200, không kiểm tra PostgreSQL hay Redis)

Không chạm PostgreSQL hay Redis để container api không bị khởi động lại khi lỗi nằm ở thành phần khác. Healthcheck của container api trong docker-compose.yml gọi endpoint này.

##### ▸ GET /api/v1/healthKiểm tra PostgreSQL, Redis, worker và dung lượng đĩa để frontend hiện thanh cảnh báo. [Must] công khai

Request

Không có body.

Response

```
{
  "status": "ok",
  "checks": {
    "database": "ok",
    "redis": "ok",
    "gpu_worker": "ok",
    "cpu_worker": "ok",
    "disk": "ok"
  },
  "gpu_last_heartbeat": "2026-10-07T10:58:20Z",
  "time": "2026-10-07T10:58:25Z"
}
```

Mã trả về

- 200 status ok: mọi thành phần hoạt động
- 200 status degraded: worker GPU hoặc CPU mất heartbeat quá 30 giây (checks ghi offline), hoặc ổ /data còn dưới 50 GB (checks.disk là low); web vẫn xem được kết quả cũ
- 503 status down: không kết nối được PostgreSQL hoặc Redis (body cùng dạng, checks ghi error)

Worker ghi heartbeat vào Redis mỗi 10 giây, quá 30 giây coi là offline. API đo chỗ trống của /data bằng shutil.disk_usage. Frontend gọi mỗi 15 giây và hiện thanh cảnh báo khi status khác ok; thanh cảnh báo thuộc web MVP (GĐ1). Endpoint mở công khai nên không trả đường dẫn, phiên bản hay thông tin job.

##### ▸ GET /api/v1/system/statusXem GPU, hàng đợi job, worker, adapter và model đang dùng, dung lượng đĩa cho trang Hệ thống. [Should] chỉ quản trị viên

Request

Không có body.

Response

```
{
  "version": "1.0.0",
  "profile": "gpu12",
  "gpu": {
    "name": "NVIDIA GeForce RTX 3060",
    "memory_total_mb": 12288,
    "memory_used_mb": 7840,
    "utilization_percent": 87,
    "online": true,
    "last_heartbeat": "2026-10-07T10:58:20Z",
    "current_job_id": "job_7k2m9qxa",
    "current_stage": "tts",
    "current_adapter": "indextts2_vi"
  },
  "cpu_worker": {
    "online": true,
    "last_heartbeat": "2026-10-07T10:58:18Z"
  },
  "queue": {
    "items": [
      {
        "job_id": "job_7k2m9qxa",
        "title": "phim_mau_01",
        "owner_id": "usr_4k8m2q7x",
        "owner_name": "Minh Anh",
        "status": "running",
        "current_stage": "tts",
        "position": 1
      },
      {
        "job_id": "job_2c8v5n1d",
        "title": "clip_en_03",
        "owner_id": "usr_6h3j8k1m",
        "owner_name": "Lê Thu Hà",
        "status": "queued",
        "current_stage": null,
        "position": 2
      }
    ],
    "tasks_queued": 1
  },
  "models": {
    "separate": {
      "adapter": "demucs",
      "model": "htdemucs"
    },
    "asr": {
      "adapter": "faster_whisper",
      "model": "large-v3 int8_float16 batch 8, căn mốc bằng whisperx_align"
    },
    "diarize": {
      "adapter": "pyannote",
      "model": "pyannote/speaker-diarization-3.1"
    },
    "translate": {
      "adapter": "qwen25_hf",
      "model": "Qwen2.5-7B-Instruct bitsandbytes NF4"
    },
    "tts": {
      "adapter": "indextts2_vi",
      "model": "dinhthuan/index-tts-2-vietnamese"
    },
    "mix": {
      "adapter": "ffmpeg_mix",
      "model": null
    }
  },
  "storage": {
    "data_dir": "/data",
    "free_gb": 182.4
  },
  "time": "2026-10-07T10:58:25Z"
}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 403 FORBIDDEN: có phiên nhưng không phải quản trị viên

Container API không cần GPU: worker GPU đọc pynvml và ghi trạng thái vào Redis mỗi 10 giây. models là adapter mặc định của từng khâu theo configs/pipeline.yaml và profile đang chạy. Job có thể chọn adapter TTS và adapter dịch khác qua options, nên gpu.current_adapter cho biết adapter thật sự đang chạy. Cổng kiểm tra sau bản fine-tune thử thất bại thì tts vẫn dùng adapter indextts2_vi; qua cổng thì ở GĐ3 cấu hình đổi sang checkpoint indextts25_vi tốt nhất. queue.items chỉ gồm job queued và running, position theo created_at và job đứng đầu là job đang được đẩy khâu GPU. Trang Hệ thống tự làm mới mỗi 5 giây. Chỉ quản trị viên (admin_session hoặc X-API-Key); trang /admin/system dùng endpoint này. Hàng chờ có owner_id và owner_name của chủ video. Không có mục đối soát credit trên trang Hệ thống; job đối soát chạy nền vẫn ghi log nếu lệch. Khu người dùng không hiện trạng thái hệ thống (F39).

##### ▸ GET /api/v1/system/capabilitiesCho frontend biết ngôn ngữ nguồn, adapter TTS và adapter dịch đang có, mức điều khiển thời lượng của từng adapter và giới hạn đầu vào. [Must] cần đăng nhập

Request

Không có body.

Response

```
{
  "source_langs": [
    "auto",
    "en",
    "zh"
  ],
  "tts": {
    "engine": "indextts2_vi",
    "duration_modes": [
      1,
      2
    ],
    "duration_factor_range": [
      0.5,
      2.0
    ]
  },
  "adapters": {
    "tts": [
      {
        "name": "indextts2_vi",
        "default": true,
        "clone": true,
        "needs_ref_text": false,
        "duration_modes": [
          1,
          2
        ],
        "duration_factor_range": [
          0.5,
          2.0
        ],
        "languages": [
          "vi"
        ],
        "available": true
      },
      {
        "name": "f5tts_vi",
        "default": false,
        "clone": true,
        "needs_ref_text": true,
        "duration_modes": [
          1,
          2
        ],
        "duration_factor_range": [
          0.5,
          2.0
        ],
        "languages": [
          "vi"
        ],
        "available": true
      },
      {
        "name": "vixtts",
        "default": false,
        "clone": true,
        "needs_ref_text": false,
        "duration_modes": [
          1
        ],
        "duration_factor_range": [
          0.8,
          1.25
        ],
        "languages": [
          "vi"
        ],
        "available": false
      },
      {
        "name": "indextts25_base",
        "default": false,
        "clone": true,
        "needs_ref_text": false,
        "duration_modes": [
          1,
          2
        ],
        "duration_factor_range": [
          0.5,
          2.0
        ],
        "languages": [
          "zh",
          "en"
        ],
        "available": true
      },
      {
        "name": "mms_tts_vie",
        "default": false,
        "clone": false,
        "needs_ref_text": false,
        "duration_modes": [
          1
        ],
        "duration_factor_range": [
          0.8,
          1.25
        ],
        "languages": [
          "vi"
        ],
        "available": false
      }
    ],
    "translate": [
      {
        "name": "qwen25_hf",
        "default": true,
        "languages": [
          "en",
          "zh"
        ],
        "uses_context": true,
        "respects_max_chars": true,
        "available": true
      },
      {
        "name": "qwen25_gguf",
        "default": false,
        "languages": [
          "en",
          "zh"
        ],
        "uses_context": true,
        "respects_max_chars": true,
        "available": true
      },
      {
        "name": "nllb200",
        "default": false,
        "languages": [
          "en",
          "zh"
        ],
        "uses_context": false,
        "respects_max_chars": false,
        "available": false
      }
    ]
  },
  "billing": {
    "credits_per_minute": 1,
    "signup_bonus": 10,
    "rounding": "ceil_minute",
    "extra_version": "same_as_new",
    "rerun_edited": "free",
    "credit_expiry": "none"
  },
  "diarize": true,
  "limits": {
    "max_upload_mb": 500,
    "max_media_duration": 600,
    "max_active_jobs": 5,
    "max_active_jobs_per_user": 2,
    "voice_sample_seconds": [5, 15],
    "preview_max_chars": 200
  }
}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key

adapters lấy từ registry (dubcore.core.registry.list_specs). Worker GPU khi khởi động gọi list_specs, kiểm tra python của venv từng adapter có tồn tại và import được (selfcheck), rồi ghi kết quả vào Redis; API đọc từ đó. Worker chưa từng chạy thì API tự gọi list_specs trong venv core (module adapter không import torch) và đặt available=false. Adapter chưa cài venv thì available=false. Cấp gốc: tts.engine là adapter TTS mặc định trong configs/pipeline.yaml; duration_modes và duration_factor_range ở cấp gốc là của adapter đó. Ở từng adapter, duration_modes có 1 khi adapter có núm tốc độ (regenerate), có 2 khi có điều khiển gốc (IndexTTS ép dừng, F5-TTS đặt tổng thời lượng), có 3 chỉ ở indextts25_vi khi checkpoint có embedding thời lượng (có sau khi fine-tune bản chính ở GĐ2). duration_factor_range đổi từ speed_range trong capabilities của adapter theo duration_factor = 1 / speed (lớn hơn 1 là dài hơn); adapter không có núm tốc độ thì null. indextts25_vi chỉ xuất hiện khi checkpoint đầu tiên được đăng ký (trong GĐ2). Số của vixtts và mms_tts_vie là giá trị tạm, chốt khi có bảng baseline cuối GĐ1. Khi rerun từ tts bằng script, chỉ chọn adapter có available=true và languages chứa vi; adapter có default=true là mặc định. Adapter có needs_ref_text=true chỉ dùng được khi mọi nhân vật ở voice_mode clone. POST /jobs và rerun trả 422 INVALID_OPTIONS khi options.tts.adapter hoặc options.translation.adapter không có trong danh sách hoặc có available=false, hay khi options.tts.duration_mode không thuộc duration_modes của adapter đã chọn. Vẫn mở cho mọi người dùng đã đăng nhập vì trang Tải lên và xử lý đọc ngôn ngữ nguồn và giới hạn file. billing là cài đặt giá hiện hành (extra_version, rerun_edited, credit_expiry như GET /admin/billing/settings), dùng để giải thích cách tính credit trên trang Credit.

##### ▸ POST /api/v1/system/cleanupDọn file trung gian của job cũ để giải phóng đĩa; tuỳ chọn lưu trữ job để dọn sâu hơn. [Could] chỉ quản trị viên

Request

```
{
  "older_than_days": 30,
  "dry_run": true,
  "archive": false
}
```

Response

```
{
  "dry_run": true,
  "older_than_days": 30,
  "archive": false,
  "jobs": 12,
  "archived_jobs": 0,
  "freed_bytes": 8123456789
}
```

Mã trả về

- 200 Thành công (dry_run=true chỉ tính, không xoá)
- 400 VALIDATION_ERROR: older_than_days nhỏ hơn 1 hoặc archive không phải boolean
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 403 FORBIDDEN: có phiên nhưng không phải quản trị viên

Trang Hệ thống cho chọn 14, 30 (khuyên dùng) hoặc 60 ngày, nút “Chạy thử” gửi dry_run=true, “Dọn sâu” ứng với archive=true. API dọn đồng bộ ngay trong tiến trình vì chỉ xoá file, không qua worker. Chỉ xét job completed, failed hoặc cancelled có updated_at cũ hơn older_than_days, bỏ qua job mẫu. archive=false (mặc định) chỉ xoá audio/source_44k.wav, tts/tmp/, mix/ và các output/r{n} cũ (giữ bản mới nhất); stems, tts, refs được giữ nên vẫn sửa và chạy lại được. archive=true xoá thêm stems/, tts/ và refs/ của các job đó rồi đặt archived=true. Job đã lưu trữ chỉ còn xem và tải output còn lại; mọi thao tác sửa hay chạy lại trả 409 JOB_ARCHIVED. archived_jobs là số job vừa được lưu trữ. Không đụng /data/voices, /data/eval/mos, /data/eval/bench và /data/eval/runs. Dọn output cũ làm mất các bản so sánh nhiều TTS (r1, r2...), nên cần tải về trước. Chỉ quản trị viên, áp cho job của mọi người dùng; sổ credit không bị đụng tới. Mỗi lần dọn thật (dry_run false) ghi một dòng system.cleanup vào admin_audit_log.

Eval MOS

##### ▸ GET /api/v1/eval/mos/setsLiệt kê các bộ khảo sát MOS (đang mở hoặc đã đóng) đã tạo bằng script. [Should] chỉ quản trị viên

Request

```
Không có body.
```

Response

```
{
  "items": [
    {
      "id": "set_4m8q2x7c",
      "name": "Bộ chính v1",
      "status": "open",
      "main": true,
      "systems": ["human_ref", "indextts2_vi_m2", "indextts25_vi_m2", "indextts25_vi_m3", "f5tts_vi_m2", "mms_tts_vie_m1"],
      "sentences": 30,
      "items": 180,
      "items_per_session": 30,
      "raters": 14,
      "ratings": 420,
      "min_raters": 20,
      "target_raters": 24,
      "link": "/eval/set_4m8q2x7c",
      "created_at": "2026-10-02T03:00:00Z",
      "closed_at": null
    },
    {
      "id": "set_9d2k5p1w",
      "name": "Bộ thử nghiệm",
      "status": "closed",
      "main": false,
      "systems": ["indextts2_vi_m2", "f5tts_vi_m2", "mms_tts_vie_m1"],
      "sentences": 10,
      "items": 30,
      "items_per_session": 10,
      "raters": 3,
      "ratings": 30,
      "min_raters": null,
      "target_raters": null,
      "link": "/eval/set_9d2k5p1w",
      "created_at": "2026-09-28T03:00:00Z",
      "closed_at": "2026-10-01T10:00:00Z"
    }
  ]
}
```

Mã trả về

- 200 Thành công; chưa có bộ nào thì items rỗng
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 403 FORBIDDEN: có phiên nhưng không phải quản trị viên

Bộ khảo sát tạo bằng script python -m app.eval.build_mos_set: lấy audio của các hệ thống TTS do dubcore.bench sinh trong /data/eval/runs/{run_id}/, lấy human_ref từ bản thu trong /data/eval/bench/{suite}/, chuẩn hoá cùng độ to -16 LUFS, chép sang /data/eval/mos/{set_id}/ và sinh mi_ ngẫu nhiên. Web không có API tạo bộ; mở hoặc đóng bộ bằng python -m app.eval.close_set {set_id} (hoặc --reopen). Bộ đóng không nhận người nghe mới (không có link để chia sẻ), phiên đang làm vẫn nộp tiếp được. Khoá hệ thống có dạng <adapter>_m<mức>. Bộ chính v1 gồm đúng 6 hệ thống trên: 30 câu thoại × 6 hệ thống = 180 bài, chia theo hình vuông Latin nên mỗi phiên nghe 30 bài, mỗi câu một lần và mỗi hệ thống 5 bài; mms_tts_vie_m1 là mốc thấp. indextts25_vi_m1 và vixtts_m1 không nằm trong bộ chính, chỉ dùng để so A/B. Bộ thử nghiệm (10 câu × 3 hệ thống, 3 người) dùng để thử trang khảo sát, không đưa vào báo cáo. min_raters và target_raters là mức tối thiểu 20 và mục tiêu 24 người cho trang /admin/eval hiện tiến độ (“Cần thêm 6 người để đủ mức tối thiểu 20 người”). Chỉ quản trị viên; các endpoint chấm điểm vẫn công khai.

##### ▸ POST /api/v1/eval/mos/sessionsTạo phiên chấm cho một người nghe và nhận 30 bài nghe đã xáo trộn cùng mã lượt trả lời. [Should] công khai

Request

```
{
  "set_id": "set_4m8q2x7c",
  "rater_name": "Hội đồng 1"
}

rater_name là biệt danh, không bắt buộc, tối đa 40 ký tự.
```

Response

```
201 Created, Location: /api/v1/eval/mos/sessions/mos_5q8w2e3r
{
  "session_id": "mos_5q8w2e3r",
  "response_code": "5Q8W-2E3R",
  "set_id": "set_4m8q2x7c",
  "criteria": [
    {"key": "naturalness", "label": "Giọng nghe có tự nhiên không?", "min": 1, "max": 5},
    {"key": "similarity", "label": "Giọng có giống giọng gốc của nhân vật không?", "min": 1, "max": 5},
    {"key": "sync", "label": "Lời nói có khớp với khẩu hình và thời gian không?", "min": 1, "max": 5, "only_with_video": true}
  ],
  "items": [
    {
      "item_id": "mi_q7w2k9ze",
      "audio_url": "/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=mos_5q8w2e3r",
      "reference_url": "/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=mos_5q8w2e3r&kind=reference",
      "video_url": "/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=mos_5q8w2e3r&kind=video",
      "text_vi": "Sao giờ anh mới tới?"
    },
    {
      "item_id": "mi_3v8n1c6x",
      "audio_url": "/api/v1/eval/mos/items/mi_3v8n1c6x/audio?session=mos_5q8w2e3r",
      "reference_url": "/api/v1/eval/mos/items/mi_3v8n1c6x/audio?session=mos_5q8w2e3r&kind=reference",
      "video_url": null,
      "text_vi": "Đường kẹt xe quá, xin lỗi nhé."
    }
  ],
  "total": 30,
  "rated_item_ids": []
}
```

Mã trả về

- 201 Đã tạo phiên
- 400 VALIDATION_ERROR: thiếu set_id, set_id không tồn tại hoặc rater_name dài hơn 40 ký tự
- 409 MOS_SET_CLOSED: bộ đã đóng, không nhận người nghe mới

Mỗi phiên nhận 30 bài theo hình vuông Latin (mỗi câu một lần, mỗi hệ thống 5 bài) với thứ tự xáo riêng, lưu ở mos_sessions.item_order. Response không lộ tên hệ thống. Ví dụ rút gọn còn 2 trong 30 bài; video_url null khi bài không kèm video, khi đó trang không hỏi câu “khớp khẩu hình” và sync gửi null. Frontend lưu session_id vào localStorage để quay lại trên cùng máy. response_code hiện ở cuối khảo sát (“Mã lượt trả lời của bạn”); người nghe muốn rút lại câu trả lời thì gửi mã này cho người chia sẻ link, quản trị viên xoá bằng DELETE /api/v1/admin/eval/mos/responses/{response_code}. Chỉ lưu biệt danh, không lưu tên thật hay email.

##### ▸ GET /api/v1/eval/mos/sessions/{session_id}Mở lại một phiên chấm để biết bài nào đã chấm và làm tiếp. [Should] công khai

Request

```
Không có body.
```

Response

```
{
  "session_id": "mos_5q8w2e3r",
  "response_code": "5Q8W-2E3R",
  "set_id": "set_4m8q2x7c",
  "rater_name": "Hội đồng 1",
  "criteria": [
    {"key": "naturalness", "label": "Giọng nghe có tự nhiên không?", "min": 1, "max": 5},
    {"key": "similarity", "label": "Giọng có giống giọng gốc của nhân vật không?", "min": 1, "max": 5},
    {"key": "sync", "label": "Lời nói có khớp với khẩu hình và thời gian không?", "min": 1, "max": 5, "only_with_video": true}
  ],
  "items": [
    {
      "item_id": "mi_q7w2k9ze",
      "audio_url": "/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=mos_5q8w2e3r",
      "reference_url": "/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=mos_5q8w2e3r&kind=reference",
      "video_url": "/api/v1/eval/mos/items/mi_q7w2k9ze/audio?session=mos_5q8w2e3r&kind=video",
      "text_vi": "Sao giờ anh mới tới?"
    },
    {
      "item_id": "mi_3v8n1c6x",
      "audio_url": "/api/v1/eval/mos/items/mi_3v8n1c6x/audio?session=mos_5q8w2e3r",
      "reference_url": "/api/v1/eval/mos/items/mi_3v8n1c6x/audio?session=mos_5q8w2e3r&kind=reference",
      "video_url": null,
      "text_vi": "Đường kẹt xe quá, xin lỗi nhé."
    }
  ],
  "total": 30,
  "rated_item_ids": [
    "mi_q7w2k9ze"
  ]
}
```

Mã trả về

- 200 Thành công, kể cả khi bộ đã đóng
- 404 MOS_SESSION_NOT_FOUND: không có phiên này hoặc phiên đã bị xoá theo mã lượt trả lời

Trang chấm gọi khi tải lại hoặc mở lại link, hiện “Bạn đang làm dở” và nhảy tới bài đầu tiên chưa có trong rated_item_ids. Không trả lại điểm đã chấm để người nghe không bị ảnh hưởng khi nghe lại. Nhận 404 thì trang báo “Không tìm thấy phần bạn làm dở” và cho bắt đầu lại từ câu 1.

##### ▸ POST /api/v1/eval/mos/sessions/{session_id}/ratingsNộp điểm cho một hoặc nhiều bài nghe trong phiên. [Should] công khai

Request

```
{
  "ratings": [
    {
      "item_id": "mi_q7w2k9ze",
      "naturalness": 4,
      "similarity": 3,
      "sync": 4,
      "comment": "Cuối câu hơi nhanh"
    },
    {
      "item_id": "mi_3v8n1c6x",
      "naturalness": 3,
      "similarity": 3,
      "sync": null,
      "comment": null
    }
  ]
}
```

Response

```
{
  "session_id": "mos_5q8w2e3r",
  "saved": 2,
  "rated": 2,
  "remaining": 28
}
```

Mã trả về

- 200 Đã lưu
- 400 VALIDATION_ERROR: điểm ngoài 1 đến 5, item_id không thuộc phiên, sync khác null ở bài không có video hoặc thiếu sync ở bài có video, comment dài hơn 500 ký tự
- 404 MOS_SESSION_NOT_FOUND: không có phiên này hoặc đã bị xoá

Ghi theo khoá (session_id, item_id) nên nộp lại sẽ ghi đè, an toàn khi mạng chập chờn; frontend nộp ngay khi bấm “Câu tiếp”. sync là null khi bài không có đoạn phim (video_url null). comment là nhận xét tuỳ chọn, tối đa 500 ký tự. Bộ đã đóng vẫn nhận điểm của phiên đã tạo trước đó.

##### ▸ GET /api/v1/eval/mos/items/{item_id}/audioPhát audio bài nghe, mẫu tham chiếu hoặc clip video trong phạm vi một phiên chấm. [Should] công khai

Request

```
Query: ?session=mos_5q8w2e3r&kind=sample
kind: sample (mặc định, bài cần chấm), reference (câu gốc để so độ giống giọng), video (clip có giọng Việt để chấm sync)
Header tuỳ chọn: Range
```

Response

```
200 OK, không có body JSON.
Content-Type: audio/wav (kind=video là video/mp4)
Accept-Ranges: bytes
Cache-Control: private, max-age=3600
Content-Disposition: inline; filename="mi_q7w2k9ze.wav"
Có header Range thì trả 206 kèm Content-Range.
```

Mã trả về

- 200 Trả file
- 206 Trả một phần theo Range
- 400 VALIDATION_ERROR: thiếu session hoặc kind sai giá trị
- 404 MOS_SESSION_NOT_FOUND: không có phiên này
- 404 OUTPUT_NOT_FOUND: bài không thuộc phiên hoặc không có file cho kind này

Header và tên file không chứa tên hệ thống để giữ chấm mù. File đọc từ /data/eval/mos/{set_id}/, đã chuẩn hoá cùng độ to -16 LUFS nên độ to không làm lệch điểm. File không phụ thuộc job nên xoá job không ảnh hưởng MOS.

##### ▸ GET /api/v1/eval/mos/resultsTổng hợp điểm MOS theo từng hệ thống của một bộ, kèm khoảng tin cậy 95%. [Should] chỉ quản trị viên

Request

```
Query: ?set_id=set_4m8q2x7c&format=json
format=csv để tải bảng đưa vào báo cáo
```

Response

```
{
  "set_id": "set_4m8q2x7c",
  "status": "open",
  "raters": 14,
  "ratings": 420,
  "min_raters": 20,
  "enough_raters": false,
  "systems": [
    {
      "system": "human_ref",
      "n": 70,
      "naturalness": {"mean": 4.52, "ci95": 0.14},
      "similarity": null,
      "sync": null
    },
    {
      "system": "indextts2_vi_m2",
      "n": 70,
      "naturalness": {"mean": 3.61, "ci95": 0.19},
      "similarity": {"mean": 3.48, "ci95": 0.21},
      "sync": {"mean": 3.72, "ci95": 0.24}
    },
    {
      "system": "indextts25_vi_m2",
      "n": 70,
      "naturalness": {"mean": 3.84, "ci95": 0.18},
      "similarity": {"mean": 3.66, "ci95": 0.20},
      "sync": {"mean": 3.79, "ci95": 0.23}
    },
    {
      "system": "indextts25_vi_m3",
      "n": 70,
      "naturalness": {"mean": 3.79, "ci95": 0.19},
      "similarity": {"mean": 3.63, "ci95": 0.21},
      "sync": {"mean": 3.95, "ci95": 0.22}
    },
    {
      "system": "f5tts_vi_m2",
      "n": 70,
      "naturalness": {"mean": 3.52, "ci95": 0.20},
      "similarity": {"mean": 3.41, "ci95": 0.22},
      "sync": {"mean": 3.88, "ci95": 0.23}
    },
    {
      "system": "mms_tts_vie_m1",
      "n": 70,
      "naturalness": {"mean": 2.86, "ci95": 0.21},
      "similarity": {"mean": 1.62, "ci95": 0.17},
      "sync": null
    }
  ]
}
```

Mã trả về

- 200 Thành công (format=csv trả text/csv; charset=utf-8 với Content-Disposition: attachment; filename="mos_set_4m8q2x7c.csv")
- 400 VALIDATION_ERROR: thiếu set_id, set_id không tồn tại hoặc format sai
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 403 FORBIDDEN: có phiên nhưng không phải quản trị viên

ci95 = 1.96 × độ lệch chuẩn / căn bậc hai của n, n là số phiếu của hệ thống. Mỗi phiên là một người nghe, ratings đếm số bài đã chấm (14 người × 30 bài = 420, mỗi hệ thống n = 14 × 5 = 70). similarity của human_ref là null vì người đọc khác người trong phim (trang ghi “Không tính”); sync là null với hệ thống có đoạn nghe không kèm video (human_ref, mms_tts_vie_m1; trang ghi “Không đo”). enough_raters=false khi raters nhỏ hơn min_raters, trang ghi kết quả chỉ để tham khảo; hai khoảng ci95 chồng nhau thì trang ghi “chưa đủ chắc” thay vì xếp hơn kém. Số trong ví dụ chỉ để minh hoạ, chưa phải kết quả đo. format=csv có một dòng mỗi hệ thống với cột system,n,naturalness_mean,naturalness_ci95,similarity_mean,similarity_ci95,sync_mean,sync_ci95, ô null để trống; ghép với python -m dubcore.bench report theo khoá <adapter>_m<mức>. Chỉ quản trị viên; xem và tải CSV ở /admin/eval.

##### ▸ DELETE /api/v1/admin/eval/mos/responses/{response_code}Xoá một lượt trả lời khảo sát theo mã người nghe gửi (ví dụ 5Q8W-2E3R). [Should] chỉ quản trị viên

Request

```
Ví dụ: DELETE /api/v1/admin/eval/mos/responses/5Q8W-2E3R
Mã không phân biệt hoa thường, nhận cả dạng không có gạch nối (5Q8W2E3R).
```

Response

```
204 No Content, không có body.
```

Mã trả về

- 204 Đã xoá phiên mos_5q8w2e3r cùng mọi điểm và nhận xét của phiên
- 400 VALIDATION_ERROR: mã không đúng dạng 4 ký tự, gạch nối, 4 ký tự
- 401 UNAUTHORIZED: chưa đăng nhập hoặc sai X-API-Key
- 403 FORBIDDEN: có phiên nhưng không phải quản trị viên
- 404 MOS_SESSION_NOT_FOUND: không có lượt trả lời ứng với mã, hoặc đã xoá

response_code là 8 ký tự sau mos_ viết hoa, nên API đổi 5Q8W-2E3R thành mos_5q8w2e3r rồi xoá dòng mos_sessions trong một transaction (mos_ratings xoá theo CASCADE) và ghi admin_audit_log action mos.response_delete chỉ với mã và số điểm đã xoá. Kết quả và CSV tính lại ngay ở lần gọi sau. Người nghe mở lại link trên máy cũ thì thấy “Không tìm thấy phần bạn làm dở”. Script python -m app.eval.delete_session <session_id> vẫn dùng được khi không có web.

Tài khoản

##### ▸ POST /api/v1/auth/registerTạo tài khoản user bằng email, tặng credit theo cài đặt rồi đăng nhập luôn. [Must] công khai

Request

```
{"email": "minhanh@example.com", "password": "matkhau-cua-minh-anh", "display_name": "Minh Anh", "accept_terms": true}
```

Response

```
201 Created, Set-Cookie: session=...; HttpOnly; SameSite=Lax; Max-Age=604800
{"id": "usr_4k8m2q7x", "email": "minhanh@example.com", "display_name": "Minh Anh", "role": "user", "status": "active", "credits": {"balance": 10, "held": 0, "low_balance": false}, "created_at": "2026-10-01T02:14:09Z"}
```

Mã trả về

- 201 Đã tạo, cộng credit tặng và đặt cookie session
- 400 VALIDATION_ERROR: thiếu trường, email sai định dạng, display_name rỗng hoặc dài hơn 60 ký tự, accept_terms khác true
- 409 EMAIL_TAKEN: email đã có tài khoản, không phân biệt hoa thường
- 422 WEAK_PASSWORD: dưới 8 hoặc trên 128 ký tự, hoặc trùng email
- 429 RATE_LIMITED: quá 5 lần mỗi giờ từ một IP

Một transaction: tạo users (role user), gọi CreditService.grant_signup với số credit tặng theo signup_bonus của cài đặt giá (0 đến 500, mặc định 10) với khoá signup:usr_... nên không tặng hai lần, rồi cấp cookie. Không tạo được role admin. Cookie tạo khi đăng ký là cookie phiên như remember_me=false. accept_terms ứng với ô “Tôi đồng ý với điều khoản sử dụng”. Khi bật F57, bước tặng chuyển sang lúc xác minh email.

##### ▸ POST /api/v1/auth/password-reset/requestGửi thư đặt lại mật khẩu. [Should] công khai

Request

```
{"email": "minhanh@example.com"}
```

Response

```
202 Accepted
{"message": "Nếu email này có tài khoản, bạn sẽ nhận được thư trong vài phút."}
```

Mã trả về

- 202 Luôn cùng một câu dù email có tài khoản hay không
- 400 VALIDATION_ERROR
- 429 RATE_LIMITED: quá 3 lần mỗi giờ cho một email

F58, Should, GĐ3. Token ngẫu nhiên lưu dạng băm trong auth_tokens (purpose reset), link dùng được 30 phút, dùng một lần; gửi lại thì token cũ hết hiệu lực (“Đã gửi lại một link mới. Link cũ không còn dùng được.”); liên kết mở /login?reset=<token>. Email của tài khoản admin vẫn nhận cùng câu trả lời nhưng không có thư: mật khẩu quản trị chỉ đặt lại bằng script do trưởng nhóm chạy.

##### ▸ POST /api/v1/auth/password-reset/confirmĐặt mật khẩu mới bằng token trong thư. [Should] công khai

Request

```
{"token": "...", "new_password": "..."}
```

Response

```
204 No Content
```

Mã trả về

- 204 Đã đặt, mọi phiên cũ bị thu hồi
- 400 VALIDATION_ERROR
- 410 TOKEN_INVALID: token sai, đã dùng hoặc hết hạn
- 422 WEAK_PASSWORD

Tăng session_version; không tự đăng nhập, người dùng đăng nhập lại.

##### ▸ POST /api/v1/auth/verify-emailXác minh email bằng token trong thư và cộng credit tặng. [Could] công khai

Request

```
{"token": "..."}
```

Response

```
200 OK
{"email_verified": true, "credits": {"balance": 10, "held": 0}}
```

Mã trả về

- 200 Đã xác minh
- 400 VALIDATION_ERROR
- 410 TOKEN_INVALID: token sai, đã dùng hoặc quá 24 giờ

Chỉ có khi bật F57. Tặng credit qua CreditService với khoá signup:usr_... nên bấm lại không cộng thêm.

##### ▸ POST /api/v1/auth/verify-email/resendGửi lại thư xác minh. [Could] cần đăng nhập

Request

```
Không có body.
```

Response

```
204 No Content
```

Mã trả về

- 204 Đã gửi, hoặc email đã xác minh từ trước
- 401 UNAUTHORIZED
- 429 RATE_LIMITED: quá 3 lần mỗi giờ

Token cũ hết hiệu lực khi gửi token mới.

Credit

##### ▸ GET /api/v1/credits/balanceSố dư khả dụng và số đang giữ tạm. [Must] cần đăng nhập

Request

```
Không có body.
```

Response

```
{"balance": 12, "held": 5, "minutes_available": 12, "credits_per_minute": 1, "low_balance": false, "low_balance_threshold": 5}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED

balance đọc từ users.balance (đã trừ phần giữ), held là tổng credit_holds đang held. Chip trên thanh trên cùng dùng endpoint này và sự kiện credit.updated.

##### ▸ GET /api/v1/credits/ledgerLịch sử credit có phân trang và lọc Nạp, Sử dụng, Hoàn. [Must] cần đăng nhập

Request

```
Query: ?category=refund&from=2026-10-01&to=2026-10-08&page=1&page_size=20. category nhận topup, usage, refund, adjustment; bỏ trống là Tất cả.
```

Response

```
{"items": [{"id": "led_6c7d8e9f", "category": "refund", "type": "release", "amount": 5, "balance_after": 35, "hold_status": null, "description": "Hoàn credit “Trailer mới” gặp sự cố", "job": {"id": "job_5r8t2w6y", "title": "Trailer mới", "run_no": 1}, "order_id": null, "reason": null, "created_at": "2026-10-06T03:19:00Z"}], "page": 1, "page_size": 20, "total": 3}
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR: category lạ, from sau to, page_size lớn hơn 100
- 401 UNAUTHORIZED

Ánh xạ: topup gồm signup_bonus và purchase; usage là dòng hold kèm hold_status held, charged hoặc released; refund là release; adjustment gồm adjust và purchase_reversal. Dòng charge (amount 0) không hiện riêng mà đổi hold_status của dòng hold. Minh Anh có 14 dòng (lọc refund còn 3), dòng mới nhất balance_after 12: tặng 10, mua Gói Dùng thử 30, đã trừ 23 (Tập 2 cắt 5, Phim mẫu 01 ba bản 18), đang giữ 5 (Phỏng vấn tiếng Anh 3, Clip tiếng Anh 03 2). Sắp theo seq giảm dần.

##### ▸ GET /api/v1/credits/estimateBáo trước số credit cho video mới, lần chạy lại hoặc bản giọng khác. [Must] cần đăng nhập

Request

```
Query, đúng một trong hai: ?duration=312.48 | ?job_id=job_4n8w2c5r&from_stage=tts&tts_adapter=mms_tts_vie&duration_mode=1
```

Response

```
{"kind": "new_version", "duration": 312.48, "minutes": 6, "credits_per_minute": 1, "credits": 6, "free": false, "balance": 12, "enough": true, "shortfall": 0, "balance_after": 6, "suggested_pack_id": null}
Thiếu credit (Lê Thu Hà, 2 credit, ?duration=312.48): kind dub, credits 6, enough false, shortfall 4, suggested_pack_id pack_2d4f6h8k.
```

Mã trả về

- 200 Thành công, không ghi gì
- 400 VALIDATION_ERROR: không có hoặc có cả duration lẫn job_id; from_stage lạ
- 401 UNAUTHORIZED
- 404 JOB_NOT_FOUND
- 422 MEDIA_TOO_LONG: duration lớn hơn 600
- 422 INVALID_OPTIONS: tts_adapter hoặc duration_mode không hợp lệ

Dùng chung hàm quote(job, from_stage, voice_key) với POST /jobs và rerun (xem credit_flow). kind nhận dub, new_version, rerender (free true) hoặc reuse_hold (job chờ duyệt, credits 0). suggested_pack_id là gói đang bán nhỏ nhất đủ shortfall.

Thanh toán

##### ▸ GET /api/v1/billing/packsCác gói đang bán và thông tin giá công khai. [Must] công khai

Request

```
Không có body.
```

Response

```
{"packs": [{"id": "pack_2d4f6h8k", "name": "Gói Dùng thử", "credits": 30, "price_vnd": 99000, "badge": null}, {"id": "pack_3p5r7t9v", "name": "Gói Phổ biến", "credits": 100, "price_vnd": 279000, "badge": "Tiết kiệm 15%"}, {"id": "pack_4w6x8y0z", "name": "Gói Lớn", "credits": 300, "price_vnd": 749000, "badge": null}], "pricing": {"credits_per_minute": 1, "signup_bonus": 10}, "methods": ["bank_qr", "e_wallet", "card"], "simulated": true}
```

Mã trả về

- 200 Thành công

Chỉ trả gói is_active, sắp theo sort_order. Gói Sinh viên (pack_6k8m2p4r) đã ngừng bán nên không có ở đây. Trang /login đọc pricing.signup_bonus.

##### ▸ POST /api/v1/billing/ordersTạo đơn mua gói ở trạng thái pending. [Must] cần đăng nhập

Request

```
Header tuỳ chọn: Idempotency-Key: 9f1c2a7e-4b3d-4e8a-a1f0-6c2d8b5e7a31
{"pack_id": "pack_3p5r7t9v", "method": "bank_qr"}
```

Response

```
201 Created, Location: /api/v1/billing/orders/ord_3x7m2k9q
{"id": "ord_3x7m2k9q", "code": "GD-10567", "status": "pending", "pack": {"id": "pack_3p5r7t9v", "name": "Gói Phổ biến"}, "credits": 100, "amount_vnd": 279000, "method": "bank_qr", "provider": "simulated", "next_action": {"type": "qr", "qr_payload": "LTV-DEMO|GD-10567|279000", "transfer_note": "GD10567"}, "created_at": "2026-10-08T14:35:10Z", "expires_at": "2026-10-08T14:50:10Z", "paid_at": null}
```

Mã trả về

- 201 Đã tạo; gửi lại cùng Idempotency-Key và cùng body thì nhận lại response này kèm Idempotent-Replayed: true
- 400 VALIDATION_ERROR: thiếu pack_id, method lạ
- 401 UNAUTHORIZED
- 404 PACK_NOT_FOUND
- 409 PACK_INACTIVE: gói đã ngừng bán
- 422 IDEMPOTENCY_KEY_MISMATCH: cùng khoá khác body
- 429 RATE_LIMITED: quá 10 đơn mỗi giờ

Chụp tên gói, credit, giá vào orders. Mỗi tài khoản tối đa 1 đơn pending: đơn mới làm đơn cũ thành expired. Hạn bằng order_expiry_minutes (mặc định 15): mã QR thanh toán thử hiệu lực 15 phút, quá hạn thì đơn chờ thành expired. Khoá lưu ở orders.request_key, UNIQUE(user_id, request_key). Với sandbox (F59) next_action có thể là redirect.

##### ▸ GET /api/v1/billing/orders/{order_id}Trạng thái một đơn của chính mình. [Must] cần đăng nhập

Request

```
Không có body.
```

Response

```
{"id": "ord_3x7m2k9q", "code": "GD-10567", "status": "succeeded", "credits": 100, "amount_vnd": 279000, "paid_at": "2026-10-08T14:36:02Z", "ledger_entry_id": "led_8r2t4v6x", "balance_after": 112, "invoice_no": "HĐ-10567"}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED
- 404 ORDER_NOT_FOUND: không có hoặc của người khác

Đọc đơn pending đã quá expires_at thì chuyển expired ngay trong request. status nhận pending, succeeded, failed, expired, refunded.

##### ▸ POST /api/v1/billing/orders/{order_id}/confirmNút 'Tôi đã thanh toán' hoặc 'Giả lập thanh toán thất bại' của thanh toán thử. [Must] cần đăng nhập

Request

```
{"outcome": "succeeded"}
```

Response

```
200 OK, cùng dạng GET đơn: status succeeded, ledger_entry_id led_8r2t4v6x, balance_after 112, invoice_no HĐ-10567
```

Mã trả về

- 200 Đã áp kết quả; gọi lại với cùng outcome trả kết quả cũ, không cộng thêm
- 400 VALIDATION_ERROR: outcome không phải succeeded hoặc failed
- 401 UNAUTHORIZED
- 404 ORDER_NOT_FOUND
- 404 SIMULATION_DISABLED: PAYMENT_PROVIDER không phải simulated
- 409 ORDER_NOT_PENDING: đơn đã có kết quả khác
- 410 ORDER_EXPIRED: đơn quá hạn, chọn gói lại

Gọi complete_order(order) dùng chung với webhook: khoá dòng orders FOR UPDATE, ghi dòng purchase với khoá order:ord_..., cập nhật users.balance, cấp invoice_no. Ghi provider_ref SIM-3X7M2K9Q.

##### ▸ GET /api/v1/billing/orders/{order_id}/invoiceHoá đơn của đơn thành công (nút “Tải hoá đơn”). [Should] cần đăng nhập

Request

```
Query: ?format=html (mặc định json)
```

Response

```
{"invoice_no": "HĐ-10507", "order_id": "ord_8c4v6b2n", "code": "GD-10507", "buyer": {"name": "Minh Anh", "email": "minhanh@example.com"}, "pack_name": "Gói Dùng thử", "credits": 30, "amount_vnd": 99000, "method": "bank_qr", "paid_at": "2026-10-03T02:15:00Z", "simulated": true, "note": "Hoá đơn minh hoạ của thanh toán thử, không phải hoá đơn thuế"}
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR: format lạ
- 401 UNAUTHORIZED
- 404 ORDER_NOT_FOUND
- 409 INVOICE_NOT_AVAILABLE: đơn chưa thành công

Trang Credit có nút “Tải hoá đơn” ở dòng mua gói trong lịch sử (ví dụ HĐ-10507 của Gói Dùng thử ngày 03/10). format=html trả trang in được, trình duyệt lưu PDF. Đây là hoá đơn minh hoạ của thanh toán thử, không phải hoá đơn thuế, và ghi rõ như vậy trên trang. Đơn đã hoàn tiền vẫn có hoá đơn, ghi thêm “Đã hoàn tiền”.

##### ▸ POST /api/v1/billing/webhookNhận kết quả từ cổng sandbox. [Could] công khai

Request

```
Header: X-Signature: t=1760000000,v1=<hmac-sha256>
{"event_id": "evt_...", "type": "payment.succeeded", "order_id": "ord_...", "provider_ref": "..."}
```

Response

```
200 OK {"received": true}
```

Mã trả về

- 200 Đã nhận, kể cả sự kiện trùng
- 400 VALIDATION_ERROR: body không đọc được
- 401 WEBHOOK_SIGNATURE_INVALID: sai chữ ký, timestamp lệch quá 5 phút hoặc chưa cấu hình PAYMENT_WEBHOOK_SECRET

Chỉ khi PAYMENT_PROVIDER là sandbox. Lưu payment_events UNIQUE(provider, event_id) rồi gọi complete_order; khoá order:ord_... nên không cộng hai lần.

Quản trị

##### ▸ POST /api/v1/admin/auth/loginĐăng nhập khu quản trị bằng email, mật khẩu và mã xác thực 6 số, cấp cookie admin_session riêng. [Must] công khai

Request

```
{"email": "quantri@example.com", "password": "...", "otp_code": "123456"}
```

Response

```
200 OK, Set-Cookie: admin_session=...; Path=/api/v1; HttpOnly; SameSite=Strict; Max-Age=28800
{"user": {"id": "usr_9q2w7e4r", "email": "quantri@example.com", "display_name": "Quản trị viên", "role": "admin"}, "expires_at": "2026-10-08T22:32:20Z"}
```

Mã trả về

- 200 Đăng nhập thành công, phiên 8 giờ
- 400 VALIDATION_ERROR: thiếu email, password hoặc otp_code; otp_code không phải 6 chữ số
- 401 INVALID_CREDENTIALS: sai email hoặc mật khẩu, câu chung “Email hoặc mật khẩu chưa đúng”, chậm 1 giây
- 401 TOTP_INVALID: mã sai hoặc đã quá chu kỳ 30 giây
- 403 FORBIDDEN: tài khoản user, details.reason not_admin, message “Email này là tài khoản người dùng, chưa có quyền vào khu quản trị.”
- 403 ACCOUNT_LOCKED
- 429 RATE_LIMITED: sai 3 lần liên tiếp (mật khẩu hoặc mã) với cùng email thì tạm dừng 1 phút, details {"retry_after": 60} và header Retry-After; hoặc 20 lần sai trong 15 phút theo IP

TOTP bắt buộc với mọi tài khoản admin (F68, Should): python -m app.users.create --role admin sinh totp_secret_enc và in mã QR để cài ứng dụng xác thực; mục “Không lấy được mã?” trên trang hướng dẫn nhờ trưởng nhóm đặt lại bằng python -m app.users.reset_totp. Thứ tự kiểm: mật khẩu, rồi vai trò, rồi mã; 403 not_admin chỉ trả khi mật khẩu đúng nên không lộ email nào có tài khoản. Mật khẩu quản trị không đặt lại qua email; trưởng nhóm đặt lại bằng script. Phiên quản trị 8 giờ, SameSite=Strict, không có ô ghi nhớ. Chỉ lần đăng nhập thành công ghi admin_audit_log action admin.login. Không cấp cookie session của ứng dụng người dùng.

##### ▸ POST /api/v1/admin/auth/logoutXoá cookie admin_session. [Must] chỉ quản trị viên

Request

```
Không có body.
```

Response

```
204 No Content
```

Mã trả về

- 204 Đã đăng xuất, kể cả khi phiên đã hết hạn

Chỉ xoá cookie; muốn thu hồi mọi phiên thì đổi mật khẩu.

##### ▸ GET /api/v1/admin/auth/meKiểm phiên quản trị khi mở /admin. [Must] chỉ quản trị viên

Request

```
Không có body.
```

Response

```
{"user": {"id": "usr_9q2w7e4r", "display_name": "Quản trị viên", "role": "admin"}, "expires_at": "2026-10-08T22:32:20Z"}
```

Mã trả về

- 200 Phiên hợp lệ
- 401 UNAUTHORIZED: không có admin_session hoặc hết hạn
- 403 FORBIDDEN: có phiên user nhưng không phải admin

Frontend khu quản trị gọi khi khởi động; 401 thì chuyển sang /admin/login.

##### ▸ GET /api/v1/admin/statsSố liệu trang Tổng quan. [Should] chỉ quản trị viên

Request

```
Query: ?range=14d (7d, 14d hoặc 30d)
```

Response

```
{"timezone": "Asia/Ho_Chi_Minh", "generated_at": "2026-10-08T14:32:20Z", "tiles": {"users_total": 248, "users_new_this_week": 31, "jobs_today": 42, "credits_used_this_month": 3120, "revenue_this_month_vnd": 8640000, "jobs_failed_24h": 2}, "credits_used_daily": [{"date": "2026-09-25", "credits": 236}, {"date": "2026-09-26", "credits": 251}, {"date": "2026-09-27", "credits": 198}, {"date": "2026-09-28", "credits": 274}, {"date": "2026-09-29", "credits": 289}, {"date": "2026-09-30", "credits": 305}, {"date": "2026-10-01", "credits": 312}, {"date": "2026-10-02", "credits": 356}, {"date": "2026-10-03", "credits": 401}, {"date": "2026-10-04", "credits": 377}, {"date": "2026-10-05", "credits": 428}, {"date": "2026-10-06", "credits": 455}, {"date": "2026-10-07", "credits": 539}, {"date": "2026-10-08", "credits": 252}], "queue": {"running": 1, "queued": 3, "awaiting_speakers": 3, "awaiting_review": 4, "summary": "1 video đang xử lý, 3 video đang xếp hàng"}, "recent_orders": [{"id": "ord_5h8j2k4m", "user": "Lê Thu Hà", "pack_name": "Gói Dùng thử", "amount_vnd": 99000, "status": "pending"}, {"id": "ord_7n2q4s6v", "user": "Trần Quốc Bảo", "pack_name": "Gói Phổ biến", "amount_vnd": 279000, "status": "succeeded"}, {"id": "ord_9b3d5f7h", "user": "Nguyễn Hoàng Nam", "pack_name": "Gói Lớn", "amount_vnd": 749000, "status": "refunded"}], "incidents": [{"job_id": "job_9w3e5r7t", "title": "phong_su_bien", "user": "Trần Quốc Bảo", "error_code": "GPU_OUT_OF_MEMORY", "refunded_credits": 4}, {"job_id": "job_2k4m6p8r", "title": "bai_hoc_so_3", "user": "Lê Thu Hà", "error_code": "NO_SPEECH_DETECTED", "refunded_credits": 2}]}
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR: range lạ
- 401 UNAUTHORIZED
- 403 FORBIDDEN

credits_used là tổng credit_holds charged theo settled_at; 8 ngày tháng 10 cộng lại 3120. Doanh thu là đơn succeeded trong tháng (45 Gói Dùng thử, 15 Gói Phổ biến; 60 đơn thành công trong 66 giao dịch), đơn refunded không tính. Tài khoản hệ thống và job exempt không vào số liệu.

##### ▸ GET /api/v1/admin/usersDanh sách người dùng có tìm kiếm và lọc. [Must] chỉ quản trị viên

Request

```
Query: ?q=minh&status=active&role=user&sort=created_at&page=1&page_size=20
```

Response

```
{"items": [{"id": "usr_4k8m2q7x", "display_name": "Minh Anh", "email": "minhanh@example.com", "role": "user", "status": "active", "balance": 12, "held": 5, "jobs": 9, "created_at": "2026-10-01T02:14:09Z", "last_active_at": "2026-10-08T14:30:12Z"}], "page": 1, "page_size": 20, "total": 1}
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR: status, role hoặc sort lạ
- 401 UNAUTHORIZED
- 403 FORBIDDEN

q tìm không phân biệt hoa thường trên email và display_name. Tài khoản hệ thống usr_00000001 không hiện.

##### ▸ GET /api/v1/admin/users/{user_id}Hồ sơ, số dư, tổng hợp credit và video gần đây của một người. [Must] chỉ quản trị viên

Request

```
Không có body.
```

Response

```
{"user": {"id": "usr_4k8m2q7x", "display_name": "Minh Anh", "email": "minhanh@example.com", "role": "user", "status": "active", "lock": null}, "credits": {"balance": 12, "held": 5, "bonus": 10, "purchased": 30, "adjusted": 0, "charged": 23}, "jobs": {"total": 9, "completed": 4, "failed": 1, "cancelled": 2, "in_progress": 2}, "recent_jobs": [{"id": "job_4n8w2c5r", "title": "Phim mẫu 01", "status": "completed", "runs": 3, "credits_spent": 18}, {"id": "job_5r8t2w6y", "title": "Trailer mới", "status": "failed", "credits_spent": 0, "error_code": "TTS_FAILED"}]}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED
- 403 FORBIDDEN
- 404 USER_NOT_FOUND

bonus + purchased + adjusted − charged − held = balance (10 + 30 + 0 − 23 − 5 = 12). lock khác null khi bị khoá: {locked_at, reason, locked_by}. recent_jobs 5 mục mới nhất, chỉ đọc; xem thêm bằng GET /admin/jobs?user_id=. Không có nhật ký quản trị trên trang người dùng; thao tác điều chỉnh hiện trong lịch sử credit kèm tên quản trị viên.

##### ▸ GET /api/v1/admin/users/{user_id}/ledgerLịch sử credit của một người, cùng dạng GET /credits/ledger. [Must] chỉ quản trị viên

Request

```
Query: ?category=&page=1&page_size=20
```

Response

```
Cùng dạng GET /credits/ledger, thêm actor {id, display_name} ở dòng adjust và purchase_reversal.
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR
- 401 UNAUTHORIZED
- 403 FORBIDDEN
- 404 USER_NOT_FOUND

Component bảng lịch sử của F53 dùng lại cho F61.

##### ▸ POST /api/v1/admin/users/{user_id}/creditsCộng hoặc trừ credit có lý do. [Must] chỉ quản trị viên

Request

```
Header bắt buộc: Idempotency-Key: 3b9d0c1e-7a2f-4f61-9c55-0e4a8d2b6f10
{"amount": 10, "reason": "Bù video phong_su_bien lỗi máy"}
```

Response

```
201 Created
{"entry": {"id": "led_5w7y9a2c", "type": "adjust", "amount": 10, "balance_after": 122, "reason": "Bù video phong_su_bien lỗi máy", "actor": {"id": "usr_9q2w7e4r", "display_name": "Quản trị viên"}}, "user_id": "usr_2b7q4c9k", "balance_before": 112, "balance": 122}
```

Mã trả về

- 201 Đã ghi; gửi lại cùng khoá và body nhận lại response này kèm Idempotent-Replayed: true
- 400 VALIDATION_ERROR: thiếu Idempotency-Key, amount bằng 0 hoặc trị tuyệt đối lớn hơn 500, reason ngắn hơn 10 ký tự
- 401 UNAUTHORIZED
- 403 FORBIDDEN: tài khoản đích là admin hoặc tài khoản hệ thống
- 404 USER_NOT_FOUND
- 422 ADJUSTMENT_EXCEEDS_BALANCE: trừ nhiều hơn số dư khả dụng
- 422 IDEMPOTENCY_KEY_MISMATCH

Khoá lưu ở credit_ledger.idempotency_key dạng adjust:<key>. Cùng transaction ghi admin_audit_log credit.adjust với số dư trước và sau. Tài khoản đang khoá vẫn điều chỉnh được. Mỗi lần cộng hoặc trừ tối đa 500 credit; reason bắt buộc, tối thiểu 10 ký tự, người dùng thấy lý do trong lịch sử credit. Web có bước “Xem lại trước khi lưu” rồi mới gửi request.

##### ▸ POST /api/v1/admin/users/{user_id}/lockKhoá tài khoản người dùng. [Must] chỉ quản trị viên

Request

```
{"reason": "Kiểm tra giao dịch bất thường"}
```

Response

```
{"id": "usr_8g4k2y6p", "status": "locked", "lock": {"locked_at": "2026-10-08T10:02:11Z", "reason": "Kiểm tra giao dịch bất thường", "locked_by": {"id": "usr_9q2w7e4r", "display_name": "Quản trị viên"}}, "balance": 3}
```

Mã trả về

- 200 Đã khoá; đã khoá từ trước thì trả trạng thái hiện tại
- 400 VALIDATION_ERROR: reason ngắn hơn 10 ký tự
- 401 UNAUTHORIZED
- 403 FORBIDDEN: tài khoản đích là admin (kể cả chính mình) hoặc tài khoản hệ thống
- 404 USER_NOT_FOUND

Đặt status locked, locked_by, tăng session_version nên phiên đang mở nhận 401 ở lần gọi kế tiếp. Job đang chạy vẫn chạy xong và chốt credit như thường. Ghi audit user.lock.

##### ▸ POST /api/v1/admin/users/{user_id}/unlockMở khoá tài khoản. [Must] chỉ quản trị viên

Request

```
{"reason": "Đã xác minh với người dùng"}
```

Response

```
{"id": "usr_8g4k2y6p", "status": "active", "lock": null, "balance": 3}
```

Mã trả về

- 200 Đã mở khoá; đang active thì trả trạng thái hiện tại
- 401 UNAUTHORIZED
- 403 FORBIDDEN: tài khoản hệ thống
- 404 USER_NOT_FOUND

reason tuỳ chọn. Ghi audit user.unlock.

##### ▸ GET /api/v1/admin/jobsDanh sách video của mọi người dùng, chỉ đọc. [Must] chỉ quản trị viên

Request

```
Query: ?user_id=usr_4k8m2q7x&status=failed&from=&to=&page=1&page_size=20
```

Response

```
{"items": [{"id": "job_5r8t2w6y", "title": "Trailer mới", "owner": {"id": "usr_4k8m2q7x", "display_name": "Minh Anh"}, "status": "failed", "duration": 270.0, "billing": {"kind": "dub", "status": "released", "credits": 5, "run_no": 1, "hold_id": "hld_9p3x7k2m"}, "credits_spent": 0, "error_code": "TTS_FAILED", "created_at": "2026-10-06T15:58:10Z"}], "page": 1, "page_size": 20, "total": 1}
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR: status không thuộc 7 trạng thái, from sau to
- 401 UNAUTHORIZED
- 403 FORBIDDEN

Nút 'Xem tất cả video' ở chi tiết người dùng. Không có endpoint sửa; admin_session không mở được các endpoint /jobs của người dùng.

##### ▸ GET /api/v1/admin/billing/packsMọi gói, kể cả gói ngừng bán. [Should] chỉ quản trị viên

Request

```
Không có body.
```

Response

```
{"packs": [{"id": "pack_2d4f6h8k", "name": "Gói Dùng thử", "credits": 30, "price_vnd": 99000, "badge": null, "is_active": true, "sort_order": 1, "orders_succeeded": 14}, {"id": "pack_6k8m2p4r", "name": "Gói Sinh viên", "credits": 50, "price_vnd": 129000, "badge": null, "is_active": false, "sort_order": 4, "orders_succeeded": 0}]}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED
- 403 FORBIDDEN

Ví dụ rút gọn còn 2 trong 4 gói.

##### ▸ POST /api/v1/admin/billing/packsThêm gói credit. [Should] chỉ quản trị viên

Request

```
{"name": "Gói Sinh viên", "credits": 50, "price_vnd": 129000, "badge": null, "is_active": false}
```

Response

```
201 Created, cùng dạng một gói ở GET /admin/billing/packs, id pack_6k8m2p4r
```

Mã trả về

- 201 Đã tạo
- 400 VALIDATION_ERROR: name rỗng hoặc trùng, credits ngoài 1 đến 10000, price_vnd dưới 1000
- 401 UNAUTHORIZED
- 403 FORBIDDEN

Ghi audit pack.create.

##### ▸ PATCH /api/v1/admin/billing/packs/{pack_id}Sửa gói hoặc bật tắt Đang bán. [Should] chỉ quản trị viên

Request

```
{"is_active": false}
```

Response

```
200 OK, gói sau khi sửa
```

Mã trả về

- 200 Đã lưu
- 400 VALIDATION_ERROR
- 401 UNAUTHORIZED
- 403 FORBIDDEN
- 404 PACK_NOT_FOUND

Không có DELETE: gói chỉ ngừng bán để đơn và hoá đơn cũ vẫn đúng (đơn đã chụp giá). Ghi audit pack.update với trước và sau.

##### ▸ GET /api/v1/admin/billing/settingsCài đặt giá hiện hành. [Should] chỉ quản trị viên

Request

```
Không có body.
```

Response

```
{"version": 3, "credits_per_minute": 1, "signup_bonus": 10, "extra_version": "same_as_new", "rerun_edited": "free", "credit_expiry": "none", "auto_refund_failed": true, "auto_refund_cancelled": true, "low_balance_threshold": 5, "order_expiry_minutes": 15, "updated_at": "2026-10-01T00:00:00Z"}
```

Mã trả về

- 200 Thành công
- 401 UNAUTHORIZED
- 403 FORBIDDEN

version là id dòng pricing_settings mới nhất. credits_per_minute là số credit cho mỗi phút video. extra_version là giá khi lồng lại bằng giọng khác: same_as_new (Tính như lồng mới), half_price (Giảm một nửa) hoặc free (Miễn phí). rerun_edited là giá khi sửa phụ đề rồi tạo lại video: free (Miễn phí, khuyên dùng, chỉ câu đã sửa được đọc lại) hoặc full_price. credit_expiry là hạn dùng credit: none, 12_months hoặc 6_months, chỉ áp cho credit cộng sau khi lưu. auto_refund_failed và auto_refund_cancelled là hai công tắc tự hoàn credit khi video gặp sự cố và khi người dùng huỷ trước lúc lồng xong; tắt thì khoản giữ được chốt thay vì hoàn. Video bị xoá khi còn giữ tạm luôn được hoàn.

##### ▸ PUT /api/v1/admin/billing/settingsLưu cài đặt giá mới. [Should] chỉ quản trị viên

Request

```
{"version": 3, "credits_per_minute": 2, "signup_bonus": 10, "extra_version": "half_price", "rerun_edited": "free", "credit_expiry": "none", "auto_refund_failed": true, "auto_refund_cancelled": true, "low_balance_threshold": 5, "order_expiry_minutes": 15}
```

Response

```
200 OK, cùng dạng GET với version 4
```

Mã trả về

- 200 Đã lưu
- 400 VALIDATION_ERROR: credits_per_minute ngoài 1 đến 20, signup_bonus ngoài 0 đến 500, low_balance_threshold ngoài 0 đến 100, order_expiry_minutes ngoài 5 đến 60, extra_version, rerun_edited hoặc credit_expiry lạ
- 401 UNAUTHORIZED
- 403 FORBIDDEN
- 409 VERSION_CONFLICT: version đã cũ, details.current là cài đặt hiện tại

Thêm một dòng pricing_settings, không sửa dòng cũ; áp dụng cho video bắt đầu từ lúc lưu. Web có bước “Xem lại” (hộp “Áp dụng bảng giá mới?”) trước khi gửi. Khoản giữ đang mở và đơn đang chờ giữ giá đã chụp. Ghi audit pricing.update.

##### ▸ GET /api/v1/admin/billing/transactionsDanh sách đơn mua có lọc, tóm tắt và xuất CSV. [Should] chỉ quản trị viên

Request

```
Query: ?status=succeeded&method=bank_qr&pack_id=&from=2026-10-01&to=2026-10-31&user_id=&q=&page=1&page_size=20&format=json (format=csv xuất toàn bộ theo bộ lọc)
```

Response

```
{"summary": {"total": 66, "succeeded": 60, "pending": 1, "failed": 3, "expired": 0, "refunded": 2, "revenue_vnd": 8640000, "success_rate": 0.91}, "items": [{"id": "ord_8c4v6b2n", "code": "GD-10507", "invoice_no": "HĐ-10507", "user": {"id": "usr_4k8m2q7x", "display_name": "Minh Anh"}, "pack_name": "Gói Dùng thử", "amount_vnd": 99000, "method": "bank_qr", "status": "succeeded", "created_at": "2026-10-03T02:14:31Z"}], "page": 1, "page_size": 20, "total": 60}
format=csv: text/csv; charset=utf-8 có BOM, Content-Disposition: attachment; filename=giao-dich-2026-10.csv
```

Mã trả về

- 200 Thành công
- 400 VALIDATION_ERROR: status, method hoặc format lạ, from sau to
- 401 UNAUTHORIZED
- 403 FORBIDDEN

summary tính trên khoảng ngày, không theo status: success_rate = succeeded / total = 60/66 ≈ 0.91. revenue chỉ tính succeeded: 45 Gói Dùng thử × 99.000đ + 15 Gói Phổ biến × 279.000đ = 8.640.000đ. Mở trang thì đơn pending quá hạn được chuyển expired trước khi đếm. CSV: số tiền là số nguyên, cột code, invoice_no, email, pack, credits, amount_vnd, method, status, created_at.

##### ▸ POST /api/v1/admin/billing/transactions/{order_id}/refundĐánh dấu hoàn tiền một đơn và thu lại credit của gói. [Should] chỉ quản trị viên

Request

```
Không có body.
```

Response

```
{"id": "ord_9b3d5f7h", "status": "refunded", "refunded_at": "2026-10-08T11:20:04Z", "reversal_entry": {"id": "led_7c9e2g4j", "type": "purchase_reversal", "amount": -300, "balance_after": 10}}
```

Mã trả về

- 200 Đã hoàn; đơn đã refunded thì trả trạng thái hiện tại
- 401 UNAUTHORIZED
- 403 FORBIDDEN
- 404 ORDER_NOT_FOUND
- 409 ORDER_NOT_REFUNDABLE: đơn không ở succeeded
- 422 ADJUSTMENT_EXCEEDS_BALANCE: số dư nhỏ hơn số credit của gói

Ghi dòng purchase_reversal với khoá reversal:ord_... nên gọi lặp không trừ hai lần, không cần Idempotency-Key. Với thanh toán thử không có tiền thật nào được chuyển. Không có ô lý do (theo prototype): web hỏi xác nhận bằng hộp “Hoàn tiền” với hai nút “Giữ nguyên” và “Hoàn tiền”. Ghi audit order.refund không kèm lý do.

