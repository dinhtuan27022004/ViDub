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
    s.text(1088, 570, "Cách xưng hô: ngăn kéo", size=16, fill="#555550")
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
    s.rect(64, y + 14, 98, 36, rx=8, fill="#d6deea", stroke=BLUE, sw=1.5)
    s.text(113, y + 39, "ViDub", size=18, weight=700, anchor="middle")
    s.text(192, y + 39, "Dự án của tôi · Giọng đọc · Credit", size=18)
    s.text(1280, y + 39, "sáng/tối · số dư credit · tài khoản", size=18, anchor="end", fill=GRAY)


def fig_editor() -> Svg:
    s = Svg(1344, 900, "Khung giao diện trang Sửa phụ đề (bố cục Bảng)")
    s.rect(42, 70, 1260, 800, rx=16)
    appbar(s)
    # thanh công cụ của trang
    s.rect(70, 154, 140, 44, rx=10, fill="#ffffff", stroke="#c4c3bd", sw=1.6)
    s.text(140, 183, "← Về video", size=18, weight=700, anchor="middle")
    s.text(232, 174, "Sửa phụ đề", size=22, weight=800)
    s.text(232, 198, "Sửa lời Việt, nghe thử giọng mới; câu đã sửa được đọc lại khi tạo lại video", size=15,
           fill=GRAY)
    s.rect(970, 154, 310, 44, rx=10, fill=BLUE, stroke=BLUE, sw=1)
    s.text(1125, 183, "Tạo lại video với các thay đổi", size=18, weight=700, anchor="middle", fill="#ffffff")
    # thanh của danh sách
    s.text(70, 246, "Phụ đề tiếng Việt · 142 câu · 7 câu nên xem lại", size=18, weight=600)
    s.rect(780, 224, 96, 34, rx=8, fill="#ffffff", stroke="#c4c3bd", sw=1.5)
    s.text(828, 247, "Xưng hô", size=16, anchor="middle")
    s.text(896, 247, "Bố cục:", size=16, fill=GRAY)
    for x, w, t, on in ((960, 84, "Bảng", True), (1046, 104, "Kịch bản", False), (1152, 100, "Từng câu", False)):
        s.rect(x, 224, w, 34, rx=8, fill="#e4e4e1" if on else "#ffffff", stroke="#c4c3bd", sw=1.5)
        s.text(x + w / 2, 247, t, size=16, weight=700 if on else 400, anchor="middle")
    # video
    s.rect(70, 278, 566, 318, rx=10, fill="#e6e6e4", stroke="#c4c3bd", sw=1.6)
    s.text(86, 306, "Video và trình phát (Tiếng Việt / Tiếng gốc)", size=17, fill=GRAY)
    s.polygon([(336, 410), (386, 437), (336, 464)], fill="#55554f", stroke="#55554f", sw=1)
    s.text(353, 540, "lời gốc", size=17, anchor="middle")
    s.text(353, 566, "phụ đề tiếng Việt", size=18, weight=700, anchor="middle")
    # bảng câu
    s.rect(664, 278, 610, 318, rx=10, fill="#ffffff", stroke="#c4c3bd", sw=1.6)
    s.text(680, 306, "Thời gian", size=17, weight=700)
    s.text(800, 306, "Phụ đề tiếng Việt (kèm lời gốc)", size=17, weight=700)
    s.text(1262, 306, "Lồng tiếng", size=17, weight=700, anchor="end")
    s.line(664, 320, 1274, 320, stroke="#e2e2df", sw=1.2)
    s.text(680, 348, "00:12 · câu đã có giọng Việt", size=16, fill=GRAY)
    s.rect(665, 362, 608, 168, rx=0, fill="#eef3fa", stroke="#eef3fa", sw=0)
    s.text(680, 388, "Câu đang mở: khung sửa ngay trong bảng", size=17, weight=700)
    w = s.chip(680, 400, "Máy đã sửa", "#dfeafb", "#1f5fb8")
    s.chip(680 + w + 8, 400, "Giọng đọc chưa khớp lời", "#fdf0dc", "#8a4a06")
    s.rect(680, 440, 460, 44, rx=8, fill="#ffffff", stroke="#c4c3bd", sw=1.5)
    s.text(694, 468, "ô Lời tiếng Việt, báo độ dài câu", size=16, fill=GRAY)
    s.text(680, 516, "Dùng lại bản trước · Rút gọn giúp tôi · Tạo giọng mới và nghe thử · Giữ tiếng gốc",
           size=14, fill=GRAY)
    s.line(664, 530, 1274, 530, stroke="#e2e2df", sw=1.2)
    s.text(680, 556, "00:19 · câu tiếp theo", size=16, fill=GRAY)
    s.text(680, 584, "Alt + ↑/↓: câu trước, câu sau", size=15, fill=GRAY)
    # dòng thời gian
    s.rect(70, 618, 1204, 230, rx=10, fill="#ffffff", stroke="#c4c3bd", sw=1.6)
    s.text(86, 648, "Dòng thời gian: mỗi nhân vật một track, Âm thanh nền ở cuối", size=17, weight=700)
    rows = [("Lão Trương", 690, "#f7cdb9", "#e46c3c", [(248, 372), (530, 690), (920, 1026)]),
            ("Cô Lan", 734, "#bfe6d4", "#3aa77a", [(388, 506), (724, 894)])]
    for name, y, fill, stroke, spans in rows:
        s.text(86, y + 6, name, size=17)
        for a, b in spans:
            s.rect(a, y - 11, b - a, 22, rx=5, fill=fill, stroke=stroke, sw=1.4)
        s.line(240, y + 22, 1258, y + 22, stroke="#ecece9", sw=1)
    s.text(86, 800, "Âm thanh nền", size=17)
    s.rect(248, 784, 1004, 22, rx=6, fill="#e8e8e5", stroke="#c4c3bd", sw=1.2)
    s.line(583, 668, 583, 830, stroke=BLUE, sw=2.5)
    return s


# ============================================================ Hình 3.15 trang video và ngăn kéo Cài đặt
def fig_result() -> Svg:
    s = Svg(1344, 860, "Khung giao diện trang video và ngăn kéo Cài đặt")
    s.rect(42, 70, 1260, 770, rx=16)
    appbar(s)
    # đầu trang
    s.circle(98, 186, 26, fill="#1f9d63", stroke="#1f9d63")
    s.poly([(86, 187), (95, 196), (111, 177)], stroke="#ffffff", sw=3.5)
    s.text(140, 180, "Đã lồng tiếng xong", size=22, weight=800)
    s.text(140, 205, "Tiếng Anh → Tiếng Việt · 5:12", size=16, fill=GRAY)
    s.rect(640, 162, 130, 44, rx=10, fill="#ffffff", stroke="#c4c3bd", sw=1.6)
    s.text(705, 191, "⚙ Cài đặt", size=18, weight=700, anchor="middle")
    s.rect(70, 230, 700, 54, rx=10, fill="#e8f0fb", stroke="#b8cdea", sw=1.4)
    s.text(88, 263, "Máy đánh dấu 7 câu nên xem lại", size=17, weight=700)
    s.rect(610, 240, 146, 34, rx=8, fill="#ffffff", stroke="#c4c3bd", sw=1.4)
    s.text(683, 263, "Xem các câu này", size=15, anchor="middle")
    s.rect(70, 302, 700, 400, rx=12, fill="#1d1d1f", stroke="#1d1d1f", sw=1)
    s.polygon([(398, 470), (448, 497), (398, 524)], fill="#e6e6e4", stroke="#e6e6e4", sw=1)
    s.text(420, 640, "lời gốc", size=16, anchor="middle", fill="#d6d6d2")
    s.text(420, 666, "phụ đề tiếng Việt", size=18, weight=700, anchor="middle", fill="#ffffff")
    s.rect(88, 318, 196, 34, rx=17, fill="#3a3a3d", stroke="#3a3a3d", sw=1)
    s.text(186, 341, "Tiếng Việt · Tiếng gốc", size=15, anchor="middle", fill="#ffffff")
    s.rect(70, 720, 700, 96, rx=12, fill="#ffffff", stroke="#c4c3bd", sw=1.6)
    s.text(90, 756, "Tải về", size=18, weight=700)
    s.text(90, 786, "phim_mau_01_vi.mp4 · 48,2 MB", size=16, fill=GRAY)
    s.rect(610, 746, 140, 44, rx=10, fill=BLUE, stroke=BLUE, sw=1)
    s.text(680, 775, "Tải MP4", size=17, weight=700, anchor="middle", fill="#ffffff")
    # lớp mờ và ngăn kéo
    s.rect(43, 135, 1258, 704, rx=0, fill="#000000", stroke="none", sw=0, opacity=0.08)
    s.rect(800, 135, 500, 704, rx=0, fill="#ffffff", stroke="#c4c3bd", sw=1.6)
    s.text(828, 178, "Cài đặt video", size=22, weight=800)
    s.text(1272, 178, "×", size=24, anchor="end", fill=GRAY)

    def section(y, t):
        s.text(828, y, t, size=13, weight=800, fill=GRAY)

    def item(y, title, hint):
        s.rect(828, y, 444, 56, rx=12, fill="#ffffff", stroke="#c4c3bd", sw=1.4)
        s.text(846, y + 24, title, size=17, weight=700)
        s.text(846, y + 45, hint, size=14, fill=GRAY)
        s.text(1252, y + 35, "›", size=24, anchor="end", fill=GRAY)

    section(214, "CHỈNH SỬA")
    item(224, "Nhân vật và giọng", "Đổi tên, chọn giọng, gộp hoặc tách nhân vật")
    item(288, "Sửa phụ đề", "Sửa lời Việt, nghe thử, rút gọn câu dài")
    item(352, "Cách xưng hô", "Sửa cách gọi nhau, máy dịch lại câu liên quan")
    section(436, "CÂU NÊN XEM LẠI")
    s.text(828, 462, "Máy đánh dấu 7 câu nên xem lại:", size=15, weight=700)
    s.lines(842, 486, ["• 2 câu giọng đọc chưa khớp lời", "• 3 câu xưng hô có thể chưa khớp",
                       "• 2 câu dài so với lúc nhân vật nói"], size=14, anchor="start", gap=21)
    s.rect(828, 546, 150, 32, rx=8, fill="#ffffff", stroke="#c4c3bd", sw=1.4)
    s.text(903, 567, "Xem các câu này", size=14, anchor="middle")
    section(612, "LÀM LẠI")
    item(622, "Nhận lại nhân vật", "Nhận lại người nói, dịch và lồng lại · miễn phí")
    item(686, "Dịch lại cả video", "Đọc lại kịch bản, dịch và lồng lại · miễn phí")
    s.line(800, 756, 1300, 756, stroke="#e2e2df", sw=1.2)
    s.rect(828, 772, 444, 46, rx=10, fill="#9fbbe3", stroke="#9fbbe3", sw=1)
    s.text(1050, 801, "Tạo lại video với các thay đổi", size=17, weight=700, anchor="middle", fill="#ffffff")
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
