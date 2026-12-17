"""Chọn mẫu giọng cho từng câu của khâu tts, tác vụ synthesize và nghe thử (dubcore.tts.refs).

Nguồn giọng theo speakers[].voice_mode (mục Giao diện nội bộ, dubcore.tts.run):
- clone: refs/SPK_n.wav kèm ref_text, ref_lang của nhân vật;
- clone_per_line: đoạn gốc của chính câu (line_ref), câu quá ngắn, chồng lời hoặc ồn thì lùi về mẫu của nhân
  vật; chỉ adapter có capabilities.clone_per_line nhận, adapter khác bị từ chối bằng INVALID_ADAPTER_PARAMS;
- voice: {voices_dir}/{voice_id}.wav đọc thẳng qua cfg["paths"]["voices_dir"], không chép sang refs/; lời của
  mẫu lấy ở speakers[].voice_ref_text (runner xuất từ voices.ref_text, docs/adr/0176).
Adapter có capabilities.clone=False (mms_tts_vie) bỏ qua mẫu giọng và chế độ clone/voice.
"""

from __future__ import annotations

import functools
import hashlib
import json
import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Mapping, Sequence

import numpy as np

from dubcore.core import jobfile
from dubcore.core.audio_utils import FRAME_S, HOP_S, audio_info, cut_wav, read_wav
from dubcore.core.interfaces import AdapterError, StageError, TTSCapabilities, VoiceRef

if TYPE_CHECKING:
    from dubcore.tts.emotion import EmotionRef

log = logging.getLogger(__name__)

LINE_REF_SR = 24_000             # refs/lines/{idx}.wav: WAV mono 24 kHz
MIN_SEC, MAX_SEC, MIN_SNR_DB = 2.0, 15.0, 15.0   # ngưỡng mặc định của line_ref (mục Giao diện nội bộ)
SNR_CAP_DB = 100.0
OVERLAP_EPS = 0.01               # giây; hai câu chạm mốc nhau không tính là chồng lời
VOICE_MODES = ("clone", "clone_per_line", "voice")
_VI_MARKS = re.compile(r"[\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f\u0300-\u0323\u1e00-\u1eff]")
_HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
_LATIN = re.compile(r"[A-Za-z]")


@dataclass
class RefChoice:
    """Mẫu giọng đã chọn cho một câu và dữ liệu cho tts.hash và seg.tts.ref."""

    ref: VoiceRef | None                       # None khi adapter không clone
    voice_mode: str | None                     # None khi adapter không clone (không vào hash)
    hash_path: str = ""                        # đường dẫn tương đối của file mẫu (refs/..., voices/...)
    digest: str = ""                           # băm nội dung file mẫu (thay mtime, docs/adr/0175)
    info: dict[str, Any] | None = None         # seg.tts.ref của clone_per_line
    extra: dict[str, Any] = field(default_factory=dict)
    speaker_ref: VoiceRef | None = None   # mẫu nhân vật khi câu dùng mẫu theo câu (sinh lại câu chạm trần)
    label: str | None = None                   # nhân vật của câu (điều kiện hoá mẫu, docs/adr/0996)
    voice_id: str | None = None                # voice_mode voice
    emotion: EmotionRef | None = None          # mẫu cảm xúc của câu (docs/adr/1020), None khi tắt


def guess_lang(text: str | None) -> str | None:
    """Ngôn ngữ của lời mẫu khi không được ghi: có chữ Hán -> zh, có dấu tiếng Việt -> vi, chữ Latin -> en."""
    if not text or not text.strip():
        return None
    if _HAN.search(text):
        return "zh"
    if _VI_MARKS.search(text):
        return "vi"
    if _LATIN.search(text):
        return "en"
    return None


@functools.lru_cache(maxsize=4096)
def _digest_cached(path: str, size: int, mtime_ns: int) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()[:16]


def file_digest(path: Path | str) -> str:
    """Băm nội dung file (sha1, 16 ký tự đầu); cache theo đường dẫn, cỡ và mtime trong tiến trình."""
    st = os.stat(path)
    return _digest_cached(str(Path(path).resolve()), int(st.st_size), int(st.st_mtime_ns))


def estimate_snr_db(path: Path | str) -> float:
    """Ước lượng SNR (dB) của đoạn giọng: năng lượng khung to (90%) so với nền ồn (10% khung nhỏ nhất).
    Đoạn có khoảng lặng sạch giữa các từ cho SNR cao; đoạn ồn liên tục cho SNR thấp. Lặng hẳn trả 0."""
    wav, sr = read_wav(path, mono=True)
    return snr_db_of(wav, sr)


def snr_db_of(wav: np.ndarray, sr: int) -> float:
    """estimate_snr_db trên mảng mono float."""
    frame, hop = max(1, int(sr * FRAME_S)), max(1, int(sr * HOP_S))
    if len(wav) < frame:
        return 0.0
    n = 1 + (len(wav) - frame) // hop
    csum = np.concatenate(([0.0], np.cumsum(np.square(wav, dtype=np.float64))))
    starts = hop * np.arange(n)
    power = np.maximum(csum[starts + frame] - csum[starts], 0.0) / frame
    if float(power.max()) <= 1e-12:
        return 0.0
    signal = float(np.percentile(power, 90))
    noise = float(np.percentile(power, 10))
    if noise <= 1e-12:
        return SNR_CAP_DB
    return float(min(SNR_CAP_DB, 10.0 * np.log10(max(signal, 1e-12) / noise)))


def overlapping_ids(segments: Sequence[Mapping[str, Any]]) -> set[int]:
    """id các câu chồng thời gian với câu khác (flags.overlap tính khi đọc nên job.json có thể không có)."""
    ordered = sorted(segments, key=lambda s: (float(s["start"]), int(s["id"])))
    out: set[int] = set()
    for i, a in enumerate(ordered):
        for b in ordered[i + 1:]:
            if float(b["start"]) >= float(a["end"]) - OVERLAP_EPS:
                break
            out.add(int(a["id"]))
            out.add(int(b["id"]))
    return out


def segment_overlaps(seg: Mapping[str, Any], overlap_ids: set[int] | None = None) -> bool:
    flags = seg.get("flags")
    if isinstance(flags, Mapping) and "overlap" in flags:
        return bool(flags["overlap"])
    return overlap_ids is not None and int(seg["id"]) in overlap_ids


def speaker_ref(job_dir: Path, speaker: Mapping[str, Any], label: str, source_lang: str) -> VoiceRef:
    rel = speaker.get("ref_audio") or jobfile.ref_rel(label)
    try:
        path = jobfile.abs_path(job_dir, str(rel))
    except jobfile.JobFileError as e:
        raise StageError("TTS_FAILED", f"Nhân vật {label}: đường dẫn mẫu giọng không hợp lệ",
                         {"adapter_code": "REF_AUDIO_MISSING", "speaker": label}) from e
    if not path.is_file():
        raise StageError("TTS_FAILED", f"Nhân vật {label} chưa có mẫu giọng ({rel})",
                         {"adapter_code": "REF_AUDIO_MISSING", "speaker": label})
    text = speaker.get("ref_text") if isinstance(speaker.get("ref_text"), str) else ""
    lang = speaker.get("ref_lang") or guess_lang(text) or source_lang
    duration = speaker.get("ref_duration") if isinstance(speaker.get("ref_duration"), (int, float)) else 0.0
    return VoiceRef(wav_path=path, text=text or "", lang=str(lang), duration=float(duration or 0.0))


def _line_meta_path(out: Path) -> Path:
    return out.with_suffix(".json")


def line_ref(job_dir: Path, seg: Mapping[str, Any], speaker: Mapping[str, Any], source_lang: str,
             min_sec: float = MIN_SEC, max_sec: float = MAX_SEC, min_snr_db: float = MIN_SNR_DB, *,
             overlap: bool | None = None, label: str | None = None) -> tuple[VoiceRef, str | None]:
    """Mẫu giọng theo câu của voice_mode clone_per_line: (ref, lý do lùi).

    Câu ngắn hơn min_sec ("too_short"), chồng lời người khác ("overlap") hoặc SNR dưới min_snr_db ("noisy")
    lùi về mẫu của nhân vật (refs/SPK_n.wav kèm ref_text). Ngược lại cắt stems/vocals.wav từ start tới
    min(end, start + max_sec) ra refs/lines/{idx}.wav (mono 24 kHz) và dùng lời gốc của câu làm ref.text.
    File refs/lines/{idx}.wav được dùng lại khi đã có và start, end không đổi (refs/lines/{idx}.json ghi mốc
    đã cắt và SNR đo được)."""
    job_dir = Path(job_dir)
    label = label or str(seg.get("speaker") or "")
    fallback = speaker_ref(job_dir, speaker, label, source_lang)
    start, end = float(seg["start"]), float(seg["end"])
    if end - start < min_sec:
        return fallback, "too_short"
    is_overlap = overlap if overlap is not None else bool((seg.get("flags") or {}).get("overlap"))
    if is_overlap:
        return fallback, "overlap"
    idx = int(seg["id"])
    out = job_dir / jobfile.line_ref_rel(idx)
    meta_path = _line_meta_path(out)
    cut_end = min(end, start + max_sec)
    want = {"start": round(start, 3), "end": round(end, 3), "cut_end": round(cut_end, 3), "sr": LINE_REF_SR}
    meta: dict[str, Any] | None = None
    if out.is_file() and meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            meta = None
        if not isinstance(meta, dict) or any(meta.get(k) != v for k, v in want.items()) \
                or not isinstance(meta.get("snr_db"), (int, float)):
            meta = None
    if meta is None:
        vocals = job_dir / jobfile.VOCALS
        if not vocals.is_file():
            raise StageError("TTS_FAILED", "Thiếu stems/vocals.wav để cắt mẫu giọng theo câu",
                             {"adapter_code": "VOCALS_MISSING", "segment_id": jobfile.seg_id(idx)})
        cut_wav(vocals, out, start, cut_end, sr=LINE_REF_SR, mono=True)
        meta = {**want, "snr_db": round(estimate_snr_db(out), 2)}
        jobfile.atomic_write_text(meta_path, json.dumps(meta, ensure_ascii=False) + "\n")
    if float(meta["snr_db"]) < min_snr_db:
        return fallback, "noisy"
    duration = audio_info(out).duration
    return VoiceRef(wav_path=out, text=str(seg.get("text") or ""), lang=source_lang, duration=duration), None


@dataclass(frozen=True)
class LineRefPolicy:
    """Ngưỡng của clone_per_line (chốt sau khi nghe thử trong GĐ2; mặc định theo mục Giao diện nội bộ)."""

    min_sec: float = MIN_SEC
    max_sec: float = MAX_SEC
    min_snr_db: float = MIN_SNR_DB

    @classmethod
    def from_cfg(cls, stage_cfg: Mapping[str, Any]) -> LineRefPolicy:
        raw = stage_cfg.get("line_ref") or {}
        try:
            return cls(**{k: float(v) for k, v in dict(raw).items()})
        except TypeError as e:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"tts.line_ref: {e}") from e


def _rel_for_hash(job_dir: Path, path: Path, voices_dir: Path | None) -> str:
    try:
        return jobfile.rel_path(job_dir, path)
    except jobfile.JobFileError:
        pass
    if voices_dir is not None:
        try:
            return "voices/" + Path(path).resolve().relative_to(Path(voices_dir).resolve()).as_posix()
        except ValueError:
            pass
    return str(Path(path).resolve())


def require_voice_support(caps: TTSCapabilities, speakers: Mapping[str, Mapping[str, Any]],
                          labels: Sequence[str], adapter_name: str) -> None:
    """clone_per_line cần capabilities.clone_per_line (mục Kiểm thử chung: mms_tts_vie bị từ chối bằng
    INVALID_ADAPTER_PARAMS)."""
    bad = [lab for lab in labels if (speakers.get(lab) or {}).get("voice_mode") == "clone_per_line"
           and not caps.clone_per_line]
    if bad:
        raise AdapterError("INVALID_ADAPTER_PARAMS",
                           f"adapter {adapter_name} không hỗ trợ giọng gốc theo từng câu (clone_per_line)",
                           speakers=bad, adapter=adapter_name)


def choose_ref(job_dir: Path, seg: Mapping[str, Any], speakers: Mapping[str, Mapping[str, Any]],
               caps: TTSCapabilities, adapter_name: str, source_lang: str, voices_dir: Path | None, *,
               policy: LineRefPolicy | None = None, overlap: bool | None = None) -> RefChoice:
    """Mẫu giọng của một câu theo voice_mode của nhân vật và capabilities của adapter."""
    job_dir = Path(job_dir)
    label = str(seg.get("speaker") or "")
    if not caps.clone:   # adapter không clone bỏ qua mẫu, trừ clone_per_line bị từ chối (docs/adr/0192)
        require_voice_support(caps, speakers, [label], adapter_name)
        return RefChoice(ref=None, voice_mode=None)
    speaker = speakers.get(label)
    if not label or not isinstance(speaker, Mapping):
        raise StageError("TTS_FAILED", f"Câu {jobfile.seg_id(int(seg['id']))} chưa có nhân vật",
                         {"adapter_code": "SPEAKER_MISSING", "segment_id": jobfile.seg_id(int(seg["id"]))})
    mode = str(speaker.get("voice_mode") or "clone")
    if mode not in VOICE_MODES:
        raise StageError("TTS_FAILED", f"Nhân vật {label}: chế độ giọng lạ {mode}",
                         {"adapter_code": "INVALID_VOICE_MODE", "speaker": label})
    if mode == "voice":
        voice_id = speaker.get("voice_id")
        if not isinstance(voice_id, str) or not re.fullmatch(r"voice_[0-9a-hjkmnp-tv-z]{8}", voice_id):
            raise StageError("TTS_FAILED", f"Nhân vật {label} chưa có giọng", {
                "adapter_code": "VOICE_MISSING", "speaker": label})
        if voices_dir is None:
            raise StageError("TTS_FAILED", "Thiếu cfg.paths.voices_dir", {"adapter_code": "VOICE_NOT_FOUND"})
        path = Path(voices_dir) / f"{voice_id}.wav"
        if not path.is_file():
            raise StageError("TTS_FAILED", f"Không có file giọng {voice_id}",
                             {"adapter_code": "VOICE_NOT_FOUND", "speaker": label, "voice_id": voice_id})
        text = speaker.get("voice_ref_text") if isinstance(speaker.get("voice_ref_text"), str) else ""
        lang = speaker.get("voice_ref_lang") or guess_lang(text) or "vi"
        ref = VoiceRef(wav_path=path, text=text or "", lang=str(lang))
        return RefChoice(ref=ref, voice_mode=mode, hash_path=f"voices/{voice_id}.wav",
                         digest=file_digest(path), label=label, voice_id=voice_id)
    if mode == "clone_per_line":
        require_voice_support(caps, speakers, [label], adapter_name)
        pol = policy or LineRefPolicy()
        max_sec = min(pol.max_sec, caps.max_ref_seconds) if caps.max_ref_seconds else pol.max_sec
        ref, reason = line_ref(job_dir, seg, speaker, source_lang, pol.min_sec, max_sec, pol.min_snr_db,
                               overlap=overlap, label=label)
        rel = _rel_for_hash(job_dir, ref.wav_path, voices_dir)
        info: dict[str, Any] = {"source": "line", "audio": rel} if reason is None \
            else {"source": "speaker", "fallback": reason}
        spk = speaker_ref(job_dir, speaker, label, source_lang) if reason is None else None
        return RefChoice(ref=ref, voice_mode=mode, hash_path=rel, digest=file_digest(ref.wav_path), info=info,
                         speaker_ref=spk, label=label)
    ref = speaker_ref(job_dir, speaker, label, source_lang)
    return RefChoice(ref=ref, voice_mode=mode, hash_path=_rel_for_hash(job_dir, ref.wav_path, voices_dir),
                     digest=file_digest(ref.wav_path), label=label)


__all__ = [
    "LINE_REF_SR", "MAX_SEC", "MIN_SEC", "MIN_SNR_DB", "VOICE_MODES", "LineRefPolicy", "RefChoice",
    "choose_ref", "estimate_snr_db", "file_digest", "guess_lang", "line_ref", "overlapping_ids",
    "require_voice_support", "segment_overlaps", "snr_db_of", "speaker_ref",
]
