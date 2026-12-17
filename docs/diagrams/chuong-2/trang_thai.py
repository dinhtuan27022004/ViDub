"""Hình 2.23 — biểu đồ trạng thái của Job (Chương II mục 2.3.5).

Sáu trạng thái của job, gom vào hai trạng thái hợp thành: "Chưa kết thúc" (queued, running, awaiting_review — huỷ từ biên)
và "Đã dừng" (cancelled, failed, completed — chạy lại, xoá từ biên); awaiting_review còn chạy lại và xoá riêng.
Nhãn ghi bằng lời, không ghi đường dẫn API hay tên tín hiệu hệ điều hành. 15/12/2026: điều kiện canh gác loại trừ
nhau theo orchestrator (_advance_running, _dub_blocker, dispatch_next) và [chưa lưu trữ] ở chạy lại (jobs.archived).

Chạy: python trang_thai.py <thư mục ra>  → trang_thai.svg
Chụp PNG: node render.cjs <thư mục ra> (bản render của chuong-3 với deviceScaleFactor 2; cần PW_MODULE, FONT_DIR).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chuong-3"))
from svgkit import GRAY, INK, Svg  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")


def fig_state() -> Svg:
    s = Svg(1344, 908, None)
    s.text(44, 42, "Biểu đồ trạng thái của đối tượng Job", size=24, weight=700)

    def state(x, y, w, h, name, sub):
        s.rect(x, y, w, h, rx=22)
        s.text(x + w / 2, y + 42, name, size=21, weight=700, anchor="middle")
        s.text(x + w / 2, y + 74, sub, size=18, anchor="middle", fill=GRAY)

    def composite(x, y, w, h, name):
        s.rect(x, y, w, h, rx=30, fill="#f6f6f4", sw=2)
        s.text(x + 24, y + 32, name, size=19, weight=700)

    def label(x, y, rows, anchor="middle"):
        for i, r in enumerate(rows):
            s.text(x, y + 22 * i, r, size=18 if i == 0 else 16, anchor=anchor, fill=INK if i == 0 else GRAY)

    # trạng thái hợp thành
    composite(30, 76, 1080, 404, "Chưa kết thúc")
    composite(250, 580, 920, 220, "Đã dừng")
    state(70, 300, 240, 100, "queued", "chờ tới lượt")
    state(560, 300, 260, 100, "running", "do: chạy khâu kế tiếp")
    state(580, 130, 320, 100, "awaiting_review", "chờ sửa trước khi lồng")
    state(290, 650, 240, 100, "cancelled", "đã huỷ")
    state(590, 650, 240, 100, "failed", "một khâu lỗi")
    state(890, 650, 250, 100, "completed", "có video kết quả")

    # khởi đầu → queued
    s.dot(240, 540)
    s.line(240, 528, 240, 402, end="open")
    label(256, 530, ["tạo job", "/ giữ tạm credit"], anchor="start")
    # queued → running
    s.line(310, 350, 558, 350, end="open")
    label(434, 378, ["tới lượt", "[không job nào running", "và không bị chặn trước tts]"])
    # running tự lặp
    s.poly([(820, 322), (868, 322), (868, 372), (822, 372)], end="open")
    label(882, 340, ["khâu xong [còn khâu,", "không bị chặn trước tts]", "/ đẩy khâu kế"], anchor="start")
    # running → awaiting_review
    s.line(700, 300, 700, 232, end="open")
    label(714, 252, ["khâu xong [bị chặn trước tts]", "/ ghi lý do dừng"], anchor="start")
    # queued → awaiting_review (tới lượt chạy lại từ tts nhưng gặp chỗ chặn ngay)
    s.poly([(260, 300), (260, 212), (578, 212)], end="open")
    label(424, 236, ["tới lượt", "[không job nào running", "và bị chặn trước tts]", "/ ghi lý do dừng"])
    # awaiting_review → queued: hai chuyển riêng, vì điều kiện canh gác chỉ thuộc chạy lại
    s.poly([(580, 150), (130, 150), (130, 298)], end="open")
    s.text(145, 141, "chạy lại [khâu bắt đầu không quá translate]", size=17)
    s.poly([(580, 186), (190, 186), (190, 298)], end="open")
    s.text(205, 177, "tiếp tục lồng tiếng (từ tts)", size=17)
    # running → completed
    s.poly([(785, 400), (785, 450), (1015, 450), (1015, 648)], end="open")
    label(1030, 520, ["mix xong", "/ chốt credit (nếu có)"], anchor="start")
    # running → failed
    s.line(710, 400, 710, 648, end="open")
    label(724, 520, ["khâu lỗi", "/ hoàn credit nếu", "bật tự hoàn"], anchor="start")
    # Chưa kết thúc → cancelled (chuyển từ biên trạng thái hợp thành)
    s.line(410, 480, 410, 648, end="open")
    label(424, 512, ["huỷ", "/ dừng khâu nếu đang chạy,", "hoàn credit nếu bật tự hoàn"], anchor="start")
    # Đã dừng → queued: chạy lại
    s.poly([(250, 700), (130, 700), (130, 402)], end="open")
    label(28, 726, ["chạy lại", "[chưa lưu trữ]", "/ lượt mới, giữ tạm", "credit (nếu có phí)"], anchor="start")
    # xoá job → trạng thái kết thúc
    fx, fy = 1265, 690
    s.end_dot(fx, fy)
    s.line(1170, fy, fx - 18, fy, end="open")
    label(1210, fy - 16, ["xoá job"])
    s.poly([(900, 150), (fx, 150), (fx, fy - 18)], end="open")
    label(fx - 12, 390, ["xoá job", "/ hoàn credit"], anchor="end")
    # chú thích điều kiện canh gác (loại trừ nhau) và cờ lưu trữ
    s.rect(30, 822, 1284, 70, rx=0, fill="#ececea", stroke="#c9c9c4", sw=1.5)
    s.lines(46, 850, ["bị chặn trước tts: khâu kế tiếp là tts nhưng adapter TTS chưa sẵn sàng, có câu sai thời gian hoặc nhân vật chưa có giọng.",
                      "lưu trữ: cờ của job do dọn sâu đặt (không phải trạng thái); job đã lưu trữ không sửa, không chạy lại được."],
            size=16, anchor="start", gap=26)
    return s


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    svg = fig_state()
    (OUT / "trang_thai.svg").write_text(svg.render(), encoding="utf-8")
    print("trang_thai", svg.width, svg.height)
