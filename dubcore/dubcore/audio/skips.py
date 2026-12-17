"""Khôi phục lời bị Whisper nhảy cóc giữa cửa sổ (docs/adr/1038).

Lượt chép chính dùng without_timestamps=False (ADR 0702) để có mốc câu. Ở chế độ đó Whisper đôi khi nhảy cóc:
đang chép giữa cửa sổ 30 s thì bỏ qua nhiều câu liền rồi chép tiếp lời ở phía sau, và gán cả đoạn cho MỘT câu
(job_80kb0q0t: câu 8,31-22,29 s ghi "you don't have to answer that question..." trong khi 8-17 s diễn viên nói
sáu câu khác). Vì mốc câu trùm cả đoạn bị bỏ nên các lượt lấp lỗ (ADR 0706, 1013, 1021) không thấy lỗ, còn bước
căn mốc CTC dán lời phía sau đè lên đoạn bị bỏ: vừa mất câu, vừa lồng sai lời, vừa lặp câu.

Cách dò: chép lại cùng các cửa sổ với without_timestamps=True (mỗi cửa sổ một câu, model không có token mốc để
nhảy) rồi so từng từ. Chỗ lượt hai có thêm một chuỗi liền từ MIN_SKIPPED từ mà lượt chính không có, dài từ
MIN_SKIPPED_S giây, xác suất từ đủ cao và không phải lời ảo giác thì cửa sổ đó bị nhảy cóc: thay các câu của cửa
sổ bằng lời lượt hai, chia câu theo dấu câu. Cửa sổ không bị thì giữ nguyên lượt chính.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from typing import Callable, Sequence

from dubcore.core.interfaces import Segment, Word

MIN_SKIPPED = {"zh": 5}          # số chữ (tiếng Trung) hay từ liền nhau bị thiếu mới coi là nhảy cóc
MIN_SKIPPED_DEFAULT = 4
MIN_SKIPPED_S = 1.0              # và lượt hai đặt chúng trên ít nhất chừng này giây
MIN_SKIPPED_PROB = 0.5           # xác suất từ trung bình của chuỗi thiếu
MAX_UNITS_PER_S = 12.0           # nhanh hơn mức người nói được: lời bịa dồn vào vài khung
SENTENCE_END = ".?!…。？！"
CLOSERS = "\"'”’)]」』）"
ABBREVIATIONS = frozenset({"mr.", "mrs.", "ms.", "dr.", "st.", "jr.", "sr.", "vs.", "etc.", "e.g.", "i.e."})


@dataclass(frozen=True)
class _Unit:
    """Đơn vị so lời: chữ (tiếng Trung) hay từ đã chuẩn hoá, kèm từ chứa nó."""

    key: str
    word: Word


def _units(segments: Sequence[Segment], language: str) -> list[_Unit]:
    out: list[_Unit] = []
    for seg in segments:
        for w in seg.words or []:
            norm = "".join(c.lower() for c in (w.text or "") if c.isalnum())
            if norm:
                out += [_Unit(c, w) for c in norm] if language == "zh" else [_Unit(norm, w)]
    return out


def skipped_runs(primary: Sequence[Segment], check: Sequence[Segment], language: str,
                 problem: Callable[[str], str | None] | None = None) -> list[list[Word]]:
    """Các chuỗi từ liền nhau của lượt kiểm `check` mà lượt chính `primary` bỏ qua (xem đầu module). `problem`
    trả lý do một lời bị coi là ảo giác (None khi ổn)."""
    a, b = _units(primary, language), _units(check, language)
    need = MIN_SKIPPED.get(language, MIN_SKIPPED_DEFAULT)
    runs: list[list[Word]] = []
    blocks = SequenceMatcher(None, [u.key for u in a], [u.key for u in b], autojunk=False).get_opcodes()
    for op, i, j, k, m in blocks:
        if op not in ("insert", "replace") or (m - k) - (j - i) < need:
            continue
        words = list(dict.fromkeys(id(u.word) for u in b[k:m]))
        by_id = {id(u.word): u.word for u in b[k:m]}
        run = [by_id[w] for w in words]
        span = max(float(w.end or 0.0) for w in run) - min(float(w.start or 0.0) for w in run)
        if span < MIN_SKIPPED_S or (m - k) / span > MAX_UNITS_PER_S:
            continue
        probs = [float(w.score) for w in run if w.score is not None]
        if probs and sum(probs) / len(probs) < MIN_SKIPPED_PROB:
            continue
        sep = "" if language == "zh" else " "
        if problem is not None and problem(sep.join(w.text.strip() for w in run)):
            continue
        runs.append(run)
    return runs


def split_sentences(segment: Segment, language: str) -> list[Segment]:
    """Câu dài cả cửa sổ của lượt kiểm -> từng câu theo dấu kết câu, mốc theo từ đầu và từ cuối."""
    sep = "" if language == "zh" else " "
    groups: list[list[Word]] = [[]]
    for w in segment.words or []:
        groups[-1].append(w)
        text = (w.text or "").strip().rstrip(CLOSERS)
        if text and text[-1] in SENTENCE_END and text.lower() not in ABBREVIATIONS:
            groups.append([])
    out: list[Segment] = []
    for words in groups:
        if not any(c.isalnum() for w in words for c in w.text):
            continue
        start, end = float(words[0].start or 0.0), float(words[-1].end or 0.0)
        if end <= start:
            continue
        probs = [float(w.score) for w in words if w.score is not None]
        out.append(replace(segment, start=start, end=end, words=list(words),
                           text=sep.join(w.text.strip() for w in words),
                           asr_confidence=sum(probs) / len(probs) if probs else segment.asr_confidence))
    return out


def restore_skips(segments: Sequence[Segment], windows: Sequence[Segment], language: str,
                  problem: Callable[[str], str | None] | None = None,
                  ) -> tuple[list[Segment], list[list[Word]]]:
    """(câu đã khôi phục, các chuỗi từ từng bị bỏ). `windows` là lượt kiểm, mỗi cửa sổ Whisper một câu có mốc
    từ, theo thời gian. Câu của lượt chính thuộc cửa sổ chứa tâm nó. Cửa sổ mà lượt kiểm lại thiếu nhiều hơn
    phần nó bù thêm thì giữ lượt chính."""
    wins = sorted((w for w in windows if w.words), key=lambda s: s.start)
    if not wins:
        return list(segments), []
    edges = [(wins[i].end + wins[i + 1].start) / 2 for i in range(len(wins) - 1)]
    buckets: list[list[Segment]] = [[] for _ in wins]
    for seg in segments:
        mid = (seg.start + seg.end) / 2
        buckets[sum(mid > e for e in edges)].append(seg)
    out: list[Segment] = []
    restored: list[list[Word]] = []
    for win, mine in zip(wins, buckets):
        runs = skipped_runs(mine, [win], language, problem) if mine else []
        lost = skipped_runs([win], mine, language, problem) if runs else []
        fixed = split_sentences(win, language) if runs else []
        if problem is not None:
            fixed = [s for s in fixed if not problem(s.text)]
        if not fixed or sum(map(len, lost)) >= sum(map(len, runs)):
            out += mine
            continue
        out += fixed
        restored += runs
    return sorted(out, key=lambda s: (s.start, s.end)), restored


__all__ = ["restore_skips", "skipped_runs", "split_sentences"]
