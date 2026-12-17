# 0884. Định dạng đầu vào của build_mos_set

- Trạng thái: chấp nhận
- Phạm vi: server/app/eval/build_mos_set.py

## Bối cảnh

Kế hoạch nói build_mos_set đọc /data/eval/runs/{run_id}/mos_candidates.csv (do `dubcore.bench report
--mos-candidates` sinh), audio /data/eval/runs/{run_id}/audio/{system_key}/{item_id}.wav và human_ref từ
/data/eval/bench/{suite}/, nhưng không chốt cột của CSV hay khoá của manifest.jsonl; dubcore.bench chưa có.

## Quyết định

- mos_candidates.csv: một dòng mỗi (câu, hệ thống) ứng viên; cột bắt buộc `item_id`, `system_key`; tuỳ chọn
  `text_vi`, `video` (clip mp4 của hệ thống đó, tương đối với thư mục run), `src_job_id`, `src_seg_idx`. Dòng
  thiếu file audio bị bỏ qua.
- manifest.jsonl của suite: mỗi dòng {item_id (hoặc id), text_vi (hoặc text), ref_audio (mẫu giọng tham chiếu
  TTS đã clone, nghe cạnh bài để chấm similarity), human_ref? (bản thu người đọc, hệ thống human_ref), video?
  (clip của human_ref)}; đường dẫn tương đối với thư mục suite, không được thoát ra ngoài.
- Chỉ chọn câu có đủ audio của mọi hệ thống đã chọn và có mẫu tham chiếu; chọn ngẫu nhiên theo --seed rồi sắp
  theo item_id. Thiếu câu, hệ thống không có audio, số hệ thống không chia hết --items-per-session, hoặc
  --items-per-session khác --sentences: ValueError (script in lỗi, mã thoát 1).
- Chuẩn hoá: ffmpeg loudnorm một lượt I=−16 LUFS, TP=−1.5, LRA=11; audio ra WAV PCM 16 bit mono 24 kHz; video giữ
  hình (copy), tiếng AAC 192 kbps 48 kHz, faststart. Tên file là mi_xxxxxxxx ngẫu nhiên, thứ tự thêm bài xáo theo
  seed để id không lộ hệ thống.
- Một transaction; lỗi giữa chừng xoá thư mục /data/eval/mos/{set_id}/. --main bỏ cờ main của các bộ khác (chỉ
  một bộ chính cho báo cáo). --dry-run chỉ kiểm và in kế hoạch.

## Hệ quả

dubcore.bench report --mos-candidates phải ghi đúng các cột trên khi được làm.
