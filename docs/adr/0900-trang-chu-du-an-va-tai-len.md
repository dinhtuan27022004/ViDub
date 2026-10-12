# 0900. Trang chủ, Dự án của tôi, Tải lên và xử lý: các điểm prototype và kế hoạch chưa nói rõ

- Trạng thái: chấp nhận
- Phạm vi: web/src/user/pages/{DashboardPage,JobsPage,JobUploadPage}.tsx,
  web/src/user/components/{Dashboard,Jobs,Upload}/, web/src/api/{dashboard,jobs}.ts,
  web/src/shared/components/ConfirmDialog.tsx (thêm `hideConfirm`)

## Bối cảnh

Ba artboard Dashboard.dc.html, Jobs.dc.html, JobProgress.dc.html là bản đã rút gọn: một số dữ liệu có trong
script nhưng không còn phần tử nào hiện ra (danh sách TODO của Trang chủ, menu "Thao tác khác" của Dự án của tôi,
banner kết quả), và dữ liệu mẫu giả lập máy chủ. Hợp đồng API cũng không có sẵn mọi trường mà prototype hiện
(giọng của từng video trong danh sách, vị trí câu bị lỗi trong thẻ sự cố).

## Quyết định

1. **Trang chủ, "Cần bạn xem"**: dựng từ `recent_jobs` của GET /me/dashboard (không gọi thêm API, vì hợp đồng ghi
   "một lần gọi đủ cho Trang chủ"): video chờ bạn (Thông tin nhân vật hoặc Duyệt phụ đề) trước, rồi video gặp sự
   cố, rồi video đang chạy; đặt ngay dưới các ô số liệu. Không có mục nào thì không hiện khối này. Biểu đồ 10 ngày:
   cột cao nhất 140px như prototype; "khoảng N phút video" = usage_total / credits_per_minute của GET
   /credits/balance. "Dự án theo trạng thái" chỉ liệt kê nhóm có video. Còn video đang chạy thì hỏi lại số liệu mỗi
   10 giây (Trang chủ không mở SSE).
2. **Thao tác trên từng video**: thẻ và hàng giữ nút Tải về và Xoá như prototype, thêm nút "Thao tác khác" (menu)
   với các mục của prototype `r.m`: Xem và tải về, Chọn giọng cho từng nhân vật, Duyệt phụ đề, Sửa phụ đề rồi tạo
   lại video (Miễn phí), Xem tiến độ hoặc Xem chuyện gì đã xảy ra, Lồng lại (kèm số credit), Huỷ lồng tiếng (kèm số
   credit được hoàn), Xoá video. Hộp xác nhận mở ngay trong thẻ hoặc thành một hàng dưới video (mục 5.17).
3. **Hộp Lồng lại**: đọc chi tiết job khi mở để biết làm tiếp từ bước nào và lỗi lần trước. Lồng giọng lỗi bằng
   bộ giọng khác bộ mặc định thì gửi `from_stage: tts` với `options.tts.adapter` = `capabilities.tts.engine`
   ("Lồng lại bằng “Giữ giọng nhân vật”", có thêm "Chọn đoạn mẫu khác"); LANGUAGE_NOT_SUPPORTED thì bắt chọn Tiếng
   Anh hoặc Tiếng Trung và gửi `options.source_lang`; còn lại `from_stage: null`. Chi phí lấy từ GET
   /credits/estimate (cùng tham số) và gửi lại làm `expected_credits`. Đã có đủ số video đang chạy theo
   `limits.max_active_jobs_per_user` thì hộp báo "đang có N video đang xử lý" thay cho nút xác nhận; 429 từ máy chủ
   cũng hiện như vậy. `ConfirmDialog` có thêm prop `hideConfirm` (mặc định false, không đổi hành vi cũ).
4. **Dạng Danh sách**: mục của GET /jobs không có tên file gốc và giọng lồng, nên bảng có các cột Video, Tên video,
   Trạng thái, Ngôn ngữ, Độ dài, Credit, Ngày tạo và cột thao tác thay cho "Ngôn ngữ và giọng".
5. **Trạng thái trang Dự án của tôi nằm trên URL** (`?status=failed&q=&sort=title&page=2&view=rows`), mỗi trang 8
   video (prototype PER_PAGE). Danh sách không mở SSE cho từng video: còn video đang xếp hàng hoặc đang chạy thì
   hỏi lại mỗi 5 giây; video đổi trạng thái giữa hai lần tải thì hiện banner (xong, chờ bạn, gặp sự cố kèm "Bạn không
   mất credit: N credit đã được hoàn lại", đã huỷ kèm số credit hoàn). Banner kết quả của chính thao tác vừa làm
   không bị banner đổi trạng thái của cùng video đè lên, trừ banner "đang dừng".
6. **Tải lên**: trình duyệt đọc độ dài bằng thẻ `<video>` (chỉ metadata, không gửi gì). Không đọc được (codec lạ)
   thì vẫn cho gửi nhưng không kèm `expected_credits`; máy chủ kiểm bằng ffprobe. Form không có dòng chi phí; chỉ khi
   GET /credits/estimate?duration= báo `enough=false` mới hiện "Bạn chưa đủ credit" kèm "Nạp thêm credit" và khoá nút
   "Bắt đầu lồng tiếng". Lỗi của POST /jobs được đổi thành banner và một nút chính theo hợp đồng (Tải lên lại,
   Thử lại, Nạp thêm credit, Về Dự án của tôi); file không dùng được có thêm nút phụ "Chọn video khác".
   PRICE_CHANGED: "Thử lại" lấy báo giá mới rồi gửi lại.
7. **Tracker 5 mục**: trạng thái thêm "Đã dừng" cho nhóm khâu dở dang của video đã huỷ. Thời gian còn lại tới
   Thông tin nhân vật: khâu đang chạy ước theo tốc độ thật (`elapsed_sec`, `progress`), khâu sau ước theo thời gian
   của prototype (extract 3 s, separate 36 s, asr 58 s, diarize 25 s cho video 5:12) nhân theo độ dài video.
   Trang chỉ tự chuyển sang Thông tin nhân vật (sau 1,5 giây) khi thấy video chuyển từ đang xếp hàng hoặc đang chạy
   sang chờ nhân vật trong lúc đang mở trang; mở lại trang của video đã chờ sẵn thì không tự chuyển.
8. **Thẻ sự cố**: tên nhân vật và thời điểm câu dừng lấy từ `error.details.segment_id` (GET câu đó và GET
   speakers); không có thì chỉ hiện tiêu đề chung. Tên bộ giọng thay cho tên adapter: indextts2_vi "Giữ giọng nhân
   vật", f5tts_vi "Giữ giọng nhân vật · bản nhanh", mms_tts_vie "Giọng đọc chuẩn", indextts25_vi "Giọng mới của
   nhóm"; adapter không có tên trong bảng thì không đưa ra giao diện người dùng. Danh sách "Lồng lại bằng giọng
   khác" bỏ bộ giọng của nút chính, ghi "(vừa gặp sự cố)" cho bộ vừa lỗi, "(sắp có)" và khoá cho bộ chưa sẵn sàng;
   "Giọng mới của nhóm (sắp có)" luôn có khi checkpoint chưa đăng ký.
9. Biểu tượng chỉ ba trang này dùng (ba chấm, tải lên, tam giác cảnh báo) đặt ở
   `web/src/user/components/Jobs/localIcons.tsx` để không sửa file icons.tsx dùng chung trong lúc nhiều nhóm cùng
   làm.

## Hệ quả

Trang người dùng không hiện mã lỗi, tên khâu hay tên adapter ở bất kỳ trạng thái nào (có kiểm thử đơn vị và e2e).
Khi hợp đồng có thêm trường (giọng của video trong danh sách, nhân vật trong error.details) thì chỉ cần đổi các
hàm thuần trong `jobPresentation.ts`, `incident.ts`.
