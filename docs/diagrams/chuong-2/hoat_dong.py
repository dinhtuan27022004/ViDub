"""Biểu đồ hoạt động của quy trình lồng tiếng (Chương II mục 2.1.5, pha phân tích).

Ba làn theo bên tham gia nghiệp vụ: Người dùng, Hệ thống ViDub, Dịch vụ LLM — không ghi thành phần kỹ thuật.
Đủ ký hiệu UML: nút đầu, nút kết thúc, nút quyết định có điều kiện, nút hợp (merge) trước bước kiểm điều kiện lồng tiếp,
vùng có thể ngắt (interruptible region) cho trường hợp một khâu lỗi hoặc người dùng huỷ.

Chạy: python hoat_dong.py <thư mục ra>  → hoat_dong.svg
Chụp PNG: node render.cjs <thư mục ra> (bản render của chuong-3 với deviceScaleFactor 2; cần PW_MODULE, FONT_DIR).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chuong-3"))
from svgkit import GRAY, INK, Svg  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
W, H = 1344, 2030
LU, LS, LL = (30, 400), (400, 1000), (1000, 1314)  # làn: người dùng, hệ thống, LLM
U, S_, L = 215, 700, 1157                         # tâm các làn
ACT_FILL = "#eaf4fd"


def act(s: Svg, cx, cy, text, w=340):
    rows = text.split("\n")
    h = 56 if len(rows) == 1 else 64
    s.rect(cx - w / 2, cy - h / 2, w, h, rx=26, fill=ACT_FILL)
    top = cy - (len(rows) - 1) * 11 + 6
    for i, r in enumerate(rows):
        s.text(cx, top + 22 * i, r, size=17, anchor="middle")
    return h / 2


def diamond(s: Svg, cx, cy, r=18):
    s.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)], fill="#ffffff")


def guard(s: Svg, x, y, t, anchor="start"):
    s.text(x, y, t, size=16, anchor=anchor, fill=GRAY)


def fig() -> Svg:
    s = Svg(W, H, None)
    s.text(44, 42, "Biểu đồ hoạt động của quy trình lồng tiếng một video", size=24, weight=700)
    # làn
    top, head = 66, 50
    for (x1, x2), name in [(LU, "Người dùng"), (LS, "Hệ thống ViDub"), (LL, "Dịch vụ LLM (hệ thống ngoài)")]:
        s.rect(x1, top, x2 - x1, head, fill="#eeeeec", sw=1.6)
        s.rect(x1, top + head, x2 - x1, H - top - head - 20, fill="none", sw=1.6)
        s.text((x1 + x2) / 2, top + 32, name, size=18, weight=700, anchor="middle")

    # --- nhận video
    s.dot(U, 150)
    s.line(U, 162, U, 180, end="open")
    act(s, U, 208, "Tải video, chọn ngôn ngữ,\nbấm Bắt đầu lồng tiếng")
    s.poly([(U + 170, 208), (S_, 208), (S_, 270)], end="open")
    act(s, S_, 298, "Kiểm video, tính giá, kiểm số dư")
    s.line(S_, 326, S_, 352, end="open")
    diamond(s, S_, 370)
    s.line(S_ - 18, 370, U + 170, 370, end="open")
    guard(s, S_ - 26, 394, "[không hợp lệ hoặc thiếu credit]", anchor="end")
    act(s, U, 370, "Xem thông báo lỗi")
    s.line(U, 398, U, 432, end="open")
    s.end_dot(U, 450)
    s.line(S_, 388, S_, 410, end="open")
    guard(s, S_ + 12, 404, "[hợp lệ]")
    act(s, S_, 438, "Giữ tạm credit, tạo job")

    # --- vùng có thể ngắt: từ lúc job chờ lượt tới khi ghép xong, gồm cả bước người dùng sửa chỗ chặn
    # (job ở queued hoặc awaiting_review vẫn huỷ được, II.28)
    o = 86  # mọi bước sau "Chờ tới lượt" dời xuống o
    s.rect(46, 486, 1254, 750 + o, rx=26, fill="none", sw=1.6, dash="10 7")
    s.text(1284, 510, "vùng có thể ngắt", size=15, anchor="end", fill=GRAY)
    s.line(S_, 466, S_, 506, end="open")
    act(s, S_, 534, "Chờ tới lượt xử lý")
    s.line(S_, 562, S_, 506 + o, end="open")
    act(s, S_, 538 + o, "Tách âm thanh, tách giọng nói,\nnhận dạng lời")
    s.line(S_, 570 + o, S_, 596 + o, end="open")
    act(s, S_, 624 + o, "Gán người nói theo giọng")
    s.poly([(S_ + 170, 624 + o), (L, 624 + o), (L, 674 + o)], end="open")
    act(s, L, 708 + o, "Tìm tiếng không lời,\nthêm dấu câu, kết câu", w=280)
    s.poly([(L, 740 + o), (L, 752 + o), (S_, 752 + o), (S_, 760 + o)], end="open")
    act(s, S_, 794 + o, "Gán giọng có sẵn cho\nnhân vật thiếu giọng")
    s.poly([(S_ + 170, 794 + o), (L, 794 + o), (L, 850 + o)], end="open")
    act(s, L, 884 + o, "Chọn xưng hô, dịch,\nsoát bản dịch", w=280)
    # ba luồng (lồng tiếp sau dịch, tiếp tục sau khi sửa, tạo lại video) hợp lại trước bước kiểm điều kiện
    s.poly([(L, 916 + o), (L, 930 + o), (S_, 930 + o), (S_, 940 + o)], end="open")
    diamond(s, S_, 960 + o)
    s.line(S_, 978 + o, S_, 1010 + o, end="open")
    diamond(s, S_, 1030 + o)
    # chưa lồng tiếp được → người dùng sửa rồi quay về nút hợp (bước này nằm trong vùng có thể ngắt)
    s.line(S_ - 18, 1030 + o, U + 150, 1030 + o, end="open")
    guard(s, S_ - 30, 1016 + o, "[chưa lồng tiếp được]", anchor="end")
    act(s, U, 1030 + o, "Sửa chỗ chặn,\nbấm Tiếp tục lồng tiếng", w=300)
    s.poly([(U, 998 + o), (U, 960 + o), (S_ - 20, 960 + o)], end="open")
    # lồng tiếp được → sinh giọng
    s.line(S_, 1048 + o, S_, 1064 + o, end="open")
    guard(s, S_ + 12, 1060 + o, "[lồng tiếp được]")
    act(s, S_, 1098 + o, "Sinh giọng Việt, nghe lại,\nsinh lại câu đọc sai")
    s.line(S_, 1130 + o, S_, 1154 + o, end="open")
    act(s, S_, 1186 + o, "Trộn âm, giữ tiếng gốc,\nghép video và bản phụ đề")

    # --- kết thúc thành công
    s.line(S_ - 60, 1218 + o, S_ - 60, 1266 + o, end="open")
    act(s, 600, 1296 + o, "Chốt credit (nếu có), báo xong", w=310)
    # --- ngắt: khâu lỗi hoặc huỷ
    zx = 880
    s.poly([(zx, 1222 + o), (zx + 12, 1244 + o), (zx - 12, 1252 + o), (zx, 1268 + o)], end="open", sw=2)
    guard(s, zx - 20, 1254 + o, "khâu lỗi hoặc huỷ", anchor="end")
    act(s, zx, 1300 + o, "Dừng, hoàn credit\nnếu bật tự hoàn", w=190)
    s.line(zx, 1332 + o, zx, 1372 + o, end="open")
    s.end_dot(zx, 1390 + o)
    # --- người dùng xem, sửa, tạo lại
    s.poly([(600, 1324 + o), (600, 1344 + o), (U, 1344 + o), (U, 1360 + o)], end="open")
    act(s, U, 1388 + o, "Xem video và các câu\nnên xem lại")
    s.line(U, 1420 + o, U, 1442 + o, end="open")
    diamond(s, U, 1460 + o)
    s.line(U + 18, 1460 + o, 346, 1460 + o, end="open")
    s.end_dot(364, 1460 + o)
    guard(s, U + 26, 1484 + o, "[không sửa]")
    s.line(U, 1478 + o, U, 1506 + o, end="open")
    guard(s, U - 12, 1500 + o, "[cần sửa]", anchor="end")
    act(s, U, 1538 + o, "Mở câu: bấm trong danh sách\nhoặc bấm vào dòng thời gian")
    # nút hợp: quay lại sau khi Dịch vụ LLM dịch lại, rút gọn (II.10)
    my = 1604 + o
    s.line(U, 1570 + o, U, my - 18, end="open")
    diamond(s, U, my)
    s.line(U, my + 18, U, my + 36, end="open")
    ey = my + 68
    act(s, U, ey, "Sửa lời Việt, đổi xưng hô,\nnhờ dịch hoặc rút gọn câu", w=300)
    dy = ey + 82
    s.line(U, ey + 32, U, dy - 18, end="open")
    diamond(s, U, dy)
    # [chỉ lưu]: câu sửa đã lưu, người dùng dừng mà không tạo lại video (Hình 2.10: tạo lại là «extend»)
    s.line(U - 18, dy, 134, dy, end="open")
    s.end_dot(116, dy)
    guard(s, U - 14, dy + 34, "[chỉ lưu]", anchor="end")
    # [bấm Tạo lại video] → hệ thống tạo lượt chạy mới, quay về nút hợp trước bước kiểm điều kiện
    rx_ = S_ + 40  # dời sang phải để nhãn điều kiện không đè lên hoạt động
    s.line(U + 18, dy, rx_ - 130, dy, end="open")
    guard(s, 414, dy - 12, "[bấm Tạo lại video]")
    act(s, rx_, dy, "Tạo lượt chạy mới\ntừ khâu sinh giọng", w=260)
    s.poly([(rx_ + 130, dy), (980, dy), (980, 960 + o), (S_ + 20, 960 + o)], end="open")
    # [cần máy dịch lại, rút gọn] → Dịch vụ LLM → quay về nút hợp để người dùng xem lại
    ly = dy + 80
    s.poly([(U, dy + 18), (U, ly), (L - 140, ly)], end="open")
    guard(s, 414, ly - 12, "[cần máy dịch lại, rút gọn]")
    act(s, L, ly, "Dịch lại, rút gọn câu\ntheo yêu cầu", w=280)
    s.poly([(L, ly + 32), (L, ly + 60), (44, ly + 60), (44, my), (U - 18, my)], end="open")
    return s


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    svg = fig()
    (OUT / "hoat_dong.svg").write_text(svg.render(), encoding="utf-8")
    print("hoat_dong", svg.width, svg.height)
