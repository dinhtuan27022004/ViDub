# 1040. Việt hoá lời thoại: viết như người Việt nói, không chỉ dịch đúng nghĩa

- Trạng thái: chấp nhận (17/12/2026, theo góp ý của người dùng: dịch lại nghĩa thì cách nói và văn phong hai nước khác
  nhau, kịch bản phải hợp với người nói tiếng Việt)
- Phạm vi: dubcore (`translate/prompts`, `story`, `address`; `adapters/translate/llm_api`), configs/pipeline.yaml,
  schemas/job.schema.json
- Sửa: ADR 0172 (thiếu từ gọi không còn là lệch xưng hô), ADR 1012 (bước soát viết lại cả câu còn mùi dịch)

## Bối cảnh

Đọc lại lời Việt của bảy job (hài, pháp đình, gia đình, cổ trang, hướng dẫn; Anh và Trung). Prompt đã dặn "văn nói đời
thường" (ADR 0997) nhưng lời vẫn có mùi dịch, do bốn nguyên nhân:

- **Luật xưng hô ép nhét từ gọi.** Câu gốc có you/你 mà lời Việt không có từ gọi thì bị coi là lệch và phải dịch lại với
  dòng "BẮT BUỘC". Người Việt thường lược đại từ, nên câu ra gượng: "你什么意思?" thành "Tần vương?", "Your Honor" thành
  "Kính thưa ông!".
- **Không có chỉ dẫn về khác biệt văn hoá**: câu cửa miệng, nghi thức, câu chửi, câu đùa bị dịch mặt chữ.
- **Mọi nhân vật nói một giọng**: khối story có tuổi, nghề, quan hệ nhưng không có cách nói.
- **Bước soát quá rụt rè**: chỉ sửa "lỗi rõ ràng", năm job đầu sửa 1 trên khoảng 60 câu.

## Quyết định

1. **Luật Việt hoá** (`LOCALIZE_RULE`) trong prompt dịch và prompt soát: viết câu người Việt ở vai đó, tình huống đó sẽ
   nói; thay thành ngữ, câu đùa, câu chửi, câu nghi thức bằng cách nói Việt tương đương; lược đại từ, trừ khi nói với
   người trên. Không đổi tên, nơi chốn, sự kiện, không thêm ý hay tiếng lóng mạng.
2. **Văn phong phim và giọng nhân vật** trong khối story: `dub_style` (cả phim) và `characters[].speech_style`. Hai
   trường không bắt buộc, `STORY_VERSION` giữ nguyên: job cũ dùng lại story cũ, không có hai trường này.
3. **Thiếu từ gọi không phải lệch xưng hô.** `check_address` chỉ báo khi dùng từ gọi hay tự xưng của cặp khác.
4. **Từ gọi và tự xưng đi thành cặp** (mày – tao, ngươi – ta) khi gợi ý ma trận; trước đó có "Tôi bảo mày".
5. **Bước soát đóng vai biên kịch lồng tiếng**: sửa chỗ sai và viết lại câu còn mùi dịch. Các kiểm tra trước khi nhận
   bản sửa (độ dài, xưng hô, thuật ngữ) giữ nguyên.
6. **Dịch 20 câu một lượt** thay vì 8, để LLM thấy cả màn đối đáp. Qwen cục bộ giữ 8 câu vì ngữ cảnh nhỏ.
7. **Chừa 4096 token cho phần suy luận** (`reasoning_tokens`). Một nửa số lượt gọi trước đây bị cắt rồi gửi lại.
8. **402 "in_flight_budget_exhausted" của OpenRouter được chờ và gửi lại**, không còn làm hỏng job.

## Kết quả đo

Model gemini-3.8-flash, cùng câu gốc, chạy trên bản sao job. Bản trước, bản sau và script ở
`/data2t/ViDub/data/eval/translate/viethoa/`.

- Một LLM khác chấm giấu tên 62 câu có lời khác nhau của năm job. Tự nhiên hơn: bản mới 33, bản cũ 19, ngang 10. Đúng và đủ
  ý hơn: bản mới 10, bản cũ 9, ngang 43. Chưa có người Việt nghe và chấm.
- Số lượt gọi LLM của ba job ngắn: từ 55 còn 23; thời gian dịch từ 609 còn 340 giây.
- Bản mới được chấm ở các bước chỉnh khác nhau: pháp đình và hài Hồng Kông trước khi sửa điểm 4 và 5, ba job
  còn lại sau đó. Phim cổ trang chỉ chấm
  được 20 câu đầu vì tài khoản OpenRouter gần hết tiền; chưa chạy lại cả bộ bằng prompt cuối.
- Ví dụ được: "Thưa quý tòa!", "Còn phải dịch à?", "Tao bảo mày dịch cho tao nghe", "Báo cáo sếp, độ trả treo cực cao!".
  Ví dụ kém đi: "Anh muốn biết hả?" thành "Muốn câu trả lời?"; có câu bịa "Bị gai cột sống!" từ lời gốc nghe sai.

## Đã cân nhắc

- **Thêm một lượt LLM riêng để việt hoá**: chưa làm, tốn thêm tiền và thời gian; gộp vào bước soát sẵn có.
- **Giới hạn mức suy luận (`reasoning.effort: low`)**: phim cổ trang còn 115 giây (bản cũ 723 giây, gồm cả phần
  nhanh lên nhờ điểm 6 và 7), nhưng lời kém hơn:
  "明枪易躲" thành "Súng sáng dễ tránh", tỳ nữ xưng "tôi" với quận chúa. Không dùng.

## Hệ quả

- Chỉ số term_adherence tăng lên một phần do đổi cách tính (điểm 3), không so thẳng được với số đo trước 17/12/2026.
- Câu quá ngắn (1–3 âm tiết) vẫn bị ngân sách âm tiết bó: "Damn it, Cappy!" còn "Thôi, Kaffee!", mất tiếng chửi.
