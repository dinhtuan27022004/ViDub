"""Bí danh của dubcore.core.interfaces để code khung (``from dubcore.types import ...``) chạy nguyên văn.

``import dubcore.types`` trả về chính module dubcore.core.interfaces (cùng một đối tượng), nên mọi tên,
kể cả tên riêng như _TTS_REMAP, đều dùng được qua bí danh.
"""

from __future__ import annotations

import sys

from dubcore.core import interfaces as _impl
from dubcore.core.interfaces import *  # noqa: F403  (cho công cụ phân tích tĩnh)

sys.modules[__name__] = _impl
