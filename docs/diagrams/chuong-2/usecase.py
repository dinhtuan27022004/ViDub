"""Hình 3.1.3 — biểu đồ use case tổng quát (Chương II). Đăng nhập ngang hàng Đăng ký và Khảo sát MOS.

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
    s = Svg(1520, 1150, "Biểu đồ use case tổng quát của hệ thống ViDub")
    # ranh giới hệ thống
    s.rect(190, 76, 1185, 858, rx=10, fill="#fbfdff", stroke=INK, sw=2)
    s.text(212, 106, "Hệ thống ViDub", size=19, weight=700)

    # ---------------- Khách: ba use case ngang hàng trong một cột
    gx, grx, gry = 400, 150, 27
    guest = [(150, "Đăng ký tài khoản"), (225, "Tham gia khảo sát MOS"), (300, "Đăng nhập")]
    hand = (128, 217)
    for y, _ in guest:
        assoc(s, *hand, gx - grx, y)
    for y, t in guest:
        uc(s, gx, y, grx, gry, t)

    # Khôi phục mật khẩu «extend» Đăng nhập
    kx, krx = 800, 140
    uc(s, kx, 300, krx, gry, "Khôi phục mật khẩu")
    dep(s, kx - krx, 300, gx + grx + 2, 300, "«extend»", ly=290)

    # ---------------- Sử dụng dịch vụ lồng tiếng
    bx, by, brx, bry = 400, 612, 200, 180
    feats = ["Tạo job lồng tiếng", "Theo dõi tiến độ xử lý", "Quản lý nhân vật và giọng",
             "Xem và tải kết quả", "Quản lý job", "Quản lý thư viện giọng", "Sửa cách xưng hô",
             "Sửa phụ đề, tạo lại video", "Quản lý credit và mua gói"]
    ex, erx, ery = 850, 145, 23
    ey = [446 + i * 52 for i in range(len(feats))]
    pos = dict(zip(feats, ey))

    # «include» Đăng nhập (đi thẳng lên trong cột Khách)
    dep(s, bx, by - bry, gx, 300 + gry + 2, "«include»", lx=bx + 46, ly=(by - bry + 327) / 2 + 5)

    # tác nhân ngoài: vẽ đường trước để nằm dưới elip
    llm = (1060, 958)
    for t in ("Tạo job lồng tiếng", "Sửa cách xưng hô", "Sửa phụ đề, tạo lại video"):
        assoc(s, ex + erx, pos[t], *llm)
    assoc(s, ex, pos["Quản lý credit và mua gói"] + ery, ex, 958)

    for t, y in zip(feats, ey):
        px, py = on_ellipse(bx, by, brx, bry, ex - erx, y)
        dep(s, ex - erx - 2, y, px + 3, py, "«extend»")
    big_uc(s, bx, by, brx, bry, "Sử dụng dịch vụ lồng tiếng", feats, top_pad=62)
    for t, y in zip(feats, ey):
        uc(s, ex, y, erx, ery, t, size=17)

    # ---------------- Quản trị
    ax, arx = 1180, 125
    uc(s, ax, 130, 140, gry, "Đăng nhập quản trị")
    qx, qy, qrx, qry = 1180, 342, 168, 114
    dep(s, qx, qy - qry, ax, 130 + gry + 2, "«include»", lx=qx + 46, ly=(qy - qry + 157) / 2 + 5)
    admin = ["Quản lý người dùng", "Quản lý gói, giá, giao dịch", "Quản lý khảo sát MOS",
             "Giám sát và dọn hệ thống"]
    ay = [516 + i * 52 for i in range(len(admin))]
    bus = 1340
    for y in ay:
        s.line(ax + arx, y, bus, y, stroke=LINK, sw=1.5, dash=DASH)
    top_y = qy + qry * math.sqrt(1 - ((bus - qx) / qrx) ** 2)
    s.line(bus, ay[-1], bus, top_y + 2, stroke=LINK, sw=1.5, dash=DASH, end="open-gray")
    s.parts.append(
        f'<text x="{bus + 17}" y="{(ay[0] + ay[-1]) / 2}" font-family="{FONT}" font-size="13" fill="{GRAY}"'
        f' text-anchor="middle" transform="rotate(90 {bus + 17} {(ay[0] + ay[-1]) / 2})">«extend»</text>'
    )
    big_uc(s, qx, qy, qrx, qry, "Quản trị hệ thống", admin, top_pad=40)
    for t, y in zip(admin, ay):
        uc(s, ax, y, arx, ery, t, size=17)

    # ---------------- tác nhân
    s.actor(100, 170, "Khách")
    s.actor(100, 565, "Người dùng")
    s.line(100, 563, 100, 312, end="hollow")  # Người dùng kế thừa Khách
    assoc(s, 128, 612, bx - brx, by)

    assoc(s, qx + qrx, qy, 1412, qy)
    s.actor(1440, qy - 47, "Quản trị viên")
    s.actor(ex, 960, "Cổng thanh toán", "«hệ thống ngoài»")
    s.actor(llm[0], 960, "Dịch vụ LLM", "«hệ thống ngoài»")
    return s


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    svg = fig_usecase()
    (OUT / "usecase.svg").write_text(svg.render(), encoding="utf-8")
    print("usecase", svg.width, svg.height)
