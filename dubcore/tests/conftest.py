"""Fixture chung cho mọi test của dubcore (profile dev, chạy CPU).

Dùng được ở mọi file test:
  repo_root, fixtures_dir               đường dẫn gốc repo và schemas/fixtures
  pipeline_cfg                          configs/pipeline.yaml mở rộng với DUB_DATA_DIR=/data,
                                        DUB_VENVS_DIR=/opt/venvs (cố định như trong Docker)
  live_cfg                              configs/pipeline.yaml mở rộng theo biến môi trường thật
  load_fixture(name)                    dict của schemas/fixtures/<name>.json
  make_job_dir(fixture, name, mutate)   thư mục job tạm có job.json lấy từ fixture
  write_tone(path, seconds, ...)        ghi wav tổng hợp: lặng đầu, tiếng sin, lặng cuối
  registry_sandbox                      _REGISTRY và MANIFEST rỗng cho adapter giả, khôi phục sau test
  fast_tmp_path                         thư mục tạm trên tmpfs (/dev/shm) cho test ghi nhiều file hoặc fsync
  run_cli(args, entrypoints, modules)   chạy python -m dubcore.run trong tiến trình con, thay hàm khâu bằng
                                        module giả; trả CliResult(returncode, events, stdout, stderr)
  require_ffmpeg, require_venv(env), require_model(rel)
                                        bỏ qua test khi thiếu ffmpeg, venv adapter hoặc model (đánh dấu
                                        @pytest.mark.model cho test cần model thật)
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Sequence

import numpy as np
import pytest
import soundfile as sf

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES_DIR = REPO_ROOT / "schemas" / "fixtures"
CONFIG_PATH = REPO_ROOT / "configs" / "pipeline.yaml"
FIXED_ENV = {"DUB_DATA_DIR": "/data", "DUB_VENVS_DIR": "/opt/venvs"}

os.environ.setdefault("DUB_PROFILE", "dev")


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def fixtures_dir() -> Path:
    return FIXTURES_DIR


@pytest.fixture(scope="session")
def pipeline_cfg() -> dict[str, Any]:
    from dubcore.core.config import load_config

    return load_config(CONFIG_PATH, env=FIXED_ENV)


@pytest.fixture(scope="session")
def live_cfg() -> dict[str, Any]:
    from dubcore.core.config import load_config

    return load_config(CONFIG_PATH)


@pytest.fixture
def load_fixture() -> Callable[[str], dict[str, Any]]:
    def _load(name: str) -> dict[str, Any]:
        return json.loads((FIXTURES_DIR / f"{name}.json").read_text(encoding="utf-8"))

    return _load


@pytest.fixture
def make_job_dir(tmp_path: Path) -> Callable[..., Path]:
    def _make(
        fixture: str = "job_7k2m9qxa_after_extract",
        name: str = "job_7k2m9qxa",
        mutate: Callable[[dict[str, Any]], None] | None = None,
    ) -> Path:
        job_dir = tmp_path / "jobs" / name
        job_dir.mkdir(parents=True, exist_ok=True)
        job = json.loads((FIXTURES_DIR / f"{fixture}.json").read_text(encoding="utf-8"))
        if mutate is not None:
            mutate(job)
        (job_dir / "job.json").write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
        return job_dir

    return _make


def write_tone(
    path: Path | str,
    seconds: float,
    sr: int = 24_000,
    lead: float = 0.0,
    tail: float = 0.0,
    freq: float = 220.0,
    amp: float = 0.5,
    channels: int = 1,
) -> Path:
    """WAV PCM16: lead giây lặng, seconds giây sóng sin, tail giây lặng."""
    t = np.arange(int(round(seconds * sr))) / sr
    tone = (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    wav = np.concatenate(
        [np.zeros(int(round(lead * sr)), np.float32), tone, np.zeros(int(round(tail * sr)), np.float32)]
    )
    if channels > 1:
        wav = np.repeat(wav[:, None], channels, axis=1)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), wav, sr, subtype="PCM_16")
    return path


@pytest.fixture
def tone() -> Callable[..., Path]:
    return write_tone


@pytest.fixture
def registry_sandbox(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """Registry rỗng: test đăng ký adapter giả trùng tên adapter thật mà không đụng bản thật."""
    from dubcore.core import registry

    saved = dict(registry._REGISTRY)
    registry._REGISTRY.clear()
    monkeypatch.setattr(registry, "MANIFEST", {})
    try:
        yield registry
    finally:
        registry._REGISTRY.clear()
        registry._REGISTRY.update(saved)


@pytest.fixture
def fast_tmp_path(tmp_path: Path) -> Iterator[Path]:
    """Thư mục tạm trên tmpfs (/dev/shm) nếu có, không thì tmp_path. Dùng cho test ghi nhiều file nhỏ hoặc
    fsync liên tục: ổ /data_hdd của máy dev thường bận nên mỗi fsync có thể mất vài trăm ms."""
    shm = Path("/dev/shm")
    if not (shm.is_dir() and os.access(shm, os.W_OK)):
        yield tmp_path
        return
    import tempfile

    path = Path(tempfile.mkdtemp(prefix="dubcore-test-", dir=shm))
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def require_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe is None:
        pytest.skip("không có ffmpeg trên PATH")
    return exe


@pytest.fixture
def require_venv(live_cfg: Mapping[str, Any]) -> Callable[[str], Path]:
    def _require(env: str) -> Path:
        python = Path(((live_cfg.get("envs") or {}).get(env) or {}).get("python", ""))
        if not python.is_file():
            pytest.skip(f"chưa dựng venv {env} ({python})")
        return python

    return _require


@pytest.fixture
def require_model() -> Callable[[str], Path]:
    def _require(rel: str) -> Path:
        path = Path(os.environ.get("DUB_DATA_DIR") or "/data") / "models" / rel
        if not path.exists():
            pytest.skip(f"chưa có model {path}")
        return path

    return _require


# ---- Chạy dubcore.run trong tiến trình con ----

_LAUNCHER = """
import json, os, sys
from dubcore.core import stage_api
from dubcore.core.interfaces import Stage

for key, target in json.loads(os.environ.get("DUB_TEST_ENTRYPOINTS", "{}")).items():
    module, attr = target.split(":")
    if key == "preview":
        stage_api.PREVIEW_ENTRYPOINT = (module, attr)
    elif key in stage_api.TASK_ENTRYPOINTS:
        stage_api.TASK_ENTRYPOINTS[key] = (module, attr)
    else:
        stage_api.STAGE_ENTRYPOINTS[Stage(key)] = (module, attr)

from dubcore.core.run import main
raise SystemExit(main(sys.argv[1:]))
"""


@dataclass
class CliResult:
    returncode: int
    events: list[dict[str, Any]]
    stdout: str
    stderr: str
    bad_lines: list[str] = field(default_factory=list)

    def of(self, event: str) -> list[dict[str, Any]]:
        return [e for e in self.events if e.get("event") == event]

    @property
    def last(self) -> dict[str, Any]:
        return self.events[-1] if self.events else {}


def parse_events(text: str) -> tuple[list[dict[str, Any]], list[str]]:
    events: list[dict[str, Any]] = []
    bad: list[str] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            bad.append(line)
            continue
        if isinstance(obj, dict) and "event" in obj:
            events.append(obj)
        else:
            bad.append(line)
    return events, bad


@pytest.fixture
def run_cli(tmp_path: Path) -> Callable[..., CliResult]:
    """Chạy dubcore.run trong tiến trình con (python của venv đang chạy test).

    entrypoints: {"extract": "mod:run", "synthesize": "mod:run_task", "preview": "mod:run_preview"} thay
    bảng điểm vào; modules: {"mod": "<mã nguồn>"} ghi vào thư mục tạm đặt trên PYTHONPATH."""
    mod_dir = tmp_path / "_cli_modules"
    mod_dir.mkdir(exist_ok=True)
    launcher = mod_dir / "_launch_dubcore_run.py"
    launcher.write_text(_LAUNCHER, encoding="utf-8")

    def _run(
        args: Sequence[str],
        *,
        entrypoints: Mapping[str, str] | None = None,
        modules: Mapping[str, str] | None = None,
        env: Mapping[str, str] | None = None,
        timeout: float = 60,
        pass_fds: Sequence[int] = (),
    ) -> CliResult:
        for name, source in (modules or {}).items():
            (mod_dir / f"{name}.py").write_text(textwrap.dedent(source), encoding="utf-8")
        full_env = dict(os.environ)
        full_env.update(
            {
                "DUB_CONFIG": str(CONFIG_PATH),
                "DUB_PROFILE": "dev",
                "DUB_TEST_ENTRYPOINTS": json.dumps(dict(entrypoints or {})),
                "PYTHONPATH": os.pathsep.join([str(mod_dir), full_env.get("PYTHONPATH", "")]).rstrip(
                    os.pathsep
                ),
                "PYTHONUNBUFFERED": "1",
            }
        )
        full_env.pop("DUB_PROGRESS_FD", None)
        full_env.pop("DUBCORE_FAKE_OOM", None)
        full_env.update(env or {})
        proc = subprocess.run(
            [sys.executable, str(launcher), *args],
            capture_output=True,
            text=True,
            env=full_env,
            timeout=timeout,
            pass_fds=tuple(pass_fds),
            cwd=str(tmp_path),
        )
        events, bad = parse_events(proc.stdout)
        return CliResult(proc.returncode, events, proc.stdout, proc.stderr, bad)

    return _run
