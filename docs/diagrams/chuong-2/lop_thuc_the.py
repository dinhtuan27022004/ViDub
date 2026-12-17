"""Hình 2.19: biểu đồ lớp thực thể của toàn hệ thống, một hình (Chương II, mục 2.3.1 d).

Thuộc tính lấy từ server/app/db/models.py (kiểu Python); phương thức là trách nhiệm
của lớp ở mức thiết kế, khi cài đặt nằm ở module nghiệp vụ (Bảng 2.25). Trước 07/12/2026 hình
được chia làm hai (nhóm job và nhóm credit); người dùng yêu cầu gộp thành một. 15/12/2026: MosItem – MosRating
đổi thành kết hợp, đầu Job của Job – CreditHold là 0..1, PricingSettings thêm hai cột tự hoàn, Job thêm archived (cờ lưu trữ khi dọn sâu).

Chạy: python lop_thuc_the.py <thư mục ra>  → lop_thuc_the.svg
Chụp PNG: node ../chuong-3/render.cjs <thư mục ra> (cần PW_MODULE, FONT_DIR như các hình khác).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chuong-3"))
from svgkit import GRAY, INK, NOTE_FILL, NOTE_STROKE, Svg  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")

CW = 330                       # bề rộng hộp lớp
G = 56                         # khe giữa hai cột
XS = [40 + i * (CW + G) for i in range(4)]   # mép trái 4 cột
W = XS[-1] + CW + 40
HEAD, ROW, PAD = 46, 24, 10    # chiều cao tên lớp, mỗi dòng, lề trong ngăn
FS = 17


class Box:
    def __init__(self, name, attrs, methods, note=None):
        self.name, self.attrs, self.methods, self.note = name, attrs, methods, note
        self.x = self.y = 0

    @property
    def h(self):
        if self.note:
            return HEAD + ROW + 2 * PAD
        h = HEAD + len(self.attrs) * ROW + 2 * PAD
        if self.methods:
            h += len(self.methods) * ROW + 2 * PAD
        return h

    # điểm neo
    def top(self, dx=0):
        return (self.x + CW / 2 + dx, self.y)

    def bottom(self, dx=0):
        return (self.x + CW / 2 + dx, self.y + self.h)

    def left(self, y=None):
        return (self.x, self.y + (y if y is not None else self.h / 2))

    def right(self, y=None):
        return (self.x + CW, self.y + (y if y is not None else self.h / 2))

    def draw(self, s: Svg):
        x, y = self.x, self.y
        s.rect(x, y, CW, self.h, fill="#ffffff", stroke=INK, sw=2)
        s.text(x + CW / 2, y + 31, self.name, size=20, weight=700, anchor="middle")
        cy = y + HEAD
        s.line(x, cy, x + CW, cy, sw=2)
        if self.note:
            s.text(x + CW / 2, cy + PAD + 18, self.note, size=FS, anchor="middle", fill=GRAY)
            return
        for i, a in enumerate(self.attrs):
            s.text(x + 14, cy + PAD + 17 + i * ROW, a, size=FS)
        if self.methods:
            cy += len(self.attrs) * ROW + 2 * PAD
            s.line(x, cy, x + CW, cy, sw=2)
            for i, m in enumerate(self.methods):
                s.text(x + 14, cy + PAD + 17 + i * ROW, m, size=FS)


def place(grid, top=96, gap=64):
    """grid: list hàng, mỗi hàng 4 ô (Box hoặc None). Trả về (mép trên, đáy) của từng hàng."""
    y, rows = top, []
    for row in grid:
        hmax = 0
        for col, b in enumerate(row):
            if b is None:
                continue
            b.x, b.y = XS[col], y
            hmax = max(hmax, b.h)
        rows.append((y, y + hmax))
        y += hmax + gap
    return rows


def diamond_at(s: Svg, x, y, direction):
    """Hình thoi đặc (hợp thành) đặt sát mép lớp toàn thể; direction là hướng đi ra khỏi lớp."""
    L, Hh = 26, 9
    dx, dy = {"down": (0, 1), "up": (0, -1), "left": (-1, 0), "right": (1, 0)}[direction]
    px, py = -dy, dx
    pts = [(x, y), (x + dx * L / 2 + px * Hh, y + dy * L / 2 + py * Hh),
           (x + dx * L, y + dy * L), (x + dx * L / 2 - px * Hh, y + dy * L / 2 - py * Hh)]
    s.polygon(pts, fill=INK, stroke=INK, sw=1.5)
    return (x + dx * L, y + dy * L)


def mult(s: Svg, x, y, t, anchor="start"):
    s.text(x, y, t, size=17, anchor=anchor)


def legend(s: Svg, x, y, w=390):
    s.rect(x, y, w, 150, fill="#ffffff", stroke="#a9a89f", sw=1.5, dash="6 5")
    s.text(x + 16, y + 32, "Ký hiệu", size=17, weight=700)
    s.line(x + 16, y + 66, x + 120, y + 66)
    diamond_at(s, x + 16, y + 66, "right")
    s.text(x + 136, y + 72, "hợp thành", size=17)
    s.line(x + 16, y + 104, x + 120, y + 104)
    s.text(x + 136, y + 110, "kết hợp", size=17)
    s.text(x + 16, y + 138, "-thuộc tính: kiểu, +phương thức()", size=15, fill=GRAY)


# ------------------------------------------------------------------ hình
def fig() -> Svg:
    user = Box("User", ["-email: str", "-display_name: str", "-role: str", "-status: str",
                        "-balance: int", "-password_hash: str"],
               ["+register()", "+login(), +logout()", "+lock(reason), +unlock()", "+adjust_credit(amount)"])
    token = Box("AuthToken", ["-purpose: str", "-token_hash: str", "-expires_at: datetime",
                              "-used_at: datetime"], ["+issue(user, purpose)", "+consume()"])
    voice = Box("Voice", ["-name: str", "-gender: str", "-audio_path: str", "-duration: float",
                          "-source_type: str"], ["+upload(audio)", "+preview()", "+rename(name)", "+delete()"])
    job = Box("Job", ["-title: str", "-status: str", "-source_lang: str", "-current_stage: str",
                      "-progress: float", "-run_no: int", "-options: dict", "-story: dict",
                      "-archived: bool"],
              ["+create(video, options)", "+advance()", "+request_cancel()", "+rerun(from_stage)", "+delete()"])
    task = Box("Task", ["-action: str", "-status: str", "-params: dict", "-result: dict"],
               ["+enqueue()", "+finish(result)"])
    speaker = Box("Speaker", ["-label: str", "-name: str", "-gender: str", "-voice_mode: str",
                              "-ref_audio: str"],
                  ["+rename(name)", "+choose_voice(voice)", "+merge(other)", "+replace_reference(spans)"])
    matrix = Box("JobAddressMatrix", ["-self_terms: dict", "-cells: list", "-status: str", "-version: int"],
                 ["+edit_cell(from, to, term)", "+set_gender(speaker, gender)", "+approve()"])
    stage = Box("JobStage", ["-stage: str", "-status: str", "-adapter: str", "-attempt: int",
                             "-progress: float"], ["+start(worker)", "+heartbeat(progress)", "+finish(metrics)",
                                                   "+fail(error)"])
    seg = Box("Segment", ["-start_sec: float", "-end_sec: float", "-text: str", "-vi: str",
                          "-version: int", "-tts_hash: str", "-keep_original: bool"],
              ["+edit_vi(text, version)", "+change_speaker(label)", "+set_keep_original(flag)", "+mark_stale()"])
    output = Box("Output", ["-run_no: int", "-kind: str", "-path: str", "-duration: float"], ["+download()"])
    audit = Box("AdminAuditLog", ["-action: str", "-target: str", "-before: dict", "-after: dict",
                                  "-reason: str"], ["+record(action, before, after)"])
    pack = Box("CreditPack", ["-name: str", "-credits: int", "-price_vnd: int", "-is_active: bool"],
               ["+create(), +update()", "+set_active(flag)"])
    hold = Box("CreditHold", ["-minutes: int", "-credits_per_minute: int", "-amount: int", "-status: str",
                              "-settled_reason: str"], ["+hold(job, minutes)", "+settle(reason)"])
    ledger = Box("CreditLedgerEntry", ["-seq: int", "-type: str", "-amount: int", "-balance_after: int",
                                       "-idempotency_key: str"], ["+append()"])
    order = Box("Order", ["-code: str", "-credits: int", "-amount_vnd: int", "-status: str",
                          "-invoice_no: str", "-expires_at: datetime"],
                ["+create(pack)", "+confirm(), +complete()", "+expire()", "+refund(reason)"])
    event = Box("PaymentEvent", ["-provider: str", "-event_id: str", "-amount_vnd: int", "-content: str",
                                 "-result: str"], ["+match_order()", "+resolve(order)"])
    pricing = Box("PricingSettings", ["-credits_per_minute: int", "-signup_bonus: int",
                                      "-new_voice_policy: str", "-rerender_free: bool",
                                      "-auto_refund_failed: bool", "-auto_refund_cancelled: bool"],
                  ["+quote(minutes): int", "+save()"])
    mset = Box("MosSet", ["-name: str", "-status: str", "-criteria: list"], ["+create(), +close()", "+summarize()"])
    msess = Box("MosSession", ["-response_code: str", "-rater_name: str", "-item_order: list"],
                ["+start()", "+submit()"])
    mitem = Box("MosItem", ["-system: str", "-audio_path: str", "-reference_path: str", "-text_vi: str"], [])
    mrate = Box("MosRating", ["-naturalness: int", "-similarity: int", "-sync: int", "-comment: str"],
                ["+rate(scores)"])

    grid = [[token, audit, pricing, pack],
            [voice, user, ledger, order],
            [speaker, job, hold, event],
            [seg, stage, task, None],
            [matrix, output, None, None],
            [mitem, mset, msess, mrate]]
    rows = place(grid)
    s = Svg(W, int(rows[-1][1] + 110), "Biểu đồ lớp thực thể của hệ thống ViDub")
    gy01 = (rows[0][1] + rows[1][0]) / 2          # khe ngang giữa hàng 0 và 1
    gy12 = (rows[1][1] + rows[2][0]) / 2
    xg01 = XS[0] + CW + G / 2                     # khe dọc giữa cột 0 và 1
    xg12 = XS[1] + CW + G / 2
    ytop = 70                                     # điểm nối ngang trên các hộp cùng hàng

    def vline(a, b, ma, mb, x=None):
        """Đường dọc từ đáy a xuống đỉnh b (cùng cột)."""
        x = x if x is not None else a.x + CW / 2
        s.line(x, a.y + a.h, x, b.y)
        mult(s, x + 10, a.y + a.h + 24, ma)
        mult(s, x + 10, b.y - 10, mb)

    def hline(a, b, ma, mb, dy=ytop):
        """Đường ngang từ mép phải a sang mép trái b (cùng hàng)."""
        y = a.y + dy
        s.line(a.x + CW, y, b.x, y)
        mult(s, a.x + CW + 8, y - 10, ma)          # nhãn đầu a ở trên đường,
        mult(s, b.x - 8, y + 24, mb, "end")        # nhãn đầu b ở dưới: khe hẹp, tránh dính nhau

    # --- nhóm tài khoản
    vline(audit, user, "*", "1")                                    # User – AdminAuditLog
    xp, xup = pricing.x + CW / 2, user.x + CW - 82                  # User – PricingSettings (created_by)
    s.poly([(xp, pricing.y + pricing.h), (xp, gy01 - 14), (xup, gy01 - 14), (xup, user.y)])
    mult(s, xp + 10, pricing.y + pricing.h + 24, "*")
    mult(s, xup - 6, user.y - 10, "0..1", "end")
    hline(voice, user, "*", "0..1")                                 # User – Voice
    hline(user, ledger, "1", "*")                                   # User – CreditLedgerEntry
    vline(user, job, "1", "*")                                      # User – Job
    xt, xu = token.x + CW / 2, user.x + 50                          # User – AuthToken
    s.poly([(xt, token.y + token.h), (xt, gy01), (xu, gy01), (xu, user.y)])
    mult(s, xt + 10, token.y + token.h + 24, "*")
    mult(s, xu - 10, user.y - 10, "1", "end")
    # --- nhóm credit và thanh toán
    xg23 = XS[2] + CW + G / 2                     # khe dọc giữa cột 2 và 3
    xu, xo = user.x + CW - 36, order.x + 50                         # User – Order, qua khe trên
    s.poly([(xu, user.y), (xu, gy01), (xo, gy01), (xo, order.y)])
    mult(s, xu + 10, user.y - 10, "1")
    mult(s, xo - 10, order.y - 10, "*", "end")
    hline(ledger, order, "*", "0..1")                               # CreditLedgerEntry – Order
    vline(pack, order, "1", "*")                                    # CreditPack – Order
    vline(order, event, "0..1", "*")                                # Order – PaymentEvent
    xh = hold.x + 50                                                # User – CreditHold, qua khe dưới
    xuh = user.x + CW - 76
    s.poly([(xuh, user.y + user.h), (xuh, gy12), (xh, gy12), (xh, hold.y)])
    mult(s, xuh - 8, user.y + user.h + 24, "1", "end")
    mult(s, xh - 10, hold.y - 10, "*", "end")
    vline(ledger, hold, "*", "0..1")                                # CreditLedgerEntry – CreditHold
    hline(job, hold, "0..1", "*")                                   # Job – CreditHold (khoản giữ còn khi xoá job)
    xt = user.x + CW - 20                                           # User – Task, qua khe dưới rồi khe phải
    yt = gy12 - 14
    s.poly([(xt, user.y + user.h), (xt, yt), (xg23, yt), (xg23, task.y + 40), (task.x + CW, task.y + 40)])
    mult(s, xt - 8, yt + 4, "1", "end")
    mult(s, task.x + CW + 8, task.y + 30, "*")
    # --- nhóm job và giọng
    vline(voice, speaker, "0..1", "*")                              # Voice – Speaker
    vline(speaker, seg, "0..1", "*")                                # Speaker – Segment (null trước diarize)
    y = job.y + ytop                                                # Job ◆ Speaker
    p = diamond_at(s, job.x, y, "left")
    s.line(*p, speaker.x + CW, y)
    mult(s, speaker.x + CW + 10, y - 10, "*")
    x0, y0 = job.bottom()                                           # Job ◆ JobStage
    p = diamond_at(s, x0, y0, "down")
    s.line(*p, x0, stage.y)
    mult(s, x0 + 10, stage.y - 10, "7")
    # Job ◆ Segment, Job ◆ JobAddressMatrix: mỗi quan hệ một hình thoi và một thanh dọc riêng ở khe trái của Job
    y = job.y + job.h - 40
    for b, m, yd, xb in [(seg, "*", y - 44, job.x - 34), (matrix, "0..1", y, job.x - 18)]:
        p = diamond_at(s, job.x, yd, "left")
        by = b.y + b.h / 2
        if b is matrix:                    # thanh dọc đi ngay dưới hình thoi
            s.poly([(p[0] + 8, yd), (xb, yd), (xb, by), (b.x + CW, by)])
        else:
            s.poly([p, (xb, yd), (xb, by), (b.x + CW, by)])
        if b is matrix:                    # dưới đường: thanh dọc dừng ở đây nên chữ không đè lên thanh
            mult(s, b.x + CW + 6, by + 22, m)
        else:
            mult(s, b.x + CW + 6, by - 10, m)
    # Job ◆ Output: thanh dọc ở khe phải của Job
    p = diamond_at(s, job.x + CW, y, "right")
    yo = output.y + output.h / 2
    s.poly([p, (xg12, y), (xg12, yo)])
    s.line(xg12, yo, output.x + CW, yo)
    mult(s, output.x + CW + 8, yo - 10, "*")
    # Job – Task (kết hợp: tác vụ nghe thử giọng độc lập, job_id rỗng; tác vụ thuộc job xoá theo job)
    yd = job.y + job.h - 90
    assert yd > hold.y + hold.h + 40, (yd, hold.y + hold.h)
    xk = task.x + CW / 2
    s.poly([(job.x + CW, yd), (xk, yd), (xk, task.y)])
    mult(s, job.x + CW + 10, yd - 10, "0..1")
    mult(s, xk + 10, task.y - 10, "*")
    # --- nhóm khảo sát MOS (không gắn với User)
    y = mset.y + ytop
    p = diamond_at(s, mset.x, y, "left")                            # MosSet ◆ MosItem
    s.line(*p, mitem.x + CW, y)
    mult(s, mitem.x + CW + 10, y - 10, "*")
    hline(mset, msess, "1", "*")                                    # MosSet – MosSession
    p = diamond_at(s, msess.x + CW, y, "right")                     # MosSession ◆ MosRating
    s.line(*p, mrate.x, y)
    mult(s, mrate.x - 10, y - 10, "*", "end")
    gb = rows[-1][1] + 40                                           # MosItem – MosRating: kết hợp (MosRating
    xi, xr = mitem.x + CW / 2, mrate.x + CW / 2                     # chỉ là thành phần của MosSession)
    s.poly([(xi, mitem.y + mitem.h), (xi, gb), (xr, gb), (xr, mrate.y + mrate.h)])
    mult(s, xi + 10, mitem.y + mitem.h + 24, "1")
    mult(s, xr + 10, mrate.y + mrate.h + 24, "*")

    # ký hiệu và ghi chú ở các ô trống
    legend(s, XS[3], task.y, w=CW)
    nx, ny = XS[2], matrix.y
    s.rect(nx, ny, 2 * CW + G, 138, fill=NOTE_FILL, stroke=NOTE_STROKE, sw=1.5)
    s.lines(nx + 18, ny + 32, ["Tác vụ nghe thử giọng độc lập với Job (0..1); tác vụ thuộc Job bị xoá theo Job.",
                               "Các tham chiếu quản trị viên tới User (locked_by, admin_id, target_user_id,",
                               "resolved_by) thể hiện đầy đủ ở lược đồ CSDL (Hình 2.24).",
                               "Nhóm Mos không gắn với User: người chấm nhận response_code, không cần tài khoản."],
            size=15, anchor="start", gap=25)
    for b in [token, audit, hold, pricing, voice, user, ledger, pack, speaker, job, order, event,
              seg, stage, task, matrix, output, mitem, mset, msess, mrate]:
        b.draw(s)
    return s


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    svg = fig()
    (OUT / "lop_thuc_the.svg").write_text(svg.render(), encoding="utf-8")
    print("ok", svg.width, svg.height)
