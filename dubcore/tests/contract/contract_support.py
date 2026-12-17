"""Hỗ trợ cho bộ kiểm thử chung mọi adapter (mục "Kiểm thử chung cho mọi adapter"; docs/adr/0190).

Bộ kiểm thử có ba tầng, cùng một danh sách adapter lấy từ ``dubcore.core.registry.MANIFEST``:

- Tĩnh (test_contract_static.py): import nhẹ, đăng ký đúng, capabilities hợp lệ, mọi khối YAML tạo được
  adapter, tham số sai báo INVALID_ADAPTER_PARAMS, mọi mã lỗi đã có trong ADAPTER_TO_STAGE. Không nạp model
  nên chạy trong venv core cho MỌI adapter đã có module.
- Trong tiến trình (test_contract_runtime.py): vòng đời load/unload, lỗi có mã, hành vi theo Protocol của
  khâu, núm thời lượng TTS (đo bằng speech_span), tất định theo seed, thời gian nạp, VRAM. Cần thư viện của
  adapter nên chỉ chạy trong venv của adapter (adapter thuộc venv core chạy ở mọi venv).
- Tiến trình con (test_contract_cli.py): ``<python của venv adapter> -m dubcore.run <khâu>`` trên thư mục job
  tối thiểu (job_min) như runner gọi: thoát 0, kênh tiến độ chỉ có JSON, log ở logs/{khâu}.log, job.json hợp
  lệ theo schema và ghi nguyên tử, chạy lại cho cùng kết quả, SIGTERM dừng trong 5 giây không để lại .part,
  DUBCORE_FAKE_OOM=1 ra mã 10, cùng các mã lỗi riêng của từng khâu.

Chọn adapter: ``python -m pytest dubcore/tests/contract --adapter tts.f5tts_vi`` (lặp lại hoặc ngăn bằng dấu
phẩy; biến DUB_CONTRACT_ADAPTER cũng được). Không chọn thì tầng tĩnh chạy cho mọi adapter có module, hai tầng
còn lại cho adapter của venv core (mock, ffmpeg_extract, ffmpeg_mix, single_speaker) và adapter thuộc venv
đang chạy pytest.

job_min không phải thư mục cố định trong repo: được dựng một lần mỗi phiên từ clip FLEURS
tests/fixtures/media/clip_30s_{en,zh}.mp4. extract, separate, address_suggest, translate, tts, mix chạy thật
bằng adapter của profile dev; câu thoại và người nói lấy từ ground truth của clip (như ASR và diarize hoàn
hảo) để adapter thật nhận lời nói thật, mẫu giọng có ref_text đúng (docs/adr/0190).
"""

from __future__ import annotations

import contextlib
import functools
import importlib
import importlib.util
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Sequence

import numpy as np
import soundfile as sf
import yaml

from dubcore.core import jobfile, progress, registry
from dubcore.core.audio_utils import speech_bounds
from dubcore.core.config import default_job_options, load_config
from dubcore.core.interfaces import (
    ASR,
    AdapterError,
    Aligner,
    Diarizer,
    Extractor,
    Mixer,
    Separator,
    Stage,
    Translator,
    TTSAdapter,
    as_stage,
)

TESTS_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = TESTS_DIR.parents[1]
CONFIG_PATH = REPO_ROOT / "configs" / "pipeline.yaml"
MEDIA_DIR = TESTS_DIR / "fixtures" / "media"

ADAPTER_ENV = "DUB_CONTRACT_ADAPTER"     # tương đương --adapter
PROFILE_ENV = "DUB_CONTRACT_PROFILE"     # tương đương --contract-profile
LANG_ENV = "DUB_CONTRACT_LANG"           # tương đương --contract-lang
SYSTEM_CSV_ENV = "DUB_SYSTEM_CSV"        # tương đương --system-csv
NO_GPU_ENV = "DUB_CONTRACT_NO_GPU"       # 1: coi như không có GPU (bỏ qua adapter cần CUDA)

# Thư viện nặng không được import ở mức module adapter (docs/dev/conventions.md mục 2) cùng các thư viện
# CUDA đi kèm chúng.
HEAVY_MODULES: tuple[str, ...] = (
    "torch", "torchaudio", "transformers", "bitsandbytes", "f5_tts", "indextts", "TTS", "demucs", "pyannote",
    "faster_whisper", "ctranslate2", "whisperx", "llama_cpp", "nemo", "moss_transcribe_diarize",
)
PROTOCOLS: dict[Stage, Any] = {
    Stage.EXTRACT: Extractor, Stage.SEPARATE: Separator, Stage.ASR: ASR, Stage.ALIGN: Aligner,
    Stage.DIARIZE: Diarizer, Stage.TRANSLATE: Translator, Stage.TTS: TTSAdapter, Stage.MIX: Mixer,
}
AUDIO_OUT_STAGES = frozenset({Stage.EXTRACT, Stage.SEPARATE, Stage.TTS, Stage.MIX})
PARENT_STAGE: dict[Stage, Stage] = {Stage.ALIGN: Stage.ASR}   # bước con chạy chung tiến trình với khâu cha
# Adapter không có model (venv core), kể cả khi module chưa import được để đọc venv từ registry.
LIGHT_KEYS = frozenset({"extract.ffmpeg_extract", "mix.ffmpeg_mix", "diarize.single_speaker", "separate.mock",
                        "asr.mock", "align.mock", "diarize.mock", "translate.mock", "tts.mock"})
ISO_639_1 = re.compile(r"^[a-z]{2}$")
ID_ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"            # base32 Crockford viết thường (app.ids)
SIGTERM_LIMIT_S = 5.0                                       # runner: SIGTERM, sau 3 giây SIGKILL; tổng ≤ 5 s
JOB_SUBDIRS = ("input", "audio", "stems", "refs", "refs/lines", "tts", "tts/tmp", "mix", "output", "logs")
STAGE_NAMES = ("extract", "separate", "asr", "diarize", "translate", "tts", "mix")


# ---- chọn adapter ----

def split_keys(values: Sequence[str] | None) -> list[str]:
    """["tts.mock,asr.mock", "mix.ffmpeg_mix"] -> ["tts.mock", "asr.mock", "mix.ffmpeg_mix"] (bỏ trùng)."""
    out: list[str] = []
    for v in values or []:
        out += [k.strip() for k in str(v).split(",") if k.strip()]
    return list(dict.fromkeys(out))


def new_id(prefix: str) -> str:
    """ID ngẫu nhiên đúng dạng của hệ thống, ví dụ job_7k2m9qxa (app.ids của server)."""
    return f"{prefix}_" + "".join(secrets.choice(ID_ALPHABET) for _ in range(8))


# ---- cấu hình của phiên kiểm thử ----

@dataclass
class ContractEnv:
    """Cấu hình dùng chung cho cả phiên: pipeline.yaml đã mở rộng biến môi trường, thư mục dữ liệu riêng."""

    cfg: dict[str, Any]
    cfg_path: Path            # file YAML đã mở rộng (DUB_CONFIG của tiến trình con)
    data_root: Path           # paths.data_dir của phiên (jobs/, voices/ nằm dưới)
    lang: str                 # ngôn ngữ của job_min: en hoặc zh
    profile: str | None       # profile ưu tiên khi chọn khối YAML (--contract-profile)

    @property
    def models_dir(self) -> str:
        return str((self.cfg.get("paths") or {}).get("models_dir") or self.cfg.get("models_dir") or "")

    def child_env(self, **extra: str) -> dict[str, str]:
        """Biến môi trường của tiến trình con dubcore.run (như runner đặt)."""
        env = dict(os.environ)
        for key in ("DUB_PROGRESS_FD", "DUBCORE_FAKE_OOM", "DUB_VALIDATE_JOB"):
            env.pop(key, None)
        env.update({"DUB_CONFIG": str(self.cfg_path), "PYTHONUNBUFFERED": "1", "DUB_LOG_LEVEL": "INFO"})
        env.update(extra)
        return env


def make_contract_env(data_root: Path, lang: str = "en", profile: str | None = None,
                      config_path: Path = CONFIG_PATH) -> ContractEnv:
    """Mở rộng pipeline.yaml theo biến môi trường thật (model nằm dưới DUB_DATA_DIR/models), rồi đổi
    paths.data_dir, jobs_dir, voices_dir sang data_root để file nghe thử và giọng thư viện của phiên không
    rơi vào thư mục dữ liệu thật. Ghi ra data_root/pipeline.contract.yaml cho tiến trình con."""
    cfg = load_config(config_path)
    paths = dict(cfg.get("paths") or {})
    models_dir = str(paths.get("models_dir") or cfg.get("models_dir"))
    paths.update({"data_dir": str(data_root), "jobs_dir": str(data_root / "jobs"),
                  "voices_dir": str(data_root / "voices"), "models_dir": models_dir})
    cfg["paths"] = paths
    for sub in ("jobs", "voices", "voices/tmp"):
        (data_root / sub).mkdir(parents=True, exist_ok=True)
    cfg_path = data_root / "pipeline.contract.yaml"
    cfg_path.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return ContractEnv(cfg=cfg, cfg_path=cfg_path, data_root=data_root, lang=lang, profile=profile)


@contextlib.contextmanager
def patched_environ(values: Mapping[str, str]) -> Iterator[None]:
    """Đặt tạm biến môi trường của tiến trình hiện tại (dubcore.run.execute đọc DUB_CONFIG lúc chạy)."""
    old = {k: os.environ.get(k) for k in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# ---- khối YAML của từng adapter ----

@dataclass(frozen=True)
class Resolution:
    """Một cách cấu hình chọn tới adapter: profile, preset, tuỳ chọn job, oom_level và khối đã gộp."""

    profile: str
    preset: str | None
    oom_level: int
    job_options: dict[str, Any] | None
    block: dict[str, Any]          # khối của chính adapter (bước con asr.align: khối con)
    stage_block: dict[str, Any]    # khối của khâu chạy bằng dubcore.run (khâu cha khi là bước con)

    def describe(self) -> str:
        parts = [f"profile {self.profile}"]
        if self.preset:
            parts.append(f"preset {self.preset}")
        if self.job_options:
            parts.append(f"options {json.dumps(self.job_options, ensure_ascii=False)}")
        if self.oom_level:
            parts.append(f"oom_level {self.oom_level}")
        return ", ".join(parts)

    def cli_args(self) -> list[str]:
        """Tham số của dubcore.run chọn đúng khối này."""
        args = ["--profile", self.profile]
        if self.preset:
            args += ["--preset", self.preset]
        if self.oom_level:
            args += ["--oom-level", str(self.oom_level)]
        return args


def all_resolutions(cfg: Mapping[str, Any]) -> list[tuple[str, Resolution]]:
    """Mọi ("khâu.tên", Resolution) mà stages, presets, profiles, chế độ tắt và oom_fallback tạo ra."""
    out: list[tuple[str, Resolution]] = []
    for stage_key in cfg.get("stages") or {}:
        try:
            stage = Stage(stage_key)
        except ValueError:
            continue
        presets: list[str | None] = [None, *((cfg.get("presets") or {}).get(stage_key) or {})]
        variants: list[dict[str, Any] | None] = [None]
        if stage is Stage.DIARIZE:
            variants.append({"diarize": {"enabled": False}})
        for profile in cfg.get("profiles") or {}:
            for preset in presets:
                for opts in variants:
                    for oom in (0, 1):
                        try:
                            st = registry.resolve_stage(cfg, stage, profile, oom, preset, opts)
                        except AdapterError:
                            continue
                        out.append((f"{stage.value}.{st['adapter']}",
                                    Resolution(profile, preset, oom, opts, st, st)))
                        for sub_key, sub in st.items():
                            if not (isinstance(sub, Mapping) and "adapter" in sub):
                                continue
                            try:
                                sub_stage = as_stage(sub_key)
                            except AdapterError:
                                continue
                            out.append((f"{sub_stage.value}.{sub['adapter']}",
                                        Resolution(profile, preset, oom, opts, dict(sub), st)))
    return out


def profile_order(env: ContractEnv, venv: str | None) -> list[str]:
    """Thứ tự ưu tiên profile khi chọn khối để chạy: --contract-profile; adapter venv core: dev (CPU, CI);
    adapter thật: gpu12 khi có CUDA, không thì cpu_debug."""
    profiles = list(env.cfg.get("profiles") or {})
    if env.profile:
        first = [env.profile]
    elif venv == "core":
        first = ["dev", "cpu_debug", "gpu12"]
    elif cuda_available():
        first = ["gpu12", "gpu24", "cpu_debug"]
    else:
        first = ["cpu_debug", "gpu12"]
    return list(dict.fromkeys([p for p in first if p in profiles] + profiles))


def best_resolution(env: ContractEnv, resolutions: Sequence[Resolution], venv: str | None
                    ) -> Resolution | None:
    if not resolutions:
        return None
    order = {p: i for i, p in enumerate(profile_order(env, venv))}

    def rank(r: Resolution) -> tuple[int, int, int, int]:
        return (order.get(r.profile, 99), r.oom_level, 0 if r.preset is None else 1,
                0 if r.job_options is None else 1)

    return min(resolutions, key=rank)


# ---- adapter của phiên ----

@dataclass
class AdapterCase:
    key: str                              # "tts.f5tts_vi"
    stage: Stage
    name: str
    module: str
    module_missing: bool = False          # chưa có file module (adapter chưa viết)
    import_error: str | None = None
    spec: registry.AdapterSpec | None = None
    resolutions: list[Resolution] = field(default_factory=list)
    res: Resolution | None = None         # khối dùng để chạy

    @property
    def cli_stage(self) -> Stage:
        return PARENT_STAGE.get(self.stage, self.stage)

    @property
    def venv(self) -> str | None:
        return self.spec.venv if self.spec is not None else None

    @property
    def light(self) -> bool:
        """Adapter của venv core: không có model, chạy được ở mọi venv có dubcore."""
        return self.venv == "core"

    @property
    def is_mock(self) -> bool:
        return self.name == "mock"

    @property
    def params(self) -> dict[str, Any]:
        return dict((self.res.block if self.res else {}).get("params") or {})

    def create(self, params: Mapping[str, Any] | None = None) -> Any:
        """Tạo adapter (chưa nạp) theo khối YAML đã chọn, hoặc params thay thế."""
        assert self.res is not None
        block = dict(self.res.block)
        if params is not None:
            block["params"] = dict(params)
        return registry.create_from_config(self.stage, block)

    def __str__(self) -> str:
        return self.key


def module_exists(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def discover(env: ContractEnv, keys: Sequence[str] | None = None) -> list[AdapterCase]:
    """AdapterCase cho mọi khoá của MANIFEST (hoặc các khoá được chọn), theo thứ tự của MANIFEST."""
    manifest = registry.MANIFEST
    wanted = list(keys) if keys else list(manifest)
    unknown = [k for k in wanted if k not in manifest]
    if unknown:
        raise KeyError(f"không có trong registry.MANIFEST: {', '.join(unknown)} "
                       f"(có: {', '.join(manifest)})")
    by_key: dict[str, list[Resolution]] = {}
    for key, res in all_resolutions(env.cfg):
        by_key.setdefault(key, []).append(res)
    cases: list[AdapterCase] = []
    for key in wanted:
        stage_name, name = key.split(".", 1)
        case = AdapterCase(key=key, stage=Stage(stage_name), name=name, module=manifest[key])
        if not module_exists(case.module):
            case.module_missing = True
        else:
            try:
                importlib.import_module(case.module)
                case.spec = registry.get_spec(case.stage, name)
            except Exception as e:   # module có nhưng import lỗi: vi phạm "import nhẹ"
                case.import_error = f"{type(e).__name__}: {e}"
        case.resolutions = by_key.get(key, [])
        case.res = best_resolution(env, case.resolutions, case.venv)
        cases.append(case)
    return cases


# ---- điều kiện chạy ----

@functools.lru_cache(maxsize=1)
def cuda_available() -> bool:
    """CUDA dùng được trong tiến trình này (không tạo context): torch nếu có, không thì nvidia-smi -L."""
    if os.environ.get(NO_GPU_ENV, "") not in ("", "0", "false"):
        return False
    if importlib.util.find_spec("torch") is not None:
        try:
            import torch

            return bool(torch.cuda.is_available())
        except Exception:
            return False
    return _nvidia_smi_lists_gpu()


def _nvidia_smi_lists_gpu() -> bool:
    exe = shutil.which("nvidia-smi")
    if exe is None:
        return False
    try:
        out = subprocess.run([exe, "-L"], capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return out.returncode == 0 and "GPU" in out.stdout


@functools.lru_cache(maxsize=16)
def venv_cuda_available(python: str) -> bool:
    """CUDA dùng được trong venv khác (tầng tiến trình con): hỏi torch của venv đó, không có torch thì
    nvidia-smi."""
    if os.environ.get(NO_GPU_ENV, "") not in ("", "0", "false"):
        return False
    code = ("import importlib.util, sys\n"
            "if importlib.util.find_spec('torch') is None: sys.exit(3)\n"
            "import torch; sys.exit(0 if torch.cuda.is_available() else 1)\n")
    try:
        rc = subprocess.run([python, "-c", code], capture_output=True, timeout=120, check=False).returncode
    except (OSError, subprocess.TimeoutExpired):
        return False
    return rc == 0 if rc != 3 else _nvidia_smi_lists_gpu()


def current_envs(cfg: Mapping[str, Any]) -> set[str]:
    """Tên venv (mục envs của YAML) mà pytest đang chạy trong đó, so theo sys.prefix."""
    prefix = Path(sys.prefix).absolute()
    out: set[str] = set()
    for name, env in (cfg.get("envs") or {}).items():
        python = Path(str((env or {}).get("python") or ""))
        if python.parent.name == "bin" and python.parent.parent.absolute() == prefix:
            out.add(str(name))
    return out


def model_paths(block: Mapping[str, Any], models_dir: str) -> list[str]:
    """Mọi tham số chuỗi trỏ vào models_dir (kể cả khối con), để biết model đã tải chưa."""
    out: list[str] = []
    root = models_dir.rstrip("/") + "/"

    def walk(obj: Any) -> None:
        if isinstance(obj, Mapping):
            for v in obj.values():
                walk(v)
        elif isinstance(obj, (list, tuple)):
            for v in obj:
                walk(v)
        elif isinstance(obj, str) and obj.startswith(root):
            out.append(obj)

    walk(block.get("params") or {})
    for v in block.values():
        if isinstance(v, Mapping) and "adapter" in v:
            out += model_paths(v, models_dir)
    return list(dict.fromkeys(out))


def missing_api_key(block: Mapping[str, Any]) -> str | None:
    """Adapter gọi API (llm_api) cần khoá trong biến môi trường params.api_key_env; thiếu thì trả tên biến."""
    name = (block.get("params") or {}).get("api_key_env")
    if isinstance(name, str) and name and not os.environ.get(name):
        return name
    return None


def missing_models(block: Mapping[str, Any], models_dir: str) -> list[str]:
    return [p for p in model_paths(block, models_dir) if not Path(p).exists()]


def block_device(env: ContractEnv, res: Resolution) -> str:
    dev = (res.block.get("params") or {}).get("device")
    if isinstance(dev, str) and dev:
        return dev
    prof = (env.cfg.get("profiles") or {}).get(res.profile) or {}
    return str(prof.get("device") or "cuda")


def needs_cuda(env: ContractEnv, case: AdapterCase, res: Resolution | None = None) -> bool:
    res = res or case.res
    if case.light or res is None:
        return False
    return block_device(env, res).startswith("cuda")


def runtime_skip_reason(env: ContractEnv, case: AdapterCase, explicit: bool) -> str | None:
    """Lý do bỏ qua tầng chạy trong tiến trình, None nếu chạy được."""
    if case.module_missing:
        return f"chưa có module {case.module}"
    if case.import_error:
        return f"module {case.module} lỗi import (xem test tầng tĩnh): {case.import_error}"
    if case.res is None:
        return f"không có khối stages/presets/profiles nào chọn {case.key}"
    if (key := missing_api_key(case.res.block)) is not None:
        return f"thiếu khoá API {key} (đặt trong .env)"
    if not case.light:
        here = current_envs(env.cfg)
        if here and case.venv not in here:
            python = ((env.cfg.get("envs") or {}).get(case.venv) or {}).get("python")
            return (f"adapter thuộc venv {case.venv}, đang chạy venv {', '.join(sorted(here))}: chạy "
                    f"{python} -m pytest dubcore/tests/contract --adapter {case.key}")
        if not here and not explicit:
            return f"adapter thuộc venv {case.venv}; chọn bằng --adapter {case.key} trong venv đó"
        missing = missing_models(case.res.block, env.models_dir)
        if missing:
            return f"thiếu model: {', '.join(missing)} (scripts/fetch_models.py)"
        if needs_cuda(env, case) and not cuda_available():
            return f"{case.key} cần GPU (CUDA) ở {case.res.describe()} mà venv này không có CUDA"
    return None


def cli_python(env: ContractEnv, case: AdapterCase) -> str | None:
    """Python của venv adapter (mục envs của YAML); venv chưa dựng mà là venv đang chạy (hoặc adapter venv
    core trên máy không dựng venv riêng, như CI) thì dùng sys.executable."""
    if case.venv is None:
        return None
    python = ((env.cfg.get("envs") or {}).get(case.venv) or {}).get("python")
    if python and Path(str(python)).is_file():
        return str(python)
    if case.light or case.venv in current_envs(env.cfg):
        return sys.executable
    return None


def oom_retry_python(env: ContractEnv, case: AdapterCase, oom_level: int) -> tuple[str | None, str]:
    """Python để chạy lại khâu ở oom_level (runner làm vậy sau mã thoát 10): oom_fallback có thể đổi sang
    adapter khác venv (ví dụ translate qwen25_hf -> qwen25_gguf), nên chọn venv theo adapter của khối đã gộp.
    Trả (python hoặc None, tên venv)."""
    assert case.res is not None
    st = registry.resolve_stage(env.cfg, case.cli_stage, case.res.profile, oom_level, case.res.preset,
                                case.res.job_options)
    spec = registry.get_spec(case.cli_stage, st["adapter"], st.get("module"))
    python = ((env.cfg.get("envs") or {}).get(spec.venv) or {}).get("python")
    if python and Path(str(python)).is_file():
        return str(python), spec.venv
    if spec.venv == "core" or spec.venv in current_envs(env.cfg):
        return sys.executable, spec.venv
    return None, spec.venv


def cli_skip_reason(env: ContractEnv, case: AdapterCase, explicit: bool) -> str | None:
    """Lý do bỏ qua tầng tiến trình con, None nếu chạy được."""
    if case.module_missing:
        return f"chưa có module {case.module}"
    if case.import_error:
        return f"module {case.module} lỗi import (xem test tầng tĩnh): {case.import_error}"
    if case.res is None:
        return f"không có khối stages/presets/profiles nào chọn {case.key}"
    python = cli_python(env, case)
    if python is None:
        want = ((env.cfg.get("envs") or {}).get(case.venv) or {}).get("python")
        return f"chưa dựng venv {case.venv} ({want}): scripts/build_envs.sh {case.venv}"
    if (key := missing_api_key(case.res.block)) is not None:
        return f"thiếu khoá API {key} (đặt trong .env)"
    if not case.light:
        if not explicit and case.venv not in current_envs(env.cfg):
            return f"adapter thật thuộc venv {case.venv}: chọn bằng --adapter {case.key}"
        missing = missing_models(case.res.stage_block, env.models_dir)
        if missing:
            return f"thiếu model: {', '.join(missing)} (scripts/fetch_models.py)"
        if needs_cuda(env, case) and not venv_cuda_available(python):
            return f"{case.key} cần GPU (CUDA) ở {case.res.describe()} mà venv {case.venv} không có CUDA"
    return None


# ---- giới hạn đã biết của adapter giả ----

@dataclass(frozen=True)
class AdapterHints:
    """Adapter giả không "nghe" nội dung audio: thay fixture của kế hoạch bằng tham số giả lập. Adapter
    thật không có mục ở đây nên chạy đúng fixture (clip chỉ có nhạc, clip tiếng Nhật)."""

    hears_music: bool = True                                  # False: dùng lặng thay clip chỉ có nhạc
    foreign_params: Mapping[str, Any] | None = None           # tham số để adapter "nhận ra" tiếng Nhật


HINTS: dict[str, AdapterHints] = {
    "asr.mock": AdapterHints(hears_music=False, foreign_params={"language": "ja", "language_prob": 0.91}),
}


def hints_for(case: AdapterCase) -> AdapterHints:
    return HINTS.get(case.key, AdapterHints())


# ---- media của phiên ----

@functools.lru_cache(maxsize=1)
def media_manifest() -> dict[str, dict[str, Any]]:
    data = json.loads((MEDIA_DIR / "manifest.json").read_text(encoding="utf-8"))
    return {str(f["file"]): f for f in data.get("files") or []}


def clip_truth(lang: str) -> dict[str, Any]:
    return json.loads((MEDIA_DIR / f"clip_30s_{lang}.json").read_text(encoding="utf-8"))


def run_ffmpeg_cli(args: Sequence[str]) -> None:
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-nostdin", "-loglevel", "error", *args], check=True)


@dataclass
class ContractMedia:
    """File media dùng chung của phiên (dựng một lần trên tmpfs)."""

    speech_16k: Path        # lời nói thật 5 s (FLEURS), mono 16 kHz
    speech_text: str
    speech_lang: str
    speech_start: float     # mốc lời nói thật trong file (manifest)
    speech_end: float
    speech_44k: Path        # cùng lời nói, 44,1 kHz stereo (đầu vào của khâu separate)
    music_16k: Path         # chỉ có nhạc (kỳ vọng NO_SPEECH_DETECTED)
    silence_16k: Path       # gần như lặng (-80 dBFS)
    foreign_16k: Path       # tiếng Nhật (kỳ vọng LANGUAGE_NOT_SUPPORTED)
    ref_wav: Path           # mẫu giọng cho TTS clone (lời en hoặc zh)
    ref_text: str
    ref_lang: str
    video: Path             # video tổng hợp 6 s có tiếng (khâu extract)
    audio_only: Path        # file .mp4 chỉ có luồng tiếng
    video_duration: float


def copy_normalized(src: Path, dst: Path, peak: float = 0.5) -> Path:
    """Chép file lời nói, đưa đỉnh về `peak` (-6 dBFS). Vài file FLEURS của fixture rất nhỏ tiếng (en_5s.wav
    đỉnh -48 dBFS): kiểm thử chung đo hành vi của adapter với lời nói bình thường, không đo độ nhạy."""
    x, sr = sf.read(str(src), dtype="float64", always_2d=False)
    top = float(np.max(np.abs(x))) if x.size else 0.0
    if top > 0:
        x = x * (peak / top)
    sf.write(str(dst), x.astype(np.float32), int(sr), subtype="PCM_16")
    return dst


def build_media(root: Path, lang: str) -> ContractMedia:
    root.mkdir(parents=True, exist_ok=True)
    manifest = media_manifest()
    speech_name = f"{lang}_5s.wav"
    speech = manifest[speech_name]
    speech_16k = copy_normalized(MEDIA_DIR / speech_name, root / speech_name)
    speech_44k = root / f"{lang}_5s_44k.wav"
    run_ffmpeg_cli(["-i", str(speech_16k), "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(speech_44k)])
    silence = root / "silence_5s.wav"
    rng = np.random.default_rng(0)
    sf.write(str(silence), (1e-4 * rng.standard_normal(5 * 16_000)).astype(np.float32), 16_000,
             subtype="PCM_16")
    music = root / "music_only.wav"
    shutil.copyfile(MEDIA_DIR / "music_only.wav", music)
    foreign = copy_normalized(MEDIA_DIR / "ja_6s.wav", root / "ja_6s.wav")
    import media_builder as mb  # tests/media_builder.py (thư mục tests nằm trên sys.path)

    duration = 6.0
    lines = [mb.Line(0.5, 2.0, 130), mb.Line(3.4, 2.0, 225)]
    track = mb.write_wav(root / "video_track.wav", mb.dialogue(lines, duration, music_amp=0.05))
    video = mb.make_video(root / "video_6s.mp4", duration, track)
    audio_only = mb.make_audio_only(root / "audio_only.mp4", track)
    return ContractMedia(
        speech_16k=speech_16k, speech_text=str(speech["text"]), speech_lang=lang,
        speech_start=float(speech["speech_start"]), speech_end=float(speech["speech_end"]),
        speech_44k=speech_44k, music_16k=music, silence_16k=silence, foreign_16k=foreign,
        ref_wav=speech_16k, ref_text=str(speech["text"]), ref_lang=lang, video=video, audio_only=audio_only,
        video_duration=duration)


# ---- job_min: thư mục job tối thiểu theo từng khâu ----

SPEAKER_NAMES = ("Lão Trương", "Nhân vật 2", "Nhân vật 3")
APPROVED_AT = "2026-10-11T08:00:00Z"


def api_initial_job(job_dir: Path, media: Path, cfg: Mapping[str, Any], *, job_id: str | None = None,
                    options: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Thư mục job và job.json ban đầu như POST /api/v1/jobs ghi (07-thiết-kế-hệ-thống, bước 3-4):
    tạo các thư mục con, ghi input/source.<đuôi>.part rồi đổi tên, job.json có options đã điền adapter
    mặc định của configs/pipeline.yaml, status queued, run_no 1, speakers và segments rỗng."""
    for sub in JOB_SUBDIRS:
        (job_dir / sub).mkdir(parents=True, exist_ok=True)
    rel = jobfile.input_rel(media.suffix or ".mp4")
    part = job_dir / (rel + ".part")
    shutil.copyfile(media, part)
    os.replace(part, job_dir / rel)
    merged = default_job_options(cfg)
    for key, value in (options or {}).items():
        if isinstance(value, Mapping) and isinstance(merged.get(key), dict):
            merged[key] = {**merged[key], **value}
        else:
            merged[key] = value
    job = {
        "schema_version": "1.0",
        "job_id": job_id or job_dir.name,
        "video": rel,
        "status": "queued",
        "source_lang": merged["source_lang"],
        "detected_lang": None,
        "detected_lang_prob": None,
        "options": merged,
        "run_no": 1,
        "speakers": {},
        "address_matrix": None,
        "segments": [],
    }
    jobfile.save(job_dir, job, validate=True)
    return job


def runner_export(job_dir: Path, *, status: str = "running", run_no: int | None = None,
                  from_stage: str | None = None, only_stale: bool = False,
                  keep_manual_edits: bool = True) -> None:
    """Phần runner làm trước mỗi khâu: xuất trạng thái và khối run ra job.json."""
    with jobfile.edit(job_dir) as job:
        no = int(run_no or job.get("run_no") or 1)
        job["status"] = status
        job["run_no"] = no
        job["run"] = {"run_no": no, "from_stage": from_stage, "only_stale": only_stale,
                      "keep_manual_edits": keep_manual_edits}


def set_status(job_dir: Path, status: str) -> None:
    with jobfile.edit(job_dir) as job:
        job["status"] = status


def even_words(text: str, start: float, end: float, lang: str) -> list[dict[str, Any]]:
    from dubcore.audio.words import split_words

    tokens = split_words(text, lang)
    if not tokens:
        return []
    step = (end - start) / len(tokens)
    return [{"w": tok, "start": round(start + k * step, 2), "end": round(start + (k + 1) * step, 2)}
            for k, tok in enumerate(tokens)]


def truth_segments(lang: str, duration: float) -> list[dict[str, Any]]:
    """Câu của clip theo ground truth, đúng dạng khâu asr ghi (id từ 1 theo start, words, asr_confidence)."""
    truth = clip_truth(lang)
    out: list[dict[str, Any]] = []
    for i, u in enumerate(sorted(truth["utterances"], key=lambda u: float(u["start"])), start=1):
        start, end = round(float(u["start"]), 2), min(round(float(u["end"]), 2), round(duration, 2))
        out.append({"id": i, "start": start, "end": end, "text": str(u["text"]),
                    "words": even_words(str(u["text"]), start, end, lang), "asr_confidence": 0.95,
                    "flags": {"low_confidence": False}, "_truth_speaker": str(u["speaker"])})
    return out


def write_truth_asr(job_dir: Path, lang: str) -> None:
    """Thay khâu asr bằng ground truth: source_lang, detected_lang và segments như asr ghi."""
    with jobfile.edit(job_dir) as job:
        segs = truth_segments(lang, float(job["duration"]))
        for s in segs:
            s.pop("_truth_speaker", None)
        job["source_lang"] = lang
        job["detected_lang"] = lang
        job["detected_lang_prob"] = 0.99
        job["segments"] = segs


def write_truth_diarize(job_dir: Path, lang: str, ref_min_s: float = 4.0, ref_max_s: float = 10.0) -> None:
    """Thay khâu diarize bằng ground truth người nói: nhãn SPK_n theo tổng thời lượng nói giảm dần, cờ
    overlap, mẫu giọng refs/SPK_n.wav cắt bằng extract_ref_samples và khối speakers như khâu diarize ghi."""
    from dubcore.audio.diarize import overlap_ids
    from dubcore.audio.refs import extract_ref_samples

    job = jobfile.load(job_dir)
    truth = {s["id"]: s["_truth_speaker"] for s in truth_segments(lang, float(job["duration"]))}
    totals: dict[str, float] = {}
    for seg in job["segments"]:
        spk = truth[int(seg["id"])]
        totals[spk] = totals.get(spk, 0.0) + float(seg["end"]) - float(seg["start"])
    order = sorted(totals, key=lambda s: (-totals[s], s))
    label = {spk: f"SPK_{i}" for i, spk in enumerate(order)}
    segments = []
    for seg in job["segments"]:
        seg = dict(seg)
        seg["speaker"] = label[truth[int(seg["id"])]]
        seg["addressee"] = None
        segments.append(seg)
    overlapped = overlap_ids(segments)
    for seg in segments:
        seg["flags"] = {**(seg.get("flags") or {}), "overlap": int(seg["id"]) in overlapped}
    refs = extract_ref_samples(str(job_dir / jobfile.VOCALS), segments, str(job_dir / jobfile.REFS_DIR),
                               min_len=ref_min_s, max_len=ref_max_s)
    speakers: dict[str, Any] = {}
    for spk in order:
        lab = label[spk]
        mine = [s for s in segments if s["speaker"] == lab]
        ref = refs.get(lab) or {}
        speakers[lab] = {
            "name": lab, "gender": ref.get("gender"), "voice_mode": "clone", "voice_id": None,
            "ref_audio": ref.get("ref_audio"), "ref_spans": list(ref.get("spans") or []),
            "ref_duration": ref.get("duration"), "ref_text": ref.get("ref_text"), "ref_lang": lang,
            "ref_source": "auto", "segment_count": len(mine),
            "total_speech": round(sum(float(s["end"]) - float(s["start"]) for s in mine), 2),
        }
    with jobfile.edit(job_dir) as current:
        current["segments"] = segments
        current["speakers"] = speakers
        current["address_matrix"] = None


def api_confirm_speakers(job_dir: Path, names: Mapping[str, str] | None = None,
                         modes: Mapping[str, Mapping[str, Any]] | None = None) -> None:
    """PATCH speakers (tên, giọng) rồi POST speakers/confirm: runner xuất tên và giọng ra job.json."""
    with jobfile.edit(job_dir) as job:
        for i, (label, sp) in enumerate(sorted(job["speakers"].items(),
                                               key=lambda kv: int(kv[0].split("_")[1]))):
            sp["name"] = (names or {}).get(label) or (SPEAKER_NAMES[i] if i < len(SPEAKER_NAMES)
                                                       else f"Nhân vật {i + 1}")
            sp.update(dict((modes or {}).get(label) or {}))


def api_approve_matrix(job_dir: Path, edits: Mapping[tuple[str, str], str] | None = None) -> int:
    """PUT address-matrix (sửa ô, version + 1) rồi POST address-matrix/approve: approved_version = version."""
    with jobfile.edit(job_dir) as job:
        matrix = job["address_matrix"]
        if edits:
            for cell in matrix["cells"]:
                term = edits.get((cell["from"], cell["to"]))
                if term is not None:
                    cell["term"] = term
                    cell["edited"] = term != cell.get("suggested_term")
            matrix["version"] = int(matrix["version"]) + 1
        matrix["approved_version"] = matrix["version"]
        matrix["approved_at"] = APPROVED_AT
        job["status"] = "queued"
        return int(matrix["version"])


def run_inprocess(argv: Sequence[str], env: ContractEnv, profile: str = "dev") -> progress.MemoryChannel:
    """Chạy dubcore.run trong tiến trình này (dựng job_min nhanh, không tốn khởi động Python)."""
    from dubcore.core.run import execute

    channel = progress.MemoryChannel()
    with patched_environ({"DUB_CONFIG": str(env.cfg_path), "DUB_PROFILE": profile}):
        rc = execute([*argv, "--profile", profile], channel)
    if rc != 0:
        err = channel.events[-1] if channel.events else {}
        raise AssertionError(f"dựng job_min: dubcore.run {' '.join(argv)} thoát {rc}: "
                             f"{json.dumps(err, ensure_ascii=False)[:2000]}")
    return channel


class JobMin:
    """Thư mục job tối thiểu, chụp lại TRƯỚC mỗi khâu: input_for("tts") là job đã dịch, chờ khâu tts.

    Thêm hai bản: "done" (sau mix) và "awaiting_speakers" (sau diarize, chưa có ma trận)."""

    def __init__(self, env: ContractEnv, root: Path) -> None:
        self.env = env
        self.root = root
        self.lang = env.lang
        self.snapshots: dict[str, Path] = {}

    def _snap(self, name: str, job_dir: Path) -> None:
        dest = self.root / "snapshots" / name / job_dir.name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(job_dir, dest)
        self.snapshots[name] = dest

    def build(self) -> JobMin:
        work = self.root / "work" / "job_c0ntract"
        if work.exists():
            shutil.rmtree(work)
        clip = MEDIA_DIR / f"clip_30s_{self.lang}.mp4"
        api_initial_job(work, clip, self.env.cfg)
        self._snap("extract", work)
        runner_export(work)
        run_inprocess(["extract", "--job-dir", str(work)], self.env)
        self._snap("separate", work)
        run_inprocess(["separate", "--job-dir", str(work)], self.env)
        self._snap("asr", work)
        write_truth_asr(work, self.lang)
        self._snap("diarize", work)
        write_truth_diarize(work, self.lang)
        set_status(work, "awaiting_speakers")
        self._snap("awaiting_speakers", work)
        api_confirm_speakers(work)
        run_inprocess(["address_suggest", "--job-dir", str(work)], self.env)
        api_approve_matrix(work)
        runner_export(work)
        self._snap("translate", work)
        run_inprocess(["translate", "--job-dir", str(work)], self.env)
        set_status(work, "queued")
        runner_export(work)
        self._snap("tts", work)
        run_inprocess(["tts", "--job-dir", str(work)], self.env)
        self._snap("mix", work)
        run_inprocess(["mix", "--job-dir", str(work)], self.env)
        set_status(work, "completed")
        self._snap("done", work)
        return self

    def input_for(self, name: str, dest_root: Path, *, job_id: str = "job_c0ntract") -> Path:
        """Bản sao của snapshot `name` (tên khâu, "awaiting_speakers" hoặc "done") dưới dest_root."""
        src = self.snapshots[name]
        dest = dest_root / job_id
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(src, dest)
        if job_id != src.name:
            with jobfile.edit(dest) as job:
                job["job_id"] = job_id
        return dest


# ---- chạy dubcore.run như runner ----

@dataclass
class CliRun:
    returncode: int
    events: list[dict[str, Any]]
    bad_lines: list[str]
    elapsed: float
    log_path: Path | None
    cmd: list[str]

    def of(self, kind: str) -> list[dict[str, Any]]:
        return [e for e in self.events if e.get("event") == kind]

    @property
    def last(self) -> dict[str, Any]:
        return self.events[-1] if self.events else {}

    def describe(self) -> str:
        tail = ""
        if self.log_path is not None and self.log_path.is_file():
            tail = self.log_path.read_text(encoding="utf-8", errors="replace")[-3000:]
        return (f"lệnh {' '.join(self.cmd)} thoát {self.returncode}; dòng cuối "
                f"{json.dumps(self.last, ensure_ascii=False)[:1500]}; log:\n{tail}")


def _reader(stream: Any, events: list[dict[str, Any]], bad: list[str],
            on_event: Callable[[dict[str, Any]], None] | None) -> None:
    for raw in iter(stream.readline, b""):
        line = raw.decode("utf-8", errors="replace")
        if not line.strip():
            continue
        ev = progress.parse_event(line)
        if ev is None:
            bad.append(line.rstrip("\n"))
            continue
        events.append(ev)
        if on_event is not None:
            on_event(ev)


class CliProcess:
    """Tiến trình con dubcore.run như runner khởi chạy: stdout là kênh tiến độ (pipe), stderr ghi thẳng vào
    logs/{lệnh}.log của job, nhóm tiến trình riêng để huỷ bằng SIGTERM cả nhóm."""

    def __init__(self, cmd: Sequence[str], env: Mapping[str, str], log_path: Path | None,
                 cwd: Path | None = None) -> None:
        self.cmd = list(cmd)
        self.log_path = log_path
        self.events: list[dict[str, Any]] = []
        self.bad: list[str] = []
        self._cond = threading.Condition()
        if log_path is not None:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log = open(log_path, "ab")   # noqa: SIM115 (đóng ở wait())
        else:
            self._log = open(os.devnull, "wb")  # noqa: SIM115
        self.t0 = time.monotonic()
        self.proc = subprocess.Popen(self.cmd, stdout=subprocess.PIPE, stderr=self._log, env=dict(env),
                                     cwd=str(cwd) if cwd else None, start_new_session=True)
        self._thread = threading.Thread(target=_reader, args=(self.proc.stdout, self.events, self.bad,
                                                              self._notify), daemon=True)
        self._thread.start()

    def _notify(self, _ev: dict[str, Any]) -> None:
        with self._cond:
            self._cond.notify_all()

    def wait_event(self, pred: Callable[[dict[str, Any]], bool], timeout: float) -> dict[str, Any] | None:
        """Chờ tới khi có sự kiện thoả pred (hoặc tiến trình đã thoát / hết giờ)."""
        deadline = time.monotonic() + timeout
        with self._cond:
            while True:
                for ev in self.events:
                    if pred(ev):
                        return ev
                if self.proc.poll() is not None and not self._thread.is_alive():
                    return None
                left = deadline - time.monotonic()
                if left <= 0:
                    return None
                self._cond.wait(min(left, 0.05))

    def terminate_group(self) -> float:
        """SIGTERM cho cả nhóm tiến trình như runner; trả thời điểm gửi."""
        t = time.monotonic()
        with contextlib.suppress(ProcessLookupError):
            os.killpg(self.proc.pid, signal.SIGTERM)
        return t

    def wait(self, timeout: float) -> CliRun:
        try:
            self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(self.proc.pid, signal.SIGKILL)
            self.proc.wait()
            raise
        finally:
            self._thread.join(timeout=10)
            self._log.close()
        return CliRun(self.proc.returncode, list(self.events), list(self.bad), time.monotonic() - self.t0,
                      self.log_path, self.cmd)

    def group_alive(self) -> bool:
        """Nhóm tiến trình còn thành viên (ví dụ ffmpeg mồ côi) không."""
        try:
            os.killpg(self.proc.pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True


def dubcore_cmd(python: str, command: str, *args: str) -> list[str]:
    return [python, "-m", "dubcore.run", command, *args]


def run_cli(python: str, command: str, args: Sequence[str], env: Mapping[str, str], job_dir: Path | None,
            timeout: float = 600.0, log_name: str | None = None) -> CliRun:
    """Chạy một lệnh dubcore.run tới khi xong; stderr vào logs/{lệnh}.log của job (như runner)."""
    log_path = (job_dir / jobfile.log_rel(log_name or command)) if job_dir is not None else None
    proc = CliProcess(dubcore_cmd(python, command, *args), env, log_path, cwd=job_dir)
    return proc.wait(timeout)


def part_files(root: Path) -> list[str]:
    """File tạm .part còn sót dưới root (sau khi huỷ, hay khi khâu xong)."""
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() and ".part" in p.name)


def snapshot_files(root: Path, pattern: str = "*") -> dict[str, tuple[int, bytes]]:
    """{đường dẫn tương đối: (mtime_ns, nội dung)} để biết file nào bị ghi lại."""
    out: dict[str, tuple[int, bytes]] = {}
    for p in sorted(root.glob(pattern)):
        if p.is_file():
            out[str(p.relative_to(root))] = (p.stat().st_mtime_ns, p.read_bytes())
    return out


# ---- đo audio ----

@dataclass(frozen=True)
class WavProps:
    samplerate: int
    channels: int
    subtype: str
    frames: int
    peak: float
    finite: bool
    lead_s: float          # lặng đầu (ngưỡng 40 dB dưới đỉnh như speech_span)
    tail_s: float          # lặng cuối
    span_s: float          # speech_span

    @property
    def duration(self) -> float:
        return self.frames / float(self.samplerate) if self.samplerate else 0.0


def wav_props(path: Path | str, top_db: float = 40.0) -> WavProps:
    info = sf.info(str(path))
    wav, sr = sf.read(str(path), dtype="float32", always_2d=False)
    x = np.asarray(wav, dtype=np.float32)
    finite = bool(np.isfinite(x).all())
    peak = float(np.max(np.abs(x))) if x.size else 0.0
    start, end = speech_bounds(x, int(sr), top_db) if x.size else (0, 0)
    n = x.shape[0] if x.ndim else 0
    return WavProps(samplerate=int(info.samplerate), channels=int(info.channels), subtype=str(info.subtype),
                    frames=int(info.frames), peak=peak, finite=finite, lead_s=start / sr,
                    tail_s=max(0, n - end) / sr, span_s=max(0, end - start) / sr)


def band_level_db(x: np.ndarray, sr: int, t0: float, t1: float, f_lo: float, f_hi: float) -> float:
    """Năng lượng (dB) trong dải [f_lo, f_hi) Hz của đoạn [t0, t1) giây (tín hiệu mono)."""
    seg = np.asarray(x[int(t0 * sr):int(t1 * sr)], dtype=np.float64)
    if seg.ndim > 1:
        seg = seg.mean(axis=1)
    if seg.size == 0:
        return -200.0
    spec = np.abs(np.fft.rfft(seg * np.hanning(seg.size))) ** 2
    freqs = np.fft.rfftfreq(seg.size, 1.0 / sr)
    band = spec[(freqs >= f_lo) & (freqs < f_hi)]
    return float(10 * np.log10(band.sum() / max(1, seg.size) + 1e-20))


def ffprobe(path: Path | str) -> dict[str, Any]:
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                          str(path)], check=True, capture_output=True, text=True).stdout
    data: dict[str, Any] = json.loads(out)
    return data


def ebur128_measure(path: Path | str) -> dict[str, float]:
    """Độ to tích hợp (LUFS) và true peak (dBTP) bằng máy đo ebur128=peak=true của ffmpeg (EBU R128), đọc bằng
    bộ phân tích riêng của bộ kiểm thử. Lượt phân tích của loudnorm (input_i) lệch tới 0,5 LU trên clip 30 s
    so với ebur128 và một bản BS.1770 độc lập nên không dùng làm thước đo."""
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-i", str(path), "-af", "ebur128=peak=true",
           "-f", "null", "-"]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    summary = proc.stderr[proc.stderr.rfind("Summary:"):]
    i = re.search(r"I:\s*(-?[\d.]+|-inf)\s*LUFS", summary)
    tp = re.search(r"Peak:\s*(-?[\d.]+|-inf)\s*dBFS", summary)
    if i is None or tp is None:
        raise AssertionError(f"không đọc được kết quả ebur128 của {path}: {summary[-500:]}")
    return {"i": float(i.group(1)), "tp": float(tp.group(1))}


class ProgressRecorder:
    """ProgressFn ghi lại (tỉ lệ, thông điệp) và kiểm kiểu ngay khi được gọi."""

    def __init__(self) -> None:
        self.calls: list[tuple[float, str | None]] = []

    def __call__(self, fraction: float, message: str | None = None) -> None:
        assert isinstance(fraction, (int, float)) and not isinstance(fraction, bool), fraction
        assert -1e-6 <= float(fraction) <= 1.0 + 1e-6, f"tiến độ ngoài [0, 1]: {fraction}"
        assert message is None or isinstance(message, str), message
        self.calls.append((float(fraction), message))


__all__ = [
    "ADAPTER_ENV", "APPROVED_AT", "AUDIO_OUT_STAGES", "CONFIG_PATH", "HEAVY_MODULES", "HINTS", "ISO_639_1",
    "JOB_SUBDIRS", "LANG_ENV", "LIGHT_KEYS", "MEDIA_DIR", "NO_GPU_ENV", "PARENT_STAGE", "PROFILE_ENV",
    "PROTOCOLS",
    "REPO_ROOT", "SIGTERM_LIMIT_S", "STAGE_NAMES", "SYSTEM_CSV_ENV", "AdapterCase", "AdapterHints",
    "CliProcess", "CliRun", "ContractEnv", "ContractMedia", "JobMin", "ProgressRecorder", "Resolution",
    "WavProps", "all_resolutions", "api_approve_matrix", "api_confirm_speakers", "api_initial_job",
    "band_level_db", "best_resolution", "block_device", "build_media", "clip_truth", "cli_python",
    "cli_skip_reason", "cuda_available", "current_envs", "discover", "dubcore_cmd", "even_words", "ffprobe",
    "ebur128_measure", "hints_for", "make_contract_env", "media_manifest", "missing_models", "model_paths",
    "needs_cuda", "new_id", "oom_retry_python", "part_files", "patched_environ", "run_cli", "run_inprocess",
    "runner_export",
    "runtime_skip_reason", "set_status", "snapshot_files", "split_keys", "truth_segments", "wav_props",
    "write_truth_asr", "write_truth_diarize",
]
