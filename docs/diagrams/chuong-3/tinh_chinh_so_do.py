"""Hai sơ đồ của mục 3.6 (tinh chỉnh IndexTTS 2.5): quy trình tinh chỉnh và phần được học của mô-đun GPT.

Số liệu chép từ docs/finetune-indextts-tong-hop.md và các bảng 3.3–3.7, E.1, E.8 của quyển.
Chạy: python tinh_chinh_so_do.py <thư mục ra>  → tinh_chinh_quy_trinh.svg, tinh_chinh_lora.svg
Chụp PNG: node ../render_in.cjs <thư mục ra> (cần PW_MODULE).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from chu import ngat, rong  # noqa: E402
import svgkit  # noqa: E402
from svgkit import GRAY, INK, Svg  # noqa: E402

svgkit.FONT = "'Roboto', sans-serif"  # chu.py đo bề rộng theo Roboto

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
BLUE, ORANGE, SOFT, LANE = "#dcecfb", "#fde3d3", "#f0f0ee", "#f7f9fc"
BLUE_S, ORANGE_S, GRAY_S = "#257de0", "#d95f1e", "#9a998f"
W = 1120


def hop(s: Svg, x, y, w, h, title, rows, fill="#ffffff", stroke=BLUE_S, dash=None, size=20, sw=2.0):
    """Hộp có tiêu đề đậm và các đoạn chữ, tự ngắt dòng, căn giữa theo chiều dọc."""
    t = ngat(title, size + 2, w - 20, True)
    r = [q for x_ in rows for q in ngat(x_, size, w - 20)]
    s.rect(x, y, w, h, rx=12, fill=fill, stroke=stroke, sw=sw, dash=dash)
    n, gap = len(t) + len(r), size + 7
    top = y + h / 2 - (n - 1) * gap / 2 + size * 0.36
    for i, q in enumerate(t + r):
        dam = i < len(t)
        s.text(x + w / 2, top + i * gap, q, size=size + 2 if dam else size, weight=700 if dam else 400, anchor="middle")


def quy_trinh() -> Svg:
    s = Svg(W, 932, None)
    s.text(24, 42, "Quy trình tinh chỉnh IndexTTS 2.5 cho tiếng Việt", size=28, weight=700)
    lanes = [("1. Chuẩn bị dữ liệu", 66, 258), ("2. Huấn luyện mô hình đọc đúng tiếng Việt", 350, 258),
             ("3. Khắc phục mất cảm xúc, đánh giá và chọn mô hình", 634, 274)]
    for t, y, h in lanes:
        s.rect(14, y, W - 28, h, rx=14, fill=LANE, stroke="#cfd6df", sw=1.4)
        s.text(34 if y < 100 else 92, y + 34, t, size=23, weight=700, fill="#1d3a5c")
    g = 36

    def hang(y, h, items):
        w = (W - 28 - 40 - g * (len(items) - 1)) / len(items)
        for i, (t, rows, kw) in enumerate(items):
            x = 34 + i * (w + g)
            hop(s, x, y, w, h, t, rows, **kw)
            if i:
                s.line(x - g + 2, y + h / 2, x - 2, y + h / 2, end="filled")
        return w

    cam = dict(fill=ORANGE, stroke=ORANGE_S)
    xanh = dict(fill=BLUE)
    w4 = hang(120, 186, [
        ("Thu thập", ["viVoice, PhoAudiobook, ViMD", "446 865 câu"], {}),
        ("Lọc", ["độ dài, CER, UTMOS, số câu mỗi người nói", "còn 310 139 câu"], {}),
        ("Chia tập, ghép cặp", ["huấn~luyện 298~465~câu, 371~giờ", "592~951~cặp giọng~mẫu – câu~đích"], {}),
        ("Trích đặc trưng", ["token ngữ nghĩa, vectơ giọng, vectơ cảm xúc, token văn bản"], {})])
    w3 = hang(404, 186, [
        ("Kiểm chứng mã huấn luyện", ["sáu điều kiện trên CPU", "học thuộc 600 câu: CER 75,1 % → 6,0 %"], xanh),
        ("Lượt 1: chọn tốc độ học", ["5·10⁻⁵ tốt hơn 2·10⁻⁵", "CER dev 4,1 % so với 5,4 %"], xanh),
        ("Lượt 2: huấn luyện đủ 3 epoch", ["55 590 bước, 11,7 giờ", "chọn bước 28 000: đọc đúng nhưng mất cảm xúc"], xanh)])
    hang(690, 200, [
        ("Thử nguồn vectơ cảm xúc", ["lấy từ câu đích với xác suất p = 0,5 và p = 1,0"], cam),
        ("Lượt 3: p = 1,0", ["55 590 bước, 12,6 giờ", "chọn bước 40 000"], cam),
        ("Đánh giá", ["180 câu người nói chưa gặp, 86 câu ESD, 72 câu thoại phim"], {}),
        ("Đưa vào ViDub", ["gộp LoRA vào trọng số gốc, dùng làm mô hình TTS mặc định"], dict(fill="#ffffff", sw=3.2))])
    for y0, x0, y1, x1 in [(306, W - 34 - w4 / 2, 404, 64), (590, W - 34 - w3 / 2, 690, 64)]:
        ym = y0 + 31
        s.poly([(x0, y0), (x0, ym), (x1, ym), (x1, y1 - 2)], end="filled")
    return s


def lora() -> Svg:
    s = Svg(W, 900, None)
    s.text(24, 42, "Phần được học và phần giữ nguyên khi tinh chỉnh IndexTTS 2.5", size=28, weight=700)
    hoc = dict(fill=ORANGE, stroke=ORANGE_S, sw=2.4)
    giu = dict(fill=SOFT, stroke=GRAY_S)
    # đầu vào
    hop(s, 24, 80, 250, 84, "Văn bản tiếng Việt", [], stroke=INK)
    hop(s, 24, 420, 250, 84, "Giọng mẫu", ["một đoạn ngắn"], stroke=INK)
    hop(s, 24, 206, 250, 96, "Bộ tách token", ["giữ bộ từ vựng gốc"], **giu)
    hop(s, 24, 546, 250, 112, "Hai bộ mã hoá", ["giọng (CAMPPlus) và cảm xúc"], **giu)
    s.line(149, 164, 149, 204, end="filled")
    s.line(149, 504, 149, 544, end="filled")
    # mô-đun GPT
    gx, gw = 330, 470
    s.rect(gx, 80, gw, 650, rx=16, fill="#ffffff", stroke=INK, sw=2.2)
    s.text(gx + gw / 2, 116, "Mô-đun GPT: 814,8 triệu tham số gốc", size=23, weight=700, anchor="middle")
    s.text(gx + gw / 2, 146, "được học 197,1 triệu (gồm 31,5 triệu của LoRA)", size=20, anchor="middle", fill=GRAY)
    ix, iw = gx + 26, gw - 52
    hop(s, ix, 168, iw, 108, "Embedding token văn bản", ["77,5 triệu tham số", "và embedding mã \"vi\" (0,14 triệu)"], **hoc)
    s.line(gx + gw / 2, 276, gx + gw / 2, 304, end="filled")
    s.rect(ix, 306, iw, 228, rx=12, fill=SOFT, stroke=GRAY_S, sw=2)
    s.text(gx + gw / 2, 340, "24 khối Transformer", size=22, weight=700, anchor="middle")
    s.text(gx + gw / 2, 368, "trọng số gốc giữ nguyên", size=20, anchor="middle")
    hop(s, ix + 24, 388, iw - 48, 126, "LoRA hạng 64", ["4 lớp tuyến tính × 24 khối = 96 lớp", "31,5 triệu tham số, gộp vào trọng số gốc sau huấn luyện"], **hoc)
    hw = (iw - 18) / 2
    for cx in (ix + hw / 2, ix + hw + 18 + hw / 2):
        s.line(cx, 534, cx, 562, end="filled")
    hop(s, ix, 564, hw, 140, "Lớp dự đoán token văn bản", ["77,5 triệu"], **hoc)
    hop(s, ix + hw + 18, 564, hw, 140, "Lớp dự đoán token ngữ nghĩa", ["10,5 triệu"], **hoc)
    s.line(274, 222, ix - 2, 222, end="filled")
    s.poly([(274, 602), (302, 602), (302, 450), (ix - 2, 450)], end="filled")
    # đầu ra
    ox, ow = 860, 236
    hop(s, ox, 586, ow, 96, "Mô-đun S2M", ["ra phổ Mel"], **giu)
    hop(s, ox, 400, ow, 96, "Vocoder BigVGAN", ["ra sóng âm"], **giu)
    hop(s, ox, 226, ow, 84, "Giọng Việt", ["đúng chất giọng mẫu"], stroke=INK)
    s.line(ix + iw + 2, 634, ox - 2, 634, end="filled")
    s.line(ox + ow / 2, 586, ox + ow / 2, 498, end="filled")
    s.line(ox + ow / 2, 400, ox + ow / 2, 312, end="filled")
    s.text(ox + ow / 2 + 2, 712, "nhận token ngữ nghĩa", size=19, anchor="middle", fill=GRAY)
    # chú giải
    y = 772
    for x, t, kw in [(24, "được học khi tinh chỉnh", hoc), (360, "giữ nguyên trọng số gốc", giu)]:
        s.rect(x, y, 44, 28, rx=6, **kw)
        s.text(x + 56, y + 21, t, size=20)
    # thanh tỉ lệ tham số
    y, x, full = 836, 24, W - 48
    tong = 814.8 + 31.5  # trọng số gốc cộng phần LoRA gắn thêm khi huấn luyện
    for v, t, f, st in [(31.5, "", ORANGE, ORANGE_S), (77.5, "77,5", ORANGE, ORANGE_S), (77.5, "77,5", ORANGE, ORANGE_S),
                        (10.5 + 0.14, "", ORANGE, ORANGE_S), (tong - 197.1, "giữ nguyên: 649,2 triệu tham số", SOFT, GRAY_S)]:
        w = full * v / tong
        s.rect(x, y, w, 44, fill=f, stroke=st, sw=1.6)
        if t:
            s.text(x + w / 2, y + 29, t, size=20, anchor="middle")
        x += w
    s.text(24, y - 12, "Khi huấn luyện: 814,8 + 31,5 (LoRA) = 846,3 triệu. Phần được học: LoRA 31,5; token văn bản 77,5 × 2; còn lại 10,6",
           size=19, fill=GRAY)
    return s


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, fn in (("tinh_chinh_quy_trinh", quy_trinh), ("tinh_chinh_lora", lora)):
        svg = fn()
        (OUT / f"{name}.svg").write_text(svg.render(), encoding="utf-8")
        print(name, svg.width, svg.height)
