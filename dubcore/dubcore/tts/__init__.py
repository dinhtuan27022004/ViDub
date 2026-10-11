"""Khâu tổng hợp giọng Việt và lớp điều khiển thời lượng (dubcore.tts.duration).

Điểm vào mà dubcore.run gọi (dubcore.core.stage_api): run(job_dir, cfg, progress) cho khâu tts,
run_task(task, job_dir, cfg, segment_ids, progress) cho tác vụ synthesize và
run_preview(task_file, cfg, progress) cho nghe thử.

Hàm chung theo mục "Giao diện nội bộ" (docs/dev/conventions.md mục 2): line_ref (dubcore.tts.refs),
DurationController (dubcore.tts.duration), normalize_vi (dubcore.tts.vi_normalize, adapter TTS dùng lại),
tts_hash (dubcore.tts.hashing). Tên được nạp lười (PEP 562): ``import dubcore.tts.duration`` không kéo theo
khâu tts.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

_EXPORTS: dict[str, str] = {
    "run": "dubcore.tts.stage",
    "run_task": "dubcore.tts.stage",
    "run_preview": "dubcore.tts.stage",
    "line_ref": "dubcore.tts.refs",
    "choose_ref": "dubcore.tts.refs",
    "estimate_snr_db": "dubcore.tts.refs",
    "DurationController": "dubcore.tts.duration",
    "DurationPolicy": "dubcore.tts.duration",
    "policy_from_options": "dubcore.tts.duration",
    "normalize_vi": "dubcore.tts.vi_normalize",
    "tts_hash": "dubcore.tts.hashing",
}

if TYPE_CHECKING:
    from dubcore.tts.duration import DurationController, DurationPolicy, policy_from_options
    from dubcore.tts.hashing import tts_hash
    from dubcore.tts.refs import choose_ref, estimate_snr_db, line_ref
    from dubcore.tts.stage import run, run_preview, run_task
    from dubcore.tts.vi_normalize import normalize_vi


def __getattr__(name: str) -> Any:
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module 'dubcore.tts' has no attribute {name!r}")
    value = getattr(importlib.import_module(module), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted([*globals(), *_EXPORTS])


__all__ = [
    "DurationController",
    "DurationPolicy",
    "choose_ref",
    "estimate_snr_db",
    "line_ref",
    "normalize_vi",
    "policy_from_options",
    "run",
    "run_preview",
    "run_task",
    "tts_hash",
]
