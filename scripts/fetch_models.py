#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["huggingface-hub>=0.34", "pyyaml>=6.0"]
# ///
"""Tải trước, liên kết và kiểm tra model theo models.lock.yaml (canon mục 18).

Mọi adapter chỉ nhận đường dẫn cục bộ dưới ``$DUB_DATA_DIR/models`` (trong Docker là ``/data/models``) và chạy
với ``HF_HUB_OFFLINE=1``, nên mọi model phải có sẵn trước khi chạy khâu. Script này là nơi duy nhất tải model.

Chế độ:
  (mặc định)   tải các mục còn thiếu từ Hugging Face, URL hoặc GitHub; kiểm sha256 rồi ghi ngược revision,
               danh sách file, kích thước và sha256 vào khoá.
  --link       không tải: tạo symlink tới bản đã có trên máy (cache HF hoặc thư mục cục bộ khai báo ở ``link``
               của từng mục, thêm thư mục bằng ``--link-from``), kiểm file rồi ghi ngược như trên.
  --check      chỉ kiểm: đủ file, đúng kích thước, đúng sha256 (``--quick``: bỏ sha256).

Chọn mục: mặc định các mục ``priority: now``; ``--priority now,later,optional`` hoặc ``--all`` để thêm;
``--only a,b`` chọn theo tên; ``--profile cpu_debug`` lọc theo profile.

Ví dụ:
  python scripts/fetch_models.py --link                 # máy dev: dùng lại model đã có
  python scripts/fetch_models.py --only nllb-200-distilled-600M,mms-tts-vie
  python scripts/fetch_models.py --all                  # máy demo GPU: tải đủ (cần HF_TOKEN cho pyannote)
  python scripts/fetch_models.py --check --all

Token Hugging Face (model gated) lấy theo cách mặc định của huggingface_hub (HF_TOKEN hoặc ``hf auth login``);
script không in, không ghi token ra đâu cả.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.request
import zipfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:  # pragma: no cover - báo rõ cho người chạy
    sys.exit("fetch_models.py cần pyyaml và huggingface_hub: chạy bằng python của một venv adapter "
             "(ví dụ .venvs/bench/bin/python) hoặc 'uv run scripts/fetch_models.py'.")

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOCK = REPO_ROOT / "models.lock.yaml"
HASH_CACHE_NAME = ".fetch_models_hashes.json"
STAGING_NAME = ".staging"
PRIORITIES = ("now", "later", "optional")
LAYOUTS = ("local_dir", "hf_cache", "files", "tree", "symlinks")
SOURCE_TYPES = ("hf", "url", "github_archive", "local")
CHUNK = 8 * 1024 * 1024
SHA256_RE = re.compile(r"[0-9a-f]{64}")
# Thư mục siêu dữ liệu mà huggingface_hub tạo trong local_dir; không tính là file của model.
IGNORED_DIRS = {".cache", ".git", "__pycache__"}

LOCK_HEADER = """\
# models.lock.yaml: danh sách model của ViDub; đích dưới $DUB_DATA_DIR/models (Docker: /data/models).
# Sinh và kiểm bằng scripts/fetch_models.py (tải, --link, --check); script ghi ngược revision, files, sha256.
# Tên thư mục đích theo đúng configs/pipeline.yaml của code khung (docs/adr/0406).
#
# Trường của một mục:
#   name        khoá duy nhất           priority  now | later | optional (mặc định chỉ xử lý now)
#   source      {type: hf, repo, revision} | {type: url} (url ghi ở từng file) |
#               {type: github_archive, repo, ref, commit} | {type: local} (chỉ liên kết, không tải được)
#   target      thư mục/file đích tương đối với models_dir
#   layout      local_dir (file của repo nằm thẳng trong target) | hf_cache (target là thư mục cache HF,
#               repo nằm ở models--org--name) | files (từng file, có src/url riêng) | tree (cây thư mục) |
#               symlinks (target là thư mục thật chỉ chứa các symlink tương đối khai báo ở links)
#   include     mẫu glob chọn file của repo     exclude  mẫu glob bỏ qua
#   links       symlink tạo bên trong target sau khi tải (vd. hf_cache -> ../indextts_aux)
#   link        nơi tìm bản có sẵn cho --link: {hf_cache: <thư mục hub>} hoặc {path: <thư mục/file>}
#   files       [{path, size, sha256, src|url}] do script ghi; sha256 sai thì báo lỗi, không dùng
"""


class FetchError(RuntimeError):
    """Lỗi của một mục model (thiếu nguồn, sai sha256, tải hỏng...)."""


# ----------------------------------------------------------------------------------------------------------
# Khoá model
# ----------------------------------------------------------------------------------------------------------


@dataclass
class FileSpec:
    """Một file của mục model: đường dẫn trong target, nguồn (src trong repo hoặc url) và giá trị kiểm."""

    path: str
    size: int | None = None
    sha256: str | None = None
    src: str | None = None
    url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"path": self.path}
        if self.src and self.src != self.path:
            out["src"] = self.src
        if self.url:
            out["url"] = self.url
        if self.size is not None:
            out["size"] = self.size
        if self.sha256:
            out["sha256"] = self.sha256
        return out


@dataclass
class Entry:
    """Một mục trong models.lock.yaml (giữ nguyên dict gốc để ghi ngược không mất trường)."""

    raw: dict[str, Any]
    files: list[FileSpec] = field(default_factory=list)

    @classmethod
    def from_raw(cls, raw: dict[str, Any]) -> Entry:
        for key in ("name", "source", "target", "layout", "priority"):
            if key not in raw:
                raise FetchError(f"mục {raw.get('name', '?')}: thiếu trường {key}")
        if raw["layout"] not in LAYOUTS:
            raise FetchError(f"mục {raw['name']}: layout '{raw['layout']}' không hợp lệ")
        if raw["priority"] not in PRIORITIES:
            raise FetchError(f"mục {raw['name']}: priority '{raw['priority']}' không hợp lệ")
        if raw["source"].get("type") not in SOURCE_TYPES:
            raise FetchError(f"mục {raw['name']}: source.type '{raw['source'].get('type')}' không hợp lệ")
        files: list[FileSpec] = []
        for f in raw.get("files") or []:
            if not isinstance(f, dict) or not isinstance(f.get("path"), str):
                raise FetchError(f"mục {raw['name']}: mỗi phần tử files cần path dạng chuỗi")
            digest = f.get("sha256")
            if digest is not None and not (isinstance(digest, str) and SHA256_RE.fullmatch(digest)):
                raise FetchError(f"mục {raw['name']}: sha256 của {f['path']} phải là chuỗi 64 ký tự hex "
                                 "(đặt trong nháy nếu toàn chữ số)")
            size = f.get("size")
            if size is not None and (not isinstance(size, int) or size < 0):
                raise FetchError(f"mục {raw['name']}: size của {f['path']} phải là số nguyên không âm")
            files.append(FileSpec(**f))
        return cls(raw=raw, files=files)

    @property
    def name(self) -> str:
        return str(self.raw["name"])

    @property
    def layout(self) -> str:
        return str(self.raw["layout"])

    @property
    def source(self) -> dict[str, Any]:
        return dict(self.raw["source"])

    @property
    def source_type(self) -> str:
        return str(self.raw["source"]["type"])

    @property
    def target(self) -> str:
        return str(self.raw["target"])

    @property
    def priority(self) -> str:
        return str(self.raw["priority"])

    @property
    def profiles(self) -> list[str]:
        return list(self.raw.get("profiles") or [])

    @property
    def include(self) -> list[str]:
        return list(self.raw.get("include") or [])

    @property
    def exclude(self) -> list[str]:
        return list(self.raw.get("exclude") or [])

    @property
    def links(self) -> list[dict[str, str]]:
        return list(self.raw.get("links") or [])

    @property
    def link_candidates(self) -> list[dict[str, str]]:
        return list(self.raw.get("link") or [])

    def repo_folder(self) -> str:
        """Tên thư mục của repo trong cache HF: models--org--name."""
        src = self.source
        kind = src.get("repo_type", "model")
        prefix = {"model": "models", "dataset": "datasets", "space": "spaces"}[kind]
        return f"{prefix}--" + str(src["repo"]).replace("/", "--")

    def file_root(self, models_dir: Path) -> Path:
        """Thư mục chứa các file (path) của mục."""
        target = models_dir / self.target
        if self.layout == "hf_cache":
            return target / self.repo_folder() / "snapshots" / str(self.source["revision"])
        return target

    def selected(self, rel: str) -> bool:
        """File rel của repo có thuộc mục không (theo include/exclude)."""
        parts = rel.split("/")
        if any(p in IGNORED_DIRS for p in parts[:-1]):
            return False
        if self.include and not any(fnmatch.fnmatchcase(rel, pat) for pat in self.include):
            return False
        return not any(fnmatch.fnmatchcase(rel, pat) for pat in self.exclude)

    def update_files(self, files: list[FileSpec]) -> bool:
        """Ghi danh sách file mới; trả True nếu khác bản cũ (cần ghi ngược khoá)."""
        files = sorted(files, key=lambda f: f.path)
        new = [f.to_dict() for f in files]
        old = [f.to_dict() for f in sorted(self.files, key=lambda f: f.path)]
        total = sum(f.size or 0 for f in files)
        changed = new != old or self.raw.get("size_bytes") != total
        self.files = files
        self.raw["files"] = new
        self.raw["size_bytes"] = total
        return changed


def load_lock(path: Path) -> tuple[dict[str, Any], list[Entry]]:
    """Đọc models.lock.yaml, kiểm trường bắt buộc và tên không trùng."""
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    if data.get("version") != 1:
        raise FetchError(f"{path}: chỉ hỗ trợ version 1")
    entries = [Entry.from_raw(raw) for raw in data.get("models") or []]
    seen: set[str] = set()
    for entry in entries:
        if entry.name in seen:
            raise FetchError(f"{path}: trùng tên mục {entry.name}")
        seen.add(entry.name)
    return data, entries


class _FlowList(list):  # noqa: FURB189 - lớp đánh dấu để YAML in dạng [a, b]
    pass


class _FlowDict(dict):  # noqa: FURB189 - lớp đánh dấu để YAML in dạng {a: b}
    pass


class _LockDumper(yaml.SafeDumper):
    pass


def _represent_flow_list(dumper: yaml.SafeDumper, data: list[Any]) -> yaml.Node:
    return dumper.represent_sequence("tag:yaml.org,2002:seq", data, flow_style=True)


def _represent_flow_dict(dumper: yaml.SafeDumper, data: dict[str, Any]) -> yaml.Node:
    return dumper.represent_mapping("tag:yaml.org,2002:map", data.items(), flow_style=True)


_LockDumper.add_representer(_FlowList, _represent_flow_list)
_LockDumper.add_representer(_FlowDict, _represent_flow_dict)

ENTRY_KEY_ORDER = ("name", "description", "priority", "profiles", "used_by", "env", "source", "target",
                   "layout", "include", "exclude", "links", "license", "gated", "link", "notes", "size_bytes",
                   "files")


def _styled_entry(raw: dict[str, Any]) -> dict[str, Any]:
    """Sắp khoá theo thứ tự cố định và chọn kiểu in gọn cho các giá trị nhỏ."""
    keys = [k for k in ENTRY_KEY_ORDER if k in raw] + sorted(k for k in raw if k not in ENTRY_KEY_ORDER)
    out: dict[str, Any] = {}
    for key in keys:
        value = raw[key]
        if key in ("profiles", "used_by", "include", "exclude") and isinstance(value, list):
            value = _FlowList(value)
        elif key == "source" and isinstance(value, dict):
            value = _FlowDict(value)
        elif key in ("links", "link", "files") and isinstance(value, list):
            value = [_FlowDict(v) if isinstance(v, dict) else v for v in value]
        out[key] = value
    return out


def dump_lock(path: Path, data: dict[str, Any], entries: list[Entry]) -> None:
    """Ghi khoá nguyên tử (.part rồi os.replace), giữ thứ tự mục và thứ tự khoá cố định."""
    doc = {k: v for k, v in data.items() if k != "models"}
    doc["models"] = [_styled_entry(e.raw) for e in entries]
    body = yaml.dump(doc, Dumper=_LockDumper, sort_keys=False, allow_unicode=True, width=4096,
                     default_flow_style=False)
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(LOCK_HEADER + body, encoding="utf-8")
    os.replace(tmp, path)


# ----------------------------------------------------------------------------------------------------------
# Băm file (có cache theo kích thước + mtime để --check lần sau nhanh)
# ----------------------------------------------------------------------------------------------------------


class HashCache:
    """Cache sha256 theo đường dẫn thật, kích thước và mtime_ns (models_dir/.fetch_models_hashes.json)."""

    def __init__(self, path: Path, enabled: bool = True) -> None:
        self.path = path
        self.enabled = enabled
        self.data: dict[str, dict[str, Any]] = {}
        self.dirty = False
        if enabled and path.is_file():
            try:
                self.data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.data = {}

    def sha256(self, file: Path) -> str:
        real = file.resolve()
        st = real.stat()
        key = str(real)
        hit = self.data.get(key)
        if self.enabled and hit and hit.get("size") == st.st_size and hit.get("mtime_ns") == st.st_mtime_ns:
            return str(hit["sha256"])
        digest = sha256_file(real)
        self.data[key] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": digest}
        self.dirty = True
        return digest

    def save(self) -> None:
        if not self.dirty:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".part")
        tmp.write_text(json.dumps(self.data, indent=1, sort_keys=True), encoding="utf-8")
        os.replace(tmp, self.path)
        self.dirty = False


def sha256_file(path: Path) -> str:
    """sha256 của file, đọc theo khối 8 MB; in tiến độ với file lớn."""
    h = hashlib.sha256()
    size = path.stat().st_size
    done = 0
    last = time.monotonic()
    with path.open("rb") as fh:
        while chunk := fh.read(CHUNK):
            h.update(chunk)
            done += len(chunk)
            now = time.monotonic()
            if size > 512 * 1024 * 1024 and now - last > 10:
                log(f"    băm {path.name}: {done / size:.0%}")
                last = now
    return h.hexdigest()


# ----------------------------------------------------------------------------------------------------------
# Tiện ích chung
# ----------------------------------------------------------------------------------------------------------


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def human(n: int | None) -> str:
    if n is None:
        return "?"
    size = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{n} B"


def expand(p: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(p)))


def iter_files(root: Path) -> Iterator[str]:
    """Liệt kê file (theo cả symlink) dưới root, đường dẫn tương đối dạng posix, bỏ thư mục siêu dữ liệu."""
    for dirpath, dirnames, filenames in os.walk(root, followlinks=True):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
        rel_dir = Path(dirpath).relative_to(root)
        for name in sorted(filenames):
            rel = (rel_dir / name).as_posix()
            yield rel[2:] if rel.startswith("./") else rel


def make_symlink(link: Path, dest: Path, force: bool) -> bool:
    """Tạo symlink link -> dest (đường dẫn tuyệt đối). Trả True nếu đã tạo hoặc đã đúng."""
    if link.is_symlink():
        if Path(os.readlink(link)) == dest:
            return True
        if not force:
            raise FetchError(f"{link} đang trỏ tới {os.readlink(link)}, không phải {dest} "
                             "(dùng --force để đổi)")
        link.unlink()
    elif link.exists():
        return False
    link.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(dest, link)
    return True


def resolves_inside(path: Path, root: Path) -> bool:
    """path (sau khi giải symlink) có nằm trong root không: chỉ ghi vào chỗ thuộc models_dir."""
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


# ----------------------------------------------------------------------------------------------------------
# Kiểm file
# ----------------------------------------------------------------------------------------------------------


@dataclass
class Report:
    name: str
    status: str
    detail: str = ""


def verify_entry(entry: Entry, models_dir: Path, hashes: HashCache, quick: bool) -> list[str]:
    """Kiểm mọi file của mục; trả danh sách lỗi (rỗng là đạt). Không sửa gì."""
    problems: list[str] = []
    if not entry.files:
        return ["khoá chưa có danh sách files (chạy tải hoặc --link để ghi)"]
    root = entry.file_root(models_dir)
    for spec in entry.files:
        f = root / spec.path
        if not f.exists():
            problems.append(f"thiếu {spec.path}" + (" (symlink hỏng)" if f.is_symlink() else ""))
            continue
        size = f.stat().st_size
        if spec.size is not None and size != spec.size:
            problems.append(f"{spec.path}: kích thước {size} khác khoá {spec.size}")
            continue
        if not quick and spec.sha256:
            digest = hashes.sha256(f)
            if digest != spec.sha256:
                problems.append(f"{spec.path}: sha256 {digest[:12]}… khác khoá {spec.sha256[:12]}…")
    for item in entry.links:
        p = models_dir / entry.target / item["path"]
        if not p.exists():
            problems.append(f"thiếu liên kết {item['path']} -> {item['to']}")
    return problems


def record_files(entry: Entry, models_dir: Path, hashes: HashCache, quick: bool,
                 expected: dict[str, FileSpec] | None = None) -> bool:
    """Đối chiếu file thực có với khoá rồi ghi danh sách mới (path, size, sha256).

    Khoá đã có sha256 thì phải khớp, khác thì báo lỗi. Khoá chưa có file nào thì nhận mọi file thuộc
    include/exclude của mục. Trả True nếu khoá đổi."""
    root = entry.file_root(models_dir)
    known = {f.path: f for f in entry.files}
    if expected:
        for path, spec in expected.items():
            known.setdefault(path, spec)
    if known:
        paths = sorted(known)
    else:
        if not root.is_dir():
            raise FetchError(f"không thấy {root}")
        paths = [p for p in iter_files(root) if entry.selected(p)]
        if not paths:
            raise FetchError(f"{root} không có file nào khớp include {entry.include}")
    out: list[FileSpec] = []
    for rel in paths:
        f = root / rel
        if not f.is_file():
            raise FetchError(f"thiếu {rel} trong {root}")
        old = known.get(rel)
        size = f.stat().st_size
        if old and old.size is not None and old.size != size:
            raise FetchError(f"{rel}: kích thước {size} khác khoá {old.size}")
        digest = old.sha256 if (old and old.sha256 and quick) else None
        if digest is None and not quick:
            digest = hashes.sha256(f)
            if old and old.sha256 and old.sha256 != digest:
                raise FetchError(f"{rel}: sha256 {digest} khác khoá {old.sha256}")
        out.append(FileSpec(path=rel, size=size, sha256=digest or (old.sha256 if old else None),
                            src=old.src if old else None, url=old.url if old else None))
    return entry.update_files(out)


def apply_links(entry: Entry, models_dir: Path) -> None:
    """Tạo các symlink khai báo ở links bên trong target (chỉ khi target là thư mục thật của models_dir)."""
    target = models_dir / entry.target
    for item in entry.links:
        link = target / item["path"]
        if link.exists() or link.is_symlink():
            continue
        if target.is_symlink() or not resolves_inside(target, models_dir):
            raise FetchError(f"{target} là liên kết ra ngoài models_dir nhưng thiếu {item['path']}; "
                             "không ghi vào thư mục ngoài")
        if link.is_file():
            link.unlink()
        link.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(item["to"], link)


# ----------------------------------------------------------------------------------------------------------
# Chế độ --link
# ----------------------------------------------------------------------------------------------------------


def _hf_snapshot(cache_root: Path, entry: Entry) -> Path | None:
    """Thư mục snapshot của đúng revision trong một cache HF (nếu có)."""
    rev = entry.source.get("revision")
    if not rev:
        return None
    snap = cache_root / entry.repo_folder() / "snapshots" / str(rev)
    return snap if snap.is_dir() else None


def _candidate_roots(entry: Entry, extra: list[Path]) -> list[tuple[str, Path]]:
    cands: list[tuple[str, Path]] = []
    for c in entry.link_candidates:
        if "hf_cache" in c:
            cands.append(("hf_cache", expand(c["hf_cache"])))
        elif "path" in c:
            cands.append(("path", expand(c["path"])))
    if entry.source_type == "hf":
        default_hub = expand(os.environ.get("DUB_LINK_HF_CACHE", "~/.cache/huggingface/hub"))
        cands.append(("hf_cache", default_hub))
    for p in extra:
        cands.append(("hf_cache" if p.name == "hub" or (p / "models--").parent == p else "path", p))
    seen: set[tuple[str, str]] = set()
    uniq: list[tuple[str, Path]] = []
    for kind, p in cands:
        key = (kind, str(p))
        if key not in seen:
            seen.add(key)
            uniq.append((kind, p))
    return uniq


def _missing_in(root: Path, entry: Entry, rel_paths: Iterable[str]) -> list[str]:
    return [p for p in rel_paths if not (root / p).is_file()]


def _required_paths(entry: Entry, root: Path) -> list[str]:
    """Các file mục cần: theo khoá nếu có, nếu chưa có thì theo include trên nguồn."""
    if entry.files:
        return [f.path for f in entry.files]
    found = [p for p in iter_files(root) if entry.selected(p)] if root.is_dir() else []
    return found


def link_entry(entry: Entry, models_dir: Path, extra: list[Path], force: bool) -> str:
    """Tạo symlink cho mục từ bản có sẵn trên máy. Trả mô tả nguồn đã dùng; FetchError nếu không có."""
    target = models_dir / entry.target
    tried: list[str] = []
    for kind, cand in _candidate_roots(entry, extra):
        if not cand.exists():
            tried.append(f"{cand} (không có)")
            continue
        if entry.layout in ("local_dir", "tree"):
            src = _hf_snapshot(cand, entry) if kind == "hf_cache" else cand
            if src is None or not src.is_dir():
                tried.append(f"{cand} (không có snapshot {entry.source.get('revision', '')[:12]})")
                continue
            need = _required_paths(entry, src)
            missing = _missing_in(src, entry, need) if need else ["<không có file nào khớp include>"]
            if missing:
                tried.append(f"{src} (thiếu {', '.join(missing[:3])}{'…' if len(missing) > 3 else ''})")
                continue
            if target.exists() and not target.is_symlink():
                return f"{target} đã là thư mục thật (giữ nguyên)"
            make_symlink(target, src, force)
            return str(src)
        if entry.layout == "hf_cache":
            if kind != "hf_cache":
                tried.append(f"{cand} (layout hf_cache chỉ nhận cache HF)")
                continue
            snap = _hf_snapshot(cand, entry)
            if snap is None:
                tried.append(f"{cand} (không có snapshot {str(entry.source.get('revision', ''))[:12]})")
                continue
            need = _required_paths(entry, snap)
            missing = _missing_in(snap, entry, need) if need else ["<không có file nào khớp include>"]
            if missing:
                tried.append(f"{snap} (thiếu {', '.join(missing[:3])})")
                continue
            # Dựng thư mục repo riêng: refs/main = revision của khoá, snapshot là symlink tới cache ngoài.
            repo_dir = target / entry.repo_folder()
            own_snap = repo_dir / "snapshots" / str(entry.source["revision"])
            if own_snap.exists() and not own_snap.is_symlink():
                return f"{own_snap} đã là thư mục thật (giữ nguyên)"
            make_symlink(own_snap, snap, force)
            write_ref(repo_dir, str(entry.source["revision"]))
            return str(snap)
        if entry.layout == "files":
            linked: list[tuple[Path, Path]] = []
            missing_files: list[str] = []
            for spec in entry.files or []:
                found = _find_file(kind, cand, entry, spec)
                if found is None:
                    missing_files.append(spec.path)
                else:
                    linked.append((target / spec.path, found))
            if not entry.files:
                tried.append(f"{cand} (khoá chưa liệt kê files)")
                continue
            if missing_files:
                tried.append(f"{cand} (thiếu {', '.join(missing_files[:3])})")
                continue
            for link, dest in linked:
                if link.exists() and not link.is_symlink():
                    continue
                make_symlink(link, dest, force)
            return str(cand)
    if not tried:
        raise FetchError("mục không khai báo nơi tìm bản cục bộ (link); dùng chế độ tải")
    raise FetchError("không có bản cục bộ dùng được: " + "; ".join(tried))


def _find_file(kind: str, cand: Path, entry: Entry, spec: FileSpec) -> Path | None:
    names = [spec.path, spec.src or spec.path, Path(spec.path).name]
    if kind == "hf_cache":
        snap = _hf_snapshot(cand, entry) if entry.source_type == "hf" else None
        roots = [snap] if snap else []
    elif cand.is_file():
        return cand if cand.name == Path(spec.path).name else None
    else:
        roots = [cand]
    for root in roots:
        for n in names:
            p = root / n
            if p.is_file():
                return p
    return None


def write_ref(repo_dir: Path, revision: str) -> None:
    """Ghi refs/main = revision để from_pretrained(..., local_files_only=True) chọn đúng snapshot."""
    ref = repo_dir / "refs" / "main"
    ref.parent.mkdir(parents=True, exist_ok=True)
    if ref.is_file() and ref.read_text().strip() == revision:
        return
    tmp = ref.with_name("main.part")
    tmp.write_text(revision)
    os.replace(tmp, ref)


# ----------------------------------------------------------------------------------------------------------
# Chế độ tải
# ----------------------------------------------------------------------------------------------------------


def remove_bad_files(entry: Entry, models_dir: Path, hashes: HashCache) -> list[str]:
    """Xoá file thật (trong models_dir) sai kích thước hoặc sha256 so với khoá để chế độ tải lấy lại.

    Không đụng file đi qua symlink ra ngoài models_dir (bản liên kết bằng --link): báo lỗi thay vì xoá."""
    removed: list[str] = []
    root = entry.file_root(models_dir)
    for spec in entry.files:
        f = root / spec.path
        if not f.is_file():
            continue
        bad = (spec.size is not None and f.stat().st_size != spec.size) or \
            (spec.sha256 is not None and hashes.sha256(f) != spec.sha256)
        if not bad:
            continue
        if not resolves_inside(f, models_dir):
            raise FetchError(f"{spec.path} sai nhưng là liên kết ra ngoài models_dir ({f.resolve()}); "
                             "xoá liên kết rồi tải lại")
        real = f.resolve()
        real.unlink()
        if f.is_symlink():
            f.unlink()
        # local_dir của huggingface_hub nhớ trạng thái file trong .cache/huggingface/download/<path>.metadata.
        meta = models_dir / entry.target / ".cache" / "huggingface" / "download" / f"{spec.path}.metadata"
        meta.unlink(missing_ok=True)
        removed.append(spec.path)
    return removed


def _hf_api() -> Any:
    if os.environ.get("HF_HUB_OFFLINE", "0") not in ("", "0", "false", "False"):
        raise FetchError("HF_HUB_OFFLINE đang bật: bỏ biến này khi chạy fetch_models.py")
    from huggingface_hub import HfApi

    return HfApi()


def hf_expected_files(entry: Entry) -> dict[str, FileSpec]:
    """Danh sách file (kèm sha256 LFS) của revision trên Hugging Face, lọc theo include/exclude."""
    api = _hf_api()
    src = entry.source
    info = api.model_info(src["repo"], revision=src.get("revision"), files_metadata=True) \
        if src.get("repo_type", "model") == "model" else \
        api.dataset_info(src["repo"], revision=src.get("revision"), files_metadata=True)
    if src.get("revision") != info.sha:
        log(f"  {entry.name}: ghim revision {info.sha}")
        entry.raw["source"]["revision"] = info.sha
    out: dict[str, FileSpec] = {}
    for s in info.siblings or []:
        if entry.selected(s.rfilename):
            out[s.rfilename] = FileSpec(path=s.rfilename, size=s.size,
                                        sha256=s.lfs.sha256 if s.lfs else None)
    return out


def _check_gated(entry: Entry) -> None:
    if not entry.raw.get("gated"):
        return
    from huggingface_hub import get_token

    if not get_token():
        raise FetchError(f"{entry.source['repo']} là model gated: chấp nhận điều kiện trên Hugging Face rồi "
                         "đặt HF_TOKEN hoặc chạy 'hf auth login' trước khi tải")


def download_hf(entry: Entry, models_dir: Path, force: bool) -> dict[str, FileSpec]:
    """Tải repo HF theo layout local_dir hoặc hf_cache; trả danh sách file kỳ vọng để đối chiếu."""
    from huggingface_hub import snapshot_download

    _hf_api()  # báo rõ khi HF_HUB_OFFLINE đang bật
    _check_gated(entry)
    pinned = bool(re.fullmatch(r"[0-9a-f]{40}", str(entry.source.get("revision") or "")))
    if entry.files and pinned:
        expected = {f.path: f for f in entry.files}
    else:
        # revision là nhánh/tag (hoặc khoá chưa có files): hỏi Hugging Face để ghim commit và lấy sha256 LFS.
        fresh = hf_expected_files(entry)
        expected = {**fresh, **{f.path: f for f in entry.files}} if entry.files else fresh
    if not expected:
        raise FetchError(f"repo {entry.source['repo']} không có file nào khớp include {entry.include}")
    if not entry.source.get("revision"):
        raise FetchError("thiếu revision")
    patterns = [_glob_escape(p) for p in expected]
    target = models_dir / entry.target
    src = entry.source
    if entry.layout == "local_dir":
        if target.is_symlink():
            raise FetchError(f"{target} là symlink (tạo bởi --link); xoá nó trước nếu muốn tải bản riêng")
        target.mkdir(parents=True, exist_ok=True)
        snapshot_download(repo_id=src["repo"], repo_type=src.get("repo_type", "model"),
                          revision=src["revision"], allow_patterns=patterns, local_dir=str(target),
                          force_download=force)
        apply_links(entry, models_dir)
    elif entry.layout == "hf_cache":
        target.mkdir(parents=True, exist_ok=True)
        snapshot_download(repo_id=src["repo"], repo_type=src.get("repo_type", "model"),
                          revision=src["revision"], allow_patterns=patterns, cache_dir=str(target),
                          force_download=force)
        write_ref(target / entry.repo_folder(), str(src["revision"]))
    else:
        raise FetchError(f"layout {entry.layout} không dùng với nguồn hf ở mức repo")
    return expected


def _glob_escape(path: str) -> str:
    return "".join(f"[{c}]" if c in "*?[" else c for c in path)


def download_files(entry: Entry, models_dir: Path, force: bool) -> dict[str, FileSpec]:
    """Tải từng file (src trong repo HF, hoặc url) vào target/path, qua file .part rồi os.replace."""
    if not entry.files:
        raise FetchError("layout files cần danh sách files trong khoá")
    target = models_dir / entry.target
    staging = models_dir / STAGING_NAME
    staging.mkdir(parents=True, exist_ok=True)
    if entry.source_type == "hf":
        _hf_api()
        _check_gated(entry)
    for spec in entry.files:
        dest = target / spec.path
        if not force and dest.is_file() and (spec.size is None or dest.stat().st_size == spec.size):
            continue
        if dest.is_symlink():
            dest.unlink()
        dest.parent.mkdir(parents=True, exist_ok=True)
        if entry.source_type == "hf":
            from huggingface_hub import hf_hub_download

            with tempfile.TemporaryDirectory(dir=staging) as tmpdir:
                got = Path(hf_hub_download(repo_id=entry.source["repo"], filename=spec.src or spec.path,
                                           revision=entry.source["revision"], local_dir=tmpdir))
                part = dest.with_name(dest.name + ".part")
                shutil.move(str(got), part)
                os.replace(part, dest)
        elif spec.url:
            fetch_url(spec.url, dest, spec.sha256)
        else:
            raise FetchError(f"{spec.path}: thiếu url")
        log(f"    đã tải {spec.path} ({human(dest.stat().st_size)})")
    return {f.path: f for f in entry.files}


def fetch_url(url: str, dest: Path, sha256: str | None) -> None:
    """Tải URL về dest.part (băm trong lúc tải), kiểm sha256 nếu khoá có, rồi os.replace."""
    part = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "vidub-fetch-models/1"})
    h = hashlib.sha256()
    with urllib.request.urlopen(req, timeout=60) as resp, part.open("wb") as out:  # noqa: S310 - URL lấy từ khoá
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        last = time.monotonic()
        while chunk := resp.read(CHUNK):
            out.write(chunk)
            h.update(chunk)
            done += len(chunk)
            if total and time.monotonic() - last > 10:
                log(f"    {dest.name}: {done / total:.0%}")
                last = time.monotonic()
    digest = h.hexdigest()
    if sha256 and digest != sha256:
        part.unlink(missing_ok=True)
        raise FetchError(f"{url}: sha256 {digest} khác khoá {sha256}")
    os.replace(part, dest)


def download_github_archive(entry: Entry, models_dir: Path) -> None:
    """Tải mã nguồn GitHub theo commit (zip), bỏ thư mục gốc của zip, đặt vào target (layout tree)."""
    src = entry.source
    commit = src.get("commit")
    if not commit:
        raise FetchError("github_archive cần commit")
    target = models_dir / entry.target
    staging = models_dir / STAGING_NAME
    staging.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=staging) as tmpdir:
        tmp = Path(tmpdir)
        zpath = tmp / "src.zip"
        fetch_url(f"https://codeload.github.com/{src['repo']}/zip/{commit}", zpath, None)
        out = tmp / "tree"
        with zipfile.ZipFile(zpath) as zf:
            for info in zf.infolist():
                parts = Path(info.filename).parts
                if len(parts) < 2 or info.is_dir():
                    continue
                rel = Path(*parts[1:])
                if rel.is_absolute() or ".." in rel.parts:
                    raise FetchError(f"zip có đường dẫn lạ: {info.filename}")
                dest = out / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as fin, dest.open("wb") as fout:
                    shutil.copyfileobj(fin, fout)
        if target.is_symlink():
            target.unlink()
        elif target.exists():
            shutil.rmtree(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(out, target)


def download_entry(entry: Entry, models_dir: Path, force: bool = False) -> dict[str, FileSpec] | None:
    st = entry.source_type
    if st == "local":
        raise FetchError("nguồn local (checkpoint của nhóm) không tải được: dùng --link hoặc chép tay vào "
                         f"{models_dir / entry.target}")
    if st == "hf" and entry.layout in ("local_dir", "hf_cache"):
        return download_hf(entry, models_dir, force)
    if entry.layout == "files":
        return download_files(entry, models_dir, force)
    if st == "github_archive":
        download_github_archive(entry, models_dir)
        return None
    raise FetchError(f"không hỗ trợ source {st} với layout {entry.layout}")


# ----------------------------------------------------------------------------------------------------------
# Chương trình chính
# ----------------------------------------------------------------------------------------------------------


def select_entries(entries: list[Entry], args: argparse.Namespace) -> list[Entry]:
    if args.only:
        names = [n.strip() for n in args.only.split(",") if n.strip()]
        by_name = {e.name: e for e in entries}
        unknown = [n for n in names if n not in by_name]
        if unknown:
            raise FetchError(f"không có mục: {', '.join(unknown)}")
        chosen = [by_name[n] for n in names]
    else:
        prios = set(PRIORITIES) if args.all else {p.strip() for p in args.priority.split(",")}
        bad = prios - set(PRIORITIES)
        if bad:
            raise FetchError(f"priority không hợp lệ: {', '.join(sorted(bad))}")
        chosen = [e for e in entries if e.priority in prios]
    if args.profile:
        chosen = [e for e in chosen if args.profile in e.profiles]
    return chosen


def default_models_dir() -> Path:
    data = os.environ.get("DUB_DATA_DIR") or "/data"
    return Path(data) / "models"


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lock", type=Path, default=DEFAULT_LOCK, help="đường dẫn models.lock.yaml")
    ap.add_argument("--models-dir", type=Path, default=None,
                    help="thư mục model (mặc định $DUB_DATA_DIR/models, không có thì /data/models)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--link", action="store_true", help="tạo symlink từ bản có sẵn trên máy, không tải")
    mode.add_argument("--check", action="store_true", help="chỉ kiểm file, kích thước và sha256")
    ap.add_argument("--quick", action="store_true", help="bỏ băm sha256 (chỉ kiểm có file và kích thước)")
    ap.add_argument("--only", help="danh sách tên mục, cách nhau bằng dấu phẩy")
    ap.add_argument("--priority", default="now", help="now,later,optional (mặc định now)")
    ap.add_argument("--all", action="store_true", help="mọi priority")
    ap.add_argument("--profile",
                    help="chỉ các mục có profile này (gpu12, gpu24, cpu_debug, dev, bench, test)")
    ap.add_argument("--link-from", type=Path, action="append", default=[],
                    help="thêm thư mục để tìm bản có sẵn (cache HF '.../hub' hoặc thư mục model)")
    ap.add_argument("--force", action="store_true", help="tải lại / đổi symlink đang trỏ chỗ khác")
    ap.add_argument("--no-write", action="store_true", help="không ghi ngược vào models.lock.yaml")
    ap.add_argument("--rehash", action="store_true", help="bỏ qua cache sha256, băm lại mọi file")
    ap.add_argument("--dry-run", action="store_true", help="chỉ in các mục sẽ xử lý")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    models_dir: Path = (args.models_dir or default_models_dir()).absolute()
    try:
        data, entries = load_lock(args.lock)
        chosen = select_entries(entries, args)
    except FetchError as exc:
        log(f"LỖI: {exc}")
        return 2
    mode = "check" if args.check else ("link" if args.link else "download")
    log(f"fetch_models: chế độ {mode}, models_dir={models_dir}, {len(chosen)} mục")
    if args.dry_run:
        for e in chosen:
            log(f"  {e.name:40s} {e.priority:8s} {e.layout:9s} -> {e.target}")
        return 0
    models_dir.mkdir(parents=True, exist_ok=True)
    hashes = HashCache(models_dir / HASH_CACHE_NAME, enabled=not args.rehash)
    reports: list[Report] = []
    lock_dirty = False
    try:
        for entry in chosen:
            log(f"- {entry.name} ({entry.priority}, {entry.target})")
            source_before = json.dumps(entry.raw.get("source"), sort_keys=True)
            try:
                if mode == "check":
                    problems = verify_entry(entry, models_dir, hashes, args.quick)
                    if problems:
                        reports.append(Report(entry.name, "LỖI", "; ".join(problems[:4])))
                    else:
                        reports.append(Report(entry.name, "OK", human(entry.raw.get("size_bytes"))))
                    continue
                if entry.layout == "symlinks":
                    # Không tải gì: chỉ tạo symlink tương đối trong thư mục thật của models_dir.
                    (models_dir / entry.target).mkdir(parents=True, exist_ok=True)
                    apply_links(entry, models_dir)
                    detail = "symlink"
                    expected = None
                elif mode == "link":
                    if not args.force and entry.files and not verify_entry(entry, models_dir, hashes, True):
                        detail = "đã có"
                    else:
                        detail = link_entry(entry, models_dir, args.link_from, args.force)
                    expected = None
                else:
                    problems = verify_entry(entry, models_dir, hashes, args.quick) if entry.files else ["mới"]
                    if not args.force and not problems:
                        detail = "đã có"
                        expected = None
                    else:
                        removed = remove_bad_files(entry, models_dir, hashes)
                        if removed:
                            log(f"  xoá {len(removed)} file hỏng để tải lại: {', '.join(removed[:5])}")
                        expected = download_entry(entry, models_dir, args.force)
                        detail = "đã tải"
                if not (models_dir / entry.target).is_symlink() and entry.layout in ("local_dir", "tree"):
                    apply_links(entry, models_dir)
                lock_dirty |= record_files(entry, models_dir, hashes, args.quick, expected)
                lock_dirty |= json.dumps(entry.raw.get("source"), sort_keys=True) != source_before
                problems = verify_entry(entry, models_dir, hashes, args.quick)
                if problems:
                    raise FetchError("; ".join(problems[:4]))
                rev = str(entry.source.get("revision") or "")
                if entry.source_type == "hf" and not re.fullmatch(r"[0-9a-f]{40}", rev):
                    log(f"  CẢNH BÁO: revision '{rev}' chưa ghim commit; chạy lại với "
                        f"--force --only {entry.name} để tải và ghim")
                reports.append(Report(entry.name, "OK", f"{detail} ({human(entry.raw.get('size_bytes'))})"))
            except FetchError as exc:
                reports.append(Report(entry.name, "LỖI", str(exc)))
                log(f"  LỖI: {exc}")
            except Exception as exc:  # noqa: BLE001 - lỗi mạng/HF của một mục không chặn mục khác
                reports.append(Report(entry.name, "LỖI", f"{type(exc).__name__}: {exc}"))
                log(f"  LỖI: {type(exc).__name__}: {exc}")
            finally:
                hashes.save()
    finally:
        hashes.save()
        try:
            (models_dir / STAGING_NAME).rmdir()  # chỉ xoá khi rỗng
        except OSError:
            pass
        if lock_dirty and not args.no_write:
            dump_lock(args.lock, data, entries)
            log(f"đã ghi ngược {args.lock}")
    width = max((len(r.name) for r in reports), default=10)
    print(f"{'mục':{width}s}  trạng thái  chi tiết")
    for r in reports:
        print(f"{r.name:{width}s}  {r.status:10s}  {r.detail}")
    return 1 if any(r.status != "OK" for r in reports) else 0


if __name__ == "__main__":
    sys.exit(main())
