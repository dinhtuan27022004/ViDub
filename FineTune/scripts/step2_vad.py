#!/usr/bin/env python3
"""Bước 2: tìm vùng có lời nói trên audio gốc bằng Silero VAD v6 (venv speech, CPU).

Mục đích: các bước sau (tách giọng, ASR) chỉ chạy trên vùng có lời. Phim lồng tiếng chỉ ~60% thời lượng có lời,
nên bỏ phần còn lại tiết kiệm ~40% GPU ở bước tách giọng. Ngưỡng VAD hạ thấp (ưu tiên không sót lời dưới nhạc);
Whisper và bộ lọc sau sẽ bỏ phần thừa.

Đầu ra work/<video_id>/regions.json: {"dur_s", "speech_s", "gap_s", "regions": [[orig_start, orig_end, cond_start]]}
cond_start = vị trí vùng đó trong audio "nén" (các vùng nối liền, cách nhau gap_s giây im lặng).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ftcommon as fc  # noqa: E402

SR = 16000
CHUNK_S = 1800          # đọc 30 phút một lần cho file 10 giờ không tốn RAM


def speech_regions(path: str, vc: dict) -> tuple[list[list[float]], float]:
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    opts = VadOptions(threshold=float(vc["threshold"]), min_silence_duration_ms=int(vc["min_silence_ms"]),
                      speech_pad_ms=int(vc["speech_pad_ms"]), min_speech_duration_ms=int(vc["min_speech_ms"]))
    proc = subprocess.Popen(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", path, "-ac", "1", "-ar", str(SR),
                             "-f", "f32le", "-"], stdout=subprocess.PIPE)
    regs: list[list[float]] = []
    off = 0.0
    assert proc.stdout is not None
    while True:
        raw = proc.stdout.read(CHUNK_S * SR * 4)
        if not raw:
            break
        a = np.frombuffer(raw, np.float32)
        for t in get_speech_timestamps(a, opts):
            regs.append([off + t["start"] / SR, off + t["end"] / SR])
        off += len(a) / SR
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg lỗi khi đọc {path}")
    return regs, off


def merge(regs: list[list[float]], dur: float, pad: float, join_gap: float, min_len: float) -> list[list[float]]:
    out: list[list[float]] = []
    for s, e in sorted(regs):
        s, e = max(0.0, s - pad), min(dur, e + pad)
        if out and s - out[-1][1] <= join_gap:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return [r for r in out if r[1] - r[0] >= min_len]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--domain", action="append")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--max-hours", type=float, help="dừng sau khi xử lý ngần này giờ audio")
    a = ap.parse_args()
    cfg = fc.load_cfg()
    vc = cfg["vad"]
    lg = fc.setup_log("step2_vad", cfg)
    todo = fc.pending(cfg, fc.downloaded(cfg, a.domain), "vad", None, a.limit)
    lg.info("VAD: %d video chờ", len(todo))
    done_h = 0.0
    for i, r in enumerate(todo, 1):
        if a.max_hours and done_h >= a.max_hours:
            break
        vid = r["video_id"]
        try:
            raw, dur = speech_regions(r["path"], vc)
        except Exception as e:  # noqa: BLE001
            lg.error("%s: LỖI %s", vid, e)
            continue
        regs = merge(raw, dur, float(vc["pad_s"]), float(vc["join_gap_s"]), float(vc["min_region_s"]))
        gap = float(vc["cond_gap_s"])
        cond, out = 0.0, []
        for s, e in regs:
            out.append([round(s, 3), round(e, 3), round(cond, 3)])
            cond += (e - s) + gap
        speech = sum(e - s for s, e in regs)
        fc.atomic_write(fc.vdir(cfg, vid) / "regions.json",
                        json.dumps({"dur_s": round(dur, 2), "speech_s": round(speech, 2), "gap_s": gap,
                                    "regions": out}))
        fc.mark_done(cfg, vid, "vad", {"dur_s": dur, "speech_s": speech, "n_regions": len(out)})
        done_h += dur / 3600
        lg.info("[%d/%d] %s %s: %.1f phút, có lời %.0f%% (%d vùng)", i, len(todo), vid, r["domain"], dur / 60,
                100 * speech / max(dur, 1e-6), len(out))


if __name__ == "__main__":
    main()
