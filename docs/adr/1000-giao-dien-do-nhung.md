# 1000. Giao diện "Đỏ nhung": màu đỏ, cỡ lớn, sáng/tối, bố cục Studio cho Duyệt phụ đề

- Trạng thái: chấp nhận (15/10/2026, theo yêu cầu "code giao diện theo prototype")
- Phạm vi: web (theme, token, mọi màn hình), docs/prototype (thay bằng canvas mới)

## Bối cảnh

Prototype gốc ở `docs/prototype/project/*.dc.html` (phong cách "Sáng gọn": xanh `#2348C9`, chữ 15px, chỉ giao diện
sáng) được người dùng đánh giá là nhỏ và đơn điệu. Qua nhiều vòng góp ý trên canvas "ViDub giao diện mới"
(claude.ai, trang "Phương án 2 · Đỏ nhung", 19 artboard ứng với 18 màn hình và trang 404), người dùng chốt:

- màu chủ đạo đỏ nhung `#D7263D` (trước đó thử vàng), xám trung tính zinc cho nền/chữ/viền, đỏ chỉ dùng cho hành
  động chính và trạng thái đang chọn; màu trạng thái theo bộ nền nhạt / chữ / viền / chấm, "đang xử lý" màu xanh
  dương để không lẫn với lỗi;
- cỡ lớn: chữ thân 17px, h1 32–44px, nút 50–58px, ô nhập 52–56px (20/10/2026 thu nhỏ lại, xem mục Sửa đổi);
- có giao diện sáng và tối (nút chuyển ở thanh trên và thanh bên quản trị, mặc định theo máy); các trang công khai
  điện ảnh (giới thiệu, đăng nhập, đăng nhập quản trị, khảo sát MOS, 404) luôn nền tối;
- trang giới thiệu có băng phim trượt dùng ảnh phim mở của Blender Foundation (CC BY 2.5/3.0/4.0, Spring CC0),
  ghi nguồn ở chân trang (`web/public/films/CREDITS.md`);
- Duyệt phụ đề theo bố cục "Studio" (tham khảo ElevenLabs Dubbing Studio và Subtitle Edit): bảng câu bên trái,
  video và khung sửa câu bên phải, dòng thời gian kiểu trình dựng trải ngang phía dưới, chế độ phóng to vẫn sửa được;
- trình phát trang Hoàn thành kiểu YouTube; thông báo đổi trạng thái ở Dự án của tôi thành toast;
- bớt chữ gợi ý: nhiều câu mô tả chuyển vào tooltip hoặc rút gọn (danh sách ở mục Hệ quả).

## Quyết định

1. Token ở `web/src/shared/theme/tokens.ts` là nguồn duy nhất: `lightColor`, `darkColor` (cùng khoá), `color` trả
   về `var(--vd-color-*)` nên style inline tự đổi theo giao diện; `cssVariablesResolver` đặt màu dưới
   `[data-mantine-color-scheme]`. Mantine dùng `localStorageColorSchemeManager({ key: 'vidub-theme' })`,
   `defaultColorScheme="auto"`.
2. Câu chữ trên giao diện vẫn lấy từ kế hoạch, trừ các câu được rút gọn theo yêu cầu người dùng; prototype mới là
   nguồn sự thật về giao diện thay cho `docs/prototype/project/`, thứ tự ưu tiên khác giữ nguyên.
3. Không thêm thư viện: chuyển động bằng CSS (token `--vd-motion-*`, nhân `--vd-motion-k`), tôn trọng
   `prefers-reduced-motion`.

## Hệ quả

- Lệch kế hoạch: "Chỉ có giao diện sáng" (spec 05 mục Nguyên tắc giao diện) không còn đúng; khu quản trị vẫn dùng
  chung khung với khu người dùng, nay ở cả hai giao diện.
- Câu chữ rút gọn (khác nguyên văn kế hoạch): gợi ý dưới ô sửa câu ở Duyệt phụ đề, nhãn trên ô ma trận xưng hô (chuyển
  vào tooltip), mô tả chế độ giọng và chú thích đoạn mẫu ở Thông tin nhân vật, thông báo tạo giọng nghe thử.
- Ảnh phim thêm khoảng 1,7 MB vào `web/public/films/`.
- Kiểm thử e2e dựa trên câu chữ đã rút gọn phải sửa theo.

## Sửa đổi 20/10/2026: thu nhỏ cỡ chữ

Người dùng thấy chữ to quá. Mọi cỡ chữ giảm khoảng 12%, chữ từ 12px trở xuống giữ nguyên: chữ thân 17 → 15px
(16, 17 → 15; 15 → 14; 14 → 13; 13 → 12; 18 → 16; 22 → 19; 24 → 21; 28 → 24), `clamp()` của tiêu đề nhân 0,88
(h1 28–39px). Theme Mantine: `fontSizes` xs 12, sm 13, md 15, lg 16, xl 18; nút xs/sm/md/lg/xl cao 32/38/44/50/54px,
ô nhập 32/38/44/48/52px, nút biểu tượng 28/34/38/44/50px. Màu, bố cục, bo góc giữ nguyên.
