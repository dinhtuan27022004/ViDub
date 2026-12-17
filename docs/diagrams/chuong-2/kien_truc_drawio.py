"""Hình 2.18 bản draw.io — sơ đồ kiến trúc tổng quan (Chương II mục 2.2.1), chữ Roboto.

Phần trên: ba tầng client – server. Phần dưới: khối pipeline AI (lõi dubcore) – phần chi tiết bên trong worker,
thuộc tầng ứng dụng – bốn lớp theo luồng gọi. Mũi tên một đầu: bên gọi → bên được gọi (giữa bảy khâu: thứ tự chạy);
hai đầu: dữ liệu đi cả hai chiều; nét đứt: dùng thêm thành phần ngoài luồng chính.

Chạy: python kien_truc_drawio.py <thư mục ra>  → kien_truc_tong_quan.drawio (mở, sửa được bằng draw.io)
Dựng: node drawio_render.cjs <tệp .drawio> <tệp .png>
Đã sửa tay trong draw.io thì chỉ chạy bước dựng; chạy lại script này sẽ ghi đè tệp .drawio.
"""
from __future__ import annotations

import sys
from html import escape
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import quoteattr

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
W, H = 1200, 1616                        # khung ảnh trong tệp Word phải cùng tỉ lệ này
X0, X1 = 160, 1180
INK, GRAY = "#1F2937", "#4B5563"
BLUE, LIGHT, WHITE, BAND = "#BBDDF8", "#E3F1FC", "#FFFFFF", "#F5F7FA"
CALL = "#1D4ED8"                         # đường worker gọi lõi: điểm bắt đầu của khối pipeline
EDGE, BAND_EDGE = "#3B6E9C", "#CBD2DA"
FONT = "fontFamily=Roboto;fontSource=" + quote("https://fonts.googleapis.com/css?family=Roboto:400,700", safe="") + ";"

cells: list[str] = []


def _id() -> str:
    return f"n{len(cells) + 2}"


def _html(t: str, bold_first: bool) -> str:
    lines = [escape(s) for s in t.split("\n")]
    if bold_first:
        lines[0] = f"<b>{lines[0]}</b>"
    return "<br>".join(lines)


def node(x, y, w, h, t="", fill=WHITE, stroke=EDGE, size=17, dash=False, sw=1.2, bold=True, color=INK,
         align="center", valign="middle", arc=10, pad=2, extra="") -> str:
    i = _id()
    style = (f"rounded=1;absoluteArcSize=1;arcSize={arc * 2};whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};"
             f"strokeWidth={sw};fontSize={size};fontColor={color};align={align};verticalAlign={valign};spacing={pad};"
             + ("dashed=1;dashPattern=6 4;" if dash else "") + FONT + extra)
    cells.append(f'<mxCell id="{i}" value={quoteattr(_html(t, bold))} style="{style}" vertex="1" parent="1">'
                 f'<mxGeometry x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" as="geometry"/></mxCell>')
    return i


def text(x, y, w, h, t, size=17, color=INK, bold=False, align="left", valign="top") -> str:
    i = _id()
    style = (f"text;html=1;whiteSpace=wrap;strokeColor=none;fillColor=none;align={align};verticalAlign={valign};"
             f"spacing=0;fontSize={size};fontColor={color};" + FONT)
    cells.append(f'<mxCell id="{i}" value={quoteattr(_html(t, bold))} style="{style}" vertex="1" parent="1">'
                 f'<mxGeometry x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" as="geometry"/></mxCell>')
    return i


def edge(a, b, out, into, via=(), label="", at=(0.0, 0, 0), both=False, dash=False, sw=1.6, size=15, align="left",
         color=INK):
    """out, into: điểm ra/vào theo tỉ lệ trên ô. at = (vị trí dọc đường -1..1, lệch x, lệch y) của nhãn."""
    i = _id()
    style = (f"edgeStyle=orthogonalEdgeStyle;rounded=1;arcSize=10;html=1;jumpStyle=arc;jumpSize=10;strokeColor={color};"
             f"strokeWidth={sw};endArrow=block;endFill=1;endSize=6;startSize=6;"
             f"exitX={out[0]:.5g};exitY={out[1]:.5g};exitDx=0;exitDy=0;entryX={into[0]:.5g};entryY={into[1]:.5g};entryDx=0;entryDy=0;"
             f"fontSize={size};fontColor={GRAY};labelBackgroundColor=none;align={align};verticalAlign=middle;"
             + ("startArrow=block;startFill=1;" if both else "") + ("dashed=1;dashPattern=5 4;" if dash else "") + FONT)
    pts = "".join(f'<mxPoint x="{x:g}" y="{y:g}"/>' for x, y in via)
    pts = f'<Array as="points">{pts}</Array>' if via else ""
    cells.append(f'<mxCell id="{i}" value={quoteattr(_html(label, False))} style="{style}" edge="1" parent="1" source="{a}" target="{b}">'
                 f'<mxGeometry x="{at[0]:g}" relative="1" as="geometry">{pts}<mxPoint x="{at[1]:g}" y="{at[2]:g}" as="offset"/>'
                 f'</mxGeometry></mxCell>')


def band(y1, y2, label, inset=0):
    i = node(10 + inset, y1, 1180 - 2 * inset, y2 - y1, fill=BAND, stroke=BAND_EDGE, sw=1, arc=12)
    text(25, y1, 133, y2 - y1, label, size=17 if inset else 18, color=GRAY, bold=True, valign="middle")
    return i


# ------------------------------------------------------------------ tiêu đề
text(14, 4, 640, 36, "Sơ đồ kiến trúc tổng quan của hệ thống ViDub", size=28, bold=True)
text(14, 44, 600, 26, "Hệ thống client – server ba tầng", size=20, color=GRAY)
text(640, 10, 548, 44, "Mũi tên một đầu: bên gọi → bên được gọi (giữa bảy khâu: thứ tự chạy)\n"
     "Mũi tên hai đầu: dữ liệu đi hai chiều. Nét đứt: dùng thêm, ngoài luồng chính", size=15, color=GRAY, align="right")

# ------------------------------------------------------------------ dải nền
band(80, 250, "Tầng trình bày")
band(250, 690, "Tầng ứng dụng")
band(690, 905, "Tầng dữ liệu")
T = 930
pipe = node(10, T, 1180, 682, fill=WHITE, stroke=INK, sw=1.8, dash=True, arc=12)
band(T + 65, T + 175, "Lớp 1\nLõi chạy khâu", 7)
band2 = band(T + 175, T + 295, "Lớp 2\nBảy khâu xử lý\n(tuần tự)", 7)
band(T + 295, T + 455, "Lớp 3\nAdapter\n(plug-in)", 7)
band(T + 455, T + 628, "Lớp 4\nMô hình AI\ntrọng số tải sẵn,\nmôi trường riêng", 7)

# ------------------------------------------------------------------ tầng trình bày
web = node(X0, 92, X1 - X0, 146)
text(X0 + 16, 101, 700, 28, "Trình duyệt: ứng dụng web React một trang", size=20, bold=True)
bw = (X1 - X0 - 32 - 2 * 16) / 3
for k, t in enumerate(["Khu người dùng\nlồng tiếng, sửa, giọng, credit",
                       "Khu quản trị\nngười dùng, giao dịch, hệ thống",
                       "Trang khảo sát MOS\ncông khai, chấm điểm nghe thử"]):
    node(X0 + 16 + k * (bw + 16), 138, bw, 84, t, fill=BLUE, size=19)

# ------------------------------------------------------------------ tầng ứng dụng
NW = 770
nginx = node(X0, 302, NW, 50, "", size=19)
text(X0, 302, NW, 50, "<>", size=19)       # thay bên dưới: tên đậm, phần giải thích thường
cells[-1] = cells[-1].replace(quoteattr("&lt;&gt;"), quoteattr("<b>Nginx</b>: cổng vào, phục vụ giao diện, chuyển yêu cầu tới API")
                              ).replace("align=left;verticalAlign=top", "align=center;verticalAlign=middle")
edge(web, nginx, ((460 - X0) / (X1 - X0), 1), ((460 - X0) / NW, 0), both=True, size=16,
     label="HTTPS: REST API (JSON) và luồng tiến độ SSE", at=(0, 10, -1))
sepay = node(970, 274, 210, 82, "Cổng thanh toán SePay\n(hệ thống ngoài)\nbáo tiền vào qua webhook", size=16, dash=True)
edge(sepay, nginx, (0, (327 - 274) / 82), (1, 0.5))
AX, AW, AY, AH = X0, 400, 388, 290
WX, WW = 590, 340
api = node(AX, AY, AW, AH)
text(AX + 15, AY + 8, 340, 28, "API server (FastAPI)", size=20, bold=True)
edge(nginx, api, (200 / NW, 1), (0.5, 0), both=True)
prev = None
for k, t in enumerate(["Router\nnhận yêu cầu HTTP, kiểm quyền và dữ liệu",
                       "Nghiệp vụ\nđiều phối job, sổ credit, thanh toán, xác thực",
                       "Truy cập dữ liệu\ncác lớp mô hình ORM"]):
    n = node(AX + 15, AY + 42 + k * 82, AW - 30, 64, t, fill=LIGHT, size=17)
    if prev:
        edge(prev, n, (0.5, 1), (0.5, 0), sw=1.2)
    prev = n
smtp = node(970, 414, 210, 82, "Máy chủ thư SMTP\n(hệ thống ngoài)\nthư đặt lại mật khẩu", size=16, dash=True)
edge(api, smtp, (0.92, 0), (0.5, 0), via=[(AX + 0.92 * AW, 371), (1075, 371)])
worker = node(WX, AY, WW, AH)
text(WX + 15, AY + 8, 300, 28, "Worker (Celery)", size=20, bold=True)
for k, t in enumerate(["worker-cpu\nkhâu extract và mix",
                       "worker-gpu\n5 khâu dùng GPU, tác vụ lẻ từng câu",
                       "StageRunner\nchạy mỗi khâu trong một tiến trình con"]):
    runner = node(WX + 15, AY + 42 + k * 82, WW - 30, 64, t, fill=LIGHT, size=17)   # ô cuối: StageRunner

# ------------------------------------------------------------------ tầng dữ liệu
# Mỗi kho nối với cả API server và worker. Ba chỗ giao nhau là tất yếu; draw.io vẽ cầu vượt ở chỗ giao.
DY, DH = 792, 100
pg = node(160, DY, 280, DH, "PostgreSQL 16\ntài khoản, job, câu thoại,\ncredit, đơn mua, khảo sát", fill=BLUE, size=18)
rd = node(495, DY, 245, DH, "Redis\nhàng đợi tác vụ,\nsự kiện tiến độ", fill=BLUE, size=18)
fs = node(800, DY, 260, DH, "Kho tệp\nvideo, âm thanh, job.json,\ngiọng mẫu, video kết quả", fill=BLUE, size=18)
fa, fw = (lambda x: (x - AX) / AW), (lambda x: (x - WX) / WW)
edge(api, pg, (fa(240), 1), ((240 - 160) / 280, 0), both=True, label="đọc, ghi", at=(0, 8, 4))
edge(api, rd, (fa(515), 1), (20 / 245, 0), both=True)
edge(api, fs, (fa(545), 1), (30 / 260, 0), both=True, via=[(545, 734), (830, 734)])
edge(worker, pg, (fw(610), 1), (240 / 280, 0), both=True, via=[(610, 762), (400, 762)])
edge(worker, rd, (fw(645), 1), (150 / 245, 0), both=True)
edge(worker, fs, (fw(900), 1), (100 / 260, 0), both=True, label="đọc, ghi tệp", at=(0, 8, 4))
text(400, 704, 107, 40, "đẩy tác vụ,\nnhận tiến độ", size=15, color=GRAY, align="right")
text(409, 768, 80, 20, "đọc, ghi", size=15, color=GRAY)
text(779, 694, 118, 38, "lưu video tải lên,\nđọc kết quả", size=14, color=GRAY)
text(654, 746, 110, 40, "nhận tác vụ,\nghi tiến độ", size=15, color=GRAY)

# ------------------------------------------------------------------ khối pipeline AI
text(30, T + 9, 900, 26, "Khối pipeline AI (lõi dubcore): phần chi tiết bên trong worker, thuộc tầng ứng dụng", size=20, bold=True)
text(30, T + 37, 600, 22, "4 lớp theo luồng gọi từ trên xuống", size=17, color=GRAY)
# lớp 1: bộ chạy khâu đọc job.json (tuỳ chọn của job), tra danh mục adapter (registry); registry chọn adapter theo cấu hình.
# Khâu (lớp 2) lấy adapter qua registry và đọc, ghi job.json (nét đứt).
w4 = 229
gap = (X1 - X0 - 4 * w4) / 3
kx = [X0 + k * (w4 + gap) for k in range(4)]
core = [node(kx[k], T + 75, w4, 64, t, fill=BLUE if k == 2 else LIGHT, stroke=CALL if k == 2 else EDGE,
             sw=2.2 if k == 2 else 1.2, size=16, pad=0) for k, t in enumerate([
    "Tệp cấu hình\nkhâu nào dùng adapter nào", "Danh mục adapter\nregistry: tên → lớp, môi trường",
    "Bộ chạy khâu\nnhận tên khâu, chạy khâu đó", "Đọc, ghi dữ liệu job\ntệp job.json của từng job"])]
edge(core[2], core[3], (1, 0.5), (0, 0.5))
edge(core[2], core[1], (0, 0.5), (1, 0.5))
edge(core[1], core[0], (0, 0.5), (1, 0.5))
mid = [x + w4 / 2 for x in kx]
fb = [(x - 17) / 1166 for x in mid]
edge(core[2], band2, (0.5, 1), (fb[2], 0), label="gọi khâu", at=(0, 9, 0))
edge(band2, core[1], (fb[1], 0), (0.5, 1), label="khâu lấy adapter", at=(0, 9, 0), dash=True)
edge(band2, core[3], (fb[3], 0), (0.5, 1), label="khâu đọc, ghi", at=(0, 9, 0), dash=True, both=True)
edge(core[3], fs, ((1000 - kx[3]) / w4, 0), (200 / 260, 1), both=True)
text(1008, T + 14, 165, 40, "job.json và âm thanh\nlưu trong kho tệp", size=15, color=GRAY)
# worker (StageRunner) gọi thẳng vào bộ chạy khâu: đi qua khe giữa Redis và Kho tệp
edge(runner, core[2], ((770 - WX - 15) / (WW - 30), 1), ((770 - kx[2]) / w4, 0), sw=2.6, color=CALL)
text(779, T + 14, 150, 40, "worker gọi lõi,\nmỗi lần một khâu", size=15, color=CALL, bold=True)
cells[-1] = cells[-1].replace("&lt;/b&gt;&lt;br&gt;mỗi lần một khâu", "&lt;br&gt;mỗi lần một khâu&lt;/b&gt;")
# các cột theo khâu
g = 16
cw = (X1 - X0 - 6 * g) / 7
cx = [X0 + k * (cw + g) for k in range(7)]
stages = []
for k, (a, b) in enumerate([("extract", "tách âm thanh"), ("separate", "tách giọng nói"), ("asr", "nhận dạng lời"),
                            ("diarize", "gán người nói"), ("translate", "dịch, xưng hô"), ("tts", "sinh giọng Việt"),
                            ("mix", "trộn, ghép video")]):
    stages.append(node(cx[k], T + 199, cw, 74, f"{a}\n{b}", fill=BLUE, size=17, pad=0))
    if k:
        edge(stages[k - 1], stages[k], (1, 0.5), (0, 0.5), sw=1.2)
adapters = []
for k, t in enumerate(["ffmpeg_extract", "roformer\ndự phòng:\ndemucs", "faster_whisper\n+ căn mốc\ntừng từ",
                       "moss\n+ embedding\ngiọng, LLM\nđọc kịch bản", "llm_api\nthay thế:\nqwen25,\nnllb200",
                       "indextts25_vi\n+ điều khiển\nthời lượng,\ngiám khảo\nnghe lại", "ffmpeg_mix"]):
    adapters.append(node(cx[k], T + 318, cw, 120, t, size=16, pad=0))
    edge(stages[k], adapters[k], (0.5, 1), (0.5, 0), sw=1.2)
models = []
for k, (t, ext) in enumerate([("FFmpeg", False), ("BS-RoFormer\nhtdemucs", False), ("Whisper\nlarge-v3", False),
                              ("MOSS\nTranscribe-\nDiarize,\nWavLM,\nECAPA-TDNN", False),
                              ("Dịch vụ LLM\nGemini Flash\nqua OpenRouter\n(hệ thống\nngoài)", True),
                              ("IndexTTS 2.5\nfine-tune\ntiếng Việt,\nPhoWhisper", False), ("FFmpeg", False)]):
    models.append(node(cx[k], T + 480, cw, 134, t, fill=WHITE if ext else LIGHT, size=16, dash=ext, pad=0))
    edge(adapters[k], models[k], (0.5, 1), (0.5, 0), sw=1.2)
# khâu diarize dùng thêm adapter llm_api để LLM đọc kịch bản gán người nói (ADR 1017)
edge(stages[3], adapters[4], (0.8, 1), (0.2, 0), dash=True, sw=1.2,
     via=[(cx[3] + 0.8 * cw, T + 286), (cx[4] + 0.2 * cw, T + 286)])
text(30, T + 634, 1130, 40, "Luồng gọi đi từ trên xuống. Khâu và adapter dùng giao diện chung, registry và hàm đọc ghi job.json do lõi"
     " (lớp 1) cung cấp:\nquan hệ lõi – plug-in, không phải phân lớp chặt.", size=15, color=GRAY)

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    f = OUT / "kien_truc_tong_quan.drawio"
    f.write_text('<mxfile host="app.diagrams.net"><diagram id="kien-truc" name="Kiến trúc tổng quan">'
                 f'<mxGraphModel grid="1" gridSize="10" page="1" pageWidth="{W}" pageHeight="{H}" background="#FFFFFF"><root>'
                 '<mxCell id="0"/><mxCell id="1" parent="0"/>\n' + "\n".join(cells)
                 + "\n</root></mxGraphModel></diagram></mxfile>\n", encoding="utf-8")
    print(f, len(cells))
