# 1012. LLM soát lại bản dịch trước khi lồng tiếng

- Trạng thái: chấp nhận (24/11/2026, hệ quả của ADR 1010: không có người duyệt phụ đề trước khi lồng tiếng)
- Phạm vi: dubcore.translate (review, llm, prompts, stage), adapter dịch llm_api, qwen25_hf, qwen25_gguf,
  mock; schemas/job.schema.json (`segments[].translation.reviewed`, `translation.review`);
  configs/pipeline.yaml (`stages.translate.review`). Bổ sung ADR 0171 (khâu translate), 0172 (hậu kiểm
  xưng hô), 0993 (ngân sách âm tiết).

## Bối cảnh

Khâu translate chỉ gắn cờ (address_mismatch, too_long, too_short), dịch lại một lần khi lệch xưng hô và khớp độ
dài. Không có bước nào đọc lại bản dịch theo nghĩa: câu dịch nhầm ý, sót ý, sai tên riêng hay cứng như máy đi
thẳng vào khâu tts. Trước đây người dùng duyệt phụ đề; từ ADR 1010 video ra ngay nên máy phải tự soát.

## Quyết định

1. **Thời điểm.** Sau dịch theo lô, khớp độ dài, áp xưng hô và kiểm độ dài (ngân sách âm tiết đã ghi vào câu),
   khâu soát bằng adapter có `review(items, current_vi, src_lang, progress, *, context, fixed)` (protocol
   `TranslationReviewer`; ChatTranslator và mock cài, nllb200 không có nên bỏ qua).
2. **Cửa sổ.** Mọi câu theo thời gian chia thành cửa sổ `window` câu liên tiếp (mặc định 25), chỉ gửi cửa sổ có
   câu cần soát; kèm `context_lines` câu trước và sau (mặc định 3, có lời Việt).
   - Câu cần soát: có lời Việt, `vi_edited` false, không `keep_original`, chưa `translation.reviewed`.
   - Câu khác trong cửa sổ (người dùng đã sửa, giữ tiếng gốc, đã soát) ghi "(không sửa)" trong prompt và có id
     trong `fixed`.
   - Prompt có: lời gốc, lời Việt kèm số âm tiết, người nói, người nghe, từ gọi và tự xưng theo ma trận, ngân
     sách âm tiết, thuật ngữ, khối story (ADR 1011), quy tắc văn nói (ADR 0997).
3. **Câu trả lời.** LLM chỉ trả câu cần sửa: `{"corrections": [{"id", "category", "vi", "note"}]}`.
   - `category` là một trong: `meaning` (sai nghĩa), `address` (sai xưng hô), `omission` (sót hay thêm ý),
     `terminology` (tên riêng, thuật ngữ), `naturalness` (cứng, không tự nhiên). Chữ khác (kể cả tiếng Việt
     "sai nghĩa") được quy về mã gần nhất, không nhận ra thì `naturalness`.
   - JSON sai dạng hỏi lại một lần, vẫn sai thì coi như không có bản sửa.
   - id ngoài cửa sổ hay thuộc `fixed` bị bỏ.
4. **Kiểm bản sửa** (`validate_correction`). Bản sửa chỉ được nhận khi:
   - không rỗng, không chữ Hán, không phải "<GIỮ>", không chép phần mô tả của prompt (`looks_like_echo`, thêm
     mẫu "Lời Việt:" và "(không sửa"), khác lời hiện tại (bỏ qua khác biệt khoảng trắng);
   - độ dài không tệ hơn: vượt `vi_max_syllables` chỉ khi ít âm tiết hơn bản cũ; dưới `vi_min_syllables` chỉ
     khi nhiều âm tiết hơn bản cũ;
   - xưng hô không tệ hơn: `check_address` không lệch khi bản cũ đang đúng;
   - không làm mất thuật ngữ của glossary mà bản cũ có (câu gốc có thuật ngữ).
5. **Ghi kết quả** (job.json, sau mỗi cửa sổ, nên chạy lại bỏ qua câu đã soát):
   - mọi câu đã soát: `translation.reviewed: true`;
   - nhận bản sửa: `vi` mới, `translation.review = {category, applied: true, previous_vi, suggested_vi: null,
     reject_reason: null, note}`, `tts_stale` true nếu câu đã có giọng, tính lại cờ `address_mismatch`,
     `too_long`, `too_short`;
   - từ chối vì `too_long`, `too_short`, `address`, `glossary`: `translation.review = {category, applied:
     false, suggested_vi, reject_reason, note, previous_vi: null}`, lời Việt giữ nguyên, để người dùng xem;
   - bản sửa rác (rỗng, chữ Hán, chép prompt, "<GIỮ>", trùng lời cũ): chỉ `reviewed`, không ghi `review`;
   - bản dịch mới (dịch lại trong khâu, tác vụ `retranslate`) không còn `reviewed`, `review`. Bước áp xưng hô
     giữ hai trường này khi lời không đổi. Tác vụ `shorten` đổi lời thì bỏ `review` (đề nghị cũ không còn ứng),
     giữ `reviewed`.
   - Câu người dùng vừa sửa trong lúc soát (lời khác lúc gửi) không bị đụng.
6. **Lỗi.** Adapter lỗi khi soát (trừ OOM) thì dừng soát, giữ các cửa sổ đã xong, khâu vẫn thành công; câu chưa
   soát được soát ở lần chạy khâu sau. OOM ném tiếp để runner hạ cấp.
7. **Cấu hình.** `stages.translate.review: {enabled: true, window: 25, context_lines: 3}` (`review: false` cũng
   là tắt), đọc cùng chỗ với `batch_size` vì là cách chạy của khâu. Mặc định bật cho mọi adapter có LLM; nllb200
   bỏ qua vì không cài `review`.
8. **Tiến độ.** Khi có soát: dịch tới 0,65, "Áp cách xưng hô vào từng câu" 0,65–0,7, "Kiểm tra độ dài câu"
   0,7–0,75, "Soát lại bản dịch" 0,75–1 (thông điệp con "Đã soát 12/40 câu"). Không soát thì giữ 0,8, 0,9, 1
   như trước. Số liệu: `emit_metrics(review_windows, review_lines, review_applied, review_rejected,
   review_applied_by_category, review_rejected_by_reason, review_errors, review_s)`.

## Hệ quả

- Thêm khoảng số câu / 25 lượt gọi LLM mỗi job (llm_api: vài giây mỗi lượt), chỉ cho câu mới dịch hay chưa soát.
- Bản sửa không bao giờ làm câu vượt ngân sách hơn, lệch xưng hô hơn hay mất thuật ngữ; đổi lại một số bản sửa
  đúng nghĩa nhưng dài bị từ chối (ghi `suggested_vi`, `reject_reason` để người dùng chọn).
- LLM có thể "sửa" câu vốn đúng; quy tắc trong prompt yêu cầu chỉ sửa lỗi rõ ràng và mọi bản sửa đều có dấu vết
  (`previous_vi`) để người dùng hoàn tác.
- Server cần nhập `translation.reviewed`, `translation.review` từ job.json; web có thể hiện nhãn "Máy đã sửa"
  (loại lỗi, lời cũ) và "Máy gợi ý sửa" (bản sửa bị từ chối) ở Duyệt phụ đề.
