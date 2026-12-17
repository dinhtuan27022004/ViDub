# 0803. Chi tiết báo giá và giữ tạm

- Trạng thái: chấp nhận
- Phạm vi: server/app/credits/service.py (quote, hold), server/app/routers/credits.py, server/app/credits/adapters.py

## Bối cảnh

Luồng credit mục 5 nói rerun “từ tts hoặc mix (kể cả from_stage null rơi vào đó)” nhưng không nói null rơi vào
đâu; GET /credits/estimate cần kiểm tts_adapter, duration_mode mà chưa có hàm dùng chung; mã 402 ghi details
{required, balance, shortfall, suggested_pack_id}.

## Quyết định

- from_stage null = khâu đầu tiên (theo thứ tự) đang failed, running hoặc pending; mọi khâu đã xong thì coi là mix.
- Khoá giọng mặc định lấy từ options.tts (adapter, duration_mode) của job. Quy tắc (2) tra hold charged cùng
  job_id và voice_key (kể cả charged với settled_reason failed/cancelled khi tắt tự hoàn).
- rerender đủ giá (rerun_edited full_price) tạo khoản giữ purpose new_version (bảng chỉ có dub, new_version).
- credit.updated: kind là jobs.billing_kind của lượt hiện tại nếu là dub/new_version/rerender, không thì purpose
  của khoản giữ.
- hold ném ApiError 402 INSUFFICIENT_CREDITS kèm đủ bốn trường của bảng mã lỗi; job đã có khoản held hoặc đã có
  khoản cho run_no này là lỗi lập trình (CreditError), không phải lỗi người dùng.
- GET /credits/estimate: tts_adapter và duration_mode chỉ kiểm khi được gửi (theo danh sách worker GPU ghi ở
  Redis, không có thì registry dubcore như /system/capabilities); available=false không chặn báo giá. Job
  exempt trả credits 0, free true, kind dub. from_stage chỉ đi cùng job_id (400). duration lớn hơn
  MAX_MEDIA_DURATION_SEC (600) là 422 MEDIA_TOO_LONG.
