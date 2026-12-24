"""Phần chung của các bước tiền xử lý (chạy được trong mọi venv: chỉ dùng thư viện chuẩn + yaml)."""
from __future__ import annotations

import csv
import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Iterable, Iterator

import yaml

REPO = Path(__file__).resolve().parents[2]
CFG_PATH = REPO / "FineTune" / "configs" / "preprocess.yaml"


def load_cfg(path: Path | None = None) -> dict[str, Any]:
    cfg = yaml.safe_load((path or CFG_PATH).read_text(encoding="utf-8"))
    for k in ("work_dir", "seg_dir", "final_dir", "tmp_dir"):
        Path(cfg[k]).mkdir(parents=True, exist_ok=True)
    return cfg


def setup_log(name: str, cfg: dict[str, Any]) -> logging.Logger:
    logs = Path(cfg["root"]) / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    lg = logging.getLogger(name)
    lg.setLevel(logging.INFO)
    if not lg.handlers:
        for h in (logging.StreamHandler(sys.stdout), logging.FileHandler(logs / f"{name}.log", encoding="utf-8")):
            h.setFormatter(fmt)
            lg.addHandler(h)
    return lg


def downloaded(cfg: dict[str, Any], domains: Iterable[str] | None = None) -> list[dict[str, str]]:
    """Danh sách video đã tải (manifest/downloaded.tsv của Bước 1), video ngắn trước cho có kết quả sớm."""
    path = Path(cfg["root"]) / "manifest" / "downloaded.tsv"
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    if domains:
        ds = set(domains)
        rows = [r for r in rows if r["domain"] in ds]
    return rows


def vdir(cfg: dict[str, Any], vid: str) -> Path:
    d = Path(cfg["work_dir"]) / vid
    d.mkdir(parents=True, exist_ok=True)
    return d


def is_done(cfg: dict[str, Any], vid: str, stage: str) -> bool:
    return (Path(cfg["work_dir"]) / vid / f"{stage}.done").exists()


def mark_done(cfg: dict[str, Any], vid: str, stage: str, info: dict[str, Any]) -> None:
    info = {**info, "finished": time.strftime("%Y-%m-%d %H:%M:%S")}
    atomic_write(vdir(cfg, vid) / f"{stage}.done", json.dumps(info, ensure_ascii=False))


def atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> int:
    tmp = path.with_name(path.name + ".tmp")
    n = 0
    with tmp.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            n += 1
    os.replace(tmp, path)
    return n


def read_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    if not path.exists():
        return iter(())
    with path.open(encoding="utf-8") as f:
        return iter([json.loads(line) for line in f if line.strip()])


def pending(cfg: dict[str, Any], rows: list[dict[str, str]], stage: str, needs: str | None,
            limit: int | None) -> list[dict[str, str]]:
    """Video chưa có <stage>.done nhưng đã có <needs>.done (bước trước)."""
    out = [r for r in rows if not is_done(cfg, r["video_id"], stage)
           and (needs is None or is_done(cfg, r["video_id"], needs))]
    out.sort(key=lambda r: float(r.get("duration_s") or 0))
    return out[:limit] if limit else out


def preload_cuda_libs() -> None:
    """ctranslate2 (faster-whisper) dlopen libcublas.so.12/libcudnn theo tên; venv có sẵn trong gói nvidia-*
    nhưng không nằm trên LD_LIBRARY_PATH. Nạp trước với RTLD_GLOBAL để dlopen sau tìm thấy theo soname."""
    import ctypes
    import glob
    import site

    for sp in site.getsitepackages():
        for pat in ("nvidia/cublas/lib/libcublasLt.so.*", "nvidia/cublas/lib/libcublas.so.*",
                    "nvidia/cudnn/lib/libcudnn*.so.*"):
            for lib in sorted(glob.glob(f"{sp}/{pat}")):
                try:
                    ctypes.CDLL(lib, mode=ctypes.RTLD_GLOBAL)
                except OSError:
                    pass


def domain_value(table: dict[str, Any] | Any, domain: str) -> Any:
    if isinstance(table, dict):
        return table.get(domain, table.get("default"))
    return table
