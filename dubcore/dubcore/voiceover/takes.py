"""Đọc liền mạch: sinh nhiều lần cho mỗi cụm theo một mẫu nhịp trôi chảy, rồi chọn lần hay nhất.

Vì sao (đo 15/12/2026 trên kịch bản Hola's Taco, 8 câu x 2 seed): checkpoint indextts25_vi bám rất chặt
vector cảm xúc. Mẫu giọng quảng cáo, và nhất là vector vui/ngạc nhiên của cụm khuyến mại, làm model nhấn rời
từng chữ (3,2-3,3 âm tiết/giây, 1,4-1,7 chỗ ngừng sai mỗi câu) rồi phải ép nhanh 1,3-1,5 lần. Lấy cảm xúc từ
một mẫu đọc trôi chảy (flow), không vector, nhiệt độ 0,5: 4,35 âm tiết/giây, 0,3 chỗ ngừng sai. Âm sắc vẫn
theo mẫu giọng.

Hai pha để vừa GPU 12 GB: sinh hết các lần bằng TTS, gỡ TTS, rồi chấm bằng PhoWhisper-large.
Điểm một lần (thấp là tốt): âm tiết sai + ngừng ngắn trong cụm từ + phần giọng tụt + lệch nhịp đích.
Một máy chép dễ bỏ sót lỗi của chính nó (bản chọn chỉ bằng PhoWhisper: Whisper large-v3 nghe sai nhiều hơn bản
cũ, 46 so với 34 trên 493 âm tiết), nên nhận thêm bản chép của máy khác (heard) và lấy trung bình số lỗi.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from dubcore.core.audio_utils import read_wav
from dubcore.core.interfaces import EMOTION_ALPHA_KEY, EMOTION_REF_KEY, GENERATION_KEY, TTSRequest, VoiceRef
from dubcore.voiceover.plan import Chunk
from dubcore.voiceover.render import ChunkResult, _digest, _ffmpeg, pause_map, speech_rate, spoken_syllables


@dataclass(frozen=True)
class TakesConfig:
    ref_wav: Path                       # âm sắc
    flow_wav: Path                      # nhịp và cảm xúc: đoạn đọc liền mạch, sạch nhạc
    takes: int = 8
    seed: int = 1234
    temperatures: tuple[float, ...] = (0.5, 0.5, 0.65, 0.8)
    target_rate: float = 4.4
    micro_gap_s: float = 0.08           # hụt tiếng giữa cụm từ từ mức này nghe ra là ngập ngừng
    gap_weight: float = 8.0             # mỗi giây ngừng sai chỗ
    dip_free: float = 0.25              # phần thời gian giọng tụt quá 20 dB, mức của câu đọc liền
    dip_weight: float = 10.0
    rate_weight: float = 4.0
    tempo_range: tuple[float, float] = (0.94, 1.15)   # chỉnh nhịp nhẹ sau khi chọn; không ép mạnh hơn


# ASR chép từ mượn theo chữ gốc ("combo") khi đọc liền và theo âm ("com bô") khi đọc rời. Không quy về một
# dạng thì lần đọc liền bị tính sai và lần đọc rời được chọn.
_LOANS: tuple[tuple[str, str], ...] = (
    (r"\b(combo|com bo|còm bô|com bồ)\b", "com bô"),
    (r"\b(pepsi|p[eé]p [xs]i)\b", "pép si"),
    (r"\bla ?ta[ck]os?\b", "la ta cốt"), (r"\bhola\b", "hô la"), (r"\bta[ck]os?\b", "ta cốt"),
    (r"\b(meatdeli|mitdeli)\b", "mít đe li"), (r"\bdeli\b", "đe li"), (r"\bbbq\b", "bi bi kiu"),
    (r"\bmembership\b", "mem bơ síp"), (r"\bphotobooth\b", "phô tô bút"), (r"\bvinhomes?\b", "vin hôm"),
)


def sound_syllables(text: str) -> list[str]:
    """Âm tiết để so lời với bản chép: từ mượn về một dạng, chữ đồng âm giọng Bắc về một cách viết (s/x,
    tr/ch, gi/d, y/i). Dấu thanh giữ nguyên: "nha" đọc thành "nhà" là sai."""
    from dubcore.tts.verify import cer_text

    t = cer_text(text)
    for pat, rep in _LOANS:
        t = re.sub(pat, rep, t)
    out: list[str] = []
    for w in t.split():
        w = re.sub(r"^s(?!$)", "x", w)
        w = re.sub(r"^tr", "ch", w)
        w = re.sub(r"^gi(?=[aăâeêoôơuưáàảãạắằẳẵặấầẩẫậéèẻẽẹếềểễệóòỏõọốồổỗộớờởỡợúùủũụứừửữự])", "d", w)
        if len(w) <= 4 and not re.search(r"[aâu][yýỳỷỹỵ]$", w):
            w = w.translate(str.maketrans("yýỳỷỹỵ", "iíìỉĩị"))
        w = w.replace("uỷ", "ủy")
        out.append(w)
    return out


def syllable_errors(text: str, heard: str) -> int:
    a, b = sound_syllables(text), sound_syllables(heard)
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(row[j] + 1, cur[-1] + 1, row[j - 1] + (x != y)))
        row = cur
    return row[-1]


def dip_fraction(path: Path) -> float:
    """Phần thời gian (từ tiếng đầu tới tiếng cuối) giọng tụt quá 20 dB so với đỉnh: cao là đọc rời chữ."""
    x, sr = read_wav(path, mono=True)
    data = np.asarray(x, dtype=np.float64)
    hop = max(1, int(sr * 0.01))
    n = data.size // hop
    if n < 5:
        return 1.0
    db = 20 * np.log10(np.sqrt(np.mean(data[: n * hop].reshape(n, hop) ** 2, axis=1)) + 1e-9)
    top = np.percentile(db, 95)
    idx = np.where(db > top - 35)[0]
    return float(np.mean(db[idx[0]:idx[-1] + 1] < top - 20)) if idx.size else 1.0


def score_take(path: Path, text: str, heard: Sequence[str], target: float,
               cfg: TakesConfig) -> dict[str, Any]:
    """heard: bản chép của từng máy; số lỗi là trung bình các máy."""
    gaps = [g for g in pause_map(path, text, min_gap_s=cfg.micro_gap_s) if not g["punct"]]
    gap_s = sum(g["len"] for g in gaps)
    dips = dip_fraction(path)
    rate = speech_rate(path, spoken_syllables(text))
    per_judge = [syllable_errors(text, h) for h in heard]
    errors = sum(per_judge) / len(per_judge)
    lo, hi = cfg.tempo_range
    off = max(0.0, float(np.log(target / rate / hi)), float(np.log(lo * rate / target)))
    score = (errors + cfg.gap_weight * gap_s + cfg.dip_weight * max(0.0, dips - cfg.dip_free)
             + cfg.rate_weight * off)
    return {"score": round(score, 3), "errors": errors, "errors_by_judge": per_judge,
            "gaps": [(g["after"], g["len"]) for g in gaps],
            "gap_s": round(gap_s, 2), "dips": round(dips, 3), "rate": round(rate, 2), "asr": heard[0].strip()}


def _key(chunk: Chunk, name: str, cfg: TakesConfig) -> str:
    raw = json.dumps([chunk.tts_text, name, _digest(cfg.ref_wav), _digest(cfg.flow_wav), cfg.seed,
                      cfg.temperatures], ensure_ascii=False)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


def synth_takes(adapter: Any, chunks: Sequence[Chunk], cfg: TakesConfig, cache: Path,
                progress: Callable[[int, int, str], None] | None = None) -> list[list[Path]]:
    """Sinh cfg.takes lần cho mỗi cụm ở tốc độ tự nhiên; file đã có trong cache thì dùng lại."""
    cache.mkdir(parents=True, exist_ok=True)
    ref = VoiceRef(wav_path=Path(cfg.ref_wav), lang="vi")
    out: list[list[Path]] = []
    for i, chunk in enumerate(chunks):
        key = _key(chunk, getattr(adapter, "name", type(adapter).__name__), cfg)
        paths = [cache / f"{key}.t{k}.wav" for k in range(cfg.takes)]
        for k, path in enumerate(paths):
            if path.is_file():
                continue
            part = path.with_name(path.stem + ".part.wav")
            adapter.synthesize(TTSRequest(
                text=chunk.tts_text, out_path=part, lang="vi", ref=ref, seed=cfg.seed + 7919 * k,
                extra={EMOTION_REF_KEY: str(cfg.flow_wav), EMOTION_ALPHA_KEY: 1.0,
                       GENERATION_KEY: {"temperature": cfg.temperatures[k % len(cfg.temperatures)]}}))
            part.replace(path)
        out.append(paths)
        if progress:
            progress(i + 1, len(chunks), chunk.tts_text)
    return out


def choose_takes(judge: Any, chunks: Sequence[Chunk], takes: Sequence[Sequence[Path]], cfg: TakesConfig,
                 out_dir: Path, extra_heard: Sequence[Mapping[str, str]] = ()) -> list[ChunkResult]:
    """Chấm mọi lần sinh, lấy lần điểm thấp nhất, chỉnh nhịp nhẹ về đích. Ghi out_dir/NN.wav và takes.json.
    extra_heard: bản chép của các máy khác, mỗi máy một bảng tên file -> lời."""
    from dubcore.tts.verify import JudgeItem

    out_dir.mkdir(parents=True, exist_ok=True)
    results: list[ChunkResult] = []
    report: list[dict[str, Any]] = []
    for i, (chunk, paths) in enumerate(zip(chunks, takes)):
        target = cfg.target_rate * chunk.pace
        heard = judge.transcribe([JudgeItem(p, chunk.tts_text) for p in paths])
        scored = [{"take": p.name, **score_take(p, chunk.tts_text, [h, *(m[p.name] for m in extra_heard)],
                                                target, cfg)} for p, h in zip(paths, heard)]
        k = min(range(len(scored)), key=lambda n: scored[n]["score"])
        best = scored[k]
        lo, hi = cfg.tempo_range
        tempo = min(hi, max(lo, target / best["rate"]))
        wav = out_dir / f"{i + 1:02d}.wav"
        _ffmpeg(["-i", str(paths[k]), "-af", f"atempo={tempo:.4f}", "-ar", "22050", "-ac", "1", str(wav)])
        data, sr = read_wav(wav, mono=True)
        results.append(ChunkResult(
            index=i, text=chunk.text, tts_text=chunk.tts_text, style=chunk.style, wav=str(wav),
            duration=round(data.size / sr, 3), pause_after_ms=chunk.pause_after_ms, attempts=len(paths),
            syllable_errors=round(best["errors"]), syllables=len(sound_syllables(chunk.tts_text)),
            asr_text=best["asr"], pace_reason=chunk.pace_reason, speed=round(tempo, 3),
            rate=round(best["rate"] * tempo, 2), target_rate=round(target, 2)))
        report.append({"index": i + 1, "text": chunk.tts_text, "chosen": k, "takes": scored})
    (out_dir / "takes.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return results


__all__ = ["TakesConfig", "choose_takes", "dip_fraction", "score_take", "sound_syllables", "syllable_errors",
           "synth_takes"]
