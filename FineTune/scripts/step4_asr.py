#!/usr/bin/env python3
"""Bước 4: chép lời + cắt câu (venv speech, GPU): faster-whisper large-v3 (Silero VAD v6 bên trong), mốc theo từ.

Trên work/<video_id>/vocals.flac (audio "nén" của Bước 3):
  1. Whisper theo lô, ép ngôn ngữ của nguồn (vi/en/zh), lấy mốc từng từ và xác suất từ.
  2. Cắt câu theo từ: dấu kết câu, khoảng lặng, ranh giới vùng của Bước 2, trong [min_s, max_s].
     Chỉ cắt ở chỗ có khoảng lặng giữa hai từ (>= min_cut_gap_s) để không cắt cụt âm.
  3. Gắn cờ giữ/bỏ: độ dài, xác suất từ trung bình >= 0,80, no_speech, tốc độ nói, câu ảo giác quen thuộc.
  4. Câu được giữ: cắt WAV 24 kHz mono 16-bit ra segments/<domain>/<source_id>/<video_id>/<utt_id>.wav.
Đầu ra: work/<video_id>/utts.jsonl (mọi câu, kể cả câu bỏ, kèm lý do), asr.done.
"""
from __future__ import annotations

import argparse
import bisect
import json
import re
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ftcommon as fc  # noqa: E402

END_PUNCT = tuple(".?!…。？！")
SOFT_PUNCT = tuple(",;:，、；：")
# Câu Whisper hay bịa ra trên đoạn nhạc/im lặng (học từ phụ đề YouTube).
HALLU = re.compile(r"subscribe|đăng ký kênh|ghiền mì gõ|la la school|cảm ơn các bạn đã (theo dõi|xem)|"
                   r"hẹn gặp lại các bạn|thanks for watching|subtitles? by|amara\.org|字幕|请不吝点赞|订阅|"
                   r"明镜与点点栏目", re.I)
SYL = re.compile(r"[^\W\d_]+", re.U)


class Regions:
    """Đổi mốc "nén" -> mốc gốc, và cho biết một mốc thuộc vùng nào."""

    def __init__(self, reg: dict) -> None:
        self.r = reg["regions"]
        self.c = [x[2] for x in self.r]

    def idx(self, t: float) -> int:
        return max(0, bisect.bisect_right(self.c, t) - 1)

    def orig(self, t: float) -> float:
        s, e, c = self.r[self.idx(t)]
        return round(min(e, s + max(0.0, t - c)), 3)


def rate(text: str, lang: str, dur: float) -> float:
    """Âm tiết/giây (vi, en: số từ chữ; zh: số chữ Hán)."""
    n = sum(1 for ch in text if "一" <= ch <= "鿿") if lang == "zh" else len(SYL.findall(text))
    return n / max(dur, 1e-6)


def split_words(words: list[dict], regs: Regions, ac: dict, min_s: float) -> list[list[dict]]:
    """Gom từ thành câu. Cắt khi: khác vùng Bước 2 hoặc lặng >= hard_pause; hết câu (dấu kết câu) hoặc lặng
    >= split_pause, khi câu đã đủ min_s (hội thoại: lặng thường là đổi lượt người nói). Nếu thêm từ kế làm câu
    quá max_s thì lùi về chỗ lặng dài nhất phía trước (câu trước đủ min_s); không có chỗ lặng nào thì cắt
    cưỡng bức và Bước sau gắn cờ "cắt dính"."""
    max_s, hard, soft = float(ac["max_s"]), float(ac["hard_pause_s"]), float(ac["split_pause_s"])
    min_gap = float(ac["min_cut_gap_s"])
    out: list[list[dict]] = []
    cur: list[dict] = []

    def best_cut(g: list[dict]) -> int:
        best, best_gap = 0, -1.0
        for j in range(1, len(g)):
            gap = g[j]["start"] - g[j - 1]["end"]
            if g[j - 1]["end"] - g[0]["start"] >= min_s and gap >= min_gap and gap > best_gap:
                best, best_gap = j, gap
        return best

    for k, w in enumerate(words):
        if cur and (regs.idx(w["start"]) != regs.idx(cur[-1]["end"] - 1e-3)
                    or w["start"] - cur[-1]["end"] >= hard):
            out.append(cur)
            cur = []
        while cur and w["end"] - cur[0]["start"] > max_s:   # thêm từ này thì quá dài
            j = best_cut(cur)
            if j == 0:
                out.append(cur)
                cur = []
            else:
                out.append(cur[:j])
                cur = cur[j:]
        cur.append(w)
        nxt = words[k + 1] if k + 1 < len(words) else None
        gap = (nxt["start"] - w["end"]) if nxt else 9.0
        dur = w["end"] - cur[0]["start"]
        tok = w["word"].strip()
        if gap < min_gap or dur < min_s:
            continue
        if tok.endswith(END_PUNCT) or gap >= soft:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--domain", action="append")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--max-hours", type=float, help="dừng sau khi xử lý ngần này giờ audio có lời")
    ap.add_argument("--video", action="append")
    a = ap.parse_args()
    cfg = fc.load_cfg()
    ac = cfg["asr"]
    lg = fc.setup_log("step4_asr", cfg)
    rows = fc.downloaded(cfg, a.domain)
    if a.video:
        rows = [r for r in rows if r["video_id"] in set(a.video)]
    todo = fc.pending(cfg, rows, "asr", "sep", a.limit)
    lg.info("ASR: %d video chờ", len(todo))
    if not todo:
        return

    fc.preload_cuda_libs()
    from faster_whisper import BatchedInferencePipeline, WhisperModel
    from faster_whisper.audio import decode_audio

    def new_pipe():
        m = WhisperModel(str(Path(cfg["models"]) / ac["model"]), device="cuda", compute_type=ac["compute_type"])
        return BatchedInferencePipeline(m)

    def transcribe(pipe, audio16, lang: str, bs: int) -> list[dict]:
        segs, _info = pipe.transcribe(audio16, language=lang, task="transcribe", beam_size=int(ac["beam_size"]),
                                      batch_size=bs, word_timestamps=True, vad_filter=True,
                                      initial_prompt=(ac.get("initial_prompt") or {}).get(lang),
                                      vad_parameters={"min_silence_duration_ms": 300})
        words: list[dict] = []
        for s in segs:
            for w in s.words or []:
                words.append({"start": float(w.start), "end": float(w.end), "word": w.word,
                              "p": float(w.probability), "lp": float(s.avg_logprob), "ns": float(s.no_speech_prob)})
        return words

    pipe = new_pipe()
    tot_audio = tot_wall = 0.0
    for i, r in enumerate(todo, 1):
        if a.max_hours and tot_audio / 3600 >= a.max_hours:
            break
        vid, lang, domain = r["video_id"], r["lang"], r["domain"]
        vd = fc.vdir(cfg, vid)
        sep = json.loads((vd / "sep.done").read_text(encoding="utf-8"))
        if sep.get("empty"):
            fc.mark_done(cfg, vid, "asr", {"n_utts": 0, "n_keep": 0})
            continue
        regs = Regions(json.loads((vd / "regions.json").read_text(encoding="utf-8")))
        min_s = float(fc.domain_value(ac["min_s"], domain))
        t0 = time.time()
        audio16 = decode_audio(str(vd / "vocals.flac"), sampling_rate=16000)
        words = None
        bs = int(ac["batch_size"])
        while words is None:
            try:
                words = transcribe(pipe, audio16, lang, bs)
            except Exception as e:  # noqa: BLE001
                if "out of memory" not in str(e).lower() or bs == 1:
                    lg.error("%s: LỖI %s", vid, e)
                    break
                # GPU dùng chung với dịch vụ khác: hết VRAM thì dựng lại model (ngữ cảnh CUDA có thể đã hỏng)
                # và chạy lại với lô nhỏ hơn
                bs = max(1, bs // 2)
                lg.warning("%s: hết VRAM, chạy lại với batch %d", vid, bs)
                del pipe
                import gc
                gc.collect()
                pipe = new_pipe()
        del audio16
        if words is None:
            continue
        utts = []
        seg_dir = Path(cfg["seg_dir"]) / domain / r["source_id"] / vid
        seg_dir.mkdir(parents=True, exist_ok=True)
        cond_len = sf.info(str(vd / "vocals.flac")).duration
        groups = split_words(words, regs, ac, min_s)
        with sf.SoundFile(str(vd / "vocals.flac")) as fin:
            sr = fin.samplerate
            for n, g in enumerate(groups):
                text = "".join(w["word"] for w in g).strip()
                if lang != "zh":
                    text = re.sub(r"\s+", " ", text)
                # Đệm hai đầu: tối đa pad_s và không quá nửa khoảng lặng với từ kế bên
                prev_end = groups[n - 1][-1]["end"] if n > 0 else 0.0
                next_start = groups[n + 1][0]["start"] if n + 1 < len(groups) else cond_len
                pad = float(ac["pad_s"])
                st = max(0.0, g[0]["start"] - min(pad, (g[0]["start"] - prev_end) / 2))
                en = min(cond_len, g[-1]["end"] + min(pad, (next_start - g[-1]["end"]) / 2))
                dur = en - st
                probs = [w["p"] for w in g]
                u = {"id": f"{vid}_{n:05d}", "video_id": vid, "domain": domain, "source_id": r["source_id"],
                     "lang": lang, "text": text, "start": round(st, 3), "end": round(en, 3), "dur": round(dur, 3),
                     "orig_start": regs.orig(st), "orig_end": regs.orig(en),
                     "word_prob": round(float(np.mean(probs)), 4), "min_word_prob": round(min(probs), 4),
                     "avg_logprob": round(min(w["lp"] for w in g), 4), "no_speech": round(max(w["ns"] for w in g), 4),
                     "n_words": len(g), "rate": round(rate(text, lang, g[-1]["end"] - g[0]["start"]), 2),
                     "gap_before": round(g[0]["start"] - prev_end, 3),
                     "gap_after": round(next_start - g[-1]["end"], 3)}
                reason = None
                if not text:
                    reason = "rỗng"
                elif HALLU.search(text):
                    reason = "ảo giác"
                elif dur < min_s:
                    reason = "ngắn"
                elif dur > float(ac["max_s"]) + 2 * pad:
                    reason = "dài"
                elif u["word_prob"] < float(ac["min_word_prob"]):
                    reason = "conf"
                elif u["no_speech"] > float(ac["max_no_speech"]) and u["avg_logprob"] < float(ac["ns_logprob"]):
                    reason = "no_speech"
                elif not (float(ac["min_rate"]) <= u["rate"] <= float(ac["max_rate"])):
                    reason = "tốc độ"
                elif min(u["gap_before"], u["gap_after"]) < float(ac["min_cut_gap_s"]):
                    reason = "cắt dính"
                u["keep"] = reason is None
                u["reason"] = reason
                if u["keep"]:
                    fin.seek(int(round(st * sr)))
                    x = fin.read(int(round(dur * sr)), dtype="int16")
                    wav = seg_dir / f"{u['id']}.wav"
                    sf.write(str(wav), x, sr, subtype="PCM_16")
                    u["wav"] = str(wav)
                utts.append(u)
        fc.write_jsonl(vd / "utts.jsonl", utts)
        wall = time.time() - t0
        cond_s = float(sep.get("cond_s") or cond_len)
        tot_audio += cond_s
        tot_wall += wall
        keep = [u for u in utts if u["keep"]]
        reasons: dict[str, int] = {}
        for u in utts:
            if u["reason"]:
                reasons[u["reason"]] = reasons.get(u["reason"], 0) + 1
        fc.mark_done(cfg, vid, "asr", {"n_utts": len(utts), "n_keep": len(keep),
                                        "keep_s": round(sum(u["dur"] for u in keep), 1), "reasons": reasons,
                                        "wall_s": round(wall, 1)})
        lg.info("[%d/%d] %s %s/%s: %d câu, giữ %d (%.1f/%.1f phút), RTF %.3f; bỏ %s", i, len(todo), vid, domain,
                r["source_id"], len(utts), len(keep), sum(u["dur"] for u in keep) / 60, cond_s / 60,
                wall / max(cond_s, 1), reasons)


if __name__ == "__main__":
    main()
