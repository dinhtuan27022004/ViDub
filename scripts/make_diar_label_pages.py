"""Trang gán nhãn người nói theo câu cho bộ test diarize: {out}/{item}.html, mở thẳng bằng trình duyệt.

    python scripts/make_diar_label_pages.py --testset data/eval/bench/diar_v0 --out data/eval/label/diar_v0
    python scripts/make_diar_label_pages.py --testset ... --out ... --blank    # ô nhãn để trống (không gợi ý)

Mẫu trang ở scripts/diar_label_page.html. Bấm mốc giờ để nghe đúng câu (video nguồn nếu còn, không thì
mix_16k.wav của bộ test); J/K chuyển câu, 1–9 chọn nhân vật. "Tải nhãn" lưu {item}.json (verified: true)
để scripts/build_diar_testset.py --ref-dir dựng bộ mới.
Nhãn đang sửa giữ trong localStorage của trình duyệt.
"""

from __future__ import annotations

import argparse
import html
import json
import os
from pathlib import Path

PAGE = (Path(__file__).with_name("diar_label_page.html")).read_text(encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--testset", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--blank", action="store_true", help="không điền sẵn nhãn nháp (mọi câu là ?)")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    lines = (a.testset / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    items = [json.loads(x) for x in lines if x]
    for it in items:
        ref = json.loads((a.testset / it["files"]["ref"]).read_text(encoding="utf-8"))
        segs = []
        for s in ref["segments"]:
            row = {k: s[k] for k in ("id", "start", "end", "text") if k in s}
            row["speaker"] = "?" if a.blank else s["speaker"]
            row["confidence"] = "high" if a.blank else s.get("confidence", "high")
            if s.get("note") and not a.blank:
                row["note"] = s["note"]
            segs.append(row)
        data = {"testset": a.testset.name, "item": it["item"], "characters": ref.get("characters", []),
                "segments": segs}
        video = (it.get("source") or {}).get("video")
        media, tag = (Path(video), "video") if video and Path(video).is_file() else \
            (a.testset / it["files"]["mix"], "audio")
        src = os.path.relpath(media.resolve(), a.out.resolve())
        source = it.get("source") or {}
        title = f"{it['item']} · {source.get('work') or ''} – {source.get('scene') or ''}"
        hint = ("Mọi câu đang là <i>?</i>: nghe rồi chọn nhân vật." if a.blank else
                "Nhãn nháp do Claude đoán từ lời thoại, chưa nghe kiểm; dấu "
                '<span class="low">● nháp chưa chắc</span> '
                "là câu đoán ít chắc chắn.")
        page = (PAGE.replace("__DATA__", json.dumps(data, ensure_ascii=False))
                .replace("__MEDIA__", html.escape(src)).replace("__TAG__", tag)
                .replace("__TITLE__", html.escape(title)).replace("__CID__", it["item"])
                .replace("__HINT__", hint))
        (a.out / f"{it['item']}.html").write_text(page, encoding="utf-8")
        print(a.out / f"{it['item']}.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
