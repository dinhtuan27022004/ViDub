# 1035. Bảng Cách xưng hô hiện theo từng nhân vật, bỏ ma trận hàng × cột

- Trạng thái: chấp nhận (10/12/2026, theo yêu cầu "cái bảng xưng hô đang hiện vô duyên quá, đổi cách hiện đi");
  quyết định 1 và 2 (khối theo nhân vật) bị thay cùng ngày, xem mục "Cập nhật: quay lại ma trận" ở cuối
- Thay cho: cách hiện ma trận của ngăn kéo Cách xưng hô (ADR 1009, F73) và băng "Ví dụ: …" ở đầu ngăn
- Phạm vi:
  - web: Address/AddressPairList (mới, thay AddressMatrixTable đã xoá), AddressMatrixDrawer, addressModel (bỏ
    `exampleParts`, `defaultFocus`, `selfKey`; `relationMeta` bỏ độ tuổi), StorySummary, Address.module.css;
  - e2e: address.spec;
  - spec 06: đoạn mô tả cách giao diện dựng từ GET address-matrix;
  - Chương II: UC08 bước 2.

## Bối cảnh

Ngăn kéo mở từ nút "Xưng hô" của Sửa phụ đề hiện ma trận "người ở hàng gọi người ở cột", đường chéo là cách tự xưng,
thêm cột "Cả nhóm". Xem trên máy thật (job_mf0ecd1r, 3 nhân vật) thì thấy:
- Người dùng phải tự giải mã hàng, cột và đường chéo mới biết ô nào là ai gọi ai.
- Một nửa số ô là "—" (cặp không nói với nhau) và cột "Cả nhóm" gần như trống.
- Ô đã sửa có viền đỏ đôi nên cả bảng trông như đang báo lỗi. Băng "Ví dụ" màu đỏ lặp lại đúng điều ô đang nói.
- Dòng mô tả còn hiện độ tuổi ("ngang tuổi"), trong khi người dùng đã bảo bỏ độ tuổi.

## Quyết định

1. **Mỗi nhân vật một khối.** Đầu khối là ảnh đại diện, tên, giới tính và vai vế (không có độ tuổi). Mỗi dòng trong
   khối đọc như một câu:
   - "tự xưng là [tôi]";
   - "gọi Nhân vật 2 là [anh] · 6 câu", một dòng cho mỗi người mà nhân vật này có nói chuyện cùng, kể cả "cả nhóm".
2. **Cặp không nói với nhau thì không hiện**, không còn ô "—". Nhân vật không nói riêng với ai chỉ có dòng tự xưng
   kèm câu "Không nói riêng với nhân vật nào."
3. **Từ đã đổi khác gợi ý** có một vạch màu chính ở mép trái ô và nút chữ "↺ Về gợi ý" ở cuối dòng. Không còn viền
   đỏ cả ô.
4. Bỏ băng "Ví dụ: …". Ngăn kéo hẹp lại (cỡ lg) vì không còn phải chứa đủ cột.
5. Dữ liệu và luồng lưu giữ nguyên:
   - nhãn cho trình đọc màn hình vẫn là "X gọi Y là" và "X tự xưng là";
   - rời ô là lưu (PUT kèm version);
   - đóng ngăn hoặc bấm "Sửa phụ đề theo bảng này" là áp dụng và sửa phụ đề (ADR 1033).

## Hệ quả

- Đọc từ trên xuống là hiểu ngay, cùng cách nói với dòng Xưng hô của thẻ câu ("với Nhân vật 2: gọi “anh” · xưng
  “tôi”").
- Phim nhiều nhân vật thì danh sách dài hơn bảng, nhưng chỉ dài theo số cặp thật sự nói với nhau, không theo bình
  phương số nhân vật.
- Không còn nhìn được cả ma trận một lượt để so hai chiều của một cặp. Hai chiều nằm ở hai khối của hai nhân vật.

## Cập nhật: quay lại ma trận (10/12/2026)

Người dùng xem bản theo khối rồi yêu cầu "cách xưng hô để dạng ma trận cho tôi". Ngăn kéo lại là ma trận hàng ×
cột (AddressMatrixTable dựng lại, AddressPairList đã xoá), nhưng giữ các chỗ sửa của ADR này cho đỡ rối:
- góc bảng ghi rõ hai trục "Người nói ↓" và "gọi →"; ô chéo nền nhạt, dưới ô có chữ "tự xưng";
- dưới mỗi ô có số câu ("6 câu"), ô đã sửa thêm "· đã sửa";
- cặp không nói với nhau để trống (nền gạch chéo rất nhạt), không còn "—";
- cột "Cả nhóm" chỉ hiện khi có người nói với cả nhóm;
- ô đã đổi khác gợi ý chỉ có vạch màu bên trái và nút ↺ trong ô, không viền đỏ cả ô;
- vẫn không có băng "Ví dụ" và độ tuổi;
- đầu hàng có nút Nam / Nữ / Chưa rõ (ADR 1036); dòng báo đổi từ gọi nằm dưới bảng, mở đầu bằng tên nhân vật;
- ngăn kéo rộng hơn (cỡ xl); bảng hẹp hơn khung thì cuộn ngang, cột tên đứng yên.

Nhãn cho trình đọc màn hình và luồng lưu không đổi.
