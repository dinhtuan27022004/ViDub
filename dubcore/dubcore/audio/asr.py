"""Khâu asr: chép lời thoại thành câu có mốc thời gian, kèm mốc từng từ (bước con align cùng tiến trình).

    run(job_dir, cfg, progress)    điểm vào của dubcore.run (dubcore.core.stage_api)
    run_asr(asr, aligner, audio_path, lang="auto", progress=None) -> dict    (mục Giao diện nội bộ)

Đầu vào: stems/vocals.wav, cfg["options"]["source_lang"] (auto, en, zh), cfg["stages"]["asr"] (adapter
faster_whisper cùng khối con align dùng whisperx_align trong cùng venv; profile dev dùng mock). Ghi vào
job.json: source_lang, detected_lang, detected_lang_prob, segments (id từ 1 theo start; start, end, text,
words, asr_confidence, flags.low_confidence) và uncovered_speech; chạy lại asr thì thay toàn bộ segments và
uncovered_speech. Câu được chia lại theo dấu câu và mốc từng từ (_resegment), mốc câu bó vào từ đầu, từ cuối.
Không ra câu nào thì StageError NO_SPEECH_DETECTED; source_lang=auto mà ngôn ngữ nhận ra không phải en/zh thì
StageError LANGUAGE_NOT_SUPPORTED kèm details {detected_lang, detected_lang_prob}.

uncovered_speech (docs/adr/1013): [{start, end}] theo thời gian, các đoạn có tiếng (theo VAD của adapter,
thuộc tính speech của kết quả transcribe, ví dụ WhisperAsrResult của faster_whisper) mà không câu nào phủ sau
khi căn mốc và chia lại câu: câu coi như phủ thêm UNCOVERED_COVER_PAD_S mỗi bên, hai đoạn cách nhau không quá
UNCOVERED_MERGE_GAP_S thì nối, bỏ đoạn ngắn hơn UNCOVERED_MIN_S. Đây là lời có thể bị bỏ sót (hoặc tiếng
không lời mà VAD coi là lời): khâu mix phát lại giọng gốc ở đó thay vì để lặng, giao diện báo "N giây lời chưa
nhận ra". Adapter không có VAD (mock, vad tắt) thì danh sách rỗng.

overlap_speech (docs/adr/1039): [{start, end}] các vùng có hai người nói cùng lúc (dubcore.audio.overlap, chạy
sau khi chép lời). Whisper chỉ chép một dòng lời nên các khâu sau cần nó để cho hai giọng Việt đè lên nhau.
"""

from __future__ import annotations

import logging
import math
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Mapping, Sequence

from dubcore.audio.gaps import find_gaps, snap_to_voice, split_around
from dubcore.audio.overlap import detect_overlap
from dubcore.audio.words import group_zh_words, is_punct_token
from dubcore.core import jobfile, registry
from dubcore.core.audio_utils import audio_info, resample_wav
from dubcore.core.interfaces import ASR, Aligner, ProgressFn, Segment, Stage, StageError, Word
from dubcore.core.progress import null_progress, scaled

log = logging.getLogger(__name__)

SUPPORTED_LANGS: tuple[str, ...] = ("en", "zh")
SOURCE_LANG_OPTIONS: tuple[str, ...] = ("auto", *SUPPORTED_LANGS)
LOW_CONFIDENCE = 0.6          # flags.low_confidence khi asr_confidence dưới 0.6 (06-hợp-đồng-api, Segment)
ASR_SR = 16_000
TIME_STEP = 0.01              # mốc làm tròn 10 ms (06-hợp-đồng-api, Quy ước chung)
LANG_NAMES = {"en": "tiếng Anh", "zh": "tiếng Trung"}
# Chia lại câu (_resegment): dấu kết câu, dấu mệnh đề, khoảng lặng và độ dài tối đa của một câu.
SENTENCE_END = ".?!…。？！"
CLAUSE_END = ",;:，；：、"
CLOSERS = "\"'”’)]」』）"
ABBREVIATIONS = frozenset({"mr.", "mrs.", "ms.", "dr.", "st.", "jr.", "sr.", "vs.", "etc.", "e.g.", "i.e."})
PAUSE_GAP = 1.5               # lặng từ 1,5 giây sau dấu phẩy (hoặc lời không có dấu câu) thì cắt câu
MAX_SEG = 20.0                # câu dài hơn thì cắt ở khoảng lặng lớn nhất bên trong
ALWAYS_UPPER = frozenset({"I", "I'm", "I'll", "I've", "I'd"})   # viết hoa giữa câu: không coi là đầu câu mới
EDGE_PAD = 0.15               # mốc câu bó vào từ đầu, từ cuối, chừa thêm mỗi bên
# uncovered_speech (docs/adr/1013): câu coi như phủ thêm UNCOVERED_COVER_PAD_S mỗi bên, nối đoạn cách nhau
# không quá UNCOVERED_MERGE_GAP_S, bỏ đoạn ngắn hơn UNCOVERED_MIN_S giây.
UNCOVERED_COVER_PAD_S = 0.2
UNCOVERED_MERGE_GAP_S = 0.3
UNCOVERED_MIN_S = 0.3


def _r(t: float) -> float:
    return round(float(t), 2)


def _finite(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(float(x))


def _clean_words(words: Sequence[Word], start: float, end: float) -> list[dict[str, Any]]:
    """Bỏ từ không có mốc hoặc chỉ là dấu câu, kẹp mốc vào trong câu, sắp theo start, làm tròn 10 ms."""
    out: list[dict[str, Any]] = []
    for w in words:
        text = (w.text or "").strip()
        if not text or is_punct_token(text) or not (_finite(w.start) and _finite(w.end)):
            continue
        ws = min(max(float(w.start), start), end)
        we = min(max(float(w.end), ws), end)
        out.append({"w": text, "start": _r(ws), "end": _r(we)})
    out.sort(key=lambda d: (d["start"], d["end"]))
    for d in out:   # sau khi làm tròn vẫn nằm trong câu và start <= end
        d["start"] = min(max(d["start"], start), end)
        d["end"] = min(max(d["end"], d["start"]), end)
    return out


def _clean_segments(segments: Sequence[Segment], duration: float) -> list[Segment]:
    """Bỏ câu rỗng hoặc mốc hỏng, kẹp vào [0, độ dài audio], sắp theo start."""
    out: list[Segment] = []
    for seg in segments:
        text = (seg.text or "").strip()
        if not text or is_punct_token(text) or not (_finite(seg.start) and _finite(seg.end)):
            continue
        start = max(0.0, float(seg.start))
        end = min(float(seg.end), duration) if duration > 0 else float(seg.end)
        if end - start < TIME_STEP:
            continue
        out.append(replace(seg, start=start, end=end, text=text, words=list(seg.words or [])))
    out.sort(key=lambda s: (s.start, s.end))
    return out


@dataclass
class _Tok:
    """Một từ của dòng chữ đã nối: dấu câu đứng sau (zh không gắn dấu vào chữ), câu gốc chứa nó."""

    word: Word
    tail: str
    source: int

    @property
    def timed(self) -> bool:
        return _finite(self.word.start) and _finite(self.word.end)

    @property
    def last(self) -> str:
        return ((self.word.text or "").strip() + self.tail).rstrip(CLOSERS)


def _tokens(seg: Segment, source: int) -> list[_Tok]:
    """Các từ có chữ của câu, theo thứ tự; dấu câu (từ chỉ là dấu, hoặc ký tự dấu ngay sau từ trong seg.text)
    gắn vào từ đứng trước."""
    out: list[_Tok] = []
    text = seg.text or ""
    cursor = 0
    for w in seg.words:
        t = (w.text or "").strip()
        if not t:
            continue
        if is_punct_token(t):
            if out:
                out[-1].tail += t
            continue
        tail = ""
        pos = text.find(t, cursor)
        if pos >= 0:
            j = cursor = pos + len(t)
            while j < len(text) and text[j] in SENTENCE_END + CLAUSE_END + CLOSERS:
                j += 1
            tail, cursor = text[cursor:j], j
        out.append(_Tok(w, tail, source))
    return out


def _ends_sentence(tok: _Tok) -> bool:
    last = tok.last
    return bool(last) and last[-1] in SENTENCE_END and last.lower() not in ABBREVIATIONS


def _ends_clause(tok: _Tok) -> bool:
    last = tok.last
    return bool(last) and last[-1] in CLAUSE_END


def _has_punct(toks: Sequence[_Tok]) -> bool:
    return any(ch in SENTENCE_END + CLAUSE_END for t in toks for ch in (t.word.text or "") + t.tail)


def _starts_sentence(tok: _Tok, language: str) -> bool:
    """Từ viết hoa ở tiếng Anh (trừ I, I'm...): sau một khoảng lặng thì nhiều khả năng là câu mới."""
    text = (tok.word.text or "").strip()
    return language != "zh" and text[:1].isupper() and text not in ALWAYS_UPPER


def _best_cut(toks: Sequence[_Tok]) -> int:
    """Chỗ cắt (1..len-1) có khoảng lặng lớn nhất giữa hai từ có mốc; ưu tiên sau dấu mệnh đề."""
    best, best_key = len(toks) - 1, (-1.0, False)
    prev_end: float | None = None
    for k, tok in enumerate(toks):
        if tok.timed:
            if prev_end is not None and k > 0:
                key = (float(tok.word.start) - prev_end + (1.0 if _ends_clause(toks[k - 1]) else 0.0),
                       _ends_clause(toks[k - 1]))
                if key > best_key:
                    best, best_key = k, key
            prev_end = float(tok.word.end)
    return best


def _span(toks: Sequence[_Tok]) -> tuple[float, float] | None:
    timed = [t.word for t in toks if t.timed]
    if not timed:
        return None
    return min(float(w.start) for w in timed), max(float(w.end) for w in timed)


def _resegment(segments: Sequence[Segment], language: str) -> list[Segment]:
    """Chia lại câu theo dấu câu và mốc từng từ, vì câu của Whisper hay lệch câu nói thật: trùm cả đoạn
    nhạc ("He won." dài 55 giây), cắt giữa câu ("endure? Fight is what fueled you. ... If only"), gộp lượt.

    Nối từ của các câu liền nhau rồi cắt: sau từ kết thúc câu (. ? ! … 。？！, trừ Mr. Dr. ...); trước từ cách
    từ trước >= PAUSE_GAP giây khi từ trước kết thúc mệnh đề (, ; : ，；：), khi phần đang gom chưa có dấu câu
    nào, hoặc khi từ mới viết hoa (en, trừ I); câu dài quá MAX_SEG giây thì cắt ở khoảng lặng lớn nhất. Mốc câu bó vào từ đầu, từ cuối, chừa EDGE_PAD mỗi bên nhưng
    không lấn quá nửa khoảng trống tới câu bên cạnh và không ra ngoài mốc các câu gốc chứa nó. Câu không có từ
    nào có mốc giữ nguyên và làm ranh giới. Câu ra giữ nguyên lời gốc khi trùng một câu cũ; còn lại nối lời
    các từ (en cách nhau dấu cách, zh viết liền)."""
    groups: list[list[_Tok] | Segment] = []
    cur: list[_Tok] = []

    def flush() -> None:
        if cur:
            groups.append(list(cur))
            cur.clear()

    for index, seg in enumerate(segments):
        toks = _tokens(seg, index)
        if not any(t.timed for t in toks):
            flush()
            groups.append(seg)
            continue
        for tok in toks:
            span = _span(cur)
            if span is not None and tok.timed:
                pause = float(tok.word.start) - span[1]
                if pause >= PAUSE_GAP and (_ends_clause(cur[-1]) or not _has_punct(cur)
                                           or _starts_sentence(tok, language)):
                    flush()
            cur.append(tok)
            span = _span(cur)
            while span is not None and span[1] - span[0] > MAX_SEG and len(cur) > 1:
                k = _best_cut(cur)
                head, tail = cur[:k], cur[k:]
                cur[:] = head
                flush()
                cur.extend(tail)
                span = _span(cur)
            if _ends_sentence(tok):
                flush()
    flush()

    raw: list[tuple[float, float]] = []
    for g in groups:
        if isinstance(g, Segment):
            raw.append((g.start, g.end))
        else:
            span = _span(g)
            if span is None:   # nhóm chỉ có từ không mốc (cuối câu): lấy mốc câu gốc
                src = segments[g[0].source]
                span = (src.start, src.end)
            raw.append(span)

    sep = "" if language == "zh" else " "
    out: list[Segment] = []
    for i, g in enumerate(groups):
        start, end = raw[i]
        if not isinstance(g, Segment):
            lo = start - EDGE_PAD if i == 0 else max(start - EDGE_PAD, (raw[i - 1][1] + start) / 2)
            hi = end + EDGE_PAD if i == len(groups) - 1 else min(end + EDGE_PAD, (end + raw[i + 1][0]) / 2)
            src_lo = min(segments[t.source].start for t in g)
            src_hi = max(segments[t.source].end for t in g)
            start = max(0.0, src_lo, min(lo, start))
            end = min(src_hi, max(hi, end)) if src_hi > start else max(hi, end)
        if end - start < TIME_STEP:
            end = start + TIME_STEP
        if isinstance(g, Segment):
            out.append(replace(g, start=start, end=end))
            continue
        sources = {t.source for t in g}
        src = segments[g[0].source]
        if len(sources) == 1 and len(g) == len(_tokens(src, g[0].source)):
            text = src.text
        else:
            text = sep.join((t.word.text or "").strip() + t.tail for t in g)
        confs = [(segments[t.source].asr_confidence) for t in g]
        confs_ok = [float(c) for c in confs if _finite(c)]
        conf = sum(confs_ok) / len(confs_ok) if confs_ok else None
        out.append(replace(src, start=start, end=end, text=text, words=[t.word for t in g],
                           asr_confidence=conf))
    return out


def _finalize(segments: Sequence[Segment], language: str, duration: float) -> list[dict[str, Any]]:
    """Segment -> dict của job.json: id từ 1 theo start, mốc làm tròn 10 ms, words gom theo từ (zh)."""
    out: list[dict[str, Any]] = []
    max_end = math.floor(duration * 100 + 1e-6) / 100 if duration > 0 else None
    for seg in sorted(segments, key=lambda s: (s.start, s.end)):
        start = _r(seg.start)
        end = _r(seg.end)
        if max_end is not None and max_end > start:
            end = min(end, max_end)
        if end <= start:
            end = _r(start + TIME_STEP)
        words = _clean_words(seg.words, start, end)
        if language == "zh":
            words = group_zh_words(words, seg.text)
        conf = seg.asr_confidence
        item: dict[str, Any] = {
            "id": len(out) + 1,
            "start": start,
            "end": end,
            "text": seg.text.strip(),
            "words": words,
            "asr_confidence": round(min(1.0, max(0.0, float(conf))), 2) if _finite(conf) else None,
        }
        out.append(item)
    return out


def uncovered_speech(speech: Sequence[tuple[float, float]] | None, segments: Sequence[Mapping[str, Any]],
                     duration: float | None = None, pad: float = UNCOVERED_COVER_PAD_S,
                     merge_gap: float = UNCOVERED_MERGE_GAP_S,
                     min_len: float = UNCOVERED_MIN_S) -> list[dict[str, float]]:
    """Đoạn có tiếng (speech, giây) không câu nào của segments phủ (xem đầu module), dạng [{start, end}] làm
    tròn 10 ms, theo thời gian, kẹp trong [0, duration]."""
    spans = sorted((float(a), float(b)) for a, b in speech or ()
                   if _finite(a) and _finite(b) and float(b) > float(a))
    cover = sorted((float(s["start"]) - pad, float(s["end"]) + pad) for s in segments
                   if _finite(s.get("start")) and _finite(s.get("end")))
    holes: list[tuple[float, float]] = []
    for s, e in spans:
        cur = s
        for cs, ce in cover:
            if ce <= cur or cs >= e:
                continue
            if cs > cur:
                holes.append((cur, cs))
            cur = max(cur, ce)
            if cur >= e:
                break
        if cur < e:
            holes.append((cur, e))
    merged: list[list[float]] = []
    for s, e in sorted(holes):
        if merged and s - merged[-1][1] <= merge_gap:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    out: list[dict[str, float]] = []
    for s, e in merged:
        s = _r(max(0.0, s))
        e = _r(min(e, float(duration)) if duration is not None and duration > 0 else e)
        if e - s >= min_len - 1e-6:
            out.append({"start": s, "end": e})
    return out


VOICE_TIMING_KEYS = {"rel_db", "pause", "word_ext", "tail", "head"}


def voice_timing_params(cfg: Any) -> dict[str, float] | None:
    """stages.asr.voice_timing -> tham số của gaps.snap_to_voice, hoặc None khi tắt (thiếu khối hoặc
    enabled: false). Khoá lạ hoặc giá trị không phải số thì StageError."""
    if not isinstance(cfg, Mapping) or not cfg.get("enabled", True):
        return None
    out: dict[str, float] = {}
    for key, value in cfg.items():
        if key == "enabled":
            continue
        if key not in VOICE_TIMING_KEYS or not _finite(value):
            raise StageError("STAGE_FAILED", f"stages.asr.voice_timing.{key}={value!r} không hợp lệ "
                             f"(nhận {sorted(VOICE_TIMING_KEYS)} là số)", {"key": key})
        out[key] = float(value)
    return out


def _read_mono(path: Path) -> tuple[Any, int]:
    import soundfile as sf

    samples, sr = sf.read(str(path), dtype="float32", always_2d=False)
    if getattr(samples, "ndim", 1) > 1:
        samples = samples.mean(axis=1)
    return samples, int(sr)


def _fill_gaps(asr: Any, aligner: Aligner | None, wav16: Path, segments: list[Segment], language: str,
               duration: float, speech: Sequence[tuple[float, float]], prog: ProgressFn, samples: Any,
               sr: int, snap: Mapping[str, float] | None) -> list[Segment]:
    """Lấp lỗ sau căn mốc (docs/adr/1021): vùng có tiếng (năng lượng vocals, cộng vùng VAD của adapter) không
    TỪ nào phủ được chép lại bằng asr.transcribe_gaps (nạp lại model ASR sau khi đã giải phóng aligner), câu
    mới được căn mốc (và kéo mốc theo giọng khi `snap`), câu cũ trải qua chỗ chèn được tách (split_around) để
    chia lại câu nối từ đúng thứ tự."""
    gaps = find_gaps(samples, sr, segments, extra=[(float(a), float(b)) for a, b in speech])
    if not gaps:
        return segments
    log.info("asr: %d lỗ có tiếng chưa có từ nào (%.1f giây), nghe lại", len(gaps),
             sum(b - a for a, b in gaps))
    prog(0.97, "Đang nghe lại các đoạn có tiếng chưa có lời")
    asr.load()
    try:
        found = asr.transcribe_gaps(wav16, gaps, language, segments)
    finally:
        asr.unload()
    found = _clean_segments(found, duration)
    if not found:
        return segments
    if aligner is not None:
        prog(0.98, "Đang căn mốc các câu vừa nghe thêm")
        aligner.load()
        try:
            aligned = _clean_segments(aligner.align(wav16, found, language, null_progress), duration)
        finally:
            aligner.unload()
        found = aligned or found
    log.info("asr: lấp lỗ thêm %d câu: %s", len(found), "; ".join(f"{s.start:.2f} {s.text}" for s in found))
    merged = sorted([*split_around(segments, found, language), *found], key=lambda s: (s.start, s.end))
    return snap_to_voice(merged, samples, sr, **snap) if snap is not None else merged


def run_asr(asr: ASR, aligner: Aligner | None, audio_path: str, lang: str = "auto",
            progress: ProgressFn | None = None,
            voice_timing: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Nhận dạng lời thoại của audio_path (stems/vocals.wav) rồi căn mốc từng từ.

    Hàm tự đổi audio về 16 kHz mono (file tạm, vì Protocol ASR/Aligner nhận đường dẫn) và đưa cùng một file
    cho cả hai adapter. Gọi asr.unload() trước aligner.load() để profile gpu12 không giữ hai model cùng lúc.
    lang là auto, en hoặc zh. Trả {"language", "language_prob", "segments", "uncovered_speech"}, segments
    theo dạng job.json; uncovered_speech tính từ thuộc tính speech (nếu có) của kết quả adapter. Adapter có
    fill_gaps và transcribe_gaps (faster_whisper) thì sau căn mốc còn bước lấp lỗ (_fill_gaps, ADR 1021).
    voice_timing (stages.asr.voice_timing, ADR 1021): sau căn mốc, mốc từ được kéo tới chỗ diễn viên còn phát
    âm theo năng lượng audio (gaps.snap_to_voice), trước khi tìm lỗ; None hoặc enabled: false thì giữ mốc của
    aligner."""
    prog = progress or null_progress
    if lang not in SOURCE_LANG_OPTIONS:
        raise StageError("LANGUAGE_NOT_SUPPORTED", f"Ngôn ngữ nguồn {lang} chưa được hỗ trợ, chỉ nhận "
                         "tiếng Anh (en) hoặc tiếng Trung (zh)", {"detected_lang": lang,
                                                                   "detected_lang_prob": None})
    src = Path(audio_path)
    duration = audio_info(src).duration
    with tempfile.TemporaryDirectory(prefix="dubcore-asr-") as tmp:
        wav16 = Path(tmp) / "audio_16k.wav"
        resample_wav(src, wav16, ASR_SR, 1)
        prog(0.02, "Đang chuẩn bị âm thanh để nhận dạng")
        asr.load()
        try:
            res = asr.transcribe(wav16, None if lang == "auto" else lang, scaled(prog, 0.02, 0.75))
        finally:
            asr.unload()
        segments = _clean_segments(res.segments, duration)
        speech = getattr(res, "speech", None)     # vùng có tiếng theo VAD của adapter (docs/adr/1013)
        detected = (res.language or "").strip().lower() or None
        prob = float(res.language_prob) if _finite(res.language_prob) else None
        if not segments:
            raise StageError("NO_SPEECH_DETECTED",
                             "Không nhận ra lời thoại nào trong video (có thể video chỉ có nhạc)",
                             {"detected_lang": detected,
                              "detected_lang_prob": round(prob, 2) if prob is not None else None})
        language = lang if lang != "auto" else (detected or "")
        if language not in SUPPORTED_LANGS:
            raise StageError("LANGUAGE_NOT_SUPPORTED",
                             "Video có vẻ không nói tiếng Anh hay tiếng Trung (nhận ra mã ngôn ngữ "
                             f"{detected or 'không rõ'}). Hãy chọn ngôn ngữ trong video thủ công "
                             "rồi chạy lại.",
                             {"detected_lang": detected,
                              "detected_lang_prob": round(prob, 2) if prob is not None else None})
        if aligner is not None:
            prog(0.75, "Đang căn mốc thời gian từng từ")
            aligner.load()
            try:
                aligned = aligner.align(wav16, segments, language, scaled(prog, 0.75, 0.97))
            finally:
                aligner.unload()
            segments = _clean_segments(aligned, duration)
            if not segments:
                raise StageError("NO_SPEECH_DETECTED", "Không còn câu thoại nào sau khi căn mốc từng từ",
                                 {"detected_lang": detected})
        fill = bool(getattr(asr, "fill_gaps", False)) and callable(getattr(asr, "transcribe_gaps", None))
        snap = voice_timing_params(voice_timing)
        if fill or snap is not None:
            samples, sr = _read_mono(wav16)
            if snap is not None:
                # mốc theo giọng thật TRƯỚC khi tìm lỗ: phần ngân của chữ bị căn mốc ép ngắn không còn là lỗ
                segments = snap_to_voice(segments, samples, sr, **snap)
            if fill:
                segments = _fill_gaps(asr, aligner, wav16, segments, language, duration,
                                      speech if isinstance(speech, Sequence) else (), prog, samples, sr, snap)
    out = _finalize(_resegment(segments, language), language, duration)
    missed = uncovered_speech(speech if isinstance(speech, Sequence) else None, out, duration)
    if missed:
        log.info("asr: %.1f giây có tiếng chưa câu nào phủ (%d đoạn)",
                 sum(m["end"] - m["start"] for m in missed), len(missed))
    prog(1.0, f"Đã nhận dạng {len(out)} câu thoại ({LANG_NAMES.get(language, language)})")
    return {"language": language, "language_prob": round(prob, 4) if prob is not None else 1.0,
            "segments": out, "uncovered_speech": missed}


def job_segment(item: Mapping[str, Any]) -> dict[str, Any]:
    """Câu của run_asr -> câu trong job.json: thêm flags.low_confidence (asr_confidence dưới 0.6)."""
    seg = dict(item)
    conf = seg.get("asr_confidence")
    seg["flags"] = {"low_confidence": bool(_finite(conf) and float(conf) < LOW_CONFIDENCE)}
    return seg


def _vocals_path(job_dir: Path, job: Mapping[str, Any]) -> Path:
    rel = job.get("vocals") or jobfile.VOCALS
    path = jobfile.abs_path(job_dir, rel)
    if not path.is_file():
        raise StageError("STAGE_FAILED", f"Chưa có {rel}: cần chạy khâu tách lời (separate) trước",
                         {"missing": str(rel)})
    return path


def _overlap_speech(vocals: Path, cfg: Any) -> list[dict[str, float]]:
    """Vùng hai người nói cùng lúc (stages.asr.overlap, docs/adr/1039); tắt hay không dò được thì []."""
    if not isinstance(cfg, Mapping) or not cfg.get("enabled", False):
        return []
    samples, sr = _read_mono(vocals)
    spans = detect_overlap(samples, sr, cfg)
    if spans:
        log.info("asr: %d vùng hai người nói chồng lên nhau, tổng %.1f giây", len(spans),
                 sum(b - a for a, b in spans))
    return [{"start": a, "end": b} for a, b in spans]


def run(job_dir: Path, cfg: dict[str, Any], progress: ProgressFn) -> None:
    """Điểm vào của khâu asr (dubcore.run asr --job-dir ...)."""
    job_dir = Path(job_dir)
    job = jobfile.load(job_dir)
    vocals = _vocals_path(job_dir, job)
    lang = str(((cfg.get("options") or {}).get("source_lang")) or "auto")
    st = cfg["stages"][Stage.ASR.value]
    asr = registry.create_from_config(Stage.ASR, st)
    align_cfg = st.get("align")
    aligner = None
    if isinstance(align_cfg, Mapping) and align_cfg.get("adapter"):
        aligner = registry.create_from_config(Stage.ALIGN, align_cfg)
    result = run_asr(asr, aligner, str(vocals), lang, progress,  # type: ignore[arg-type]
                     voice_timing=st.get("voice_timing"))
    overlap = _overlap_speech(vocals, st.get("overlap"))
    with jobfile.edit(job_dir) as job:
        job["source_lang"] = result["language"]
        if lang == "auto":
            job["detected_lang"] = result["language"]
            job["detected_lang_prob"] = round(float(result["language_prob"]), 2)
        else:   # người dùng đã chọn ngôn ngữ: không có bước nhận biết
            job["detected_lang"] = None
            job["detected_lang_prob"] = None
        job["segments"] = [job_segment(s) for s in result["segments"]]
        job["uncovered_speech"] = [dict(m) for m in result.get("uncovered_speech") or []]
        job["overlap_speech"] = overlap
    low = sum(1 for s in result["segments"]
              if s.get("asr_confidence") is not None and s["asr_confidence"] < LOW_CONFIDENCE)
    log.info("asr: %d câu, ngôn ngữ %s, %d câu độ tin cậy thấp", len(result["segments"]),
             result["language"], low)


__all__ = ["LOW_CONFIDENCE", "SOURCE_LANG_OPTIONS", "SUPPORTED_LANGS", "UNCOVERED_MIN_S", "job_segment",
           "run", "run_asr", "uncovered_speech"]
