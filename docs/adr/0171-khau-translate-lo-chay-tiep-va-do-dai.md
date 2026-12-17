# 0171. Khâu translate: cỡ lô, chạy tiếp sau lỗi, câu cần dịch, vi_max_chars

- Trạng thái: chấp nhận
- Phạm vi: dubcore.translate.stage, dubcore.translate.core

## Bối cảnh

Kế hoạch ghi lô 8 câu (4 khi --degrade 1), ngữ cảnh 3 câu, ghi job.json sau mỗi lô và "chạy lại thì bỏ qua câu
đã có vi", nhưng configs/pipeline.yaml (code khung) chỉ có `batch_lines: 20, context_lines: 3` trong params của
adapter. Kế hoạch cũng không nói rõ câu nào được dịch lại khi job.json còn vi cũ, và `round()` của
vi_max_chars làm tròn thế nào.

## Quyết định

- Cỡ lô của khâu (đơn vị ghi job.json và số câu mỗi lời gọi translate): `stages.translate.batch_size`
  (mặc định 8); khi degrade/oom_level > 0 lấy `degraded_batch_size` (mặc định 4). Số câu ngữ cảnh:
  `stages.translate.context_lines`, không có thì `params.context_lines`, mặc định 3. `batch_lines` của params
  vẫn là cỡ đoạn trong một prompt của adapter.
- Câu được dịch: chưa có vi; hoặc vi do máy dịch mà `translation.stale` là true hay `translation.matrix_version`
  khác version ma trận đang duyệt. Câu `vi_edited=true` được giữ khi `run.keep_manual_edits` (chỉ hậu kiểm, gắn
  cờ), bị dịch lại khi false (vi_edited về false). Nhờ vậy chạy lại sau OOM/WORKER_LOST bỏ qua câu đã dịch.
- Mỗi lô ghi vi, vi_max_chars, vi_edited=false, translation {stale: false, matrix_version}, flags.address_mismatch,
  flags.too_long; câu đã có giọng mà vi đổi thì tts_stale=true. Cuối khâu hậu kiểm lại mọi câu có vi (kể cả
  câu giữ nguyên) và đặt translation cho chúng, rồi tính vi_max_chars của mọi câu và too_long (theo số ký tự,
  hoặc giọng đã sinh vẫn dài khi câu chưa stale).
- `vi_max_chars = round(round(end - start, 2) × max_cps)` bằng `round()` của Python (giống backend), không nhỏ
  hơn 1. Server dùng lại `dubcore.translate.vi_max_chars` để hai bên ra cùng số.
- Không có câu nào cần dịch thì không nạp model. source_lang không phải en/zh (kể cả detected_lang) thì
  StageError LANGUAGE_NOT_SUPPORTED kèm detected_lang.
- Tiến độ: "Dịch lời thoại sang tiếng Việt" và "Đã dịch k/N câu" (0 đến 0,8), "Áp cách xưng hô vào từng câu"
  (0,8 đến 0,9), "Kiểm tra độ dài câu" (0,9 đến 1).

## Hệ quả

- Ghi job.json mỗi lô có fsync (khoảng 0,2 giây trên ổ dev đang bận); chấp nhận được với lô 8 câu.
- Nếu nhóm muốn đặt cỡ lô bằng cấu hình thì thêm `batch_size`/`degraded_batch_size` vào khối stages.translate.
