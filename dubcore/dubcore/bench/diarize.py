"""Suite diarize của dubcore.bench (mục Bộ metric; docs/adr/1001).

run     mỗi preset: tiến trình con dubcore.bench.diarize_gen trong venv của adapter
        -> hyp/{preset}/{item}.rttm. --import-rttm DIR --name KEY: nhận RTTM của hệ thống chưa có adapter
        (model đang thử) để chấm cùng cách.
score   chấm mọi hệ thống trong run: DER thô và DER theo câu (collar 0,5 và 0), độ đúng người nói theo câu,
        purity/coverage, sai số số người nói -> items.jsonl/csv, sentences.jsonl, summary.json/csv,
        system.csv.
report  gộp một hoặc nhiều run cùng bộ test, hiệu so với baseline kèm CI 95% bootstrap ghép cặp theo câu.

"DER theo câu" chấm trên câu sau khi gán người nói bằng chính hàm của khâu diarize (assign_speakers, có tách
câu hai người), là thứ lồng tiếng thực sự dùng; metric chính để chọn là DER theo câu collar 0,5.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from dubcore.audio.diarize import assign_speakers
from dubcore.bench import asr_metrics as M
from dubcore.bench.common import (
    BenchError,
    bench_env,
    env_python,
    git_commit,
    gpu_info,
    load_testset,
    new_run_id,
    testset_digest,
    write_csv,
    write_json,
    write_jsonl,
)
from dubcore.core import registry
from dubcore.core.interfaces import Stage

COLLARS = {"c05": 0.5, "c0": 0.0}
ITEM_COLS = ["system", "item", "lang", "der_sent_c05", "miss_sent_c05", "fa_sent_c05", "conf_sent_c05",
             "der_sent_c0", "der_raw_c05", "miss_raw_c05", "fa_raw_c05", "conf_raw_c05", "der_raw_c0",
             "acc_dur", "acc_cnt", "purity", "coverage", "n_ref", "n_hyp", "abs_dn", "n_sent", "rtf"]
SUMMARY_COLS = ["system", "n_items", "der_sent_c05", "der_sent_c0", "der_raw_c05", "der_raw_c0",
                "conf_sent_c05", "miss_sent_c05", "fa_sent_c05", "acc_dur", "acc_cnt", "purity", "coverage",
                "abs_dn", "n_ok_pct", "rtf", "load_s", "vram_peak_mb", "input", "adapter", "license"]
VRAM_GUARD_MB = 11 * 1024          # guardrail chung của mục Bộ metric: VRAM không vượt 11 GB


# ---- run ----

def run(cfg: Mapping[str, Any], testset: Path, suite: str, presets: Sequence[str], profile: str,
        runs_dir: Path, config_path: Path | None, import_rttm: Path | None = None,
        name: str | None = None, min_gpu_free_mb: int = 0, input_kind: str | None = None,
        license_text: str | None = None) -> Path:
    items = load_testset(testset, verify=True)
    run_id = new_run_id()
    run_dir = runs_dir / run_id
    (run_dir / "logs").mkdir(parents=True)
    manifest = {"run_id": run_id, "suite": suite, "kind": "diarize", "testset": str(testset),
                "testset_sha256": testset_digest(testset), "ref_status": _ref_status(items),
                "items": [it["item"] for it in items], "profile": profile, "git_commit": git_commit(),
                "gpu": gpu_info(), "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "systems": {}}
    if import_rttm is not None:
        if not name:
            raise BenchError("--import-rttm cần --name (khoá hệ thống)")
        manifest["systems"][name] = _import(import_rttm, run_dir / "hyp" / name, items, input_kind,
                                            license_text)
    for preset in presets:
        manifest["systems"][preset] = _gen(cfg, testset, preset, profile, run_dir, config_path,
                                           min_gpu_free_mb)
    write_json(run_dir / "manifest.json", manifest)
    return run_dir


def _ref_status(items: Sequence[Mapping[str, Any]]) -> str:
    states = {str(it.get("ref_status", "draft")) for it in items}
    return "verified" if states == {"verified"} else ("draft" if states == {"draft"} else "mixed")


def _import(src: Path, dst: Path, items: Sequence[Mapping[str, Any]], input_kind: str | None = None,
            license_text: str | None = None) -> dict[str, Any]:
    missing = [it["item"] for it in items if not (src / f"{it['item']}.rttm").is_file()]
    if missing:
        raise BenchError(f"{src} thiếu RTTM cho {missing}")
    dst.mkdir(parents=True)
    for it in items:
        shutil.copyfile(src / f"{it['item']}.rttm", dst / f"{it['item']}.rttm")
    meta: dict[str, Any] = {"source": "import", "imported_from": str(src)}
    if (src / "meta.json").is_file():
        up = json.loads((src / "meta.json").read_text(encoding="utf-8"))
        shutil.copyfile(src / "meta.json", dst / "upstream_meta.json")
        meta.update(_normalize_upstream(up))
    if input_kind:
        meta["input"] = input_kind
    if license_text:
        meta["license"] = license_text
    write_json(dst / "meta.json", meta)
    return meta


def _normalize_upstream(up: Mapping[str, Any]) -> dict[str, Any]:
    """meta.json của script ngoài đặt tên khoá khác nhau: lấy input, load_s, VRAM đỉnh, giấy phép nếu có."""
    out: dict[str, Any] = {}
    inp = up.get("input") or up.get("condition") or (up.get("params") or {}).get("input")
    if inp in ("mix", "voc", "vocals"):
        out["input"] = "vocals" if inp in ("voc", "vocals") else "mix"
    if isinstance(up.get("load_s"), (int, float)):
        out["load_s"] = up["load_s"]
    vram = up.get("vram_peak_mb", up.get("peak_vram_mb"))
    clips = up.get("clips") if isinstance(up.get("clips"), Mapping) else {}
    per_clip = [c.get("peak_vram_mb") for c in clips.values() if isinstance(c, Mapping)
                and isinstance(c.get("peak_vram_mb"), (int, float))]
    if vram is None and per_clip:
        vram = max(per_clip)
    if isinstance(vram, (int, float)):
        out["vram_peak_mb"] = vram
    lic = up.get("license") or up.get("licence")
    if lic:
        out["license"] = lic
    for k in ("model", "revision", "hf_revision", "code_commit", "device"):
        if up.get(k):
            out[k] = up[k]
    return out


def _gen(cfg: Mapping[str, Any], testset: Path, preset: str, profile: str, run_dir: Path,
         config_path: Path | None, min_gpu_free_mb: int) -> dict[str, Any]:
    st = registry.resolve_stage(cfg, Stage.DIARIZE, profile, preset=None if preset == "default" else preset)
    spec = registry.get_spec(Stage.DIARIZE, st["adapter"], st.get("module"))
    python = env_python(cfg, spec.venv)
    if min_gpu_free_mb:
        free = gpu_info().get("memory_free_mb")
        if free is not None and free < min_gpu_free_mb:
            raise BenchError(f"GPU chỉ còn {free} MB trống (< {min_gpu_free_mb}); đợi hoặc chạy profile CPU")
    out = run_dir / "hyp" / preset
    cmd = [python, "-m", "dubcore.bench.diarize_gen", "--testset", str(testset), "--preset", preset,
           "--profile", profile, "--out", str(out)]
    if config_path:
        cmd += ["--config", str(config_path)]
    log = run_dir / "logs" / f"{preset}.log"
    print(f"▶ {preset:<24} {spec.venv:<8}", end="", flush=True)
    t0 = time.monotonic()
    with open(log, "ab") as err:
        proc = subprocess.run(cmd, stdout=err, stderr=err, env=bench_env(config_path), check=False)
    dt = time.monotonic() - t0
    if proc.returncode != 0:
        print(f" LỖI (mã {proc.returncode}, {dt:.1f} s), log: {log}")
        return {"source": "adapter", "failed": True, "returncode": proc.returncode, "log": str(log)}
    print(f" xong {dt:6.1f} s")
    return json.loads((out / "meta.json").read_text(encoding="utf-8"))


# ---- score ----

def score(run_dir: Path) -> list[dict[str, Any]]:
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    testset = Path(manifest["testset"])
    if testset_digest(testset) != manifest["testset_sha256"]:
        raise BenchError(f"bộ test {testset} đã đổi sau khi chạy {run_dir.name}: không chấm lại được")
    items = load_testset(testset, verify=True)
    data = {}
    for it in items:
        ref = json.loads((testset / it["files"]["ref"]).read_text(encoding="utf-8"))
        segs = json.loads((testset / it["files"]["segments"]).read_text(encoding="utf-8"))
        words = {s["id"]: s.get("words") or [] for s in segs}
        data[it["item"]] = (it, ref, segs, M.reference_turns(ref, words),
                            M.segment_turns(M.scored_segments(ref)), M.scoring_regions(ref))
    rows: list[dict[str, Any]] = []
    sentences: list[dict[str, Any]] = []
    for system, meta in manifest["systems"].items():
        if meta.get("failed"):
            continue
        timing = _timing(run_dir / "hyp" / system)
        for item, (it, ref, segs, ref_turns, ref_sent, regions) in data.items():
            hyp_raw = M.read_rttm(run_dir / "hyp" / system / f"{item}.rttm")
            hyp_sent = M.segment_turns(assign_speakers(segs, hyp_raw)) if hyp_raw else []
            row: dict[str, Any] = {"system": system, "item": item, "lang": it.get("lang"),
                                   "rtf": timing.get(item, {}).get("rtf")}
            # DER theo câu: tham chiếu là câu ASR đã gán nhãn (mốc chung của mọi hệ thống, chỉ còn đo phần
            # nhầm người và câu tách sai); DER thô: tham chiếu theo mốc từ, đo cả ranh giới lượt nói.
            for kind, ref_t, hyp in (("sent", ref_sent, hyp_sent), ("raw", ref_turns, hyp_raw)):
                for tag, collar in COLLARS.items():
                    comp = M.der_components(ref_t, hyp, regions, collar)
                    row.update({f"{k}_{kind}_{tag}": v for k, v in comp.items() if k != "ref_s"})
            sc = M.sentence_scores(ref, hyp_sent)
            row.update({k: v for k, v in sc.items() if k != "sentences"})
            rows.append(row)
            sentences.extend({"system": system, "item": item, **s} for s in sc["sentences"])
    write_jsonl(run_dir / "items.jsonl", rows)
    write_csv(run_dir / "items.csv", rows, ITEM_COLS)
    write_jsonl(run_dir / "sentences.jsonl", sentences)
    summary = summarize(rows, manifest)
    write_json(run_dir / "summary.json", summary)
    write_csv(run_dir / "summary.csv", summary, SUMMARY_COLS)
    write_csv(run_dir / "system.csv", summary,
              ["system", "adapter", "input", "load_s", "rtf", "vram_peak_mb"])
    return summary


def _timing(hyp_dir: Path) -> dict[str, dict[str, Any]]:
    f = hyp_dir / "timing.jsonl"
    if not f.is_file():
        return {}
    return {r["item"]: r for r in map(json.loads, f.read_text(encoding="utf-8").splitlines()) if r}


def summarize(rows: Sequence[Mapping[str, Any]], manifest: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Trung bình theo item (mỗi clip một phiếu), sắp theo DER theo câu collar 0,5 tăng dần."""
    by_sys: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for r in rows:
        by_sys[r["system"]].append(r)
    out = []
    for system, rs in by_sys.items():
        meta = manifest["systems"].get(system) or {}
        s: dict[str, Any] = {"system": system, "n_items": len(rs)}
        for k in ("der_sent_c05", "der_sent_c0", "der_raw_c05", "der_raw_c0", "conf_sent_c05",
                  "miss_sent_c05", "fa_sent_c05", "acc_dur", "acc_cnt", "purity", "coverage", "abs_dn"):
            s[k] = float(np.mean([r[k] for r in rs]))
        s["n_ok_pct"] = float(np.mean([r["abs_dn"] == 0 for r in rs]) * 100)
        rtfs = [r["rtf"] for r in rs if r.get("rtf") is not None]
        s["rtf"] = float(np.mean(rtfs)) if rtfs else None
        s["load_s"] = meta.get("load_s")
        s["vram_peak_mb"] = meta.get("vram_peak_mb")
        s["input"] = meta.get("input")
        s["adapter"] = meta.get("adapter", "import")
        s["license"] = meta.get("license")
        out.append(s)
    return sorted(out, key=lambda s: s["der_sent_c05"])


# ---- report ----

def report(run_dirs: Sequence[Path], baseline: str | None, out_path: Path | None) -> str:
    """Bảng so sánh (markdown). Khoá hệ thống trùng tên giữa các run thì thêm tiền tố run_id."""
    manifests = [json.loads((d / "manifest.json").read_text(encoding="utf-8")) for d in run_dirs]
    digests = {m["testset_sha256"] for m in manifests}
    if len(digests) > 1:
        raise BenchError("các run dùng bộ test khác nhau (manifest không khớp): không ghép được")
    summary: list[dict[str, Any]] = []
    sentences: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    names: list[str] = []
    for d, m in zip(run_dirs, manifests):
        if not (d / "summary.json").is_file():
            score(d)
        keys: dict[str, str] = {}
        for s in json.loads((d / "summary.json").read_text(encoding="utf-8")):
            key = s["system"] if s["system"] not in names else f"{m['run_id']}:{s['system']}"
            keys[s["system"]] = key
            names.append(key)
            summary.append({**s, "system": key, "_src": (d, s["system"])})
        for line in (d / "sentences.jsonl").read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if r["system"] in keys:
                sentences[keys[r["system"]]].append(r)
    summary.sort(key=lambda s: s["der_sent_c05"])
    base = baseline if baseline in names else None
    m0 = manifests[0]
    lines = [f"# Bench diarize: {m0['suite']}", "",
             f"Run: {', '.join(m['run_id'] for m in manifests)} · bộ test `{m0['testset']}` "
             f"(sha256 {m0['testset_sha256'][:12]}) · {len(m0['items'])} item · "
             f"git {m0.get('git_commit')}", ""]
    if m0.get("ref_status") != "verified":
        lines += ["> **Cảnh báo:** nhãn tham chiếu của bộ test chưa được người nghe kiểm "
                  f"(ref_status = {m0.get('ref_status')}). Số liệu chỉ để tham khảo, không dùng để chốt.", ""]
    lines += ["Metric chính: DER theo câu, collar 0,5 s (thấp hơn là tốt). Độ đúng theo câu = tỉ lệ "
              "thời lượng câu gán đúng người nói sau khi ghép nhãn 1-1 tối ưu.", "",
              "| hệ thống | đầu vào | DER câu c0.5 | DER câu c0 | DER thô c0.5 | nhầm người | sót | thừa "
              "| đúng theo câu | purity | coverage | \\|ΔN\\| | đúng N % | RTF | VRAM MB | giấy phép |",
              "|" + "---|" * 16]
    for s in summary:
        lines.append(
            f"| {s['system']} | {s.get('input') or '?'} | {s['der_sent_c05']:.3f} | {s['der_sent_c0']:.3f} | "
            f"{s['der_raw_c05']:.3f} | {s['conf_sent_c05']:.3f} | {s['miss_sent_c05']:.3f} | "
            f"{s['fa_sent_c05']:.3f} | "
            f"{s['acc_dur']:.3f} | {s['purity']:.3f} | {s['coverage']:.3f} | {s['abs_dn']:.2f} | "
            f"{s['n_ok_pct']:.0f} | {_fmt(s.get('rtf'), '.4f')} | {_fmt(s.get('vram_peak_mb'), '.0f')} | "
            f"{s.get('license') or '?'} |")
    if base:
        lines += ["", f"## So với baseline `{base}` (độ đúng theo câu, CI 95% bootstrap ghép cặp theo câu, "
                  "10.000 lần)", "",
                  "Độ đúng ở bảng này gộp mọi câu (trọng số thời lượng), khác cột trung bình theo item ở "
                  "bảng trên.", "",
                  "| hệ thống | đúng (gộp) | baseline (gộp) | hiệu | CI 95% | có ý nghĩa | cờ guardrail |",
                  "|---|---|---|---|---|---|---|"]
        ref_s = {(r["item"], r["id"]): r for r in sentences[base]}
        for s in summary:
            if s["system"] == base:
                continue
            pairs = [(r, ref_s[(r["item"], r["id"])]) for r in sentences[s["system"]]
                     if (r["item"], r["id"]) in ref_s]
            bs = M.paired_bootstrap([b["dur"] for _, b in pairs], [a["ok"] for a, _ in pairs],
                                    [b["ok"] for _, b in pairs])
            sig = "có" if bs["lo"] > 0 or bs["hi"] < 0 else "chưa"
            flags = []
            if (s.get("vram_peak_mb") or 0) > VRAM_GUARD_MB:
                flags.append("VRAM > 11 GB")
            w = np.array([b["dur"] for _, b in pairs]) if pairs else np.zeros(1)
            pa = float((w * np.array([a["ok"] for a, _ in pairs])).sum() / w.sum()) if pairs else 0.0
            pb = float((w * np.array([b["ok"] for _, b in pairs])).sum() / w.sum()) if pairs else 0.0
            lines.append(f"| {s['system']} | {pa:.3f} | {pb:.3f} | {bs['diff']:+.3f} | "
                         f"[{bs['lo']:+.3f}, {bs['hi']:+.3f}] | {sig} | "
                         f"{', '.join(flags) or '-'} |")
    lines += ["", "## Theo item (DER theo câu c0.5 · N hệ thống/N tham chiếu)", ""]
    items = m0["items"]
    lines += ["| hệ thống | " + " | ".join(items) + " |", "|" + "---|" * (len(items) + 1)]
    for s in summary:
        d, orig = s["_src"]
        rows_d = map(json.loads, (d / "items.jsonl").read_text(encoding="utf-8").splitlines())
        per = {r["item"]: r for r in rows_d if r["system"] == orig}
        cells = [f"{per[i]['der_sent_c05']:.2f} · {per[i]['n_hyp']}/{per[i]['n_ref']}" if i in per else "-"
                 for i in items]
        lines.append(f"| {s['system']} | " + " | ".join(cells) + " |")
    text = "\n".join(lines) + "\n"
    if out_path:
        from dubcore.core.jobfile import atomic_write_text
        atomic_write_text(out_path, text)
    return text


def _fmt(v: Any, spec: str) -> str:
    return format(v, spec) if isinstance(v, (int, float)) else "-"


__all__ = ["report", "run", "score", "summarize"]
