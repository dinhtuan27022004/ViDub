"""pytest cho bộ kiểm thử chung mọi adapter (docs/adr/0190).

Chạy cho một adapter trong venv của nó (venv cần có pytest):

    source scripts/dev-env.sh
    .venvs/f5tts/bin/python -m pytest dubcore/tests/contract --adapter tts.f5tts_vi
    python -m pytest dubcore/tests/contract --adapter tts.mock,asr.mock -k cli

Tuỳ chọn (cũng đặt được bằng biến môi trường khi pytest không chạy từ thư mục này):
  --adapter KHÂU.TÊN          (DUB_CONTRACT_ADAPTER) adapter cần kiểm, lặp lại hoặc ngăn bằng dấu phẩy
  --contract-profile P        (DUB_CONTRACT_PROFILE) profile dùng để chọn khối YAML (mặc định: dev cho adapter
                              venv core; gpu12 khi có CUDA, không thì cpu_debug cho adapter thật)
  --contract-lang en|zh       (DUB_CONTRACT_LANG) ngôn ngữ của job_min và media thử (mặc định en)
  --system-csv FILE           (DUB_SYSTEM_CSV) ghi thời gian nạp, đỉnh VRAM (NVML, torch) của từng adapter
DUB_CONTRACT_NO_GPU=1 bỏ qua mọi adapter cần CUDA.

Fixture tham số hoá (chọn theo tầng và khâu): static_case (tầng tĩnh), runtime_case và <khâu>_case (trong tiến
trình, ví dụ tts_case, align_case), cli_case và cli_<khâu>_case (tiến trình con theo khâu chạy bằng
dubcore.run, ví dụ cli_tts_case).
"""

from __future__ import annotations

import csv
import os
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

import contract_support as cs
import pytest

from dubcore.core.config import load_config
from dubcore.core.interfaces import Stage

STAGE_FIXTURES = {f"{s.value}_case": s for s in Stage}
CLI_STAGE_FIXTURES = {f"cli_{s.value}_case": s for s in Stage if s is not Stage.ALIGN}


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("dubcore-contract", "Kiểm thử chung cho mọi adapter (dubcore/tests/contract)")
    group.addoption("--adapter", action="append", default=[], metavar="KHÂU.TÊN",
                    help="adapter cần kiểm, ví dụ tts.f5tts_vi (lặp lại hoặc ngăn bằng dấu phẩy)")
    group.addoption("--contract-profile", default=None, metavar="PROFILE",
                    help="profile dùng để chọn khối YAML của adapter (gpu12, gpu24, cpu_debug, dev)")
    group.addoption("--contract-lang", default=None, choices=("en", "zh"),
                    help="ngôn ngữ của job_min và media thử (mặc định en)")
    group.addoption("--system-csv", default=None, metavar="FILE",
                    help="ghi thời gian nạp và đỉnh VRAM đo được của từng adapter vào FILE (system.csv)")


@dataclass
class ContractState:
    """Trạng thái của cả phiên: lựa chọn, danh sách adapter, số đo cho system.csv."""

    explicit: list[str]
    lang: str
    profile: str | None
    system_csv: Path | None
    cfg: dict[str, Any]
    cases: list[cs.AdapterCase]
    report: list[dict[str, Any]] = field(default_factory=list)
    env: cs.ContractEnv | None = None
    root: Path | None = None


_STATE = pytest.StashKey[ContractState]()


def _opt(config: pytest.Config, name: str, env: str) -> Any:
    value = config.getoption(name, default=None)
    if value in (None, [], ""):
        value = os.environ.get(env) or None
    return value


def contract_state(config: pytest.Config) -> ContractState:
    """Đọc tuỳ chọn và dò adapter một lần mỗi phiên (lúc thu thập test)."""
    if _STATE in config.stash:
        return config.stash[_STATE]
    raw = _opt(config, "--adapter", cs.ADAPTER_ENV)
    explicit = cs.split_keys(raw if isinstance(raw, list) else [raw] if raw else [])
    lang = str(_opt(config, "--contract-lang", cs.LANG_ENV) or "en")
    if lang not in ("en", "zh"):
        raise pytest.UsageError(f"--contract-lang chỉ nhận en hoặc zh, không phải {lang}")
    profile = _opt(config, "--contract-profile", cs.PROFILE_ENV)
    csv_path = _opt(config, "--system-csv", cs.SYSTEM_CSV_ENV)
    cfg = load_config(cs.CONFIG_PATH)
    if profile and profile not in (cfg.get("profiles") or {}):
        raise pytest.UsageError(f"--contract-profile {profile}: không có trong profiles của pipeline.yaml")
    probe = cs.ContractEnv(cfg=cfg, cfg_path=cs.CONFIG_PATH, data_root=Path("."), lang=lang, profile=profile)
    try:
        cases = cs.discover(probe, explicit or None)
    except KeyError as e:
        raise pytest.UsageError(f"--adapter: {e.args[0]}") from None
    state = ContractState(explicit=explicit, lang=lang, profile=profile,
                          system_csv=Path(csv_path) if csv_path else None, cfg=cfg, cases=cases)
    config.stash[_STATE] = state
    return state


def _selected(state: ContractState, case: cs.AdapterCase, tier: str) -> bool:
    if state.explicit:
        return True
    if case.module_missing:
        return False            # adapter chưa viết: liệt kê ở phần tóm tắt cuối phiên
    if tier == "static":
        return True
    if case.import_error:
        return False            # đã có test tầng tĩnh báo lỗi
    return case.light or (case.venv is not None and case.venv in cs.current_envs(state.cfg))


def _params(cases: list[cs.AdapterCase]) -> list[Any]:
    """Adapter thật (không thuộc venv core) mang dấu @pytest.mark.model (docs/dev/conventions.md mục 7)."""
    return [pytest.param(case, id=case.key, marks=[] if case.light or case.key in cs.LIGHT_KEYS
                         else [pytest.mark.model]) for case in cases]


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "model_only: chỉ chạy với adapter có model (không thuộc venv core)")
    config.addinivalue_line("markers", "only_keys(*keys): chỉ chạy với các adapter khâu.tên này")
    contract_state(config)          # --adapter sai báo lỗi cú pháp ngay, trước khi thu thập test


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Bỏ (deselect) các test không có adapter nào hợp (khâu không được chọn): pytest tạo cho chúng một mục
    "got empty parameter set" chỉ để báo bỏ qua."""
    keep, drop = [], []
    here = Path(__file__).parent
    for item in items:
        mark = item.get_closest_marker("skip")
        empty = mark is not None and str(mark.kwargs.get("reason", "")).startswith("got empty parameter set")
        if empty and here in Path(str(item.fspath)).parents:
            drop.append(item)
        else:
            keep.append(item)
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    names = set(metafunc.fixturenames)
    wanted = {"static_case", "runtime_case", "cli_case"} | set(STAGE_FIXTURES) | set(CLI_STAGE_FIXTURES)
    if not names & wanted:
        return
    state = contract_state(metafunc.config)
    model_only = metafunc.definition.get_closest_marker("model_only") is not None
    only = metafunc.definition.get_closest_marker("only_keys")
    if "static_case" in names:
        cases = [c for c in state.cases
                 if _selected(state, c, "static") and (only is None or c.key in only.args)]
        metafunc.parametrize("static_case", _params(cases))
    for fixture in names & ({"runtime_case"} | set(STAGE_FIXTURES)):
        stage = STAGE_FIXTURES.get(fixture)
        cases = [c for c in state.cases if _selected(state, c, "runtime")
                 and (stage is None or c.stage is stage)
                 and not (model_only and (c.light or c.key in cs.LIGHT_KEYS))]
        metafunc.parametrize(fixture, _params(cases), indirect=True, scope="module")
    for fixture in names & ({"cli_case"} | set(CLI_STAGE_FIXTURES)):
        stage = CLI_STAGE_FIXTURES.get(fixture)
        cases = [c for c in state.cases if _selected(state, c, "cli")
                 and (stage is None or c.cli_stage is stage)]
        metafunc.parametrize(fixture, _params(_dedupe_cli(cases)), indirect=True, scope="module")


def _dedupe_cli(cases: list[cs.AdapterCase]) -> list[cs.AdapterCase]:
    """Bước con (asr.align) chạy chung lệnh với khâu cha: hai adapter cho cùng một lệnh dubcore.run (cùng
    khâu, profile, preset, tuỳ chọn job) thì chỉ chạy lệnh đó một lần, đặt tên theo adapter đầu tiên."""
    seen: set[str] = set()
    out = []
    for case in cases:
        if case.res is None:
            out.append(case)
            continue
        ident = repr((case.cli_stage.value, case.res.profile, case.res.preset, case.res.oom_level,
                      sorted((case.res.job_options or {}).items())))
        if ident in seen:
            continue
        seen.add(ident)
        out.append(case)
    return out


# ---- fixture của phiên ----

@pytest.fixture(scope="session")
def contract_state_fixture(request: pytest.FixtureRequest) -> ContractState:
    return contract_state(request.config)


@pytest.fixture(scope="session")
def contract_root(contract_state_fixture: ContractState) -> Iterator[Path]:
    """Thư mục tạm của phiên trên tmpfs (/dev/shm) nếu có: fsync của job.json trên ổ /data_hdd rất chậm."""
    shm = Path("/dev/shm")
    base = shm if shm.is_dir() and os.access(shm, os.W_OK) else None
    root = Path(tempfile.mkdtemp(prefix="dubcore-contract-", dir=base))
    contract_state_fixture.root = root
    try:
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


@pytest.fixture(scope="session")
def contract_env(contract_state_fixture: ContractState, contract_root: Path) -> cs.ContractEnv:
    state = contract_state_fixture
    env = cs.make_contract_env(contract_root / "data", state.lang, state.profile)
    state.env = env
    return env


@pytest.fixture(scope="session")
def contract_media(contract_env: cs.ContractEnv, contract_root: Path) -> cs.ContractMedia:
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        pytest.skip("cần ffmpeg và ffprobe")
    return cs.build_media(contract_root / "media", contract_env.lang)


@pytest.fixture(scope="session")
def job_min(contract_env: cs.ContractEnv, contract_root: Path) -> cs.JobMin:
    """Thư mục job tối thiểu theo từng khâu (dựng một lần mỗi phiên, khoảng 3 giây)."""
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        pytest.skip("cần ffmpeg và ffprobe")
    return cs.JobMin(contract_env, contract_root / "jobmin").build()


@pytest.fixture
def work(contract_root: Path, request: pytest.FixtureRequest) -> Iterator[Path]:
    """Thư mục làm việc riêng của một test (xoá khi xong)."""
    path = Path(tempfile.mkdtemp(prefix="t-", dir=contract_root))
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


@pytest.fixture(scope="session")
def contract_report(contract_state_fixture: ContractState) -> list[dict[str, Any]]:
    return contract_state_fixture.report


# ---- fixture tham số hoá theo tầng ----

def _runtime_case(request: pytest.FixtureRequest, env: cs.ContractEnv) -> cs.AdapterCase:
    state = contract_state(request.config)
    case: cs.AdapterCase = request.param
    reason = cs.runtime_skip_reason(env, case, explicit=case.key in state.explicit)
    if reason:
        pytest.skip(reason)
    return case


def _cli_case(request: pytest.FixtureRequest, env: cs.ContractEnv) -> cs.AdapterCase:
    state = contract_state(request.config)
    case: cs.AdapterCase = request.param
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        pytest.skip("cần ffmpeg và ffprobe")
    reason = cs.cli_skip_reason(env, case, explicit=case.key in state.explicit)
    if reason:
        pytest.skip(reason)
    return case


@pytest.fixture(scope="module")
def runtime_case(request: pytest.FixtureRequest, contract_env: cs.ContractEnv) -> cs.AdapterCase:
    return _runtime_case(request, contract_env)


@pytest.fixture(scope="module")
def cli_case(request: pytest.FixtureRequest, contract_env: cs.ContractEnv) -> cs.AdapterCase:
    return _cli_case(request, contract_env)


def _make_stage_fixture(name: str, cli: bool) -> Any:
    @pytest.fixture(scope="module", name=name)
    def _fixture(request: pytest.FixtureRequest, contract_env: cs.ContractEnv) -> cs.AdapterCase:
        return _cli_case(request, contract_env) if cli else _runtime_case(request, contract_env)

    return _fixture


for _name in STAGE_FIXTURES:
    globals()[f"_fixture_{_name}"] = _make_stage_fixture(_name, cli=False)
for _name in CLI_STAGE_FIXTURES:
    globals()[f"_fixture_{_name}"] = _make_stage_fixture(_name, cli=True)


class AdapterPool:
    """Giữ tối đa một adapter đã nạp trong module test (model thật nạp lâu, GPU chỉ đủ một model)."""

    def __init__(self) -> None:
        self.key: str | None = None
        self.adapter: Any = None

    def get(self, case: cs.AdapterCase) -> Any:
        if self.key != case.key:
            self.close()
            self.adapter = case.create()
            self.key = case.key
        self.adapter.load()          # nạp lần hai không nạp lại model (hợp đồng vòng đời)
        return self.adapter

    def close(self) -> None:
        if self.adapter is not None:
            try:
                self.adapter.unload()
            finally:
                self.adapter = None
                self.key = None


@pytest.fixture(scope="module")
def adapter_pool() -> Iterator[AdapterPool]:
    pool = AdapterPool()
    try:
        yield pool
    finally:
        pool.close()


# ---- tóm tắt cuối phiên và system.csv ----

SYSTEM_CSV_FIELDS = ("measured_at", "adapter", "stage", "venv", "profile", "load_s", "reload_s",
                     "nvml_peak_mb", "torch_reserved_peak_mb", "vram_gb_declared", "vram_ratio", "needs_gpu")


def pytest_terminal_summary(terminalreporter: Any, exitstatus: int, config: pytest.Config) -> None:
    if _STATE not in config.stash:
        return
    state = config.stash[_STATE]
    missing = [c.key for c in state.cases if c.module_missing]
    lines: list[str] = []
    if missing and not state.explicit:
        lines.append(f"adapter chưa có module (bỏ qua): {', '.join(missing)}")
    meaningful = bool(state.explicit or state.system_csv) or any(
        r.get("needs_gpu") or (r.get("load_s") or 0) >= 0.5 for r in state.report)
    for row in state.report if meaningful else []:
        lines.append(
            f"{row['adapter']}: nạp {row['load_s']} s, nạp lại {row['reload_s']} s"
            + (f", VRAM NVML {row['nvml_peak_mb']} MB" if row.get("nvml_peak_mb") is not None else "")
            + (f", torch {row['torch_reserved_peak_mb']} MB" if row.get("torch_reserved_peak_mb") is not None
               else ""))
    if lines:
        terminalreporter.section("kiểm thử chung adapter")
        for line in lines:
            terminalreporter.write_line(line)
    if state.system_csv is not None and state.report:
        path = state.system_csv
        path.parent.mkdir(parents=True, exist_ok=True)
        new = not path.exists()
        with open(path, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=SYSTEM_CSV_FIELDS, extrasaction="ignore")
            if new:
                writer.writeheader()
            stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            for row in state.report:
                writer.writerow({"measured_at": stamp, **row})
        terminalreporter.write_line(f"đã ghi {len(state.report)} dòng vào {path}")
