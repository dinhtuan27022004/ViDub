"""Vẽ sơ đồ gọi hàm bằng code2flow (Thiết kế hệ thống: Sơ đồ gọi hàm bằng code2flow; docs/debug.md).

- Mỗi endpoint một sơ đồ: duyệt `app.core.routes.iter_api_routes(app)`, lấy hàm xử lý của route rồi vẽ đồ thị
  con quanh hàm đó (`--target-function`, mặc định lên 1 tầng, xuống 2 tầng) trên mã `server/app` và
  `dubcore/dubcore`, ra `docs/diagrams/api/<method>_<path>.svg`, ví dụ
  `post_jobs_job_id_address_matrix_approve.svg` cho POST /api/v1/jobs/{job_id}/address-matrix/approve.
- Sơ đồ tổng quan: `docs/diagrams/orchestrator.svg` (server/app/core/orchestrator.py) và
  `docs/diagrams/runner.svg` (server/app/worker/runner.py).

Mã nguồn chỉ được phân tích MỘT lần; mỗi endpoint lọc trên bản sao của đồ thị. code2flow không lần theo
registry adapter, tiến trình con `dubcore.run`, task Celery hay getattr, nên sơ đồ đứt ở các chỗ đó.
Không chạy trong CI; vẽ lại khi đổi API hoặc cấu trúc lớn.

Chạy (cần code2flow trong venv core và Graphviz `dot`; máy dev: scripts/dev-env.sh thêm .cache/graphviz/bin):
    source scripts/dev-env.sh && cd server && python ../scripts/diagrams.py
    python ../scripts/diagrams.py --only address-matrix --format png
    python ../scripts/diagrams.py --list                 # chỉ in danh sách endpoint và tên file
"""

from __future__ import annotations

import argparse
import ast
import copy
import fnmatch
import inspect
import io
import logging
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SERVER_DIR = ROOT / "server"
DUBCORE_DIR = ROOT / "dubcore" / "dubcore"
DEFAULT_OUT = ROOT / "docs" / "diagrams"
API_PREFIX = "/api/v1"
OVERVIEWS: tuple[tuple[str, Path], ...] = (
    ("orchestrator", SERVER_DIR / "app" / "core" / "orchestrator.py"),
    ("runner", SERVER_DIR / "app" / "worker" / "runner.py"),
)
EXCLUDE_FUNCTIONS = ["__init__", "__repr__", "__str__", "__eq__", "__hash__"]

log = logging.getLogger("diagrams")


@dataclass(frozen=True, slots=True)
class Endpoint:
    method: str
    path: str
    func: Callable[..., Any]

    @property
    def name(self) -> str:
        return self.func.__name__

    @property
    def source_file(self) -> Path:
        return Path(inspect.getsourcefile(self.func) or "")

    @property
    def def_line(self) -> int:
        """Dòng `def` (ast FunctionDef.lineno), không tính decorator."""
        lines, start = inspect.getsourcelines(self.func)
        for offset, line in enumerate(lines):
            if line.lstrip().startswith(("def ", "async def ")):
                return start + offset
        return start


def diagram_filename(method: str, path: str) -> str:
    """POST /api/v1/jobs/{job_id}/address-matrix/approve -> post_jobs_job_id_address_matrix_approve."""
    rel = path.removeprefix(API_PREFIX)
    slug = re.sub(r"[^a-z0-9]+", "_", rel.lower()).strip("_")
    return f"{method.lower()}_{slug or 'root'}"


def load_endpoints() -> list[Endpoint]:
    """Mọi endpoint của app FastAPI (bỏ route tài liệu của FastAPI như /openapi.json)."""
    sys.path.insert(0, str(SERVER_DIR))
    from app.core.routes import iter_api_routes
    from app.main import app

    endpoints: list[Endpoint] = []
    for route in iter_api_routes(app):
        module = getattr(route.endpoint, "__module__", "")
        if not module.startswith("app."):
            continue
        for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
            endpoints.append(Endpoint(method=method, path=route.path, func=route.endpoint))
    endpoints.sort(key=lambda e: (e.path, e.method))
    return endpoints


def check_unique_names(endpoints: Sequence[Endpoint]) -> list[str]:
    """Kế hoạch yêu cầu tên hàm xử lý duy nhất trong repo; trả danh sách tên bị trùng."""
    seen: dict[str, set[Path]] = {}
    for endpoint in endpoints:
        seen.setdefault(endpoint.name, set()).add(endpoint.source_file)
    return sorted(name for name, files in seen.items() if len(files) > 1)


# ------------------------------------------------------------------------------------------- code2flow
def _patch_code2flow() -> None:
    """code2flow 2.5.1 dừng hẳn (AssertionError) khi gặp lời gọi có func là lambda, biểu thức điều kiện...
    (ví dụ `(a or b)(x)`); --skip-parse-errors không bắt lỗi này. Coi các lời gọi đó là không phân giải được,
    đúng như code2flow vẫn làm với `array[2](x)`."""
    import code2flow.python as c2f_python

    original = c2f_python.get_call_from_func_element
    if getattr(original, "_vidub_patched", False):
        return
    supported = (ast.Attribute, ast.Name, ast.Subscript, ast.Call)

    def tolerant(func: ast.AST) -> Any:
        if not isinstance(func, supported):
            return None
        return original(func)

    tolerant._vidub_patched = True  # type: ignore[attr-defined]
    c2f_python.get_call_from_func_element = tolerant


def _python_sources(paths: Iterable[Path]) -> list[str]:
    out: list[str] = []
    for base in paths:
        if base.is_file():
            out.append(str(base))
            continue
        for path in sorted(base.rglob("*.py")):
            if "tests" in path.parts or "__pycache__" in path.parts:
                continue
            out.append(str(path))
    return out


class CallGraph:
    """Đồ thị gọi hàm code2flow của một tập file, phân tích một lần."""

    def __init__(self, sources: Sequence[Path]) -> None:
        from code2flow import engine

        _patch_code2flow()
        self._engine = engine
        self.groups, self.nodes, self.edges = engine.map_it(
            _python_sources(sources),
            "py",
            True,  # no_trimming: giữ cả hàm không gọi ai để endpoint nào cũng có nút
            ["tests"],
            EXCLUDE_FUNCTIONS,
            [],
            [],
            True,  # skip_parse_errors
            engine.LanguageParams(),
        )

    def find_node(self, endpoint: Endpoint) -> Any:
        """Nút của hàm xử lý: cùng tên hàm, cùng tên file; còn trùng thì lấy nút gần dòng `def` nhất."""
        stem = endpoint.source_file.stem
        candidates = [
            n
            for n in self.nodes
            if n.token == endpoint.name and n.first_group().token == stem and not n.parent.parent
        ] or [n for n in self.nodes if n.token == endpoint.name and n.first_group().token == stem]
        if not candidates:
            raise LookupError(f"không thấy hàm {stem}::{endpoint.name} trong đồ thị")
        line = endpoint.def_line
        return min(candidates, key=lambda n: abs(int(n.line_number) - line))

    def render_subset(self, target: Any, upstream: int, downstream: int, out: Path, fmt: str) -> int:
        """Vẽ đồ thị con quanh target ra out; trả số cạnh."""
        engine = self._engine
        # Lọc làm thay đổi nhóm (remove_from_parent), nên lọc trên bản sao sâu của cả đồ thị.
        groups, nodes, edges, target_copy = copy.deepcopy((self.groups, self.nodes, self.edges, target))
        params = engine.SubsetParams(target_copy.name(), upstream, downstream)
        original_find = engine._find_target_node
        engine._find_target_node = lambda _params, _nodes: target_copy
        try:
            groups, nodes, edges = engine._filter_for_subset(params, nodes, edges, groups)
        finally:
            engine._find_target_node = original_find
        return self._write(groups, nodes, edges, out, fmt)

    def render_all(self, out: Path, fmt: str) -> int:
        return self._write(self.groups, self.nodes, self.edges, out, fmt)

    def _write(self, groups: list[Any], nodes: list[Any], edges: list[Any], out: Path, fmt: str) -> int:
        groups, nodes, edges = sorted(groups), sorted(nodes), sorted(edges)
        buffer = io.StringIO()
        self._engine.write_file(buffer, nodes=nodes, edges=edges, groups=groups, hide_legend=True)
        _emit(buffer.getvalue(), out, fmt)
        return len(edges)


def _emit(dot_source: str, out: Path, fmt: str) -> None:
    """Ghi .gv hoặc gọi Graphviz `dot`; luôn ghi file tạm .part rồi os.replace."""
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.name + ".part")
    if fmt == "gv":
        part.write_text(dot_source, encoding="utf-8")
    else:
        result = subprocess.run(
            ["dot", f"-T{fmt}", "-o", str(part)],
            input=dot_source.encode("utf-8"),
            capture_output=True,
            check=False,
            timeout=300,
        )
        if result.returncode != 0:
            part.unlink(missing_ok=True)
            raise RuntimeError(
                f"dot lỗi ({result.returncode}): {result.stderr.decode(errors='replace')[:500]}"
            )
    os.replace(part, out)


# ------------------------------------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python scripts/diagrams.py",
        description="Vẽ sơ đồ gọi hàm code2flow cho từng endpoint và cho orchestrator, runner.",
    )
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="thư mục ra (mặc định docs/diagrams)")
    parser.add_argument("--format", choices=("svg", "png", "gv"), default="svg")
    parser.add_argument("--upstream-depth", type=int, default=1)
    parser.add_argument("--downstream-depth", type=int, default=2)
    parser.add_argument(
        "--only", action="append", default=[], help="chỉ endpoint có path khớp mẫu (lặp được)"
    )
    parser.add_argument("--no-overview", action="store_true", help="không vẽ orchestrator.svg, runner.svg")
    parser.add_argument("--list", action="store_true", help="chỉ in danh sách endpoint và tên file")
    parser.add_argument("-v", "--verbose", action="store_true")
    return parser


def _matches(endpoint: Endpoint, patterns: Sequence[str]) -> bool:
    if not patterns:
        return True
    text = f"{endpoint.method} {endpoint.path}"
    return any(p in text or fnmatch.fnmatch(endpoint.path, p) for p in patterns)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(format="%(message)s", level=logging.INFO if args.verbose else logging.WARNING)
    if args.upstream_depth < 0 or args.downstream_depth < 0:
        print("Độ sâu phải >= 0.", file=sys.stderr)
        return 2

    endpoints = [e for e in load_endpoints() if _matches(e, args.only)]
    duplicates = check_unique_names(endpoints)
    if args.list:
        for e in endpoints:
            print(f"{e.method:6} {e.path:60} {diagram_filename(e.method, e.path)}.{args.format}  ({e.name})")
        return 0
    if args.format != "gv" and shutil.which("dot") is None:
        print(
            "Thiếu Graphviz `dot` (apt install graphviz; máy dev: source scripts/dev-env.sh).",
            file=sys.stderr,
        )
        return 2
    try:
        import code2flow  # noqa: F401
    except ImportError:
        print("Thiếu code2flow trong venv đang chạy (pip install code2flow).", file=sys.stderr)
        return 2

    failures: list[str] = []
    if not args.no_overview:
        for name, path in OVERVIEWS:
            out = args.out / f"{name}.{args.format}"
            edges = CallGraph([path]).render_all(out, args.format)
            print(f"{out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}  ({edges} cạnh)")

    graph = CallGraph([SERVER_DIR / "app", DUBCORE_DIR])
    shadowed = sorted({e.name for e in endpoints if sum(n.token == e.name for n in graph.nodes) > 1})
    api_dir = args.out / "api"
    for endpoint in endpoints:
        out = api_dir / f"{diagram_filename(endpoint.method, endpoint.path)}.{args.format}"
        try:
            target = graph.find_node(endpoint)
            edges = graph.render_subset(target, args.upstream_depth, args.downstream_depth, out, args.format)
        except (LookupError, RuntimeError, AssertionError) as exc:
            failures.append(f"{endpoint.method} {endpoint.path}: {exc}")
            continue
        print(f"{out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}  ({edges} cạnh)")

    print(f"Đã vẽ {len(endpoints) - len(failures)}/{len(endpoints)} endpoint vào {api_dir}.")
    if duplicates:
        print(
            "Tên hàm xử lý bị trùng giữa các file (kế hoạch yêu cầu duy nhất): " + ", ".join(duplicates),
            file=sys.stderr,
        )
    if shadowed:
        print(
            "Cảnh báo: tên hàm xử lý trùng với hàm khác trong repo, sơ đồ có thể nối nhầm: "
            + ", ".join(shadowed),
            file=sys.stderr,
        )
    for failure in failures:
        print(f"Lỗi: {failure}", file=sys.stderr)
    return 1 if failures or duplicates else 0


if __name__ == "__main__":
    raise SystemExit(main())
