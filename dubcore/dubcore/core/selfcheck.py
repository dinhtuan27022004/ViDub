"""Tự kiểm một venv: python -m dubcore.run selfcheck --profile <p> [<khâu>.<adapter> ...] [--load] [--strict].

Liệt kê, cho profile đã chọn: adapter của từng khâu (kể cả bước con asr.align và chế độ tắt của diarize)
kèm venv, python của venv có chưa (available), capabilities; hàm điểm vào của từng khâu và tác vụ lẻ đã
có chưa; mọi adapter trong MANIFEST import được không; mục adapters của GET /system/capabilities.
Đích <khâu>.<adapter> được tạo thử, thêm --load thì nạp rồi giải phóng model và ghi thời gian nạp, đỉnh
VRAM theo torch (nếu torch đã nạp). Chạy mẫu fixture thuộc contract test, không làm ở đây.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

from dubcore.core import registry
from dubcore.core.interfaces import INTERFACE_VERSION, AdapterError, Stage, as_stage, stage_error
from dubcore.core.stage_api import (
    PREVIEW_ENTRYPOINT,
    STAGE_ENTRYPOINTS,
    STAGE_ORDER,
    TASK_ENTRYPOINTS,
    entrypoint_status,
)


def error_message(exc: BaseException) -> str:
    """Thông điệp của lỗi, bỏ tiền tố "<MÃ>: " mà AdapterError tự thêm."""
    text = str(exc)
    if isinstance(exc, AdapterError) and text.startswith(f"{exc.code}: "):
        text = text[len(exc.code) + 2:]
    return text[:500]


def _err(exc: BaseException) -> dict[str, str]:
    code = exc.code if isinstance(exc, AdapterError) else type(exc).__name__
    return {"code": code, "message": error_message(exc)}


def torch_reserved_peak_mb() -> int | None:
    """torch.cuda.max_memory_reserved() theo MB nếu torch đã được nạp và có CUDA; không tự import torch."""
    torch = sys.modules.get("torch")
    if torch is None:
        return None
    try:
        if not torch.cuda.is_available():
            return None
        return int(torch.cuda.max_memory_reserved() // (1024 * 1024))
    except Exception:
        return None


def _adapter_entry(cfg: Mapping[str, Any], stage: Stage, st: Mapping[str, Any]) -> dict[str, Any]:
    entry: dict[str, Any] = {"stage": stage.value, "adapter": st.get("adapter"), "ok": False}
    try:
        spec = registry.get_spec(stage, st["adapter"], st.get("module"))
    except AdapterError as e:
        entry["error"] = _err(e)
        return entry
    env = (cfg.get("envs") or {}).get(spec.venv) or {}
    entry.update(venv=spec.venv, python=env.get("python"), available=registry.venv_available(cfg, spec))
    try:
        adapter = registry.create_from_config(stage, st)
        entry["capabilities"] = registry.caps_to_dict(adapter.capabilities)
        entry["ok"] = True
    except Exception as e:  # tạo adapter chỉ lưu tham số; lỗi ở đây là lỗi cấu hình hoặc adapter
        entry["error"] = _err(e)
    return entry


def _sub_entries(cfg: Mapping[str, Any], st: Mapping[str, Any]) -> list[dict[str, Any]]:
    out = []
    for key, sub in st.items():
        if isinstance(sub, Mapping) and "adapter" in sub:
            try:
                out.append(_adapter_entry(cfg, as_stage(key), sub))
            except AdapterError as e:
                out.append({"stage": key, "adapter": sub.get("adapter"), "ok": False, "error": _err(e)})
    return out


def _target_config(cfg: Mapping[str, Any], profile: str, stage: Stage, name: str) -> dict[str, Any]:
    """Khối cấu hình cho đích <khâu>.<adapter>: khối của profile, preset cùng tên, hoặc adapter trần."""
    if stage is Stage.ALIGN:
        asr = registry.resolve_stage(cfg, Stage.ASR, profile)
        align = asr.get("align")
        if isinstance(align, Mapping) and align.get("adapter") == name:
            return dict(align)
        return {"adapter": name, "params": {}}
    st = registry.resolve_stage(cfg, stage, profile)
    if st.get("adapter") == name:
        return st
    if name in ((cfg.get("presets") or {}).get(stage.value) or {}):
        return registry.resolve_stage(cfg, stage, profile, preset=name)
    return {"adapter": name, "params": {}}


def _check_target(cfg: Mapping[str, Any], profile: str, target: str, load: bool) -> dict[str, Any]:
    stage_name, _, name = target.partition(".")
    try:
        stage = as_stage(stage_name)
        if not name:
            raise AdapterError("INVALID_ADAPTER_PARAMS", f"đích phải có dạng <khâu>.<adapter>: {target}")
        st = _target_config(cfg, profile, stage, name)
    except AdapterError as e:
        return {"target": target, "ok": False, "error": _err(e)}
    entry = _adapter_entry(cfg, stage, st)
    entry["target"] = target
    if load and entry.get("ok"):
        t0 = time.monotonic()
        try:
            adapter = registry.create_from_config(stage, st)
            adapter.load()
            load_s = time.monotonic() - t0
            peak = torch_reserved_peak_mb()
            adapter.unload()
            entry["load"] = {"ok": True, "load_s": round(load_s, 2), "torch_reserved_peak_mb": peak}
        except Exception as e:
            error, code = stage_error(Stage.TTS if stage is Stage.TTS else stage, e)
            entry["load"] = {"ok": False, "error": error, "exit_code": code}
            entry["ok"] = False
    return entry


def check_profile(cfg: Mapping[str, Any], profile: str, *, config_path: Path | str | None = None,
                  targets: Sequence[str] = (), load: bool = False) -> dict[str, Any]:
    """Báo cáo selfcheck dạng dict JSON được; problems liệt kê những gì làm profile chưa chạy được."""
    report: dict[str, Any] = {
        "profile": profile, "config": str(config_path) if config_path else None, "python": sys.executable,
        "prefix": sys.prefix, "interface_version": INTERFACE_VERSION, "stages": [], "tasks": [],
        "adapters": [], "capabilities": {}, "targets": [], "problems": [],
    }
    problems: list[str] = report["problems"]
    if profile not in (cfg.get("profiles") or {}):
        problems.append(f"không có profile {profile} trong cấu hình")
        return report

    def note(entry: Mapping[str, Any], where: str) -> None:
        if entry.get("error"):
            err = entry["error"]
            problems.append(f"{where}: adapter {entry.get('adapter')} lỗi {err['code']} ({err['message']})")
        elif entry.get("available") is False:
            problems.append(f"{where}: venv {entry.get('venv')} chưa dựng ({entry.get('python')} không có)")

    for stage in STAGE_ORDER:
        try:
            st = registry.resolve_stage(cfg, stage, profile)
        except AdapterError as e:
            report["stages"].append({"stage": stage.value, "ok": False, "error": _err(e)})
            problems.append(f"{stage.value}: cấu hình lỗi ({e})")
            continue
        entry = _adapter_entry(cfg, stage, st)
        note(entry, stage.value)
        entry["sub_stages"] = _sub_entries(cfg, st)
        for sub in entry["sub_stages"]:
            note(sub, f"{stage.value}.{sub['stage']}")
        if stage is Stage.DIARIZE:
            off = registry.resolve_stage(cfg, stage, profile, job_options={"diarize": {"enabled": False}})
            entry["disabled_mode"] = _adapter_entry(cfg, stage, off)
            note(entry["disabled_mode"], "diarize (diarize.enabled=false)")
        module, attr = STAGE_ENTRYPOINTS[stage]
        ok, error = entrypoint_status(module, attr)
        entry["entrypoint"] = {"target": f"{module}.{attr}", "ok": ok, "error": error}
        if not ok:
            problems.append(f"{stage.value}: chưa có hàm khâu {module}.{attr} ({error})")
        report["stages"].append(entry)

    task_targets = [*TASK_ENTRYPOINTS.items(), ("preview", PREVIEW_ENTRYPOINT)]
    for task, (module, attr) in task_targets:
        ok, error = entrypoint_status(module, attr)
        report["tasks"].append({"task": task, "target": f"{module}.{attr}", "ok": ok, "error": error})
        if not ok:
            problems.append(f"tác vụ {task}: chưa có hàm {module}.{attr} ({error})")

    registry.list_specs()
    import_errors = registry.import_errors()
    for key, module in registry.MANIFEST.items():
        stage_name, name = key.split(".", 1)
        item: dict[str, Any] = {"key": key, "module": module}
        spec = registry._REGISTRY.get((as_stage(stage_name), name))
        if spec is None:
            item.update(ok=False, error=import_errors.get(module) or f"{module} không đăng ký {key}")
        else:
            item.update(ok=True, venv=spec.venv, available=registry.venv_available(cfg, spec))
        report["adapters"].append(item)

    for stage in (Stage.TTS, Stage.TRANSLATE):
        try:
            report["capabilities"][stage.value] = registry.describe_stage(cfg, stage, profile)
        except Exception as e:
            report["capabilities"][stage.value] = {"error": _err(e)}
            problems.append(f"describe_stage({stage.value}) lỗi: {e}")

    for target in targets:
        entry = _check_target(cfg, profile, target, load)
        report["targets"].append(entry)
        if not entry.get("ok"):
            err = entry.get("error") or (entry.get("load") or {}).get("error") or {}
            problems.append(f"đích {target}: {err.get('code')} ({err.get('message')})")
    return report


def _yes(flag: object) -> str:
    return "có" if flag else "không"


def format_report(report: Mapping[str, Any]) -> str:
    """Bản dễ đọc của báo cáo selfcheck (in ra stderr)."""
    lines = [f"dubcore selfcheck · profile {report['profile']} · python {report['python']}",
             f"cấu hình: {report.get('config')}"]

    def adapter_line(entry: Mapping[str, Any], indent: str) -> str:
        head = f"{indent}{entry.get('stage', '?'):<10} {str(entry.get('adapter')):<16}"
        if entry.get("error"):
            return f"{head} LỖI {entry['error']['code']}: {entry['error']['message']}"
        return f"{head} venv {entry.get('venv', '?'):<9} python có: {_yes(entry.get('available'))}"

    lines.append("Khâu theo profile:")
    for entry in report.get("stages", []):
        lines.append(adapter_line(entry, "  "))
        for sub in entry.get("sub_stages", []):
            lines.append(adapter_line(sub, "    └ "))
        if entry.get("disabled_mode"):
            lines.append(adapter_line(entry["disabled_mode"], "    └ tắt: "))
        ep = entry.get("entrypoint")
        if ep:
            state = "có" if ep["ok"] else f"CHƯA CÓ ({ep['error']})"
            lines.append(f"      hàm khâu {ep['target']}: {state}")
    lines.append("Tác vụ lẻ và nghe thử:")
    for t in report.get("tasks", []):
        state = "có" if t["ok"] else f"CHƯA CÓ ({t['error']})"
        lines.append(f"  {t['task']:<16} {t['target']}: {state}")
    lines.append("Adapter trong MANIFEST:")
    for a in report.get("adapters", []):
        if a.get("ok"):
            lines.append(f"  {a['key']:<26} venv {a['venv']:<9} python có: {_yes(a.get('available'))}")
        else:
            lines.append(f"  {a['key']:<26} chưa import được: {a.get('error')}")
    for t in report.get("targets", []):
        state = "ok" if t.get("ok") else f"LỖI {t.get('error') or (t.get('load') or {}).get('error')}"
        extra = f" · nạp {t['load']['load_s']} s" if (t.get("load") or {}).get("ok") else ""
        lines.append(f"Đích {t.get('target')}: {state}{extra}")
    problems = report.get("problems", [])
    lines.append(f"Vấn đề ({len(problems)}):" if problems else "Không có vấn đề.")
    lines.extend(f"  - {p}" for p in problems)
    return "\n".join(lines) + "\n"


__all__ = ["check_profile", "error_message", "format_report", "torch_reserved_peak_mb"]
