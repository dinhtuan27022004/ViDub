# 0622. GET /jobs/{job_id}/metrics với run_no chưa có lượt hoặc chưa có chỉ số

- Trạng thái: chấp nhận
- Phạm vi: server/app/routers/jobs.py (job_metrics)

## Bối cảnh

Hợp đồng API chỉ liệt kê 400 (run_no không phải số nguyên dương), 401, 404 JOB_NOT_FOUND và nói “nhóm chưa có
dữ liệu trả null”, nhưng không nói khi run_no lớn hơn run_no của job, hay khi lượt chưa có dòng job_metrics
(chưa mix xong).

## Quyết định

- run_no lớn hơn jobs.run_no: 404 OUTPUT_NOT_FOUND (cùng mã với outputs khi run_no không tồn tại).
- Lượt hợp lệ chưa có dòng job_metrics: 200, tts_adapter và system lấy từ options của lượt hiện tại (lượt cũ
  không còn options thì từ outputs của lượt), stages lấy từ elapsed_sec của job_stages khi là lượt hiện tại,
  các nhóm duration, speed, loudness, utmos, speaker_similarity, cer_vi, address là null, computed_at null.

## Hệ quả

Script đánh giá phân biệt được “lượt không tồn tại” (404) với “lượt chưa có số liệu” (200 với null).
