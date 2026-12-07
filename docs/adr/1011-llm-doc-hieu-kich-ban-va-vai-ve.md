# 1011. LLM đọc hiểu kịch bản và vai vế trước khi chọn xưng hô

- Trạng thái: chấp nhận (24/11/2026, theo yêu cầu người dùng: "Cần llm có thể hiểu được kịch bản của video và tự
  thêm nhận diện vai vế"; hệ quả của ADR 1010: không còn người duyệt ma trận xưng hô trước khi lồng tiếng)
- Phạm vi: dubcore.translate (story, llm, prompts, address, core, stage), adapter dịch llm_api, qwen25_hf,
  qwen25_gguf, mock; schemas/job.schema.json (khối `story`); configs/pipeline.yaml (`stages.translate.story`).
  Bổ sung ADR 0173 (gợi ý ma trận) và 0170 (ngữ cảnh của adapter dịch).

## Bối cảnh

Gợi ý ma trận xưng hô (ADR 0173) chỉ cho LLM xem từng cửa sổ 8 câu để suy người nghe, rồi tối đa 8 câu mẫu mỗi
nhân vật để đoán tuổi, giới, vai. LLM không biết phim kể gì, ai là cha ai là con, phim cổ trang hay hiện đại,
nên dễ chọn sai cặp từ gọi ("anh – em" thay vì "bố – con", "tôi – bạn" thay vì "ta – ngươi"). Trước đây người
dùng duyệt ma trận trước khi dịch; từ ADR 1010 máy tự duyệt nên độ đúng phải đến từ máy.

## Quyết định

1. **Bước đọc hiểu kịch bản.** Adapter có LLM cài `read_story(items, speakers, src_lang, progress, *, context)`
   (protocol `StoryReader` ở dubcore.translate.api; ChatTranslator và mock cài, nllb200 không có nên bỏ qua).
   - Đầu vào: mọi câu có lời gốc theo thời gian, dạng `[12] SPK_0: lời gốc` (câu dài cắt ở 300 ký tự), giới tính
     đoán theo cao độ của từng nhãn và tối đa 15 cặp đổi lượt nhiều nhất.
   - Model ngữ cảnh nhỏ thì chia phần theo `story_chunk_chars` (tham số adapter: llm_api 60000 ký tự, đủ cho
     video 30 phút; Qwen cục bộ 6000 để vừa 8192 token), đọc từng phần rồi gộp bằng LLM theo nhóm vừa ngân
     sách. Bước gộp hỏng thì gộp theo luật (giá trị khác null xuất hiện nhiều nhất).
   - JSON sai dạng thì hỏi lại một lần (`_ask_json`); vẫn sai, hay adapter lỗi (trừ OOM) thì không có story,
     khâu đi tiếp như trước.
2. **Khối `story` trong job.json** (bổ sung, có thể null):
   - siêu dữ liệu: `version` (1), `fingerprint`, `source_lang`, `adapter`, `created_at`, `chunks`;
   - nội dung: `summary`, `setting`, `genre`, `era` (ancient, early_modern, modern, future, fantasy), `tone`
     (formal, neutral, informal), `address_style`;
   - `characters`: theo nhãn SPK_n: `name` (tên như được gọi trong lời thoại, không chữ Hán, không nhận tên mặc
     định), `gender` (suy từ ngữ cảnh), `age_group` (child, teen, young_adult, adult, middle_aged, elderly),
     `role`, `description`;
   - `relations`: mỗi cặp: `a`, `b`, `type` (family, work, teacher_student, friends, romantic, hostile, strangers,
     other), `detail`, `senior` (người vai trên hoặc null), `formality`, gợi ý `a_calls_b`, `b_calls_a`,
     `a_self`, `b_self` (qua `clean_term`; đại từ chỉ để tự xưng không làm từ gọi, đại từ chỉ để gọi không làm
     tự xưng).

   Mọi giá trị ngoài danh sách thành null, nhãn không có trong job bị bỏ (dubcore.translate.story.clean_story).
3. **Dùng lại.** `fingerprint` là sha1 của nhãn nhân vật và (id, người nói, câu gốc) của mọi câu. Chạy lại khâu
   (hay tác vụ `address_suggest`) với cùng fingerprint thì dùng lại story, không gọi LLM. Fingerprint khác (nhận
   lại nhân vật, đổi người nói của câu, sửa câu gốc) thì đọc lại; không đọc lại được (không có adapter LLM, tắt
   bằng cấu hình) thì ghi `story: null` để không dùng thông tin sai.
4. **Story được dùng ở:**
   - suy người nghe (prompt cửa sổ có khối "Bối cảnh phim": tóm tắt, thời đại, nhân vật, quan hệ);
   - quan hệ nhân vật: có story thì `speakers[].relation` suy thẳng từ story (giới tính theo ngữ cảnh, nhóm tuổi
     đổi sang older/younger/peer, `role` chỉ theo quan hệ công việc để không gọi cha mẹ là "sếp"), bỏ lượt hỏi
     quan hệ 8 câu mẫu;
   - chọn từ gọi: prompt kèm story và gợi ý cách gọi, tự xưng của từng cặp; prompt từ gọi hỏi thêm khoá `self`
     (từ tự xưng chung của nhân vật, mặc định "tôi") cho cả khi không có story;
   - luật lùi khi LLM không trả được: từ gọi theo gợi ý của cặp trước `default_term`; tự xưng theo gợi ý khi
     nhân vật xưng như nhau với mọi người nghe (ma trận chỉ có một từ tự xưng mỗi nhân vật), không thì "tôi";
   - dịch, dịch lại (`retranslate`), soát (ADR 1012): khối "Bối cảnh phim" chỉ gồm nhân vật của lô, không kèm gợi
     ý cách gọi vì ma trận đã duyệt là chuẩn;
   - tên trong prompt: nhân vật còn tên mặc định ("Nhân vật 1", SPK_0) thì dùng tên story gợi ý. dubcore không
     ghi đè `speakers[].name`.
5. **Tiến độ.** Khâu translate khi chưa có ma trận: "Chọn cách các nhân vật xưng hô" 0–0,15, trong đó "Đọc hiểu
   kịch bản" chiếm 30% đầu. Ma trận đã có mà story chưa có: "Đọc hiểu kịch bản" 0–0,04 rồi dịch. Tác vụ
   `address_suggest`: đọc hiểu 0–0,3 khi cần; summary thêm `"story": "computed" | "reused" | "failed" |
   "skipped"`. Số liệu: `emit_metrics(story=..., story_s, story_chunks, story_characters, story_relations)`.
6. **Cấu hình.** `stages.translate.story: {enabled: true}` (cùng chỗ với `batch_size`, `context_lines`: là cách
   chạy của khâu, không phải tuỳ chọn của người dùng). Preset và profile đổi adapter vẫn giữ khối này (ADR
   0104); adapter không có `read_story` thì bỏ qua.

## Hệ quả

- Thêm một lượt gọi LLM mỗi job (vài lượt khi model ngữ cảnh nhỏ), bớt một lượt hỏi quan hệ. Chạy lại khâu không
  tốn thêm khi kịch bản không đổi.
- Prompt dịch dài thêm khoảng 300–1000 ký tự mỗi lô (tóm tắt cắt ở 300 ký tự, chỉ nhân vật trong lô).
- Story là suy đoán của LLM: prompt ghi rõ "có thể chưa đúng hết"; mọi giá trị qua kiểm danh sách và độ dài.
- Server cần nhập khối `story` từ job.json (jobfile_sync) và có thể hiện tóm tắt, tên gợi ý, vai vế ở trang nhân
  vật hay ngăn kéo Cách xưng hô. Đề nghị: chỉ áp `characters[].name` vào tên nhân vật khi người dùng chưa đặt
  tên (tên còn mặc định).
