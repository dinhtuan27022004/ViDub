"""Đo độ khớp của bản lồng tiếng với bản gốc trên một job đã mix (docs/adr/1015, kế hoạch sửa 24/11/2026).

    python -m dubcore.bench sync --job-dir /data/jobs/job_xxx [--out DIR] [--labels nhan.csv]
    python -m dubcore.bench sync --job-dir /data/jobs/job_xxx --write-label-template nhan.csv

Đọc job.json, stems/vocals.wav, stems/bgm.wav, mix/vi_voice.wav và mix/bgm_ducked.wav (khâu mix để lại), không
ghi gì vào thư mục job. Ghi <out>/sync.json (số tổng) và <out>/sync_segments.csv (từng câu); mặc định
<job>/eval/.

Số tổng:
- coverage: phần thời gian diễn viên có tiếng (stem giọng gốc) mà giọng Việt cũng đang phát (khung 50 ms,
  ngưỡng -42 dBFS); vi_only_ratio: phần thời gian giọng Việt phát lúc diễn viên im.
- early_gt_1s: số câu giọng Việt dứt sớm hơn câu gốc quá 1 giây; end_within_0_3: số câu dứt lệch trong ±0,3 s.
- level_within_2db: số câu có mức giọng Việt trong ±2 dB so với giọng gốc cùng câu (đo có cổng -50 dBFS).
- voice_over_music: trung vị "giọng nổi trên nhạc" (mức giọng trừ mức nhạc nền cùng chỗ) của bản gốc và bản
  lồng tiếng, và độ chênh giữa hai số.
- nonverbal_tts: câu không lời, câu dịch toàn thán từ, hoặc câu có đoạn tiếng cười lẫn trong lời mà vẫn có
  giọng TTS (luật dubcore.translate.nonverbal).
- speaker (khi có --labels): độ đúng người nói theo từ sau khi ghép nhãn dự đoán với nhãn tay (tham lam theo
  số từ trùng), số nhân vật dự đoán và theo nhãn, số câu chứa lời của hai người theo nhãn tay.

File nhãn tay (CSV, UTF-8): segment_id, word_index, start, end, word, speaker. --write-label-template ghi sẵn
mọi từ với người nói hiện tại để người nghe sửa cột speaker (cùng một tên cho cùng một nhân vật).
"""

from __future__ import annotations

import csv
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from dubcore.audio.levels import BLOCK_S, activity, gated_db, read_span
from dubcore.core import jobfile
from dubcore.core.timing import segment_speech_window
from dubcore.translate.nonverbal import has_nonverbal_run, is_nonverbal, vi_keep_allowed

LABEL_FIELDS = ("segment_id", "word_index", "start", "end", "word", "speaker")
LEVEL_MIN_SPEECH_S = 0.5


def _rms_db(x: np.ndarray) -> float | None:
    if x.size == 0:
        return None
    p = float(np.mean(np.square(x.astype(np.float64))))
    return 10.0 * math.log10(p) if p > 1e-12 else None


def _r(v: float | None, n: int = 2) -> float | None:
    return None if v is None or not math.isfinite(v) else round(float(v), n)


def _segments(job: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    segs = [s for s in job.get("segments") or [] if isinstance(s, Mapping)]
    return sorted(segs, key=lambda s: (float(s["start"]), int(s["id"])))


def _has_tts(seg: Mapping[str, Any]) -> bool:
    tts = seg.get("tts")
    return (not seg.get("keep_original") and isinstance(tts, Mapping) and bool(tts.get("audio"))
            and isinstance(seg.get("vi"), str) and bool(seg["vi"].strip()))


def _activity(path: Path) -> np.ndarray:
    import soundfile as sf

    data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    return activity(data, int(sr))


def segment_rows(job: Mapping[str, Any], job_dir: Path) -> list[dict[str, Any]]:
    """Một dòng mỗi câu: mốc, người nói, giọng Việt đặt ở đâu, mức giọng và nhạc của bản gốc và bản lồng."""
    vocals = job_dir / jobfile.VOCALS
    bgm = job_dir / jobfile.BACKGROUND
    vi_voice = job_dir / jobfile.MIX_DIR / "vi_voice.wav"
    ducked = job_dir / jobfile.MIX_DIR / "bgm_ducked.wav"
    rows: list[dict[str, Any]] = []
    for seg in _segments(job):
        onset, offset = segment_speech_window(seg)
        tts = seg.get("tts") if isinstance(seg.get("tts"), Mapping) else {}
        row: dict[str, Any] = {
            "id": int(seg["id"]), "speaker": seg.get("speaker"), "start": float(seg["start"]),
            "end": float(seg["end"]), "speech_s": round(offset - onset, 2),
            "keep_original": bool(seg.get("keep_original")), "has_tts": _has_tts(seg),
            "text": str(seg.get("text") or "")[:60], "vi": str(seg.get("vi") or "")[:80],
            "placed_start": tts.get("placed_start"), "placed_duration": tts.get("placed_duration"),
            "end_error": tts.get("end_error_sec"), "mix_gain_db": tts.get("mix_gain_db"),
            "pieces": len(tts.get("pieces") or []) if isinstance(tts.get("pieces"), list) else 0,
        }
        orig_db = bgm_db = None
        if vocals.is_file():
            x, sr = read_span(vocals, onset, offset)
            orig_db = gated_db(x, sr)
        if bgm.is_file():
            x, sr = read_span(bgm, onset, offset)
            bgm_db = _rms_db(x)
        row["orig_db"], row["bgm_db"] = _r(orig_db), _r(bgm_db)
        vi_db = mix_bgm_db = None
        if row["has_tts"] and vi_voice.is_file():
            a = tts.get("placed_start")
            d = tts.get("placed_duration")
            if isinstance(a, (int, float)) and isinstance(d, (int, float)) and d > 0:
                end = float(a) + float(d)
                if row["pieces"] and isinstance(tts.get("pieces"), list):
                    last = tts["pieces"][-1]
                    if isinstance(last, Mapping) and isinstance(last.get("placed_end"), (int, float)):
                        end = float(last["placed_end"])
                x, sr = read_span(vi_voice, float(a), end)
                vi_db = gated_db(x, sr)
            path = ducked if ducked.is_file() else bgm
            if path.is_file():
                x, sr = read_span(path, onset, offset)
                mix_bgm_db = _rms_db(x)
        row["vi_db"] = _r(vi_db)
        row["level_diff"] = _r(vi_db - orig_db) if vi_db is not None and orig_db is not None else None
        row["vom_orig"] = _r(orig_db - bgm_db) if orig_db is not None and bgm_db is not None else None
        row["vom_dub"] = _r(vi_db - mix_bgm_db) if vi_db is not None and mix_bgm_db is not None else None
        # câu không lời, câu dịch toàn thán từ, hoặc câu có đoạn tiếng cười/tiếng kêu lẫn trong lời mà vẫn
        # đọc bằng TTS (góp ý 24/11: câu không mang nội dung giữ tiếng gốc)
        row["nonverbal_tts"] = row["has_tts"] and (is_nonverbal(seg.get("text"))
                                                    or vi_keep_allowed(seg.get("text"), seg.get("vi"))
                                                    or has_nonverbal_run(seg.get("text")))
        rows.append(row)
    return rows


def overlap_stats(job_dir: Path, job: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Thời gian (giây) có tiếng của giọng gốc, giọng Việt và phần trùng nhau, theo khung 50 ms; với job thì
    thêm coverage_in_segments: chỉ tính tiếng gốc nằm trong các câu thoại (stem giọng còn tiếng thở, tiếng hét,
    tiếng đám đông không thuộc câu nào)."""
    vocals = job_dir / jobfile.VOCALS
    vi_voice = job_dir / jobfile.MIX_DIR / "vi_voice.wav"
    if not vocals.is_file() or not vi_voice.is_file():
        return {}
    ao, av = _activity(vocals), _activity(vi_voice)
    n = min(len(ao), len(av))
    ao, av = ao[:n], av[:n]
    orig_s = float(ao.sum() * BLOCK_S)
    vi_s = float(av.sum() * BLOCK_S)
    both = float((ao & av).sum() * BLOCK_S)
    orig_only = float((ao & ~av).sum() * BLOCK_S)
    vi_only = float((av & ~ao).sum() * BLOCK_S)
    out = {"orig_active_s": round(orig_s, 1), "vi_active_s": round(vi_s, 1), "both_s": round(both, 1),
           "orig_only_s": round(orig_only, 1), "vi_only_s": round(vi_only, 1),
           "coverage": round(both / orig_s, 3) if orig_s else None,
           "vi_only_ratio": round(vi_only / vi_s, 3) if vi_s else None}
    if job is not None:
        inside = np.zeros(n, dtype=bool)
        for seg in _segments(job):
            a, b = int(float(seg["start"]) / BLOCK_S), int(float(seg["end"]) / BLOCK_S) + 1
            inside[max(0, a):min(n, b)] = True
        o_in = float((ao & inside).sum() * BLOCK_S)
        b_in = float((ao & av & inside).sum() * BLOCK_S)
        out["orig_active_in_segments_s"] = round(o_in, 1)
        out["coverage_in_segments"] = round(b_in / o_in, 3) if o_in else None
    return out


def read_labels(path: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    with open(path, encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            try:
                out.append({"segment_id": int(row["segment_id"]), "start": float(row["start"]),
                            "end": float(row["end"]), "speaker": str(row["speaker"]).strip()})
            except (KeyError, TypeError, ValueError):
                continue
    return [r for r in out if r["speaker"] and r["end"] >= r["start"]]


def write_label_template(job: Mapping[str, Any], path: Path) -> int:
    """Ghi mọi từ của job với người nói hiện tại; trả số từ."""
    n = 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(LABEL_FIELDS)
        for seg in _segments(job):
            for i, word in enumerate(seg.get("words") or []):
                if not isinstance(word, Mapping):
                    continue
                w.writerow([int(seg["id"]), i, word.get("start"), word.get("end"), word.get("w"),
                            seg.get("speaker") or ""])
                n += 1
    return n


def _predicted_at(segs: Sequence[Mapping[str, Any]], t: float) -> str | None:
    best: tuple[float, str] | None = None
    for s in segs:
        a, b = float(s["start"]), float(s["end"])
        if a <= t <= b:
            width = b - a
            if best is None or width < best[0]:
                best = (width, str(s.get("speaker") or ""))
    return best[1] if best else None


def speaker_scores(job: Mapping[str, Any], labels: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Độ đúng người nói theo từ: mỗi từ có nhãn tay được so với người nói của câu chứa điểm giữa từ."""
    segs = _segments(job)
    pairs: list[tuple[str, str | None]] = []
    for lab in labels:
        mid = (float(lab["start"]) + float(lab["end"])) / 2.0
        pairs.append((str(lab["speaker"]), _predicted_at(segs, mid)))
    if not pairs:
        return {}
    counts = Counter((t, p) for t, p in pairs if p)
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for (t, p), _n in counts.most_common():
        if p in mapping or t in used:
            continue
        mapping[p] = t
        used.add(t)
    correct = sum(1 for t, p in pairs if p is not None and mapping.get(p) == t)
    by_seg: dict[int, set[str]] = defaultdict(set)
    for lab in labels:
        by_seg[int(lab["segment_id"])].add(str(lab["speaker"]))
    predicted = {str(s.get("speaker")) for s in segs if s.get("speaker")}
    return {"word_accuracy": round(correct / len(pairs), 4), "words": len(pairs),
            "speakers_true": len({t for t, _ in pairs}), "speakers_pred": len(predicted),
            "multi_speaker_segments_true": sum(1 for v in by_seg.values() if len(v) > 1)}


def summarize(rows: Sequence[Mapping[str, Any]], overlap: Mapping[str, Any]) -> dict[str, Any]:
    dubbed = [r for r in rows if r["has_tts"]]
    errors = [float(r["end_error"]) for r in dubbed if isinstance(r.get("end_error"), (int, float))]
    # câu quá ngắn (dưới LEVEL_MIN_SPEECH_S) đo mức giọng gốc không tin được: không tính vào thống kê mức
    diffs = [float(r["level_diff"]) for r in dubbed
             if r.get("level_diff") is not None and float(r["speech_s"]) >= LEVEL_MIN_SPEECH_S]
    vom_o = [float(r["vom_orig"]) for r in dubbed if r.get("vom_orig") is not None]
    vom_d = [float(r["vom_dub"]) for r in dubbed if r.get("vom_dub") is not None]
    med_o = statistics.median(vom_o) if vom_o else None
    med_d = statistics.median(vom_d) if vom_d else None
    return {
        "segments": len(rows), "dubbed": len(dubbed),
        "keep_original": sum(1 for r in rows if r["keep_original"]),
        **dict(overlap),
        "early_gt_1s": sum(1 for e in errors if e < -1.0),
        "end_within_0_3": sum(1 for e in errors if abs(e) <= 0.3),
        "end_error_abs_mean": _r(statistics.fmean(abs(e) for e in errors)) if errors else None,
        "level_within_2db": sum(1 for d in diffs if abs(d) <= 2.0),
        "level_measured": len(diffs),
        "level_diff_std": _r(statistics.pstdev(diffs)) if len(diffs) > 1 else None,
        "voice_over_music_orig": _r(med_o), "voice_over_music_dub": _r(med_d),
        "voice_over_music_delta": _r(med_d - med_o) if med_o is not None and med_d is not None else None,
        "nonverbal_tts": [r["id"] for r in rows if r.get("nonverbal_tts")],
    }


def sync_report(job_dir: Path, labels: Path | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    job_dir = Path(job_dir)
    job = jobfile.load(job_dir)
    rows = segment_rows(job, job_dir)
    summary = summarize(rows, overlap_stats(job_dir, job))
    if labels is not None:
        summary["speaker"] = speaker_scores(job, read_labels(labels))
    summary["job_id"] = job.get("job_id")
    return summary, rows


def write_report(summary: Mapping[str, Any], rows: Sequence[Mapping[str, Any]], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    jobfile.atomic_write_text(out_dir / "sync.json", json.dumps(summary, ensure_ascii=False, indent=2))
    path = out_dir / "sync_segments.csv"
    fields = list(rows[0].keys()) if rows else ["id"]
    part = path.with_name(path.name + ".part")
    with open(part, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow(r)
    part.replace(path)
    return out_dir / "sync.json"


def format_summary(s: Mapping[str, Any]) -> str:
    def pct(v: Any) -> str:
        return f"{100 * float(v):.0f}%" if isinstance(v, (int, float)) else "–"

    lines = [
        f"job {s.get('job_id')}: {s.get('dubbed')} câu lồng tiếng, "
        f"{s.get('keep_original')} câu giữ tiếng gốc",
        f"  trùng tiếng (coverage)       {pct(s.get('coverage'))}   (diễn viên nói mà giọng Việt im "
        f"{s.get('orig_only_s', '–')} s); trong câu thoại {pct(s.get('coverage_in_segments'))}",
        f"  giọng Việt lúc diễn viên im  {pct(s.get('vi_only_ratio'))}   ({s.get('vi_only_s', '–')} s)",
        f"  dứt sớm > 1 s                {s.get('early_gt_1s')}",
        f"  dứt lệch trong ±0,3 s        {s.get('end_within_0_3')}/{s.get('dubbed')}",
        f"  mức trong ±2 dB              {s.get('level_within_2db')}/{s.get('level_measured')}  "
        f"(độ lệch chuẩn {s.get('level_diff_std')} dB)",
        f"  giọng nổi trên nhạc          gốc {s.get('voice_over_music_orig')} dB, lồng "
        f"{s.get('voice_over_music_dub')} dB, chênh {s.get('voice_over_music_delta')} dB",
        f"  câu không lời đọc bằng TTS   {len(s.get('nonverbal_tts') or [])} {s.get('nonverbal_tts') or ''}",
    ]
    sp = s.get("speaker")
    if isinstance(sp, Mapping) and sp:
        lines.append(f"  người nói đúng theo từ       {pct(sp.get('word_accuracy'))} ({sp.get('words')} từ, "
                     f"{sp.get('speakers_pred')} nhân vật dự đoán / {sp.get('speakers_true')} theo nhãn)")
    return "\n".join(lines)


__all__ = ["LABEL_FIELDS", "format_summary", "overlap_stats", "read_labels", "segment_rows", "speaker_scores",
           "summarize", "sync_report", "write_label_template", "write_report"]
