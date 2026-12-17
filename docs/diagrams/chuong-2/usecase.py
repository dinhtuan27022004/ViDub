"""Hình 2.1 — biểu đồ use case tổng quát (Chương II): 13 use case, mỗi use case một elip, không có use case nhóm.

Chạy: python usecase.py <thư mục ra>  → usecase.svg
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chuong-3"))
from svgkit import FONT, GRAY, INK, Svg  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")

UC_FILL, UC_STROKE = "#cfe6fb", "#3b6ea5"
BIG_FILL, BIG_STROKE = "#9ccbf3", "#24527f"
LINK = "#7d838c"
DASH = "7 6"


def uc(s: Svg, cx, cy, rx, ry, label, size=18) -> None:
    s.ellipse(cx, cy, rx, ry, fill=UC_FILL, stroke=UC_STROKE, sw=1.8)
    s.text(cx, cy + size * 0.36, label, size=size, anchor="middle")


def big_uc(s: Svg, cx, cy, rx, ry, title, points, top_pad) -> None:
    """Use case có ngăn extension points (title, vạch ngăn, danh sách)."""
    s.ellipse(cx, cy, rx, ry, fill=BIG_FILL, stroke=BIG_STROKE, sw=2.2)
    ty = cy - ry + top_pad
    s.text(cx, ty, title, size=20, weight=700, anchor="middle")
    sep = ty + 16
    half = rx * math.sqrt(max(0.0, 1 - ((sep - cy) / ry) ** 2)) - 6
    s.line(cx - half, sep, cx + half, sep, stroke=BIG_STROKE, sw=1.2)
    s.text(cx, sep + 24, "extension points", size=15, weight=700, anchor="middle", fill="#1d3a5c")
    s.lines(cx, sep + 47, points, size=15, gap=21)


def on_ellipse(cx, cy, rx, ry, px, py):
    """Giao điểm của đoạn tâm→P với viền elip."""
    dx, dy = px - cx, py - cy
    t = 1 / math.sqrt((dx / rx) ** 2 + (dy / ry) ** 2)
    return cx + dx * t, cy + dy * t


def dep(s: Svg, x1, y1, x2, y2, label=None, lx=None, ly=None) -> None:
    """Quan hệ phụ thuộc «include»/«extend»: nét đứt, mũi tên mở."""
    s.line(x1, y1, x2, y2, stroke=LINK, sw=1.5, dash=DASH, end="open-gray")
    if label:
        x = lx if lx is not None else (x1 + x2) / 2
        y = ly if ly is not None else (y1 + y2) / 2 + 4
        # viền trắng quanh chữ để nhãn đọc được khi nằm trên nét
        s.parts.append(
            f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="13" text-anchor="middle" fill="{GRAY}"'
            f' stroke="#fbfdff" stroke-width="5" stroke-linejoin="round" paint-order="stroke">{label}</text>'
        )


def assoc(s: Svg, x1, y1, x2, y2) -> None:
    s.line(x1, y1, x2, y2, stroke=LINK, sw=1.6)


def fig_usecase() -> Svg:
    """13 use case, mỗi use case đúng một elip và đều có đặc tả ở mục 2.1.4. Tác nhân nối thẳng tới use case của mình;
    Đăng nhập, đăng xuất (UC02) dùng chung cho Khách, Người dùng và Quản trị viên."""
    s = Svg(1840, 1010, "Biểu đồ use case tổng quát của hệ thống ViDub")
    bx1, by1, bx2, by2 = 230, 76, 1580, 965  # ranh giới hệ thống
    s.rect(bx1, by1, bx2 - bx1, by2 - by1, rx=10, fill="#fbfdff", stroke=INK, sw=2)
    s.text(bx1 + 22, by1 + 30, "Hệ thống ViDub", size=19, weight=700)

    rx, ry, step = 215, 27, 78
    ax = 560  # cột use case của Khách và Người dùng
    qx = 1310  # cột use case quản trị
    guest = ["UC01 Đăng ký tài khoản", "UC02 Đăng nhập, đăng xuất"]
    user = ["UC03 Tạo job lồng tiếng", "UC04 Quản lý nhân vật và giọng", "UC05 Sửa cách xưng hô",
            "UC06 Chỉnh sửa phụ đề, tạo lại video", "UC07 Xem và tải kết quả", "UC08 Quản lý job",
            "UC09 Quản lý thư viện giọng", "UC10 Quản lý credit và mua gói"]
    admin = ["UC11 Quản lý người dùng", "UC12 Quản lý gói, giá, giao dịch", "UC13 Giám sát và dọn hệ thống"]
    gy = [155, 240]
    uy = [gy[-1] + 115 + i * step for i in range(len(user))]
    qy = [308 + i * 63 for i in range(len(admin))]
    upos = dict(zip(user, uy))

    # tác nhân
    k_top = (gy[0] + gy[-1]) / 2 - 60
    u_top = (uy[0] + uy[-1]) / 2 - 60
    q_top = gy[1] - 47
    kh, uh, qh = (128, k_top + 47), (128, u_top + 47), (1712, q_top + 47)
    llm_top, pay_top = 640, 845
    llm_h, pay_h = (1712, llm_top + 47), (1712, pay_top + 47)

    # đường liên kết vẽ trước, nối vào đỉnh trái/phải của elip để không cắt qua elip khác
    for y in gy:
        assoc(s, *kh, ax - rx, y)
    for y in uy:
        assoc(s, *uh, ax - rx, y)
    assoc(s, *uh, ax - rx, gy[1])  # Người dùng đăng xuất
    assoc(s, ax + rx, gy[1], *qh)  # Quản trị viên đăng nhập, đăng xuất khu quản trị
    for y in qy:
        assoc(s, qx + rx, y, *qh)
    for t in (user[0], user[2], user[3]):
        assoc(s, ax + rx, upos[t], *llm_h)
    assoc(s, ax + rx, upos[user[-1]], *pay_h)

    for names, ys, cx in ((guest, gy, ax), (user, uy, ax), (admin, qy, qx)):
        for y, t in zip(ys, names):
            uc(s, cx, y, rx, ry, t)

    s.actor(100, k_top, "Khách")
    s.actor(100, u_top, "Người dùng")
    s.actor(1740, q_top, "Quản trị viên")
    s.actor(1740, llm_top, "Dịch vụ LLM", "«hệ thống ngoài»")
    s.actor(1740, pay_top, "Cổng thanh toán", "«hệ thống ngoài»")
    return s


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    svg = fig_usecase()
    (OUT / "usecase.svg").write_text(svg.render(), encoding="utf-8")
    print("usecase", svg.width, svg.height)
