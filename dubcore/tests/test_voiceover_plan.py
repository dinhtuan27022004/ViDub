"""Đọc kịch bản .docx và lập kế hoạch đọc (dubcore.voiceover)."""

from __future__ import annotations

import zipfile
from pathlib import Path

from dubcore.voiceover import parse_docx, plan_script, spoken_text
from dubcore.voiceover.plan import PausePolicy, count_syllables, is_promo, plan_line
from dubcore.voiceover.script import ScriptLine

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def _para(*runs: tuple[str, bool]) -> str:
    out = []
    for text, bold in runs:
        rpr = "<w:rPr><w:b/></w:rPr>" if bold else ""
        out.append(f'<w:r>{rpr}<w:t xml:space="preserve">{text}</w:t></w:r>')
    return "<w:p>" + "".join(out) + "</w:p>"


def _docx(tmp_path: Path, paragraphs: list[str]) -> Path:
    body = "".join(paragraphs)
    xml = f'<?xml version="1.0" encoding="UTF-8"?><w:document {W}><w:body>{body}</w:body></w:document>'
    path = tmp_path / "kb.docx"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", xml)
    return path


def test_parse_scripts_titles_headings_and_bold(tmp_path: Path) -> None:
    path = _docx(tmp_path, [
        _para(("🎙️ ", False), ("NỘI DUNG THU VOICE", True), (" 1", True)),
        _para(("A lô, a lô! Ghé ngay Hola’s Taco thôi nào!", False)),
        _para(("🔥 ", False), ("Đầu tiên, siêu phẩm Combo Hủy Diệt!", True)),
        _para(("Ba miếng gà giòn, chỉ với… ", False), ("99 nghìn đồng!", True)),
        _para(("KỊCH BẢN VOICE 02", True)),
        _para(("HOLA’S TACO – CUỘC HẸN NGON HẾT NẤC!", True)),
        _para(("🎙️ ", False), ("NỘI DUNG THU VOICE", True)),
        _para(("[Nhạc nền sôi động]", False)),
        _para(("Chào mừng bạn đến với Hola’s Taco!", False)),
        _para(("🎙️ KẾT THÚC", True)),
        _para(("Tacos thơm ngon!", False)),
        _para(("Ăn ngon mỗi ngày, tiết kiệm mỗi bữa!", False)),
        _para(("Mì Ý size M, chỉ ", False), ("39 nghìn đồng!", True)),
    ])
    scripts = parse_docx(path, split_before=["Ăn ngon mỗi ngày, tiết kiệm"])
    assert [s.label for s in scripts] == ["NỘI DUNG THU VOICE 1", "KỊCH BẢN VOICE 02", "KỊCH BẢN 03"]
    s1, s2, s3 = scripts
    assert [line.kind for line in s1.lines] == ["line", "heading", "line"]
    assert s1.lines[1].text == "Đầu tiên, siêu phẩm Combo Hủy Diệt!"   # biểu tượng ở đầu đã bỏ
    price = s1.lines[2]
    assert [price.text[a:b] for a, b in price.bold] == ["99 nghìn đồng!"]
    assert s2.title == "HOLA’S TACO – CUỘC HẸN NGON HẾT NẤC!"
    assert [line.text for line in s2.lines] == ["Chào mừng bạn đến với Hola’s Taco!", "Tacos thơm ngon!"]
    assert s3.lines[0].text.startswith("Ăn ngon mỗi ngày")


def test_spoken_text_lexicon_and_k() -> None:
    assert spoken_text("Ghé Hola’s Taco gọi COMBO 139K!") == "Ghé Hô la Ta cốt gọi com bô 139 nghìn!"
    assert spoken_text("Tacos gà BBQ size M, kèm Pepsi") == "Ta cốt gà bi bi kiu sai em, kèm Pép si"
    assert spoken_text("“Thứ Tư này ăn gì?”") == "Thứ Tư này ăn gì?"
    assert spoken_text("Hola Membership – tích điểm") == "Hô la mem bơ síp, tích điểm"


def test_promo_detection() -> None:
    assert is_promo("chỉ 35 nghìn đồng!")
    assert is_promo("Chụp Photobooth hoàn toàn miễn phí!")
    assert is_promo("mua một, tặng một")
    assert not is_promo("Ăn ngon rồi thì phải có ảnh xinh mang về chứ!")
    assert not is_promo("Ưu đãi áp dụng từ 8 giờ sáng")


def test_plan_keeps_sentence_whole_and_emphasizes_it() -> None:
    line = ScriptLine("Tacos trứng xúc xích truyền thống, chỉ 35 nghìn đồng!", bold=[(39, 53)])
    pol = PausePolicy()
    chunks = plan_line(line, 0, pol)
    assert [(c.style, c.text) for c in chunks] == [
        ("promo", "Tacos trứng xúc xích truyền thống, chỉ 35 nghìn đồng!")]
    assert chunks[0].pause_after_ms == pol.line


def test_plan_merges_sentences_of_a_line() -> None:
    chunks = plan_line(ScriptLine("Chưa hết đâu nha! Mua một, tặng một!"), 0)
    assert [c.text for c in chunks] == ["Chưa hết đâu nha! Mua một, tặng một!"]
    countdown = plan_line(ScriptLine("Ba… Hai… Một… Cười lên nào!"), 0)
    assert [c.text for c in countdown] == ["Ba… Hai… Một… Cười lên nào!"]


def test_plan_ellipsis_suspense_before_price() -> None:
    text = "Ba miếng gà giòn Hola vàng ruộm, thơm lừng, chỉ với… 99 nghìn đồng!"
    line = ScriptLine(text, bold=[(text.index("99"), len(text))])
    pol = PausePolicy()
    chunks = plan_line(line, 0, pol)
    assert chunks[0].text.endswith("chỉ với…") and chunks[0].pause_after_ms == pol.ellipsis
    assert chunks[1].style == "promo" and chunks[1].tts_text == "99 nghìn đồng!"


def test_plan_merges_short_pieces_and_heading_pauses() -> None:
    from dubcore.voiceover.script import Script

    s = Script(1, "KỊCH BẢN 01", lines=[
        ScriptLine("Một mình thì có ngay combo Tacos cùng Pepsi mát lạnh chỉ từ 49 nghìn!"),
        ScriptLine("COMBO 139K", kind="heading"),
        ScriptLine("Một Tacos gà giòn!"),
        ScriptLine("Hai ly Pepsi!"),
    ])
    pol = PausePolicy(jitter=0)
    chunks = plan_script(s, pol)
    h = next(i for i, c in enumerate(chunks) if c.style == "heading")
    assert chunks[h - 1].pause_after_ms == pol.heading_before
    assert chunks[h].pause_after_ms == pol.heading_after
    assert chunks[-1].pause_after_ms == pol.end
    assert count_syllables("Một Tacos gà giòn!") == 5


def test_split_long_list_at_commas() -> None:
    from dubcore.voiceover.plan import split_long

    text = ("Tacos gà giòn xốt phô mai béo ngậy, Tacos bò bằm đậm vị xốt, "
            "Tacos gà BBQ bơ phô mai thơm nức mũi, hay mì Ý nóng hổi,")
    parts = split_long(text, 22)
    assert len(parts) == 2 and " ".join(parts) == text
    assert all(count_syllables(p) <= 22 for p in parts)
    assert split_long("Ngắn thôi, nhé!", 22) == ["Ngắn thôi, nhé!"]


def test_pause_jitter_is_bounded_and_deterministic() -> None:
    from dubcore.voiceover.script import Script

    s = Script(1, "KB", lines=[ScriptLine(f"Câu số {i} đọc thử cho vui nhé.") for i in range(12)])
    pol = PausePolicy(jitter=40)
    a = [c.pause_after_ms for c in plan_script(s, pol)]
    assert a == [c.pause_after_ms for c in plan_script(s, pol)]
    assert all(pol.line - 40 <= p <= pol.line + 40 for p in a[:-1]) and len(set(a[:-1])) > 3


def test_pace_rules() -> None:
    from dubcore.voiceover.plan import DEFAULT_PACE as P
    from dubcore.voiceover.plan import pace_for

    assert pace_for("Ăn là no, không lo về giá!", "normal", after_ellipsis=False) == (P.narration, "kể")
    assert pace_for("Mua một tặng một!", "promo", after_ellipsis=False)[0] == P.punch
    promo = "chỉ 35 nghìn đồng cho một chiếc Tacos thật to!"
    assert pace_for(promo, "promo", after_ellipsis=False)[0] == P.promo
    listing = "có đủ Tacos, hai miếng gà giòn, mì Ý, khoai tây chiên lắc phô mai và hai ly Pepsi."
    assert pace_for(listing, "normal", after_ellipsis=False)[0] == P.listing
    text = "Ba miếng gà giòn Hola vàng ruộm, thơm lừng, chỉ với… 99 nghìn đồng!"
    chunks = plan_line(ScriptLine(text, bold=[(text.index("99"), len(text))]), 0)
    assert chunks[1].pace == P.reveal and chunks[1].pace_reason == "chốt sau dấu ba chấm"


def test_plan_short_tail_after_ellipsis_stays_with_sentence() -> None:
    text = ("Tacos đầy ắp nhân, quyện cùng lớp xốt béo ngậy, ăn kèm lạp xưởng nướng thơm phức, cay cay, "
            "ngọt ngọt, cứ phải gọi là… ngon quên lối về!")
    chunks = plan_line(ScriptLine(text), 0)
    assert [c.text for c in chunks] == [text]
    assert all(c.pace_reason != "chốt sau dấu ba chấm" for c in chunks)
    # phần sau "…" đủ dài thì vẫn tách để ngừng lấy đà
    long_tail = "Và điều mà ai cũng mong chờ nhất… chính là góc chụp ảnh xinh xắn ngay giữa cửa hàng!"
    assert len(plan_line(ScriptLine(long_tail), 0)) == 2


def test_render_caps_speed_of_short_chunks_and_keeps_other_keys() -> None:
    from dubcore.voiceover.plan import Chunk
    from dubcore.voiceover.render import RenderConfig, Renderer, StyleSpec, chunk_key

    r = Renderer.__new__(Renderer)
    r.cfg = RenderConfig(ref_wav=Path("ref.wav"))
    short = Chunk(text="Còn chần chờ gì nữa?", tts_text="Còn chần chờ gì nữa?", style="normal",
                  pause_after_ms=300, line_index=0)
    long = Chunk(text="Ưu đãi áp dụng từ 8 giờ sáng đến 5 giờ chiều, thứ Hai đến thứ Sáu hằng tuần!",
                 tts_text="Ưu đãi áp dụng từ 8 giờ sáng đến 5 giờ chiều, thứ Hai đến thứ Sáu hằng tuần!",
                 style="normal", pause_after_ms=300, line_index=0)
    assert r._max_speed(short) == r.cfg.short_max_speed and r._clamp(1.99, r._max_speed(short)) == 1.35
    assert r._max_speed(long) is None and r._clamp(1.99, None) == 1.99
    spec = StyleSpec()
    assert chunk_key(long, spec, "a", "r", "p", 1, 4.6, None) == chunk_key(long, spec, "a", "r", "p", 1, 4.6)
    capped = chunk_key(short, spec, "a", "r", "p", 1, 4.6, 1.35)
    assert capped != chunk_key(short, spec, "a", "r", "p", 1, 4.6)


def test_merge_short_narration_with_next_line() -> None:
    from dubcore.voiceover.script import Script

    s = Script(1, "KB", lines=[
        ScriptLine("Rủ ngay hội cạ cứng, kéo theo người thương, tha hồ tạo dáng, lưu giữ những khoảnh "
                   "khắc cực vui, cực chất tại nhà Hola!"),
        ScriptLine("Còn chần chờ gì nữa?"),
        ScriptLine("Gà giòn đang nóng, Tacos đang thơm, ưu đãi đang chờ!"),
        ScriptLine("Combo Tacos kèm Pepsi mát lạnh chỉ từ 49 nghìn!"),
        ScriptLine("Đi cùng hội bạn thân?"),
        ScriptLine("Gọi ngay combo 199 nghìn, có đủ Tacos, hai miếng gà giòn và hai ly Pepsi."),
    ])
    chunks = plan_script(s, PausePolicy(jitter=0))
    texts = [c.text for c in chunks]
    assert "Còn chần chờ gì nữa? Gà giòn đang nóng, Tacos đang thơm, ưu đãi đang chờ!" in texts
    alone = next(c for c in chunks if c.text.startswith("Đi cùng"))
    assert alone.text == "Đi cùng hội bạn thân?"     # hai bên là khuyến mại: không gộp


def test_pause_map_flags_pause_inside_phrase(tmp_path: Path) -> None:
    import numpy as np

    from dubcore.core.audio_utils import write_wav
    from dubcore.voiceover.render import pause_map

    sr = 22050

    def syl() -> np.ndarray:
        t = np.arange(int(sr * 0.16)) / sr
        return (0.5 * np.sin(2 * np.pi * 200 * t) * np.hanning(t.size)).astype(np.float32)

    def gap(s: float) -> np.ndarray:
        return np.zeros(int(sr * s), dtype=np.float32)

    wav = np.concatenate([gap(0.1), syl(), gap(0.03), syl(), gap(0.03), syl(), gap(0.3), syl(), gap(0.03),
                          syl(), gap(0.1)])
    path = tmp_path / "x.wav"
    write_wav(path, wav, sr)
    bad = pause_map(path, "còn chần chờ gì nữa")
    assert len(bad) == 1 and not bad[0]["punct"] and 0.25 <= bad[0]["len"] <= 0.35
    ok = pause_map(path, "còn chần chờ, gì nữa")
    assert len(ok) == 1 and ok[0]["punct"]


def test_loanwords_read_fluently_are_not_errors_but_tones_are() -> None:
    from dubcore.voiceover.takes import syllable_errors

    assert syllable_errors("siêu phẩm com bô Hủy Diệt!", "siêu phẩm combo huỷ diệt.") == 0
    assert syllable_errors("Ghé Hô la Ta cốt, gọi Pép si!", "ghé hô latakos gọi pepsi.") <= 1
    assert syllable_errors("lớp xốt, có ảnh xinh", "lớp sốt có ảnh sinh.") == 0
    assert syllable_errors("Chưa hết đâu nha!", "chưa hết đâu nhà.") == 1


def test_score_take_averages_judges(tmp_path):
    """Một máy chép nghe đúng không đủ: số lỗi là trung bình các máy."""
    import numpy as np

    from dubcore.core.audio_utils import write_wav
    from dubcore.voiceover.takes import TakesConfig, score_take

    sr = 16000
    wav = tmp_path / "a.wav"
    write_wav(wav, (0.3 * np.sin(np.arange(sr) * 0.05)).astype(np.float32), sr)
    cfg = TakesConfig(ref_wav=wav, flow_wav=wav)
    one = score_take(wav, "chưa hết đâu nha", ["chưa hết đâu nha"], 4.4, cfg)
    two = score_take(wav, "chưa hết đâu nha", ["chưa hết đâu nha", "chưa hết đâu nhà"], 4.4, cfg)
    assert one["errors"] == 0 and two["errors"] == 0.5 and two["errors_by_judge"] == [0, 1]
    assert two["score"] > one["score"]
