"""Khôi phục lời Whisper nhảy cóc giữa cửa sổ (dubcore.audio.skips, docs/adr/1038)."""

from __future__ import annotations

from dubcore.audio.skips import restore_skips, skipped_runs, split_sentences
from dubcore.core.interfaces import Segment, Word


def seg(text: str, start: float, end: float, prob: float = 0.9, cjk: bool = False) -> Segment:
    """Câu có mốc từ chia đều."""
    parts = list(text) if cjk else text.split()
    step = (end - start) / len(parts)
    words = [Word(text=p, start=start + i * step, end=start + (i + 1) * step, score=prob)
             for i, p in enumerate(parts)]
    return Segment(id=0, start=start, end=end, text=text, words=words, asr_confidence=prob)


FULL = ("You cut these guys loose! Your Honor, you doctored the logbook! Consider yourself in contempt! "
        "I'll answer the question.")


def test_skipped_sentences_are_restored() -> None:
    """Lượt chính gán lời phía sau cho câu trùm cả đoạn bị bỏ: thay bằng lời lượt kiểm, chia theo dấu câu."""
    primary = [seg("you cut these guys loose", 5.0, 7.0), seg("i'll answer the question", 7.0, 20.0)]
    fixed, runs = restore_skips(primary, [seg(FULL, 5.0, 20.0)], "en")
    assert [s.text for s in fixed] == ["You cut these guys loose!", "Your Honor, you doctored the logbook!",
                                       "Consider yourself in contempt!", "I'll answer the question."]
    assert len(runs) == 1 and [w.text for w in runs[0]][:2] == ["Your", "Honor,"] and len(runs[0]) == 10
    assert all(a.end <= b.start + 1e-6 for a, b in zip(fixed, fixed[1:]))


def test_other_windows_keep_primary_pass() -> None:
    other = seg("We are done here.", 40.0, 42.0)
    primary = [seg("i'll answer the question", 5.0, 20.0), other]
    windows = [seg(FULL, 5.0, 20.0), seg("We're done here", 40.0, 42.0)]
    fixed, runs = restore_skips(primary, windows, "en")
    assert runs and fixed[-1] is other


def test_small_differences_are_not_skips() -> None:
    primary = [seg("i want the truth", 0.0, 2.0)]
    assert restore_skips(primary, [seg("I really want the truth now", 0.0, 2.0)], "en") == (primary, [])
    assert restore_skips(primary, [], "en") == (primary, [])
    # nghe khác chữ nhưng cùng số từ
    assert skipped_runs([seg("a b c d e f", 0.0, 3.0)], [seg("u v x y z t", 0.0, 3.0)], "en") == []


def test_improbable_fast_or_hallucinated_runs_are_ignored() -> None:
    primary = [seg("hello", 0.0, 1.0)]
    extra = "hello one two three four five"
    assert skipped_runs(primary, [seg(extra, 0.0, 6.0)], "en")
    assert not skipped_runs(primary, [seg(extra, 0.0, 6.0, prob=0.3)], "en")
    assert not skipped_runs(primary, [seg(extra, 0.0, 1.0)], "en")           # dồn dưới 1 giây
    assert not skipped_runs(primary, [seg(extra, 0.0, 6.0)], "en", lambda _t: "ảo giác")


def test_window_where_check_pass_loses_more_keeps_primary() -> None:
    primary = [seg("a b c d e f g h i j k l", 0.0, 12.0)]
    check = [seg("a b x1 x2 x3 x4 x5 x6", 0.0, 12.0)]
    assert restore_skips(primary, check, "en") == (primary, [])


def test_chinese_counts_characters() -> None:
    primary = [seg("你来了", 0.0, 9.0, cjk=True)]
    fixed, runs = restore_skips(primary, [seg("你来了。我等了你很久。", 0.0, 9.0, cjk=True)], "zh")
    assert [s.text for s in fixed] == ["你来了。", "我等了你很久。"] and len(runs) == 1


def test_split_sentences_keeps_abbreviations() -> None:
    out = split_sentences(seg("Mr. Smith is here. Run!", 0.0, 5.0), "en")
    assert [s.text for s in out] == ["Mr. Smith is here.", "Run!"]
