"""Kiểm thử chung cho mọi adapter, tầng tĩnh (không nạp model): import nhẹ, đăng ký đúng, capabilities hợp lệ,
mọi khối YAML tạo được adapter và trỏ model vào /data/models, tham số sai báo INVALID_ADAPTER_PARAMS, mọi mã
AdapterError của module đã có trong ADAPTER_TO_STAGE, mục adapters của GET /system/capabilities.

Chạy được trong venv core cho MỌI adapter đã có module (mục "Kiểm thử chung cho mọi adapter": "chạy import
dubcore.adapters.<stage>.<name> trong venv core thì 'torch' không xuất hiện trong sys.modules")."""

from __future__ import annotations

import inspect
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import contract_support as cs
import pytest

from dubcore.core import registry
from dubcore.core.interfaces import (
    ADAPTER_TO_STAGE,
    AdapterError,
    AddressSuggester,
    DurationControl,
    Stage,
    TranslateCapabilities,
    TTSCapabilities,
)
from dubcore.tts.duration import duration_factor_range, supported_duration_modes

# Điều kế hoạch ghi rõ cho từng adapter (mục "Kiểm thử chung cho mọi adapter", "Giao diện nội bộ"): kiểm khi
# adapter có module.
SPEC_FACTS: dict[str, dict[str, Any]] = {
    "translate.qwen25_hf": {"suggester": True, "uses_address": True, "respects_max_chars": True},
    "translate.qwen25_gguf": {"suggester": True, "uses_address": True, "respects_max_chars": True},
    "translate.nllb200": {"suggester": False, "uses_address": False, "respects_max_chars": False},
    "tts.mms_tts_vie": {"clone": False, "clone_per_line": False},
    "tts.f5tts_vi": {"clone": True, "needs_ref_text": True},
    "tts.indextts25_base": {"clone": True},
    "tts.indextts25_vi": {"clone": True},
    "tts.indextts2_vi": {"clone": True},
    "tts.vixtts": {"clone": True},
}

_LIGHT_IMPORT = r"""
import importlib, json, os, sys, time
case = json.loads(sys.argv[1])
t0 = time.monotonic()
importlib.import_module(case["module"])
t_import = time.monotonic() - t0
heavy_import = sorted(m for m in case["heavy"] if m in sys.modules)
from dubcore.core import registry
error = None
t0 = time.monotonic()
try:
    adapter = registry.create_from_config(case["stage"], case["block"])
except Exception as e:
    error = {"type": type(e).__name__, "code": getattr(e, "code", None), "message": str(e)[:300]}
t_create = time.monotonic() - t0
heavy_create = sorted(m for m in case["heavy"] if m in sys.modules)
print(json.dumps({"t_import": t_import, "t_create": t_create, "heavy_import": heavy_import,
                  "heavy_create": heavy_create, "error": error}))
"""


def _require_module(case: cs.AdapterCase) -> None:
    if case.module_missing:
        pytest.skip(f"chưa có module {case.module}")
    assert case.import_error is None, f"{case.module} không import được trong venv này: {case.import_error}"
    assert case.spec is not None


def _pythons(env: cs.ContractEnv) -> list[str]:
    """Python đang chạy test, cộng python của venv core nếu đã dựng và khác: import nhẹ phải đúng ở venv
    core."""
    out = [sys.executable]
    core = ((env.cfg.get("envs") or {}).get("core") or {}).get("python")
    if core and Path(str(core)).is_file() and Path(str(core)).absolute() != Path(sys.executable).absolute():
        out.append(str(core))
    return out


def _files_under(path: Path) -> list[str]:
    return sorted(str(p.relative_to(path)) for p in path.rglob("*") if p.is_file()) if path.exists() else []


def test_import_is_light_and_create_downloads_nothing(static_case: cs.AdapterCase,
                                                      contract_env: cs.ContractEnv, work: Path) -> None:
    """Import module adapter không kéo thư viện nặng; tạo đối tượng (chưa load) không nạp, không tải gì."""
    case = static_case
    _require_module(case)
    assert case.res is not None, f"không có khối YAML nào chọn {case.key}"
    caches = {k: work / k.lower() for k in ("HF_HOME", "HF_HUB_CACHE", "TORCH_HOME", "XDG_CACHE_HOME")}
    env = contract_env.child_env(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                                 **{k: str(v) for k, v in caches.items()})
    payload = json.dumps({"module": case.module, "stage": case.stage.value, "block": case.res.block,
                          "heavy": list(cs.HEAVY_MODULES)})
    for python in _pythons(contract_env):
        proc = subprocess.run([python, "-c", _LIGHT_IMPORT, payload], capture_output=True, text=True, env=env,
                              cwd=str(work), timeout=300, check=False)
        assert proc.returncode == 0, f"{python}: {proc.stderr[-3000:]}"
        out = json.loads(proc.stdout.strip().splitlines()[-1])
        assert out["heavy_import"] == [], f"import {case.module} kéo theo {out['heavy_import']} ({python})"
        assert out["heavy_create"] == [], \
            f"tạo {case.key} (chưa load) kéo theo {out['heavy_create']} ({python})"
        err = out["error"]
        assert err is None or err["code"] not in (None, "INVALID_ADAPTER_PARAMS"), \
            f"tạo {case.key} theo khối YAML lỗi: {err}"
        assert out["t_create"] < 5.0, f"tạo {case.key} mất {out['t_create']:.1f} s: có vẻ đã nạp model"
        for name, path in caches.items():
            assert _files_under(path) == [], f"tạo {case.key} đã ghi vào {name}: {_files_under(path)[:5]}"


def test_registration(static_case: cs.AdapterCase, contract_env: cs.ContractEnv) -> None:
    """get_spec trả venv có trong envs của YAML; cls.name, cls.stage khớp tên đăng ký; đúng Protocol của
    khâu."""
    case = static_case
    _require_module(case)
    spec = registry.get_spec(case.stage, case.name)
    assert spec.venv in (contract_env.cfg.get("envs") or {}), f"venv {spec.venv} không có trong envs"
    assert spec.cls.name == case.name and spec.cls.stage is case.stage
    assert spec.cls.__module__ == case.module, f"MANIFEST trỏ {case.module} nhưng lớp ở {spec.cls.__module__}"
    assert case.resolutions, f"không có khối stages/presets/profiles nào chọn {case.key}"
    adapter = case.create()
    assert isinstance(adapter, cs.PROTOCOLS[case.stage]), \
        f"{type(adapter).__name__} không đúng Protocol {cs.PROTOCOLS[case.stage].__name__}"
    assert type(adapter).name == case.name and type(adapter).stage is case.stage
    for attr in ("load", "unload", "__enter__", "__exit__"):
        assert callable(getattr(adapter, attr, None)), f"{case.key} thiếu {attr}"


def test_every_yaml_block_creates_adapter_with_local_models(static_case: cs.AdapterCase,
                                                            pipeline_cfg: dict[str, Any]) -> None:
    """Mọi khối stages, presets, profiles (cả chế độ tắt và oom_fallback) chọn adapter này đều tạo được
    adapter; mọi tham số đường dẫn model trỏ vào /data/models, không có repo_id."""
    case = static_case
    _require_module(case)
    blocks = [res for key, res in cs.all_resolutions(pipeline_cfg) if key == case.key]
    assert blocks, f"không có khối YAML nào chọn {case.key}"
    models_root = str((pipeline_cfg.get("paths") or {}).get("models_dir") or pipeline_cfg["models_dir"])

    def walk(where: str, obj: Any) -> None:
        if isinstance(obj, dict):
            assert "repo_id" not in obj, f"{where}: có repo_id (model phải tải trước vào {models_root})"
            for k, v in obj.items():
                walk(f"{where}.{k}", v)
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                walk(f"{where}[{i}]", v)
        elif isinstance(obj, str) and "/" in obj:
            assert obj.startswith(models_root + "/"), f"{where} = {obj}: không nằm dưới {models_root}"

    for res in blocks:
        params = res.block.get("params") or {}
        if not params.get("api_key_env"):      # adapter gọi API (ADR 0500) không có model cục bộ
            walk(f"{case.key} ({res.describe()})", params)
        try:
            registry.create_from_config(case.stage, res.block)
        except AdapterError as e:
            assert e.code != "INVALID_ADAPTER_PARAMS", f"{res.describe()}: {e}"


def test_capabilities_valid(static_case: cs.AdapterCase) -> None:
    """languages ISO 639-1; needs_gpu kéo theo vram_gb > 0; khâu ra audio có sample_rate; license không rỗng;
    TTS: needs_ref_text và clone_per_line kéo theo clone, SPEED cần speed_range, duration_factor_range trong
    [0,5; 2,0], duration_embedding kéo theo TOKENS, có NONE (nghe thử và post_stretch sinh tự do)."""
    case = static_case
    _require_module(case)
    caps = case.create().capabilities
    assert caps.languages, "capabilities.languages rỗng"
    bad = [lang for lang in caps.languages if not cs.ISO_639_1.match(lang)]
    assert not bad, f"languages không phải mã ISO 639-1: {bad}"
    assert caps.vram_gb >= 0 and math.isfinite(caps.vram_gb)
    if caps.needs_gpu:
        assert caps.vram_gb > 0, "needs_gpu=True thì vram_gb phải > 0"
    if case.stage in cs.AUDIO_OUT_STAGES:
        assert isinstance(caps.sample_rate, int) and caps.sample_rate > 0, "khâu ra audio phải có sample_rate"
    assert caps.license.strip() and caps.license.strip().lower() != "unknown", "license rỗng"
    json.dumps(registry.caps_to_dict(caps))   # GET /system/capabilities phải JSON được
    if case.stage is Stage.TTS:
        assert isinstance(caps, TTSCapabilities), "adapter TTS phải khai TTSCapabilities"
        controls = set(caps.duration_controls)
        assert controls <= set(DurationControl), controls
        assert DurationControl.NONE in controls, "adapter TTS phải sinh tự do được (control none)"
        if caps.needs_ref_text:
            assert caps.clone, "needs_ref_text=True kéo theo clone=True"
        if caps.clone_per_line:
            assert caps.clone, "clone_per_line=True kéo theo clone=True"
        if DurationControl.SPEED in controls:
            assert caps.speed_range is not None, "có SPEED thì phải có speed_range"
            lo, hi = caps.speed_range
            assert 0 < lo <= 1.0 <= hi, f"speed_range {caps.speed_range} phải chứa 1,0"
            f_lo, f_hi = duration_factor_range(caps)
            assert 0.5 <= f_lo <= f_hi <= 2.0, f"duration_factor_range ({f_lo}, {f_hi}) ngoài [0,5; 2,0]"
        if caps.duration_embedding:
            assert DurationControl.TOKENS in controls, "duration_embedding kéo theo TOKENS"
        assert caps.max_ref_seconds is None or caps.max_ref_seconds > 0
        assert supported_duration_modes(caps)[:2] == [1, 2]
    if case.stage is Stage.TRANSLATE:
        assert isinstance(caps, TranslateCapabilities), "adapter dịch phải khai TranslateCapabilities"
        assert "vi" in caps.target_languages


def test_bad_params_are_invalid_adapter_params(static_case: cs.AdapterCase) -> None:
    case = static_case
    _require_module(case)
    with pytest.raises(AdapterError) as ei:
        case.create({**case.params, "tham_so_khong_co": 1})
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"


def test_module_error_codes_are_mapped(static_case: cs.AdapterCase) -> None:
    """Mọi AdapterError("<MÃ>") trong module adapter có dòng trong ADAPTER_TO_STAGE (runner đổi ra mã
    khâu)."""
    case = static_case
    _require_module(case)
    assert case.spec is not None
    source = Path(inspect.getfile(case.spec.cls)).read_text(encoding="utf-8")
    codes = set(re.findall(r"(?<!Stage)AdapterError\(\s*[\"']([A-Z0-9_]+)[\"']", source))
    unmapped = sorted(c for c in codes if c not in ADAPTER_TO_STAGE)
    assert not unmapped, f"mã chưa có trong ADAPTER_TO_STAGE: {unmapped}"


def test_listed_in_system_capabilities(static_case: cs.AdapterCase, pipeline_cfg: dict[str, Any]) -> None:
    """Profile nào chọn adapter làm khối gốc hoặc preset của khâu thì describe_stage của profile đó (mục
    adapters của GET /system/capabilities) có mục cho adapter, kèm duration_modes và duration_factor_range
    với khâu tts."""
    case = static_case
    _require_module(case)
    if case.stage is not case.cli_stage:
        pytest.skip(f"{case.stage.value} là bước con, không có mục riêng trong capabilities")
    profiles = sorted({r.profile for key, r in cs.all_resolutions(pipeline_cfg)
                       if key == case.key and r.job_options is None and r.oom_level == 0})
    if not profiles:
        pytest.skip(f"{case.key} chỉ được chọn qua chế độ tắt hoặc oom_fallback")
    items = [i for p in profiles for i in registry.describe_stage(pipeline_cfg, case.stage, p)
             if i.get("adapter") == case.name]
    assert items, f"describe_stage ({', '.join(profiles)}) không liệt kê {case.key}"
    for item in items:
        assert "reason" not in item, f"describe_stage báo {item}"
        assert item["languages"] and item["license"]
        if case.stage is Stage.TTS:
            assert item["duration_modes"][:2] == [1, 2]
            lo, hi = item["duration_factor_range"]
            assert 0.5 <= lo <= hi <= 2.0


@pytest.mark.only_keys(*SPEC_FACTS)
def test_capabilities_match_spec_facts(static_case: cs.AdapterCase) -> None:
    """isinstance(qwen25_hf, AddressSuggester) là True, nllb200 là False (uses_address=False,
    respects_max_chars=False); mms_tts_vie không clone, clone_per_line=False; f5tts_vi cần văn bản mẫu."""
    case = static_case
    _require_module(case)
    facts = SPEC_FACTS[case.key]
    adapter = case.create()
    caps = adapter.capabilities
    for name, want in facts.items():
        got = isinstance(adapter, AddressSuggester) if name == "suggester" else getattr(caps, name)
        assert got == want, f"{case.key}: {name} = {got}, kế hoạch ghi {want}"
