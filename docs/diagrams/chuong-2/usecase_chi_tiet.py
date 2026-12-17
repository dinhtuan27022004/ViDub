"""Hình 2.2–2.14 — biểu đồ use case chi tiết UC01–UC13 (Chương II mục 2.1.4).
uc02, uc05, uc11, uc12 vẽ bằng graph() vì có quan hệ giữa các use case con (tổng quát hoá, «include»/«extend»
lồng nhau).

Cùng kiểu với nhau: tác nhân bên trái, use case gốc màu xanh, các use case con xếp dọc bên phải; «include» trỏ từ
use case gốc sang use case con, «extend» trỏ từ use case con về use case gốc.

Chạy: python usecase_chi_tiet.py <thư mục ra>  → ucNN.svg cho mỗi hình trong FIGS
Chụp PNG: node render.cjs <thư mục ra> (bản render của chuong-3 với deviceScaleFactor 2; cần PW_MODULE, FONT_DIR).
"""
from __future__ import annotations

import math
import sys
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chuong-3"))
from svgkit import FONT, GRAY, INK, Svg  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
FILL = "#7cc5f6"
W = 1344
BX1, BX2, BY = 219, 1141, 78  # khung hệ thống
MX, MRX, MRY = 420, 170, 50  # use case gốc
SX, SRX, SRY = 933, 183, 35  # use case con
STEP = 95


def on_ellipse(cx, cy, rx, ry, px, py):
    """Điểm trên viền elip theo hướng từ tâm tới (px, py)."""
    dx, dy = px - cx, py - cy
    t = 1 / math.sqrt((dx / rx) ** 2 + (dy / ry) ** 2)
    return cx + dx * t, cy + dy * t


def stereo(s: Svg, x1, y1, x2, y2, label, guard=None, at=0.5):
    """Nhãn «include»/«extend» đặt dọc theo nét; guard (điều kiện mở rộng) ghi ở phía dưới nét."""
    mx, my = x1 + (x2 - x1) * at, y1 + (y2 - y1) * at
    ang = math.degrees(math.atan2(y2 - y1, x2 - x1))
    if ang > 90 or ang < -90:
        ang += 180
    rows = [(label, -8)] + ([(guard, 20)] if guard else [])
    for text, dy in rows:
        s.parts.append(
            f'<text x="{mx:.1f}" y="{my + dy:.1f}" font-family="{FONT}" font-size="15" text-anchor="middle" fill="{GRAY}"'
            f' transform="rotate({ang:.1f} {mx:.1f} {my:.1f})" stroke="#ffffff" stroke-width="5" stroke-linejoin="round"'
            f' paint-order="stroke">{escape(text)}</text>'
        )


def actor(s: Svg, cx, top, label, sub=None):
    s.circle(cx, top + 17, 16, fill=FILL)
    s.line(cx, top + 33, cx, top + 70)
    s.line(cx - 26, top + 47, cx + 26, top + 47)
    s.line(cx, top + 70, cx - 20, top + 98)
    s.line(cx, top + 70, cx + 20, top + 98)
    s.text(cx, top + 128, label, size=19, weight=700, anchor="middle")
    if sub:
        s.text(cx, top + 153, sub, size=17, anchor="middle", fill=GRAY)


def detail(title: str, who: str | list[str], main: list[str], subs: list[tuple[str, str]], ext: tuple[str, set[int]] | None = None):
    ys = [BY + 92 + i * STEP for i in range(len(subs))]
    bottom = ys[-1] + SRY + 36
    s = Svg(W, bottom + 43, None)
    s.text(44, 42, title, size=24, weight=700)
    s.rect(BX1, BY, BX2 - BX1, bottom - BY, rx=8)
    s.text(BX2 - 22, BY + 33, "Hệ thống ViDub", size=19, weight=700, anchor="end")
    my = (ys[0] + ys[-1]) / 2
    # tác nhân và đường nối
    if isinstance(who, list):  # hai tác nhân xếp trên dưới
        for k, name in enumerate(who):
            ay = my - 77 + (k - (len(who) - 1) / 2) * 190
            actor(s, 105, ay, name)
            s.line(138, ay + 57, *on_ellipse(MX, my, MRX, MRY, 138, ay + 57), sw=1.8)
    else:
        actor(s, 105, my - 77, who)
        s.line(138, my - 20, *on_ellipse(MX, my, MRX, MRY, 138, my - 20), sw=1.8)
    for (label, kind), y in zip(subs, ys):
        sx = SX - SRX
        mx_, my_ = on_ellipse(MX, my, MRX, MRY, sx, y)
        if kind == "include":
            s.line(mx_, my_, sx, y, sw=1.6, dash="7 6", end="open")
        else:
            s.line(sx, y, mx_, my_, sw=1.6, dash="7 6", end="open")
        stereo(s, mx_, my_, sx, y, f"«{kind}»")
    if ext:
        name, linked = ext
        # đặt tác nhân ngang tầm các ô nó nối tới để đường nối không đè lên tên tác nhân
        top = sum(ys[i] for i in linked) / len(linked) - 47
        for i in sorted(linked):
            s.line(SX + SRX, ys[i], 1205, top + 47, sw=1.8)
        actor(s, 1237, top, name, "«hệ thống ngoài»")
    for (label, _), y in zip(subs, ys):
        s.ellipse(SX, y, SRX, SRY, fill=FILL, stroke=INK, sw=2)
        s.text(SX, y + 7, label, size=19, anchor="middle")
    s.ellipse(MX, my, MRX, MRY, fill=FILL, stroke=INK, sw=2)
    gap = 28
    top_y = my + 7 - (len(main) - 1) * gap / 2
    for i, row in enumerate(main):
        s.text(MX, top_y + i * gap, row, size=19, weight=700, anchor="middle")
    return s


def graph(title: str, width: int, height: int, box: tuple[int, int], actors: list[tuple], nodes: dict,
          edges: list[tuple]) -> Svg:
    """Biểu đồ use case chi tiết có quan hệ giữa các use case con (include/extend lồng nhau, tổng quát hoá).

    actors: (khoá, tên, cx, top, sub); nodes: khoá -> (cx, cy, rx, ry, [dòng chữ], đậm);
    edges: (từ, tới, loại, guard, vị trí nhãn) với loại include | extend | gen | assoc. «include» vẽ từ use case
    cơ sở tới use case được bao hàm, «extend» từ use case mở rộng về use case cơ sở, gen từ con tới cha.
    """
    s = Svg(width, height, None)
    s.text(44, 42, title, size=24, weight=700)
    x1, x2 = box
    s.rect(x1, BY, x2 - x1, height - 43 - BY, rx=8)
    s.text(x2 - 22, BY + 33, "Hệ thống ViDub", size=19, weight=700, anchor="end")
    act = {k: (cx, top) for k, _, cx, top, _ in actors}

    def end_pt(key, toward):
        if key in act:
            cx, top = act[key]
            return (cx + (33 if toward[0] > cx else -33), top + 57)
        cx, cy, rx, ry, _, _ = nodes[key]
        if isinstance(toward, str):  # đỉnh trái/phải của elip
            return (cx - rx, cy) if toward == "left" else (cx + rx, cy)
        return on_ellipse(cx, cy, rx, ry, *toward)

    def center(key):
        if key in act:
            cx, top = act[key]
            return (cx, top + 57)
        return nodes[key][:2]

    labels = []
    for e in edges:
        a, b, kind = e[:3]
        guard = e[3] if len(e) > 3 else None
        at = e[4] if len(e) > 4 else 0.5
        side_a = e[5] if len(e) > 5 else None
        side_b = e[6] if len(e) > 6 else None
        pa = end_pt(a, side_a or center(b))
        pb = end_pt(b, side_b or center(a))
        if kind == "assoc":
            s.line(*pa, *pb, sw=1.8)
        elif kind == "gen":
            s.line(*pa, *pb, sw=1.8, end="hollow")
        else:
            s.line(*pa, *pb, sw=1.6, dash="7 6", end="open")
            labels.append((*pa, *pb, f"«{kind}»", guard, at))
    for k, (cx, cy, rx, ry, rows, bold) in nodes.items():
        s.ellipse(cx, cy, rx, ry, fill=FILL, stroke=INK, sw=2)
        gap = 28
        top_y = cy + 7 - (len(rows) - 1) * gap / 2
        for i, row in enumerate(rows):
            s.text(cx, top_y + i * gap, row, size=19, weight=700 if bold else 400, anchor="middle")
    for lab in labels:
        stereo(s, *lab[:4], lab[4], guard=lab[5], at=lab[6])
    for _, name, cx, top, sub in actors:
        actor(s, cx, top, name, sub)
    return s


def sub(cx, cy, label, rx=SRX):
    return (cx, cy, rx, SRY, [label], False)


def uc02() -> Svg:
    """Đăng nhập và Đăng xuất là hai use case con (tổng quát hoá về UC02), dùng chung cho ba tác nhân người; khôi phục
    mật khẩu (chỉ người dùng) và mã 6 số của khu quản trị mở rộng Đăng nhập."""
    nodes = {
        "in": sub(500, 265, "Đăng nhập", rx=130),
        "main": (500, 445, MRX, MRY, ["UC02 Đăng nhập,", "đăng xuất"], True),
        "out": sub(500, 605, "Đăng xuất", rx=130),
        "remember": sub(SX, 240, "Ghi nhớ 7 ngày (người dùng)"),
        "lock": sub(SX, 325, "Tạm dừng 60 giây khi sai 3 lần"),
        "forgot": sub(SX, 155, "Khôi phục mật khẩu (người dùng)"),
        "totp": sub(SX, 410, "Xác thực mã 6 số (quản trị)"),
        "audit": sub(SX, 495, "Ghi nhật ký quản trị (quản trị)"),
    }
    edges = [("k", "in", "assoc"), ("u", "out", "assoc"), ("a", "in", "assoc"),
             ("a", "out", "assoc"), ("in", "main", "gen"), ("out", "main", "gen")]
    edges += [(k, "in", "extend", None, 0.4, "left") for k in ("remember", "lock", "forgot", "totp", "audit")]
    actors = [("k", "Khách", 105, 98, None), ("a", "Quản trị viên", 105, 315, None), ("u", "Người dùng", 105, 548, None)]
    return graph("Biểu đồ use case chi tiết UC02 – Đăng nhập, đăng xuất", W, 735, (BX1, BX2), actors, nodes, edges)


C1, C2, C3 = 360, 800, 1330  # ba cột: use case gốc, use case con, use case con mức hai


def uc05() -> Svg:
    """II.23: Áp dụng ngay và Sửa phụ đề được bao hàm bởi Đổi từ gọi; sửa giới tính chỉ sửa phụ đề khi chọn Nam/Nữ."""
    nodes = {
        "main": (C1, 315, 150, MRY, ["UC05 Sửa", "cách xưng hô"], True),
        "view": sub(C2, 170, "Xem xưng hô của câu, bảng mọi cặp", rx=190),
        "term": sub(C2, 315, "Đổi từ gọi, từ tự xưng", rx=190),
        "gender": sub(C2, 480, "Sửa giới tính nhân vật", rx=190),
        "apply": sub(C3, 215, "Áp dụng ngay (chốt ma trận)", rx=190),
        "fix": sub(C3, 400, "Sửa phụ đề theo xưng hô mới", rx=190),
    }
    edges = [("u", "main", "assoc"), ("main", "view", "include", None, 0.5, None, "left"),
             ("term", "main", "extend", None, 0.5, "left"), ("gender", "main", "extend", None, 0.5, "left"), ("term", "apply", "include", None, 0.5, "right"),
             ("term", "fix", "include", None, 0.5, "right"),
             ("fix", "gender", "extend", "[chọn Nam hoặc Nữ]", 0.4),
             ("fix", "llm", "assoc", None, 0.5, "right")]
    actors = [("u", "Người dùng", 105, 258, None), ("llm", "Dịch vụ LLM", 1640, 343, "«hệ thống ngoài»")]
    return graph("Biểu đồ use case chi tiết UC05 – Sửa cách xưng hô", 1720, 625, (BX1, 1550), actors, nodes, edges)


def uc11() -> Svg:
    """II.24: Ghi nhật ký quản trị chỉ được bao hàm bởi thao tác làm đổi dữ liệu (khoá, mở khoá, điều chỉnh credit)."""
    ys = [BY + 92 + i * STEP for i in range(5)]
    my = (ys[0] + ys[-1]) / 2
    nodes = {
        "main": (MX, my, MRX, MRY, ["UC11 Quản lý người dùng"], True),
        "list": sub(SX, ys[0], "Xem danh sách người dùng"),
        "find": sub(SX, ys[1], "Tìm, lọc người dùng"),
        "profile": sub(SX, ys[2], "Xem hồ sơ người dùng"),
        "lock": sub(SX, ys[3], "Khoá, mở khoá tài khoản"),
        "adjust": sub(SX, ys[4], "Điều chỉnh credit"),
        "audit": sub(1440, (ys[3] + ys[4]) / 2, "Ghi nhật ký quản trị"),
    }
    edges = [("a", "main", "assoc"), ("main", "list", "include", None, 0.5, None, "left")]
    edges += [(k, "main", "extend", None, 0.5, "left") for k in ("find", "profile", "lock", "adjust")]
    edges += [(k, "audit", "include", None, 0.5, "right") for k in ("lock", "adjust")]
    actors = [("a", "Quản trị viên", 105, my - 77, None)]
    h = ys[-1] + SRY + 36 + 43
    return graph("Biểu đồ use case chi tiết UC11 – Quản lý người dùng", 1700, h, (BX1, 1660), actors, nodes, edges)


def uc12() -> Svg:
    """II.24: Ghi nhật ký quản trị được bao hàm bởi bốn thao tác làm đổi dữ liệu, không bởi tra cứu, xuất CSV."""
    ys = [BY + 92 + i * STEP for i in range(6)]
    my = (ys[0] + ys[-1]) / 2
    nodes = {
        "main": (MX, my, MRX, MRY, ["UC12 Quản lý gói,", "giá, giao dịch"], True),
        "pack": sub(SX, ys[0], "Thêm, sửa gói credit"),
        "price": sub(SX, ys[1], "Cập nhật bảng giá"),
        "find": sub(SX, ys[2], "Tra cứu giao dịch"),
        "csv": sub(SX, ys[3], "Xuất CSV giao dịch"),
        "refund": sub(SX, ys[4], "Hoàn tiền đơn"),
        "bank": sub(SX, ys[5], "Xử lý tiền chưa khớp đơn"),
        "audit": sub(1440, my, "Ghi nhật ký quản trị"),
    }
    edges = [("a", "main", "assoc")]
    edges += [(k, "main", "extend", None, 0.5, "left") for k in ("pack", "price", "find", "csv", "refund", "bank")]
    edges += [(k, "audit", "include", None, 0.5, "right") for k in ("pack", "price", "refund", "bank")]
    actors = [("a", "Quản trị viên", 105, my - 77, None)]
    h = ys[-1] + SRY + 36 + 43
    return graph("Biểu đồ use case chi tiết UC12 – Quản lý gói, giá, giao dịch", 1700, h, (BX1, 1660), actors, nodes,
                 edges)


def uc13() -> Svg:
    """Dọn video cũ làm đổi dữ liệu nên bao hàm Ghi nhật ký quản trị (Bảng 2.16 bước 6), như UC11 và UC12."""
    ys = [BY + 92 + i * STEP for i in range(4)]
    my = (ys[0] + ys[-1]) / 2
    nodes = {
        "main": (MX, my, MRX, MRY, ["UC13 Giám sát", "và dọn hệ thống"], True),
        "stat": sub(SX, ys[0], "Xem số liệu tổng quan"),
        "gpu": sub(SX, ys[1], "Xem GPU, máy xử lý, hàng chờ"),
        "disk": sub(SX, ys[2], "Xem mô hình, dung lượng ổ đĩa"),
        "clean": sub(SX, ys[3], "Dọn video cũ"),
        "audit": sub(1440, ys[3], "Ghi nhật ký quản trị"),
    }
    edges = [("a", "main", "assoc")]
    edges += [("main", k, "include", None, 0.5, None, "left") for k in ("stat", "gpu", "disk")]
    edges += [("clean", "main", "extend", None, 0.5, "left"), ("clean", "audit", "include", None, 0.5, "right")]
    actors = [("a", "Quản trị viên", 105, my - 77, None)]
    h = ys[-1] + SRY + 36 + 43
    return graph("Biểu đồ use case chi tiết UC13 – Giám sát và dọn hệ thống", 1700, h, (BX1, 1660), actors, nodes, edges)


FIGS = {
    "uc01": lambda: detail(
        "Biểu đồ use case chi tiết UC01 – Đăng ký tài khoản", "Khách", ["UC01 Đăng ký tài khoản"],
        [("Kiểm tra email, tên, mật khẩu", "include"), ("Kiểm tra giới hạn theo địa chỉ mạng", "include"),
         ("Ghi sổ credit tặng khi đăng ký", "include"), ("Cấp phiên đăng nhập", "include")]),
    "uc03": lambda: detail(
        "Biểu đồ use case chi tiết UC03 – Tạo job lồng tiếng", "Người dùng", ["UC03 Tạo job lồng tiếng"],
        [("Tải video lên", "include"), ("Chọn ngôn ngữ trong video", "include"), ("Kiểm tra hàng chờ và ổ đĩa", "include"),
         ("Tính giá và giữ tạm credit", "include"), ("Xử lý tự động tới khi có video", "include"), ("Theo dõi tiến độ xử lý", "extend")],
        ext=("Dịch vụ LLM", {4})),
    "uc07": lambda: detail(
        "Biểu đồ use case chi tiết UC07 – Xem và tải kết quả", "Người dùng", ["UC07 Xem và tải kết quả"],
        [("Kiểm tra job đã hoàn thành", "include"), ("Phát video lồng tiếng", "include"),
         ("Chuyển Tiếng Việt, Tiếng gốc", "extend"), ("Tải MP4 (có/không phụ đề)", "extend"),
         ("Xem câu nên xem lại", "extend"), ("Mở công cụ sửa (nút Cài đặt)", "extend")]),
    "uc11": uc11,
    "uc02": uc02,
    "uc05": uc05,
    "uc12": uc12,
    "uc04": lambda: detail(
        "Biểu đồ use case chi tiết UC04 – Quản lý nhân vật và giọng", "Người dùng", ["UC04 Quản lý", "nhân vật và giọng"],
        [("Xem danh sách nhân vật", "include"), ("Đặt tên nhân vật", "extend"), ("Chọn cách đọc cho nhân vật", "extend"), ("Nghe thử giọng đã chọn", "extend"),
         ("Gộp, tách nhân vật", "extend"), ("Chuyển câu sang nhân vật khác", "extend"),
         ("Chọn lại đoạn mẫu giọng", "extend"), ("Lưu mẫu thành giọng thư viện", "extend"),
         ("Tạo lại video", "extend")]),
    "uc06": lambda: detail(
        "Biểu đồ use case chi tiết UC06 – Chỉnh sửa phụ đề, tạo lại video", "Người dùng",
        ["UC06 Chỉnh sửa", "phụ đề, tạo lại video"],
        [("Sửa lời Việt của câu", "extend"), ("Nhờ máy dịch câu", "extend"), ("Rút gọn câu", "extend"),
         ("Đọc lại câu", "extend"), ("Giữ tiếng gốc của câu", "extend"), ("Đổi người nói của câu", "extend"),
         ("Tạo lại video (câu đã sửa)", "extend"), ("Tiếp tục lồng tiếng", "extend")],
        ext=("Dịch vụ LLM", {1, 2})),
    "uc08": lambda: detail(
        "Biểu đồ use case chi tiết UC08 – Quản lý job", "Người dùng", ["UC08 Quản lý job"],
        [("Xem danh sách job", "include"), ("Tìm, lọc, sắp xếp job", "extend"), ("Huỷ job", "extend"),
         ("Lồng lại job lỗi hoặc đã huỷ", "extend"), ("Chạy lại từ trang video", "extend"),
         ("Xoá job", "extend")]),
    "uc13": uc13,
    "uc09": lambda: detail(
        "Biểu đồ use case chi tiết UC09 – Quản lý thư viện giọng", "Người dùng", ["UC09 Quản lý", "thư viện giọng"],
        [("Xem thư viện giọng", "include"), ("Thêm giọng từ tệp mẫu", "extend"), ("Đổi tên giọng", "extend"),
         ("Xoá giọng", "extend"), ("Nghe thử giọng", "extend")]),
    "uc10": lambda: detail(
        "Biểu đồ use case chi tiết UC10 – Quản lý credit và mua gói", "Người dùng", ["UC10 Quản lý", "credit và mua gói"],
        [("Xem số dư, lịch sử credit", "include"), ("Mua gói và thanh toán", "extend"), ("Tải hoá đơn", "extend")],
        ext=("Cổng thanh toán", {1})),
}

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, fn in FIGS.items():
        svg = fn()
        (OUT / f"{name}.svg").write_text(svg.render(), encoding="utf-8")
        print(name, svg.width, svg.height)
