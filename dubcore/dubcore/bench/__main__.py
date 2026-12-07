"""python -m dubcore.bench run|score|report --suite <tên> ... (một CLI, mục Bộ metric).

    python -m dubcore.bench sync --job-dir /data/jobs/job_xxx [--labels nhan.csv] [--out DIR]
        đo độ khớp nhịp, mức giọng, nhạc nền và người nói của một job đã mix (dubcore.bench.sync, venv core)

Hiện có suite diarize (docs/adr/1001). Chạy bằng python của venv bench (có pyannote.metrics):
    .venvs/bench/bin/python -m dubcore.bench run --suite diarize --presets default,pyannote_mix \
        --profile gpu12
    .venvs/bench/bin/python -m dubcore.bench run --suite diar_v0 --import-rttm DIR --name nemotron3_mix
    .venvs/bench/bin/python -m dubcore.bench score --suite diarize --run brun_xxxxxxxx
    .venvs/bench/bin/python -m dubcore.bench report --suite diarize --runs brun_a,brun_b --baseline default
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dubcore.bench.common import BenchError, resolve_suite
from dubcore.core.config import load_config

SUITES = {"diarize"}


def _runs_dir(cfg: dict) -> Path:
    return Path(str((cfg.get("bench") or {}).get("runs_dir") or "/data/eval/runs"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m dubcore.bench", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "score", "report"):
        p = sub.add_parser(name)
        p.add_argument("--suite", required=True, help="tên loại (diarize) hoặc bộ có phiên bản (diar_v1)")
        p.add_argument("--config", type=Path, default=None,
                       help="mặc định DUB_CONFIG hoặc configs/pipeline.yaml")
        if name == "run":
            p.add_argument("--presets", default=None,
                           help="danh sách preset, mặc định bench.suites.<loại>.presets")
            p.add_argument("--profile", default=os.environ.get("DUB_PROFILE", "gpu12"))
            p.add_argument("--import-rttm", type=Path, default=None,
                           help="thư mục {item}.rttm của hệ thống chưa có adapter (cần --name)")
            p.add_argument("--name", default=None, help="khoá hệ thống cho --import-rttm")
            p.add_argument("--input", dest="input_kind", choices=("mix", "vocals"), default=None,
                           help="đầu vào của hệ thống nhập từ --import-rttm (ghi vào báo cáo)")
            p.add_argument("--license", dest="license_text", default=None, help="giấy phép của hệ thống nhập")
            p.add_argument("--min-gpu-free-mb", type=int, default=0, help="không chạy khi GPU trống ít hơn")
            p.add_argument("--baseline", default=None, help="hệ thống làm mốc trong report")
        if name == "score":
            p.add_argument("--run", required=True)
        if name == "report":
            p.add_argument("--runs", required=True, help="run_id, phân cách bằng dấu phẩy")
            p.add_argument("--baseline", default=None)
            p.add_argument("--out", type=Path, default=None, help="mặc định <run đầu>/report.md")
    p = sub.add_parser("sync", help="đo độ khớp của một job đã mix (dubcore.bench.sync)")
    p.add_argument("--job-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, default=None, help="mặc định <job-dir>/eval")
    p.add_argument("--labels", type=Path, default=None, help="nhãn tay người nói theo từ (CSV)")
    p.add_argument("--write-label-template", type=Path, default=None,
                   help="ghi CSV mọi từ kèm người nói hiện tại để người nghe sửa, rồi thoát")
    a = ap.parse_args(argv)
    if a.cmd == "sync":
        return _sync(a)
    config_path = a.config or (Path(os.environ["DUB_CONFIG"]) if os.environ.get("DUB_CONFIG") else None)
    cfg = load_config(config_path)
    try:
        kind, testset = resolve_suite(cfg, a.suite)
        if kind not in SUITES:
            raise BenchError(f"suite {kind} chưa được viết trong dubcore.bench (hiện có: {sorted(SUITES)})")
        from dubcore.bench import diarize as suite_mod
        runs_dir = _runs_dir(cfg)
        suite_cfg = cfg["bench"]["suites"][kind]
        if a.cmd == "run":
            presets = [p for p in (a.presets.split(",") if a.presets is not None
                                   else suite_cfg.get("presets") or []) if p]
            if a.import_rttm is not None and a.presets is None:
                presets = []
            run_dir = suite_mod.run(cfg, testset, a.suite, presets, a.profile, runs_dir, config_path,
                                    a.import_rttm, a.name, a.min_gpu_free_mb, a.input_kind, a.license_text)
            suite_mod.score(run_dir)
            baseline = a.baseline or suite_cfg.get("baseline")
            print(suite_mod.report([run_dir], baseline, run_dir / "report.md"))
            print(f"Kết quả: {run_dir}")
        elif a.cmd == "score":
            suite_mod.score(runs_dir / a.run)
            print(f"Đã chấm lại {runs_dir / a.run}")
        else:
            dirs = [runs_dir / r for r in a.runs.split(",") if r]
            out = a.out or dirs[0] / "report.md"
            print(suite_mod.report(dirs, a.baseline or suite_cfg.get("baseline"), out))
    except BenchError as e:
        print(f"Lỗi: {e}", file=sys.stderr)
        return 2
    return 0


def _sync(a: argparse.Namespace) -> int:
    from dubcore.bench import sync
    from dubcore.core import jobfile

    if a.write_label_template is not None:
        n = sync.write_label_template(jobfile.load(a.job_dir), a.write_label_template)
        print(f"Đã ghi {n} từ vào {a.write_label_template}: sửa cột speaker rồi chạy lại với --labels")
        return 0
    summary, rows = sync.sync_report(a.job_dir, a.labels)
    out = sync.write_report(summary, rows, a.out or Path(a.job_dir) / "eval")
    print(sync.format_summary(summary))
    print(f"Kết quả: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
