#!/usr/bin/env python3
"""Bước 3: tách giọng khỏi nhạc nền/hiệu ứng (venv demucs, GPU), chỉ trên vùng có lời của Bước 2.

opus gốc -> WAV 44,1 kHz stereo (tạm) -> ghép các vùng có lời thành audio "nén" (cách nhau gap_s giây im lặng)
-> BS-RoFormer hoặc htdemucs (adapter separate.* của dubcore, chọn theo miền) -> vocals
-> work/<video_id>/vocals.flac (24 kHz mono 16-bit, chặn đỉnh 0,95). Stem nhạc nền bỏ đi.
Mốc thời gian trên vocals.flac là mốc "nén"; regions.json đổi ngược về mốc gốc.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ftcommon as fc  # noqa: E402

SEP_SR = 44100


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def to_vocals_flac(src: Path, dst: Path, sr: int) -> None:
    tmp = dst.with_name(dst.name + ".part.flac")
    ffmpeg("-i", str(src), "-ac", "1", "-af", "alimiter=limit=0.95:level=disabled",
           "-ar", str(sr), "-sample_fmt", "s16", "-c:a", "flac", str(tmp))
    tmp.replace(dst)


def condense(full: Path, dst: Path, regions: list[list[float]], gap_s: float) -> float:
    """Ghép các vùng [orig_start, orig_end, cond_start] thành một WAV; trả về độ dài (s)."""
    gap = np.zeros((int(round(gap_s * SEP_SR)), 2), dtype=np.int16)
    n = 0
    with sf.SoundFile(str(full)) as fi, sf.SoundFile(str(dst), "w", samplerate=SEP_SR, channels=2,
                                                       subtype="PCM_16") as fo:
        for s, e, c in regions:
            a, b = int(round(s * SEP_SR)), min(int(round(e * SEP_SR)), fi.frames)
            # giữ đúng cond_start đã ghi ở Bước 2 (làm tròn mẫu không được dồn lệch)
            want = int(round(c * SEP_SR))
            if want > n:
                fo.write(np.zeros((want - n, 2), dtype=np.int16))
                n = want
            fi.seek(a)
            x = fi.read(b - a, dtype="int16", always_2d=True)
            if x.shape[1] == 1:
                x = np.repeat(x, 2, axis=1)
            fo.write(x)
            fo.write(gap)
            n += len(x) + len(gap)
    return n / SEP_SR


class Separators:
    """Nạp lười từng loại model; đổi loại thì nhả model cũ để không giữ hai model trên GPU."""

    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.kind: str | None = None
        self.sep = None

    def get(self, kind: str):
        if kind == self.kind:
            return self.sep
        if self.sep is not None:
            self.sep.unload()
        sc, models = self.cfg["separate"], Path(self.cfg["models"])
        if kind == "roformer":
            from dubcore.adapters.separate.roformer import RoformerSeparator
            p = sc["roformer"]
            self.sep = RoformerSeparator(model=p["model"], repo=str(models / "roformer"), device="cuda",
                                         num_overlap=int(p["num_overlap"]), batch_size=int(p["batch_size"]),
                                         fp16=bool(p["fp16"]))
        else:
            from dubcore.adapters.separate.demucs import DemucsSeparator
            p = sc["htdemucs"]
            self.sep = DemucsSeparator(model=p["model"], repo=str(models / "demucs"), two_stems="vocals",
                                       segment=float(p["segment"]), shifts=int(p["shifts"]),
                                       overlap=float(p["overlap"]), device="cuda")
        self.sep.load()
        self.kind = kind
        return self.sep

    def close(self) -> None:
        if self.sep is not None:
            self.sep.unload()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--domain", action="append")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--max-hours", type=float, help="dừng sau khi xử lý ngần này giờ audio có lời")
    ap.add_argument("--video", action="append")
    a = ap.parse_args()
    cfg = fc.load_cfg()
    lg = fc.setup_log("step3_separate", cfg)
    sc = cfg["separate"]
    rows = fc.downloaded(cfg, a.domain)
    if a.video:
        rows = [r for r in rows if r["video_id"] in set(a.video)]
    todo = fc.pending(cfg, rows, "sep", "vad", a.limit)
    # Gom theo model để ít lần nạp lại
    todo.sort(key=lambda r: (fc.domain_value(sc["model_by_domain"], r["domain"]), float(r["duration_s"] or 0)))
    lg.info("tách giọng: %d video chờ", len(todo))
    seps = Separators(cfg)
    tot_audio = tot_wall = 0.0
    try:
        for i, r in enumerate(todo, 1):
            if a.max_hours and tot_audio / 3600 >= a.max_hours:
                break
            vid = r["video_id"]
            kind = fc.domain_value(sc["model_by_domain"], r["domain"])
            reg = json.loads((fc.vdir(cfg, vid) / "regions.json").read_text(encoding="utf-8"))
            out = fc.vdir(cfg, vid) / "vocals.flac"
            tmp = Path(cfg["tmp_dir"]) / vid
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir(parents=True)
            t0 = time.time()
            try:
                if not reg["regions"]:
                    fc.mark_done(cfg, vid, "sep", {"model": kind, "cond_s": 0, "empty": True})
                    continue
                full, cond = tmp / "full.wav", tmp / "cond.wav"
                ffmpeg("-i", r["path"], "-ac", "2", "-ar", str(SEP_SR), "-sample_fmt", "s16", str(full))
                cond_s = condense(full, cond, reg["regions"], float(reg["gap_s"]))
                full.unlink()
                if kind == "none":
                    to_vocals_flac(cond, out, int(sc["out_sr"]))
                else:
                    res = seps.get(kind).separate(cond, tmp / "out", lambda f, m: None)
                    to_vocals_flac(Path(res.vocals), out, int(sc["out_sr"]))
            except Exception as e:  # noqa: BLE001 - một video lỗi không dừng cả bước
                lg.error("%s: LỖI %s", vid, e)
                if "out of memory" in str(e).lower():
                    import torch
                    torch.cuda.empty_cache()
                continue
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            wall = time.time() - t0
            tot_audio += cond_s
            tot_wall += wall
            fc.mark_done(cfg, vid, "sep", {"model": kind, "cond_s": round(cond_s, 2), "wall_s": round(wall, 1),
                                            "rtf": round(wall / cond_s, 4)})
            lg.info("[%d/%d] %s %s/%s %s: %.1f phút có lời trong %.0f s (RTF %.3f; tích luỹ %.3f)", i, len(todo),
                    vid, r["domain"], r["source_id"], kind, cond_s / 60, wall, wall / max(cond_s, 1),
                    tot_wall / max(tot_audio, 1))
    finally:
        seps.close()


if __name__ == "__main__":
    main()
