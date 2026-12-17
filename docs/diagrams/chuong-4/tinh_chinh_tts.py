"""Biểu đồ số liệu của mục 3.6 (tinh chỉnh IndexTTS 2.5): Hình 3.3–3.8 của quyển đồ án.

Số liệu chép từ docs/finetune-indextts-tong-hop.md (mục 7.1, 7.2, 9.4–9.6) và các bảng 3.5, 3.8, 3.10, E.4, E.8 của
quyển; gốc là bao-cao-do-an/so-lieu/tong-hop-danh-gia-tts.csv của repo fine-tune.
Khổ vẽ rộng đúng 6,3 inch (16 cm) nên cỡ chữ ghi ở đây là cỡ chữ khi in.
Chạy: HINH_OUT=<thư mục> python docs/diagrams/chuong-4/tinh_chinh_tts.py
"""
import os
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

OUT = Path(os.environ.get("HINH_OUT") or Path(__file__).resolve().parents[2] / "thesis" / "img")
BLUE, ORANGE, AQUA, GRAY = "#257de0", "#f47230", "#00b894", "#8c8c8c"
INK, INK2, GRID = "#191919", "#555555", "#e6e6e6"
W = 6.3

plt.rcParams.update({
    "font.family": "Times New Roman", "font.size": 11.5, "axes.edgecolor": INK2,
    "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
    "legend.frameon": False, "savefig.dpi": 400, "hatch.linewidth": 0.8, "axes.titlesize": 12,
})


def vn(x, nd=1):
    return f"{x:.{nd}f}".replace(".", ",")


def nghin(n):
    return f"{n:,}".replace(",", " ")


def ten(ax, t):
    ax.set_title(t, loc="left", pad=8, color=INK, fontweight="bold")


def luu(fig, name):
    fig.tight_layout(h_pad=1.8)
    fig.savefig(OUT / name)
    plt.close(fig)


def hinh_du_lieu():
    """Số câu còn lại sau từng bước lọc; viVoice và PhoAudiobook cộng hai đợt tải."""
    buoc = ["Đầu vào", "Lọc độ dài", "Lọc CER", "Lọc UTMOS", "Lọc người nói"]
    vv = [131570 + 133981, 123476 + 128653, 100171 + 109087, 88169 + 96027, 88169 + 96025]
    pa = [86834 + 79457, 84406 + 77461, 72940 + 67278, 64194 + 59225, 64182 + 59197]
    vm = [15023, 11751, 7083, 6241, 2566]
    assert vv[0] + pa[0] + vm[0] == 446865 and vv[-1] + pa[-1] + vm[-1] == 310139
    nguon = [("viVoice", vv, BLUE, "o", ""), ("PhoAudiobook", pa, ORANGE, "s", "//"), ("ViMD", vm, AQUA, "^", "")]
    fig, (a, b) = plt.subplots(2, 1, figsize=(W, 5.5), gridspec_kw={"height_ratios": [1.15, 1]})
    left = [0] * 5
    for name, v, c, _, h in nguon:
        a.barh(range(5), v, left=left, height=0.6, color=c, hatch=h, edgecolor="white", linewidth=1.2, label=name)
        if name != "ViMD":
            for i, x in enumerate(v):
                a.text(left[i] + x / 2, i, nghin(x), ha="center", va="center", fontsize=10.5, color=INK,
                       bbox=dict(boxstyle="round,pad=0.18", fc="white", ec="none", alpha=0.88))
        left = [p + q for p, q in zip(left, v)]
    for i, t in enumerate(left):
        a.text(t + 5000, i, nghin(t), va="center", fontsize=11, color=INK, fontweight="bold")
    a.set_yticks(range(5), buoc)
    a.invert_yaxis()
    a.set_xlim(0, 520000)
    a.set_xticks([0, 100000, 200000, 300000, 400000], ["0", "100", "200", "300", "400"])
    a.set_xlabel("Số câu (nghìn); số đậm là tổng ba bộ")
    a.grid(axis="y", visible=False)
    a.legend(loc="lower center", bbox_to_anchor=(0.45, 1.0), ncol=3, handlelength=1.4, columnspacing=1.4)
    a.set_title("a) Số câu còn lại sau từng bước lọc", loc="left", pad=28, color=INK, fontweight="bold")
    for (name, v, c, mk, _), dy in zip(nguon, (-13, 7, 8)):
        p = [100 * x / v[0] for x in v]
        b.plot(range(5), p, color=c, lw=2, marker=mk, ms=7.5, markeredgecolor="white", markeredgewidth=1)
        b.annotate(f"{name}: {vn(p[-1])} %", (4, p[-1]), xytext=(9, {"viVoice": -5, "PhoAudiobook": 4, "ViMD": 0}[name]),
                   textcoords="offset points", va="center", fontsize=11)
    b.set_xticks(range(5), [x.replace("Lọc ", "Lọc\n") for x in buoc])
    b.set_xlim(-0.25, 5.35)
    b.set_ylim(0, 108)
    b.set_ylabel("Tỉ lệ còn lại (%)")
    ten(b, "b) Tỉ lệ còn lại so với đầu vào của từng bộ")
    luu(fig, "ft-du-lieu.png")


def hinh_loss():
    r2 = ([2, 6, 10, 16, 20, 24, 28, 36, 44, 54, 55.59],
          [5.936, 5.658, 5.542, 5.454, 5.418, 5.388, 5.366, 5.335, 5.322, 5.311, 5.312])
    r3 = ([2, 10, 20, 28, 32, 40, 48, 55.59], [6.172, 5.904, 5.825, 5.810, 5.785, 5.791, 5.793, 5.788])
    fig, ax = plt.subplots(figsize=(W, 3.5))
    for (x, y), c, mk, name, chon in ((r2, BLUE, "o", "Lượt 2 (p = 0)", 28), (r3, ORANGE, "s", "Lượt 3 (p = 1,0)", 40)):
        ax.plot(x, y, color=c, lw=2, marker=mk, ms=6.5, markeredgecolor="white", markeredgewidth=1)
        i = x.index(chon)
        ax.plot([chon], [y[i]], marker=mk, ms=13, mfc="none", mec=c, mew=1.8)
        ax.annotate(f"chọn bước {chon} 000: {vn(y[i], 3)}", (chon, y[i]), xytext=(0, 13 if chon == 40 else -22),
                    textcoords="offset points", ha="center", fontsize=11, bbox=dict(fc="white", ec="none", pad=1.5), zorder=5)
        ax.annotate(name, (x[-1], y[-1]), xytext=(9, 0), textcoords="offset points", va="center", fontsize=11)
    for e in (18.53, 37.06, 55.59):
        ax.axvline(e, color=INK2, lw=0.8, ls=":", zorder=0.5)
    for k, e in enumerate((18.53, 37.06, 55.59), 1):
        ax.text(e - 0.6, 6.235, f"hết epoch {k}", ha="right", va="top", fontsize=10, color=INK2)
    ax.set_xlim(0, 69)
    ax.set_xticks(range(0, 60, 10))
    ax.set_ylim(5.2, 6.25)
    ax.yaxis.set_major_formatter(lambda v, _: vn(v))
    ax.set_xlabel("Bước huấn luyện (nghìn)")
    ax.set_ylabel("Loss trên tập dev")
    luu(fig, "ft-loss.png")


def hinh_checkpoint():
    r2 = {"buoc": [24, 28, 32, 36, 40, 44, 48, 52, 55.59],
          "cer": [4.2, 3.2, 3.7, 3.9, 3.3, 4.2, 3.9, 4.0, 4.1],
          "ss": [0.735, 0.741, 0.740, 0.734, 0.733, 0.732, 0.728, 0.740, 0.737]}
    r3 = {"buoc": [24, 32, 40, 48, 55.59],
          "cer": [3.6, 4.3, 3.3, 3.9, 4.5],
          "ss": [0.765, 0.763, 0.769, 0.765, 0.759]}
    fig, (a, b) = plt.subplots(2, 1, figsize=(W, 5.2))
    for ax, key, ylab in ((a, "cer", "CER (%)"), (b, "ss", "SS ECAPA")):
        for d, color, mk, name, chon in ((r2, BLUE, "o", "Lượt 2", 28), (r3, ORANGE, "s", "Lượt 3", 40)):
            ax.plot(d["buoc"], d[key], color=color, lw=2, marker=mk, ms=7, label=name,
                    markeredgecolor="white", markeredgewidth=1.2)
            i = d["buoc"].index(chon)
            ax.plot([chon], [d[key][i]], marker=mk, ms=13, mfc="none", mec=color, mew=1.8)
            txt = vn(d[key][i]) + " %" if key == "cer" else vn(d[key][i], 3)
            ax.annotate(f"{name}, bước {chon} 000: {txt}", (chon, d[key][i]), xytext=(0, -19 if key == "cer" else 12),
                        textcoords="offset points", ha="center", fontsize=11, color=INK)
        ax.set_ylabel(ylab)
        ax.set_xlabel("Bước huấn luyện (nghìn)")
        ax.set_xticks([24, 28, 32, 36, 40, 44, 48, 52, 56])
        ax.set_xlim(21.8, 57)
    # dải nhiễu: chạy lặp cùng một cấu hình (r2, bước 28 000) cho CER 3,2 % và 3,7 %
    a.axhspan(3.2, 3.7, color=BLUE, alpha=0.10, lw=0, label="Chạy lặp một cấu hình")
    a.set_ylim(2.8, 5.0)
    a.set_yticks([3.0, 3.5, 4.0, 4.5])
    a.yaxis.set_major_formatter(lambda v, _: vn(v))
    b.set_ylim(0.72, 0.782)
    b.yaxis.set_major_formatter(lambda v, _: vn(v, 2))
    a.legend(loc="upper left", ncol=3, handlelength=1.6, columnspacing=1.2)
    ten(a, "a) CER trên tập dev (thấp hơn là tốt)")
    ten(b, "b) Độ giống giọng SS trên tập dev (cao hơn là tốt)")
    luu(fig, "ft-checkpoint.png")


def hinh_zero_shot():
    ten_m = ["IndexTTS 2.5 gốc", "IndexTTS2 tiếng Việt\ncủa cộng đồng", "Lượt 1 *", "r2_028000", "r3_040000\n(được chọn)"]
    cer, ss = [71.4, 1.4, 4.1, 3.1, 4.3], [0.662, 0.678, 0.720, 0.726, 0.762]
    mau = [GRAY, GRAY, BLUE, BLUE, ORANGE]
    fig, (a, b) = plt.subplots(1, 2, figsize=(W, 3.7), sharey=True)
    for ax, v, nd, duoi, lim in ((a, cer, 1, " %", 92), (b, ss, 3, "", 0.97)):
        bars = ax.barh(range(5), v, height=0.6, color=mau)
        bars[4].set_hatch("//")
        bars[4].set_edgecolor("white")
        for i, x in enumerate(v):
            ax.text((max(x, 5) if ax is a else x) + lim * 0.02, i, vn(x, nd) + duoi, va="center", fontsize=11.5)
        ax.set_xlim(0, lim)
        ax.grid(axis="y", visible=False)
    a.set_yticks(range(5), ten_m)
    a.invert_yaxis()
    a.axvline(5, color=INK, lw=1, ls="--")
    a.text(8.5, 2.55, "ngưỡng 5 %", fontsize=10.5, color=INK2, va="center")
    a.set_xlabel("CER (%), thấp hơn là tốt")
    b.xaxis.set_major_formatter(lambda v, _: vn(v))
    b.set_xticks([0, 0.2, 0.4, 0.6, 0.8])
    b.set_xlabel("SS ECAPA, cao hơn là tốt")
    ten(a, "a) Tỉ lệ ký tự đọc sai")
    ten(b, "b) Độ giống giọng")
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    fig.text(0.01, 0.015, "* Lượt 1 dùng lần chia tập cũ, có thể đã gặp một phần người nói của tập test; chỉ để tham khảo.",
             fontsize=10.5, color=INK2)
    fig.savefig(OUT / "ft-zero-shot.png")
    plt.close(fig)


def hinh_cam_xuc():
    p = [0, 0.5, 1.0]
    es, emo, ss = [0.658, 0.691, 0.779], [0.570, 0.616, 0.721], [0.464, 0.477, 0.503]
    fig, (a, b) = plt.subplots(2, 1, figsize=(W, 6.0), gridspec_kw={"height_ratios": [1.1, 1]})
    # p = 0 là lượt 1 (188 giờ, lần chia tập cũ, 9 159 bước), khác dữ liệu với hai điểm p = 0,5 và 1,0
    # (371 giờ, 9 200 bước): vẽ ký hiệu rỗng, không nối đường.
    for y, color, mk, name in ((es, BLUE, "o", "ES"), (emo, ORANGE, "s", "EMO_MATCH"), (ss, AQUA, "^", "SS xuyên ngôn ngữ")):
        a.plot(p[1:], y[1:], color=color, lw=2, marker=mk, ms=8, markeredgecolor="white", markeredgewidth=1.2)
        a.plot(p[:1], y[:1], linestyle="none", marker=mk, ms=8, mfc="white", mec=color, mew=1.8)
        a.annotate(name, (1.0, y[-1]), xytext=(10, 0), textcoords="offset points", va="center", fontsize=11, color=INK)
        for xi, yi in zip(p, y):
            a.annotate(vn(yi, 3), (xi, yi), xytext=(0, 9 if name == "ES" else -17), textcoords="offset points", ha="center", fontsize=11, color=INK)
    a.axvline(0.25, color=INK2, lw=0.8, ls=":")
    a.text(0.0, 0.845, "lượt 1, 188 giờ", ha="center", va="top", fontsize=11, color=INK2)
    a.text(0.75, 0.845, "lượt thử, 371 giờ", ha="center", va="top", fontsize=11, color=INK2)
    a.set_xticks(p, ["0", "0,5", "1,0"])
    a.set_xlim(-0.2, 1.36)
    a.set_ylim(0.40, 0.86)
    a.yaxis.set_major_formatter(lambda v, _: vn(v, 1))
    a.set_xlabel("Xác suất lấy vectơ cảm xúc từ câu đích (p)")
    a.set_ylabel("Điểm trên bộ ESD")
    ten(a, "a) Theo xác suất p, khoảng 9 200 bước (cao hơn là tốt)")

    cx = ["giận", "vui", "trung tính", "buồn", "ngạc nhiên"]
    # số câu nhận đúng nhãn / số câu: giận 16, vui 16, trung tính 18, buồn 18, ngạc nhiên 18 (tổng 86).
    # r3_040000 (mục 9.5 của tài liệu tổng hợp): giận 14, vui 13, buồn 10, ngạc nhiên 8; trung tính suy ra
    # từ EMO_MATCH 72,1 % = 62/86 câu: 62 - 45 = 17.
    goc, r2 = [1.00, 0.69, 0.89, 1.00, 0.72], [0.56, 0.63, 0.94, 0.22, 0.22]
    r3 = [14 / 16, 13 / 16, 17 / 18, 10 / 18, 8 / 18]
    w = 0.27
    for k, (vals, color, name, hatch) in enumerate(((goc, GRAY, "Mô hình gốc", ""), (r2, BLUE, "r2_028000 (p = 0)", ""),
                                                    (r3, ORANGE, "r3_040000 (p = 1,0)", "//"))):
        xs = [i + (k - 1) * (w + 0.02) for i in range(len(cx))]
        b.bar(xs, vals, width=w, color=color, label=name, hatch=hatch, edgecolor="white", linewidth=0.8)
        for x, v in zip(xs, vals):
            b.text(x, v + 0.02, f"{round(v * 100)}", ha="center", fontsize=10)
    b.set_xticks(range(len(cx)), cx)
    b.set_ylim(0, 1.32)
    b.set_yticks([0, 0.25, 0.5, 0.75, 1.0], ["0", "25", "50", "75", "100"])
    b.set_ylabel("EMO_MATCH (%)")
    b.grid(axis="x", visible=False)
    b.legend(loc="upper center", ncol=3, bbox_to_anchor=(0.5, 1.03), handlelength=1.3, columnspacing=1.0,
             handletextpad=0.5)
    ten(b, "b) Tỉ lệ giữ đúng cảm xúc theo từng loại")
    luu(fig, "ft-cam-xuc.png")


def hinh_phim():
    pa = ["r2, mẫu đơn", "r2, mẫu ghép", "r3, mẫu đơn", "r3, mẫu ghép", "r3, mẫu ghép,\nhệ số 0,5", "r3, mẫu ghép,\nhệ số 0,3"]
    cer = [19.5, 16.8, 29.2, 29.1, 28.3, 31.1]
    goc, nv = [0.214, 0.218, 0.246, 0.282, 0.271, 0.241], [0.257, 0.270, 0.284, 0.317, 0.324, 0.345]
    fig, (a, b) = plt.subplots(1, 2, figsize=(W, 4.1), sharey=True, gridspec_kw={"width_ratios": [1, 1.25]})
    a.barh(range(6), cer, height=0.6, color=[BLUE] * 2 + [ORANGE] * 4)
    for i, x in enumerate(cer):
        a.text(x + 0.6, i, vn(x) + " %", va="center", fontsize=11)
    a.set_yticks(range(6), pa)
    a.invert_yaxis()
    a.set_xlim(0, 40)
    a.set_xlabel("CER (%), thấp hơn là tốt")
    for k, (v, c, name, h) in enumerate(((goc, "#1f4e79", "câu gốc – câu lồng", ""), (nv, AQUA, "với nhân vật", "//"))):
        ys = [i + (k - 0.5) * 0.36 for i in range(6)]
        b.barh(ys, v, height=0.33, color=c, hatch=h, edgecolor="white", linewidth=0.6, label=name)
        for y, x in zip(ys, v):
            b.text(x + 0.006, y, vn(x, 3), va="center", fontsize=10.5)
    b.set_xlim(0, 0.43)
    b.xaxis.set_major_formatter(lambda v, _: vn(v))
    b.set_xlabel("SS, cao hơn là tốt")
    for ax in (a, b):
        ax.grid(axis="y", visible=False)
    h1, l1 = b.get_legend_handles_labels()
    fig.legend([Patch(color=BLUE), Patch(color=ORANGE)] + h1, ["r2_028000", "r3_040000"] + ["SS " + x for x in l1],
               loc="lower center", ncol=4, columnspacing=1.2, handlelength=1.3, handletextpad=0.5, fontsize=11)
    ten(a, "a) Tỉ lệ ký tự đọc sai")
    ten(b, "b) Độ giống giọng")
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.savefig(OUT / "ft-phim.png")
    plt.close(fig)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for f in (hinh_du_lieu, hinh_loss, hinh_checkpoint, hinh_zero_shot, hinh_cam_xuc, hinh_phim):
        f()
