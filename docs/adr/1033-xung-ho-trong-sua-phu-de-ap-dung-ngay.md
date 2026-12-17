# 1033. Xưng hô gộp vào Sửa phụ đề, áp dụng ngay và sửa cả câu đã sửa tay

- Trạng thái: chấp nhận (10/12/2026, theo yêu cầu "gộp xưng hô vào phụ đề, thiết kế sao cho dễ dùng nhất; khi sửa
  xưng hô thì phụ đề cũng phải sửa tương ứng")
- Thay cho: bước "Áp dụng" riêng của ngăn kéo Cách xưng hô (1009), và quy tắc "câu đã sửa tay chỉ gắn cờ lệch xưng
  hô" khi duyệt ma trận
- Phạm vi:
  - dubcore: translate/readdress, translate/stage `_retranslate`;
  - server: orchestrator `approve_address_matrix`, jobfile_sync `import_task_results`, runner `_PER_SEGMENT_PARAMS`;
  - web: Address/AddressChip, Address/addressApply, AddressMatrixDrawer, EditorPage, SegmentCard, VideoSettings;
  - Chương II: UC08, mô tả nút Cài đặt, UC10 bước 5.

## Bối cảnh

Người dùng sửa ô "Lão Trương gọi Nhân vật 2 là" từ "anh" thành "cô" nhưng phụ đề không đổi. Có hai lý do:
1. Sửa ô chỉ lưu ma trận. Phải bấm thêm "Áp dụng" thì máy mới dịch lại, và nút này nằm cuối ngăn kéo nên dễ bị bỏ
   qua.
2. Khi duyệt, câu đã sửa tay (`vi_edited`) không được dịch lại để khỏi mất lời người dùng viết. Câu đó chỉ được gắn
   cờ `address_mismatch`. Người hay sửa phụ đề nhất lại thấy phụ đề của mình giữ nguyên "anh".
   Ví dụ job_mf0ecd1r: 5 câu đã sửa tay đều giữ từ cũ.

Xưng hô cũng nằm ở hai chỗ: icon "Cách xưng hô" trong Cài đặt và nút "Xưng hô" của Sửa phụ đề. Thực chất cả hai mở
cùng một ngăn kéo.

## Quyết định

1. **Đổi xưng hô ngay tại câu.**
   - Thẻ câu đang sửa có thêm dòng "Xưng hô · với Nhân vật 2: gọi “anh” · xưng “tôi”".
   - Bấm vào dòng này mở hộp nhỏ có hai ô "X gọi Y là" và "X tự xưng là". Mỗi ô kèm hàng từ hay dùng để bấm chọn.
   - Hộp báo trước số câu sẽ được sửa, ví dụ "Sẽ sửa 6 câu (các câu X nói với Y)".
   - Bấm "Đổi xưng hô" là áp dụng luôn: PUT `/address-matrix` rồi POST `/approve`. Không còn bước "Áp dụng" riêng.
2. **Bảng mọi cặp vẫn ở nút "Xưng hô"** ở đầu danh sách câu của Sửa phụ đề (trước ADR 1034 nằm trên thanh công cụ).
   - Nút cuối đổi tên thành "Sửa phụ đề theo bảng này".
   - Đóng bảng khi còn chỗ sửa chưa áp dụng thì áp dụng luôn.
   - Trước khi áp dụng, bảng đợi lần lưu đang chạy (khi rời ô) xong, nên không gửi PUT trùng.
3. **Câu đã sửa tay vẫn được sửa theo xưng hô mới, chỉ đổi từ xưng hô.**
   - Approve gom mọi câu cần dịch lại (translation.stale) vào một task retranslate. Câu sửa tay có thêm
     `params.readdress = {seg_id: true}`.
   - dubcore `readdress` làm theo hai bước:
     1. Thay theo luật. Từ của cặp khác thành từ gọi hoặc tự xưng của ô, giữ chữ hoa đầu từ. Từ chỉ dùng để tự xưng
        (tôi, tao…) thành từ tự xưng; từ chỉ dùng để gọi (mày, bạn…) thành từ gọi. Từ dùng được cả hai vai (anh,
        em, chị…) chỉ thay khi chọn được vai không nhập nhằng. Không đụng ngôi thứ ba ("anh ấy").
     2. Nếu luật chưa làm câu khớp và adapter có `generate`, nhờ LLM viết lại chỉ đổi xưng hô. Bản LLM chỉ được nhận
        khi khớp ma trận (check_address) và phần chữ không phải xưng hô giữ ít nhất 80% (SequenceMatcher theo từ).
   - Không bước nào được thì giữ câu cũ và gắn `address_mismatch`, câu hiện nhãn "Cần kiểm tra".
   - Câu vẫn là câu sửa tay (`vi_edited` giữ true, server không đặt lại khi nhập kết quả). Lời đổi thì `tts_stale`.
   - Ví dụ ô đổi "anh" → "cô": "Anh về sớm thế, để tôi nấu cơm cho anh nhé." → "Cô về sớm thế, để tôi nấu cơm cho
     cô nhé."
4. **Theo dõi trên trang.**
   - Banner "Đang sửa phụ đề theo cách xưng hô mới" báo số câu đang sửa và số câu sửa tay chỉ đổi từ xưng hô.
   - Câu trong lô hiện "Đang đổi xưng hô câu này" và tạm khoá ô lời.
   - Task xong thì banner đổi thành "Đã đổi cách xưng hô" và trang đọc lại danh sách câu.
   - Đang có lô chưa xong mà đổi tiếp (409 TASK_ALREADY_PENDING) thì báo "Máy đang sửa phụ đề theo lần đổi trước".
5. **Cài đặt còn bốn icon:** Nhân vật và giọng, Sửa phụ đề và xưng hô, Nhận lại nhân vật, Dịch lại cả video.
   Liên kết cũ `/jobs/:id/address` và `?xung-ho=1` vẫn mở bảng.

## Hệ quả

- Response approve không đổi dạng. `kept_manual_edits` giờ đếm số câu sửa tay được đổi xưng hô theo cách giữ lời,
  thay cho số câu chỉ bị gắn cờ. `tasks[].segments` đếm cả câu đó.
- Câu sửa tay mà vai từ nhập nhằng ("Anh xin lỗi em." khi ô đổi thành "cô") cần LLM. Với adapter không có `generate`
  (nllb200, mock), câu đó giữ nguyên và gắn cờ như trước.
- Hoàn tác của trang không quay lại từng câu đã đổi xưng hô. Muốn trả lại thì đổi xưng hô về từ cũ, máy sửa lại theo
  cùng cách.

## Kiểm thử

- dubcore:
  - tests/test_translate_readdress.py: luật thay, ngôi thứ ba, câu nhập nhằng, LLM được nhận hoặc bị loại;
  - test_translate_stage `test_retranslate_readdress_keeps_manual_edit`.
- server:
  - test_jobs_pipeline `test_address_matrix_approve_paths` và `test_on_task_finished_readdress_keeps_manual_edit`;
  - test_review_address `test_approve_translated_job_retranslates_stale`.
- web:
  - addressApply.test.ts;
  - e2e address.spec (nút ở thẻ câu, bảng, đóng bảng, 409);
  - result.spec và routing.spec (Cài đặt bốn icon).
