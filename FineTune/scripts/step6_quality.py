#!/usr/bin/env python3
"""Bước 6: chất lượng + người nói (venv bench, GPU).

Với mỗi câu còn ứng viên (Bước 4 giữ; tiếng Việt thêm CER Bước 5 <= max_cer):
  - UTMOS (utmos22_strong, torch.hub tarepan/SpeechMOS v1.2.0 bản đã có trong data/models/torch/hub).
  - ECAPA (speechbrain spkrec-ecapa-voxceleb): embedding cả câu, và cosine giữa nửa đầu và nửa sau (câu >= 3 s)
    để phát hiện câu lẫn hai người nói.
  - Gom cụm người nói trong từng video: agglomerative, cosine, average linkage, ngưỡng spk_threshold.
    Nhãn người nói = <video_id>_s<k>. (Lúc ghép cặp train vẫn lọc thêm cosine CAMPPlus >= 0,5 như đợt 1.)
Đầu ra: work/<video_id>/quality.jsonl {"id","utmos","spk","half_cos"}, emb.npy (float16, cùng thứ tự), quality.done.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ftcommon as fc  # noqa: E402


def candidates(cfg: dict, r: dict) -> list[dict]:
    vd = fc.vdir(cfg, r["video_id"])
    utts = [u for u in fc.read_jsonl(vd / "utts.jsonl") if u["keep"]]
    if r["lang"] == "vi":
        cer = {v["id"]: v["cer"] for v in fc.read_jsonl(vd / "verify.jsonl")}
        utts = [u for u in utts if cer.get(u["id"], 9.0) <= float(cfg["verify"]["max_cer"])]
    return utts


def cluster(emb: np.ndarray, thr: float) -> np.ndarray:
    if len(emb) == 1:
        return np.zeros(1, dtype=int)
    from sklearn.cluster import AgglomerativeClustering

    return AgglomerativeClustering(n_clusters=None, metric="cosine", linkage="average",
                                   distance_threshold=thr).fit_predict(emb)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--domain", action="append")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--video", action="append")
    a = ap.parse_args()
    cfg = fc.load_cfg()
    qc = cfg["quality"]
    lg = fc.setup_log("step6_quality", cfg)
    rows = fc.downloaded(cfg, a.domain)
    if a.video:
        rows = [r for r in rows if r["video_id"] in set(a.video)]
    todo = fc.pending(cfg, rows, "quality", "verify", a.limit)
    lg.info("UTMOS + người nói: %d video chờ", len(todo))
    if not todo:
        return

    import soundfile as sf
    import torch
    import torchaudio.functional as AF
    from speechbrain.inference.speaker import EncoderClassifier

    models = Path(cfg["models"])
    torch.hub.set_dir(str(models / "torch" / "hub"))
    utmos = torch.hub.load(str(models / "torch" / "hub" / "tarepan_SpeechMOS_v1.2.0"), "utmos22_strong",
                           source="local", trust_repo=True).to("cuda").eval()
    ecapa = EncoderClassifier.from_hparams(source=str(models / "spkrec-ecapa-voxceleb"),
                                           savedir=str(models / "spkrec-ecapa-voxceleb"),
                                           run_opts={"device": "cuda"})

    for i, r in enumerate(todo, 1):
        vid = r["video_id"]
        vd = fc.vdir(cfg, vid)
        utts = candidates(cfg, r)
        t0 = time.time()
        out, embs = [], []
        try:
            with torch.inference_mode():
                for u in utts:
                    x, sr = sf.read(u["wav"], dtype="float32")
                    w = AF.resample(torch.from_numpy(x).to("cuda"), sr, 16000)[None]
                    mos = float(utmos(w, 16000).item())
                    e = ecapa.encode_batch(w).squeeze().float()
                    half = None
                    if w.shape[1] >= 3 * 16000:
                        h = w.shape[1] // 2
                        e1 = ecapa.encode_batch(w[:, :h]).squeeze().float()
                        e2 = ecapa.encode_batch(w[:, h:]).squeeze().float()
                        half = round(float(torch.nn.functional.cosine_similarity(e1, e2, dim=0)), 4)
                    embs.append(torch.nn.functional.normalize(e, dim=0).cpu().numpy())
                    out.append({"id": u["id"], "utmos": round(mos, 4), "half_cos": half})
        except Exception as ex:  # noqa: BLE001
            lg.error("%s: LỖI %s", vid, ex)
            torch.cuda.empty_cache()
            continue
        if out:
            E = np.stack(embs)
            labels = cluster(E, float(qc["spk_threshold"]))
            for o, k in zip(out, labels):
                o["spk"] = f"{vid}_s{int(k)}"
            np.save(vd / "emb.npy", E.astype(np.float16))
        fc.write_jsonl(vd / "quality.jsonl", out)
        nspk = len({o["spk"] for o in out}) if out else 0
        mos = float(np.mean([o["utmos"] for o in out])) if out else 0.0
        fc.mark_done(cfg, vid, "quality", {"n": len(out), "n_spk": nspk, "utmos_mean": round(mos, 3),
                                            "wall_s": round(time.time() - t0, 1)})
        lg.info("[%d/%d] %s %s/%s: %d câu, UTMOS TB %.2f, %d người nói, %.0f s", i, len(todo), vid, r["domain"],
                r["source_id"], len(out), mos, nspk, time.time() - t0)


if __name__ == "__main__":
    main()
