"""Hình 2.18 bản Excalidraw — sơ đồ kiến trúc tổng quan (Chương II mục 2.2.1).

Phần trên: ba tầng client – server. Phần dưới: khối pipeline AI (lõi dubcore) – phần chi tiết bên trong worker,
thuộc tầng ứng dụng – bốn lớp theo luồng gọi. Các số ①–④ đánh dấu bốn mẫu kiến trúc bổ trợ, chú giải ở cuối hình.

Chạy: python kien_truc_excalidraw.py <thư mục ra>  → kien_truc_tong_quan.skeleton.json (dạng skeleton của Excalidraw)
Dựng: node excalidraw_render.cjs <skeleton.json> <thư mục ra>  → .excalidraw (mở được trên excalidraw.com), .svg, .png
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
FONT = 2  # Excalidraw không có Roboto: excalidraw_render.cjs thay ô Helvetica (2) bằng Roboto (docs/diagrams/fonts)
LINE = 1.25
INK, GRAY, RED = "#1e1e1e", "#495057", "#c92a2a"
BLUE, LIGHT, BAND = "#a5d8ff", "#d0ebff", "#f8f9fa"
X0, X1 = 200, 1420

els: list[dict] = []


def rect(x, y, w, h, text=None, bg="#ffffff", size=18, dash=False, stroke=INK, sw=1, valign="middle", rough=1):
    e = {"type": "rectangle", "x": x, "y": y, "width": w, "height": h, "backgroundColor": bg, "fillStyle": "solid",
         "strokeColor": stroke, "strokeWidth": sw, "roughness": rough, "roundness": {"type": 3},
         "strokeStyle": "dashed" if dash else "solid"}
    if text:
        e["label"] = {"text": text, "fontSize": size, "fontFamily": FONT, "lineHeight": LINE, "verticalAlign": valign,
                      "strokeColor": INK}
    els.append(e)


def text(x, y, t, size=18, color=INK, align="left"):
    els.append({"type": "text", "x": x, "y": y, "text": t, "fontSize": size, "fontFamily": FONT, "lineHeight": LINE,
                "strokeColor": color, "textAlign": align})


def arrow(pts, dash=False, sw=2, both=False):
    x, y = pts[0]
    els.append({"type": "arrow", "x": x, "y": y, "points": [[px - x, py - y] for px, py in pts],
                "strokeColor": INK, "strokeWidth": sw, "roughness": 1,
                "strokeStyle": "dashed" if dash else "solid", "endArrowhead": "arrow",
                "startArrowhead": "arrow" if both else None})


def band(y1, y2, label):
    rect(10, y1, 1430, y2 - y1, bg=BAND, stroke="#ced4da", rough=0)
    text(25, (y1 + y2) / 2 - 14 * label.count("\n") - 14, label, size=20, color=GRAY)


# ------------------------------------------------------------------ tiêu đề
text(20, 0, "Sơ đồ kiến trúc tổng quan của hệ thống ViDub", size=32)
text(20, 52, "Hệ thống client – server ba tầng", size=22, color=GRAY)

# ------------------------------------------------------------------ tầng trình bày
band(90, 290, "Tầng\ntrình bày")
rect(X0, 105, X1 - X0, 170, bg="#ffffff")
text(X0 + 20, 115, "Trình duyệt: ứng dụng web React một trang", size=22)
bw = (X1 - X0 - 80) / 3
for i, t in enumerate(["Khu người dùng\nlồng tiếng, sửa, giọng, credit",
                       "Khu quản trị\nngười dùng, giao dịch, hệ thống",
                       "Trang khảo sát MOS\ncông khai, chấm điểm nghe thử"]):
    rect(X0 + 20 + i * (bw + 20), 155, bw, 100, t, bg=BLUE, size=20)

# ------------------------------------------------------------------ tầng ứng dụng
band(290, 800, "Tầng\nứng dụng")
arrow([(600, 275), (600, 345)], both=True)
text(615, 293, "HTTPS: REST API (JSON) và luồng tiến độ SSE", size=17, color=GRAY)
rect(X0, 345, 960, 60, "Nginx: cổng vào, phục vụ giao diện, chuyển yêu cầu tới API", size=20)
rect(1190, 306, 230, 100, "Cổng thanh toán SePay\n(hệ thống ngoài)\nbáo tiền vào qua webhook", size=17, dash=True)
arrow([(1190, 375), (1162, 375)])
arrow([(420, 405), (420, 440)])
# API server
rect(X0, 440, 500, 340)
text(X0 + 20, 452, "API server (FastAPI)   ①", size=22)
for i, t in enumerate(["Router\nnhận yêu cầu HTTP, kiểm quyền và dữ liệu",
                       "Nghiệp vụ\nđiều phối job, sổ credit, thanh toán, xác thực",
                       "Truy cập dữ liệu\ncác lớp mô hình ORM"]):
    rect(X0 + 20, 495 + i * 97, 460, 75, t, bg=LIGHT, size=17)
    if i:
        arrow([(X0 + 250, 495 + i * 97 - 22), (X0 + 250, 495 + i * 97)], sw=1)
# Máy chủ thư SMTP (Hình 4.1): API gửi thư đặt lại mật khẩu
rect(1225, 470, 195, 100, "Máy chủ thư SMTP\n(hệ thống ngoài)\nthư đặt lại mật khẩu", size=17, dash=True)
arrow([(680, 440), (680, 422), (1320, 422), (1320, 470)])
# Worker
rect(760, 440, 440, 340)
text(780, 452, "Worker (Celery)   ②", size=22)
for i, t in enumerate(["worker-cpu\nkhâu extract và mix",
                       "worker-gpu\n5 khâu dùng GPU, tác vụ lẻ từng câu",
                       "StageRunner\nchạy mỗi khâu trong một tiến trình con"]):
    rect(780, 495 + i * 97, 400, 75, t, bg=LIGHT, size=17)

# ------------------------------------------------------------------ tầng dữ liệu
# Mỗi kho nối với cả API server và worker (II.32, 15/12/2026). Ba chỗ giao nhau là tất yếu khi hai khối trên
# cùng nối ba kho dưới; đường đi theo làn ngang để dễ đọc. Redis là Redis Stream: worker XADD, API XREAD.
band(800, 1050, "Tầng\ndữ liệu")
DB_Y = 920
for x, w, t in [(X0, 360, "PostgreSQL 16\ntài khoản, job, câu thoại,\ncredit, đơn mua, khảo sát"),
                (620, 300, "Redis   ②\nhàng đợi tác vụ,\nsự kiện tiến độ"),
                (1010, 300, "Kho tệp\nvideo, âm thanh, job.json,\ngiọng mẫu, video kết quả")]:
    rect(x, DB_Y, w, 110, t, bg=BLUE, size=18)
LANE_A, LANE_W = 832, 880                    # làn của API → Kho tệp và Worker → PostgreSQL
# API server ↔ PostgreSQL
arrow([(300, 780), (300, DB_Y)], both=True)
text(312, 840, "đọc, ghi", size=17, color=GRAY)
# API server ↔ Redis
arrow([(650, 780), (650, DB_Y)], both=True)
text(540, 788, "đẩy tác vụ,\nnhận tiến độ", size=15, color=GRAY)
# API server ↔ Kho tệp
arrow([(690, 780), (690, LANE_A), (1040, LANE_A), (1040, DB_Y)], both=True)
text(905, 800, "lưu video tải lên, đọc kết quả", size=15, color=GRAY)
# Worker ↔ PostgreSQL
arrow([(790, 780), (790, LANE_W), (520, LANE_W), (520, DB_Y)], both=True)
text(400, 886, "đọc, ghi", size=15, color=GRAY)
# Worker ↔ Redis
arrow([(880, 780), (880, DB_Y)], both=True)
text(888, 842, "nhận tác vụ,\nghi tiến độ", size=15, color=GRAY)
# Worker ↔ Kho tệp
arrow([(1170, 780), (1170, DB_Y)], both=True)
text(1180, 850, "đọc, ghi tệp", size=15, color=GRAY)

# ------------------------------------------------------------------ khối pipeline AI
top = 1090
rect(10, top, 1430, 840, bg="transparent", sw=2, dash=True)
text(30, top + 12, "Khối pipeline AI (lõi dubcore): phần chi tiết bên trong worker, thuộc tầng ứng dụng", size=22)
text(30, top + 42, "4 lớp theo luồng gọi từ trên xuống", size=18, color=GRAY)
# worker chạy lõi


# lớp 1
band(top + 70, top + 210, "Lớp 1\nLõi điều phối  ④")
w4 = (X1 - X0 - 3 * 20) / 4
for i, t in enumerate(["Điểm vào\nchạy đúng một khâu theo tên", "Registry adapter\ntên adapter → lớp, môi trường",
                       "Cấu hình pipeline\nadapter mặc định, tham số", "Giao diện chung\nđọc, ghi job.json"]):
    rect(X0 + i * (w4 + 20), top + 90, w4, 100, t, bg=LIGHT, size=18)
# worker chạy lõi (vẽ sau dải nền để không bị che)
arrow([(1200, 760), (1400, 760), (1400, top)])          # đi lề phải để không cắt các đường của tầng dữ liệu
text(1322, 940, "worker\nchạy lõi", size=15, color=GRAY)
# lõi đọc ghi kho tệp
gx = X0 + 3 * (w4 + 20) + w4 / 2
arrow([(gx, top + 90), (gx, DB_Y + 110)], both=True)
text(gx + 12, top + 10, "đọc, ghi job.json,\ntệp âm thanh", size=15, color=GRAY)

# cột theo khâu
n, g = 7, 22
cw = (X1 - X0 - (n - 1) * g) / n
cx = [X0 + i * (cw + g) for i in range(n)]

# lớp 2
band(top + 210, top + 360, "Lớp 2\nBảy khâu xử lý\n(tuần tự)  ③")
arrow([(X0 + w4 / 2, top + 190), (X0 + w4 / 2, top + 240)])
stages = [("extract", "tách âm thanh"), ("separate", "tách giọng nói"), ("asr", "nhận dạng lời"),
          ("diarize", "gán người nói"), ("translate", "dịch, xưng hô"), ("tts", "sinh giọng Việt"),
          ("mix", "trộn, ghép video")]
for i, (a, b) in enumerate(stages):
    rect(cx[i], top + 240, cw, 95, f"{a}\n{b}", bg=BLUE, size=18)
    if i:
        arrow([(cx[i] - g, top + 287), (cx[i], top + 287)], sw=1)

# lớp 3
band(top + 360, top + 560, "Lớp 3\nAdapter\n(plug-in)  ④")
adapters = ["ffmpeg_extract", "roformer\ndự phòng:\ndemucs", "faster_whisper\n+ căn mốc\ntừng từ",
            "moss\n+ embedding\ngiọng, LLM\nđọc kịch bản", "llm_api\nthay thế:\nqwen25,\nnllb200",
            "indextts25_vi\n+ điều khiển\nthời lượng,\ngiám khảo\nnghe lại", "ffmpeg_mix"]
for i, t in enumerate(adapters):
    arrow([(cx[i] + cw / 2, top + 335), (cx[i] + cw / 2, top + 395)], sw=1)
    rect(cx[i], top + 395, cw, 145, t, size=16)

# lớp 4
band(top + 560, top + 780, "Lớp 4\nMô hình AI\ntrọng số tải sẵn,\nmôi trường riêng")
models = [("FFmpeg", False), ("BS-RoFormer\nhtdemucs", False), ("Whisper\nlarge-v3", False),
          ("MOSS\nTranscribe-\nDiarize,\nWavLM,\nECAPA-TDNN", False),
          ("Dịch vụ LLM\nGemini Flash\nqua\nOpenRouter\n(hệ thống\nngoài)", True),
          ("IndexTTS 2.5\nfine-tune\ntiếng Việt,\nPhoWhisper", False), ("FFmpeg", False)]
for i, (t, ext) in enumerate(models):
    arrow([(cx[i] + cw / 2, top + 540), (cx[i] + cw / 2, top + 590)], sw=1)
    rect(cx[i], top + 590, cw, 175, t, bg="#ffffff" if ext else LIGHT, size=16, dash=ext)
# diarize cũng gọi LLM
arrow([(cx[3] + cw, top + 500), (cx[4] - 11, top + 500), (cx[4] - 11, top + 620), (cx[4], top + 620)],
      dash=True, sw=1)
text(30, top + 795, "Luồng gọi đi từ trên xuống. Khâu và adapter dùng giao diện chung, registry và hàm đọc ghi job.json"
     " do lõi (lớp 1) cung cấp:\nquan hệ lõi – plug-in, không phải phân lớp chặt.", size=16, color=GRAY)

# ------------------------------------------------------------------ chú giải bốn mẫu
ly = 1955
rect(10, ly, 1430, 165, bg="#fff5f5", stroke=RED, rough=0)
text(30, ly + 14, "Bốn mẫu kiến trúc bổ trợ", size=20, color=RED)
text(30, ly + 46,
     "① Kiến trúc phân lớp trong API server: router → nghiệp vụ → truy cập dữ liệu\n"
     "② Hàng đợi thông điệp (producer – consumer): API server đẩy tác vụ vào Redis, worker lấy ra chạy\n"
     "③ Xử lý tuần tự theo lô (batch sequential, biến thể của pipes and filters): bảy khâu chạy nối tiếp,"
     " dùng chung job.json\n"
     "④ Kiến trúc plug-in (microkernel): lõi + registry; mỗi mô hình AI là một plug-in, hiện thực bằng mẫu thiết kế"
     " Adapter",
     size=17)

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "kien_truc_tong_quan.skeleton.json").write_text(json.dumps(els, ensure_ascii=False, indent=1),
                                                           encoding="utf-8")
    print("skeleton", len(els))
