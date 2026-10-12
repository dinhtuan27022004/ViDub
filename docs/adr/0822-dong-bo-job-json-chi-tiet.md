# 0822. Chi tiết đồng bộ CSDL <-> job.json

- Trạng thái: chấp nhận
- Phạm vi: server/app/core/jobfile_sync.py

## Quyết định

- job_address_matrix.cells và self_terms lưu đúng dạng job.json: from/to là nhãn SPK_n hoặc "all". Khi đọc,
  nhãn spk_n cũng được nhận và đổi về SPK_n; API (AddressMatrix) đổi sang id spk_n.
- Bản export (GET export, outputs/job_json) có background null trước separate và khối tts với giá trị null,
  đúng ví dụ của Hợp đồng; job.schema.json không cho null ở các trường đó nên POST /jobs/import chuẩn hoá trước
  khi kiểm: bỏ background/vocals null, bỏ trường null trong khối tts (trừ seed, target_duration), đổi
  "seg_00012" thành 12 và spk_n thành SPK_n. Nhờ vậy file export nhập lại được.
- Bản cho runner (for_export=false) bỏ các trường null mà schema không nhận (duration, background, khối tts),
  luôn có khối run {run_no, from_stage, only_stale, keep_manual_edits} và giữ trường lạ đã có trong file.
- Nhập asr dựng lại toàn bộ segments (version = version cũ + 1) và xoá speakers cùng ma trận cũ (diarize sẽ
  dựng lại). Nhập diarize: tên rỗng hoặc bằng nhãn thì đặt "Nhân vật n+1"; segment_count, total_speech tính từ
  câu khi file không ghi.
- Nhập mix ghi job_metrics.data gồm system (<adapter>_m<mức>), duration_mode, segments, stages (elapsed_sec
  các khâu done), duration, speed, loudness (target lấy stages.mix.params.loudnorm_i), address; số liệu bench
  ghi sau (utmos...) được giữ khi gộp.
- Khâu sau trả job.json sai schema: khâu failed STAGE_FAILED với details.fields (tối đa 20 lỗi).
- Nhập kết quả tác vụ lẻ tăng data_version để lần xuất sau ghi lại file đầy đủ.

## Hệ quả

Runner chỉ cần gọi export_job_json trước khâu và on_stage_finished sau khâu.
