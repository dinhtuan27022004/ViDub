"""Dựng bộ test diarize ($DUB_DATA_DIR/eval/bench/{name}/) cho python -m dubcore.bench --suite diarize.

    source scripts/dev-env.sh
    python scripts/build_diar_testset.py --name diar_v0 --jobs data/eval/diar_v0/asr_jobs.json \
        --ref-dir data/eval/diar_v0/ref --sources data/eval/sources/youtube_v0/manifest.json
    python scripts/build_diar_testset.py --name diar_v1 --jobs ... \
        --ref-dir data/eval/diar_v0/ref_verified ...

--jobs: JSON {item: thư mục job đã chạy extract, separate, asr (chưa diarize)}. Câu của bộ test là câu ASR
nguyên bản, chưa bị khâu diarize tách, để không thiên vị bộ tách người nói nào.
--ref-dir: {item}.json nhãn theo câu (định dạng của trang gán nhãn: segments[].{id, start, end, speaker}).
Nhãn được chuyển sang câu ASR theo thời gian: câu ASR chứa các mảnh khác nhãn thì thành "multi".
ref_status = verified khi mọi file nhãn có "verified": true, ngược lại draft (bench report sẽ cảnh báo).
Bộ test đã có thì không ghi đè (bộ đã chốt không sửa, chỉ ra phiên bản mới), trừ --replace-draft với bộ draft.
Thư mục kết quả: manifest.jsonl (mỗi dòng một item, files + sha256), {item}/mix_16k.wav, vocals.wav,
segments.json, ref.json. Video nguồn chỉ ghi đường dẫn (source.video) cho trang gán nhãn, không chép.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any

from dubcore.bench.common import MANIFEST, sha256_file
from dubcore.core.audio_utils import audio_duration
from dubcore.core.jobfile import atomic_write_text

ASR_KEYS = ("id", "start", "end", "text", "words", "asr_confidence")
SPECIAL = ("multi", "?", "none")
CONF_RANK = {"low": 0, "medium": 1, "high": 2}


def remap_labels(segments: list[dict[str, Any]], labelled: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Nhãn của câu ASR = nhãn các câu đã gán nằm trong nó (chồng quá nửa độ dài câu đã gán)."""
    out = []
    for s in segments:
        a, b = float(s["start"]), float(s["end"])
        hits = [r for r in labelled if min(b, float(r["end"])) - max(a, float(r["start"]))
                > 0.5 * max(1e-3, float(r["end"]) - float(r["start"]))]
        labels = {str(r["speaker"]) for r in hits}
        if not labels:
            spk, conf = "?", "low"
        elif len(labels) == 1:
            spk = labels.pop()
            conf = min((r.get("confidence", "high") for r in hits), key=lambda c: CONF_RANK.get(c, 2))
        else:
            spk, conf = "multi", "high"
        row = {"id": s["id"], "start": s["start"], "end": s["end"], "text": s.get("text", ""), "speaker": spk,
               "confidence": conf}
        notes = [r["note"] for r in hits if r.get("note")]
        if notes:
            row["note"] = "; ".join(notes)
        out.append(row)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", required=True, help="tên bộ có phiên bản, ví dụ diar_v1")
    ap.add_argument("--jobs", type=Path, required=True)
    ap.add_argument("--ref-dir", type=Path, required=True)
    ap.add_argument("--sources", type=Path, default=None,
                    help="manifest.json của video nguồn (ngôn ngữ, tên)")
    ap.add_argument("--out-root", type=Path, default=None, help="mặc định $DUB_DATA_DIR/eval/bench")
    ap.add_argument("--replace-draft", action="store_true", help="ghi đè bộ draft cùng tên")
    a = ap.parse_args()
    data_dir = Path(os.environ.get("DUB_DATA_DIR", "/data"))
    out = (a.out_root or data_dir / "eval" / "bench") / a.name
    if (out / MANIFEST).exists():
        old = [json.loads(x) for x in (out / MANIFEST).read_text(encoding="utf-8").splitlines() if x.strip()]
        if not a.replace_draft or any(it.get("ref_status") == "verified" for it in old):
            sys.exit(f"{out} đã có: bộ test đã chốt không sửa, hãy đặt phiên bản mới")
        shutil.rmtree(out)
    jobs = json.loads(a.jobs.read_text(encoding="utf-8"))
    sources = {}
    if a.sources:
        src = json.loads(a.sources.read_text(encoding="utf-8"))
        sources = {it["id"]: {**it, "video": str((a.sources.parent / it["path"]).resolve())}
                   for it in src["items"]}
    tmp = out.with_name(out.name + ".part")
    shutil.rmtree(tmp, ignore_errors=True)
    lines = []
    for item, jd in sorted(jobs.items()):
        ref_file = a.ref_dir / f"{item}.json"
        if not ref_file.is_file():
            print(f"bỏ qua {item}: chưa có {ref_file}")
            continue
        job_dir = Path(jd)
        job = json.loads((job_dir / "job.json").read_text(encoding="utf-8"))
        segs = [{k: s[k] for k in ASR_KEYS if k in s} for s in job.get("segments") or []]
        if not segs:
            sys.exit(f"{job_dir}: job chưa có câu ASR")
        labelled = json.loads(ref_file.read_text(encoding="utf-8"))
        ref = {"item": item, "verified": bool(labelled.get("verified")),
               "characters": labelled.get("characters", []),
               "segments": remap_labels(segs, labelled["segments"])}
        bad = [s for s in ref["segments"]
               if s["speaker"] not in ref["characters"] and s["speaker"] not in SPECIAL]
        if bad:
            sys.exit(f"{item}: nhãn không có trong characters: {sorted({s['speaker'] for s in bad})}")
        d = tmp / item
        d.mkdir(parents=True)
        shutil.copyfile(job_dir / "audio" / "source_16k.wav", d / "mix_16k.wav")
        shutil.copyfile(job_dir / "stems" / "vocals.wav", d / "vocals.wav")
        atomic_write_text(d / "segments.json", json.dumps(segs, ensure_ascii=False, indent=1) + "\n")
        atomic_write_text(d / "ref.json", json.dumps(ref, ensure_ascii=False, indent=1) + "\n")
        files = {"mix": f"{item}/mix_16k.wav", "vocals": f"{item}/vocals.wav",
                 "segments": f"{item}/segments.json", "ref": f"{item}/ref.json"}
        meta = sources.get(item, {})
        lines.append({"item": item, "lang": job.get("source_lang") or meta.get("source_lang"),
                      "duration": round(audio_duration(d / "mix_16k.wav"), 3), "files": files,
                      "sha256": {k: sha256_file(tmp / v) for k, v in files.items()},
                      "ref_status": "verified" if ref["verified"] else "draft",
                      "n_segments": len(segs), "characters": ref["characters"],
                      "source": {**{k: meta.get(k) for k in ("work", "scene", "video", "sha256")},
                                 "job": str(job_dir)}})
        print(f"{item}: {len(segs)} câu, nhãn {lines[-1]['ref_status']}")
    if not lines:
        sys.exit("không có item nào")
    atomic_write_text(tmp / MANIFEST, "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines))
    atomic_write_text(tmp / "README.md", f"# {a.name}\n\nDựng {time.strftime('%Y-%m-%d %H:%M')} bằng "
                      "scripts/build_diar_testset.py. Phim có bản quyền: chỉ dùng nội bộ, không phân phối.\n")
    os.replace(tmp, out)
    print(f"Bộ test: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
