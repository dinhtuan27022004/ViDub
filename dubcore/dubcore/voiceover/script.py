"""Đọc file kịch bản .docx thành các kịch bản (Script) gồm các dòng đọc (ScriptLine).

Chỉ dùng zipfile và ElementTree (không cần python-docx). Mỗi đoạn văn của Word là một dòng; chữ in đậm được
giữ lại thành các khoảng (start, end) trên lời của dòng để phần lập kế hoạch nhấn nhá.

Quy tắc nhận dạng (theo cách các kịch bản quảng cáo thường viết):
- Dòng đầu kịch bản: "KỊCH BẢN ..." hoặc "NỘI DUNG THU VOICE <số>". "NỘI DUNG THU VOICE" không số ngay sau
  một dòng đầu kịch bản chỉ là nhãn, bỏ qua.
- Tiêu đề: dòng in đậm toàn bộ ngay sau dòng đầu kịch bản (không đọc).
- Chỉ dẫn trong ngoặc vuông ("[Nhạc nền sôi động]") và nhãn phần ("KẾT THÚC", "PHẦN ĐẶC BIỆT ...") không đọc.
- Đề mục: dòng có biểu tượng cảm xúc ở đầu, hoặc dòng in đậm toàn bộ viết hoa có dấu gạch ngang ("ĐẶC QUYỀN
  THỨ NHẤT – ĐĂNG KÝ LÀ CÓ QUÀ!"): vẫn đọc, nhưng nghỉ dài trước và sau như sang phần mới.
- split_before: các tiền tố lời buộc tách sang kịch bản mới (kịch bản thiếu dòng đầu trong file).
"""

from __future__ import annotations

import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Literal, Sequence
from xml.etree import ElementTree as ET

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

LineKind = Literal["line", "heading"]

_HEADER = re.compile(r"^(KỊCH BẢN|NỘI DUNG THU VOICE)\b", re.IGNORECASE)
_VOICE_MARK = re.compile(r"^NỘI DUNG THU VOICE\s*$", re.IGNORECASE)
_DIRECTION = re.compile(r"^\[.*\]$")
_SECTION_LABEL = re.compile(r"^(KẾT THÚC|PHẦN ĐẶC BIỆT)\b", re.IGNORECASE)
_DASH = re.compile(r"\s[–—-]\s")


@dataclass(frozen=True)
class Run:
    text: str
    bold: bool


@dataclass(frozen=True)
class Paragraph:
    runs: tuple[Run, ...]

    @property
    def text(self) -> str:
        return "".join(r.text for r in self.runs)


@dataclass
class ScriptLine:
    """Một dòng đọc. bold: các khoảng (start, end) in đậm trên `text` (đã bỏ biểu tượng ở đầu)."""

    text: str
    kind: LineKind = "line"
    bold: list[tuple[int, int]] = field(default_factory=list)

    @property
    def all_bold(self) -> bool:
        letters = [i for i, c in enumerate(self.text) if c.isalnum()]
        return bool(letters) and all(any(a <= i < b for a, b in self.bold) for i in letters)


@dataclass
class Script:
    index: int                       # thứ tự trong file, từ 1
    label: str                       # dòng đầu kịch bản như trong file ("KỊCH BẢN VOICE 02")
    title: str = ""                  # tiêu đề (không đọc)
    lines: list[ScriptLine] = field(default_factory=list)

    @property
    def name(self) -> str:
        return f"{self.label} – {self.title}" if self.title else self.label


# ---- docx ----

def _is_bold(rpr: ET.Element | None) -> bool:
    if rpr is None:
        return False
    b = rpr.find(f"{W_NS}b")
    if b is None:
        return False
    val = b.get(f"{W_NS}val", "true").lower()
    return val not in ("0", "false", "off")


def read_paragraphs(path: Path) -> list[Paragraph]:
    """Các đoạn văn của word/document.xml theo thứ tự, mỗi run giữ cờ in đậm."""
    with zipfile.ZipFile(path) as zf:
        root = ET.fromstring(zf.read("word/document.xml"))
    out: list[Paragraph] = []
    for p in root.iter(f"{W_NS}p"):
        runs: list[Run] = []
        for r in p.iter(f"{W_NS}r"):
            bold = _is_bold(r.find(f"{W_NS}rPr"))
            parts: list[str] = []
            for node in r:
                if node.tag == f"{W_NS}t" and node.text:
                    parts.append(node.text)
                elif node.tag == f"{W_NS}tab":
                    parts.append(" ")
                elif node.tag in (f"{W_NS}br", f"{W_NS}cr"):
                    parts.append(" ")
            if parts:
                runs.append(Run("".join(parts), bold))
        if any(r.text.strip() for r in runs):
            out.append(Paragraph(tuple(runs)))
    return out


# ---- phân loại dòng ----

def _is_symbol(ch: str) -> bool:
    cat = unicodedata.category(ch)
    return cat in ("So", "Sk", "Mn", "Cf", "Zs") or ch in "️‍"


def strip_leading_symbols(text: str) -> tuple[str, bool]:
    """Bỏ biểu tượng cảm xúc và khoảng trắng ở đầu. Trả (lời còn lại, có biểu tượng hay không)."""
    i = 0
    had = False
    while i < len(text) and (_is_symbol(text[i]) or text[i].isspace()):
        had = had or not text[i].isspace()
        i += 1
    return text[i:], had


def _normalize_runs(p: Paragraph) -> tuple[str, list[tuple[int, int]], bool]:
    """Lời (NFC, gộp dấu cách, bỏ biểu tượng ở đầu) và các khoảng in đậm trên lời đó."""
    chars: list[tuple[str, bool]] = []
    for r in p.runs:
        for c in unicodedata.normalize("NFC", r.text):
            chars.append((" " if c.isspace() else c, r.bold))
    # biểu tượng ở đầu
    raw = "".join(c for c, _ in chars)
    rest, had_symbol = strip_leading_symbols(raw)
    chars = chars[len(raw) - len(rest):]
    # gộp dấu cách thừa và bỏ khoảng trắng hai đầu
    merged: list[tuple[str, bool]] = []
    for c, b in chars:
        if c == " " and (not merged or merged[-1][0] == " "):
            continue
        merged.append((c, b))
    while merged and merged[-1][0] == " ":
        merged.pop()
    text = "".join(c for c, _ in merged)
    spans: list[tuple[int, int]] = []
    start: int | None = None
    for i, (_, b) in enumerate(merged):
        if b and start is None:
            start = i
        elif not b and start is not None:
            spans.append((start, i))
            start = None
    if start is not None:
        spans.append((start, len(merged)))
    # khoảng chỉ gồm dấu cách/dấu câu thì bỏ
    spans = [(a, e) for a, e in spans if any(ch.isalnum() for ch in text[a:e])]
    return text, spans, had_symbol


def _is_upper(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c.isupper() for c in letters) >= 0.8 * len(letters)


def _matches_prefix(text: str, prefixes: Iterable[str]) -> bool:
    low = text.casefold()
    return any(low.startswith(p.casefold()) for p in prefixes if p)


def parse_paragraphs(paragraphs: Sequence[Paragraph], *, split_before: Sequence[str] = ()) -> list[Script]:
    scripts: list[Script] = []
    current: Script | None = None
    since_header = 99                # số dòng kể từ dòng đầu kịch bản gần nhất

    def start(label: str) -> Script:
        nonlocal current, since_header
        current = Script(index=len(scripts) + 1, label=label)
        scripts.append(current)
        since_header = 0
        return current

    for p in paragraphs:
        text, spans, had_symbol = _normalize_runs(p)
        if not text:
            continue
        since_header += 1
        line = ScriptLine(text=text, bold=spans)
        if _HEADER.match(text):
            if _VOICE_MARK.match(text) and current is not None and since_header <= 3:
                continue             # "🎙️ NỘI DUNG THU VOICE" ngay sau dòng đầu: chỉ là nhãn
            start(text.rstrip(":").strip())
            continue
        if current is None or _matches_prefix(text, split_before):
            start(f"KỊCH BẢN {len(scripts) + 1:02d}")
        assert current is not None
        first = since_header == 1 and not current.title and not current.lines
        if first and line.all_bold and _is_upper(text):
            current.title = text
            continue
        if _DIRECTION.match(text) or _SECTION_LABEL.match(text):
            continue
        if had_symbol and not text.rstrip().endswith(("!", "?", "…", ".")):
            line.kind = "heading"
        elif had_symbol and line.all_bold:
            line.kind = "heading"
        elif line.all_bold and _is_upper(text) and _DASH.search(text):
            line.kind = "heading"
        current.lines.append(line)
    return [s for s in scripts if s.lines]


def parse_docx(path: Path, *, split_before: Sequence[str] = ()) -> list[Script]:
    """Các kịch bản trong file .docx (bỏ kịch bản không có dòng đọc nào)."""
    return parse_paragraphs(read_paragraphs(Path(path)), split_before=split_before)


__all__ = ["Paragraph", "Run", "Script", "ScriptLine", "parse_docx", "parse_paragraphs", "read_paragraphs",
           "strip_leading_symbols"]
