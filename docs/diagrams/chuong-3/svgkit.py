"""Bộ vẽ SVG nhỏ cho hình của Chương 3, cùng phong cách với hình cũ (nền trắng, nét đen, chữ đen/xám)."""
from __future__ import annotations

from html import escape

INK = "#111111"
GRAY = "#6b6b66"
LINE_GRAY = "#bdbcb4"
NOTE_FILL = "#ececea"
NOTE_STROKE = "#c9c9c4"
ZONE_FILL = "#efefed"
BLUE = "#2f74d0"
BLUE_FILL = "#dde5f0"
FONT = "'Be Vietnam Pro', sans-serif"

DEFS = f"""
<defs>
  <marker id="open" viewBox="0 0 12 12" refX="11" refY="6" markerWidth="12" markerHeight="12" orient="auto-start-reverse" markerUnits="userSpaceOnUse">
    <path d="M1,1 L11,6 L1,11" fill="none" stroke="{INK}" stroke-width="1.8"/>
  </marker>
  <marker id="open-gray" viewBox="0 0 12 12" refX="11" refY="6" markerWidth="12" markerHeight="12" orient="auto-start-reverse" markerUnits="userSpaceOnUse">
    <path d="M1,1 L11,6 L1,11" fill="none" stroke="#a9a89f" stroke-width="1.8"/>
  </marker>
  <marker id="filled" viewBox="0 0 14 12" refX="13" refY="6" markerWidth="14" markerHeight="12" orient="auto-start-reverse" markerUnits="userSpaceOnUse">
    <path d="M1,1 L13,6 L1,11 Z" fill="{INK}"/>
  </marker>
  <marker id="hollow" viewBox="0 0 20 20" refX="19" refY="10" markerWidth="22" markerHeight="22" orient="auto-start-reverse" markerUnits="userSpaceOnUse">
    <path d="M1,1 L19,10 L1,19 Z" fill="#fff" stroke="{INK}" stroke-width="1.6"/>
  </marker>
</defs>
"""


class Svg:
    def __init__(self, width: int, height: int, title: str | None = None) -> None:
        self.width, self.height = width, height
        self.parts: list[str] = [f'<rect x="0" y="0" width="{width}" height="{height}" fill="#ffffff"/>']
        if title:
            self.text(42, 47, title, size=26, weight=700)

    # ---- hình cơ bản
    def rect(self, x, y, w, h, rx=0, fill="#ffffff", stroke=INK, sw=2.0, dash=None, opacity=None) -> None:
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        if opacity is not None:
            extra += f' fill-opacity="{opacity}"'
        self.parts.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}"'
            f' stroke-width="{sw}"{extra}/>'
        )

    def ellipse(self, cx, cy, rx, ry, fill="#ffffff", stroke=LINE_GRAY, sw=2.0) -> None:
        self.parts.append(
            f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
        )

    def circle(self, cx, cy, r, fill="#ffffff", stroke=INK, sw=2.0) -> None:
        self.parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')

    def line(self, x1, y1, x2, y2, stroke=INK, sw=2.0, dash=None, end=None, start=None) -> None:
        self.poly([(x1, y1), (x2, y2)], stroke=stroke, sw=sw, dash=dash, end=end, start=start)

    def poly(self, pts, stroke=INK, sw=2.0, dash=None, end=None, start=None) -> None:
        d = " ".join(f"{'M' if i == 0 else 'L'}{x},{y}" for i, (x, y) in enumerate(pts))
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        if end:
            extra += f' marker-end="url(#{end})"'
        if start:
            extra += f' marker-start="url(#{start})"'
        self.parts.append(f'<path d="{d}" fill="none" stroke="{stroke}" stroke-width="{sw}"{extra}/>')

    def polygon(self, pts, fill="#ffffff", stroke=INK, sw=2.0) -> None:
        p = " ".join(f"{x},{y}" for x, y in pts)
        self.parts.append(f'<polygon points="{p}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')

    def text(self, x, y, s, size=18, weight=400, anchor="start", fill=INK, italic=False) -> None:
        style = ' font-style="italic"' if italic else ""
        self.parts.append(
            f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" font-weight="{weight}"'
            f' text-anchor="{anchor}" fill="{fill}"{style}>{escape(s)}</text>'
        )

    def lines(self, x, y, rows, size=18, weight=400, anchor="middle", fill=INK, gap=None) -> None:
        """Nhiều dòng chữ, y là đường cơ sở dòng đầu."""
        gap = gap or round(size * 1.4)
        for i, row in enumerate(rows):
            if isinstance(row, tuple):
                s, w, f, sz = (list(row) + [None, None, None])[:4]
                self.text(x, y + i * gap, s, size=sz or size, weight=w or weight, anchor=anchor, fill=f or fill)
            else:
                self.text(x, y + i * gap, row, size=size, weight=weight, anchor=anchor, fill=fill)

    # ---- khối ghép
    def box(self, x, y, w, h, rows, rx=16, size=19, weight=400, fill="#ffffff", stroke=INK, sw=2.0) -> None:
        """Hộp bo góc với các dòng chữ căn giữa theo chiều dọc."""
        self.rect(x, y, w, h, rx=rx, fill=fill, stroke=stroke, sw=sw)
        gap = round(size * 1.4)
        top = y + h / 2 - (len(rows) - 1) * gap / 2 + size * 0.35
        self.lines(x + w / 2, top, rows, size=size, weight=weight, anchor="middle", gap=gap)

    def actor(self, cx, top, label, sub=None) -> None:
        self.circle(cx, top + 17, 16)
        self.line(cx, top + 33, cx, top + 70)
        self.line(cx - 26, top + 47, cx + 26, top + 47)
        self.line(cx, top + 70, cx - 20, top + 98)
        self.line(cx, top + 70, cx + 20, top + 98)
        self.text(cx, top + 128, label, size=19, weight=700, anchor="middle")
        if sub:
            self.text(cx, top + 155, sub, size=17, anchor="middle", fill=GRAY)

    def dot(self, cx, cy, r=12) -> None:
        self.circle(cx, cy, r, fill=INK, stroke=INK)

    def end_dot(self, cx, cy) -> None:
        self.circle(cx, cy, 15, fill="#ffffff", stroke=INK, sw=2)
        self.circle(cx, cy, 9, fill=INK, stroke=INK)

    def diamond(self, cx, cy, r=34) -> None:
        self.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)])

    def note(self, x, y, w, h, s, size=18) -> None:
        self.rect(x, y, w, h, rx=0, fill=NOTE_FILL, stroke=NOTE_STROKE, sw=1.5)
        self.text(x + w / 2, y + h / 2 + size * 0.35, s, size=size, anchor="middle")

    def chip(self, x, y, s, fill, ink, size=15) -> float:
        w = len(s) * size * 0.56 + 22
        self.rect(x, y, w, size + 14, rx=(size + 14) / 2, fill=fill, stroke=fill, sw=1)
        self.text(x + w / 2, y + size + 3, s, size=size, weight=600, anchor="middle", fill=ink)
        return w

    def render(self) -> str:
        body = "\n".join(self.parts)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.width}" height="{self.height}"'
            f' viewBox="0 0 {self.width} {self.height}">{DEFS}{body}</svg>'
        )
