"""Sinh SVG các hình đổi theo ADR 1010–1014 của Chương 3."""
from __future__ import annotations

import sys
from pathlib import Path

from svgkit import BLUE, BLUE_FILL, GRAY, INK, LINE_GRAY, NOTE_FILL, NOTE_STROKE, ZONE_FILL, Svg

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")


# ============================================================ Hình 3.1 use case
def fig_usecase() -> Svg:
    s = Svg(1344, 1250, "Biểu đồ use case tổng quát của hệ thống ViDub")
    s.rect(276, 72, 856, 1122, rx=6)
    s.text(1110, 106, "Hệ thống ViDub", size=19, weight=700, anchor="end")
    left = ["UC01 Đăng ký tài khoản", "UC02 Đăng nhập, đăng xuất", "UC03 Khôi phục mật khẩu",
            "UC04 Tham gia khảo sát MOS"]
    user = ["UC05 Tạo job lồng tiếng", "UC06 Theo dõi tiến độ xử lý", "UC07 Quản lý nhân vật và giọng",
            "UC08 Sửa cách xưng hô", "UC09 Chỉnh sửa phụ đề, tạo lại video", "UC10 Xem và tải kết quả",
            "UC11 Quản lý job (huỷ, chạy lại, xoá)", "UC12 Quản lý thư viện giọng",
            "UC13 Quản lý credit và mua gói"]
    admin = ["UC14 Đăng nhập quản trị", "UC15 Quản lý người dùng", "UC16 Quản lý gói, giá, giao dịch",
             "UC17 Quản lý khảo sát MOS", "UC18 Giám sát và dọn hệ thống", "UC19 Nhập job từ job.json"]
    ly = [162, 240, 318, 396]
    uy = [502, 580, 658, 736, 814, 891, 969, 1047, 1125]
    ay = [162, 240, 318, 396, 474, 552]
    lx, lrx, ax, arx, ry = 512, 208, 919, 178, 26
    # đường nối vẽ trước để nằm dưới hình elip
    for y in ly:
        s.line(160, 277, lx - lrx, y, stroke=LINE_GRAY, sw=1.6)
    for y in uy:
        s.line(160, 812, lx - lrx, y, stroke=LINE_GRAY, sw=1.6)
    for y in ay:
        s.line(1200, 352, ax + arx, y, stroke=LINE_GRAY, sw=1.6)
    for y in (736, 814):  # Dịch vụ LLM: xưng hô, phụ đề (UC05 gọi LLM trong khâu translate, ghi ở Bảng 3.2)
        s.line(1200, 778, lx + lrx, y, stroke=LINE_GRAY, sw=1.6)
    s.line(1200, 1078, lx + lrx, 1125, stroke=LINE_GRAY, sw=1.6)
    for y, t in zip(ly, left):
        s.ellipse(lx, y, lrx, ry)
        s.text(lx, y + 7, t, size=19, anchor="middle")
    for y, t in zip(uy, user):
        s.ellipse(lx, y, lrx, ry)
        s.text(lx, y + 7, t, size=19, anchor="middle")
    for y, t in zip(ay, admin):
        s.ellipse(ax, y, arx, ry)
        s.text(ax, y + 7, t, size=19, anchor="middle")
    s.actor(124, 226, "Khách")
    s.actor(124, 758, "Người dùng")
    s.line(124, 742, 124, 380, end="hollow")
    s.actor(1238, 298, "Quản trị viên")
    s.actor(1238, 724, "Dịch vụ LLM", "«hệ thống ngoài»")
    s.actor(1238, 1024, "Cổng thanh toán", "«hệ thống ngoài»")
    return s


# ============================================================ Hình 3.8 tuần tự UC09
def fig_sequence() -> Svg:
    s = Svg(1344, 1190, "Biểu đồ tuần tự UC09 – Chỉnh sửa phụ đề rồi tạo lại video")
    xs = {"user": 105, "web": 286, "api": 466, "orch": 646, "redis": 827, "runner": 1007, "core": 1188}
    names = {"web": ":Web SPA", "api": ":API router", "orch": ":orchestrator", "redis": ":Redis",
             "runner": ":StageRunner", "core": ":dubcore.run"}
    bottom = 1160
    s.circle(105, 98, 15)
    s.line(105, 113, 105, 135)
    s.line(85, 122, 125, 122)
    s.line(105, 135, 90, 152)
    s.line(105, 135, 120, 152)
    s.text(105, 176, "Người dùng", size=18, weight=700, anchor="middle")
    s.line(105, 186, 105, bottom, stroke=LINE_GRAY, sw=1.5, dash="6 6")
    for key, name in names.items():
        x = xs[key]
        s.rect(x - 82, 85, 164, 56, rx=0)
        s.text(x, 120, name, size=18, weight=700, anchor="middle")
        s.line(x, 141, x, bottom, stroke=LINE_GRAY, sw=1.5, dash="6 6")

    def act(key, y1, y2):
        s.rect(xs[key] - 7, y1, 14, y2 - y1, rx=0)

    def call(a, b, y, label, dashed=False):
        x1, x2 = xs[a], xs[b]
        off = 7 if x2 > x1 else -7
        sx = x1 + (7 if a != "user" and a != "redis" else 0) * (1 if x2 > x1 else -1)
        if a == "redis":
            sx = x1 + 8
        ex = x2 - off if b not in ("redis",) else x2 - 6
        if b == "user":
            ex = x2 + 6
        s.line(sx, y, ex, y, dash="7 6" if dashed else None, end="open" if dashed else "filled",
               stroke=GRAY if dashed else INK)
        mid = (sx + ex) / 2 + (12 if a == "orch" and b == "redis" else 0)
        s.text(mid, y - 10, label, size=18, anchor="middle", fill=GRAY if dashed else INK)

    def self_call(key, y, label):
        x = xs[key] + 7
        s.poly([(x, y), (x + 44, y), (x + 44, y + 24), (x + 6, y + 24)], end="filled")
        s.text(x + 56, y + 18, label, size=18)

    # sửa lời
    call("user", "web", 214, "sửa lời Việt")
    act("api", 228, 330)
    call("web", "api", 248, "PATCH segment")
    self_call("api", 268, "ghi CSDL, tts.stale")
    call("api", "web", 322, "200 Segment", dashed=True)
    # tạo lại video
    call("user", "web", 380, "bấm Tạo lại video")
    act("api", 410, 640)
    call("web", "api", 428, "POST /rerun")
    act("orch", 462, 540)
    call("api", "orch", 478, "rerun()")
    self_call("orch", 494, "rerender miễn phí, run_no + 1")
    call("api", "web", 572, "202 Accepted", dashed=True)
    act("orch", 608, 676)
    call("api", "orch", 624, "advance_job()")
    call("orch", "redis", 664, "enqueue_stage(tts)")
    act("runner", 700, 888)
    call("redis", "runner", 716, "run_stage(tts)")
    act("core", 752, 840)
    call("runner", "core", 766, "dubcore.run tts")
    call("core", "runner", 828, "tiến độ, thoát 0", dashed=True)
    act("orch", 862, 936)
    call("runner", "orch", 878, "on_stage_finished(ok)")
    call("orch", "redis", 924, "enqueue_stage(mix)")
    s.note(212, 958, 1090, 42, "tts chỉ đọc lại câu stale (mã băm đổi), nghe lại bằng PhoWhisper, đọc lại câu đọc sai")
    s.note(212, 1012, 1090, 42, "khâu mix chạy tương tự run_stage → on_stage_finished; chỗ chưa có giọng Việt phát tiếng gốc")
    s.note(212, 1066, 1090, 42, "mix xong: job completed, ra bản output r{n+1}, outputs_stale = false, ghi sự kiện job.status")
    call("api", "web", 1140, "SSE job.status", dashed=True)
    return s


# ============================================================ Hình 3.9 trạng thái
def fig_state() -> Svg:
    s = Svg(1344, 800, "Biểu đồ trạng thái của đối tượng Job")

    def state(x, y, w, h, name, sub):
        s.rect(x, y, w, h, rx=22)
        s.text(x + w / 2, y + 42, name, size=21, weight=700, anchor="middle")
        s.text(x + w / 2, y + 74, sub, size=18, anchor="middle", fill=GRAY)

    state(42, 352, 284, 100, "queued", "chờ tới lượt")
    state(544, 352, 256, 100, "running", "do: chạy khâu kế tiếp")
    state(1018, 352, 256, 100, "completed", "có video kết quả")
    state(544, 580, 256, 100, "cancelled", "đã huỷ")
    state(1018, 580, 256, 100, "failed", "một khâu lỗi")
    state(700, 126, 380, 100, "awaiting_review", "chờ sửa trước khi lồng giọng")
    # khởi đầu
    s.dot(98, 530)
    s.text(124, 538, "POST /jobs", size=18)
    s.line(98, 518, 98, 454, end="open")
    # queued -> running
    s.line(326, 402, 542, 402, end="open")
    s.text(434, 368, "tới lượt", size=18, anchor="middle")
    s.text(434, 390, "[không job nào running]", size=16, anchor="middle", fill=GRAY)
    # running -> completed
    s.line(800, 402, 1016, 402, end="open")
    s.text(908, 368, "mix xong", size=18, anchor="middle")
    s.text(908, 390, "/ chốt credit", size=16, anchor="middle", fill=GRAY)
    # running -> awaiting_review
    s.line(740, 352, 740, 228, end="open")
    s.text(728, 270, "khâu kế là tts", size=18, anchor="end")
    s.text(728, 293, "[không lồng được]", size=16, anchor="end", fill=GRAY)
    s.text(728, 314, "/ ghi pause_reason", size=16, anchor="end", fill=GRAY)
    # awaiting_review -> queued (Tiếp tục lồng tiếng)
    s.poly([(1080, 176), (1130, 176), (1130, 92), (126, 92), (126, 350)], end="open")
    s.text(1140, 150, "Tiếp tục lồng tiếng", size=18)
    s.text(1140, 172, "(approve)", size=16, fill=GRAY)
    # running -> cancelled
    s.line(672, 452, 672, 578, end="open")
    s.text(686, 506, "huỷ", size=18)
    s.text(686, 528, "/ SIGTERM", size=16, fill=GRAY)
    # running -> failed
    s.poly([(800, 432), (890, 432), (890, 630), (1016, 630)], end="open")
    s.text(904, 528, "khâu lỗi", size=18)
    s.text(904, 550, "/ hoàn credit", size=16, fill=GRAY)
    # rerun
    s.poly([(1274, 402), (1302, 402), (1302, 720), (240, 720), (240, 454)], end="open")
    s.line(672, 680, 672, 720)
    s.line(1146, 680, 1146, 720)
    s.text(290, 752, "rerun / run_no + 1, các khâu từ from_stage về pending; video đã trả, cùng giọng thì miễn phí",
           size=17)
    # ghi chú job cũ
    s.rect(268, 584, 258, 74, rx=0, fill=NOTE_FILL, stroke=NOTE_STROKE, sw=1.5)
    s.text(282, 614, "awaiting_speakers chỉ còn ở", size=16, fill=INK)
    s.text(282, 638, "job cũ; rerun để đi tiếp", size=16, fill=INK)
    return s


# ============================================================ Hình 3.10 hoạt động
def fig_activity() -> Svg:
    H = 1540
    s = Svg(1344, H, "Biểu đồ hoạt động của quy trình lồng tiếng một video")
    top = 70
    s.rect(28, top, 1288, H - top - 22, rx=0)
    s.rect(28, top, 1288, 50, rx=0, fill="#ededeb")
    for x in (452, 891):
        s.line(x, top, x, H - 22)
    s.text(240, top + 33, "Người dùng", size=20, weight=700, anchor="middle")
    s.text(672, top + 33, "API server, orchestrator", size=20, weight=700, anchor="middle")
    s.text(1103, top + 33, "Worker, dubcore", size=20, weight=700, anchor="middle")
    U, A, W = 240, 672, 1103

    def act(cx, cy, rows, w=380, h=60):
        s.box(cx - w / 2, cy - h / 2, w, h, rows, rx=h / 2, size=18)

    s.dot(U, 145)
    s.line(U, 157, U, 176, end="open")
    act(U, 207, ["Tải video, chọn ngôn ngữ nguồn"])
    s.poly([(U, 237), (U, 268), (A, 268), (A, 281)], end="open")
    act(A, 313, ["Kiểm hàng đợi, giữ credit, tạo job"])
    s.line(A, 343, A, 377, end="open")
    act(A, 409, ["Xếp lượt, đẩy khâu vào hàng đợi"])
    s.line(A + 190, 409, W - 192, 409, end="open")
    act(W, 409, ["extract → separate → asr → diarize", ("asr dò lại đoạn lời bị sót", 400, GRAY, 16)], h=74)
    s.line(W, 446, W, 492, end="open")
    act(W, 530, ["translate: đọc hiểu kịch bản, chọn xưng", "hô theo vai vế, dịch, soát lại"], h=74)
    s.poly([(W, 567), (W, 590), (A, 590), (A, 604)], end="open")
    s.diamond(A, 640, 34)
    s.text(A + 44, 628, "lồng được?", size=16, fill=GRAY)
    # không lồng được -> người dùng sửa
    s.line(A - 34, 640, U + 192, 640, end="open")
    s.text(A - 50, 628, "[không lồng được]", size=16, anchor="end", fill=GRAY)
    act(U, 640, ["Sửa chỗ chặn (pause_reason),", "bấm Tiếp tục lồng tiếng"], h=74)
    s.poly([(U, 677), (U, 760), (W - 192, 760)], end="open")
    # lồng được
    s.poly([(A + 34, 640), (W, 640), (W, 720)], end="open")
    s.text(A + 60, 662, "[lồng được]", size=16, fill=GRAY)
    act(W, 760, ["tts: đọc từng câu, nghe lại bằng ASR,", "đọc lại câu đọc sai"], h=74)
    s.line(W, 797, W, 836, end="open")
    act(W, 873, ["mix: ghép video, phát tiếng gốc ở chỗ", "chưa có giọng Việt"], h=74)
    s.poly([(W, 910), (W, 940), (A, 940), (A, 960)], end="open")
    act(A, 990, ["Đặt completed, chốt credit"])
    s.poly([(A, 1020), (A, 1050), (U, 1050), (U, 1066)], end="open")
    act(U, 1098, ["Xem video, xem câu máy", "đánh dấu nên xem lại"], h=74)
    s.line(U, 1135, U, 1166, end="open")
    s.diamond(U, 1200, 34)
    # muốn sửa
    s.line(U, 1234, U, 1262, end="open")
    s.text(U + 12, 1255, "[muốn sửa]", size=16, fill=GRAY)
    s.box(110, 1263, 330, 74, ["Cài đặt: sửa nhân vật, phụ đề,", "xưng hô; bấm Tạo lại video"], rx=37, size=18)
    s.line(440, 1300, W - 192, 1300, end="open")
    act(W, 1300, ["tts chỉ câu đã sửa → mix", ("miễn phí, không trừ thêm credit", 400, GRAY, 16)], h=74)
    s.poly([(W + 192, 1300), (1296, 1300), (1296, 990), (A + 192, 990)], end="open")
    # ổn
    s.poly([(U - 34, 1200), (60, 1200), (60, 1420), (U - 150, 1420)], end="open")
    s.text(70, 1190, "[ổn]", size=16, fill=GRAY)
    act(U, 1420, ["Tải video MP4"], w=300)
    s.line(U, 1450, U, 1478, end="open")
    s.end_dot(U, 1494)
    return s


# ============================================================ Hình 3.13 chuyển màn hình
def fig_screens() -> Svg:
    s = Svg(1344, 1180, "Sơ đồ chuyển màn hình của ứng dụng web")

    def zone(x, y, w, h, label, anchor="start"):
        s.rect(x, y, w, h, rx=16, fill=ZONE_FILL, stroke="#c9c9c4", sw=1.6, dash="7 6")
        lx = x + 28 if anchor == "start" else x + w - 28
        s.text(lx, y + 34, label, size=19, weight=600, anchor=anchor, fill="#555550")

    def scr(x, y, w, h, title, path, hl=False):
        if hl:
            s.rect(x, y, w, h, rx=12, fill=BLUE_FILL, stroke=BLUE, sw=2.5)
        else:
            s.rect(x, y, w, h, rx=12, fill=ZONE_FILL, stroke="#c4c3bd", sw=2)
        s.text(x + w / 2, y + h / 2 - 6, title, size=20, weight=700, anchor="middle")
        s.text(x + w / 2, y + h / 2 + 24, path, size=18, anchor="middle", fill="#555550")

    gray = "#a9a89f"
    # Khu công khai
    zone(28, 78, 1288, 168, "Khu công khai (luôn nền tối)")
    scr(70, 134, 284, 84, "Trang giới thiệu", "/")
    scr(410, 134, 284, 84, "Đăng nhập, tạo tài khoản", "/login")
    scr(990, 134, 298, 84, "Khảo sát nghe thử", "/eval/:setId (link chia sẻ)")
    s.line(354, 176, 408, 176, stroke=gray, end="open-gray")
    # Khu người dùng
    zone(28, 312, 1288, 486, "Khu người dùng: thanh trên có Logo, Dự án của tôi, Giọng đọc, Credit", anchor="end")
    s.poly([(552, 218), (552, 278), (200, 278), (200, 366)], stroke=gray, end="open-gray")
    s.text(375, 268, "đăng nhập xong", size=18, anchor="middle", fill="#555550")
    scr(56, 368, 288, 84, "Trang chủ", "/home")
    scr(371, 368, 288, 84, "Dự án của tôi", "/jobs")
    scr(686, 368, 288, 84, "Giọng đọc", "/voices")
    scr(1001, 368, 288, 84, "Credit", "/credits")
    scr(56, 524, 248, 98, "Tải lên và xử lý", "/jobs/new, /jobs/:id")
    s.line(162, 452, 162, 522, stroke=gray, end="open-gray")
    s.text(176, 494, "video mới", size=18, fill="#555550")
    scr(372, 524, 300, 98, "Trang video", "/jobs/:id/result", hl=True)
    s.line(304, 573, 370, 573, stroke=gray, end="open-gray")
    s.text(338, 646, "tự mở khi", size=16, anchor="middle", fill="#555550")
    s.text(338, 666, "lồng xong", size=16, anchor="middle", fill="#555550")
    s.line(515, 452, 515, 522, stroke=gray, end="open-gray")
    s.text(529, 494, "mở một video", size=18, fill="#555550")
    scr(742, 524, 300, 98, "Ngăn kéo Cài đặt", "nút Cài đặt trên trang video")
    s.line(672, 573, 740, 573, stroke=gray, end="open-gray")
    scr(742, 680, 260, 90, "Nhân vật và giọng", "/jobs/:id/speakers")
    scr(1030, 680, 260, 90, "Sửa phụ đề", "/jobs/:id/editor")
    s.line(872, 622, 872, 678, stroke=gray, end="open-gray")
    s.poly([(992, 622), (992, 650), (1160, 650), (1160, 678)], stroke=gray, end="open-gray")
    s.poly([(742, 740), (522, 740), (522, 624)], stroke=gray, dash="6 5", end="open-gray")
    s.text(548, 728, "← Về video", size=17, fill="#555550")
    s.text(1088, 570, "Xưng hô: sửa ngay", size=16, fill="#555550")
    s.text(1088, 592, "trong Sửa phụ đề", size=16, fill="#555550")
    # Khu quản trị
    zone(28, 840, 1288, 312, "Khu quản trị /admin/* (tải riêng khi cần)")
    scr(56, 896, 288, 84, "Đăng nhập quản trị", "/admin/login, mã 6 số")
    scr(399, 896, 288, 84, "Tổng quan", "/admin")
    s.line(344, 938, 397, 938, stroke=gray, end="open-gray")
    s.text(715, 944, "thanh bên quản trị dẫn tới mọi trang", size=18, fill="#555550")
    xs = [56, 371, 686, 1001]
    titles = [("Người dùng", "/admin/users"), ("Credit và giao dịch", "/admin/billing"),
              ("Khảo sát chất lượng", "/admin/eval"), ("Hệ thống", "/admin/system")]
    s.line(543, 980, 543, 1008, stroke=gray)
    s.line(200, 1008, 1145, 1008, stroke=gray)
    for x, (t, p) in zip(xs, titles):
        s.line(x + 144, 1008, x + 144, 1036, stroke=gray, end="open-gray")
        scr(x, 1038, 288, 84, t, p)
    return s


# ============================================================ Hình 3.14 khung Sửa phụ đề
def appbar(s: Svg, y=70) -> None:
    s.rect(42, y, 1260, 64, rx=16, fill="#ededeb", stroke=INK, sw=2)
    s.rect(64, y + 14, 172, 36, rx=8, fill="#d6deea", stroke=BLUE, sw=1.5)
    s.text(150, y + 39, "Lồng Tiếng Việt", size=18, weight=700, anchor="middle")
    s.text(262, y + 39, "Dự án của tôi · Giọng đọc · Credit", size=18)
    s.text(1280, y + 39, "sáng/tối · số dư credit · tài khoản", size=18, anchor="end", fill=GRAY)


def fig_editor() -> Svg:
    s = Svg(1344, 900, "Khung giao diện trang Sửa phụ đề (bố cục Kịch bản hai cột)")
    s.rect(42, 70, 1260, 800, rx=16)
    appbar(s)
    # đầu trang
    s.rect(70, 154, 140, 44, rx=10, fill="#ffffff", stroke="#c4c3bd", sw=1.6)
    s.text(140, 183, "← Về video", size=18, weight=700, anchor="middle")
    s.text(232, 174, "Sửa phụ đề", size=22, weight=800)
    s.text(232, 198, "Sửa lời Việt, nghe thử giọng mới; câu đã sửa được đọc lại khi tạo lại video", size=15,
           fill=GRAY)
    s.rect(890, 154, 390, 44, rx=10, fill=BLUE, stroke=BLUE, sw=1)
    s.text(1085, 183, "Tạo lại video với các thay đổi · Miễn phí", size=18, weight=700, anchor="middle",
           fill="#ffffff")
    # cột trái: video và trình phát
    s.rect(70, 222, 586, 330, rx=10, fill="#e6e6e4", stroke="#c4c3bd", sw=1.6)
    s.text(86, 250, "Video và trình phát", size=17, fill=GRAY)
    s.polygon([(343, 340), (393, 367), (343, 394)], fill="#55554f", stroke="#55554f", sw=1)
    s.text(363, 450, "lời gốc", size=17, anchor="middle")
    s.text(363, 476, "phụ đề tiếng Việt", size=18, weight=700, anchor="middle")
    s.line(70, 498, 656, 498, stroke="#c4c3bd", sw=1.2)
    s.text(86, 532, "▶ 0:12 / 5:12 · Tiếng Việt / Tiếng gốc · Phụ đề · Âm lượng · Phóng to", size=15, fill=GRAY)
    # cột trái: dòng thời gian
    s.rect(70, 572, 586, 276, rx=10, fill="#ffffff", stroke="#c4c3bd", sw=1.6)
    s.text(86, 602, "Dòng thời gian: mỗi nhân vật một track", size=17, weight=700)
    s.line(206, 622, 640, 622, stroke="#e2e2df", sw=1.2)
    rows = [("Lão Trương", 656, "#f7cdb9", "#e46c3c", [(214, 270), (352, 430), (560, 612)]),
            ("Cô Lan", 702, "#bfe6d4", "#3aa77a", [(280, 342), (452, 548)])]
    for name, y, fill, stroke, spans in rows:
        s.text(86, y + 6, name, size=16)
        for a, b in spans:
            s.rect(a, y - 11, b - a, 22, rx=5, fill=fill, stroke=stroke, sw=1.4)
        s.line(206, y + 22, 640, y + 22, stroke="#ecece9", sw=1)
    s.text(86, 754, "Âm thanh nền", size=16)
    s.rect(214, 738, 418, 22, rx=6, fill="#e8e8e5", stroke="#c4c3bd", sw=1.2)
    s.line(391, 630, 391, 772, stroke=BLUE, sw=2.5)
    s.text(86, 802, "Bấm vào đâu trên dòng thời gian, câu ở chỗ đó", size=15, fill=GRAY)
    s.text(86, 826, "mở ngay ở cột phải và video tua tới đó", size=15, fill=GRAY)
    # cột phải: kịch bản
    s.rect(688, 222, 586, 626, rx=10, fill="#ffffff", stroke="#c4c3bd", sw=1.6)
    s.text(706, 256, "Phụ đề tiếng Việt · 142 câu · 3 câu hơi dài", size=17, weight=700)
    s.rect(1166, 234, 92, 34, rx=8, fill="#ffffff", stroke="#c4c3bd", sw=1.5)
    s.text(1212, 257, "Xưng hô", size=16, anchor="middle")
    s.line(688, 280, 1274, 280, stroke="#e2e2df", sw=1.2)
    s.rect(689, 281, 584, 46, rx=0, fill="#f4f4f2", stroke="#f4f4f2", sw=0)
    s.text(706, 310, "Còn 3 câu hơi dài", size=16, weight=700, fill="#8a4a06")
    s.rect(1076, 289, 182, 30, rx=8, fill="#ffffff", stroke="#c4c3bd", sw=1.4)
    s.text(1167, 309, "Rút gọn giúp tôi", size=15, anchor="middle")
    s.line(688, 327, 1274, 327, stroke="#e2e2df", sw=1.2)
    s.text(706, 360, "0:08", size=15, fill=GRAY)
    s.text(790, 360, "Lời Việt chữ lớn như kịch bản", size=18)
    s.text(790, 384, "lời gốc nhỏ bên dưới", size=14, fill=GRAY)
    # câu đang mở
    s.rect(700, 402, 562, 330, rx=10, fill="#eef3fa", stroke=BLUE, sw=1.6)
    s.text(716, 432, "Lão Trương ▾  0:12–0:15", size=17, weight=700)
    s.text(1246, 432, "Đã lưu · Giữ tiếng gốc", size=14, fill=GRAY, anchor="end")
    s.text(716, 466, "Xưng hô", size=15, weight=700)
    s.rect(790, 448, 330, 28, rx=14, fill="#ffffff", stroke="#c4c3bd", sw=1.3)
    s.text(804, 467, "với Cô Lan: gọi “cô” · xưng “tôi” ▾", size=14)
    s.rect(716, 484, 530, 26, rx=13, fill="#ffffff", stroke="#e2e2df", sw=1.2)
    s.text(730, 502, "▶ Tiếng gốc · nghe đoạn gốc, lời gốc bên dưới", size=14, fill=GRAY)
    s.rect(716, 514, 530, 26, rx=13, fill="#ffffff", stroke="#e2e2df", sw=1.2)
    s.text(730, 532, "▶ Tiếng Việt · nghe giọng Việt của câu", size=14, fill=GRAY)
    s.rect(716, 542, 530, 54, rx=8, fill="#ffffff", stroke="#c4c3bd", sw=1.5)
    s.text(730, 574, "ô Lời tiếng Việt", size=16, fill=GRAY)
    s.rect(716, 606, 530, 8, rx=4, fill="#e4e4e1", stroke="#e4e4e1", sw=0)
    s.rect(716, 606, 380, 8, rx=4, fill="#3aa77a", stroke="#3aa77a", sw=0)
    w = s.chip(716, 626, "Vừa khít · 9 / 9 âm tiết", "#dff3e9", "#1d7a50")
    s.chip(716 + w + 8, 626, "Cần đọc lại giọng", "#f4f4f2", "#55554f")
    s.rect(716, 664, 530, 52, rx=8, fill="#fff4e5", stroke="#f0c48a", sw=1.2)
    s.text(730, 686, "Thẻ cờ của máy, ví dụ Hơi dài", size=15, weight=700, fill="#8a4a06")
    s.text(730, 706, "mỗi thẻ có nút riêng", size=14, fill=GRAY)
    s.rect(1086, 676, 146, 28, rx=8, fill="#ffffff", stroke="#c4c3bd", sw=1.3)
    s.text(1159, 695, "Rút gọn giúp tôi", size=14, anchor="middle")
    s.text(706, 766, "0:15", size=15, fill=GRAY)
    s.text(790, 766, "Câu tiếp theo", size=18)
    s.text(790, 790, "lời gốc", size=14, fill=GRAY)
    s.line(700, 806, 1262, 806, stroke="#ecece9", sw=1)
    s.text(706, 834, "0:19", size=15, fill=GRAY)
    s.text(790, 834, "…", size=18)
    # bấm dòng thời gian mở câu ở cột phải
    s.poly([(391, 630), (391, 612), (672, 612), (672, 420), (696, 420)], stroke=BLUE, sw=1.8, dash="6 5",
           end="filled")
    return s


# ============================================================ Hình 3.15 trang video khi mở nút Cài đặt
def fig_result() -> Svg:
    s = Svg(1344, 840, "Khung giao diện trang video khi mở nút Cài đặt")
    s.rect(42, 70, 1260, 690, rx=16)
    appbar(s)
    # đầu trang: kết quả và nút Cài đặt
    s.circle(98, 186, 26, fill="#1f9d63", stroke="#1f9d63")
    s.poly([(86, 187), (95, 196), (111, 177)], stroke="#ffffff", sw=3.5)
    s.text(140, 180, "Đã lồng tiếng xong", size=22, weight=800)
    s.text(140, 205, "Tiếng Anh → Tiếng Việt · 5:12", size=16, fill=GRAY)
    s.rect(1124, 162, 150, 44, rx=10, fill="#e8f0fb", stroke=BLUE, sw=1.8)
    s.text(1199, 191, "⚙ Cài đặt", size=18, weight=700, anchor="middle")
    # thông báo câu nên xem lại
    s.rect(70, 230, 850, 54, rx=10, fill="#e8f0fb", stroke="#b8cdea", sw=1.4)
    s.text(88, 263, "Máy đánh dấu 7 câu nên xem lại", size=17, weight=700)
    s.rect(756, 240, 150, 34, rx=8, fill="#ffffff", stroke="#c4c3bd", sw=1.4)
    s.text(831, 263, "Xem các câu này", size=15, anchor="middle")
    # trình phát
    s.rect(70, 312, 790, 420, rx=12, fill="#ffffff", stroke="#c4c3bd", sw=1.6)
    s.text(90, 346, "Xem video lồng tiếng", size=18, weight=700)
    s.rect(90, 364, 750, 348, rx=10, fill="#1d1d1f", stroke="#1d1d1f", sw=1)
    s.polygon([(445, 500), (495, 527), (445, 554)], fill="#e6e6e4", stroke="#e6e6e4", sw=1)
    s.text(465, 660, "lời gốc", size=16, anchor="middle", fill="#d6d6d2")
    s.text(465, 686, "phụ đề tiếng Việt", size=18, weight=700, anchor="middle", fill="#ffffff")
    s.rect(624, 378, 200, 34, rx=17, fill="#3a3a3d", stroke="#3a3a3d", sw=1)
    s.text(724, 401, "Tiếng Việt · Tiếng gốc", size=15, anchor="middle", fill="#ffffff")
    # tải về
    s.rect(890, 312, 384, 420, rx=12, fill="#ffffff", stroke="#c4c3bd", sw=1.6)
    s.text(910, 346, "Tải về", size=18, weight=700)
    s.rect(910, 364, 344, 194, rx=10, fill="#e6e6e4", stroke="#e6e6e4", sw=1)
    s.text(910, 596, "Video lồng tiếng Việt", size=17, weight=700)
    s.text(910, 622, "phim_mau_01_vi.mp4 · 48,2 MB", size=15, fill=GRAY)
    s.rect(910, 662, 344, 48, rx=10, fill=BLUE, stroke=BLUE, sw=1)
    s.text(1082, 693, "Tải video MP4", size=17, weight=700, anchor="middle", fill="#ffffff")
    # hàng biểu tượng bật ra dưới nút Cài đặt
    s.rect(1000, 216, 274, 72, rx=14, fill="#ffffff", stroke="#9a9993", sw=1.6)
    xs = [1016, 1072, 1150, 1206]
    for i, x in enumerate(xs):
        hl = i == 0
        s.rect(x, 230, 44, 44, rx=10, fill="#e8f0fb" if hl else "#f4f4f2",
               stroke=BLUE if hl else "#d8d7d2", sw=1.4)
        s.text(x + 22, 259, "①②③④"[i], size=20, weight=700, anchor="middle")
    s.line(1132, 232, 1132, 272, stroke="#d8d7d2", sw=1.4)
    s.rect(950, 296, 176, 32, rx=8, fill="#1d1d1f", stroke="#1d1d1f", sw=1)
    s.text(1038, 318, "Nhân vật và giọng", size=15, weight=700, anchor="middle", fill="#ffffff")
    # chú thích các biểu tượng
    s.text(42, 796, "Chỉnh sửa: ① Nhân vật và giọng · ② Sửa phụ đề và xưng hô.   Làm lại: ③ Nhận lại nhân vật · ④ Dịch lại cả video.",
           size=16, weight=700)
    s.text(42, 822, "Rê chuột vào biểu tượng để hiện tên; ③ và ④ hiện giá và hỏi xác nhận trước khi chạy lại.",
           size=15, fill=GRAY)
    return s


FIGS = {
    "image1": fig_usecase,
    "image8": fig_sequence,
    "image9": fig_state,
    "image10": fig_activity,
    "image13": fig_screens,
    "image14": fig_editor,
    "image15": fig_result,
}

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, fn in FIGS.items():
        svg = fn()
        (OUT / f"{name}.svg").write_text(svg.render(), encoding="utf-8")
        print(name, svg.width, svg.height)
