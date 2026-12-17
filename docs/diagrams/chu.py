"""Đo bề rộng chữ Roboto và tự xuống dòng, dùng chung cho các hình vẽ để in (chữ to, nhãn dài phải ngắt dòng)."""
from __future__ import annotations

import io
from functools import lru_cache
from pathlib import Path

from fontTools.ttLib import TTFont

_DIR = Path(__file__).resolve().parent / "fonts" / "roboto"
_PARTS = ["latin", "vietnamese", "latin-ext", "math", "symbols"]


@lru_cache(None)
def _fonts(weight: int):
    out = []
    for p in _PARTS:
        f = TTFont(io.BytesIO((_DIR / f"roboto-{p}-{weight}-normal.woff2").read_bytes()))
        out.append((f.getBestCmap(), f["hmtx"].metrics, f["head"].unitsPerEm))
    return out


@lru_cache(None)
def _adv(ch: str, weight: int) -> float:
    for cmap, hmtx, upm in _fonts(weight):
        if ord(ch) in cmap:
            return hmtx[cmap[ord(ch)]][0] / upm
    return 0.6


def rong(s: str, size: float, bold: bool = False) -> float:
    return sum(_adv(c, 700 if bold else 400) for c in s) * size


def _tham(words: list[str], size: float, room: float, bold: bool) -> list[str]:
    rows, cur = [], ""
    for w in words:
        t = f"{cur} {w}".strip()
        if cur and rong(t, size, bold) > room:
            rows.append(cur)
            cur = w
        else:
            cur = t
    return rows + [cur]


def ngat(s: str, size: float, room: float, bold: bool = False) -> list[str]:
    """Ngắt dòng theo từ: ít dòng nhất, rồi thu hẹp bề rộng để các dòng đều nhau (không để chữ lẻ ở dòng cuối).

    '\\n' trong chuỗi gốc chỉ coi như dấu cách; '~' là dấu cách không được ngắt.
    """
    words = s.replace("\n", " ").split(" ")
    best = _tham(words, size, room, bold)
    r = room
    while len(best) > 1 and r > 20:
        r -= 4
        t = _tham(words, size, r, bold)
        if len(t) > len(best) or max(rong(x, size, bold) for x in t) > room:
            break
        if max(rong(x, size, bold) for x in t) < max(rong(x, size, bold) for x in best):
            best = t
    return [x.replace("~", " ") for x in best]
