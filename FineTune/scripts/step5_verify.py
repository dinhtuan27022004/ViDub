#!/usr/bin/env python3
"""Bước 5: đối chiếu chéo bản chép tiếng Việt bằng PhoWhisper-large (transformers fp16; venv speech, GPU).

Với mỗi câu được Bước 4 giữ (chỉ lang=vi): PhoWhisper chép lại, so với bản Whisper large-v3 sau khi cùng chuẩn
hoá (prepare_text của dubcore: số/ngày/ký hiệu thành chữ, chữ thường; bỏ dấu câu và khoảng trắng). CER = khoảng cách
sửa ký tự / số ký tự bản Whisper. Bước 8 bỏ câu có CER > max_cer. Video không phải tiếng Việt: đánh dấu xong, bỏ qua.
Đầu ra: work/<video_id>/verify.jsonl {"id", "pho", "cer"}, verify.done.
"""
from __future__ import annotations

import argparse
import re
import sys
import time
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ftcommon as fc  # noqa: E402

KEEP = re.compile(r"[^\w]|[\d_]", re.U)


def norm(text: str) -> str:
    from dubcore.adapters.tts.indextts import prepare_text

    t = prepare_text(text)                       # số -> chữ, chữ thường, NFC
    return KEEP.sub("", unicodedata.normalize("NFC", t))


def lev(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def cer(ref: str, hyp: str) -> float:
    r, h = norm(ref), norm(hyp)
    if not r:
        return 1.0
    return lev(r, h) / len(r)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--domain", action="append")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--video", action="append")
    a = ap.parse_args()
    cfg = fc.load_cfg()
    vc = cfg["verify"]
    lg = fc.setup_log("step5_verify", cfg)
    rows = fc.downloaded(cfg, a.domain)
    if a.video:
        rows = [r for r in rows if r["video_id"] in set(a.video)]
    todo = fc.pending(cfg, rows, "verify", "asr", a.limit)
    for r in [r for r in todo if r["lang"] != "vi"]:
        fc.mark_done(cfg, r["video_id"], "verify", {"skipped": "không phải tiếng Việt"})
    todo = [r for r in todo if r["lang"] == "vi"]
    lg.info("đối chiếu PhoWhisper: %d video tiếng Việt chờ", len(todo))
    if not todo:
        return

    from dubcore.adapters.judge.phowhisper import PhoWhisperJudge
    from dubcore.tts.verify import JudgeItem

    class GpuJudge(PhoWhisperJudge):
        """Không lui về CPU khi hết VRAM (fp32 trên CPU ăn > 10 GB RAM): chia đôi lô và thử lại trên GPU."""

        def _batch(self, waves):  # type: ignore[override]
            try:
                return self._generate(waves)
            except Exception as e:  # noqa: BLE001
                if "out of memory" not in str(e).lower() or len(waves) == 1:
                    raise
                import torch
                torch.cuda.empty_cache()
                h = len(waves) // 2
                return self._batch(waves[:h]) + self._batch(waves[h:])

    judge = GpuJudge("phowhisper_large", vc["model_path"], device="cuda", batch_size=int(vc["batch_size"]),
                     num_beams=1)
    judge.load()

    def transcribe_batch(paths: list[str]) -> list[str]:
        return judge.transcribe([JudgeItem(wav_path=Path(p), text="") for p in paths])

    try:
        for i, r in enumerate(todo, 1):
            vid = r["video_id"]
            vd = fc.vdir(cfg, vid)
            utts = [u for u in fc.read_jsonl(vd / "utts.jsonl") if u["keep"]]
            t0 = time.time()
            try:
                texts = transcribe_batch([u["wav"] for u in utts])
            except Exception as e:  # noqa: BLE001
                lg.error("%s: LỖI %s", vid, e)
                continue
            out = [{"id": u["id"], "pho": t, "cer": round(cer(u["text"], t), 4)} for u, t in zip(utts, texts)]
            fc.write_jsonl(vd / "verify.jsonl", out)
            ok = sum(1 for o in out if o["cer"] <= float(vc["max_cer"]))
            fc.mark_done(cfg, vid, "verify", {"n": len(out), "n_pass": ok, "wall_s": round(time.time() - t0, 1)})
            lg.info("[%d/%d] %s %s/%s: %d câu, CER <= %.2f: %d (%.0f%%), %.0f s", i, len(todo), vid, r["domain"],
                    r["source_id"], len(out), float(vc["max_cer"]), ok, 100 * ok / max(len(out), 1),
                    time.time() - t0)
    finally:
        judge.unload()


if __name__ == "__main__":
    main()
