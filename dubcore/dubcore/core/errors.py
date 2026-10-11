"""Ánh xạ lỗi adapter về mã lỗi khâu canon (mục "Mã lỗi adapter đổi sang mã lỗi khâu").

Re-export các thành phần lỗi của ``dubcore.core.interfaces`` và thêm hàm phụ cho runner:
suy lỗi từ mã thoát khi tiến trình con chết không kịp ghi dòng error (segfault, bị kill).
"""

from __future__ import annotations

import signal
from typing import Any

from dubcore.core.interfaces import (
    ADAPTER_TO_STAGE,
    EXIT_UNEXPECTED,
    STAGE_EXIT_CODES,
    UNEXPECTED_STAGE_CODE,
    AdapterError,
    Stage,
    StageError,
    as_stage,
    is_oom,
    stage_error,
)

# Mã lỗi khâu canon mà job_stages.error.code nhận (07-thiết-kế-hệ-thống, bảng trạng thái khâu) cộng mã đề
# xuất STAGE_FAILED. WORKER_LOST và STAGE_TIMEOUT do runner/orchestrator đặt, tiến trình con không trả.
STAGE_ERROR_CODES: tuple[str, ...] = (
    "GPU_OUT_OF_MEMORY", "MODEL_LOAD_FAILED", "NO_SPEECH_DETECTED", "LANGUAGE_NOT_SUPPORTED",
    "WORKER_LOST", "STAGE_TIMEOUT", "FFMPEG_FAILED", "TTS_FAILED", UNEXPECTED_STAGE_CODE,
)
# Mã khâu riêng mà khâu translate ném bằng StageError (runner trả job về awaiting_speakers).
ADDRESS_MATRIX_NOT_APPROVED = "ADDRESS_MATRIX_NOT_APPROVED"
# Lỗi cú pháp dòng lệnh dubcore.run (argparse): không thuộc bảng mã thoát của khâu.
EXIT_USAGE = 2

_EXIT_TO_CODE: dict[int, str] = {v: k for k, v in STAGE_EXIT_CODES.items()}


def make_error(code: str, message: str = "", **details: Any) -> dict[str, Any]:
    """Dựng error theo định dạng chung {code, message, details}."""
    return {"code": code, "message": message[:500], "details": dict(details)}


def exit_code_for(code: str) -> int:
    """Mã lỗi khâu -> mã thoát của dubcore.run (mã ngoài bảng thì 1)."""
    return STAGE_EXIT_CODES.get(code, EXIT_UNEXPECTED)


def error_from_exit(stage: Stage | str, returncode: int) -> dict[str, Any]:
    """Runner dùng khi tiến trình con thoát mà không ghi dòng error: suy mã lỗi khâu từ mã thoát.

    Mã thoát âm là bị tín hiệu giết (quy ước của subprocess), ví dụ -9 là SIGKILL. Mã lạ ở khâu tts
    (hoặc synthesize, preview) là TTS_FAILED, ở khâu khác là STAGE_FAILED; details.adapter_code ghi
    EXIT_<mã> hoặc SIGNAL_<tên> để còn dấu vết.
    """
    st = Stage.TTS if stage == "preview" else as_stage(stage)
    code = _EXIT_TO_CODE.get(returncode)
    if returncode < 0:
        try:
            origin = f"SIGNAL_{signal.Signals(-returncode).name}"
        except ValueError:
            origin = f"SIGNAL_{-returncode}"
    else:
        origin = f"EXIT_{returncode}"
    if code is None:
        code = "TTS_FAILED" if st is Stage.TTS else UNEXPECTED_STAGE_CODE
    message = f"Tiến trình con thoát với mã {returncode} mà không báo lỗi"
    return make_error(code, message, adapter_code=origin, exit_code=returncode)


__all__ = [
    "ADAPTER_TO_STAGE", "ADDRESS_MATRIX_NOT_APPROVED", "EXIT_UNEXPECTED", "EXIT_USAGE", "STAGE_ERROR_CODES",
    "STAGE_EXIT_CODES", "UNEXPECTED_STAGE_CODE", "AdapterError", "StageError", "error_from_exit",
    "exit_code_for", "is_oom", "make_error", "stage_error",
]
