"""Hình 2.26 — sơ đồ chuyển màn hình của ứng dụng web (Chương II, mục 2.6).

Mỗi ô ghi tên màn hình và việc chính làm ở đó, không ghi đường dẫn URL
(quyển đồ án không trích dẫn đường dẫn kỹ thuật).

Chạy: python chuyen_man_hinh.py <thư mục ra>  → chuyen_man_hinh.svg
Chụp PNG: node ../chuong-3/render.cjs <thư mục ra> (cần PW_MODULE, FONT_DIR như các hình khác).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chuong-3"))
from svgkit import BLUE, BLUE_FILL, ZONE_FILL, Svg  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
SUB = "#555550"
GRAY = "#a9a89f"


def build() -> Svg:
    s = Svg(1344, 1194)
    s.text(42, 50, "Sơ đồ chuyển màn hình của ứng dụng web", size=26, weight=700)

    def zone(x, y, w, h, label, anchor="start"):
        s.rect(x, y, w, h, rx=16, fill=ZONE_FILL, stroke="#c9c9c4", sw=1.6, dash="7 6")
        lx = x + 29 if anchor == "start" else x + w - 28
        s.text(lx, y + 35, label, size=19, weight=600, anchor=anchor, fill=SUB)

    def scr(x, y, w, h, title, sub, hl=False):
        if hl:
            s.rect(x, y, w, h, rx=12, fill="#c3d3ea", stroke=BLUE, sw=3)
        else:
            s.rect(x, y, w, h, rx=12, fill=ZONE_FILL, stroke="#c4c3bd", sw=2)
        s.text(x + w / 2, y + h / 2 - 6, title, size=20, weight=700, anchor="middle")
        s.text(x + w / 2, y + h / 2 + 24, sub, size=17, anchor="middle", fill=SUB)

    def arrow(pts, label=None, at=None, anchor="start"):
        s.poly(pts, stroke=GRAY, end="open-gray")
        if label:
            s.text(at[0], at[1], label, size=18, anchor=anchor, fill=SUB)

    # Khu công khai
    zone(28, 78, 1288, 168, "Khu công khai (luôn nền tối)")
    scr(70, 134, 284, 84, "Trang giới thiệu", "giới thiệu dịch vụ, video demo")
    scr(410, 134, 284, 84, "Đăng nhập, tạo tài khoản", "email và mật khẩu")
    scr(990, 134, 298, 84, "Khảo sát nghe thử", "mở bằng link chia sẻ")
    arrow([(354, 176), (408, 176)])

    # Khu người dùng
    zone(28, 312, 1288, 472, "Khu người dùng: thanh trên có Logo, Dự án của tôi, Giọng đọc, Credit",
         anchor="end")
    arrow([(552, 218), (552, 278), (200, 278), (200, 366)], "đăng nhập xong", (375, 268), "middle")
    scr(56, 368, 288, 84, "Trang chủ", "số dư, dự án gần đây")
    scr(371, 368, 288, 84, "Dự án của tôi", "danh sách video")
    scr(686, 368, 288, 84, "Giọng đọc", "giọng có sẵn, giọng của bạn")
    scr(1001, 368, 288, 84, "Credit và thanh toán", "nạp credit, lịch sử")
    s.rect(42, 513, 1260, 198, rx=16, fill=BLUE_FILL, stroke=BLUE, sw=2)
    scr(56, 558, 234, 100, "Tải lên và xử lý", "tải video, xem tiến độ")
    scr(410, 558, 284, 100, "Trang video", "xem, tải về, Cài đặt", hl=True)
    scr(890, 530, 398, 72, "Nhân vật và giọng", "đặt tên, chọn giọng Việt")
    scr(890, 618, 398, 72, "Sửa phụ đề", "sửa lời, ngăn Cách xưng hô")
    arrow([(173, 452), (173, 556)], "video mới", (184, 498))
    arrow([(515, 452), (515, 556)], "mở một video", (526, 498))
    arrow([(290, 608), (408, 608)], "lồng xong", (350, 590), "middle")
    arrow([(694, 594), (792, 594), (792, 566), (888, 566)], "Cài đặt", (836, 551), "middle")
    arrow([(694, 622), (792, 622), (792, 654), (888, 654)])
    s.text(57, 742, "Trang công cụ có nút Về video; bấm Tạo lại video thì chạy lại từ khâu tts, "
                    "chỉ các câu đã đổi.", size=18, fill=SUB)
    s.text(57, 770, "Job dừng chờ sửa: Dự án của tôi mở thẳng Sửa phụ đề, màn hình tiến độ có nút Sửa rồi lồng tiếp.", size=18, fill=SUB)

    # Khu quản trị
    zone(28, 828, 1288, 310, "Khu quản trị (tải riêng khi cần)")
    scr(56, 884, 288, 86, "Đăng nhập quản trị", "email, mật khẩu, mã 6 số")
    scr(399, 884, 288, 86, "Tổng quan", "số liệu, hàng chờ")
    arrow([(344, 926), (397, 926)])
    s.text(715, 934, "thanh bên quản trị dẫn tới mọi trang", size=18, fill=SUB)
    s.line(543, 970, 543, 997, stroke=GRAY)
    s.line(200, 997, 1145, 997, stroke=GRAY)
    items = [("Người dùng", "khoá, điều chỉnh credit"), ("Credit và giao dịch", "giao dịch, hoàn tiền"),
             ("Khảo sát chất lượng", "bộ khảo sát, kết quả MOS"), ("Hệ thống", "GPU, máy xử lý, hàng chờ")]
    for x, (t, sub) in zip([56, 371, 686, 1001], items):
        arrow([(x + 144, 997), (x + 144, 1023)])
        scr(x, 1025, 288, 86, t, sub)
    return s


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    svg = build()
    (OUT / "chuyen_man_hinh.svg").write_text(svg.render(), encoding="utf-8")
    print("chuyen_man_hinh", svg.width, svg.height)
