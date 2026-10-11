"""Bí danh của dubcore.core.registry để code khung (``from dubcore.registry import register``) chạy
nguyên văn.

``import dubcore.registry`` trả về chính module dubcore.core.registry, nên _REGISTRY và MANIFEST là một.
"""

from __future__ import annotations

import sys

from dubcore.core import registry as _impl
from dubcore.core.registry import *  # noqa: F403  (cho công cụ phân tích tĩnh)

sys.modules[__name__] = _impl
