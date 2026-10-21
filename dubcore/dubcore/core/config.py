"""Nạp configs/pipeline.yaml: gộp includes, mở rộng biến môi trường, tuỳ chọn job mặc định.

Chuỗi trong YAML được mở rộng đệ quy theo cú pháp shell: ``${VAR}`` và ``${VAR:-mặc định}`` (mặc định
dùng khi biến chưa đặt hoặc rỗng; mặc định được phép lồng ``${...}``). DUB_DATA_DIR mặc định là /data và
DUB_VENVS_DIR mặc định là /opt/venvs khi chưa đặt (bố cục trong Docker). Biến khác chưa đặt mà không có
mặc định thì báo INVALID_ADAPTER_PARAMS, không âm thầm thay bằng chuỗi rỗng.

File cấu hình: biến DUB_CONFIG, nếu không có thì <gốc repo>/configs/pipeline.yaml (gốc repo lấy từ
DUB_ROOT hoặc suy từ vị trí gói khi cài -e).
"""

from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any, Mapping

from dubcore.core.interfaces import AdapterError

ENV_DEFAULTS: dict[str, str] = {"DUB_DATA_DIR": "/data", "DUB_VENVS_DIR": "/opt/venvs"}
DEFAULT_PROFILE = "gpu12"

# Giá trị mặc định của options (06-hợp-đồng-api, Schema Job); adapter lấy từ khối stages của cấu hình.
DEFAULT_MAX_CHARS_PER_SECOND = 17
DEFAULT_MIN_FILL = 0.85  # vi_min_syllables = ceil(min_fill × vi_max_syllables) (docs/adr/0993, 1008)
DEFAULT_DURATION_MODE = 2
DEFAULT_RUN: dict[str, Any] = {"run_no": 1, "from_stage": None, "only_stale": False,
                               "keep_manual_edits": True}


def repo_root() -> Path:
    """Gốc repo: biến DUB_ROOT, nếu không có thì suy từ vị trí gói (dubcore/dubcore/core/config.py)."""
    env = os.environ.get("DUB_ROOT")
    if env:
        return Path(env).expanduser().resolve()
    return Path(__file__).resolve().parents[3]


def default_config_path() -> Path:
    env = os.environ.get("DUB_CONFIG")
    if env:
        return Path(env).expanduser()
    return repo_root() / "configs" / "pipeline.yaml"


def default_profile() -> str:
    """Profile mặc định: biến DUB_PROFILE, không có thì gpu12 (docs/dev/conventions.md mục 4)."""
    return os.environ.get("DUB_PROFILE") or DEFAULT_PROFILE


def deep_merge(base: Mapping[str, Any], over: Mapping[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(dict(base))
    for k, v in over.items():
        if isinstance(v, Mapping) and isinstance(out.get(k), Mapping):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


# ---- Mở rộng biến môi trường ----

def _is_name_start(ch: str) -> bool:
    return ch == "_" or ("A" <= ch <= "Z") or ("a" <= ch <= "z")


def _is_name_char(ch: str) -> bool:
    return _is_name_start(ch) or ch.isdigit()


def _closing_brace(s: str, i: int) -> int:
    """Vị trí dấu } khớp, bắt đầu quét từ i (bên trong ${...}), tính cả ${ lồng nhau."""
    depth = 1
    while i < len(s):
        if s.startswith("${", i):
            depth += 1
            i += 2
            continue
        if s[i] == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _expand_str(s: str, env: Mapping[str, str]) -> str:
    out: list[str] = []
    i = 0
    while i < len(s):
        j = s.find("${", i)
        if j < 0:
            out.append(s[i:])
            break
        out.append(s[i:j])
        k = j + 2
        if k >= len(s) or not _is_name_start(s[k]):
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"cấu hình: tên biến sai trong {s!r}")
        n = k
        while n < len(s) and _is_name_char(s[n]):
            n += 1
        name = s[k:n]
        default: str | None = None
        if s.startswith(":-", n):
            end = _closing_brace(s, n + 2)
            if end < 0:
                raise AdapterError("INVALID_ADAPTER_PARAMS", f"cấu hình: thiếu dấu }} trong {s!r}")
            default = s[n + 2:end]
        elif n < len(s) and s[n] == "}":
            end = n
        else:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"cấu hình: cú pháp biến sai trong {s!r}")
        value = env.get(name)
        if value:
            out.append(value)
        elif default is not None:
            out.append(_expand_str(default, env))
        elif name in ENV_DEFAULTS:
            out.append(ENV_DEFAULTS[name])
        else:
            raise AdapterError("INVALID_ADAPTER_PARAMS",
                               f"cấu hình: biến môi trường {name} chưa đặt và không có giá trị mặc định",
                               variable=name)
        i = end + 1
    return "".join(out)


def expand_env(value: Any, env: Mapping[str, str] | None = None) -> Any:
    """Mở rộng đệ quy ${VAR} và ${VAR:-mặc định} trong mọi chuỗi của value (khoá giữ nguyên)."""
    environ: Mapping[str, str] = os.environ if env is None else env
    if isinstance(value, str):
        return _expand_str(value, environ) if "${" in value else value
    if isinstance(value, Mapping):
        return {k: expand_env(v, environ) for k, v in value.items()}
    if isinstance(value, list):
        return [expand_env(v, environ) for v in value]
    if isinstance(value, tuple):
        return tuple(expand_env(v, environ) for v in value)
    return value


# ---- Nạp cấu hình ----

def _read_yaml(path: Path) -> dict[str, Any]:
    import yaml  # pyyaml là phụ thuộc của lõi

    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"không đọc được cấu hình {path}: {e}") from e
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"cấu hình {path} sai cú pháp YAML: {e}") from e
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"cấu hình {path} phải là một mapping YAML")
    return data


def load_config(path: str | Path | None = None, *, expand: bool = True,
                env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Đọc pipeline.yaml rồi gộp các file trong includes (cùng thư mục; file chưa có thì bỏ qua),
    sau đó mở rộng biến môi trường trong mọi chuỗi. path=None thì dùng default_config_path()."""
    p = Path(path) if path is not None else default_config_path()
    cfg = _read_yaml(p)
    includes = cfg.pop("includes", None) or []
    if not isinstance(includes, list):
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"{p}: includes phải là danh sách tên file")
    for inc in includes:
        q = p.parent / str(inc)
        if q.exists():
            cfg = deep_merge(cfg, _read_yaml(q))
    for key in ("envs", "stages", "presets", "profiles"):
        if key in cfg and not isinstance(cfg[key], Mapping):
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"{p}: mục {key} phải là mapping")
    return expand_env(cfg, env) if expand else cfg


def config_fingerprint(path: str | Path | None = None) -> tuple[tuple[str, int, int], ...]:
    """Dấu (tên, mtime_ns, cỡ) của pipeline.yaml và mọi file YAML cùng thư mục (nơi đặt includes). Tiến trình
    sống lâu (worker, API) so dấu này để đọc lại cấu hình khi file đổi mà không phải khởi động lại."""
    p = Path(path) if path is not None else default_config_path()
    files = {p, *p.parent.glob("*.yaml"), *p.parent.glob("*.yml")}
    marks = []
    for f in sorted(files):
        try:
            st = f.stat()
        except OSError:  # include chưa có hoặc vừa bị xoá
            continue
        marks.append((f.name, st.st_mtime_ns, st.st_size))
    return tuple(marks)


def default_paths(cfg: Mapping[str, Any]) -> dict[str, str]:
    """Thư mục dữ liệu cho cfg["paths"] của khâu: khối paths của cấu hình, thiếu thì suy từ DUB_DATA_DIR."""
    data_dir = os.environ.get("DUB_DATA_DIR") or ENV_DEFAULTS["DUB_DATA_DIR"]
    base = {"data_dir": data_dir, "jobs_dir": f"{data_dir}/jobs", "voices_dir": f"{data_dir}/voices",
            "models_dir": str(cfg.get("models_dir") or f"{data_dir}/models")}
    paths = cfg.get("paths") or {}
    return {**base, **{str(k): str(v) for k, v in paths.items()}}


def profile_device(cfg: Mapping[str, Any], profile: str) -> str:
    """Thiết bị mặc định của profile (khoá device của profile; không khai thì cuda)."""
    prof = (cfg.get("profiles") or {}).get(profile) or {}
    return str(prof.get("device") or "cuda")


# ---- Tuỳ chọn job ----

def default_job_options(cfg: Mapping[str, Any]) -> dict[str, Any]:
    """options mặc định của job (06-hợp-đồng-api, Schema Job). tts.adapter và translation.adapter là
    adapter của khối stages gốc trong cấu hình (API điền lúc tạo job nếu thiếu)."""
    stages = cfg.get("stages") or {}
    return {
        "source_lang": "auto",
        "diarize": {"enabled": True, "min_speakers": None, "max_speakers": None},
        "translation": {"adapter": (stages.get("translate") or {}).get("adapter"),
                        "max_chars_per_second": DEFAULT_MAX_CHARS_PER_SECOND, "min_fill": DEFAULT_MIN_FILL,
                        "glossary": []},
        "tts": {"adapter": (stages.get("tts") or {}).get("adapter"), "duration_mode": DEFAULT_DURATION_MODE,
                "default_voice": "clone"},
        "mix": {"ducking_db": -12, "max_atempo": 1.3, "burn_subtitles": False},
    }


def with_default_options(cfg: Mapping[str, Any], options: Mapping[str, Any] | None) -> dict[str, Any]:
    """Gộp sâu options của job lên options mặc định (khoá lạ của job được giữ)."""
    return deep_merge(default_job_options(cfg), options or {})


def with_default_run(run: Mapping[str, Any] | None, run_no: int | None = None) -> dict[str, Any]:
    """Khối run của job.json kèm mặc định: from_stage null, only_stale false, keep_manual_edits true."""
    base = dict(DEFAULT_RUN)
    if run_no is not None:
        base["run_no"] = run_no
    return deep_merge(base, run or {})


__all__ = [
    "DEFAULT_MIN_FILL", "DEFAULT_PROFILE", "DEFAULT_RUN", "ENV_DEFAULTS", "config_fingerprint", "deep_merge",
    "default_config_path",
    "default_job_options", "default_paths", "default_profile", "expand_env", "load_config", "profile_device",
    "repo_root", "with_default_options", "with_default_run",
]
