"""Bí danh của dubcore.tts.duration (DurationController, Stretcher, policy_from_options...).

``import dubcore.duration`` trả về chính module dubcore.tts.duration.
"""

from __future__ import annotations

import sys

from dubcore.tts import duration as _impl
from dubcore.tts.duration import *  # noqa: F403  (cho công cụ phân tích tĩnh)

sys.modules[__name__] = _impl
