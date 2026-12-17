"""Đọc kịch bản quảng cáo bằng giọng mẫu (voice-over): đọc file kịch bản .docx, chia câu và cụm, đánh dấu
chỗ nhấn nhá (chữ in đậm, giá, khuyến mại), đặt khoảng nghỉ, rồi sinh giọng bằng adapter TTS và ghép thành một
file.

    from dubcore.voiceover import parse_docx, plan_script
    scripts = parse_docx(Path("kich_ban.docx"))
    plan = plan_script(scripts[0])          # danh sách Chunk: lời đọc, nhấn hay không, nghỉ sau bao lâu

Phần sinh giọng (dubcore.voiceover.render) chạy trong venv của adapter TTS.
"""

from __future__ import annotations

from dubcore.voiceover.plan import Chunk, PausePolicy, plan_script, spoken_text
from dubcore.voiceover.script import Script, ScriptLine, parse_docx, parse_paragraphs

__all__ = ["Chunk", "PausePolicy", "Script", "ScriptLine", "parse_docx", "parse_paragraphs", "plan_script",
           "spoken_text"]
