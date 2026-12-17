# 0912. Ma trận xưng hô: lưu khi rời ô, xung đột version và duyệt

- Trạng thái: chấp nhận
- Phạm vi: web/src/user/pages/AddressPage.tsx, web/src/user/components/Address/, web/src/api/address.ts

## Bối cảnh

Hợp đồng cho PUT /address-matrix "khi bấm Tiếp tục … có thể gửi sớm hơn khi người dùng rời ô", term null là "Về
gợi ý" cho ô, nhưng không nói cách về gợi ý cho tự xưng; artboard Address.dc.html coi ô trống là gợi ý.

## Quyết định

- Rời một ô có thay đổi thì PUT ngay các ô đang sửa kèm `version`; "Về gợi ý" gửi luôn. Ô trống hoặc trùng gợi ý
  gửi `term: null` (chỉ khi ô đang là từ đã sửa); tự xưng trống hoặc "Về gợi ý" gửi lại từ gợi ý
  (`suggested_self_terms`). Ô có `line_count` 0 hiện "—" (kể cả khi máy chủ có gợi ý cho cột Cả nhóm).
- Chỗ người dùng gõ thêm trong lúc đang lưu được giữ (chỉ bỏ phần đã gửi đúng như lúc gửi).
- 409 VERSION_CONFLICT: ghi `details.current` vào cache, giữ các ô đang sửa trên trang và hiện banner "Ma trận vừa
  được thay đổi" với "Lưu các ô của tôi" (gửi lại với version mới) hoặc "Dùng bản mới".
- "Tiếp tục": lưu phần còn sửa dở rồi approve với version mới nhất. Job `awaiting_speakers` thì mở hộp "Đang dịch
  phụ đề" (bước 1 là lúc lưu) theo khâu translate qua SSE và tự mở Duyệt phụ đề; mở lại trang khi job đang dịch theo
  ma trận đã duyệt cũng hiện hộp này. Job đã dịch thì approve gom câu stale vào retranslate và trang mở thẳng Duyệt
  phụ đề (hợp đồng không có hộp cho trường hợp này); sau PUT trang báo "n câu sẽ được dịch lại… khi bạn bấm Tiếp tục".
- Ma trận status `suggesting` thì chờ address_matrix.updated, khoá "Tiếp tục"; 404 ADDRESS_MATRIX_NOT_FOUND mời quay
  lại Thông tin nhân vật.
- Màu vòng tròn nhân vật theo thứ tự nhân vật, dùng chung với trang Thông tin nhân vật (SpeakerAvatar).
