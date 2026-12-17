"""Hình 2.16, 2.17, 2.21, 2.22 — biểu đồ tuần tự UC03 (tạo job) và UC06 (sửa phụ đề rồi tạo lại video), Chương II mục 2.3.4.

Luồng vẽ theo mã thật: router tạo job, sửa câu, chạy lại; orchestrator (advance, rerun, báo khâu xong);
dịch vụ credit (quote, hold); StageRunner của worker. Thông điệp ghi bằng lời hoặc tên phương thức của đối tượng
nhận; không ghi đường dẫn API, mã HTTP hay lệnh SQL (quyển đồ án không trích dẫn chi tiết kỹ thuật).

Chạy: python tuan_tu.py <thư mục ra>  → tuan_tu_uc05.svg, tuan_tu_uc09.svg
Chụp PNG: node ../chuong-3/render.cjs <thư mục ra> (cần PW_MODULE, FONT_DIR như các hình khác).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chuong-3"))
from html import escape  # noqa: E402

from svgkit import FONT, GRAY, INK, LINE_GRAY, NOTE_FILL, NOTE_STROKE, Svg  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
SIZE = 19  # cỡ chữ nhãn thông điệp
CHAR_W = 0.55  # bề rộng trung bình một ký tự (em) của Be Vietnam Pro


def text_w(s: str, size: int = SIZE) -> float:
    return len(s) * size * CHAR_W


class Seq:
    """Biểu đồ tuần tự: gọi các bước theo thứ tự thời gian, y tự tăng."""

    def __init__(self, title: str, lanes: list[tuple[str, str]], width: int, gap: int, x0: int = 92,
                 xs: list[int] | None = None, step: int = 40) -> None:
        self.title, self.width, self.step = title, width, step
        self.keys = [k for k, _ in lanes]
        self.names = dict(lanes)
        self.x = {k: (xs[i] if xs else x0 + i * gap) for i, (k, _) in enumerate(lanes)}
        self.y = 232
        self.frames: list[str] = []  # vẽ trước (khung alt/opt)
        self.bars: list[tuple[str, float, float, int]] = []
        self.marks: list[tuple] = []  # mũi tên, chữ
        self.open: dict[str, list[float]] = {}
        self.frame_stack: list[dict] = []
        self.warn: list[str] = []

    # ---------------------------------------------------------------- thanh kích hoạt
    def on(self, key: str) -> None:
        self.open.setdefault(key, []).append(self.y - 16)

    def off(self, key: str) -> None:
        y1 = self.open[key].pop()
        self.bars.append((key, y1, self.y - 26, len(self.open[key])))

    def _edge(self, key: str, toward_right: bool) -> float:
        depth = len(self.open.get(key, []))
        if key == "user" or depth == 0:
            return self.x[key]
        return self.x[key] + (7 + 6 * (depth - 1)) * (1 if toward_right else -1)

    # ---------------------------------------------------------------- thông điệp
    def msg(self, a: str, b: str, label: str, ret: bool = False) -> None:
        rows = label.split("\n")
        self.y += 21 * (len(rows) - 1)
        right = self.x[b] > self.x[a]
        sx = self._edge(a, right)
        ex = self._edge(b, not right)
        self.marks.append(("arrow", sx, ex, self.y, ret))
        mid = (sx + ex) / 2
        room = abs(ex - sx) - 12
        for i, row in enumerate(rows):
            ty = self.y - 8 - 21 * (len(rows) - 1 - i)
            self.marks.append(("text", mid, ty, row, "middle", GRAY if ret else INK))
            if text_w(row) > room:
                self.warn.append(f"nhãn quá dài ({text_w(row):.0f} > {room:.0f}): {row}")
        self.y += self.step

    def ret(self, a: str, b: str, label: str) -> None:
        self.msg(a, b, label, ret=True)

    def self_call(self, key: str, label: str, left: bool = False) -> None:
        x = self._edge(key, True)
        self.marks.append(("self", x, self.y - 14))
        rows = label.split("\n")
        for i, row in enumerate(rows):
            ty = self.y + 4 + 21 * i - 10.5 * (len(rows) - 1)
            if left:  # đối tượng sát mép phải: chữ đặt bên trái đường đời
                self.marks.append(("text", self.x[key] - 16, ty, row, "end", INK))
            else:
                self.marks.append(("text", x + 54, ty, row, "start", INK))
        self.y += 44 + 14 * (len(rows) - 1)

    def note(self, a: str, b: str, label: str) -> None:
        x1, x2 = self.x[a] - 70, self.x[b] + 70
        self.marks.append(("note", x1, self.y - 18, x2 - x1, 40, label))
        self.y += 48

    # ---------------------------------------------------------------- khung kết hợp
    def frame(self, kind: str, guard: str, a: str, b: str) -> None:
        depth = len(self.frame_stack)
        pad_l, pad_r = 92 - 12 * depth, 120 - 12 * depth
        self.frame_stack.append(
            {"kind": kind, "y": self.y - 22, "x1": max(8 + 12 * depth, self.x[a] - pad_l), "x2": min(self.x[b] + pad_r, self.width - 14 - 12 * depth), "elses": [],
             "guard": guard}
        )
        self.y += 36

    def other(self, guard: str) -> None:
        self.frame_stack[-1]["elses"].append((self.y - 20, guard))
        self.y += 32

    def end(self) -> None:
        f = self.frame_stack.pop()
        y2 = self.y - 18
        x1, x2, y1 = f["x1"], f["x2"], f["y"]
        parts = [f'<rect x="{x1}" y="{y1}" width="{x2 - x1}" height="{y2 - y1}" fill="none" stroke="{INK}"'
                 f' stroke-width="1.6"/>']
        tag_w = text_w(f["kind"], 16) + 26
        parts.append(
            f'<path d="M{x1},{y1 + 28} L{x1 + tag_w},{y1 + 28} L{x1 + tag_w + 10},{y1 + 18} L{x1 + tag_w + 10},{y1}"'
            f' fill="none" stroke="{INK}" stroke-width="1.6"/>'
        )
        self.frames.extend(parts)
        self.marks.append(("text", x1 + 9, y1 + 20, f["kind"], "start", INK, 16, 700))
        self.marks.append(("guard", x1 + tag_w + 20, y1 + 21, f"[{f['guard']}]"))
        for ey, guard in f["elses"]:
            self.frames.append(
                f'<line x1="{x1}" y1="{ey}" x2="{x2}" y2="{ey}" stroke="{INK}" stroke-width="1.4"'
                f' stroke-dasharray="8 6"/>'
            )
            self.marks.append(("guard", x1 + 12, ey + 22, f"[{guard}]"))
        self.y += 10

    # ---------------------------------------------------------------- xuất SVG
    def render(self) -> Svg:
        bottom = self.y + 10
        s = Svg(self.width, bottom + 30, self.title)
        s.parts.extend(self.frames)
        # đầu đối tượng và đường đời
        for k in self.keys:
            x = self.x[k]
            if k == "user":
                s.circle(x, 98, 15)
                s.line(x, 113, x, 135)
                s.line(x - 20, 122, x + 20, 122)
                s.line(x, 135, x - 15, 152)
                s.line(x, 135, x + 15, 152)
                s.text(x, 176, self.names[k], size=17, weight=700, anchor="middle")
                s.line(x, 186, x, bottom, stroke=LINE_GRAY, sw=1.5, dash="6 6")
            elif "\n" in self.names[k]:
                stereo, name = self.names[k].split("\n")
                w = max(146, text_w(name, 17) + 22, text_w(stereo, 15) + 22)
                s.rect(x - w / 2, 80, w, 60, rx=0)
                s.text(x, 104, stereo, size=15, anchor="middle", fill=GRAY)
                s.text(x, 128, name, size=17, weight=700, anchor="middle")
                s.line(x, 140, x, bottom, stroke=LINE_GRAY, sw=1.5, dash="6 6")
            else:
                w = max(146, text_w(self.names[k], 17) + 22)
                s.rect(x - w / 2, 88, w, 52, rx=0)
                s.text(x, 120, self.names[k], size=17, weight=700, anchor="middle")
                s.line(x, 140, x, bottom, stroke=LINE_GRAY, sw=1.5, dash="6 6")
        for key, y1, y2, depth in self.bars:
            s.rect(self.x[key] - 7 + 6 * depth, y1, 14, y2 - y1, rx=0)
        for m in self.marks:
            if m[0] == "arrow":
                _, sx, ex, y, ret = m
                s.line(sx, y, ex, y, dash="7 6" if ret else None, end="open" if ret else "filled",
                       stroke=GRAY if ret else INK, sw=1.8)
            elif m[0] == "self":
                _, x, y = m
                s.poly([(x, y), (x + 42, y), (x + 42, y + 24), (x + 5, y + 24)], end="filled", sw=1.8)
            elif m[0] == "guard":
                _, x, y, label = m
                s.rect(x - 3, y - 15, text_w(label, 16) * 0.95 + 6, 20, rx=0, fill="#ffffff", stroke="none", sw=0)
                s.text(x, y, label, size=16)
            elif m[0] == "note":
                _, x, y, w, h, label = m
                s.rect(x, y, w, h, rx=0, fill=NOTE_FILL, stroke=NOTE_STROKE, sw=1.5)
                s.text(x + w / 2, y + h / 2 + 6, label, size=SIZE, anchor="middle")
            else:
                _, x, y, label, anchor, fill, *rest = m
                size, weight = (rest + [SIZE, 400])[:2] if rest else (SIZE, 400)
                s.parts.append(
                    f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" font-weight="{weight}"'
                    f' text-anchor="{anchor}" fill="{fill}" stroke="#ffffff" stroke-width="6"'
                    f' stroke-linejoin="round" paint-order="stroke">{escape(label)}</text>'
                )
        return s


# ====================================================================================== UC03
def uc05() -> Seq:
    q = Seq(
        "Biểu đồ tuần tự mức thiết kế UC03 – Tạo job lồng tiếng",
        [("user", "Người dùng"), ("web", ":Giao diện web"), ("router", ":Router job"), ("store", ":Kho tệp"),
         ("orch", ":Orchestrator"), ("credit", ":Dịch vụ credit"), ("pg", ":PostgreSQL"), ("redis", ":Redis")],
        width=1500, gap=185,
    )
    q.msg("user", "web", "bấm Bắt đầu\nlồng tiếng")
    q.msg("web", "router", "gửi video")
    q.on("router")
    q.msg("router", "orch", "kiểm hàng đợi")
    q.self_call("router", "kiểm dung lượng ổ đĩa")
    q.frame("break", "hàng đợi đầy hoặc ổ đĩa còn dưới 20 GB", "web", "orch")
    q.ret("router", "web", "báo bận\nhoặc đĩa đầy")
    q.end()
    q.msg("router", "store", "lưu tệp video")
    q.self_call("router", "đọc thông tin video (ffprobe)")
    q.frame("break", "tệp quá 2048 MB, sai định dạng, quá 30 phút hoặc không có âm thanh", "web", "credit")
    q.msg("router", "store", "xoá thư mục job")
    q.ret("router", "web", "báo lỗi\ntệp video")
    q.end()
    q.msg("router", "pg", "mở giao dịch")
    q.msg("router", "orch", "kiểm lại hàng đợi")
    q.frame("break", "hàng đợi vừa đầy", "web", "pg")
    q.msg("router", "pg", "huỷ giao dịch (ROLLBACK)")
    q.msg("router", "store", "xoá thư mục job")
    q.ret("router", "web", "báo bận")
    q.end()
    q.msg("router", "credit", "quote()")
    q.ret("credit", "router", "số credit cần dùng")
    q.frame("break", "giá cao hơn số đã báo", "web", "pg")
    q.msg("router", "pg", "huỷ giao dịch (ROLLBACK)")
    q.msg("router", "store", "xoá thư mục job")
    q.ret("router", "web", "báo giá đã đổi")
    q.end()
    q.msg("router", "orch", "tạo job")
    q.msg("orch", "pg", "thêm job (queued), 7 khâu")
    # giá một phút tối thiểu 1 credit nên job mới luôn có phí: không cần khung opt (khớp Hình 2.16, 2.23)
    q.msg("router", "orch", "giữ tạm credit")
    q.msg("orch", "credit", "hold()")
    q.msg("credit", "pg", "khoá tài khoản")
    q.frame("alt", "đủ số dư", "router", "pg")
    q.msg("credit", "pg", "thêm khoản giữ,\nghi sổ −credit,\ntrừ số dư")
    q.other("thiếu số dư")
    q.ret("credit", "orch", "lỗi thiếu credit")
    q.ret("orch", "router", "lỗi thiếu credit")
    q.end()
    q.frame("break", "thiếu số dư", "web", "pg")
    q.msg("router", "pg", "huỷ giao dịch (ROLLBACK)")
    q.msg("router", "store", "xoá thư mục job")
    q.ret("router", "web", "thiếu credit")
    q.end()
    q.msg("router", "store", "ghi job.json")
    q.msg("router", "pg", "chốt giao dịch (COMMIT)")
    q.msg("router", "orch", "advance()")
    q.on("orch")
    q.msg("orch", "pg", "khoá điều phối, tìm job đang chạy")
    q.frame("alt", "không có job nào đang chạy", "orch", "redis")
    q.msg("orch", "pg", "job → running, khâu extract")
    q.other("đang có job khác chạy")
    q.self_call("orch", "job ở lại queued, chờ lượt")
    q.end()
    q.off("orch")
    q.msg("router", "pg", "chốt giao dịch (COMMIT)")
    q.frame("opt", "job vừa chuyển sang running", "router", "redis")
    q.msg("router", "orch", "báo đã chốt")
    q.on("orch")
    q.msg("orch", "redis", "đẩy khâu extract vào hàng cpu")
    q.off("orch")
    q.end()
    q.ret("router", "web", "job đã tạo")
    q.off("router")
    q.msg("web", "router", "mở luồng SSE")
    q.ret("web", "user", "màn hình tiến độ")
    return q


# ====================================================================================== UC06
def uc09() -> Seq:
    q = Seq(
        "Biểu đồ tuần tự mức thiết kế UC06 – Chỉnh sửa phụ đề, tạo lại video",
        [("user", "Người dùng"), ("web", ":Giao diện web"), ("router", ":Router"), ("orch", ":Orchestrator"),
         ("credit", ":Dịch vụ credit"), ("pg", ":PostgreSQL"), ("redis", ":Redis"), ("runner", ":StageRunner"),
         ("core", ":Lõi dubcore")],
        width=1560, gap=172, x0=84, step=33,  # hình dài: giảm khoảng cách dòng để chữ in ra không quá nhỏ
    )
    # --- mở câu: bấm dòng thời gian hoặc danh sách, trình duyệt tự xử lý (docs/adr/1034)
    q.frame("alt", "chọn trên dòng thời gian", "user", "router")
    q.msg("user", "web", "bấm tại\nthời điểm t")
    q.self_call("web", "mở câu ở t")
    q.other("chọn trong danh sách")
    q.msg("user", "web", "bấm câu")
    q.end()
    # --- sửa một câu
    q.msg("user", "web", "sửa lời Việt")
    q.msg("web", "router", "lưu lời Việt")
    q.on("router")
    q.msg("router", "pg", "khoá job và câu")
    q.frame("alt", "job không bận và version khớp", "web", "pg")
    q.msg("router", "pg", "ghi lời mới, version + 1")
    q.msg("router", "pg", "đánh dấu giọng câu cần sinh lại")
    q.msg("router", "pg", "chốt giao dịch (COMMIT)")
    q.ret("router", "web", "câu đã lưu")
    q.other("job không bận, version lệch")
    q.ret("router", "web", "báo câu đã bị\nsửa ở nơi khác")
    q.other("job đang bận hoặc đã lưu trữ")
    q.ret("router", "web", "từ chối,\nchỉ cho xem")
    q.end()
    q.off("router")
    # --- tạo lại video
    q.msg("user", "web", "Tạo lại video")
    q.msg("web", "router", "chạy lại từ tts,\ncâu đã đổi")
    q.on("router")
    q.msg("router", "orch", "rerun(tts)")
    q.on("orch")
    q.msg("orch", "pg", "khoá job, kiểm trạng thái")
    q.frame("break", "job đã lưu trữ, đang bận, còn yêu cầu chưa xong hoặc hàng chờ đầy", "web", "pg")
    q.ret("orch", "router", "từ chối")
    q.ret("router", "web", "báo lý do")
    q.end()
    q.msg("orch", "credit", "quote()")
    q.ret("credit", "orch", "số credit\n(0 khi miễn phí)")
    q.frame("break", "giá cao hơn số đã báo", "web", "credit")
    q.ret("orch", "router", "giá đã đổi")
    q.ret("router", "web", "báo giá đã đổi")
    q.end()
    q.msg("orch", "pg", "lượt chạy mới,\nđặt lại tts, mix,\njob → queued")
    # bảng giá đặt "tính như lồng mới" cho lần tạo lại video: giữ tạm credit như Hình 2.17 (II.31)
    q.frame("opt", "giá lớn hơn 0", "orch", "pg")
    q.msg("orch", "credit", "hold()")
    q.msg("credit", "pg", "khoá tài khoản")
    q.frame("alt", "đủ số dư", "orch", "pg")
    q.msg("credit", "pg", "thêm khoản giữ,\nghi sổ −credit,\ntrừ số dư")
    q.other("thiếu số dư")
    q.ret("credit", "orch", "lỗi thiếu credit")
    q.end()
    q.end()
    q.frame("break", "thiếu số dư", "web", "pg")
    q.ret("orch", "router", "thiếu credit")
    q.msg("router", "pg", "huỷ giao dịch (ROLLBACK)")
    q.ret("router", "web", "thiếu credit,\ngợi ý mua gói")
    q.end()
    q.ret("orch", "router", "lượt chạy mới")
    q.off("orch")
    q.msg("router", "pg", "chốt giao dịch (COMMIT)")
    q.msg("router", "orch", "advance()")
    q.on("orch")
    q.frame("alt", "đang có job khác chạy", "router", "redis")
    q.self_call("orch", "job chờ lượt ở queued")
    q.other("không có job khác chạy, chưa lồng tiếp được (thiếu giọng, sai thời gian...)")
    q.msg("orch", "pg", "job → awaiting_review")
    q.other("còn lại")
    q.msg("orch", "pg", "job → running, khâu tts")
    q.end()
    q.off("orch")
    q.msg("router", "pg", "chốt giao dịch (COMMIT)")
    q.frame("opt", "job vừa chuyển sang running", "router", "redis")
    q.msg("router", "orch", "báo đã chốt")
    q.on("orch")
    q.msg("orch", "redis", "đẩy khâu tts vào hàng gpu")
    q.off("orch")
    q.end()
    q.ret("router", "web", "đã nhận")
    q.off("router")
    # --- worker chạy khâu tts
    q.msg("redis", "runner", "run_stage(tts)")
    q.on("runner")
    q.msg("runner", "pg", "nhận khâu,\nxuất CSDL ra job.json")
    q.msg("runner", "core", "chạy khâu tts\n(tiến trình con)")
    q.on("core")
    q.self_call("core", "sinh lại câu có\nmã băm đổi", left=True)
    q.self_call("core", "nghe lại,\nsinh lại câu sai", left=True)
    q.ret("core", "runner", "tiến độ")
    q.msg("runner", "redis", "sự kiện")
    q.ret("core", "runner", "xong")
    q.off("core")
    q.msg("runner", "orch", "báo khâu tts xong")
    q.on("orch")
    q.msg("orch", "pg", "nhập job.json, khâu tts xong")
    q.msg("orch", "redis", "đẩy khâu mix vào hàng cpu")
    q.off("orch")
    q.off("runner")
    q.note("web", "core", "Khâu mix chạy theo cùng cách trên worker CPU: ghép giọng Việt với nhạc nền, tạo thêm bản kèm phụ đề")
    q.note("web", "core", "Mix xong: orchestrator chuyển job sang completed, chốt khoản credit (nếu có), ghi sự kiện trạng thái vào Redis")
    q.ret("router", "web", "video xong")
    q.ret("web", "user", "video mới")
    return q


# ====================================================================================== mức nghiệp vụ
B, C, E = "«biên»", "«điều khiển»", "«thực thể»"


def uc05_pt() -> Seq:
    """UC03 ở pha phân tích: lớp biên, điều khiển, thực thể; không nhắc công nghệ."""
    q = Seq(
        "Biểu đồ tuần tự mức nghiệp vụ UC03 – Tạo job lồng tiếng",
        [("user", "Người dùng"), ("ui", f"{B}\n:Trang tải video"), ("ctl", f"{C}\n:Điều khiển tạo job"),
         ("price", f"{E}\n:PricingSettings"), ("acc", f"{E}\n:User"), ("job", f"{E}\n:Job"),
         ("hold", f"{E}\n:CreditHold"), ("ledger", f"{E}\n:CreditLedgerEntry")],
        width=1560, gap=0, xs=[80, 290, 510, 730, 910, 1080, 1250, 1440],
    )
    q.msg("user", "ui", "chọn video,\nngôn ngữ nguồn")
    q.self_call("ui", "kiểm sơ bộ tệp, ước tính credit")
    q.frame("break", "tệp không đạt hoặc thiếu credit", "user", "ui")
    q.ret("ui", "user", "báo lỗi hoặc\nmời nạp credit")
    q.end()
    q.msg("user", "ui", "bấm Bắt đầu\nlồng tiếng")
    q.msg("ui", "ctl", "tạo job\n(video, ngôn ngữ)")
    q.on("ctl")
    q.self_call("ctl", "kiểm hàng đợi, ổ đĩa, tệp video")
    q.frame("break", "hàng đợi đầy, đĩa đầy hoặc video lỗi", "ui", "ctl")
    q.ret("ctl", "ui", "báo lỗi")
    q.end()
    q.msg("ctl", "price", "báo giá")
    q.ret("price", "ctl", "giá")
    q.msg("ctl", "acc", "lấy số dư")
    q.ret("acc", "ctl", "số dư")
    q.frame("break", "giá cao hơn số đã báo hoặc số dư nhỏ hơn giá", "ui", "acc")
    q.ret("ctl", "ui", "báo giá mới hoặc\nthiếu credit")
    q.end()
    q.msg("ctl", "job", "tạo (queued, 7 khâu)")
    q.msg("ctl", "hold", "giữ tạm credit")
    q.msg("ctl", "ledger", "ghi sổ −credit")
    q.msg("ctl", "acc", "trừ số dư")
    q.msg("ctl", "job", "xếp lượt")
    q.frame("alt", "không có job nào đang chạy", "acc", "hold")
    q.self_call("job", "chuyển running,\nchạy khâu đầu", left=True)
    q.other("đang có job khác chạy")
    q.self_call("job", "chờ lượt ở queued", left=True)
    q.end()
    q.ret("ctl", "ui", "job đã tạo,\nsố credit giữ tạm")
    q.off("ctl")
    q.ret("ui", "user", "màn hình tiến độ")
    q.note("ui", "ledger", "Job chạy lần lượt 7 khâu như biểu đồ hoạt động; xong thì chốt credit và báo người dùng")
    return q


def uc09_pt() -> Seq:
    """UC06 ở pha phân tích: sửa một câu rồi tạo lại video."""
    q = Seq(
        "Biểu đồ tuần tự mức nghiệp vụ UC06 – Chỉnh sửa phụ đề, tạo lại video",
        [("user", "Người dùng"), ("ui", f"{B}\n:Trang sửa phụ đề"), ("ctl", f"{C}\n:Điều khiển chỉnh sửa"),
         ("job", f"{E}\n:Job"), ("seg", f"{E}\n:Segment"), ("price", f"{E}\n:PricingSettings"),
         ("acc", f"{E}\n:User"), ("hold", f"{E}\n:CreditHold"), ("ledger", f"{E}\n:CreditLedgerEntry")],
        width=1780, gap=0, xs=[84, 320, 580, 800, 980, 1155, 1335, 1500, 1675],
    )
    q.frame("alt", "chọn trên dòng thời gian", "user", "ctl")
    q.msg("user", "ui", "bấm tại thời điểm t")
    q.self_call("ui", "mở câu ở t, tua video")
    q.other("chọn trong danh sách")
    q.msg("user", "ui", "bấm câu")
    q.end()
    q.msg("user", "ui", "sửa lời Việt của câu")
    q.msg("ui", "ctl", "lưu câu\n(lời mới, version)")
    q.on("ctl")
    q.msg("ctl", "job", "kiểm job không bận")
    q.msg("ctl", "seg", "kiểm version")
    q.frame("alt", "job không bận và version khớp", "ui", "seg")
    q.msg("ctl", "seg", "cập nhật lời Việt, version + 1")
    q.msg("ctl", "seg", "đánh dấu giọng cần sinh lại")
    q.ret("ctl", "ui", "câu đã lưu")
    q.other("job không bận, version lệch")
    q.ret("ctl", "ui", "báo câu đã bị sửa")
    q.other("job đang bận hoặc đã lưu trữ")
    q.ret("ctl", "ui", "chỉ cho xem")
    q.end()
    q.off("ctl")
    q.msg("user", "ui", "bấm Tạo lại video")
    q.msg("ui", "ctl", "tạo lại video")
    q.on("ctl")
    q.msg("ctl", "job", "kiểm trạng thái")
    q.frame("break", "job đã lưu trữ, đang bận hoặc hàng chờ đầy", "ui", "job")
    q.ret("ctl", "ui", "báo lý do")
    q.end()
    q.msg("ctl", "price", "báo giá")
    q.ret("price", "ctl", "giá (0 khi miễn phí)")
    q.msg("ctl", "acc", "lấy số dư")
    q.ret("acc", "ctl", "số dư")
    q.frame("break", "giá cao hơn số đã báo hoặc số dư nhỏ hơn giá", "ui", "acc")
    q.ret("ctl", "ui", "báo giá mới hoặc thiếu\ncredit, gợi ý mua gói")
    q.end()
    q.msg("ctl", "job", "lượt chạy mới\ntừ khâu tts")
    # bảng giá đặt "tính như lồng mới" cho lần tạo lại video (II.31)
    q.frame("opt", "giá lớn hơn 0", "ctl", "ledger")
    q.msg("ctl", "hold", "giữ tạm credit")
    q.msg("ctl", "ledger", "ghi sổ −credit")
    q.msg("ctl", "acc", "trừ số dư")
    q.end()
    q.ret("ctl", "ui", "đã nhận")
    q.off("ctl")
    q.note("ui", "ledger", "Job chạy lại khâu tts (chỉ câu đã sửa) và mix; xong thì chốt credit (nếu có) và người dùng xem video mới")
    return q


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, fn in (("tuan_tu_uc05", uc05), ("tuan_tu_uc09", uc09), ("tuan_tu_pt_uc05", uc05_pt),
                     ("tuan_tu_pt_uc09", uc09_pt)):
        q = fn()
        svg = q.render()
        (OUT / f"{name}.svg").write_text(svg.render(), encoding="utf-8")
        print(name, svg.width, svg.height)
        for w in q.warn:
            print("  !", w)
