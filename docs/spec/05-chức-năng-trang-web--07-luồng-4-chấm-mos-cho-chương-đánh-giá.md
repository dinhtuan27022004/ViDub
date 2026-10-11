## Chức năng trang web

### Luồng 4: Chấm MOS cho chương đánh giá

[hình: Dựng bộ khảo sát: 30 câu × 6 giọng | Quản trị viên chia sẻ link khảo sát (mục tiêu | 24 người) | Người nghe mở link, nhập biệt danh, kiểm tra | tai nghe | Nghe và chấm từng câu, gửi ngay | Mở lại link: làm tiếp từ câu | đang dở | Bỏ dở | Đủ 30 câu | Hoàn tất: nhận mã lượt trả lời | Người nghe muốn rút lại? | Quản trị viên xoá lượt theo | mã | Có | Không | Nhóm xem điểm và CI 95%, xuất CSV cho báo cáo]

Người nghe không cần tài khoản; mã lượt trả lời cho phép rút lại điểm sau khi nộp.

##### ▸ Chi tiết các bước và API

1. Chạy python -m app.eval.build_mos_set để tạo 'Bộ chính v1' set_4m8q2x7c từ 30 câu thoại × 6 giọng: human_ref, indextts2_vi_m2, indextts25_vi_m2, indextts25_vi_m3, f5tts_vi_m2 và mms_tts_vie_m1 (mốc thấp); audio chuẩn hoá -16 LUFS, chép sang /data/eval/mos/set_4m8q2x7c/, xếp hình vuông Latin để mỗi người nghe 30 đoạn. indextts25_vi_m1 và vixtts_m1 không vào bộ chính.
2. Quản trị viên đăng nhập ở /admin/login, mở Khảo sát chất lượng ở /admin/eval (GET /api/v1/eval/mos/sets), tab Chia sẻ link bấm Sao chép link hoặc Chép lời mời để gửi /eval/set_4m8q2x7c, hoặc chiếu mã QR khi giới thiệu; mục tiêu 24 người, tối thiểu 20.
3. Người nghe mở link không cần đăng nhập, nhập biệt danh tuỳ chọn rồi bấm Bắt đầu: POST /api/v1/eval/mos/sessions trả session_id mos_5q8w2e3r, trang lưu vào localStorage rồi cho làm bước kiểm tra tai nghe (tiếng bíp một bên tai).
4. Người nghe nghe từng câu theo thứ tự xáo trộn (GET /api/v1/eval/mos/items/{item_id}/audio?session=mos_5q8w2e3r), so với giọng thật của nhân vật, xem đoạn phim nếu có, chấm Tự nhiên, Giống giọng gốc, Khớp khẩu hình từ 1 đến 5; mỗi câu gửi ngay POST /api/v1/eval/mos/sessions/mos_5q8w2e3r/ratings.
5. Bỏ dở rồi mở lại link: trang đọc GET /api/v1/eval/mos/sessions/mos_5q8w2e3r, mời 'Làm tiếp từ câu …' và bỏ qua các câu trong rated_item_ids. Hoàn tất 30 câu thì trang hiện mã lượt trả lời 5Q8W-2E3R.
6. Người nghe muốn rút lại thì gửi mã cho người chia sẻ link; quản trị viên xoá bằng DELETE /api/v1/admin/eval/mos/responses/5Q8W-2E3R, toàn bộ điểm của lượt đó bị bỏ khỏi kết quả.
7. Ở tab Kết quả, nhóm xem GET /api/v1/eval/mos/results?set_id=set_4m8q2x7c (điểm trung bình và ci95 theo giọng; hiện 14 người, 420 lượt), tải CSV bằng format=csv, rồi ghép với bảng python -m dubcore.bench report và chỉ số từ GET /api/v1/jobs/{job_id}/metrics theo cùng khoá <adapter>_m<mức> để viết chương đánh giá.

