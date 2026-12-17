# 1036. Sửa giới tính nhân vật ngay trong bảng Cách xưng hô, từ gọi đổi theo bằng luật

- Trạng thái: chấp nhận (10/12/2026, theo yêu cầu "thêm phần sửa giới tính trong ma trận xưng hô, xử xong thì ma
  trận cũng cần đổi theo")
- Thay cho: điểm "không có ô giới tính, relation chỉ đọc" của ADR 0910, chỉ trong ngăn kéo Cách xưng hô (trang
  Thông tin nhân vật vẫn không có ô giới tính, PATCH speaker vẫn từ chối trường gender)
- Phạm vi:
  - server: core/address_gender (mới), routers/address (PUT nhận `genders`, response thêm `speakers` và
    `suggested_self_terms`), schemas/address, core/jobfile_sync (nhập address_suggest và story giữ giới tính
    người dùng);
  - dubcore: translate/address (`suggest_address` giữ giới tính có cờ `gender_by_user`);
  - schemas/job.schema.json: `relation.gender_by_user`;
  - web: api/address (`genders`, gộp `speakers` vào cache, làm mới danh sách nhân vật), addressModel
    (`genderValue`, `genderChangeNote`, `roleLabel`), AddressMatrixTable (nút Nam / Nữ / Chưa rõ ở đầu hàng), AddressMatrixDrawer;
  - e2e: address.spec; spec 06 và _full: PUT address-matrix;
  - Chương II: yêu cầu chức năng Sửa cách xưng hô (2.1), bảng tóm tắt use case, UC08 bước 3 và hậu điều kiện,
    bước lập ma trận xưng hô (2.5.3), bảng màn hình Sửa phụ đề.

## Bối cảnh

Giới tính của nhân vật do máy đoán (giọng ECAPA, ADR 1028, cộng LLM đọc kịch bản). Đoán sai thì cả chuỗi từ gọi
sai theo: Nhân vật 2 gọi một bà cụ là "ông", bà cụ tự xưng "anh". Trước đây người dùng chỉ sửa được từng ô, phải
tự nhớ đổi hết mọi ô liên quan, còn giới tính sai vẫn nằm đó. Lần sau máy gợi ý lại thì các từ sai quay về.

## Quyết định

1. **Nút giới tính ở đầu hàng mỗi nhân vật** trong ma trận: SegmentedControl "Nam / Nữ / Chưa rõ" (nhãn cho trình đọc màn hình
   "Giới tính của X"). Bấm là lưu ngay, không cần rời ô hay bấm Lưu.
2. **Gửi qua PUT address-matrix** với `genders: {"spk_0": "female"}` (null là Chưa rõ), cùng version và khoá như ô.
   Server làm trong cùng giao dịch:
   - ghi `relation.gender`, `speakers.gender` và `story.characters[X].gender`;
   - đặt cờ `relation.gender_by_user = true`;
   - đổi mọi từ người khác gọi X, cả từ đang dùng lẫn từ gợi ý;
   - đổi từ tự xưng của X, cả bản gợi ý;
   - ô và self_terms gửi cùng body áp sau, nên vẫn ghi đè được kết quả đổi;
   - đánh dấu stale các câu của cặp có từ đổi như sửa ô thường;
   - phát speaker.updated cho nhân vật đổi giới tính, rồi address_matrix.updated.
3. **Đổi bằng luật, không gọi LLM** (core/address_gender):
   - đổi sang nữ: anh → chị, ông → bà, chú/cậu/thầy → cô, bố/cha → mẹ, chàng → nàng, huynh → tỷ, và các cụm
     như "anh trai" → "chị gái";
   - đổi sang nam: làm ngược lại; riêng "cô" thành "chú" nếu người đó lớn tuổi (hoặc là từ tự xưng), còn lại
     thành "cậu", khớp cách address_suggest gợi ý;
   - từ trung tính (tôi, em, cháu, bác, bạn, mày…) giữ nguyên;
   - viết hoa chữ đầu được giữ;
   - ô đã sửa tay vẫn tính là "đã sửa" nếu từ mới khác gợi ý mới.

   Kết quả hiện ngay, không phải chờ, không tốn tiền. Bấm lại giới tính máy đã đoán chỉ đặt cờ, không đổi từ nào.
4. **Báo đã đổi gì** dưới bảng, mở đầu bằng tên nhân vật (role status), chỉ khi giới tính thật sự đổi, ví dụ: "Đã đổi theo giới tính mới: Nhân vật 2 gọi “ông” →
   “bà”, Nhân vật 3 gọi “ông” → “bà”." Nếu không có từ nào mang giới tính thì báo "Các từ gọi đang dùng không phân
   biệt nam nữ nên giữ nguyên."
5. **Phụ đề đổi theo khi đóng ngăn** hoặc bấm "Sửa phụ đề theo bảng này", theo luồng approve có sẵn (ADR 1033).
   Câu đã sửa tay chỉ đổi từ xưng hô.
6. **Giới tính người dùng đặt không bị máy đè**:
   - dubcore `suggest_address` giữ giới tính có cờ;
   - server giữ cờ khi nhập kết quả address_suggest và khi nhập lại story.

   Cờ không lộ ra API: relation trả ra vẫn chỉ có age_group, gender, role.

## Hệ quả

- Sửa giới tính một chỗ thì cả bảng đổi theo trong một lần lưu, version tăng một lần. 409 VERSION_CONFLICT xử lý
  như ô.
- **Giới tính chỉ ảnh hưởng xưng hô** (từ gọi, tự xưng, và story mà prompt dịch dựa vào), không ảnh hưởng giọng
  lồng tiếng. Model TTS (IndexTTS 2.5 tiếng Việt) đọc theo mẫu giọng, không có tham số giới tính. Mẫu giọng là lời
  của chính diễn viên vai đó (giữ giọng gốc) hoặc giọng người dùng chọn trong thư viện, nên giọng đúng vai bất kể
  máy đoán giới tính đúng hay sai. Giọng lồng ra sai giới tính nghĩa là mẫu giọng sai (tách người nói nhầm). Cách
  sửa là chọn lại đoạn mẫu giọng hoặc chọn giọng ở trang Nhân vật và giọng, không phải sửa giới tính.
- Giọng dự phòng ngay sau diarize, cho nhân vật không cắt được mẫu (ADR 1010), trước chọn giọng có sẵn cùng giới
  tính máy đoán. Nay luôn lấy giọng có sẵn đầu tiên, không xét giới tính (theo yêu cầu "bỏ gán giọng dự phòng theo
  giới tính đi", 10/12/2026). Giới tính không còn tham gia vào việc chọn giọng ở bất kỳ đâu.
- Luật không hiểu ngữ cảnh. Từ hiếm ngoài bảng (ví dụ "sư phụ", "công tử") giữ nguyên, người dùng tự sửa ô.
