"""Hình 4.1: biểu đồ triển khai của hệ thống ViDub (Chương IV, mục 4.2.2).

Vẽ lại 15/12/2026 (ảnh cũ docs/thesis/img/00-trien-khai.png không còn script): nền trắng (bỏ mảng chéo xám của
khối 3D cũ), một cổng 80 kèm chú thích hai môi trường, thêm hai dịch vụ ngoài SePay và máy chủ thư SMTP.
Căn cứ: docker-compose.yml (6 dịch vụ, nginx "${DUB_HTTP_PORT:-18080}:80", redis --appendonly yes, api
uvicorn 2 worker), docker-compose.gpu.yml (nginx cổng 80, worker-gpu image vidub-worker-gpu, CUDA 12.8.1),
server/app/billing/providers.py (SePay gọi webhook), server/app/core/mail.py (gửi thư qua SMTP).

Chạy: python trien_khai.py <thư mục ra>  → trien_khai.svg
Chụp PNG: node ../chuong-3/render.cjs <thư mục ra> (bản deviceScaleFactor 2; cần PW_MODULE, FONT_DIR).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chuong-3"))
from svgkit import GRAY, INK, Svg  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
FRAME = "#a9a89f"     # viền khối thiết bị
FACE = "#ececea"      # mặt trên, mặt phải của khối 3D
SOFT = "#c9c9c4"      # viền hộp thành phần
D = 14                # độ sâu khối 3D


def node(s: Svg, x, y, w, h):
    """Khối thiết bị UML: mặt trước trắng, mặt trên và mặt phải xám nhạt (không tô chéo)."""
    s.polygon([(x, y), (x + D, y - D), (x + w + D, y - D), (x + w, y)], fill=FACE, stroke=FRAME, sw=1.6)
    s.polygon([(x + w, y), (x + w + D, y - D), (x + w + D, y + h - D), (x + w, y + h)], fill=FACE,
              stroke=FRAME, sw=1.6)
    s.rect(x, y, w, h, fill="#ffffff", stroke=FRAME, sw=1.6)


def ext(s: Svg, x, y, w, h, stereo, name, sub):
    node(s, x, y, w, h)
    s.text(x + 20, y + 29, stereo, size=16, fill=GRAY)
    s.text(x + 20, y + 57, name, size=19, weight=700)
    s.text(x + 20, y + 84, sub, size=17, fill=GRAY)


def comp(s: Svg, x, y, w, h, name, sub):
    s.rect(x, y, w, h, rx=10, fill="#ffffff", stroke=SOFT, sw=1.6)
    s.text(x + w / 2, y + 24, "«container»", size=14, anchor="middle", fill=GRAY)
    s.text(x + w / 2, y + 50, name, size=19, weight=700, anchor="middle")
    s.text(x + w / 2, y + 76, sub, size=16, anchor="middle", fill=GRAY)


def fig() -> Svg:
    s = Svg(1360, 856, "Biểu đồ triển khai của hệ thống ViDub")
    # ---- nút ngoài (cột trái)
    LX, LW, LH, GAP, Y0 = 42, 330, 100, 26, 100
    nodes = [("«device»", "Máy khách", "trình duyệt web", "HTTP(S)"),
             ("«device» tuỳ chọn", "Colab / Kaggle", "notebook chạy khâu GPU", "HTTPS"),
             ("«hệ thống ngoài»", "Dịch vụ LLM", "API tương thích OpenAI", "HTTPS"),
             ("«hệ thống ngoài»", "Cổng thanh toán SePay", "báo tiền vào qua webhook", "HTTPS"),
             ("«hệ thống ngoài»", "Máy chủ thư SMTP", "thư đặt lại mật khẩu", "SMTP")]
    SX, SY, SW = 540, 100, 776                      # khối máy chủ
    SH = len(nodes) * LH + (len(nodes) - 1) * GAP
    for i, (st, nm, sub, proto) in enumerate(nodes):
        y = Y0 + i * (LH + GAP)
        ext(s, LX, y, LW, LH, st, nm, sub)
        ly = y + LH / 2
        s.line(LX + LW + D, ly, SX, ly, stroke=INK, sw=1.6)
        s.text((LX + LW + D + SX) / 2, ly - 10, proto, size=16, anchor="middle", fill=INK)
    # ---- máy chủ
    node(s, SX, SY, SW, SH)
    s.text(SX + 22, SY + 32, "«device»", size=16, fill=GRAY)
    s.text(SX + 22, SY + 62, "Máy chủ Linux có GPU NVIDIA", size=20, weight=700)
    ex, ey = SX + 28, SY + 88
    ew, eh = SW - 56, SH - 112
    node(s, ex, ey, ew, eh)                         # môi trường thực thi cũng là một nút
    s.text(ex + 22, ey + 30, "«execution environment» Docker Compose", size=16, fill=GRAY)
    cw, ch, g = (ew - 44 - 2 * 18) / 3, 92, 18
    cx = [ex + 22 + k * (cw + g) for k in range(3)]
    r1, r2 = ey + 52, ey + 52 + ch + g
    for k, (nm, sub) in enumerate([("nginx", "cổng 80 (HTTP)"), ("api", "Uvicorn 2 tiến trình"),
                                   ("worker-cpu", "hàng cpu, concurrency 2")]):
        comp(s, cx[k], r1, cw, ch, nm, sub)
    for k, (nm, sub) in enumerate([("worker-gpu", "gpu_interactive, gpu; 1"), ("postgres", "postgres:16-alpine"),
                                   ("redis", "redis:7-alpine, AOF")]):
        comp(s, cx[k], r2, cw, ch, nm, sub)
    # artifact
    ay = r2 + ch + g
    aw = ew - 44
    s.rect(cx[0], ay, aw, 70, fill="#ffffff", stroke=SOFT, sw=1.6)
    s.text(cx[0] + 22, ay + 43, "«artifact» volume /data: jobs, voices, eval, models", size=18)
    iy, iw = ay + 70 + g, (aw - g) / 2
    for k, (a, b) in enumerate([("vidub-web: web đã build", "+ cấu hình nginx"),
                                ("vidub-api, vidub-worker-gpu", "(CUDA 12.8, venv adapter)")]):
        x = cx[0] + k * (iw + g)
        s.rect(x, iy, iw, 112, fill="#ffffff", stroke=SOFT, sw=1.6)
        s.text(x + 22, iy + 34, "«artifact» image", size=18)
        s.text(x + 22, iy + 64, a, size=16, fill=GRAY)
        s.text(x + 22, iy + 90, b, size=16, fill=GRAY)
    assert iy + 112 <= ey + eh - 12, (iy + 112, ey + eh)
    # ---- chú thích hai môi trường
    s.text(LX, SY + SH + 46, "Máy khách, Colab/Kaggle và webhook của SePay đi vào nginx; worker-gpu gọi Dịch vụ LLM"
           " (khâu diarize, translate); api gửi thư qua SMTP.", size=15, fill=GRAY)
    s.text(LX, SY + SH + 70, "Cổng 80 là cấu hình trên máy chủ GPU; bản Docker Compose mặc định (không GPU) mở cổng 18080"
           " trên máy chủ, nginx trong container vẫn nghe cổng 80.", size=15, fill=GRAY)
    s.text(LX, SY + SH + 94, "HTTPS từ Internet kết thúc ở Cloudflare Tunnel đặt trước nginx; từ đó vào nginx là HTTP.",
           size=15, fill=GRAY)
    return s


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    svg = fig()
    (OUT / "trien_khai.svg").write_text(svg.render(), encoding="utf-8")
    print("trien_khai", svg.width, svg.height)
