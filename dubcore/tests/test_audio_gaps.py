"""Lấp lỗ lời thoại sau căn mốc (dubcore.audio.gaps, docs/adr/1021): lỗ theo mốc từ, vùng có năng lượng,
tách câu quanh câu chép thêm."""

from __future__ import annotations

import numpy as np

from dubcore.audio.gaps import energy_spans, find_gaps, merge_spans, split_around, subtract_spans, word_spans
from dubcore.core.interfaces import Segment, Word

SR = 16_000


def _tone(x: np.ndarray, a: float, b: float, amp: float) -> None:
    n = int((b - a) * SR)
    x[int(a * SR):int(a * SR) + n] += amp * np.sin(np.arange(n) * 2 * np.pi * 180 / SR)


def test_word_spans_extends_squeezed_last_word() -> None:
    segs = [Segment(id=1, start=10.0, end=20.0, text="最让人",
                    words=[Word("最", 10.0, 11.5), Word("让", 18.6, 18.9), Word("恨", 19.0, 19.02)]),
            Segment(id=2, start=19.1, end=21.0, text="no words")]
    # câu trải qua lỗ 11,5-18,6 nhưng từ thì không; chữ cuối bị ép 20 ms coi như kéo dài 0,3 s, không quá
    # câu sau; câu không có từ thì lấy cả câu
    assert word_spans(segs) == [(10.0, 11.5), (18.6, 18.9), (19.0, 19.1), (19.1, 21.0)]
    one = Segment(id=1, start=1.0, end=2.0, text="a", words=[Word("a", 1.0, 1.0)])
    assert word_spans([one]) == [(1.0, 1.3)]
    nan = float("nan")
    assert word_spans([Segment(id=1, start=1.0, end=2.0, text="a b",
                               words=[Word("a", nan, 1.5), Word("b", 1.5, 1.9)])]) == [(1.5, 1.9)]


def test_energy_spans_relative_to_speech_level() -> None:
    rng = np.random.default_rng(0)
    x = rng.normal(0, 1e-4, 10 * SR)                 # sàn nhiễu khoảng -80 dB
    _tone(x, 1.0, 3.0, 0.1)                          # lời đã chép, khoảng -23 dB
    _tone(x, 5.0, 6.0, 0.02)                         # nhỏ hơn 14 dB: vẫn là có tiếng
    _tone(x, 8.0, 9.0, 0.0005)                       # nhỏ hơn 46 dB: không
    spans = energy_spans(x, SR, [(1.0, 3.0)])
    assert [(round(a, 1), round(b, 1)) for a, b in spans] == [(1.0, 3.0), (5.0, 6.0)]
    assert energy_spans(np.zeros(10), SR, []) == []
    # khoảng lặng ngắn hơn 0,25 s bên trong vùng có tiếng được lấp
    y = rng.normal(0, 1e-4, 4 * SR)
    _tone(y, 1.0, 1.5, 0.1)
    _tone(y, 1.65, 2.0, 0.1)
    assert [(round(a, 2), round(b, 2)) for a, b in energy_spans(y, SR, [])] == [(1.0, 2.0)]


def test_subtract_and_find_gaps() -> None:
    assert subtract_spans([(1.0, 5.0), (6.0, 12.0), (20.0, 20.2)], [(1.0, 4.7), (6.2, 8.0)]) == [(8.2, 12.0)]
    assert subtract_spans([(0.0, 10.0)], [(4.0, 4.1)], pad=0.0) == [(0.0, 10.0)]     # nối lỗ cách <= 0,5 s
    assert merge_spans([(5.0, 6.0), (1.0, 2.0), (1.5, 3.0), (3.0, 4.0)]) == [(1.0, 4.0), (5.0, 6.0)]
    # câu 0,5-6,5 s nhưng từ chỉ ở hai đầu: lỗ là đoạn lời ở giữa (theo năng lượng), không phải cả câu
    rng = np.random.default_rng(1)
    x = rng.normal(0, 1e-4, 8 * SR)
    _tone(x, 0.5, 2.5, 0.2)
    _tone(x, 3.5, 6.5, 0.2)
    seg = Segment(id=1, start=0.5, end=6.5, text="one two five six",
                  words=[Word("one", 0.5, 1.5), Word("two", 1.5, 2.5), Word("five", 5.6, 6.0),
                         Word("six", 6.0, 6.5)])
    gaps = find_gaps(x, SR, [seg])
    assert len(gaps) == 1 and abs(gaps[0][0] - 3.5) < 0.05 and abs(gaps[0][1] - 5.4) < 0.05
    # vùng VAD của adapter cũng là ứng viên
    assert find_gaps(x, SR, [seg], extra=[(7.0, 7.6)])[-1] == (7.0, 7.6)


def test_split_around_inserted_lines() -> None:
    seg = Segment(id=1, start=10.0, end=20.0, text="最让人觉得", asr_confidence=0.9,
                  words=[Word("最", 10.7, 11.5), Word("让", 18.6, 18.9), Word("人", 18.9, 19.0),
                         Word("觉得", 19.0, 19.7)])
    other = Segment(id=2, start=21.0, end=22.0, text="好", words=[Word("好", 21.0, 22.0)])
    new = Segment(id=0, start=13.0, end=14.5, text="一切都要让步", words=[Word("一切", 13.0, 13.6)])
    out = split_around([seg, other], [new], "zh")
    assert [(s.text, s.start, s.end) for s in out] == [("最", 10.7, 11.5), ("让人觉得", 18.6, 19.7),
                                                       ("好", 21.0, 22.0)]
    assert out[0].asr_confidence == 0.9 and [w.text for w in out[1].words] == ["让", "人", "觉得"]
    en = Segment(id=1, start=0.0, end=9.0, text="First line.",
                 words=[Word("First", 0.0, 0.5), Word("line.", 8.5, 9.0)])
    assert [s.text for s in split_around([en], [Segment(0, 4.0, 5.0, "x")], "en")] == ["First", "line."]
    assert split_around([en], [], "en") == [en]
    assert split_around([en], [Segment(0, 9.5, 10.0, "y")], "en") == [en]          # không nằm giữa


def test_snap_to_voice_extends_squeezed_words_to_the_voice() -> None:
    """Căn mốc CTC ép chữ cuối còn 20 ms trong khi giọng còn kéo dài: kéo cuối từ tới khi vocals hết tiếng;
    chỗ ngừng giả giữa hai từ (vẫn có tiếng) được lấp; không qua quãng lặng thật, không qua câu sau, không thu
    ngắn."""
    from dubcore.audio.gaps import snap_to_voice

    rng = np.random.default_rng(2)
    x = rng.normal(0, 1e-4, 12 * SR)
    _tone(x, 1.0, 3.0, 0.2)                          # câu 1: tiếng 1,0-3,0 s
    _tone(x, 4.0, 4.9, 0.2)                          # câu 2: tiếng 4,0-4,9 s, nhưng có 0,5 s lặng sau 4,9
    _tone(x, 5.4, 6.0, 0.2)                          # tiếng sau quãng lặng: không kéo qua
    _tone(x, 8.0, 11.0, 0.2)                         # câu 3: ngân rất dài
    s1 = Segment(id=1, start=1.0, end=2.0, text="说不说",
                 words=[Word("说", 1.0, 1.3), Word("不", 1.3, 1.32), Word("说", 1.9, 1.92)])
    s2 = Segment(id=2, start=4.2, end=4.5, text="好", words=[Word("好", 4.2, 4.22)])
    s3 = Segment(id=3, start=8.0, end=8.3, text="啊", words=[Word("啊", 8.0, 8.3)])
    out = snap_to_voice([s1, s2, s3], x, SR)
    w1 = [(w.text, round(w.start, 2), round(w.end, 2)) for w in out[0].words]
    # chỗ ngừng giả giữa "不" và "说" được lấp (tới đầu từ sau trừ 20 ms); "说" cuối câu thêm tối đa 1 s
    assert w1 == [("说", 1.0, 1.3), ("不", 1.3, 1.88), ("说", 1.9, 2.92)]
    assert round(out[0].end, 2) == 2.92
    # đầu kéo ngược tới 4,0; cuối dừng ở quãng lặng 4,9-5,4
    assert (round(out[1].start, 2), round(out[1].end, 2)) == (4.0, 4.9)
    assert round(out[2].end, 2) == 9.3                                         # đuôi tối đa 1 s
    # không có tiếng thì giữ nguyên, không thu ngắn
    quiet = snap_to_voice([s1], np.zeros(3 * SR, dtype=np.float32), SR)
    assert [(w.start, w.end) for w in quiet[0].words] == [(w.start, w.end) for w in s1.words]
    assert snap_to_voice([Segment(id=1, start=0.0, end=1.0, text="x")], x, SR)[0].end == 1.0
