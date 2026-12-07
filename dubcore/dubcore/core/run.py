"""Điểm vào dòng lệnh: python -m dubcore.run (dubcore/run.py chuyển sang đây).

    <venv>/bin/python -m dubcore.run <khâu> --job-dir /data/jobs/{job_id} --profile gpu12
        [--preset <tên>] [--adapter <tên>] [--oom-level 1]
    <venv>/bin/python -m dubcore.run synthesize|retranslate|shorten --job-dir ... --segments seg_00012,...
    <venv>/bin/python -m dubcore.run address_suggest --job-dir ...
    <venv>/bin/python -m dubcore.run preview --task-file /data/voices/tmp/task_x.json --profile gpu12
        [--preset <tên>]
    <venv>/bin/python -m dubcore.run selfcheck --profile dev [<khâu>.<adapter> ...] [--load] [--strict]

Trình tự: mở kênh tiến độ (dup stdout gốc, stdout -> stderr), ghi log ra stderr và logs/{lệnh}.log, dựng
cfg (pipeline.yaml -> profile -> preset hoặc options của job -> diarize.enabled -> oom_fallback), gọi hàm
của khâu qua bảng trong dubcore.core.stage_api, rồi ghi dòng done hoặc error và thoát theo
STAGE_EXIT_CODES: 0 xong; 10 GPU_OUT_OF_MEMORY (runner chạy lại một lần với --oom-level 1); 11
MODEL_LOAD_FAILED; 12 NO_SPEECH_DETECTED; 13 LANGUAGE_NOT_SUPPORTED; 14 FFMPEG_FAILED; 15 TTS_FAILED;
1 lỗi khác (STAGE_FAILED hoặc mã khâu riêng như ADDRESS_MATRIX_NOT_APPROVED); 2 sai cú pháp lệnh.
--degrade là tên cũ của --oom-level (docs/adr/0100).

Biến môi trường: DUB_CONFIG (file cấu hình), DUB_PROFILE (profile mặc định), DUB_PROGRESS_FD (fd kênh
tiến độ), DUB_LOG_LEVEL (mức log, mặc định INFO), DUB_VALIDATE_JOB=1 (kiểm job.json theo schema sau khi
khâu xong), DUBCORE_FAKE_OOM=n (giả lập OOM khi oom_level < n; 1 nghĩa là chỉ lần chạy đầu bị OOM).
"""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import os
import signal
import sys
import time
from pathlib import Path
from typing import Any, Mapping, NoReturn, Sequence

from dubcore.core import jobfile, progress, stage_api
from dubcore.core.config import (
    default_config_path,
    default_paths,
    default_profile,
    load_config,
    profile_device,
    with_default_options,
    with_default_run,
)
from dubcore.core.errors import EXIT_USAGE, make_error
from dubcore.core.interfaces import (
    INTERFACE_VERSION,
    TASK_STAGE,
    UNEXPECTED_STAGE_CODE,
    AdapterError,
    Stage,
    stage_error,
)
from dubcore.core.registry import (
    JOB_OPTION_ADAPTER,
    PREVIEW_TASK,
    override_stage,
    resolve_stage,
    validate_command,
)
from dubcore.core.selfcheck import check_profile, format_report, torch_reserved_peak_mb
from dubcore.core.stage_api import STAGE_ORDER, TaskOutcome, resolve_entrypoint

log = logging.getLogger("dubcore.run")

SELFCHECK = "selfcheck"
COMMANDS: tuple[str, ...] = (*(s.value for s in STAGE_ORDER), *TASK_STAGE, PREVIEW_TASK, SELFCHECK)
FAKE_OOM_ENV = "DUBCORE_FAKE_OOM"
VALIDATE_ENV = "DUB_VALIDATE_JOB"
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
_LOG_HANDLER_NAME = "dubcore.run.stderr"


class UsageError(Exception):
    """Sai cú pháp dòng lệnh (mã thoát 2)."""


class OutOfMemoryError(RuntimeError):
    """OOM giả lập bằng DUBCORE_FAKE_OOM; cùng tên lớp với torch.cuda.OutOfMemoryError nên is_oom() nhận."""


class TaskFileError(RuntimeError):
    """File task nghe thử thiếu hoặc hỏng."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise UsageError(message)


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="python -m dubcore.run",
                description="Chạy một khâu, một lô tác vụ lẻ hoặc nghe thử của pipeline lồng tiếng.")
    p.add_argument("command", choices=COMMANDS, metavar="lệnh",
                   help="khâu (" + ", ".join(s.value for s in STAGE_ORDER) + "), tác vụ lẻ ("
                        + ", ".join(TASK_STAGE) + "), preview hoặc selfcheck")
    p.add_argument("targets", nargs="*", metavar="khâu.adapter",
                   help="selfcheck: adapter cần tạo thử (và nạp thử với --load)")
    p.add_argument("--job-dir", type=Path, help="thư mục job, ví dụ /data/jobs/job_7k2m9qxa")
    p.add_argument("--profile", help="gpu12, gpu24, cpu_debug hoặc dev (mặc định DUB_PROFILE hoặc gpu12)")
    p.add_argument("--preset", help="tên preset của khâu trong configs/pipeline.yaml")
    p.add_argument("--adapter", help="ép tên adapter của khâu (tham số mặc định của adapter đó)")
    p.add_argument("--oom-level", "--degrade", dest="oom_level", type=int, default=0,
                   help="1 khi runner chạy lại sau OOM: áp oom_fallback")
    p.add_argument("--segments", help="tác vụ lẻ: seg_00012,seg_00015")
    p.add_argument("--task-file", type=Path, help="preview: file task JSON")
    p.add_argument("--progress-fd", type=int, help="fd kế thừa làm kênh tiến độ (mặc định stdout gốc)")
    p.add_argument("--load", action="store_true", help="selfcheck: nạp thử model của các đích")
    p.add_argument("--strict", action="store_true", help="selfcheck: thoát 1 nếu có vấn đề")
    return p


def _prescan_progress_fd(argv: Sequence[str]) -> int | None:
    """Đọc --progress-fd trước khi parse đầy đủ để dòng error của lỗi cú pháp cũng đi đúng kênh."""
    for i, arg in enumerate(argv):
        value: str | None = None
        if arg == "--progress-fd" and i + 1 < len(argv):
            value = argv[i + 1]
        elif arg.startswith("--progress-fd="):
            value = arg.split("=", 1)[1]
        if value is not None:
            try:
                return int(value)
            except ValueError:
                return None
    return progress.progress_fd_from_env()


def _parse_segments(raw: str | None) -> list[str]:
    if not raw:
        return []
    items = [s.strip() for s in raw.split(",") if s.strip()]
    return list(dict.fromkeys(items))   # bỏ trùng, giữ thứ tự


def setup_logging() -> None:
    """Log ra stderr (runner chuyển stderr vào logs/{khâu}.log)."""
    root = logging.getLogger()
    if any(getattr(h, "name", None) == _LOG_HANDLER_NAME for h in root.handlers):
        return
    handler = logging.StreamHandler(sys.stderr)
    handler.name = _LOG_HANDLER_NAME
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    root.addHandler(handler)
    level = os.environ.get("DUB_LOG_LEVEL", "INFO").upper()
    root.setLevel(getattr(logging, level, logging.INFO))


def _same_file(fd: int, path: Path) -> bool:
    try:
        a, b = os.fstat(fd), os.stat(path)
    except OSError:
        return False
    return (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino)


def _attach_job_log(job_dir: Path | None, name: str) -> logging.Handler | None:
    """Thêm logs/{name}.log của job, trừ khi stderr đã là chính file đó (runner đã chuyển stderr vào)."""
    if job_dir is None or not job_dir.is_dir():
        return None
    path = job_dir / jobfile.log_rel(name)
    if _same_file(2, path):
        return None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(path, encoding="utf-8")
    except OSError as e:
        log.warning("không mở được %s: %s", path, e)
        return None
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    logging.getLogger().addHandler(handler)
    return handler


def _install_sigterm() -> None:
    """SIGTERM (huỷ job) thành SystemExit(143) để khối finally và unload() kịp chạy; runner gửi SIGKILL
    sau vài giây nếu tiến trình kẹt trong code C."""
    def handler(signum: int, _frame: object) -> None:
        log.warning("nhận tín hiệu %s, dừng tiến trình", signal.Signals(signum).name)
        raise SystemExit(128 + signum)

    with contextlib.suppress(ValueError):  # chỉ đặt được ở luồng chính
        signal.signal(signal.SIGTERM, handler)


def _fake_oom_level() -> int:
    raw = os.environ.get(FAKE_OOM_ENV, "").strip().lower()
    if not raw or raw in ("0", "false", "no"):
        return 0
    try:
        return max(0, int(raw))
    except ValueError:
        return 1


def _maybe_fake_oom(oom_level: int) -> None:
    n = _fake_oom_level()
    if n and oom_level < n:
        raise OutOfMemoryError(f"CUDA out of memory (giả lập bằng {FAKE_OOM_ENV}={n}, oom_level={oom_level})")


def _preset_label(cfg: Mapping[str, Any], stage: Stage, requested: str | None, st: Mapping[str, Any]) -> str:
    """Tên preset của lần chạy: preset có thật trong presets.<khâu>, nếu không thì tên adapter đã chọn."""
    presets = (cfg.get("presets") or {}).get(stage.value) or {}
    if requested and requested in presets:
        return requested
    return str(st.get("adapter"))


def _summary(result: Any) -> dict[str, Any] | None:
    if isinstance(result, TaskOutcome):
        return result.as_dict()
    if isinstance(result, Mapping):
        return dict(result)
    return None


class _Run:
    """Trạng thái một lần chạy để làm giàu dòng error (adapter, profile...)."""

    def __init__(self, command: str, stage: Stage) -> None:
        self.command = command
        self.stage = stage
        self.adapter: str | None = None
        self.preset: str | None = None
        self.profile: str | None = None
        self.oom_level = 0
        self.job_dir: Path | None = None

    @property
    def error_stage(self) -> Stage | str:
        """Khoá cho stage_error: tên tác vụ (synthesize -> tts) hoặc khâu; preview tính như tts."""
        return self.stage if self.command == PREVIEW_TASK else self.command


def _check_usage(args: argparse.Namespace) -> None:
    cmd = args.command
    if args.oom_level < 0:
        raise UsageError("--oom-level phải >= 0")
    if cmd == SELFCHECK:
        if args.job_dir or args.task_file or args.segments:
            raise UsageError("selfcheck không nhận --job-dir, --task-file, --segments")
        return
    if args.targets:
        raise UsageError(f"{cmd} không nhận tham số vị trí thừa: {' '.join(args.targets)}")
    if args.load or args.strict:
        raise UsageError("--load và --strict chỉ dùng với selfcheck")
    if cmd == PREVIEW_TASK:
        if args.task_file is None:
            raise UsageError("preview cần --task-file")
        if args.job_dir or args.segments or args.adapter:
            raise UsageError("preview không nhận --job-dir, --segments, --adapter (dùng --preset)")
        return
    if args.job_dir is None:
        raise UsageError(f"{cmd} cần --job-dir")
    if args.task_file is not None:
        raise UsageError("--task-file chỉ dùng với preview")


def _job_cfg(args: argparse.Namespace, run: _Run, cfg: Mapping[str, Any], config_path: Path,
             segments: list[str]) -> tuple[dict[str, Any], Path]:
    """Dựng cfg cho khâu hoặc tác vụ lẻ chạy trên một thư mục job."""
    job_dir = Path(args.job_dir).expanduser().resolve()
    run.job_dir = job_dir
    stage, _, is_task = validate_command(args.command, segments)
    job = jobfile.load(job_dir)
    job_options = job.get("options") or {}
    st = resolve_stage(cfg, stage, run.profile or "", args.oom_level, args.preset, job_options)
    if args.adapter and args.adapter != st.get("adapter"):
        st = override_stage(st, {"adapter": args.adapter, "params": {}})
    requested = args.preset
    if requested is None and stage in JOB_OPTION_ADAPTER:
        group, key = JOB_OPTION_ADAPTER[stage]
        requested = (job_options.get(group) or {}).get(key)
    run.adapter = str(st.get("adapter"))
    run.preset = args.adapter or _preset_label(cfg, stage, requested, st)
    run_cfg: dict[str, Any] = {
        "interface_version": INTERFACE_VERSION,
        "command": args.command,
        "stage": stage.value,
        "profile": run.profile,
        "device": profile_device(cfg, run.profile or ""),
        "degrade": args.oom_level,
        "oom_level": args.oom_level,
        "adapter": run.adapter,
        "preset": run.preset,
        "job_dir": str(job_dir),
        "run": with_default_run(job.get("run"), job.get("run_no")),
        "options": with_default_options(cfg, job_options),
        "stages": {stage.value: st},
        "stages_default": {stage.value: resolve_stage(cfg, stage, run.profile or "", args.oom_level)},
        "paths": default_paths(cfg),
        "models_dir": cfg.get("models_dir"),
        "config_path": str(config_path),
    }
    if stage is Stage.DIARIZE:     # gán người nói có LLM đọc kịch bản dùng adapter dịch của job (ADR 1017)
        try:
            run_cfg["stages"][Stage.TRANSLATE.value] = resolve_stage(
                cfg, Stage.TRANSLATE, run.profile or "", 0, None, job_options)
        except Exception as e:   # cấu hình dịch hỏng không chặn khâu diarize: chỉ không có bước LLM
            log.warning("không dựng được cấu hình dịch cho bước gán người nói bằng LLM: %s", e)
    if stage is Stage.TRANSLATE:   # ngân sách âm tiết theo tốc độ nói của giọng TTS job sẽ dùng (ADR 0993)
        from dubcore.translate.budget import resolve_sec_per_syllable

        run_cfg["tts_sec_per_syllable"] = resolve_sec_per_syllable(cfg, run.profile or "", job_options)
    if is_task:
        run_cfg["task_params"] = dict(job.get("task_params") or {})
        run_cfg["segments"] = list(segments)
        if segments:
            jobfile.find_segments(job, segments)   # câu không có trong job.json thì báo lỗi ngay
    return run_cfg, job_dir


def _preview_cfg(args: argparse.Namespace, run: _Run, cfg: Mapping[str, Any],
                 config_path: Path) -> tuple[dict[str, Any], Path]:
    task_file = Path(args.task_file).expanduser().resolve()
    try:
        task = json.loads(task_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise TaskFileError(f"không đọc được file task nghe thử {task_file}: {e}") from e
    if not isinstance(task, dict) or not isinstance(task.get("items"), list):
        raise TaskFileError(f"file task nghe thử phải có mảng items: {task_file}")
    requested = args.preset or task.get("adapter")
    st = resolve_stage(cfg, Stage.TTS, run.profile or "", args.oom_level, requested)
    run.adapter = str(st.get("adapter"))
    run.preset = _preset_label(cfg, Stage.TTS, requested, st)
    run_cfg: dict[str, Any] = {
        "interface_version": INTERFACE_VERSION,
        "command": PREVIEW_TASK,
        "stage": Stage.TTS.value,
        "profile": run.profile,
        "device": profile_device(cfg, run.profile or ""),
        "degrade": args.oom_level,
        "oom_level": args.oom_level,
        "adapter": run.adapter,
        "preset": run.preset,
        "task_file": str(task_file),
        "options": with_default_options(cfg, None),
        "stages": {Stage.TTS.value: st},
        "stages_default": {Stage.TTS.value: resolve_stage(cfg, Stage.TTS, run.profile or "", args.oom_level)},
        "paths": default_paths(cfg),
        "models_dir": cfg.get("models_dir"),
        "config_path": str(config_path),
    }
    return run_cfg, task_file


def _run_selfcheck(args: argparse.Namespace, channel: progress.ProgressChannel) -> int:
    profile = args.profile or default_profile()
    config_path = default_config_path()
    try:
        cfg = load_config(config_path)
    except AdapterError as e:
        error = make_error("MODEL_LOAD_FAILED", str(e), adapter_code=e.code)
        sys.stderr.write(f"selfcheck: không nạp được cấu hình: {e}\n")
        channel.error(error, command=SELFCHECK, exit_code=11)
        return 11
    report = check_profile(cfg, profile, config_path=config_path, targets=args.targets, load=args.load)
    sys.stderr.write(format_report(report))
    sys.stderr.flush()
    channel.done(command=SELFCHECK, selfcheck=report)
    return 1 if args.strict and report["problems"] else 0


def _run_command(args: argparse.Namespace, channel: progress.ProgressChannel) -> int:
    command: str = args.command
    stage = Stage.TTS if command == PREVIEW_TASK else TASK_STAGE.get(command) or Stage(command)
    run = _Run(command, stage)
    run.profile = args.profile or default_profile()
    run.oom_level = args.oom_level
    channel.stage = stage.value
    segments = _parse_segments(args.segments)
    handler = None
    if command != PREVIEW_TASK:
        handler = _attach_job_log(Path(args.job_dir).expanduser(), command)
    t0 = time.monotonic()
    try:
        config_path = default_config_path()
        cfg = load_config(config_path)
        if command == PREVIEW_TASK:
            run_cfg, target = _preview_cfg(args, run, cfg, config_path)
            entry = stage_api.PREVIEW_ENTRYPOINT
        else:
            run_cfg, target = _job_cfg(args, run, cfg, config_path, segments)
            entry = stage_api.TASK_ENTRYPOINTS.get(command) or stage_api.STAGE_ENTRYPOINTS[stage]
        log.info("bắt đầu %s: adapter %s (preset %s), profile %s, oom_level %d, python %s",
                 command, run.adapter, run.preset, run.profile, run.oom_level, sys.executable)
        channel.started(command=command, adapter=run.adapter, preset=run.preset, profile=run.profile,
                        oom_level=run.oom_level, segments=segments or None, pid=os.getpid(),
                        python=sys.executable)
        _maybe_fake_oom(run.oom_level)
        fn = resolve_entrypoint(*entry)
        if command == PREVIEW_TASK:
            result = fn(target, run_cfg, channel)
        elif command in TASK_STAGE:
            result = fn(command, target, run_cfg, list(segments), channel)
        else:
            result = fn(target, run_cfg, channel)
        if command != PREVIEW_TASK and os.environ.get(VALIDATE_ENV, "") not in ("", "0", "false"):
            jobfile.load(target, validate=True)
        elapsed = round(time.monotonic() - t0, 2)
        done: dict[str, Any] = {"command": command, "adapter": run.adapter, "preset": run.preset,
                                "elapsed_sec": elapsed, "torch_reserved_peak_mb": torch_reserved_peak_mb()}
        summary = _summary(result)
        if summary is not None:
            done["summary"] = summary
        channel.done(**done)
        log.info("xong %s sau %.2f giây", command, elapsed)
        return 0
    except Exception as exc:
        error, code = stage_error(run.error_stage, exc)
        details = error["details"]
        if run.adapter:
            details.setdefault("adapter", run.preset or run.adapter)
        if error["code"] == "GPU_OUT_OF_MEMORY":
            details.setdefault("profile", run.profile)
            details.setdefault("oom_level", run.oom_level)
        log.error("%s lỗi %s (adapter_code %s, mã thoát %d): %s", command, error["code"],
                  details.get("adapter_code"), code, error["message"], exc_info=True)
        channel.error(error, command=command, exit_code=code)
        return code
    finally:
        if handler is not None:
            logging.getLogger().removeHandler(handler)
            handler.close()


def execute(argv: Sequence[str], channel: progress.ProgressChannel) -> int:
    """Chạy lệnh với kênh tiến độ đã mở (test gọi trực tiếp với MemoryChannel). Trả mã thoát."""
    try:
        args = build_parser().parse_intermixed_args(list(argv))   # cho phép đích selfcheck sau tuỳ chọn
        _check_usage(args)
    except UsageError as e:
        error = make_error(UNEXPECTED_STAGE_CODE, f"sai cú pháp lệnh: {e}", adapter_code="USAGE_ERROR")
        log.error("sai cú pháp lệnh: %s", e)
        sys.stderr.write(build_parser().format_usage())
        channel.error(error, exit_code=EXIT_USAGE)
        return EXIT_USAGE
    if args.command == SELFCHECK:
        return _run_selfcheck(args, channel)
    return _run_command(args, channel)


def main(argv: Sequence[str] | None = None) -> int:
    """python -m dubcore.run ...: mở kênh tiến độ trước mọi việc khác rồi chạy execute()."""
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        fd = _prescan_progress_fd(args)
    except ValueError as e:
        sys.stderr.write(f"dubcore.run: {e}\n")
        fd = None
    try:
        channel: progress.ProgressChannel = progress.open_channel(fd)
    except (OSError, ValueError) as e:
        sys.stderr.write(f"dubcore.run: không mở được kênh tiến độ fd {fd}: {e}\n")
        channel = progress.open_channel(None)
    progress.set_current(channel)
    setup_logging()
    _install_sigterm()
    try:
        return execute(args, channel)
    finally:
        progress.set_current(None)
        logging.shutdown()
        channel.close()


__all__ = ["COMMANDS", "SELFCHECK", "OutOfMemoryError", "TaskFileError", "UsageError", "build_parser",
           "execute", "main", "setup_logging"]
