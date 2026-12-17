"""Biểu đồ lớp của lõi xử lý dubcore (Chương II mục 2.3.2).

Cơ chế plug-in: registry giữ AdapterSpec và tạo adapter («tạo» đi từ registry, 15/12/2026); giao diện Adapter tổng quát hoá giao diện của 5 khâu dùng mô hình; mỗi
adapter mặc định hiện thực giao diện khâu của nó và kế thừa AdapterBase; DurationController bọc một TTSAdapter.
Các lớp chính sách khác (Bảng 2.25) không vẽ để hình gọn.

Chạy: python lop_loi.py <thư mục ra>  → lop_loi.svg
Chụp PNG: node render.cjs <thư mục ra> (bản render của chuong-3 với deviceScaleFactor 2; cần PW_MODULE, FONT_DIR).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chuong-3"))
from svgkit import GRAY, INK, NOTE_FILL, NOTE_STROKE, Svg  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
W = 1475
BW, GAP = 230, 60
XS = [25 + i * (BW + GAP) for i in range(5)]
IFACE = "#eaf4fd"


class Box:
    def __init__(self, col, name, stereo=None, attrs=(), methods=(), fill="#ffffff"):
        self.x, self.name, self.stereo, self.attrs, self.methods, self.fill = XS[col], name, stereo, attrs, methods, fill
        self.head = 58 if stereo else 40
        self.h = self.head + (len(attrs) * 22 + 14 if attrs else 10) + (len(methods) * 22 + 14 if methods else 10)
        self.y = 0

    @property
    def cx(self):
        return self.x + BW / 2

    def draw(self, s: Svg):
        x, y = self.x, self.y
        s.rect(x, y, BW, self.h, fill=self.fill, sw=1.8)
        if self.stereo:
            s.text(self.cx, y + 22, self.stereo, size=14, anchor="middle", fill=GRAY)
        s.text(self.cx, y + self.head - 14, self.name, size=17, weight=700, anchor="middle")
        y1 = y + self.head
        s.line(x, y1, x + BW, y1, sw=1.4)
        for i, a in enumerate(self.attrs):
            s.text(x + 12, y1 + 24 + 22 * i, a, size=15)
        y2 = y1 + (len(self.attrs) * 22 + 14 if self.attrs else 10)
        s.line(x, y2, x + BW, y2, sw=1.4)
        for i, m in enumerate(self.methods):
            s.text(x + 12, y2 + 24 + 22 * i, m, size=15)


def row(boxes, y):
    for b in boxes:
        b.y = y
    return y + max(b.h for b in boxes)


def fig() -> Svg:
    reg = Box(0, "registry", "«module»", methods=["+register(stage, name, venv)", "+create_from_config(cfg)"])
    spec = Box(1, "AdapterSpec", attrs=["-stage: Stage", "-name: str", "-cls: type", "-venv: str"])
    adp = Box(2, "Adapter", "«interface»", attrs=["+name: str", "+stage: Stage", "+capabilities: Capabilities"],
              methods=["+load()", "+unload()"], fill=IFACE)
    caps = Box(3, "Capabilities", attrs=["-languages: set", "-vram_gb: float", "-needs_gpu: bool"])
    ifs = [Box(0, "Separator", "«interface»", methods=["+separate(audio)"], fill=IFACE),
           Box(1, "ASR", "«interface»", methods=["+transcribe(audio, lang)"], fill=IFACE),
           Box(2, "Diarizer", "«interface»", methods=["+diarize(audio)"], fill=IFACE),
           Box(3, "Translator", "«interface»", methods=["+translate(items)"], fill=IFACE),
           Box(4, "TTSAdapter", "«interface»", methods=["+synthesize(req)"], fill=IFACE)]
    imp = [Box(0, "RoformerSeparator"), Box(1, "FasterWhisperASR"), Box(2, "MossDiarizer"),
           Box(3, "LLMApiTranslator"), Box(4, "IndexTTS25Vi")]
    base = Box(0, "AdapterBase", "«abstract»", methods=["+load() {abstract}", "+unload()", "#wrap_load(fn)"])
    pol = Box(3, "DurationPolicy", attrs=["-max_speed: float", "-max_total_speedup: float"])
    dur = Box(4, "DurationController", attrs=["-adapter: TTSAdapter", "-policy: DurationPolicy"],
              methods=["+synthesize(req, target)"])

    ya = row([reg, spec, adp, caps], 116)
    yb0 = ya + 70
    yb = row(ifs, yb0)
    yc0 = yb + 60
    yc = row(imp, yc0)
    yd0 = yc + 80
    yd = row([base, pol, dur], yd0)
    s = Svg(W, int(yd + 40), "Biểu đồ lớp của lõi xử lý dubcore")

    # registry ◇— AdapterSpec (kết tập)
    my = reg.y + 70
    s.polygon([(reg.x + BW, my), (reg.x + BW + 11, my - 7), (reg.x + BW + 22, my), (reg.x + BW + 11, my + 7)],
              fill="#ffffff")
    s.line(reg.x + BW + 22, my, spec.x, my, sw=1.6)
    s.text(spec.x - 6, my - 8, "*", size=16, anchor="end")
    # registry ⇢ Adapter «tạo»: create_from_config() của registry dựng adapter (đi trên AdapterSpec)
    yt, xr0, xa1 = reg.y - 22, reg.x + BW - 40, adp.x + 50
    s.poly([(xr0, reg.y), (xr0, yt), (xa1, yt), (xa1, adp.y)], sw=1.6, dash="7 5", end="open")
    s.text(spec.cx, yt - 8, "«tạo»", size=13, anchor="middle", fill=GRAY)
    # Adapter → Capabilities
    s.line(adp.x + BW, my, caps.x, my, sw=1.6, end="open")
    s.text(caps.x - 6, my - 8, "1", size=16, anchor="end")
    # giao diện khâu —▷ Adapter (tổng quát hoá, qua thanh chung)
    bus = ya + 35
    s.line(ifs[0].cx, bus, ifs[-1].cx, bus, sw=1.6)
    for b in ifs:
        s.line(b.cx, b.y, b.cx, bus, sw=1.6)
    s.line(adp.cx, bus, adp.cx, adp.y + adp.h, sw=1.6, end="hollow")
    s.text(XS[0], bus - 10, "còn Extractor, Aligner, Mixer cùng kiểu", size=14, fill=GRAY)
    # adapter cụ thể ⇢▷ giao diện khâu (hiện thực)
    for b, i in zip(imp, ifs):
        s.line(b.cx, b.y, b.cx, i.y + i.h, sw=1.6, dash="7 5", end="hollow")
    # adapter cụ thể —▷ AdapterBase (kế thừa, qua thanh chung)
    bus2 = yc + 35
    s.line(imp[0].cx, bus2, imp[-1].cx, bus2, sw=1.6)
    for b in imp[1:]:
        s.line(b.cx, b.y + b.h, b.cx, bus2, sw=1.6)
    s.line(imp[0].cx, imp[0].y + imp[0].h, imp[0].cx, base.y, sw=1.6, end="hollow")
    # DurationController ◆— DurationPolicy
    py = dur.y + 46
    s.polygon([(dur.x, py), (dur.x - 11, py - 7), (dur.x - 22, py), (dur.x - 11, py + 7)], fill=INK)
    s.line(dur.x - 22, py, pol.x + BW, py, sw=1.6)
    # DurationController → TTSAdapter: bọc một adapter TTS (đi lề phải)
    tts = ifs[-1]
    ty, dy = tts.y + tts.h / 2, dur.y + dur.h - 24
    s.poly([(dur.x + BW, dy), (W - 18, dy), (W - 18, ty), (tts.x + BW, ty)], sw=1.6, end="open")
    s.text(tts.x + BW + 6, ty - 8, "bọc", size=14, fill=GRAY)
    s.text(tts.x + BW + 8, ty + 20, "1", size=15)
    # ghi chú
    nx, nw = XS[1], 2 * BW + GAP
    s.rect(nx, base.y, nw, 134, rx=0, fill=NOTE_FILL, stroke=NOTE_STROKE, sw=1.5)
    s.lines(nx + 14, base.y + 28, ["AdapterBase để load() cho lớp con, có sẵn",
                                   "unload() giải phóng GPU và wrap_load() gom lỗi",
                                   "nạp mô hình. Mỗi adapter kế thừa AdapterBase và",
                                   "hiện thực giao diện của khâu; registry tạo",
                                   "adapter từ AdapterSpec theo cấu hình."], size=15, anchor="start", gap=22)
    for b in [reg, spec, adp, caps, *ifs, *imp, base, pol, dur]:
        b.draw(s)
    return s


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    svg = fig()
    (OUT / "lop_loi.svg").write_text(svg.render(), encoding="utf-8")
    print("lop_loi", svg.width, svg.height)
