"""Đo và chuẩn hoá độ to cho khâu mix (EBU R128 / ITU-R BS.1770 qua ffmpeg).

- Đo bằng filter ebur128=peak=true (phần Summary: độ to tích hợp I, ngưỡng cổng, LRA, true peak). Đây là
  lượt 1 của chuẩn hoá hai lượt (mục 09 khuyên hai lượt khi một lượt lệch quá 1 LU) và cũng là số ghi vào
  outputs.loudness_lufs, đo lại trên file đã ghi. ebur128 nhanh hơn lượt phân tích của loudnorm khoảng 5 lần
  (10 phút stereo: khoảng 2 giây so với 11 giây) mà cho cùng các số loudnorm cần.
- Lượt 2: loudnorm với measured_I/TP/LRA/thresh và linear=true áp một hệ số khuếch đại cố định để độ to tích
  hợp đúng mục tiêu (mặc định -16 LUFS, true peak -1 dBTP); không thoả điều kiện tuyến tính thì loudnorm tự
  chuyển sang chế độ động.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dubcore.audio.fftools import run_ffmpeg_log
from dubcore.core.interfaces import AdapterError

_NUM = r"(-?\d+(?:\.\d+)?|-?inf|nan)"
EBUR128_FILTER = "ebur128=peak=true:framelog=verbose"   # log từng khung ở mức verbose: không lẫn vào Summary
SILENT_LUFS = -70.0                                     # ebur128 báo -70 LUFS cho lặng tuyệt đối


@dataclass(frozen=True)
class Loudness:
    integrated: float          # LUFS
    threshold: float           # ngưỡng cổng tương đối của độ to tích hợp (LUFS)
    lra: float                 # LU
    true_peak: float           # dBTP (ebur128 ghi đơn vị dBFS cho đỉnh thật)

    @property
    def measurable(self) -> bool:
        """False khi audio gần như lặng: không chuẩn hoá được."""
        return all(math.isfinite(v) for v in (self.integrated, self.threshold, self.lra, self.true_peak)) \
            and self.integrated > SILENT_LUFS


def _f(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return float("nan")


LRA_MAX = 50.0                                          # giới hạn trên của tham số LRA trong loudnorm


def loudnorm_filter(target_i: float, target_tp: float, target_lra: float,
                    measured: Loudness | None = None) -> str:
    """Chuỗi filter loudnorm; có số đo của lượt 1 thì áp tuyến tính (lượt 2).

    loudnorm chỉ chạy tuyến tính khi measured_LRA <= LRA đích và true peak sau khi cộng hệ số không vượt
    TP, nếu không thì âm thầm chuyển sang chế độ động (nén dải động, độ to tích hợp lệch tới khoảng 1 LU).
    Bản trộn phim có nhạc nền và lời thưa thường có LRA trên 11 LU, nên ở lượt 2 LRA đích được nâng lên ít
    nhất bằng LRA đo được: chuẩn hoá chỉ cộng một hệ số khuếch đại, không nén dải động (docs/adr/0193)."""
    if measured is not None and math.isfinite(measured.lra):
        target_lra = min(LRA_MAX, max(target_lra, math.ceil(measured.lra * 100) / 100 + 0.01))
    flt = f"loudnorm=I={target_i:g}:TP={target_tp:g}:LRA={target_lra:g}"
    if measured is not None:
        flt += (f":measured_I={measured.integrated:.2f}:measured_TP={measured.true_peak:.2f}"
                f":measured_LRA={measured.lra:.2f}:measured_thresh={measured.threshold:.2f}"
                ":offset=0:linear=true")
    return flt


def parse_ebur128_summary(stderr: str) -> Loudness:
    """Đọc phần Summary mà filter ebur128 in khi kết thúc (I, Threshold, LRA, Peak)."""
    idx = stderr.rfind("Summary:")
    if idx < 0:
        raise AdapterError("FFMPEG_FAILED", "ebur128 không in phần Summary", stderr_tail=stderr[-2000:])
    summary = stderr[idx:]
    integrated = re.search(r"Integrated loudness:\s*I:\s*" + _NUM + r"\s*LUFS\s*Threshold:\s*" + _NUM,
                           summary)
    lra = re.search(r"LRA:\s*" + _NUM + r"\s*LU\b", summary)
    peak = re.search(r"Peak:\s*" + _NUM + r"\s*dBFS", summary)
    if integrated is None:
        raise AdapterError("FFMPEG_FAILED", "không đọc được độ to tích hợp từ ebur128",
                           stderr_tail=summary[-2000:])
    return Loudness(integrated=_f(integrated.group(1)), threshold=_f(integrated.group(2)),
                    lra=_f(lra.group(1)) if lra else float("nan"),
                    true_peak=_f(peak.group(1)) if peak else float("nan"))


def measure_loudness(path: str | Path, *, timeout: float | None = None) -> Loudness:
    """Độ to tích hợp (LUFS), ngưỡng cổng, LRA và true peak (dBTP) của file bằng ebur128=peak=true."""
    stderr = run_ffmpeg_log(["-i", str(path), "-af", EBUR128_FILTER, "-f", "null", "-"], timeout=timeout)
    return parse_ebur128_summary(stderr)


__all__ = ["EBUR128_FILTER", "SILENT_LUFS", "Loudness", "loudnorm_filter", "measure_loudness",
           "parse_ebur128_summary"]
