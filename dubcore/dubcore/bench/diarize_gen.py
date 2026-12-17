"""Lượt gen của suite diarize: chạy trong venv của adapter, nạp model một lần, tách người nói mọi item.

    <venv>/bin/python -m dubcore.bench.diarize_gen --testset DIR --preset NAME --profile gpu12 --out DIR

Đầu vào mỗi item theo khoá `input` của preset: mix (files.mix, tiếng gốc 16 kHz) hoặc vocals (files.vocals,
mặc định, như khâu diarize). Không truyền số người nói (không dùng thông tin tham chiếu).
Ghi {out}/{item}.rttm, {out}/timing.jsonl, {out}/meta.json. Mọi print của thư viện đi stderr.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from dubcore.bench.asr_metrics import rttm_text
from dubcore.bench.common import load_testset, write_json, write_jsonl
from dubcore.core import registry
from dubcore.core.audio_utils import audio_duration
from dubcore.core.interfaces import AdapterError, Stage
from dubcore.core.jobfile import atomic_write_text
from dubcore.core.progress import null_progress

INPUTS = ("mix", "vocals")


def preset_stage(cfg: dict[str, Any], preset: str, profile: str) -> dict[str, Any]:
    """Khối stages.diarize sau profile và preset ("default" = stages.diarize, như mục Bộ metric)."""
    st = registry.resolve_stage(cfg, Stage.DIARIZE, profile, preset=None if preset == "default" else preset)
    inp = st.get("input", "vocals")
    if inp not in INPUTS:
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"input của preset {preset} phải là mix/vocals")
    return st


def _vram() -> dict[str, float | None]:
    torch = sys.modules.get("torch")
    if torch is None or not torch.cuda.is_available():
        return {"vram_peak_mb": None, "vram_reserved_mb": None}
    return {"vram_peak_mb": round(torch.cuda.max_memory_allocated() / 2**20, 1),
            "vram_reserved_mb": round(torch.cuda.max_memory_reserved() / 2**20, 1)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--testset", type=Path, required=True)
    ap.add_argument("--preset", required=True)
    ap.add_argument("--profile", required=True)
    ap.add_argument("--config", type=Path, default=None)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    cfg = registry.load_config(a.config)
    st = preset_stage(cfg, a.preset, a.profile)
    items = load_testset(a.testset, verify=False)    # run đã kiểm sha256 trước khi gọi
    a.out.mkdir(parents=True, exist_ok=True)
    adapter = registry.create_from_config(Stage.DIARIZE, st)
    t0 = time.monotonic()
    adapter.load()
    load_s = time.monotonic() - t0
    timing = []
    try:
        for it in items:
            audio = a.testset / it["files"][st.get("input", "vocals")]
            dur = audio_duration(audio)
            t = time.monotonic()
            turns = adapter.diarize(audio, None, None, null_progress)
            compute_s = time.monotonic() - t
            atomic_write_text(a.out / f"{it['item']}.rttm", rttm_text(it["item"], turns))
            timing.append({"item": it["item"], "audio_s": round(dur, 3), "compute_s": round(compute_s, 3),
                           "rtf": round(compute_s / dur, 4) if dur else None,
                           "n_speakers": len({t.label for t in turns}), "n_turns": len(turns)})
            print(json.dumps({"item": it["item"], "compute_s": round(compute_s, 2)}), file=sys.stderr,
                  flush=True)
        vram = _vram()
    finally:
        adapter.unload()
    write_jsonl(a.out / "timing.jsonl", timing)
    caps = getattr(adapter, "capabilities", None)
    write_json(a.out / "meta.json", {
        "preset": a.preset, "adapter": st["adapter"], "params": st.get("params") or {},
        "input": st.get("input", "vocals"), "profile": a.profile, "load_s": round(load_s, 3), **vram,
        "license": getattr(caps, "license", None), "source": "adapter"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
