"""Lược đồ cơ sở dữ liệu (Chương II, mục 2.4): một hình cho cả 24 bảng, màu và cách vẽ theo mẫu đồ án
(mauDoAn.pdf, Hình 2.17, kiểu Visual Paradigm): hộp cam, khoá chính có chìa khoá vàng và in đậm,
khoá ngoại in nghiêng, cột kiểu dữ liệu bên phải, dấu N là cột cho phép NULL, đường nối nét đứt 1 – n.

Mỗi bảng ghi khoá chính, khoá ngoại và các cột chính.
Dữ liệu cột lấy từ server/app/db/models.py (07/12/2026; 15/12/2026 thêm jobs.archived, cột tự hoàn của
pricing_settings, minutes/credits_per_minute của credit_holds, credit_ledger.job_id, mos_items.reference_path/
src_job_id, admin_audit_log.target; khoá ngoại cho phép rỗng ghi 0..1; vẽ đủ admin_id, target_user_id).

Chạy: python luoc_do_csdl.py <thư mục ra>  → luoc_do_csdl.svg
Chụp PNG: node ../chuong-3/render.cjs <thư mục ra> (deviceScaleFactor 2; cần PW_MODULE, FONT_DIR).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chuong-3"))
from svgkit import Svg  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")

# màu lấy từ hình mẫu
FILL = "#f5b67a"      # nền hộp
SEP = "#fceda1"       # vạch giữa các dòng
BORDER = "#3e3227"    # viền hộp
TXT = "#2b2118"
TYPE = "#3f3b38"
LINE = "#404040"      # đường nối
KEY = "#e8b400"       # chìa khoá
COLICON = "#3b78c4"   # biểu tượng cột
FKICON = "#2e9a4a"    # mũi tên khoá ngoại

CW, G = 285, 64                # bề rộng hộp, khe giữa hai cột
XS = [30 + i * (CW + G) for i in range(6)]
HEAD, ROW, FS = 28, 20, 13
GAPV = 92                      # khe giữa hai hàng (đủ cho nhiều làn đường nối)

TABLES = {
    "users": [("id", "text", "P"), ("email", "text", ""), ("display_name", "text", ""), ("password_hash", "text", "N"), ("role", "text", ""), ("status", "text", ""), ("balance", "integer", ""), ("session_version", "integer", ""), ("locked_by", "text", "FN"), ("created_at", "timestamptz", "")],
    "auth_tokens": [("id", "bigint", "P"), ("user_id", "text", "F"), ("purpose", "text", ""), ("token_hash", "text", ""), ("expires_at", "timestamptz", ""), ("used_at", "timestamptz", "N")],
    "login_attempts": [("id", "bigint", "P"), ("email", "text", ""), ("scope", "text", ""), ("ip", "text", ""), ("ok", "boolean", ""), ("created_at", "timestamptz", "")],
    "admin_audit_log": [("id", "text", "P"), ("actor_id", "text", "F"), ("target_user_id", "text", "FN"), ("action", "text", ""), ("target", "text", "N"), ("before", "jsonb", "N"), ("after", "jsonb", "N"), ("reason", "text", "N"), ("created_at", "timestamptz", "")],
    "jobs": [("id", "text", "P"), ("owner_id", "text", "F"), ("title", "text", ""), ("status", "text", ""), ("current_stage", "text", "N"), ("source_lang", "text", ""), ("options", "jsonb", ""), ("progress", "double", ""), ("run_no", "integer", ""), ("run_params", "jsonb", "N"), ("story", "jsonb", "N"), ("billing_kind", "text", "N"), ("archived", "boolean", ""), ("created_at", "timestamptz", "")],
    "job_stages": [("job_id", "text", "PF"), ("stage", "text", "P"), ("seq", "smallint", ""), ("status", "text", ""), ("queue", "text", ""), ("adapter", "text", "N"), ("attempt", "smallint", ""), ("progress", "double", ""), ("error", "jsonb", "N")],
    "segments": [("job_id", "text", "PF"), ("idx", "integer", "P"), ("speaker_label", "text", "FN"), ("start_sec", "double", ""), ("end_sec", "double", ""), ("text", "text", ""), ("vi", "text", "N"), ("version", "integer", ""), ("tts_hash", "text", "N"), ("tts_audio", "text", "N"), ("keep_original", "boolean", "")],
    "speakers": [("job_id", "text", "PF"), ("label", "text", "P"), ("voice_id", "text", "FN"), ("name", "text", "N"), ("gender", "text", "N"), ("voice_mode", "text", ""), ("ref_audio", "text", "")],
    "job_address_matrix": [("job_id", "text", "PF"), ("status", "text", ""), ("version", "integer", ""), ("self_terms", "jsonb", ""), ("cells", "jsonb", ""), ("approved_version", "integer", "N")],
    "voices": [("id", "text", "P"), ("owner_id", "text", "FN"), ("name", "text", ""), ("gender", "text", "N"), ("audio_path", "text", ""), ("duration", "double", ""), ("source_type", "text", "")],
    "tasks": [("id", "text", "P"), ("job_id", "text", "FN"), ("owner_id", "text", "F"), ("segment_idx", "integer", "N"), ("action", "text", ""), ("status", "text", ""), ("params", "jsonb", ""), ("result", "jsonb", "N")],
    "outputs": [("job_id", "text", "PF"), ("run_no", "integer", "P"), ("kind", "text", "P"), ("path", "text", ""), ("mime", "text", ""), ("size_bytes", "bigint", ""), ("duration", "double", "N")],
    "job_events": [("id", "bigint", "P"), ("job_id", "text", "F"), ("type", "text", ""), ("stage", "text", "N"), ("data", "jsonb", ""), ("created_at", "timestamptz", "")],
    "job_metrics": [("job_id", "text", "PF"), ("run_no", "integer", "P"), ("tts_adapter", "text", ""), ("data", "jsonb", ""), ("computed_at", "timestamptz", "")],
    "credit_packs": [("id", "text", "P"), ("name", "text", ""), ("credits", "integer", ""), ("price_vnd", "integer", ""), ("is_active", "boolean", ""), ("sort_order", "integer", "")],
    "orders": [("id", "text", "P"), ("code", "text", ""), ("user_id", "text", "F"), ("pack_id", "text", "F"), ("credits", "integer", ""), ("amount_vnd", "integer", ""), ("status", "text", ""), ("invoice_no", "text", "N"), ("expires_at", "timestamptz", ""), ("paid_at", "timestamptz", "N")],
    "payment_events": [("id", "text", "P"), ("order_id", "text", "FN"), ("resolved_by", "text", "FN"), ("provider", "text", ""), ("event_id", "text", ""), ("amount_vnd", "integer", ""), ("content", "text", "N"), ("result", "text", "")],
    "pricing_settings": [("id", "integer", "P"), ("created_by", "text", "FN"), ("credits_per_minute", "integer", ""), ("signup_bonus", "integer", ""), ("new_voice_policy", "text", ""), ("rerender_free", "boolean", ""), ("auto_refund_failed", "boolean", ""), ("auto_refund_cancelled", "boolean", "")],
    "credit_holds": [("id", "text", "P"), ("user_id", "text", "F"), ("job_id", "text", ""), ("run_no", "integer", ""), ("purpose", "text", ""), ("minutes", "integer", ""), ("credits_per_minute", "integer", ""), ("amount", "integer", ""), ("status", "text", ""), ("settled_reason", "text", "N")],
    "credit_ledger": [("id", "text", "P"), ("user_id", "text", "F"), ("hold_id", "text", "FN"), ("order_id", "text", "FN"), ("admin_id", "text", "FN"), ("job_id", "text", "N"), ("seq", "bigint", ""), ("type", "text", ""), ("amount", "integer", ""), ("balance_after", "integer", ""), ("idempotency_key", "text", "")],
    "mos_sets": [("id", "text", "P"), ("name", "text", ""), ("status", "text", ""), ("criteria", "jsonb", ""), ("closed_at", "timestamptz", "N")],
    "mos_items": [("id", "text", "P"), ("set_id", "text", "F"), ("system", "text", ""), ("audio_path", "text", ""), ("reference_path", "text", ""), ("text_vi", "text", ""), ("src_job_id", "text", "N")],
    "mos_sessions": [("id", "text", "P"), ("set_id", "text", "F"), ("response_code", "text", ""), ("rater_name", "text", "N"), ("item_order", "jsonb", "")],
    "mos_ratings": [("session_id", "text", "PF"), ("item_id", "text", "PF"), ("naturalness", "smallint", ""), ("similarity", "smallint", "N"), ("sync", "smallint", "N"), ("comment", "text", "N")],
}


class Box:
    def __init__(self, name):
        self.name, self.cols = name, TABLES[name]
        self.x = self.y = 0

    @property
    def h(self):
        return HEAD + len(self.cols) * ROW + 6

    def row_y(self, col):          # tâm dọc của dòng cột col
        i = [c[0] for c in self.cols].index(col)
        return self.y + HEAD + i * ROW + ROW / 2 + 3

    def draw(self, s: Svg):
        x, y = self.x, self.y
        tx = max(172, round(28 + 7.4 * max(len(c[0]) for c in self.cols) + 12))   # cột kiểu dữ liệu
        s.rect(x, y, CW, self.h, rx=8, fill=FILL, stroke=BORDER, sw=1.6)
        s.text(x + CW / 2, y + 19, self.name, size=14, anchor="middle", fill=TXT)
        s.line(x, y + HEAD - 2, x + CW, y + HEAD - 2, stroke=BORDER, sw=1.2)
        for i, (name, typ, flag) in enumerate(self.cols):
            ry = y + HEAD + i * ROW + 3
            if i:
                s.line(x + 4, ry, x + CW - 4, ry, stroke=SEP, sw=1.2)
            cy = ry + ROW / 2
            icon(s, x + 14, cy, flag)
            pk, fk = "P" in flag, "F" in flag
            style = f' font-weight="{700 if pk else 400}"' + (' font-style="italic"' if fk and not pk else "")
            font = "font-family=\"'Be Vietnam Pro', sans-serif\""
            s.parts.append(f'<text x="{x + 28}" y="{cy + 4.5}" {font} font-size="{FS}"{style} fill="{TXT}">{name}</text>')
            s.parts.append(f'<text x="{x + tx}" y="{cy + 4.5}" {font} font-size="{FS}"{style} fill="{TYPE}">{typ}</text>')
            if "N" in flag:
                s.rect(x + CW - 20, cy - 7, 12, 14, rx=2, fill="#ffffff", stroke=BORDER, sw=1)
                s.text(x + CW - 14, cy + 4, "N", size=10, weight=700, anchor="middle", fill=BORDER)


def icon(s: Svg, x, y, flag):
    """Biểu tượng đầu dòng như Visual Paradigm: chìa khoá (khoá chính), cột kèm mũi tên (khoá ngoại), cột."""
    if "P" in flag:
        s.circle(x - 2, y - 3, 4, fill=KEY, stroke="#9a7600", sw=1)
        s.parts.append(f'<path d="M{x - 2},{y + 1} L{x - 2},{y + 8} M{x - 2},{y + 5} L{x + 1},{y + 5}" '
                       f'stroke="#9a7600" stroke-width="1.6" fill="none"/>')
        if "F" not in flag:
            return
        x += 0
    s.rect(x - 5, y - 6, 9, 12, rx=1, fill=COLICON, stroke="#24518a", sw=0.8)
    s.line(x - 3, y - 2, x + 2, y - 2, stroke="#ffffff", sw=1)
    s.line(x - 3, y + 2, x + 2, y + 2, stroke="#ffffff", sw=1)
    if "F" in flag:
        s.parts.append(f'<path d="M{x - 8},{y - 3} Q{x - 4},{y - 10} {x + 2},{y - 8}" stroke="{FKICON}" '
                       f'stroke-width="2" fill="none"/>')


def rel(s: Svg, pts, one="1", many="n", up=False):
    """Đường nối nét đứt từ bảng được tham chiếu (phía 1, điểm đầu) tới bảng tham chiếu (phía n, điểm cuối)."""
    d = " ".join(f"{'M' if i == 0 else 'L'}{x},{y}" for i, (x, y) in enumerate(pts))
    s.parts.append(f'<path d="{d}" fill="none" stroke="{LINE}" stroke-width="1.3" stroke-dasharray="6 4"/>')

    def end(p, q, label, kind):
        (x0, y0), (x1, y1) = p, q          # p: điểm ở mép hộp, q: điểm kế tiếp trên đường
        dx, dy = (x1 > x0) - (x1 < x0), (y1 > y0) - (y1 < y0)
        px, py = -dy, dx
        if kind == "one":
            bx, by = x0 + dx * 9, y0 + dy * 9
            s.line(bx - px * 6, by - py * 6, bx + px * 6, by + py * 6, stroke=LINE, sw=1.4)
        else:
            tx, ty = x0 + dx * 12, y0 + dy * 12
            for k in (-6, 0, 6):
                s.line(tx, ty, x0 + px * k, y0 + py * k, stroke=LINE, sw=1.3)
        w = 6.6 * len(label)                 # bề rộng chữ ước lượng (cỡ 12)
        if dy:                               # đường dọc: nhãn đặt bên cạnh đường
            lx, ly = x0 + px * (7 + w / 2), y0 + dy * 18 + 4
        else:                                # đường ngang: nhãn đặt dưới đường, sau vạch
            lx, ly = x0 + dx * (12 + w / 2), (y0 - 6 if up and kind == "one" else y0 + 17)
        s.text(lx, ly, label, size=12, anchor="middle", fill=TXT)

    end(pts[0], pts[1], one, "one")
    end(pts[-1], pts[-2], many, "one" if many in ("1", "0..1") else "many")


def build() -> Svg:
    B = {n: Box(n) for n in TABLES}
    grid = [["job_events", "job_metrics", "tasks", "auth_tokens", "admin_audit_log", "credit_packs"],
            ["job_stages", "jobs", "voices", "users", "pricing_settings", "orders"],
            ["outputs", "segments", "speakers", "credit_holds", "credit_ledger", "payment_events"],
            ["job_address_matrix", "login_attempts", "mos_items", "mos_sets", "mos_sessions", "mos_ratings"]]
    y, rows = 30, []
    for r in grid:
        hmax = max(B[n].h for n in r)
        for c, n in enumerate(r):
            B[n].x, B[n].y = XS[c], y
        rows.append((y, y + hmax))
        y += hmax + GAPV
    W = XS[-1] + CW + 30
    H = int(rows[-1][1] + 190)
    s = Svg(W, H)
    b = B

    def gut(i, k):                 # làn thứ k (0..4) trong khe giữa hàng i và i+1
        return rows[i][1] + 14 + k * 16

    xg = [XS[c] + CW + G / 2 for c in range(5)]   # khe dọc giữa cột c và c+1
    T = lambda n, dx=CW / 2: (b[n].x + dx, b[n].y)                       # noqa: E731
    Bm = lambda n, dx=CW / 2: (b[n].x + dx, b[n].y + b[n].h)             # noqa: E731
    L = lambda n, dy: (b[n].x, b[n].y + dy)                              # noqa: E731
    R = lambda n, dy: (b[n].x + CW, b[n].y + dy)                         # noqa: E731

    Z = "0..1"                     # phía bảng được tham chiếu khi khoá ngoại cho phép rỗng
    # --- nhóm job
    rel(s, [T("jobs"), Bm("job_metrics")])
    x0, x1 = b["jobs"].x + 30, b["job_events"].x + CW / 2
    rel(s, [T("jobs", 30), (x0, gut(0, 2)), (x1, gut(0, 2)), Bm("job_events")])
    rel(s, [T("jobs", CW - 30), (b["jobs"].x + CW - 30, gut(0, 2)), (b["tasks"].x + 40, gut(0, 2)),
            Bm("tasks", 40)], one=Z)                                     # tasks.job_id rỗng: tác vụ nghe thử
    rel(s, [L("jobs", 40), R("job_stages", 40)])
    rel(s, [Bm("jobs"), T("segments")])
    xj = b["jobs"].x + CW - 40
    rel(s, [Bm("jobs", CW - 40), (xj, gut(1, 2)), (b["speakers"].x + 50, gut(1, 2)), T("speakers", 50)])
    yb = b["jobs"].y + b["jobs"].h - 40                    # thanh dọc trái: outputs, job_address_matrix
    for n, up, xb in [("outputs", 76, xg[0] - 8), ("job_address_matrix", 0, xg[0] + 8)]:   # mỗi quan hệ một đầu "1"
        ym = b[n].y + 50
        rel(s, [L("jobs", b["jobs"].h - 40 - up), (xb, yb - up), (xb, ym), R(n, 50)],
            many=Z if n == "job_address_matrix" else "n")
    rel(s, [L("speakers", 40), R("segments", 40)], one=Z)              # segments.speaker_label rỗng
    rel(s, [Bm("voices"), T("speakers")], one=Z)                        # speakers.voice_id rỗng
    # --- tài khoản
    rel(s, [L("users", 40), R("voices", 40)], one=Z)                    # voices.owner_id rỗng: giọng có sẵn
    rel(s, [T("users", 30), (b["users"].x + 30, gut(0, 2)), (b["tasks"].x + CW - 40, gut(0, 2)),
            Bm("tasks", CW - 40)])
    rel(s, [T("users"), Bm("auth_tokens")])
    xa = b["admin_audit_log"].x
    rel(s, [T("users", CW - 110), (b["users"].x + CW - 110, gut(0, 1)), (xa + 50, gut(0, 1)),
            Bm("admin_audit_log", 50)])                                  # actor_id
    rel(s, [T("users", CW - 75), (b["users"].x + CW - 75, gut(0, 2)), (xa + 120, gut(0, 2)),
            Bm("admin_audit_log", 120)], one=Z)                          # target_user_id rỗng
    rel(s, [T("users", CW - 30), (b["users"].x + CW - 30, gut(0, 3)), (b["orders"].x + 40, gut(0, 3)),
            T("orders", 40)])
    rel(s, [Bm("credit_packs"), T("orders")])
    rel(s, [R("users", 40), L("pricing_settings", 40)], one=Z)          # created_by rỗng
    yl = b["users"].y + b["users"].h - 50                  # users.locked_by → users
    xl = b["users"].x + CW + 46
    rel(s, [R("users", b["users"].h - 50), (xl, yl), (xl, yl + 30), R("users", b["users"].h - 20)], one=Z)
    # jobs.owner_id → users: đi trong khe dưới bảng voices
    yo = b["voices"].y + b["voices"].h + 60
    rel(s, [L("users", 112), (xg[2] - 16, b["users"].y + 112), (xg[2] - 16, yo), (b["jobs"].x + CW, yo)])
    # --- credit và thanh toán
    rel(s, [Bm("users"), T("credit_holds")])
    rel(s, [Bm("users", CW - 30), (b["users"].x + CW - 30, gut(1, 1)), (b["credit_ledger"].x + 110, gut(1, 1)),
            T("credit_ledger", 110)])                                    # user_id
    rel(s, [Bm("users", CW - 75), (b["users"].x + CW - 75, gut(1, 2)), (b["credit_ledger"].x + 40, gut(1, 2)),
            T("credit_ledger", 40)], one=Z)                              # admin_id rỗng
    rel(s, [R("credit_holds", 40), L("credit_ledger", 40)], one=Z)      # hold_id rỗng
    rel(s, [Bm("orders", 40), (b["orders"].x + 40, gut(1, 3)), (b["credit_ledger"].x + CW - 40, gut(1, 3)),
            T("credit_ledger", CW - 40)], one=Z)                         # order_id rỗng
    rel(s, [Bm("orders"), T("payment_events")], one=Z)                  # payment_events.order_id rỗng
    yu = b["users"].y + b["users"].h - 30                  # payment_events.resolved_by → users, vòng dưới
    rel(s, [L("users", b["users"].h - 30), (xg[2], yu), (xg[2], gut(2, 2)),
            (b["payment_events"].x + CW / 2, gut(2, 2)), Bm("payment_events")], one=Z, up=True)
    # --- khảo sát MOS
    rel(s, [L("mos_sets", 40), R("mos_items", 40)])
    rel(s, [R("mos_sets", 40), L("mos_sessions", 40)])
    rel(s, [R("mos_sessions", 40), L("mos_ratings", 40)])
    gb = rows[-1][1] + 30
    rel(s, [Bm("mos_items"), (b["mos_items"].x + CW / 2, gb), (b["mos_ratings"].x + CW / 2, gb),
            Bm("mos_ratings")])

    for n in TABLES:
        b[n].draw(s)
    # ký hiệu: hộp kết thúc trước đường nối mos_items – mos_ratings ở cột 2
    lx, ly = XS[0], rows[-1][1] + 30
    lw, lh = b["mos_items"].x + CW / 2 - 40 - lx, 126
    s.rect(lx, ly, lw, lh, rx=6, fill="#ffffff", stroke="#a9a89f", sw=1.2, dash="5 4")
    icon(s, lx + 20, ly + 26, "P")
    s.text(lx + 34, ly + 30, "khoá chính (in đậm)", size=13, fill=TXT)
    icon(s, lx + 20, ly + 54, "F")
    s.text(lx + 34, ly + 58, "khoá ngoại (in nghiêng)", size=13, fill=TXT)
    s.rect(lx + 14, ly + 75, 12, 14, rx=2, fill="#ffffff", stroke=BORDER, sw=1)
    s.text(lx + 20, ly + 86, "N", size=10, weight=700, anchor="middle", fill=BORDER)
    s.text(lx + 34, ly + 86, "cho phép rỗng (NULL)", size=13, fill=TXT)
    c2 = lx + 230
    rel(s, [(c2, ly + 26), (c2 + 90, ly + 26)])
    s.text(c2 + 102, ly + 30, "một – nhiều (1 – n)", size=13, fill=TXT)
    rel(s, [(c2, ly + 64), (c2 + 90, ly + 64)], one=Z)
    s.text(c2 + 102, ly + 68, "khoá ngoại cho phép rỗng: phía một là 0..1", size=13, fill=TXT)
    gray = "#6b6b66"
    s.text(c2, ly + 100, "jobs – job_address_matrix là 1 – 0..1. Cột job_id của credit_holds, credit_ledger", size=12, fill=gray)
    s.text(c2, ly + 117, "và src_job_id của mos_items cố ý không đặt khoá ngoại nên không có đường nối.", size=12, fill=gray)
    return s


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    svg = build()
    (OUT / "luoc_do_csdl.svg").write_text(svg.render(), encoding="utf-8")
    print("ok", svg.width, svg.height)
