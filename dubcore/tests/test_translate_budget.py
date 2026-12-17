"""Ngân sách âm tiết (dubcore.translate.budget, docs/adr/0993): đếm âm tiết sau normalize_vi,
vi_max_syllables, vi_min_syllables, cờ độ dài, sec_per_syllable theo khối tts đã gộp profile/preset; fixture
dùng chung với web."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from dubcore.core.interfaces import TranslateItem
from dubcore.translate import prompts as P
from dubcore.translate.budget import (
    DEFAULT_SEC_PER_SYLLABLE,
    compute_syllable_budget,
    compute_syllable_plan,
    count_syllables,
    is_vietnamese_syllable,
    length_flags,
    min_fill_of,
    pace_gain,
    resolve_sec_per_syllable,
    sec_per_syllable_of,
    segment_syllable_budget,
    speech_seconds,
    syllable_budget,
    syllable_target,
    vi_max_syllables,
    vi_min_syllables,
    word_syllables,
)
from dubcore.tts.vi_normalize import normalize_vi

FIXTURE = Path(__file__).resolve().parents[2] / "schemas" / "fixtures" / "text" / "vi_syllables.json"


@pytest.mark.parametrize(
    ("text", "n"),
    [
        ("", 0),
        ("...", 0),
        ("Sao giờ anh mới tới?", 5),
        ("Có 19 người ở đó.", 6),  # "19" đọc "mười chín": 2 âm tiết
        ("19", 2),
        ("2024", 7),  # hai nghìn không trăm hai mươi tư
        ("2500000000", 5),  # hai tỷ năm trăm triệu
        ("50.000đ", 4),  # năm mươi nghìn đồng
        ("15%", 4),  # mười lăm phần trăm
        ("TP.HCM", 5),  # thành phố Hồ Chí Minh
        ("Ko sao đâu, OK?", 5),  # Không sao đâu, ô kê?
        ("Người ta bảo: “Khuya rồi, về thôi!”", 7),  # dấu câu không tính
        ("ANH ƠI!", 2),
        ("Steve", 1),
        ("VisionQuest", 3),
        ("Apple", 2),
        ("James", 1),
        ("Xiaoming", 2),
        ("FBI", 3),
        ("TV", 2),
        ("NASA", 2),
        ("don't", 1),
        ("Hmm", 1),
        ("你好", 2),
    ],
)
def test_count_syllables(text: str, n: int) -> None:
    assert count_syllables(text) == n


def test_vietnamese_words_are_one_syllable_each() -> None:
    words = "người khuya quốc giường khuỷu nghiêng gì quá ừ ạ chuyện huyền thoại xoong ngoằn ngoèo".split()
    assert all(word_syllables(w) == 1 for w in words)
    assert all(is_vietnamese_syllable(w) for w in words)
    assert not is_vietnamese_syllable("FBI") and not is_vietnamese_syllable("Steve")


def test_count_ignores_none_and_nfd() -> None:
    import unicodedata

    assert count_syllables(None) == 0
    assert count_syllables(unicodedata.normalize("NFD", "Sao giờ anh mới tới?")) == 5


def test_shared_fixture_matches_python_counter() -> None:
    """schemas/fixtures/text/vi_syllables.json (sinh bằng scripts/gen_vi_syllables.py) khớp bộ đếm hiện
    tại; web kiểm bản TypeScript với cùng file."""
    cases: list[dict[str, Any]] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert len(cases) >= 100
    bad = [
        (c["text"], c["syllables"], count_syllables(c["text"]))
        for c in cases
        if count_syllables(c["text"]) != c["syllables"] or normalize_vi(c["text"]) != c["normalized"]
    ]
    assert bad == [], "chạy lại scripts/gen_vi_syllables.py"


@pytest.mark.parametrize(
    ("start", "end", "sps", "expected"),
    [
        (83.42, 86.10, 0.24, 11),  # 2,68 / 0,24 = 11,17
        (86.40, 88.95, 0.24, 10),  # 2,55 / 0,24 = 10,6
        (0.0, 2.4, 0.24, 10),  # 9,9999… vẫn là 10
        (0.0, 2.68, 0.27, 9),  # indextts2_vi
        (0.0, 2.68, 0.22, 12),  # f5tts_vi, mms
        (0.0, 0.1, 0.24, 1),  # không nhỏ hơn 1
        (0.0, 1.0, 0, 4),  # sec_per_syllable sai: 0,24
    ],
)
def test_vi_max_syllables(start: float, end: float, sps: float, expected: int) -> None:
    assert vi_max_syllables(start, end, sps) == expected


@pytest.mark.parametrize(
    ("top", "fill", "expected"),
    [(11, 0.7, 8), (10, 0.7, 7), (1, 0.7, 1), (4, 0.7, 3), (10, 0.5, 5), (3, 1.0, 3)],
)
def test_vi_min_syllables(top: int, fill: float, expected: int) -> None:
    assert vi_min_syllables(top, fill) == expected


def test_budget_helpers() -> None:
    assert syllable_budget(83.42, 86.10) == (10, 11)          # min_fill mặc định 0,85 (docs/adr/1008)
    assert syllable_budget(83.42, 86.10, min_fill=0.7) == (8, 11)
    assert segment_syllable_budget({"start": 0.0, "end": 2.68, "vi_max_syllables": 6}) == (6, 6)
    stored = {"start": 0.0, "end": 2.68, "vi_max_syllables": 6, "vi_min_syllables": 2}
    assert segment_syllable_budget(stored) == (2, 6)
    assert segment_syllable_budget({"start": 0.0, "end": 2.68, "vi_max_syllables": None}, 0.27) == (8, 9)
    assert length_flags("Sao giờ anh mới tới?", 8, 11) == (False, True)
    assert length_flags("Sao giờ này anh mới chịu tới vậy hả?", 8, 11) == (False, False)
    assert length_flags("Có 2024 người đang chờ anh ở ngoài kia đấy", 8, 11) == (True, False)
    assert length_flags(None, 8, 11) == (False, False) and length_flags("  ", 8, 11) == (False, False)
    assert min_fill_of({"translation": {"min_fill": 0.5}}) == 0.5
    assert min_fill_of({"translation": {"min_fill": 0}}) == 0.85 and min_fill_of(None) == 0.85   # ADR 1008
    assert sec_per_syllable_of({"duration": {"sec_per_syllable": 0.27}}) == 0.27
    assert sec_per_syllable_of({}) == DEFAULT_SEC_PER_SYLLABLE


def test_speech_seconds_from_word_timings() -> None:
    """Thời gian nói thật: các từ cách nhau dưới 1 giây gộp một đoạn, khoảng lặng dài (nhạc, câu khác) bỏ ra;
    không có mốc từ thì là cả khe."""
    words = [
        {"w": "family", "start": 133.63, "end": 134.01},
        {"w": "forever", "start": 134.31, "end": 134.87},
        {"w": "Kill", "start": 147.36, "end": 147.6},
        {"w": "all", "start": 147.9, "end": 148.06},
    ]
    seg = {"start": 133.42, "end": 151.15, "words": words}
    assert speech_seconds(seg) == pytest.approx(1.24 + 0.7, abs=0.01)
    assert speech_seconds({"start": 0.0, "end": 2.68, "words": []}) == 2.68
    assert speech_seconds({"start": 0.0, "end": 2.0, "words": [{"w": "x", "start": -1, "end": 5}]}) == 2.0
    assert speech_seconds({"start": 0.0, "end": 2.0, "words": [{"w": "x"}, "y"]}) == 2.0


def test_min_follows_real_speech_and_source_length() -> None:
    """Khe 15 giây mà câu gốc "Have these memories" nói trong 4,6 giây: cả tối đa lẫn tối thiểu theo thời gian
    nói, tối thiểu không quá 1,5 lần số âm tiết câu gốc (5), để bản dịch không phải thêm ý cho đủ dài."""
    words = [{"w": "Have", "start": 86.93, "end": 87.19}, {"w": "these", "start": 87.21, "end": 90.17},
             {"w": "memories", "start": 90.25, "end": 91.53}]
    seg = {"start": 76.54, "end": 91.53, "text": "Have these memories", "words": words}
    assert compute_syllable_budget(seg, 0.24, 0.7) == (8, 19)
    # không có mốc từ, câu gốc đủ dài: đúng công thức ceil(0,7 × tối đa)
    plain = {"start": 0.0, "end": 2.68, "text": "Where have you been all night long, my friend?", "words": []}
    assert compute_syllable_budget(plain, 0.24, 0.7) == (8, 11)
    assert syllable_budget(0.0, 2.68, 0.24, 0.7, speech=1.2) == (4, 5)
    assert syllable_budget(0.0, 2.68, 0.24, 0.7, source_syllables=2) == (3, 11)


def test_max_follows_speech_rate_of_both_languages() -> None:
    """Tối đa là số âm tiết giọng Việt đọc hết trong thời gian câu gốc nói (ADR 0998), không phải cả khe."""
    # Trailer: "Something we fought this day is done." 9 âm tiết nói 2,18 giây (4,1 âm tiết/giây, chậm hơn
    # giọng 0,24 s/âm tiết = 4,2) rồi lặng 3,8 giây; khe 6,24 giây. Trước đây tối đa 26 nên bản 13 âm tiết
    # (giọng đọc 3,01 giây) vẫn "Vừa khít".
    spans = [(12.78, 13.16), (13.2, 13.32), (13.36, 13.68), (13.7, 13.92), (13.94, 14.12), (14.22, 14.32),
             (14.4, 14.96)]
    seg = {"start": 12.5, "end": 18.74, "text": "Something we fought this day is done.",
           "words": [{"w": "x", "start": a, "end": b} for a, b in spans]}
    assert compute_syllable_budget(seg, 0.24, 0.7) == (7, 9)
    assert length_flags("Những gì chúng ta chiến đấu ngày hôm nay đã kết thúc rồi.", 7, 9) == (True, False)
    # diễn viên nói nhanh hơn giọng: tối đa theo nhịp câu gốc (12 âm tiết / 2,4 giây = 5/giây, 1,2 lần)
    assert syllable_budget(0.0, 3.0, 0.24, 0.7, speech=2.4, source_syllables=12) == (7, 12)
    # rất nhanh (15 âm tiết / 1,91 giây = 7,9/giây): giọng Việt tăng tốc không quá MAX_RATE_GAIN (1,3) lần
    assert syllable_budget(0.0, 3.0, 0.24, 0.7, speech=1.91, source_syllables=15) == (7, 10)
    # nói kín khe vẫn được theo nhịp diễn viên (ADR 1038): 6,25/giây trong 2,4 giây, trước đây kẹp ở 10
    assert syllable_budget(0.0, 2.4, 0.24, 0.7, speech=2.4, source_syllables=15) == (8, 13)


def test_budget_follows_fast_actor() -> None:
    """job_80kb0q0t câu 1: 26 âm tiết nói kín 3,82 giây (6,8/giây). Trước đây tối đa 15 nên bản dịch bỏ
    "didn't he" và giọng Việt (bám nhịp diễn viên) dứt sớm 1,2 giây (docs/adr/1038)."""
    seg = {"start": 0.0, "end": 3.82, "words": [],
           "text": "Lieutenant Kendrick ordered the Code Red, didn't he? Because that's what you told "
                   "Lieutenant Kendrick to do."}
    low, top, target = compute_syllable_plan(seg, 0.24, 0.85)
    assert top == 20 and 18 <= target <= 19 and low >= 16
    assert pace_gain(8, 2.0) == 1.0 and pace_gain(None, 2.0) == 1.0 and pace_gain(8, 0.0) == 1.0
    assert pace_gain(13, 2.0) == pytest.approx(1.2)
    assert pace_gain(40, 2.0) == 1.3


def test_resolve_sec_per_syllable_follows_profile_and_preset(pipeline_cfg: dict[str, Any]) -> None:
    """Khối tts gốc indextts25_vi 0,24; preset của job (options.tts.adapter) và profile ghim số của mình."""
    assert resolve_sec_per_syllable(pipeline_cfg, "gpu12") == 0.24
    assert resolve_sec_per_syllable(pipeline_cfg, "gpu12", {"tts": {"adapter": "indextts2_vi"}}) == 0.27
    assert resolve_sec_per_syllable(pipeline_cfg, "gpu12", {"tts": {"adapter": "f5tts_vi"}}) == 0.22
    assert resolve_sec_per_syllable(pipeline_cfg, "dev") == 0.22
    assert resolve_sec_per_syllable(pipeline_cfg, "không_có") == 0.24


# ---- prompt theo âm tiết ----


def syl_item(i: int, lo: int | None, hi: int | None) -> TranslateItem:
    return TranslateItem(id=i, text="Where have you been all night?", max_chars=46, speaker="SPK_0",
                         addressee="SPK_1", address_term="anh", self_term="em", max_syllables=hi,
                         min_syllables=lo)


def test_translate_prompt_uses_syllable_budget_and_meaning_rules() -> None:
    msgs = P.translate_messages([syl_item(12, 8, 11)], "en", [])
    system, user = msgs[0]["content"], msgs[1]["content"]
    head = "[12] Người nói: SPK_0 (tự xưng: em). Người nghe: SPK_1 (gọi là: anh)."
    assert f"{head} Khoảng 8–11 âm tiết (tối đa 11)." in user
    assert "ký tự" not in user
    assert "Ý NGHĨA" in system and "KHÔNG dịch từng chữ" in system
    assert "ÂM TIẾT" in system and "TUYỆT ĐỐI không vượt quá số âm tiết tối đa" in system
    assert "không thêm từ đệm vô nghĩa" in system
    assert "Khoảng 6–8 âm tiết (tối đa 8)" in system  # ví dụ trong prompt hệ thống cũng theo âm tiết


def test_prompt_example_answers_fit_their_budget() -> None:
    assert 6 <= count_syllables("Cả đêm qua anh đi đâu vậy?") <= 8
    assert 4 <= count_syllables("Anh đi làm mà.") <= 5


def test_budget_text_forms() -> None:
    assert P.budget_text(syl_item(1, 8, 11)) == "Khoảng 8–11 âm tiết (tối đa 11)."
    assert P.budget_text(syl_item(1, 1, 1)) == "Khoảng 1 âm tiết (tối đa 1)."
    assert P.budget_text(syl_item(1, None, None)) == "Tối đa 46 ký tự."


def test_shorten_prompt_counts_syllables() -> None:
    msgs = P.shorten_messages([syl_item(31, 6, 8)], ["Sao giờ này anh mới chịu tới đây vậy hả?"])
    user = msgs[1]["content"]
    assert "Khoảng 6–8 âm tiết (tối đa 8)." in user
    assert "Lời Việt hiện tại (10 âm tiết): Sao giờ này anh mới chịu tới đây vậy hả?" in user
    assert "âm tiết" in msgs[0]["content"]


def test_echo_detects_syllable_budget_text() -> None:
    assert P.looks_like_echo("Khoảng 8–11 âm tiết (tối đa 11).")
    assert P.looks_like_echo("Tối đa 11 âm tiết")
    assert not P.looks_like_echo("Cả đêm qua anh đi đâu vậy?")


def test_target_is_syllables_that_fill_real_speech() -> None:
    """Số âm tiết nhắm tới (docs/adr/1008): đọc vừa hết thời gian nói thật ở nhịp tự nhiên, kẹp trong ngân sách."""
    plain = {"start": 0.0, "end": 2.68, "text": "Where have you been all night long, my friend?", "words": []}
    assert compute_syllable_plan(plain, 0.24, 0.85) == (10, 11, 11)
    words = [{"w": "Have", "start": 86.93, "end": 87.19}, {"w": "these", "start": 87.21, "end": 90.17},
             {"w": "memories", "start": 90.25, "end": 91.53}]
    seg = {"start": 76.54, "end": 91.53, "text": "Have these memories", "words": words}
    low, top, target = compute_syllable_plan(seg, 0.24, 0.85)
    assert (low, top) == compute_syllable_budget(seg, 0.24, 0.85)
    assert target == 19 and low <= target <= top
    assert syllable_target(plain, 3, 5, 0.24) == 5     # kẹp xuống tối đa
    assert syllable_target(plain, 12, 14, 0.24) == 12  # kẹp lên tối thiểu


def test_default_min_fill_is_085() -> None:
    assert min_fill_of({}) == 0.85
    assert min_fill_of({"translation": {"min_fill": 0.7}}) == 0.7
