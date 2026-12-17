"""Phần chung của dubcore.bench: run_id, bộ test (manifest.jsonl kèm sha256), thông tin máy, ghi file."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import secrets
import subprocess
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from dubcore.core.jobfile import atomic_write_text

ID_ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"   # Crockford base32 chữ thường, như id của job
MANIFEST = "manifest.jsonl"
REPO_ROOT = Path(__file__).resolve().parents[3]


class BenchError(Exception):
    """Lỗi người dùng của CLI bench (thông điệp tiếng Việt, thoát mã 2)."""


def new_run_id() -> str:
    return "brun_" + "".join(secrets.choice(ID_ALPHABET) for _ in range(8))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_suite(cfg: Mapping[str, Any], suite: str) -> tuple[str, Path]:
    """--suite là tên loại (diarize) hoặc tên bộ có phiên bản (diar_v1) -> (loại, thư mục bộ test).
    Tên loại đổi sang bộ đang chốt ở bench.suites.<loại>.testset; tên có phiên bản nằm cạnh bộ đó."""
    suites = (cfg.get("bench") or {}).get("suites") or {}
    prefixes = {"diar": "diarize"}
    kind = suite
    if suite not in suites:
        head = suite.rsplit("_v", 1)[0]
        kind = prefixes.get(head, head)
        if kind not in suites or "_v" not in suite:
            raise BenchError(f"không có suite {suite} trong bench.suites của cấu hình")
    testset = Path(str(suites[kind]["testset"]))
    if kind != suite:
        testset = testset.parent / suite
    return kind, testset


def load_testset(testset: Path, verify: bool = True) -> list[dict[str, Any]]:
    """Đọc manifest.jsonl (mỗi dòng một item, files + sha256); verify thì kiểm sha256 từng file."""
    path = Path(testset) / MANIFEST
    if not path.is_file():
        raise BenchError(f"chưa có bộ test: thiếu {path} (dựng bằng scripts/build_diar_testset.py)")
    items = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if verify:
        bad = []
        for it in items:
            for key, rel in it["files"].items():
                f = Path(testset) / rel
                if not f.is_file() or sha256_file(f) != it["sha256"][key]:
                    bad.append(rel)
        if bad:
            raise BenchError(f"bộ test {testset} bị sửa hoặc thiếu file (sha256 không khớp): {bad}")
    return items


def testset_digest(testset: Path) -> str:
    return sha256_file(Path(testset) / MANIFEST)


def git_commit() -> str | None:
    try:
        out = subprocess.run(["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], capture_output=True,
                             text=True, timeout=10, check=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(REPO_ROOT), "status", "--porcelain"], capture_output=True,
                               text=True, timeout=10, check=True).stdout.strip()
        return out + ("+dirty" if dirty else "")
    except (OSError, subprocess.SubprocessError):
        return None


def gpu_info() -> dict[str, Any]:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total,memory.free",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10,
                             check=True).stdout.strip().splitlines()[0]
        name, driver, total, free = (x.strip() for x in out.split(","))
        return {"name": name, "driver": driver, "memory_total_mb": int(total), "memory_free_mb": int(free)}
    except (OSError, subprocess.SubprocessError, IndexError, ValueError):
        return {}


def write_json(path: Path, obj: Any) -> None:
    atomic_write_text(path, json.dumps(obj, ensure_ascii=False, indent=1) + "\n")


def write_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    atomic_write_text(path, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], columns: Sequence[str]) -> None:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(columns), extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow({k: (f"{v:.4f}" if isinstance(v, float) else v) for k, v in r.items()})
    atomic_write_text(path, buf.getvalue())


def env_python(cfg: Mapping[str, Any], venv: str) -> str:
    env = (cfg.get("envs") or {}).get(venv)
    if not env or not Path(str(env["python"])).is_file():
        raise BenchError(f"chưa dựng venv {venv} (scripts/build_envs.sh {venv})")
    return str(env["python"])


def bench_env(config_path: Path | None) -> dict[str, str]:
    env = dict(os.environ)
    if config_path:
        env["DUB_CONFIG"] = str(config_path)
    return env


__all__ = ["BenchError", "MANIFEST", "bench_env", "env_python", "git_commit", "gpu_info", "load_testset",
           "new_run_id", "resolve_suite", "sha256_file", "testset_digest", "write_csv", "write_json",
           "write_jsonl"]
