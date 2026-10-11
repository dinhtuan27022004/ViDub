"""Khâu asr: chép lời thoại thành câu có mốc thời gian, kèm mốc từng từ (bước con align cùng tiến trình).

    run(job_dir, cfg, progress)    điểm vào của dubcore.run (dubcore.core.stage_api)
    run_asr(asr, aligner, audio_path, lang="auto", progress=None) -> dict    (mục Giao diện nội bộ)

Đầu vào: stems/vocals.wav, cfg["options"]["source_lang"] (auto, en, zh), cfg["stages"]["asr"] (adapter
faster_whisper cùng khối con align dùng whisperx_align trong cùng venv; profile dev dùng mock). Ghi vào
job.json: source_lang, detected_lang, detected_lang_prob và segments (id từ 1 theo start; start, end, text,
words, asr_confidence, flags.low_confidence); chạy lại asr thì thay toàn bộ segments. Không ra câu nào thì
StageError NO_SPEECH_DETECTED; source_lang=auto mà ngôn ngữ nhận ra không phải en/zh thì StageError
LANGUAGE_NOT_SUPPORTED kèm details {detected_lang, detected_lang_prob}.
"""

from __future__ import annotations

import logging
import math
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any, Mapping, Sequence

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


def run_asr(asr: ASR, aligner: Aligner | None, audio_path: str, lang: str = "auto",
            progress: ProgressFn | None = None) -> dict[str, Any]:
    """Nhận dạng lời thoại của audio_path (stems/vocals.wav) rồi căn mốc từng từ.

    Hàm tự đổi audio về 16 kHz mono (file tạm, vì Protocol ASR/Aligner nhận đường dẫn) và đưa cùng một file
    cho cả hai adapter. Gọi asr.unload() trước aligner.load() để profile gpu12 không giữ hai model cùng lúc.
    lang là auto, en hoặc zh. Trả {"language", "language_prob", "segments"}, segments theo dạng job.json."""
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
    out = _finalize(segments, language, duration)
    prog(1.0, f"Đã nhận dạng {len(out)} câu thoại ({LANG_NAMES.get(language, language)})")
    return {"language": language, "language_prob": round(prob, 4) if prob is not None else 1.0,
            "segments": out}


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
    result = run_asr(asr, aligner, str(vocals), lang, progress)  # type: ignore[arg-type]
    with jobfile.edit(job_dir) as job:
        job["source_lang"] = result["language"]
        if lang == "auto":
            job["detected_lang"] = result["language"]
            job["detected_lang_prob"] = round(float(result["language_prob"]), 2)
        else:   # người dùng đã chọn ngôn ngữ: không có bước nhận biết
            job["detected_lang"] = None
            job["detected_lang_prob"] = None
        job["segments"] = [job_segment(s) for s in result["segments"]]
    low = sum(1 for s in result["segments"]
              if s.get("asr_confidence") is not None and s["asr_confidence"] < LOW_CONFIDENCE)
    log.info("asr: %d câu, ngôn ngữ %s, %d câu độ tin cậy thấp", len(result["segments"]),
             result["language"], low)


__all__ = ["LOW_CONFIDENCE", "SOURCE_LANG_OPTIONS", "SUPPORTED_LANGS", "job_segment", "run", "run_asr"]
