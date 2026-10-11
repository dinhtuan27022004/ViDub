# 0173. address_suggest: ô đủ cặp, luật lùi theo lượt nói, bảng từ gọi mặc định, version

- Trạng thái: chấp nhận
- Phạm vi: dubcore.translate.address (suggest_address, fallback_addressee, default_term, build_matrix),
  dubcore.translate.stage (tác vụ address_suggest), dubcore.translate.llm

## Bối cảnh

Code mẫu của suggest_address chỉ tạo ô cho cặp có câu, trong khi job.json cần "cặp 0 câu vẫn có ô, term null".
Luật lùi "người nói câu ngay trước hoặc ngay sau" không rõ với nhiều câu liên tiếp của cùng một người. Bảng
default_term chỉ có ví dụ "older và male thì ông". Cách giữ tự xưng đã sửa và cách tăng version không được ghi.

## Quyết định

- cells gồm mọi cặp: mỗi nhân vật với từng nhân vật khác và với "all"; line_count đếm theo người nghe đã suy;
  term null khi line_count 0.
- Luật lùi người nghe: các câu liên tiếp cùng người nói là một lượt; người nghe là người nói câu ngay trước lượt,
  không có (hoặc trùng) thì câu ngay sau lượt, không có thì "all". Câu gốc gọi cả nhóm (你们, 大家, everyone,
  you guys) là "all". Người nghe LLM trả mà sai dạng hoặc trùng người nói thì dùng luật.
- default_term (khi LLM không trả từ hợp lệ): người nghe cả nhóm "mọi người"; cấp trên "sếp"; người nói là cấp
  trên với cấp dưới/trẻ hơn "cậu"/"cô"; người nghe lớn tuổi hơn hẳn "ông"/"bà"/"bác", hơn một bậc
  "anh"/"chị"; nhỏ tuổi hơn hẳn "cháu", một bậc "em"; còn lại "bạn". Từ LLM được làm sạch (chữ thường, chỉ chữ
  Latin/tiếng Việt, tối đa 20 ký tự như PUT address-matrix); từ chữ Hán ("您") hay đại từ chỉ để tự xưng
  ("tôi", "tớ", "tao") bị bỏ và lùi về default_term. Tự xưng mặc định "tôi".
- Ma trận ghi: version 1 khi chưa có ô (kể cả bản "suggesting" mà API tạo trước), có ô rồi thì version cũ + 1;
  status ready; approved_version, approved_at null; `suggested_self_terms` (GET address-matrix trả trường này,
  CSDL có cột). Gọi lại giữ ô edited=true (chỉ suggested_term, line_count đổi; edited tính lại theo term khác
  gợi ý) và tự xưng khác suggested_self_terms cũ (thiếu trường này thì coi khác "tôi" là đã sửa).
- ChatTranslator: cửa sổ window câu chồng 2 câu; quan hệ một lượt cho cả phim; từ gọi một prompt cho mọi cặp có
  câu (kèm tối đa 3 câu mẫu); JSON sai dạng hỏi lại một lần kèm câu trả lời trước, vẫn sai thì để trống cho luật.
- Adapter của job không gợi ý được và không có adapter mặc định cài AddressSuggester thì dùng luật (summary
  rules_only=true); adapter gợi ý lỗi khi chạy (trừ OOM) cũng lùi về luật và ghi log lỗi.

## Hệ quả

- Web luôn có đủ ô để hiện bảng, ô "—" là term null. Runner nhập addressee, relation, address_matrix (kể cả
  suggested_self_terms) rồi có thể đặt lại version theo CSDL.
