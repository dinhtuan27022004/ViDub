"""Hình 2.25 — luồng dữ liệu qua 7 khâu của lõi lồng tiếng dubcore (Chương II, mục 2.5.1).

Chạy: python luong_du_lieu.py <thư mục ra>  → luong_du_lieu.svg
Chụp PNG: node ../chuong-3/render.cjs <thư mục ra> (cần PW_MODULE, FONT_DIR như các hình khác).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chuong-3"))
from svgkit import GRAY, INK, NOTE_FILL, NOTE_STROKE, ZONE_FILL, Svg  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")

W, H = 1500, 900
BW, BH = 230, 170          # hộp khâu
ROW1, ROW2 = 100, 560      # mép trên hai hàng
XS = [290, 580, 870, 1160]  # cột của các hộp
STAGE_FILL = "#ffffff"
IO_FILL = "#f6f6f4"
DASH_GRAY = "#a9a89f"


def stage(s: Svg, x, y, no, name, model, outs, fill=STAGE_FILL) -> None:
    rows = [(no, 700, INK, 19), (name, 600, INK, 18), (model, 400, GRAY, 16)]
    rows += [(o, 400, INK, 15) for o in outs]
    s.rect(x, y, BW, BH, rx=14, fill=fill, stroke=INK, sw=2)
    gap = 26
    top = y + BH / 2 - (len(rows) - 1) * gap / 2 + 6
    for i, (t, w, f, sz) in enumerate(rows):
        s.text(x + BW / 2, top + i * gap, t, size=sz, weight=w, anchor="middle", fill=f)
    # vạch ngăn giữa phần tên và phần dữ liệu ra
    ly = top + 2 * gap + 10
    s.line(x + 18, ly, x + BW - 18, ly, stroke="#d6d5cf", sw=1.2)


def build() -> Svg:
    s = Svg(W, H, "Luồng dữ liệu qua 7 khâu của lõi lồng tiếng dubcore")

    # ---- hàng 1: video → extract → separate → asr → diarize
    stage(s, 40, ROW1, "Video gốc", "do người dùng tải lên", "MP4, MKV, MOV, WEBM",
          ["tối đa 30 phút"], fill=IO_FILL)
    stage(s, XS[0], ROW1, "1. extract", "Tách âm thanh", "ffmpeg",
          ["audio 16 kHz và 44,1 kHz", "bản xem trước 480p"])
    stage(s, XS[1], ROW1, "2. separate", "Tách giọng nói", "BS-RoFormer",
          ["stems/vocals.wav", "stems/bgm.wav"])
    stage(s, XS[2], ROW1, "3. asr", "Nhận dạng lời", "Whisper large-v3",
          ["câu thoại", "mốc thời gian từng từ"])
    stage(s, XS[3], ROW1, "4. diarize", "Phân biệt người nói", "MOSS, WavLM, ECAPA",
          ["người nói từng câu", "nhân vật, giới tính"])
    y1 = ROW1 + 85
    for x0, x1 in [(270, XS[0]), (XS[0] + BW, XS[1]), (XS[1] + BW, XS[2]), (XS[2] + BW, XS[3])]:
        s.line(x0, y1, x1 - 2, y1, end="filled")

    # ---- diarize → translate: đi vòng mép phải
    s.poly([(XS[3] + BW, y1), (1472, y1), (1472, ROW2 + 85), (XS[3] + BW + 2, ROW2 + 85)], end="filled")

    # ---- hàng 2 (phải sang trái): translate → tts → mix → kết quả
    stage(s, XS[3], ROW2, "5. translate", "Dịch theo ngữ cảnh", "LLM qua API",
          ["lời Việt, xưng hô", "ngân sách âm tiết"])
    stage(s, XS[2], ROW2, "6. tts", "Sinh giọng Việt", "IndexTTS 2.5 tiếng Việt",
          ["tts/{idx}.wav", "từng câu"])
    stage(s, XS[1], ROW2, "7. mix", "Trộn, ghép video", "ffmpeg",
          ["giọng Việt + nền", "+ tiếng gốc giữ lại"])
    stage(s, XS[0], ROW2, "Kết quả", "của mỗi lượt chạy", "output/r{n}/",
          ["dubbed.mp4, preview.mp4", "dubbed_subtitled.mp4", "vi_audio.wav"], fill=IO_FILL)
    y2 = ROW2 + 85
    for x0, x1 in [(XS[3], XS[2] + BW), (XS[2], XS[1] + BW), (XS[1], XS[0] + BW)]:
        s.line(x0, y2, x1 + 2, y2, end="filled")

    # ---- dải job.json ở giữa
    bx, by, bw, bh = 40, 345, 1080, 110
    s.rect(bx, by, bw, bh, rx=12, fill=ZONE_FILL, stroke="#c9c9c4", sw=1.6)
    s.text(bx + bw / 2, by + 44, "job.json: tệp dữ liệu chung của một job, mọi khâu đọc và ghi",
           size=19, weight=700, anchor="middle")
    s.text(bx + bw / 2, by + 78,
           "câu và mốc từ · người nói · nhân vật · story · ma trận xưng hô · lời Việt · ngân sách âm tiết · cờ · kết quả TTS",
           size=15, anchor="middle", fill=GRAY)
    for x in XS:
        cx = x + BW / 2
        if x < bx + bw:
            s.line(cx, ROW1 + BH + 4, cx, by - 4, stroke=DASH_GRAY, sw=1.6, dash="6 5", end="open-gray", start="open-gray")
        if x < bx + bw and x != XS[0]:   # ô Kết quả không phải khâu
            s.line(cx, by + bh + 4, cx, ROW2 - 4, stroke=DASH_GRAY, sw=1.6, dash="6 5", end="open-gray", start="open-gray")
    # diarize và translate đọc, ghi job.json qua đường gấp khúc bên trái hộp LLM
    dx = XS[3] + 24
    s.poly([(dx, ROW1 + BH + 4), (dx, by + 30), (bx + bw + 4, by + 30)], stroke=DASH_GRAY, sw=1.6, dash="6 5",
           end="open-gray", start="open-gray")
    s.poly([(dx, ROW2 - 4), (dx, by + bh - 30), (bx + bw + 4, by + bh - 30)], stroke=DASH_GRAY, sw=1.6, dash="6 5",
           end="open-gray", start="open-gray")

    # ---- Dịch vụ LLM (hệ thống ngoài) giữa diarize và translate
    lx, ly, lw, lh = XS[3] + 48, 345, BW - 48, 110
    s.rect(lx, ly, lw, lh, rx=12, fill="#ffffff", stroke=INK, sw=2, dash="8 6")
    s.text(lx + lw / 2, ly + 34, "«hệ thống ngoài»", size=15, anchor="middle", fill=GRAY)
    s.text(lx + lw / 2, ly + 62, "Dịch vụ LLM", size=19, weight=700, anchor="middle")
    s.text(lx + lw / 2, ly + 88, "API kiểu OpenAI", size=15, anchor="middle", fill=GRAY)
    cx = lx + lw / 2
    s.line(cx, ly - 4, cx, ROW1 + BH + 4, stroke=INK, sw=1.6, end="open", start="open")
    s.line(cx, ly + lh + 4, cx, ROW2 - 4, stroke=INK, sw=1.6, end="open", start="open")
    s.text(cx + 8, ROW1 + BH + 36, "đọc kịch bản: câu", size=14, fill=GRAY)
    s.text(cx + 8, ROW1 + BH + 56, "không lời, dấu câu", size=14, fill=GRAY)
    s.text(cx + 10, ROW2 - 40, "đọc kịch bản, xưng hô,", size=14, fill=GRAY)
    s.text(cx + 10, ROW2 - 20, "dịch, soát bản dịch", size=14, fill=GRAY)

    # ---- giám khảo nghe lại dưới tts, ghi chú dưới mix
    jx, jy, jw, jh = XS[2], 780, BW, 84
    s.rect(jx, jy, jw, jh, rx=12, fill="#ffffff", stroke=INK, sw=2)
    s.text(jx + jw / 2, jy + 34, "Giám khảo PhoWhisper", size=17, weight=700, anchor="middle")
    s.text(jx + jw / 2, jy + 60, "nghe lại, sinh lại câu đọc sai", size=14, anchor="middle", fill=GRAY)
    s.line(jx + jw / 2, ROW2 + BH + 4, jx + jw / 2, jy - 4, sw=1.6, end="open", start="open")

    nx, ny, nw, nh = XS[1], 780, BW, 84
    s.rect(nx, ny, nw, nh, rx=0, fill=NOTE_FILL, stroke=NOTE_STROKE, sw=1.5)
    s.text(nx + nw / 2, ny + 34, "Giữ tiếng gốc của diễn viên:", size=14, anchor="middle")
    s.text(nx + nw / 2, ny + 58, "cười, hét, thở dài, câu chưa có", size=14, anchor="middle")
    s.text(nx + nw / 2, ny + 78, "giọng Việt (lấy từ vocals.wav)", size=14, anchor="middle")
    s.line(nx + nw / 2, ROW2 + BH + 4, nx + nw / 2, ny - 2, stroke=DASH_GRAY, sw=1.4, dash="4 4")

    # ---- chú giải
    s.line(40, 798, 90, 798, sw=1.6, end="open", start="open")
    s.text(100, 804, "gọi và nhận kết quả", size=14, fill=GRAY)
    s.line(40, 830, 90, 830, stroke=DASH_GRAY, sw=1.6, dash="6 5", end="open-gray", start="open-gray")
    s.text(100, 836, "đọc, ghi job.json", size=14, fill=GRAY)
    s.line(40, 862, 90, 862, sw=2, end="filled")
    s.text(100, 868, "dữ liệu chuyển sang khâu sau", size=14, fill=GRAY)
    return s


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    svg = build()
    (OUT / "luong_du_lieu.svg").write_text(svg.render(), encoding="utf-8")
    print("luong_du_lieu", svg.width, svg.height)
