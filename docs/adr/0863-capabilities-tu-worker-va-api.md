# 0863. Capabilities: worker GPU kiểm venv, API gộp với giá và giới hạn

- Trạng thái: chấp nhận
- Phạm vi: server/app/worker/runner.py (publish_capabilities), server/app/routers/system.py

## Bối cảnh

Kế hoạch ghi worker GPU "kiểm tra python của venv từng adapter có tồn tại và import được (selfcheck)" rồi ghi
Redis; `registry.describe_stage` chỉ kiểm python có tồn tại và không có uses_context, respects_max_chars của
adapter dịch. Bảng pricing_settings đặt tên cột khác tên API.

## Quyết định

- Worker: describe_stage(tts, translate) theo profile của worker; với mỗi venv khác nhau chạy song song
  `<python> -c "import dubcore.core.registry"` (timeout 60 giây); venv không import được thì available=false.
  Adapter dịch thêm uses_context, respects_max_chars đọc từ capabilities của adapter. Ghi
  `worker:gpu:capabilities` = {tts: [...], translate: [...]}.
- API: có bản của worker thì dùng nguyên available; chưa có thì gọi describe_stage trong venv core và đặt
  available=false cho mọi adapter. default = tên adapter gốc của `stages.<khâu>.adapter` (tên options mặc định);
  tts.engine là tên đó, duration_modes và duration_factor_range cấp gốc lấy của adapter đó. Mục thiếu trường (adapter
  không dựng được) có clone=false, duration_modes [], duration_factor_range null.
- billing: credits_per_minute, signup_bonus theo current_pricing; extra_version từ new_voice_policy (full ->
  same_as_new, half -> half_price, free -> free); rerun_edited từ rerender_free (true -> free, false ->
  full_price); credit_expiry từ số tháng (null -> none, 12 -> 12_months, 6 -> 6_months). Chưa có dòng
  pricing_settings thì dùng mặc định của migration (half_price, free, none).
- diarize = adapter diarize của profile khác single_speaker.
- /system/status: models là adapter sau khi áp profile (profile dev hiện mock), model là mô tả checkpoint như ADR
  0862; queue.position lấy từ orchestrator.queue_positions để khớp GET /jobs.
