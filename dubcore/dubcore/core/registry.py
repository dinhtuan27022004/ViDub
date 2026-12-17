"""Đăng ký adapter, nạp cấu hình, gộp profile/preset/tuỳ chọn job/oom_fallback, dựng lệnh tiến trình con
theo venv của adapter và mô tả adapter cho GET /system/capabilities (canon mục 19).

Bản triển khai code khung ``dubcore/core/registry.py``; ``dubcore.registry`` là bí danh. Khác code khung
(ghi trong docs/adr): load_config nằm ở dubcore.core.config (mở rộng ${VAR}); override_stage áp cùng quy tắc
cho bước con như asr.align (0104); MANIFEST có adapter mock của profile dev; thêm preview_command,
validate_command, caps_to_dict và import_errors cho runner, selfcheck và API.
"""

from __future__ import annotations

import copy
import importlib
import os
import re
from dataclasses import dataclass, fields, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence, TypeVar

from dubcore.core.config import deep_merge
from dubcore.core.config import load_config as _load_config
from dubcore.core.interfaces import TASK_STAGE, Adapter, AdapterError, Capabilities, Stage, as_stage

C = TypeVar("C", bound=type)


@dataclass(frozen=True)
class AdapterSpec:
    stage: Stage
    name: str
    cls: type
    venv: str                          # khoá trong mục envs của YAML
    requires_env: tuple[str, ...] = ()


_REGISTRY: dict[tuple[Stage, str], AdapterSpec] = {}
_IMPORT_ERRORS: dict[str, str] = {}    # module -> lỗi import gần nhất (cho selfcheck)

# Import lười "khâu.tên" -> module. Module adapter KHÔNG import torch ở mức module,
# nên API (venv core) đọc được capabilities mà không cần thư viện model.
MANIFEST: dict[str, str] = {
    "extract.ffmpeg_extract": "dubcore.adapters.extract.ffmpeg_extract",
    "separate.demucs": "dubcore.adapters.separate.demucs",
    "separate.roformer": "dubcore.adapters.separate.roformer",
    "asr.faster_whisper": "dubcore.adapters.asr.faster_whisper",
    "align.whisperx_align": "dubcore.adapters.asr.whisperx_align",
    "diarize.pyannote": "dubcore.adapters.diarize.pyannote",
    "diarize.single_speaker": "dubcore.adapters.diarize.single_speaker",
    "diarize.nemotron3": "dubcore.adapters.diarize.nemotron3",
    "diarize.moss": "dubcore.adapters.diarize.moss",
    "translate.qwen25_hf": "dubcore.adapters.translate.qwen25_hf",
    "translate.qwen25_gguf": "dubcore.adapters.translate.qwen25_gguf",
    "translate.nllb200": "dubcore.adapters.translate.nllb200",
    "translate.llm_api": "dubcore.adapters.translate.llm_api",
    "tts.indextts2_vi": "dubcore.adapters.tts.indextts",
    "tts.indextts25_base": "dubcore.adapters.tts.indextts",
    "tts.indextts25_vi": "dubcore.adapters.tts.indextts",
    "tts.f5tts_vi": "dubcore.adapters.tts.f5tts_vi",
    "tts.vixtts": "dubcore.adapters.tts.vixtts",
    "tts.mms_tts_vie": "dubcore.adapters.tts.mms_tts_vie",
    "mix.ffmpeg_mix": "dubcore.adapters.mix.ffmpeg_mix",
    # Adapter giả của profile dev (CI, test, laptop không GPU; docs/dev/conventions.md mục 4).
    "separate.mock": "dubcore.adapters.mock.separate",
    "asr.mock": "dubcore.adapters.mock.asr",
    "align.mock": "dubcore.adapters.mock.align",
    "diarize.mock": "dubcore.adapters.mock.diarize",
    "translate.mock": "dubcore.adapters.mock.translate",
    "tts.mock": "dubcore.adapters.mock.tts",
}

# Khâu mà job tự chọn adapter qua options (canon mục 19). Giá trị là tên preset; preset mặc định
# của một adapter trùng tên adapter. Các khâu khác chọn bằng cấu hình máy chủ, không lộ ra web.
JOB_OPTION_ADAPTER: dict[Stage, tuple[str, str]] = {
    Stage.TTS: ("tts", "adapter"),
    Stage.TRANSLATE: ("translation", "adapter"),
}
_SEG_ID = re.compile(r"seg_\d{5}")
PREVIEW_TASK = "preview"               # nghe thử: --task-file thay cho --job-dir, chạy bằng adapter tts


def register(stage: Stage | str, name: str, *, venv: str,
             requires_env: tuple[str, ...] = ()) -> Callable[[C], C]:
    st = as_stage(stage)

    def deco(cls: C) -> C:
        old = _REGISTRY.get((st, name))
        if old is not None and old.cls.__qualname__ != cls.__qualname__:
            raise ValueError(f"trùng tên adapter {st.value}.{name}")
        cls.name = name   # type: ignore[attr-defined]
        cls.stage = st    # type: ignore[attr-defined]
        _REGISTRY[(st, name)] = AdapterSpec(st, name, cls, venv, requires_env)
        return cls

    return deco


def get_spec(stage: Stage | str, name: str, module: str | None = None) -> AdapterSpec:
    st = as_stage(stage)
    key = (st, name)
    if key not in _REGISTRY:
        mod = module or MANIFEST.get(f"{st.value}.{name}")
        if mod is None:
            raise AdapterError("ADAPTER_NOT_FOUND", f"{st.value}.{name}")
        try:
            importlib.import_module(mod)  # decorator chạy khi import
        except ImportError as e:
            _IMPORT_ERRORS[mod] = f"{type(e).__name__}: {e}"
            raise AdapterError("ADAPTER_NOT_FOUND", f"{mod}: {e}") from e
        if key not in _REGISTRY:
            raise AdapterError("ADAPTER_NOT_FOUND", f"{mod} không đăng ký {st.value}.{name}")
    return _REGISTRY[key]


def create(stage: Stage | str, name: str, params: Mapping[str, Any] | None = None,
           module: str | None = None) -> Adapter:
    """Tạo adapter, CHƯA nạp model. load() gọi trong tiến trình con của đúng venv."""
    spec = get_spec(stage, name, module)
    missing = [k for k in spec.requires_env if not os.environ.get(k)]
    if missing:
        raise AdapterError("MODEL_LOAD_FAILED", "thiếu biến môi trường", missing=missing)
    try:
        return spec.cls(**dict(params or {}))
    except TypeError as e:  # sai tên tham số trong YAML
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"{spec.stage.value}.{name}: {e}") from e


def create_from_config(stage: Stage | str, stage_cfg: Mapping[str, Any]) -> Adapter:
    return create(stage, stage_cfg["adapter"], stage_cfg.get("params"), stage_cfg.get("module"))


def list_specs(stage: Stage | str | None = None) -> list[AdapterSpec]:
    """Mọi adapter khai báo trong MANIFEST (cho selfcheck và trang benchmark)."""
    for mod in sorted(set(MANIFEST.values())):
        try:
            importlib.import_module(mod)
            _IMPORT_ERRORS.pop(mod, None)
        except Exception as e:  # selfcheck của venv sẽ báo lỗi cụ thể (xem import_errors())
            _IMPORT_ERRORS[mod] = f"{type(e).__name__}: {e}"
            continue
    st = as_stage(stage) if stage is not None else None
    return [s for s in _REGISTRY.values() if st is None or s.stage is st]


def import_errors() -> dict[str, str]:
    """Module adapter import lỗi trong lần list_specs()/get_spec() gần nhất: module -> thông điệp."""
    return dict(_IMPORT_ERRORS)


def _is_sub_stage(new: Any, old: Any) -> bool:
    """Khối con có adapter riêng (bước con asr.align, khối disabled, oom_fallback đổi adapter)."""
    return (isinstance(new, Mapping) and isinstance(old, Mapping)
            and ("adapter" in new or "adapter" in old))


def override_stage(st: Mapping[str, Any], over: Mapping[str, Any]) -> dict[str, Any]:
    """Đổi sang adapter khác thì bỏ params cũ, tránh truyền nhầm tham số giữa hai model. Quy tắc áp cả
    cho khối con có adapter riêng (ví dụ profile dev đổi asr.align sang mock thì bỏ params WhisperX)."""
    if "adapter" in over and over["adapter"] != st.get("adapter"):
        st = {k: v for k, v in st.items() if k not in ("params", "oom_fallback")}
    plain = {k: v for k, v in over.items() if not _is_sub_stage(v, st.get(k))}
    out = deep_merge(st, plain)
    for k, v in over.items():
        if k not in plain:
            out[k] = override_stage(st[k], v)
    return out


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    """Đọc pipeline.yaml, gộp includes và mở rộng ${VAR} (xem dubcore.core.config.load_config)."""
    return _load_config(path)


def resolve_stage(cfg: Mapping[str, Any], stage: Stage | str, profile: str, oom_level: int = 0,
                  preset: str | None = None,
                  job_options: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Cấu hình cuối = gốc -> profile -> preset (tham số CLI, hoặc options.tts.adapter /
    options.translation.adapter của job) -> chế độ tắt (diarize.enabled=false) -> oom_fallback."""
    st_enum = as_stage(stage)
    key = st_enum.value
    if key not in cfg.get("stages", {}):
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"cấu hình thiếu stages.{key}")
    if profile not in cfg.get("profiles", {}):
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"không có profile {profile}")
    base = cfg["stages"][key]
    st = copy.deepcopy(dict(base))
    prof = (cfg["profiles"][profile] or {}).get("stages", {}).get(key)
    if prof:
        st = override_stage(st, prof)
    if preset is None and job_options and st_enum in JOB_OPTION_ADAPTER:
        group, field_name = JOB_OPTION_ADAPTER[st_enum]
        preset = (job_options.get(group) or {}).get(field_name)
    presets = cfg.get("presets", {}).get(key, {})
    if preset is not None and not (preset == base.get("adapter") and preset not in presets):
        if preset not in presets:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"preset {preset} không có cho {key}")
        st = override_stage(st, presets[preset])
    if st_enum is Stage.DIARIZE and job_options is not None \
            and not (job_options.get("diarize") or {}).get("enabled", True):
        st = override_stage(st, st.get("disabled") or {"adapter": "single_speaker", "params": {}})
    if oom_level > 0 and "oom_fallback" in st:
        st = override_stage(st, st["oom_fallback"])
    for k in ("oom_fallback", "disabled"):
        st.pop(k, None)
    return st


def validate_command(name: Stage | str, segments: Sequence[str] | None = None) -> tuple[Stage, str, bool]:
    """Kiểm tên khâu/tác vụ và danh sách câu như stage_command: trả (khâu, nhãn, là tác vụ lẻ)."""
    stage = as_stage(name)
    label = name.value if isinstance(name, Stage) else name
    is_task = label in TASK_STAGE
    if is_task and not segments and label != "address_suggest":   # address_suggest chạy cả job
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"{label} cần danh sách segments")
    if segments and not is_task:
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"--segments chỉ dùng cho {sorted(TASK_STAGE)}")
    bad = [s for s in segments or [] if not _SEG_ID.fullmatch(s)]
    if bad:
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"id câu sai dạng: {bad}")
    return stage, label, is_task


def stage_command(cfg: Mapping[str, Any], name: Stage | str, job_dir: Path, profile: str,
                  oom_level: int = 0, preset: str | None = None, adapter: str | None = None,
                  segments: Sequence[str] | None = None,
                  job_options: Mapping[str, Any] | None = None) -> list[str]:
    """Lệnh tiến trình con, ví dụ envs/f5tts/bin/python -m dubcore.run tts --job-dir ...
    name là tên khâu (tts) hoặc tác vụ lẻ (synthesize, retranslate, address_suggest, shorten; canon mục 10).
    job_options đọc từ job.json; dubcore.run gọi resolve_stage với cùng job_options nên hai phía chọn
    cùng adapter."""
    stage, label, _ = validate_command(name, segments)
    st = resolve_stage(cfg, stage, profile, oom_level, preset, job_options)
    spec = get_spec(stage, adapter or st["adapter"], st.get("module"))
    for sub_stage, sub in st.items():  # bước con (asr.align) phải cùng venv để chạy chung tiến trình
        if isinstance(sub, Mapping) and "adapter" in sub:
            if get_spec(sub_stage, sub["adapter"], sub.get("module")).venv != spec.venv:
                raise AdapterError("INVALID_ADAPTER_PARAMS", f"{sub_stage} khác venv với {stage.value}")
    env = cfg.get("envs", {}).get(spec.venv)
    if not env:
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"mục envs thiếu venv {spec.venv}")
    cmd = [env["python"], "-m", "dubcore.run", label, "--job-dir", str(job_dir), "--profile", profile]
    if oom_level:
        cmd += ["--oom-level", str(oom_level)]
    if preset:
        cmd += ["--preset", preset]
    if adapter:
        cmd += ["--adapter", adapter]
    if segments:
        cmd += ["--segments", ",".join(segments)]
    return cmd


def preview_command(cfg: Mapping[str, Any], task_file: Path, profile: str, oom_level: int = 0,
                    preset: str | None = None) -> list[str]:
    """Lệnh nghe thử: <venv>/bin/python -m dubcore.run preview --task-file ... --profile ... [--preset].
    preset là tên adapter TTS ghi trong file task (khoá "adapter"); venv chọn theo adapter đó."""
    st = resolve_stage(cfg, Stage.TTS, profile, oom_level, preset)
    spec = get_spec(Stage.TTS, st["adapter"], st.get("module"))
    env = cfg.get("envs", {}).get(spec.venv)
    if not env:
        raise AdapterError("INVALID_ADAPTER_PARAMS", f"mục envs thiếu venv {spec.venv}")
    cmd = [env["python"], "-m", "dubcore.run", PREVIEW_TASK, "--task-file", str(task_file),
           "--profile", profile]
    if oom_level:
        cmd += ["--oom-level", str(oom_level)]
    if preset:
        cmd += ["--preset", preset]
    return cmd


def venv_available(cfg: Mapping[str, Any], spec: AdapterSpec) -> bool:
    """available=false trên web khi venv của adapter chưa dựng (canon mục 19)."""
    env = cfg.get("envs", {}).get(spec.venv)
    return bool(env) and Path(env["python"]).exists()


def caps_to_dict(caps: Capabilities) -> dict[str, Any]:
    """Capabilities -> dict JSON được (frozenset thành list đã sắp, Enum thành giá trị)."""
    def conv(v: Any) -> Any:
        if isinstance(v, Enum):
            return v.value
        if isinstance(v, (frozenset, set)):
            return sorted(conv(x) for x in v)
        if isinstance(v, tuple):
            return [conv(x) for x in v]
        return v

    if not is_dataclass(caps):
        return {}
    return {f.name: conv(getattr(caps, f.name)) for f in fields(caps)}


def describe_stage(cfg: Mapping[str, Any], stage: Stage | str,
                   profile: str = "gpu12") -> list[dict[str, Any]]:
    """Mục "adapters" của GET /system/capabilities (canon mục 19): khối gốc và mọi preset của khâu.
    Chỉ dựng adapter để đọc capabilities, không load, nên chạy được trong venv core."""
    st_enum = as_stage(stage)
    names = [cfg["stages"][st_enum.value]["adapter"], *cfg.get("presets", {}).get(st_enum.value, {})]
    out: list[dict[str, Any]] = []
    for name in dict.fromkeys(names):  # bỏ trùng, giữ thứ tự
        try:
            st = resolve_stage(cfg, st_enum, profile, preset=name)
            spec = get_spec(st_enum, st["adapter"], st.get("module"))
            caps = create_from_config(st_enum, st).capabilities
        except AdapterError as e:
            out.append({"name": name, "available": False, "reason": e.code})
            continue
        item: dict[str, Any] = {"name": name, "adapter": spec.name, "languages": sorted(caps.languages),
                                "license": caps.license, "available": venv_available(cfg, spec)}
        if st_enum is Stage.TTS:
            # module chuẩn của dubcore.duration (bí danh); import trong hàm để venv core không nạp numpy sớm
            from dubcore.tts.duration import (
                duration_factor_range,
                policy_from_options,
                supported_duration_modes,
            )
            tts_caps: Any = caps
            budget = policy_from_options(st, {}).max_total_speedup
            item.update(clone=tts_caps.clone, needs_ref_text=tts_caps.needs_ref_text,
                        duration_modes=supported_duration_modes(tts_caps),
                        duration_factor_range=list(duration_factor_range(tts_caps, budget)))
        out.append(item)
    return out

# Đã chạy thử trong bộ nhớ (Python 3.11) với adapter giả và configs/pipeline.yaml:
#   stage_command(cfg, "tts", Path("/data/jobs/job_7k2m9qxa"), "gpu12", 1, "f5tts_vi")
#   -> ['<venvs>/f5tts/bin/python', '-m', 'dubcore.run', 'tts', '--job-dir', '/data/jobs/job_7k2m9qxa',
#       '--profile', 'gpu12', '--oom-level', '1', '--preset', 'f5tts_vi']
#   stage_command(cfg, "synthesize", ..., segments=["seg_00012", "seg_00015"],
#                 job_options={"tts": {"adapter": "f5tts_vi"}})
#   -> ['<venvs>/f5tts/bin/python', '-m', 'dubcore.run', 'synthesize', ...,
#       '--segments', 'seg_00012,seg_00015']
#   diarize với options.diarize.enabled=false -> venv core, adapter single_speaker, không đòi HF_TOKEN.
#   translate --oom-level 1 -> venv gguf; retranslate -> venv llm; profile cpu_debug: tts -> venv llm.
#   Preset lạ, profile lạ, synthesize thiếu segments, --segments cho khâu thường, id "12"
#   -> INVALID_ADAPTER_PARAMS.
#   describe_stage(cfg, "tts"): f5tts_vi duration_factor_range [0.77, 1.43]; indextts25_vi duration_modes
#   [1, 2, 3]; available=false khi venv chưa dựng. Kiểm lại trong dubcore/tests/test_core_registry.py.


__all__ = [
    "JOB_OPTION_ADAPTER", "MANIFEST", "PREVIEW_TASK", "AdapterSpec", "caps_to_dict", "create",
    "create_from_config", "deep_merge", "describe_stage", "get_spec", "import_errors", "list_specs",
    "load_config", "override_stage", "preview_command", "register", "resolve_stage", "stage_command",
    "validate_command", "venv_available",
]
