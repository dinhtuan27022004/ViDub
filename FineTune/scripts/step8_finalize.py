#!/usr/bin/env python3
"""Bước 8: chốt manifest train (venv bench hoặc bất kỳ venv có dubcore + numpy).

Phễu lọc, theo thứ tự (mỗi tầng ghi số câu/giờ còn lại vào final/funnel.tsv):
  1. Bước 4 giữ (độ dài, xác suất từ, no_speech, tốc độ, ảo giác, cắt dính)
  2. tiếng Việt: CER PhoWhisper <= max_cer
  3. không lẫn hai người nói: cosine ECAPA nửa đầu/nửa sau >= half_cos_min (câu >= 3 s)
  4. bỏ câu trùng lời trong cùng video (TVC phát loa/khuyến mại lặp lời), giữ câu UTMOS cao nhất
  5. bỏ utmos_drop_frac câu UTMOS thấp nhất, tính theo từng miền
  6. trần giờ mỗi người nói / mỗi nguồn (giữ câu UTMOS cao trước)
  7. mỗi người nói còn >= min_utts_per_speaker câu
Đầu ra final/: manifest.jsonl (mọi miền), manifest_<domain>.jsonl, funnel.tsv, stats.md.
Mỗi dòng: id, audio, text, text_norm (tiếng Việt: prepare_text như lúc train), speaker, duration, lang, domain,
source_id, video_id, orig_start, orig_end, utmos, cer, word_prob.
"""
from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ftcommon as fc  # noqa: E402

PUNCT = re.compile(r"[^\w]", re.U)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.parse_args()
    cfg = fc.load_cfg()
    fz, vc, qc = cfg["finalize"], cfg["verify"], cfg["quality"]
    lg = fc.setup_log("step8_finalize", cfg)
    from dubcore.adapters.tts.indextts import prepare_text

    rows = [r for r in fc.downloaded(cfg) if fc.is_done(cfg, r["video_id"], "quality")]
    stages = ["1_asr", "2_cer", "3_hai_giong", "4_trung_loi", "5_utmos", "6_tran_gio", "7_min_cau"]
    funnel: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0, 0.0])
    raw_h: dict[str, float] = defaultdict(float)

    def count(stage: str, us: list[dict]) -> None:
        for u in us:
            f = funnel[(stage, u["domain"])]
            f[0] += 1
            f[1] += u["dur"] / 3600

    pool: list[dict] = []
    for r in rows:
        vd = fc.vdir(cfg, r["video_id"])
        raw_h[r["domain"]] += float(r["duration_s"] or 0) / 3600
        utts = [u for u in fc.read_jsonl(vd / "utts.jsonl") if u["keep"]]
        count("1_asr", utts)
        cer = {v["id"]: v["cer"] for v in fc.read_jsonl(vd / "verify.jsonl")}
        if r["lang"] == "vi":
            utts = [u for u in utts if cer.get(u["id"], 9.0) <= float(vc["max_cer"])]
        count("2_cer", utts)
        q = {o["id"]: o for o in fc.read_jsonl(vd / "quality.jsonl")}
        utts = [u for u in utts if u["id"] in q]
        for u in utts:
            u.update(utmos=q[u["id"]]["utmos"], spk=q[u["id"]]["spk"], half_cos=q[u["id"]]["half_cos"],
                     cer=cer.get(u["id"]))
        utts = [u for u in utts if u["half_cos"] is None or u["half_cos"] >= float(qc["half_cos_min"])]
        count("3_hai_giong", utts)
        if fz.get("dedupe_text_in_video"):
            best: dict[str, dict] = {}
            for u in utts:
                k = PUNCT.sub("", unicodedata.normalize("NFC", u["text"]).lower())
                if k not in best or u["utmos"] > best[k]["utmos"]:
                    best[k] = u
            utts = list(best.values())
        count("4_trung_loi", utts)
        pool.extend(utts)

    # 5. UTMOS theo miền
    by_dom: dict[str, list[dict]] = defaultdict(list)
    for u in pool:
        by_dom[u["domain"]].append(u)
    thr = {d: float(np.quantile([u["utmos"] for u in us], float(qc["utmos_drop_frac"]))) for d, us in by_dom.items()}
    pool = [u for u in pool if u["utmos"] >= thr[u["domain"]]]
    count("5_utmos", pool)

    # 6. Trần giờ mỗi người nói / mỗi nguồn
    pool.sort(key=lambda u: -u["utmos"])
    spk_h: dict[str, float] = defaultdict(float)
    src_h: dict[str, float] = defaultdict(float)
    kept = []
    for u in pool:
        cap_spk = float(fc.domain_value(fz["max_hours_per_speaker"], u["domain"]))
        cap_src = float((fz.get("max_hours_per_source") or {}).get(u["source_id"], 1e9))
        h = u["dur"] / 3600
        if spk_h[u["spk"]] + h > cap_spk or src_h[u["source_id"]] + h > cap_src:
            continue
        spk_h[u["spk"]] += h
        src_h[u["source_id"]] += h
        kept.append(u)
    count("6_tran_gio", kept)

    # 7. Đủ câu mỗi người nói
    n_spk: dict[str, int] = defaultdict(int)
    for u in kept:
        n_spk[u["spk"]] += 1
    kept = [u for u in kept if n_spk[u["spk"]] >= int(fz["min_utts_per_speaker"])]
    count("7_min_cau", kept)

    kept.sort(key=lambda u: u["id"])
    out_dir = Path(cfg["final_dir"])
    recs = []
    for u in kept:
        recs.append({"id": u["id"], "audio": u["wav"], "text": u["text"],
                     "text_norm": prepare_text(u["text"]) if u["lang"] == "vi" else None,
                     "speaker": u["spk"], "duration": u["dur"], "lang": u["lang"], "domain": u["domain"],
                     "source_id": u["source_id"], "video_id": u["video_id"], "orig_start": u["orig_start"],
                     "orig_end": u["orig_end"], "utmos": u["utmos"], "cer": u["cer"], "word_prob": u["word_prob"]})
    fc.write_jsonl(out_dir / "manifest.jsonl", recs)
    for d in by_dom:
        fc.write_jsonl(out_dir / f"manifest_{d}.jsonl", [x for x in recs if x["domain"] == d])

    doms = list(cfg.get("domain_order") or sorted(by_dom))
    lines = ["stage\t" + "\t".join(f"{d}_n\t{d}_h" for d in doms)]
    for s in stages:
        lines.append(s + "\t" + "\t".join(f"{funnel[(s, d)][0]}\t{funnel[(s, d)][1]:.2f}" for d in doms))
    fc.atomic_write(out_dir / "funnel.tsv", "\n".join(lines) + "\n")

    md = ["# Thống kê dữ liệu sạch (Bước 8)", "",
          "| Miền | Giờ thô (video đã xử lý) | Câu | Giờ sạch | Tỉ lệ giữ | Người nói | Ngưỡng UTMOS |",
          "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for d in doms:
        us = [x for x in recs if x["domain"] == d]
        h = sum(x["duration"] for x in us) / 3600
        md.append(f"| {d} | {raw_h[d]:.1f} | {len(us)} | {h:.1f} | {100 * h / max(raw_h[d], 1e-9):.0f}% | "
                  f"{len({x['speaker'] for x in us})} | {thr.get(d, float('nan')):.2f} |")
    md += ["", "Phễu (câu / giờ) theo tầng lọc: xem funnel.tsv.", ""]
    for s in stages:
        md.append(f"- {s}: " + ", ".join(f"{d} {funnel[(s, d)][0]} câu/{funnel[(s, d)][1]:.1f} h" for d in doms))
    fc.atomic_write(out_dir / "stats.md", "\n".join(md) + "\n")
    lg.info("manifest: %d câu, %.1f giờ -> %s", len(recs), sum(x["duration"] for x in recs) / 3600, out_dir)
    print("\n".join(md))


if __name__ == "__main__":
    main()
