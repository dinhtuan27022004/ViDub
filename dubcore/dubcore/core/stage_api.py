"""Giao diện chung mà mọi khâu, tác vụ lẻ và nghe thử tuân theo; bảng điểm vào của dubcore.run.

Khâu (mục "Giao diện nội bộ giữa các module"):
    run(job_dir: Path, cfg: dict, progress: ProgressFn) -> None
        extract  -> dubcore.audio.extract.run      separate -> dubcore.audio.separate.run
        asr      -> dubcore.audio.asr.run          diarize  -> dubcore.audio.diarize.run
        translate-> dubcore.translate.run          tts      -> dubcore.tts.run
        mix      -> dubcore.mix.run
Tác vụ lẻ (docs/adr/0106):
    dubcore.translate.run_task(task, job_dir, cfg, segment_ids, progress) với task là retranslate,
        shorten hoặc address_suggest (address_suggest: segment_ids rỗng, chạy cả job)
    dubcore.tts.run_task(task, job_dir, cfg, segment_ids, progress) với task là synthesize
    segment_ids là list "seg_00012" theo thứ tự trên dòng lệnh, đã kiểm dạng và bỏ trùng; tham số từng câu
    nằm ở cfg["task_params"]["seg_00012"]. progress là TaskProgress: báo segment_done/segment_failed cho
    TỪNG câu (run_segments() làm sẵn). Trả TaskOutcome, dict hoặc None; dubcore.run đưa vào summary
    của dòng done. Câu lỗi không làm hỏng cả lô: tiến trình vẫn thoát 0; riêng OOM dừng cả lô (mã 10)
    để runner chạy lại với --oom-level 1.
Nghe thử:
    dubcore.tts.run_preview(task_file: Path, cfg, progress) -> TaskOutcome | dict | None, báo
    task_done(task_id, duration=..., out=...) hoặc task_failed(task_id, error) cho từng mục (run_items()).

"dubcore.translate.run" nghĩa là hàm run lấy được bằng ``from dubcore.translate import run``; nếu
dubcore.translate.run là module con thì dùng hàm run bên trong module đó. Module hay hàm chưa có thì
AdapterError("STAGE_MODULE_NOT_FOUND") -> MODEL_LOAD_FAILED, mã thoát 11 (docs/adr/0103).

cfg mà dubcore.run đưa cho các hàm trên (mở rộng ví dụ cfg của mục Giao diện nội bộ):
    interface_version, command ("tts" hoặc "synthesize"...), stage ("tts"), profile, device ("cuda"/"cpu"),
    degrade = oom_level (0 hoặc 1), adapter (tên adapter đã chọn), preset (tên preset/adapter ghi vào
    seg["tts"]["adapter"] và outputs.tts_adapter), job_dir, run {run_no, from_stage, only_stale,
    keep_manual_edits}, options (options của job đã điền mặc định), stages {<khâu>: khối đã gộp profile,
    preset, tuỳ chọn job, oom_fallback}, stages_default {<khâu>: khối theo cấu hình máy chủ, không áp
    preset hay tuỳ chọn job; tác vụ address_suggest/shorten dùng khi adapter của job không có generate},
    paths {data_dir, jobs_dir, voices_dir, models_dir}, models_dir, task_params (tác vụ lẻ),
    segments (tác vụ lẻ), task_file (nghe thử), config_path.
"""

from __future__ import annotations

import importlib
import logging
from dataclasses import dataclass, field
from types import ModuleType
from typing import Any, Callable, Mapping, Sequence

from dubcore.core.interfaces import AdapterError, Stage, TaskProgress, is_oom, stage_error

log = logging.getLogger(__name__)

STAGE_ORDER: tuple[Stage, ...] = (Stage.EXTRACT, Stage.SEPARATE, Stage.ASR, Stage.DIARIZE, Stage.TRANSLATE,
                                  Stage.TTS, Stage.MIX)

# Bảng điểm vào (module, hàm). dubcore.run tra bảng lúc gọi nên test thay được bằng monkeypatch.
STAGE_ENTRYPOINTS: dict[Stage, tuple[str, str]] = {
    Stage.EXTRACT: ("dubcore.audio.extract", "run"),
    Stage.SEPARATE: ("dubcore.audio.separate", "run"),
    Stage.ASR: ("dubcore.audio.asr", "run"),
    Stage.DIARIZE: ("dubcore.audio.diarize", "run"),
    Stage.TRANSLATE: ("dubcore.translate", "run"),
    Stage.TTS: ("dubcore.tts", "run"),
    Stage.MIX: ("dubcore.mix", "run"),
}
TASK_ENTRYPOINTS: dict[str, tuple[str, str]] = {
    "retranslate": ("dubcore.translate", "run_task"),
    "shorten": ("dubcore.translate", "run_task"),
    "address_suggest": ("dubcore.translate", "run_task"),
    "synthesize": ("dubcore.tts", "run_task"),
}
PREVIEW_ENTRYPOINT: tuple[str, str] = ("dubcore.tts", "run_preview")


def resolve_entrypoint(module: str, attr: str) -> Callable[..., Any]:
    """Import module và lấy hàm điểm vào; thiếu thì AdapterError STAGE_MODULE_NOT_FOUND."""
    try:
        mod = importlib.import_module(module)
    except ImportError as e:
        raise AdapterError("STAGE_MODULE_NOT_FOUND", f"chưa có module khâu {module}: {e}",
                           module=module, function=attr) from e
    fn = getattr(mod, attr, None)
    if isinstance(fn, ModuleType):     # ví dụ dubcore.translate.run là module con chứa hàm run
        fn = getattr(fn, attr, None)
    if not callable(fn):
        raise AdapterError("STAGE_MODULE_NOT_FOUND", f"{module} chưa có hàm {attr}",
                           module=module, function=attr)
    return fn


def entrypoint_status(module: str, attr: str) -> tuple[bool, str | None]:
    """(có dùng được, lỗi) cho selfcheck; không ném lỗi."""
    try:
        resolve_entrypoint(module, attr)
    except AdapterError as e:
        return False, str(e)
    except Exception as e:  # module có lỗi khi import (SyntaxError, lỗi đăng ký adapter...)
        return False, f"{type(e).__name__}: {e}"
    return True, None


@dataclass
class TaskOutcome:
    """Kết quả một lô tác vụ lẻ: id câu (hoặc task_id của nghe thử) xong và lỗi."""

    done: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"done": list(self.done), "failed": list(self.failed)}


def run_segments(task: str, segment_ids: Sequence[str],
                 fn: Callable[[str], Mapping[str, Any] | None], progress: TaskProgress,
                 task_params: Mapping[str, Mapping[str, Any]] | None = None,
                 message: str = "Đã xử lý {done}/{total} câu") -> TaskOutcome:
    """Chạy fn(segment_id) cho từng câu của tác vụ lẻ và báo kết quả từng câu lên kênh tiến độ.

    fn trả dict phụ (ví dụ {"duration": 2.61}) để kèm vào segment_done, hoặc None. Lỗi của một câu được
    đổi bằng stage_error(task, exc) (synthesize -> TTS_FAILED...), thêm details.segment_id, báo
    segment_failed rồi chạy tiếp câu sau. OOM thì ném ra ngay để dubcore.run thoát mã 10."""
    outcome = TaskOutcome()
    total = len(segment_ids)
    for i, sid in enumerate(segment_ids):
        task_id = ((task_params or {}).get(sid) or {}).get("task_id")
        try:
            extra = fn(sid) or {}
        except Exception as exc:
            if is_oom(exc):
                raise
            error, _ = stage_error(task, exc)
            error["details"].setdefault("segment_id", sid)
            log.error("%s %s lỗi: %s", task, sid, error["message"], exc_info=True)
            progress.segment_failed(sid, error, task_id=task_id)
            outcome.failed.append(sid)
        else:
            progress.segment_done(sid, task_id=task_id, **dict(extra))
            outcome.done.append(sid)
        progress((i + 1) / total if total else 1.0, message.format(done=i + 1, total=total))
    return outcome


def run_items(items: Sequence[Mapping[str, Any]], fn: Callable[[Mapping[str, Any]], Mapping[str, Any] | None],
              progress: TaskProgress, stage: Stage | str = Stage.TTS,
              message: str = "Đã xong {done}/{total} mục nghe thử") -> TaskOutcome:
    """Như run_segments nhưng cho các mục của file task nghe thử (khoá task_id): báo task_done/task_failed."""
    outcome = TaskOutcome()
    total = len(items)
    for i, item in enumerate(items):
        task_id = str(item.get("task_id") or f"item_{i + 1}")
        try:
            extra = fn(item) or {}
        except Exception as exc:
            if is_oom(exc):
                raise
            error, _ = stage_error(stage, exc)
            log.error("nghe thử %s lỗi: %s", task_id, error["message"], exc_info=True)
            progress.task_failed(task_id, error)
            outcome.failed.append(task_id)
        else:
            progress.task_done(task_id, **dict(extra))
            outcome.done.append(task_id)
        progress((i + 1) / total if total else 1.0, message.format(done=i + 1, total=total))
    return outcome


__all__ = [
    "PREVIEW_ENTRYPOINT", "STAGE_ENTRYPOINTS", "STAGE_ORDER", "TASK_ENTRYPOINTS", "TaskOutcome",
    "entrypoint_status", "resolve_entrypoint", "run_items", "run_segments",
]
