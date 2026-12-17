"""Hình 2.18 — sơ đồ kiến trúc tổng quan (Chương II mục 2.2.1).

Phần trên: ba tầng client – server (trình bày, ứng dụng, dữ liệu). Phần dưới: khối pipeline AI (lõi dubcore) bốn lớp
theo chiều phụ thuộc, lớp trên gọi lớp dưới: điều phối lõi → bảy khâu → adapter → mô hình AI. Các cột của lớp 2–4
thẳng hàng theo từng khâu. Không ghi đường dẫn mã nguồn.

Chạy: python kien_truc_tong_quan.py <thư mục ra>  → kien_truc_tong_quan.svg
Chụp PNG: node render.cjs <thư mục ra> (bản render của chuong-3 với deviceScaleFactor 2; cần PW_MODULE, FONT_DIR).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chuong-3"))
from svgkit import GRAY, INK, ZONE_FILL, Svg  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
BLUE = "#7cc5f6"
LIGHT = "#dbeefc"
X0, X1 = 180, 1300  # vùng nội dung
LX = 100  # tâm cột nhãn tầng/lớp


def band(s: Svg, y1, y2, rows, fill=ZONE_FILL):
    s.rect(30, y1, 1284, y2 - y1, rx=0, fill=fill, stroke="#d6d5cf", sw=1.2)
    mid = (y1 + y2) / 2
    gap = 24
    top = mid - (len(rows) - 1) * gap / 2 + 6
    for i, r in enumerate(rows):
        s.text(LX, top + i * gap, r, size=18 if i == 0 else 15, weight=700 if i == 0 else 400, anchor="middle",
               fill=INK if i == 0 else GRAY)


def box(s: Svg, x, y, w, h, rows, fill="#ffffff", dash=None, bold_first=True, size=16, rx=10):
    s.rect(x, y, w, h, rx=rx, fill=fill, stroke=INK, sw=1.6, dash=dash)
    gap = size + 6
    top = y + h / 2 - (len(rows) - 1) * gap / 2 + size * 0.35
    for i, r in enumerate(rows):
        first = i == 0 and bold_first
        s.text(x + w / 2, top + i * gap, r, size=size + (1 if first else -1), weight=700 if first else 400,
               anchor="middle", fill=INK if first else GRAY)


def note(s: Svg, x, y, text, anchor="start"):
    s.text(x, y, text, size=14, anchor=anchor, fill=GRAY)


def fig() -> Svg:
    s = Svg(1344, 1650, None)
    s.text(44, 42, "Sơ đồ kiến trúc tổng quan của hệ thống ViDub", size=24, weight=700)

    # ================================================================ ba tầng client – server
    s.text(30, 86, "Hệ thống client – server ba tầng", size=17, weight=700, fill=GRAY)
    # tầng trình bày
    band(s, 98, 268, ["Tầng", "trình bày"])
    s.rect(X0, 110, X1 - X0, 146, rx=12, fill="#ffffff", stroke=INK, sw=1.8)
    s.text(X0 + 20, 140, "Trình duyệt: ứng dụng web React một trang", size=18, weight=700)
    w = (X1 - X0 - 40 - 40) / 3
    for i, rows in enumerate([["Khu người dùng", "lồng tiếng, sửa, giọng, credit"],
                              ["Khu quản trị", "người dùng, giao dịch, hệ thống"],
                              ["Trang khảo sát MOS", "công khai, chấm điểm nghe thử"]]):
        box(s, X0 + 20 + i * (w + 20), 158, w, 84, rows, fill=BLUE)
    # tầng ứng dụng
    band(s, 268, 640, ["Tầng", "ứng dụng"])
    s.line(600, 256, 600, 304, start="open", end="open", sw=1.8)
    note(s, 614, 286, "HTTPS: REST API (JSON) và luồng tiến độ SSE")
    box(s, X0, 304, 870, 50, ["Nginx: cổng vào, phục vụ giao diện, chuyển yêu cầu tới API"], size=16)
    box(s, 1080, 296, 220, 112, ["Cổng thanh toán", "SePay (hệ thống ngoài)", "báo tiền vào qua webhook"],
        dash="7 5", size=15)
    s.line(1080, 329, 1052, 329, end="open", sw=1.6)
    s.line(400, 354, 400, 384, end="open", sw=1.8)
    # API server
    s.rect(X0, 384, 440, 236, rx=12, fill="#ffffff", stroke=INK, sw=1.8)
    s.text(X0 + 220, 412, "API server (FastAPI)", size=18, weight=700, anchor="middle")
    for i, rows in enumerate([["Router", "nhận yêu cầu HTTP, kiểm quyền và dữ liệu"],
                              ["Nghiệp vụ", "điều phối job, sổ credit, thanh toán, xác thực"],
                              ["Truy cập dữ liệu", "các lớp mô hình ORM"]]):
        box(s, X0 + 16, 426 + i * 64, 408, 56, rows, fill=LIGHT, size=15, rx=8)
    # Worker
    s.rect(650, 384, 400, 236, rx=12, fill="#ffffff", stroke=INK, sw=1.8)
    s.text(850, 412, "Worker (Celery)", size=18, weight=700, anchor="middle")
    for i, rows in enumerate([["worker-cpu", "khâu extract và mix"],
                              ["worker-gpu", "5 khâu dùng GPU, tác vụ lẻ từng câu"],
                              ["StageRunner", "chạy mỗi khâu trong một tiến trình con"]]):
        box(s, 666, 426 + i * 64, 368, 56, rows, fill=LIGHT, size=15, rx=8)
    # tầng dữ liệu
    band(s, 640, 840, ["Tầng", "dữ liệu"])
    stores = [(X0, 320, ["PostgreSQL 16", "tài khoản, job, câu thoại,", "credit, đơn mua, khảo sát"]),
              (530, 300, ["Redis", "hàng đợi tác vụ,", "sự kiện tiến độ"]),
              (860, 290, ["Kho tệp", "video, âm thanh, job.json,", "giọng mẫu, video kết quả"])]
    for x, w_, rows in stores:
        s.rect(x, 712, w_, 108, rx=0, fill=BLUE, stroke=INK, sw=1.6)
        s.parts.append(f'<ellipse cx="{x + w_ / 2}" cy="712" rx="{w_ / 2}" ry="14" fill="{BLUE}" stroke="{INK}"'
                       ' stroke-width="1.6"/>')
        s.parts.append(f'<path d="M{x},820 A{w_ / 2},14 0 0 0 {x + w_},820" fill="{BLUE}" stroke="{INK}"'
                       ' stroke-width="1.6"/>')
        s.rect(x + 1, 806, w_ - 2, 14, rx=0, fill=BLUE, stroke=BLUE, sw=0)
        s.parts.append(f'<path d="M{x},820 A{w_ / 2},14 0 0 0 {x + w_},820" fill="none" stroke="{INK}"'
                       ' stroke-width="1.6"/>')
        gap = 22
        for i, r in enumerate(rows):
            s.text(x + w_ / 2, 752 + i * gap, r, size=17 if i == 0 else 15, weight=700 if i == 0 else 400,
                   anchor="middle")
    # nối tầng ứng dụng – dữ liệu
    s.line(330, 620, 330, 696, end="open", sw=1.6)
    note(s, 340, 664, "đọc, ghi")
    s.line(560, 620, 600, 696, end="open", sw=1.6)
    note(s, 494, 664, "đẩy tác vụ", anchor="end")
    s.line(760, 696, 760, 620, end="open", sw=1.6)
    note(s, 772, 664, "nhận tác vụ, ghi tiến độ")
    s.line(980, 620, 980, 696, end="open", sw=1.6)
    note(s, 992, 664, "đọc, ghi tệp")

    # ================================================================ khối pipeline AI bốn lớp
    top = 870
    s.rect(24, top, 1296, 762, rx=14, fill="none", stroke=INK, sw=2.2)
    s.text(44, top + 34, "Khối pipeline AI (lõi dubcore) – 4 lớp, lớp trên gọi lớp dưới", size=19, weight=700)
    # worker gọi lõi
    s.poly([(1050, 588), (1230, 588), (1230, 910)], end="open", sw=2)
    note(s, 1218, 900, "worker chạy từng khâu bằng tiến trình con", anchor="end")
    # lớp 1
    band(s, 912, 1052, ["Lớp 1", "Điều phối lõi"], fill="#f4f4f2")
    w4 = (X1 - X0 - 3 * 16) / 4
    for i, rows in enumerate([["Điểm vào", "chạy đúng một khâu theo tên"],
                              ["Registry adapter", "tên adapter → lớp, môi trường"],
                              ["Cấu hình pipeline", "adapter mặc định, tham số"],
                              ["job.json", "dữ liệu chung của một job"]]):
        box(s, X0 + i * (w4 + 16), 948 if i < 3 else 948, w4, 88, rows, fill=LIGHT)
    # cột theo khâu
    n, g = 7, 21
    cw = (X1 - X0 - (n - 1) * g) / n
    cx = [X0 + i * (cw + g) for i in range(n)]
    # lớp 2
    band(s, 1052, 1192, ["Lớp 2", "Bảy khâu xử lý"], fill="#f4f4f2")
    s.line(X0 + w4 / 2, 1036, X0 + w4 / 2, 1076, end="open", sw=1.8)
    stages = [("extract", "tách âm thanh"), ("separate", "tách giọng nói"), ("asr", "nhận dạng lời"),
              ("diarize", "gán người nói"), ("translate", "dịch, xưng hô"), ("tts", "sinh giọng Việt"),
              ("mix", "trộn, ghép video")]
    for i, (a, b) in enumerate(stages):
        box(s, cx[i], 1078, cw, 92, [a, b], fill=BLUE)
        if i:
            s.line(cx[i] - g + 2, 1124, cx[i] - 2, 1124, end="open", sw=1.6)
    # lớp 3
    band(s, 1192, 1392, ["Lớp 3", "Adapter", "giao diện chung"], fill="#f4f4f2")
    adapters = [["ffmpeg_extract"], ["roformer", "dự phòng: demucs"], ["faster_whisper", "+ căn mốc từng từ"],
                ["moss", "+ embedding giọng,", "LLM đọc kịch bản"], ["llm_api", "thay thế: qwen25,", "nllb200"],
                ["indextts25_vi", "+ điều khiển", "thời lượng,", "giám khảo nghe lại"], ["ffmpeg_mix"]]
    for i, rows in enumerate(adapters):
        s.line(cx[i] + cw / 2, 1170, cx[i] + cw / 2, 1238, end="open", sw=1.6)
        box(s, cx[i], 1238, cw, 136, rows, size=14)
    # lớp 4
    band(s, 1392, 1600, ["Lớp 4", "Mô hình AI", "trọng số tải sẵn,", "môi trường riêng"], fill="#f4f4f2")
    models = [(["FFmpeg"], None), (["BS-RoFormer", "htdemucs"], None), (["Whisper", "large-v3"], None),
              (["MOSS", "Transcribe-", "Diarize", "WavLM,", "ECAPA-TDNN"], None),
              (["Dịch vụ LLM", "Gemini Flash", "qua OpenRouter", "(hệ thống ngoài)"], "7 5"),
              (["IndexTTS 2.5", "fine-tune", "tiếng Việt", "PhoWhisper"], None), (["FFmpeg"], None)]
    for i, (rows, dash) in enumerate(models):
        s.line(cx[i] + cw / 2, 1374, cx[i] + cw / 2, 1420, end="open", sw=1.6)
        box(s, cx[i], 1420, cw, 162, rows, fill="#ffffff" if dash else LIGHT, dash=dash, size=14)
    # diarize cũng gọi LLM
    s.poly([(cx[3] + cw, 1330), (cx[4] - 8, 1330), (cx[4] - 8, 1436), (cx[4], 1436)], end="open", sw=1.4,
           dash="6 5")
    return s


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    svg = fig()
    (OUT / "kien_truc_tong_quan.svg").write_text(svg.render(), encoding="utf-8")
    print("kien_truc_tong_quan", svg.width, svg.height)
