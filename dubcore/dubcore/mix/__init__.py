"""Khâu trộn giọng Việt với nhạc nền và ghép vào video.

Điểm vào mà dubcore.run gọi (dubcore.core.stage_api): run(job_dir, cfg, progress) ở dubcore.mix.stage.
Hàm chung theo mục "Giao diện nội bộ giữa các module": mix_and_render (dubcore.mix.render) và
render_subtitles (dubcore.mix.subtitles, thuần Python để image API dùng). run, mix_and_render và tiện ích
kế hoạch được nạp lười khi dùng tới, nên ``from dubcore.mix import render_subtitles`` không kéo numpy hay
soundfile.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

from dubcore.mix.subtitles import render_subtitles

if TYPE_CHECKING:  # pragma: no cover - chỉ cho bộ kiểm kiểu
    from dubcore.mix.plan import ClipPlan, assign_lanes, clip_atempo, plan_clip
    from dubcore.mix.render import RenderInput, mix_and_render
    from dubcore.mix.stage import run

_LAZY: dict[str, tuple[str, str]] = {
    "run": ("dubcore.mix.stage", "run"),
    "mix_and_render": ("dubcore.mix.render", "mix_and_render"),
    "RenderInput": ("dubcore.mix.render", "RenderInput"),
    "ClipPlan": ("dubcore.mix.plan", "ClipPlan"),
    "assign_lanes": ("dubcore.mix.plan", "assign_lanes"),
    "clip_atempo": ("dubcore.mix.plan", "clip_atempo"),
    "plan_clip": ("dubcore.mix.plan", "plan_clip"),
}


def __getattr__(name: str) -> Any:
    target = _LAZY.get(name)
    if target is None:
        raise AttributeError(f"module 'dubcore.mix' has no attribute {name!r}")
    value = getattr(importlib.import_module(target[0]), target[1])
    globals()[name] = value
    return value


__all__ = ["ClipPlan", "RenderInput", "assign_lanes", "clip_atempo", "mix_and_render", "plan_clip",
           "render_subtitles", "run"]
