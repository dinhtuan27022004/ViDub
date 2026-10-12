"""Adapter TTS hợp lệ cho báo giá (GET /credits/estimate: tts_adapter, duration_mode).

Nguồn giống GET /system/capabilities: danh sách worker GPU ghi vào Redis (worker:gpu:capabilities) khi khởi
động; worker chưa từng chạy (hoặc Redis lỗi) thì đọc registry của dubcore trong venv core
(describe_stage, không nạp model). Báo giá chỉ cần biết adapter có tồn tại và mức điều khiển thời lượng của
nó; available=false không chặn báo giá (POST /jobs và rerun mới chặn).
"""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.heartbeat import read_gpu_capabilities
from app.settings import get_settings

logger = logging.getLogger(__name__)


@lru_cache(maxsize=4)
def _registry_modes(config_path: str, profile: str) -> dict[str, tuple[int, ...]]:
    from dubcore.core.registry import describe_stage, load_config

    cfg = load_config(Path(config_path))
    return _modes_from_items(describe_stage(cfg, "tts", profile))


def _modes_from_items(items: Any) -> dict[str, tuple[int, ...]]:
    result: dict[str, tuple[int, ...]] = {}
    if not isinstance(items, list):
        return result
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            continue
        modes = item.get("duration_modes") or []
        result[item["name"]] = tuple(int(mode) for mode in modes if isinstance(mode, int))
    return result


def tts_duration_modes() -> dict[str, tuple[int, ...]]:
    """Tên adapter TTS (preset) -> các mức duration_mode hỗ trợ."""
    try:
        capabilities = read_gpu_capabilities()
    except Exception:  # Redis lỗi: vẫn báo giá được bằng registry
        logger.warning("Không đọc được capabilities từ Redis", exc_info=True)
        capabilities = None
    if capabilities is not None:
        modes = _modes_from_items(capabilities.get("tts"))
        if modes:
            return modes
    settings = get_settings()
    try:
        return _registry_modes(str(settings.DUB_CONFIG), settings.DUB_PROFILE)
    except Exception:
        logger.warning("Không đọc được registry adapter TTS", exc_info=True)
        return {}


__all__ = ["tts_duration_modes"]
