# 0661. Duyệt ma trận xưng hô khi job chờ nhân vật phải giao ngay khâu translate

- Trạng thái: chấp nhận
- Phạm vi: server/app/routers/address.py

## Bối cảnh

Thiết kế hệ thống (07-…-02, 03) ghi: POST /jobs/{job_id}/address-matrix/approve với job `awaiting_speakers`
đưa job sang `queued` rồi chạy translate. `orchestrator.approve_address_matrix` đổi trạng thái sang `queued`
(docstring ghi “rồi advance_job”) nhưng không tự gọi `advance_job` vì hàm không commit, còn router chỉ commit rồi
trả 202. Kết quả: job đứng mãi ở `queued`, không worker nào nhận khâu translate
(`tests/test_worker_integration.py` hết giờ chờ `awaiting_review`). POST /jobs và POST /jobs/{id}/rerun đã gọi
`advance_job` sau commit.

## Quyết định

Router approve, khi orchestrator trả `AddressApproveQueued`, commit rồi gọi `orchestrator.advance_job` và commit
lần nữa, cùng cách POST /jobs và rerun. `advance_job` lỗi thì rollback và chỉ ghi log: ma trận đã duyệt, job đã
`queued`, response 202 giữ nguyên theo Hợp đồng API. Nhánh job đã dịch (`AddressApproveRetranslate`) không đổi vì
task retranslate do `tasks.create_task` giao.

## Hệ quả

Không đổi hợp đồng HTTP. Luồng thật extract → … → awaiting_speakers → confirm → approve → translate →
awaiting_review chạy hết với worker Celery thật.
