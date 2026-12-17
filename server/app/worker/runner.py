"""Runner: chạy một khâu hoặc một lô task lẻ trong tiến trình con `<venv>/bin/python -m dubcore.run`.

Hợp đồng (Giao diện nội bộ; Thiết kế hệ thống, Chạy model trên GPU; ADR 0100, 0101, 0106, 0860–0866):

Khâu (StageRunner.run, gọi từ task Celery run_stage):
1. Khoá jobs (FOR NO KEY UPDATE), chỉ chạy khi job running, khâu còn pending, attempt khớp job_stages.attempt
   và job không có cancel_requested; ngược lại bỏ qua (task trùng hoặc cũ) và không đổi gì. Riêng trường
   hợp job đã có cancel_requested khi task tới lượt: khâu chưa bắt đầu nên gọi ngay
   orchestrator.on_stage_cancelled để job thành cancelled (ADR 0862).
2. Đặt khâu running (started_at, worker_id, adapter, profile, heartbeat_at), phát stage.started (sau commit).
3. Xuất CSDL ra job.json bằng jobfile_sync.export_job_json (khối run, ma trận đã duyệt cho translate).
4. Dựng lệnh bằng `dubcore.core.registry.stage_command(cfg, stage, job_dir, profile, oom_level,
   job_options=options)`: tts lấy options.tts.adapter, translate lấy options.translation.adapter, khâu khác
   theo configs/pipeline.yaml sau khi áp profile (diarize.enabled=false thì single_speaker). DUB_TRACE=1 bọc
   lệnh bằng viztracer (một file trace mỗi khâu ở /data/traces/).
5. Chạy tiến trình con trong nhóm tiến trình riêng (start_new_session) với kênh tiến độ là một pipe riêng
   truyền bằng `--progress-fd N` (pass_fds); stdout và stderr ghi nối vào logs/{stage}.log (ADR 0860). Đọc
   từng dòng bằng `dubcore.core.progress.parse_event` (dòng hỏng thì ghi cảnh báo, bỏ qua); progress cập nhật
   job_stages.progress, jobs.progress theo trọng số và phát stage.progress tối đa 2 lần mỗi giây.
6. Song song: heartbeat mỗi 10 giây (job_stages.heartbeat_at và worker:{kind}:status), kiểm cờ
   cancel:{job_id} mỗi giây (SIGTERM cho nhóm tiến trình, sau 3 giây SIGKILL; khâu về pending), lấy mẫu
   pynvml mỗi 0,5 giây (worker GPU) để tính gpu_peak_mb = đỉnh toàn GPU trừ mức nền đo ngay trước khi khởi
   tiến trình con, timeout khâu = min(timeout_s của khâu trong cấu hình, 3 × độ dài video + 600 giây) (kill,
   STAGE_TIMEOUT; ADR 0869).
7. Kết thúc: mã 0 và dòng done -> orchestrator.on_stage_finished(ok=True, stats) (nhập job.json, khâu done,
   stage.completed, advance_job). Mã 10 hoặc dòng error GPU_OUT_OF_MEMORY lần đầu -> chạy lại ngay với
   --oom-level 1 (config.degraded = true); lần hai -> failed GPU_OUT_OF_MEMORY với details {stage,
   adapter, profile, vram_total_mb, downgraded, tried}. Lỗi khác -> on_stage_finished(ok=False, error) với
   error của dòng error (hoặc `dubcore.core.errors.error_from_exit`). Huỷ -> orchestrator.on_stage_cancelled.

Task lẻ (SingleTaskRunner.run, gọi từ run_single_tasks): nhận các task còn queued (FOR UPDATE SKIP LOCKED),
gom thêm task queued cùng job, cùng action (cùng adapter vì adapter theo options của job); synthesize,
retranslate, shorten, address_suggest chạy `stage_command(cfg, action, job_dir, profile, segments=[...],
job_options=...)` với job.json kèm task_params từng câu; preview ghi file task rồi chạy
`registry.preview_command`. Kết quả từng task (dạng của ADR 0641, dựng từ job.json sau khi tiến trình con
thoát) giao cho orchestrator.on_task_finished (nhập vào CSDL, phát segment.updated rồi task.updated).

Khởi động worker (app.worker.signals): reconcile_on_startup, publish_capabilities (worker GPU), luồng
HeartbeatThread ghi worker:{kind}:status mỗi 10 giây.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import queue
import signal
import socket
import subprocess
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import IO, Any, Literal

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.core import events, storage
from app.core.enums import (
    STAGE_QUEUE,
    StageName,
    StageQueue,
    StageStatus,
    TaskAction,
    TaskStatus,
    weighted_progress,
)
from app.core.heartbeat import (
    WorkerKind,
    cancel_key,
    read_worker_status,
    write_gpu_capabilities,
    write_worker_status,
)
from app.core.redis import get_redis
from app.core.timeutil import utcnow
from app.db.models import Job, JobStage, Speaker, Task, Voice
from app.db.session import get_for_update, lock_job, session_scope
from app.errors import stage_error_payload
from app.ids import parse_speaker_id, segment_id
from app.settings import get_settings

logger = logging.getLogger(__name__)

# ---- Hằng số của hợp đồng ----
CANCEL_POLL_SEC = 1.0
TERMINATE_GRACE_SEC = 3.0  # SIGTERM rồi chờ 3 giây mới SIGKILL; tổng không quá 5 giây
HEARTBEAT_INTERVAL_SEC = 10.0
VRAM_SAMPLE_SEC = 0.5
PROGRESS_MAX_PER_SEC = 2.0
STAGE_TIMEOUT_FACTOR = 3.0
STAGE_TIMEOUT_EXTRA_SEC = 600.0
MAX_OOM_LEVEL = 1  # chỉ hạ một bậc
EXIT_OK = 0
EXIT_OOM = 10  # STAGE_EXIT_CODES["GPU_OUT_OF_MEMORY"] (ADR 0100)
EXIT_CANCELLED = 143  # 128 + SIGTERM
LOOP_TICK_SEC = 0.1
PROGRESS_LOCK_TIMEOUT = "2s"  # ghi tiến độ không bao giờ chờ khoá lâu (bỏ lần ghi đó)
GPU_STAGE_START_MESSAGE = "Đang nạp model, khoảng 30 giây"
SELFCHECK_TIMEOUT_SEC = 60.0
# Mã của một lần khởi động worker (app.worker.signals đặt lúc celeryd_init, tiến trình con của pool kế thừa):
# heartbeat mang mã này để lần khởi động sau không giữ "việc đang chạy" của lần trước (ADR 0869).
WORKER_BOOT_ENV = "VIDUB_WORKER_BOOT"
# Gọi lại orchestrator khi CSDL lỗi tạm thời (deadlock, chờ khoá quá lâu, mất kết nối): số lần và chờ giữa.
DB_RETRY_ATTEMPTS = 4
DB_RETRY_BACKOFF_SEC = (0.5, 1.0, 2.0)
# Tham số task lưu theo câu ({"seg_00031": 46}); job.json chỉ nhận số của từng câu (schemas taskParams).
_PER_SEGMENT_PARAMS = ("max_chars", "max_syllables", "readdress")

StageOutcomeStatus = Literal["done", "failed", "cancelled", "skipped"]

# Khâu GPU: tiến trình con nạp model nên stage.started kèm câu báo nạp model.
GPU_STAGES: frozenset[StageName] = frozenset(s for s, q in STAGE_QUEUE.items() if q is StageQueue.GPU)

# Tác vụ lẻ chạy bằng adapter dịch của job; synthesize và preview chạy bằng adapter TTS.
TRANSLATE_ACTIONS: frozenset[str] = frozenset(
    {TaskAction.RETRANSLATE.value, TaskAction.SHORTEN.value, TaskAction.ADDRESS_SUGGEST.value}
)


def stage_timeout_sec(media_duration: float | None, configured: Any = None) -> float:
    """Thời gian tối đa của một khâu: 3 lần độ dài video cộng 10 phút (Thiết kế hệ thống); chưa biết độ dài
    (trước extract) thì tính theo độ dài tối đa cho phép (MAX_MEDIA_DURATION_SEC). Khâu có `timeout_s` trong
    configs/pipeline.yaml (code khung: quá timeout_s của khâu là STAGE_TIMEOUT) thì lấy số nhỏ hơn, nên khâu
    bị dừng khi vượt bất kỳ giới hạn nào (ADR 0869)."""
    if media_duration is None or media_duration <= 0:
        media_duration = get_settings().MAX_MEDIA_DURATION_SEC
    limit = STAGE_TIMEOUT_FACTOR * float(media_duration) + STAGE_TIMEOUT_EXTRA_SEC
    if isinstance(configured, int | float) and not isinstance(configured, bool) and configured > 0:
        limit = min(limit, float(configured))
    return limit


class ProgressThrottle:
    """Gộp sự kiện tiến độ còn tối đa `max_per_sec` lần mỗi giây; sự kiện cuối (fraction 1) luôn qua."""

    def __init__(
        self, max_per_sec: float = PROGRESS_MAX_PER_SEC, clock: Callable[[], float] = time.monotonic
    ) -> None:
        if max_per_sec <= 0:
            raise ValueError("max_per_sec phải dương")
        self._interval = 1.0 / max_per_sec
        self._clock = clock
        self._last: float | None = None
        self._lock = threading.Lock()

    def should_emit(self, fraction: float) -> bool:
        with self._lock:
            now = self._clock()
            if fraction >= 1.0 or self._last is None or now - self._last >= self._interval:
                self._last = now
                return True
            return False


# ---- Kết quả ----
@dataclass(frozen=True, slots=True)
class StageOutcome:
    """Kết quả một lần StageRunner.run."""

    status: StageOutcomeStatus
    adapter: str | None = None
    elapsed_sec: float | None = None
    gpu_peak_mb: int | None = None
    torch_reserved_peak_mb: int | None = None
    oom_level: int = 0
    degraded: bool = False
    returncode: int | None = None
    error: dict[str, Any] | None = None  # {code, message, details} theo mã lỗi khâu


@dataclass(frozen=True, slots=True)
class SingleTasksOutcome:
    """Kết quả một lần SingleTaskRunner.run: task done, failed và task bỏ qua (không còn queued)."""

    done: tuple[str, ...] = ()
    failed: tuple[str, ...] = ()
    skipped: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ReconcileReport:
    """reconcile_on_startup: khâu đưa về pending và đẩy lại, khâu failed WORKER_LOST, task lẻ đẩy lại."""

    requeued: tuple[tuple[str, str], ...] = ()  # (job_id, stage)
    failed: tuple[tuple[str, str], ...] = ()
    tasks_requeued: tuple[str, ...] = ()
    tasks_failed: tuple[str, ...] = ()


@dataclass(slots=True)
class RunnerContext:
    """Thông tin của tiến trình worker, dựng khi worker khởi động; cfg đọc lại khi file cấu hình đổi."""

    kind: WorkerKind
    worker_id: str
    profile: str
    config_path: Path
    cfg: Mapping[str, Any] = field(default_factory=dict)
    config_fingerprint: tuple[tuple[str, int, int], ...] = ()


# ---- Ngữ cảnh worker ----
_CONTEXT: RunnerContext | None = None
_CONTEXT_LOCK = threading.Lock()


def load_pipeline_config(config_path: Path | None = None) -> dict[str, Any]:
    """configs/pipeline.yaml (DUB_CONFIG) đã gộp includes và mở rộng ${VAR}."""
    from dubcore.core.registry import load_config

    path = config_path or Path(get_settings().DUB_CONFIG)
    return load_config(path)


def build_context(kind: WorkerKind, worker_id: str | None = None) -> RunnerContext:
    """Ngữ cảnh mới theo Settings hiện hành (profile DUB_PROFILE, cấu hình DUB_CONFIG)."""
    from dubcore.core.config import config_fingerprint

    settings = get_settings()
    config_path = Path(settings.DUB_CONFIG)
    fingerprint = config_fingerprint(config_path)  # lấy trước khi đọc: file đổi giữa chừng thì lần sau đọc
    return RunnerContext(
        kind=kind,
        worker_id=worker_id or os.environ.get("VIDUB_WORKER_ID") or f"{kind}@{socket.gethostname()}",
        profile=settings.DUB_PROFILE,
        config_path=config_path,
        cfg=load_pipeline_config(config_path),
        config_fingerprint=fingerprint,
    )


def configure_context(kind: WorkerKind, worker_id: str | None = None) -> RunnerContext:
    """Gọi khi worker khởi động (app.worker.signals); task sau đó dùng chung ngữ cảnh này."""
    global _CONTEXT
    context = build_context(kind, worker_id)
    with _CONTEXT_LOCK:
        _CONTEXT = context
    return context


def reset_context() -> None:
    """Bỏ ngữ cảnh đã dựng (test, hoặc sau khi đổi cấu hình)."""
    global _CONTEXT
    with _CONTEXT_LOCK:
        _CONTEXT = None


def current_context(kind: WorkerKind) -> RunnerContext:
    """Ngữ cảnh của worker; chưa cấu hình (chạy task ngoài worker Celery) thì dựng theo Settings. Loại
    worker luôn theo việc đang chạy (khâu CPU hay GPU) để heartbeat ghi đúng khoá."""
    with _CONTEXT_LOCK:
        context = _CONTEXT
    context = configure_context(kind) if context is None else _refresh_config(context)
    if context.kind != kind:
        return replace(context, kind=kind)
    return context


def _refresh_config(context: RunnerContext) -> RunnerContext:
    """Đọc lại cấu hình khi pipeline.yaml hoặc file include đổi. Tiến trình con dubcore.run luôn đọc file hiện
    hành; worker giữ cấu hình cũ sẽ dựng lệnh bằng python của venv cũ (đổi adapter diarize sang moss mà không
    khởi động lại worker thì moss chạy trong venv speech và lỗi MODEL_LOAD_FAILED). File mới đọc lỗi (đang sửa
    dở) thì giữ cấu hình cũ, lần sau thử lại."""
    global _CONTEXT
    from dubcore.core.config import config_fingerprint

    fingerprint = config_fingerprint(context.config_path)
    if fingerprint == context.config_fingerprint:
        return context
    try:
        cfg = load_pipeline_config(context.config_path)
    except Exception:
        logger.exception("Cấu hình %s đã đổi nhưng đọc lỗi, giữ cấu hình cũ", context.config_path)
        return context
    fresh = replace(context, cfg=cfg, config_fingerprint=fingerprint)
    with _CONTEXT_LOCK:
        if _CONTEXT is context:
            _CONTEXT = fresh
    logger.info("Đã đọc lại cấu hình %s", context.config_path)
    return fresh


def worker_kind_for_stage(stage: StageName | str) -> WorkerKind:
    return "cpu" if STAGE_QUEUE[StageName(stage)] is StageQueue.CPU else "gpu"


# ---- Tiện ích tiến trình con ----
def model_label(stage_cfg: Mapping[str, Any]) -> str | None:
    """Mô tả checkpoint của khâu cho job_stages.model và /system/status (tên thư mục hoặc tên model, kèm
    compute_type, quant, batch nếu có; bước con căn mốc ghi thêm). None khi adapter không có model (ffmpeg,
    mock)."""
    params = stage_cfg.get("params") or {}
    if not isinstance(params, Mapping):
        return None
    raw = None
    for key in ("model", "model_dir", "ckpt_file", "checkpoint_dir", "model_path", "model_name"):
        value = params.get(key)
        if isinstance(value, str) and value:
            raw = value
            break
    if raw is None:
        return None
    name = raw.rstrip("/")
    if "/" in name and name.startswith(("/", ".")):
        name = Path(name).name
    extras = []
    for key, fmt in (("compute_type", "{}"), ("quant", "{}"), ("batch_size", "batch {}")):
        value = params.get(key)
        if value is not None and not isinstance(value, Mapping):
            extras.append(fmt.format(value))
    label = " ".join([name, *extras])
    align = stage_cfg.get("align")
    if isinstance(align, Mapping) and align.get("adapter"):
        label += f", căn mốc bằng {align['adapter']}"
    return label


def _python_has_viztracer(python: str) -> bool:
    venv = Path(python).parent.parent
    return any(venv.glob("lib/python*/site-packages/viztracer"))


def wrap_with_viztracer(command: Sequence[str], trace_path: Path) -> list[str]:
    """DUB_TRACE=1: `<python> -m viztracer -o <trace> --include_files <dubcore> <server> --max_stack_depth 15
    --ignore_c_function -m dubcore.run ...` (Thiết kế hệ thống, Truy vết bằng viztracer: chỉ ghi vết mã của
    dubcore và server, không vào torch). Venv không có viztracer thì giữ nguyên lệnh và ghi cảnh báo."""
    cmd = list(command)
    if len(cmd) < 3 or cmd[1:3] != ["-m", "dubcore.run"]:
        return cmd
    if not _python_has_viztracer(cmd[0]):
        logger.warning("DUB_TRACE=1 nhưng venv %s không có viztracer; chạy không truy vết", cmd[0])
        return cmd
    import dubcore

    trace_path.parent.mkdir(parents=True, exist_ok=True)
    include_dubcore = str(Path(dubcore.__file__).resolve().parent)
    include_server = str(Path(__file__).resolve().parents[1])  # gói app của server
    return [
        cmd[0],
        "-m",
        "viztracer",
        "-o",
        str(trace_path),
        "--include_files",
        include_dubcore,
        include_server,
        "--max_stack_depth",
        "15",
        "--ignore_c_function",
        *cmd[1:],
    ]


def child_env(context: RunnerContext) -> dict[str, str]:
    """Môi trường của tiến trình con: kế thừa, cộng DUB_PROFILE, DUB_CONFIG, DUB_DATA_DIR của worker."""
    settings = get_settings()
    env = dict(os.environ)
    env.update(
        {
            "DUB_PROFILE": context.profile,
            "DUB_CONFIG": str(context.config_path),
            "DUB_DATA_DIR": str(settings.DUB_DATA_DIR),
            "PYTHONUNBUFFERED": "1",
        }
    )
    env.pop("DUB_PROGRESS_FD", None)  # kênh tiến độ truyền bằng --progress-fd
    return env


class ChildProcess:
    """Tiến trình con dubcore.run cùng đầu đọc của kênh tiến độ (pipe riêng)."""

    def __init__(self, popen: subprocess.Popen[bytes], progress: IO[bytes], log_file: IO[bytes]) -> None:
        self.popen = popen
        self.progress = progress
        self.log_file = log_file

    @property
    def pid(self) -> int:
        return self.popen.pid

    def poll(self) -> int | None:
        return self.popen.poll()

    def wait(self, timeout: float | None = None) -> int:
        return self.popen.wait(timeout)

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self.progress.close()
        with contextlib.suppress(OSError):
            self.log_file.close()


def spawn_child(command: Sequence[str], log_path: Path, *, cwd: Path, env: Mapping[str, str]) -> ChildProcess:
    """Khởi `command` thêm `--progress-fd N`: nhóm tiến trình riêng, stdout và stderr nối vào log_path."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    read_fd, write_fd = os.pipe()
    log_file = open(log_path, "ab")  # noqa: SIM115 - đóng trong ChildProcess.close
    try:
        argv = [*command, "--progress-fd", str(write_fd)]
        popen = subprocess.Popen(  # noqa: S603 - lệnh dựng từ registry, không từ client
            argv,
            stdin=subprocess.DEVNULL,
            stdout=log_file,
            stderr=log_file,
            cwd=str(cwd),
            env=dict(env),
            pass_fds=(write_fd,),
            start_new_session=True,
            close_fds=True,
        )
    except BaseException:
        os.close(read_fd)
        log_file.close()
        raise
    finally:
        os.close(write_fd)
    return ChildProcess(popen, os.fdopen(read_fd, "rb", buffering=0), log_file)


def terminate_group(process: subprocess.Popen[bytes], grace_sec: float = TERMINATE_GRACE_SEC) -> int:
    """SIGTERM cho cả nhóm tiến trình, chờ grace_sec, rồi SIGKILL; trả mã thoát."""
    if process.poll() is not None:
        return int(process.returncode)
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signal.SIGTERM)
    try:
        return int(process.wait(timeout=grace_sec))
    except subprocess.TimeoutExpired:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)
        return int(process.wait())


def iter_progress_events(stream: IO[bytes], *, where: str) -> Iterator[dict[str, Any]]:
    """Đọc kênh tiến độ từng dòng; dòng không phải JSON có "event" thì ghi cảnh báo và bỏ qua."""
    from dubcore.core.progress import parse_event

    for raw in iter(stream.readline, b""):
        event = parse_event(raw)
        if event is None:
            if raw.strip():
                logger.warning("%s: bỏ dòng tiến độ hỏng: %r", where, raw[:200])
            continue
        yield event


# ---- GPU (pynvml) ----
_NVML_LOCK = threading.Lock()
_NVML_STATE: dict[str, Any] = {"init": None}


def _nvml_handle() -> Any | None:
    """Handle của GPU đầu tiên mà tiến trình thấy (CUDA_VISIBLE_DEVICES); None khi không có pynvml/GPU."""
    with _NVML_LOCK:
        if _NVML_STATE["init"] is False:
            return None
        try:
            import pynvml

            if _NVML_STATE["init"] is None:
                pynvml.nvmlInit()
                _NVML_STATE["init"] = True
            visible = os.environ.get("CUDA_VISIBLE_DEVICES", "").split(",")[0].strip()
            index = int(visible) if visible.isdigit() else 0
            return pynvml.nvmlDeviceGetHandleByIndex(index)
        except Exception:
            _NVML_STATE["init"] = False
            logger.info("Không đọc được GPU qua pynvml; bỏ qua số đo GPU")
            return None


def gpu_memory_used_mb() -> int | None:
    handle = _nvml_handle()
    if handle is None:
        return None
    try:
        import pynvml

        return int(pynvml.nvmlDeviceGetMemoryInfo(handle).used // (1024 * 1024))
    except Exception:
        return None


def gpu_info() -> dict[str, Any]:
    """Tên GPU, VRAM tổng/đang dùng (MB), % dùng, nhiệt độ; rỗng khi không có GPU."""
    handle = _nvml_handle()
    if handle is None:
        return {}
    info: dict[str, Any] = {}
    try:
        import pynvml

        name = pynvml.nvmlDeviceGetName(handle)
        info["gpu_name"] = name.decode() if isinstance(name, bytes) else str(name)
        memory = pynvml.nvmlDeviceGetMemoryInfo(handle)
        info["memory_total_mb"] = int(memory.total // (1024 * 1024))
        info["memory_used_mb"] = int(memory.used // (1024 * 1024))
        with contextlib.suppress(Exception):
            info["utilization_percent"] = int(pynvml.nvmlDeviceGetUtilizationRates(handle).gpu)
        with contextlib.suppress(Exception):
            info["temperature_c"] = int(pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU))
    except Exception:
        logger.debug("Lỗi khi đọc pynvml", exc_info=True)
    return info


def gpu_total_mb() -> int | None:
    value = gpu_info().get("memory_total_mb")
    return int(value) if isinstance(value, int) else None


# ---- Ghi trạng thái trong transaction ngắn ----
def _short_lock_timeout(db: Session) -> None:
    db.execute(text(f"SET LOCAL lock_timeout = '{PROGRESS_LOCK_TIMEOUT}'"))


def _stage_progress_map(db: Session, job_id: str) -> dict[StageName, tuple[StageStatus, float]]:
    rows = db.execute(
        select(JobStage.stage, JobStage.status, JobStage.progress).where(JobStage.job_id == job_id)
    ).all()
    return {
        StageName(stage): (StageStatus(status), float(progress or 0.0)) for stage, status, progress in rows
    }


def call_with_db_retry(
    fn: Callable[..., Any],
    *args: Any,
    what: str,
    attempts: int = DB_RETRY_ATTEMPTS,
    sleep: Callable[[float], None] = time.sleep,
    **kwargs: Any,
) -> Any:
    """Gọi callback của orchestrator (tự mở transaction), thử lại khi CSDL lỗi tạm thời (OperationalError:
    deadlock, lock_timeout, mất kết nối; DBAPIError có connection_invalidated). Các callback đó idempotent
    (khâu không còn running, task đã done hoặc failed thì bỏ qua) nên gọi lại an toàn. Lỗi khác ném ngay."""
    from sqlalchemy.exc import DBAPIError, OperationalError

    for attempt in range(1, attempts + 1):
        try:
            return fn(*args, **kwargs)
        except DBAPIError as exc:
            transient = isinstance(exc, OperationalError) or bool(exc.connection_invalidated)
            if not transient or attempt >= attempts:
                raise
            delay = DB_RETRY_BACKOFF_SEC[min(attempt - 1, len(DB_RETRY_BACKOFF_SEC) - 1)]
            logger.warning("%s: CSDL lỗi tạm thời (%s), thử lại sau %.1f giây", what, exc, delay)
            sleep(delay)
    raise AssertionError("không tới được")  # pragma: no cover


# ---- Khâu ----
@dataclass(slots=True)
class _Attempt:
    """Trạng thái một lần chạy tiến trình con (một oom_level)."""

    oom_level: int
    adapter: str | None
    command: list[str] = field(default_factory=list)
    returncode: int | None = None
    done: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    torch_reserved_peak_mb: int | None = None
    metrics: dict[str, Any] = field(default_factory=dict)
    gpu_peak_mb: int | None = None
    cancelled: bool = False
    timed_out: bool = False
    timeout_sec: float | None = None
    elapsed_sec: float = 0.0


class StageRunner:
    """Chạy một khâu của một job; một đối tượng cho một task Celery run_stage."""

    def __init__(self, job_id: str, stage: StageName, attempt: int, *, context: RunnerContext) -> None:
        self.job_id = job_id
        self.stage = StageName(stage)
        self.attempt = attempt
        self.context = context
        self.throttle = ProgressThrottle()
        self.job_options: dict[str, Any] = {}
        self.media_duration: float | None = None
        self.run_no = 1
        self.adapter: str | None = None
        self._current: _Attempt | None = None
        self._vram_baseline: int | None = None
        self._vram_peak: int | None = None
        self._cancel_on_claim = False

    # -- tiện ích --
    @property
    def job_dir(self) -> Path:
        return storage.job_dir(self.job_id)

    @property
    def is_gpu(self) -> bool:
        return self.stage in GPU_STAGES

    def resolve_adapter(self, oom_level: int = 0) -> tuple[str | None, Mapping[str, Any] | None]:
        """Adapter (và cấu hình khâu) dubcore.run sẽ chọn với cùng profile, oom_level và options của job."""
        from dubcore.core.registry import resolve_stage

        try:
            st = resolve_stage(
                self.context.cfg, self.stage.value, self.context.profile, oom_level, None, self.job_options
            )
        except Exception:
            logger.warning("%s/%s: không xác định được adapter", self.job_id, self.stage, exc_info=True)
            return None, None
        return str(st.get("adapter")), st

    # -- các bước --
    def run(self) -> StageOutcome:
        """Chạy đủ các bước 1 đến 7 ở đầu module; không ném lỗi khâu ra ngoài (ghi vào CSDL và trả outcome).
        Bỏ qua (status skipped) khi khâu không còn pending, attempt lệch hoặc job có cancel_requested."""
        if not self.claim():
            if self._cancel_on_claim:
                from app.core import orchestrator

                call_with_db_retry(
                    orchestrator.on_stage_cancelled,
                    self.job_id,
                    self.stage,
                    what=f"{self.job_id}/{self.stage.value} huỷ trước khi chạy",
                )
                return StageOutcome(status="cancelled")
            return StageOutcome(status="skipped")
        started = time.monotonic()
        try:
            self.export_job_json()
        except Exception as exc:
            logger.exception("%s/%s: không xuất được job.json", self.job_id, self.stage)
            outcome = StageOutcome(
                status="failed",
                adapter=self.adapter,
                elapsed_sec=round(time.monotonic() - started, 2),
                error=stage_error_payload(
                    "STAGE_FAILED",
                    f"Không ghi được job.json trước khâu {self.stage.value}: {exc}",
                    {"stage": self.stage.value},
                ),
            )
            self.finish(outcome)
            return outcome
        outcome = self._run_with_oom_retry(started)
        self.finish(outcome)
        return outcome

    def _run_with_oom_retry(self, started: float) -> StageOutcome:
        tried: list[dict[str, Any]] = []
        oom_level = 0
        while True:
            attempt = self._execute(oom_level)
            tried.append({"oom_level": oom_level, "adapter": attempt.adapter})
            if attempt.cancelled:
                return StageOutcome(
                    status="cancelled",
                    adapter=attempt.adapter,
                    elapsed_sec=round(time.monotonic() - started, 2),
                    oom_level=oom_level,
                    degraded=oom_level > 0,
                    returncode=attempt.returncode,
                )
            if self._is_oom(attempt) and oom_level < MAX_OOM_LEVEL:
                logger.warning("%s/%s: hết VRAM, chạy lại với --oom-level 1", self.job_id, self.stage)
                oom_level += 1
                continue
            break
        elapsed = round(time.monotonic() - started, 2)
        common = {
            "adapter": attempt.adapter,
            "elapsed_sec": elapsed,
            "gpu_peak_mb": attempt.gpu_peak_mb,
            "torch_reserved_peak_mb": attempt.torch_reserved_peak_mb,
            "oom_level": oom_level,
            "degraded": oom_level > 0,
            "returncode": attempt.returncode,
        }
        if attempt.returncode == EXIT_OK and attempt.done is not None and not attempt.timed_out:
            return StageOutcome(status="done", **common)
        return StageOutcome(status="failed", error=self._failure_error(attempt, tried), **common)

    @staticmethod
    def _is_oom(attempt: _Attempt) -> bool:
        if attempt.timed_out:
            return False
        return attempt.returncode == EXIT_OOM or (
            attempt.error is not None and attempt.error.get("code") == "GPU_OUT_OF_MEMORY"
        )

    def _failure_error(self, attempt: _Attempt, tried: list[dict[str, Any]]) -> dict[str, Any]:
        if attempt.timed_out:
            timeout = attempt.timeout_sec or stage_timeout_sec(self.media_duration)
            return stage_error_payload(
                "STAGE_TIMEOUT",
                f"Khâu {self.stage.value} chạy quá {int(timeout)} giây nên đã bị dừng.",
                {"stage": self.stage.value, "adapter": attempt.adapter, "timeout_sec": timeout},
            )
        if self._is_oom(attempt):
            details: dict[str, Any] = dict((attempt.error or {}).get("details") or {})
            details.update(
                {
                    "stage": self.stage.value,
                    "adapter": attempt.adapter,
                    "profile": self.context.profile,
                    "downgraded": True,
                    "vram_total_mb": gpu_total_mb(),
                    "tried": tried,
                }
            )
            return stage_error_payload("GPU_OUT_OF_MEMORY", details=details)
        if attempt.error is not None and attempt.error.get("code"):
            return normalize_stage_error(attempt.error, stage=self.stage.value)
        if attempt.returncode == EXIT_OK:
            # Thoát 0 mà không có dòng done: coi là lỗi không lường trước.
            return stage_error_payload(
                "STAGE_FAILED",
                f"Khâu {self.stage.value} kết thúc mà không báo xong",
                {"stage": self.stage.value, "adapter": attempt.adapter, "adapter_code": "NO_DONE_EVENT"},
            )
        from dubcore.core.errors import error_from_exit

        return normalize_stage_error(
            error_from_exit(self.stage.value, int(attempt.returncode or 1)), stage=self.stage.value
        )

    def claim(self) -> bool:
        """Bước 1 và 2 trong một transaction: kiểm điều kiện, đặt khâu running, phát stage.started sau commit.
        Trả False khi phải bỏ qua (đặt self._cancel_on_claim khi job đã xin huỷ trước lúc khâu bắt đầu)."""
        with session_scope() as db:
            job = lock_job(db, self.job_id)
            if job is None:
                logger.info("%s/%s: job không còn, bỏ qua", self.job_id, self.stage)
                return False
            row = get_for_update(db, JobStage, (self.job_id, self.stage.value))
            if row is None or row.status != StageStatus.PENDING.value or row.attempt != self.attempt:
                logger.info(
                    "%s/%s: bỏ qua task (khâu %s, attempt %s, task attempt %s)",
                    self.job_id,
                    self.stage,
                    None if row is None else row.status,
                    None if row is None else row.attempt,
                    self.attempt,
                )
                return False
            if job.status != "running":
                logger.info("%s/%s: job đang %s, bỏ qua", self.job_id, self.stage, job.status)
                return False
            if job.cancel_requested:
                self._cancel_on_claim = True
                return False
            self.job_options = dict(job.options or {})
            self.media_duration = job.duration
            self.run_no = job.run_no
            adapter, _st = self.resolve_adapter(0)
            self.adapter = adapter
            now = utcnow()
            row.status = StageStatus.RUNNING.value
            row.started_at = now
            row.finished_at = None
            row.heartbeat_at = now
            row.worker_id = self.context.worker_id
            row.adapter = adapter
            row.profile = self.context.profile
            row.progress = 0.0
            row.message = GPU_STAGE_START_MESSAGE if self.is_gpu else None
            row.error = None
            job.current_stage = self.stage.value
            events.stage_started(
                self.job_id,
                stage=self.stage.value,
                run_no=job.run_no,
                adapter=adapter,
                message=GPU_STAGE_START_MESSAGE if self.is_gpu else None,
                after_commit=db,
            )
        return True

    def export_job_json(self) -> Path:
        """Xuất CSDL ra /data/jobs/{job_id}/job.json (nguyên tử) qua jobfile_sync.export_job_json (khối run,
        ma trận đã duyệt cho translate) và commit json_version. Trả đường dẫn job.json."""
        from app.core import jobfile_sync

        storage.ensure_job_dirs(self.job_id)
        with session_scope() as db:
            return jobfile_sync.export_job_json(db, self.job_id, self.stage)

    def build_command(self, oom_level: int = 0) -> list[str]:
        """Lệnh tiến trình con qua `dubcore.core.registry.stage_command` với profile của worker, oom_level và
        job_options là options của job (để dubcore.run chọn cùng adapter). DUB_TRACE=1 bọc viztracer."""
        from dubcore.core.registry import stage_command

        command = stage_command(
            self.context.cfg,
            self.stage.value,
            self.job_dir,
            self.context.profile,
            oom_level,
            job_options=self.job_options,
        )
        if get_settings().DUB_TRACE:
            command = wrap_with_viztracer(
                command, storage.trace_job_stage_path(self.job_id, self.stage.value)
            )
        return command

    def spawn(self, command: Sequence[str], log_path: Path) -> subprocess.Popen[bytes]:
        """Khởi tiến trình con (spawn_child): nhóm tiến trình riêng, kênh tiến độ là pipe riêng, stdout và
        stderr nối vào log_path, cwd là thư mục job, env kế thừa cộng DUB_PROFILE."""
        child = spawn_child(command, log_path, cwd=self.job_dir, env=child_env(self.context))
        self._child = child
        return child.popen

    def read_events(self, stream: IO[bytes]) -> Iterator[dict[str, Any]]:
        """Đọc kênh tiến độ từng dòng (parse_event); dòng hỏng thì log cảnh báo và bỏ qua."""
        return iter_progress_events(stream, where=f"{self.job_id}/{self.stage.value}")

    def handle_event(self, event: Mapping[str, Any]) -> None:
        """progress -> job_stages.progress, jobs.progress (weighted_progress) và stage.progress qua
        ProgressThrottle; metrics -> giữ torch_reserved_peak_mb; done, error -> ghi nhận cho bước 7."""
        current = self._current
        kind = event.get("event")
        if kind == "progress":
            fraction = _as_fraction(event.get("progress"))
            if fraction is None:
                return
            message = event.get("message") if isinstance(event.get("message"), str) else None
            if self.throttle.should_emit(fraction):
                self._write_progress(fraction, message)
        elif kind == "metrics" and current is not None:
            for key, value in event.items():
                if key in ("event", "stage"):
                    continue
                current.metrics[key] = value
            peak = event.get("torch_reserved_peak_mb")
            if isinstance(peak, int | float):
                current.torch_reserved_peak_mb = max(int(peak), current.torch_reserved_peak_mb or 0)
        elif kind == "started" and current is not None:
            if isinstance(event.get("adapter"), str):
                current.adapter = event["adapter"]
        elif kind == "done" and current is not None:
            current.done = dict(event)
            peak = event.get("torch_reserved_peak_mb")
            if isinstance(peak, int | float):
                current.torch_reserved_peak_mb = max(int(peak), current.torch_reserved_peak_mb or 0)
        elif kind == "error" and current is not None:
            from dubcore.core.progress import event_error

            current.error = event_error(event)

    def _write_progress(self, fraction: float, message: str | None) -> None:
        """Ghi tiến độ khâu và tiến độ job trong một transaction ngắn. Khoá theo thứ tự chung jobs rồi
        job_stages (như orchestrator) để không deadlock với API; chờ khoá quá PROGRESS_LOCK_TIMEOUT thì bỏ lần
        ghi này. Job không còn running thì không ghi, không phát sự kiện."""
        try:
            with session_scope() as db:
                _short_lock_timeout(db)
                running = db.scalar(
                    select(Job.id)
                    .where(Job.id == self.job_id, Job.status == "running")
                    .with_for_update(key_share=True)
                )
                if running is None:
                    return
                db.execute(
                    update(JobStage)
                    .where(
                        JobStage.job_id == self.job_id,
                        JobStage.stage == self.stage.value,
                        JobStage.status == StageStatus.RUNNING.value,
                    )
                    .values(progress=fraction, message=message)
                )
                job_progress = weighted_progress(_stage_progress_map(db, self.job_id))
                db.execute(update(Job).where(Job.id == self.job_id).values(progress=job_progress))
        except Exception:
            logger.warning("%s/%s: không ghi được tiến độ", self.job_id, self.stage, exc_info=True)
            return
        with contextlib.suppress(Exception):
            events.stage_progress(
                self.job_id,
                stage=self.stage.value,
                progress=round(fraction, 4),
                job_progress=job_progress,
                message=message,
            )

    def heartbeat(self) -> None:
        """Ghi job_stages.heartbeat_at = now và publish_worker_status(kind, current job, stage, adapter)."""
        try:
            with session_scope() as db:
                _short_lock_timeout(db)
                db.execute(
                    update(JobStage)
                    .where(
                        JobStage.job_id == self.job_id,
                        JobStage.stage == self.stage.value,
                        JobStage.status == StageStatus.RUNNING.value,
                    )
                    .values(heartbeat_at=utcnow())
                )
        except Exception:
            logger.warning("%s/%s: không ghi được heartbeat", self.job_id, self.stage, exc_info=True)
        adapter = self._current.adapter if self._current is not None else self.adapter
        with contextlib.suppress(Exception):
            publish_worker_status(
                self.context.kind,
                worker_id=self.context.worker_id,
                current_job_id=self.job_id,
                current_stage=self.stage.value,
                current_adapter=adapter,
            )

    def sample_vram_mb(self) -> int | None:
        """Mức dùng toàn GPU (MB) qua pynvml; None khi không có GPU hoặc pynvml (worker CPU, profile dev)."""
        if not self.is_gpu:
            return None
        return gpu_memory_used_mb()

    def cancel_requested(self) -> bool:
        """True khi Redis có cờ cancel:{job_id} (app.core.heartbeat.cancel_key)."""
        try:
            return bool(get_redis().exists(cancel_key(self.job_id)))
        except Exception:
            logger.warning("%s: không đọc được cờ huỷ", self.job_id, exc_info=True)
            return False

    def terminate(self, process: subprocess.Popen[bytes]) -> int:
        """SIGTERM cho nhóm tiến trình, chờ TERMINATE_GRACE_SEC, rồi SIGKILL; trả mã thoát."""
        return terminate_group(process)

    def _execute(self, oom_level: int) -> _Attempt:
        """Một lần chạy tiến trình con với oom_level; theo dõi tiến độ, huỷ, heartbeat, VRAM và timeout."""
        adapter, st = self.resolve_adapter(oom_level)
        attempt = _Attempt(oom_level=oom_level, adapter=adapter or self.adapter)
        timeout = stage_timeout_sec(self.media_duration, (st or {}).get("timeout_s"))
        attempt.timeout_sec = timeout
        self._current = attempt
        try:
            command = self.build_command(oom_level)
        except Exception as exc:
            attempt.returncode = 11
            attempt.error = stage_error_payload(
                "MODEL_LOAD_FAILED",
                f"Không dựng được lệnh cho khâu {self.stage.value}: {exc}",
                {
                    "stage": self.stage.value,
                    "adapter": attempt.adapter,
                    "adapter_code": getattr(exc, "code", "INVALID_ADAPTER_PARAMS"),
                },
            )
            return attempt
        attempt.command = command
        self._vram_baseline = self.sample_vram_mb()
        self._vram_peak = self._vram_baseline
        log_path = storage.stage_log_path(self.job_id, self.stage.value)
        started = time.monotonic()
        try:
            process = self.spawn(command, log_path)
        except OSError as exc:
            attempt.returncode = 11
            attempt.error = stage_error_payload(
                "MODEL_LOAD_FAILED",
                f"Không chạy được tiến trình con ({command[0]}): {exc}",
                {"stage": self.stage.value, "adapter": attempt.adapter, "adapter_code": "VENV_NOT_FOUND"},
            )
            return attempt
        child = self._child
        logger.info("%s/%s: chạy %s (pid %s)", self.job_id, self.stage, " ".join(command), process.pid)
        events_q: queue.Queue[dict[str, Any] | None] = queue.Queue()

        def _reader() -> None:
            try:
                for event in self.read_events(child.progress):
                    events_q.put(event)
            except Exception:
                logger.warning("%s/%s: lỗi đọc kênh tiến độ", self.job_id, self.stage, exc_info=True)
            finally:
                events_q.put(None)

        reader = threading.Thread(target=_reader, name=f"progress-{self.job_id}", daemon=True)
        reader.start()
        deadline = started + timeout
        next_cancel = started + CANCEL_POLL_SEC
        next_heartbeat = started  # ghi ngay khi tiến trình con bắt đầu
        next_vram = started + VRAM_SAMPLE_SEC
        reader_done = False
        try:
            while True:
                try:
                    item = events_q.get(timeout=LOOP_TICK_SEC)
                    while True:
                        if item is None:
                            reader_done = True
                        else:
                            self._safe_handle(item)
                        item = events_q.get_nowait()
                except queue.Empty:
                    pass
                if reader_done and process.poll() is not None:
                    break
                now = time.monotonic()
                if now >= next_cancel:
                    next_cancel = now + CANCEL_POLL_SEC
                    if self.cancel_requested():
                        logger.info("%s/%s: nhận cờ huỷ, dừng tiến trình con", self.job_id, self.stage)
                        attempt.returncode = self.terminate(process)
                        attempt.cancelled = True
                        break
                if now >= next_heartbeat:
                    next_heartbeat = now + HEARTBEAT_INTERVAL_SEC
                    self.heartbeat()
                if self.is_gpu and now >= next_vram:
                    next_vram = now + VRAM_SAMPLE_SEC
                    used = self.sample_vram_mb()
                    if used is not None:
                        self._vram_peak = max(self._vram_peak or used, used)
                if now >= deadline:
                    logger.warning(
                        "%s/%s: quá %.0f giây, dừng tiến trình con", self.job_id, self.stage, timeout
                    )
                    attempt.returncode = self.terminate(process)
                    attempt.timed_out = True
                    break
            if attempt.returncode is None:
                attempt.returncode = process.wait()
        finally:
            if process.poll() is None:
                terminate_group(process)
            reader.join(timeout=5)
            # Sự kiện còn lại sau khi tiến trình con thoát (dòng done/error cuối).
            while True:
                try:
                    item = events_q.get_nowait()
                except queue.Empty:
                    break
                if item is not None:
                    self._safe_handle(item)
            child.close()
        attempt.elapsed_sec = round(time.monotonic() - started, 2)
        if self._vram_peak is not None and self._vram_baseline is not None:
            attempt.gpu_peak_mb = max(0, self._vram_peak - self._vram_baseline)
        logger.info(
            "%s/%s: tiến trình con thoát mã %s sau %.1f giây",
            self.job_id,
            self.stage,
            attempt.returncode,
            attempt.elapsed_sec,
        )
        return attempt

    def _safe_handle(self, event: Mapping[str, Any]) -> None:
        try:
            self.handle_event(event)
        except Exception:
            logger.warning("%s/%s: lỗi khi xử lý sự kiện %r", self.job_id, self.stage, event, exc_info=True)

    def finish(self, outcome: StageOutcome) -> None:
        """Bước 7: ghi config (adapter, oom_level, degraded) của khâu rồi giao cho orchestrator:
        on_stage_finished (done/failed: nhập job.json, job_stages, sự kiện, advance_job) hoặc
        on_stage_cancelled (khâu về pending, job cancelled). Cuối cùng xoá thông tin việc đang chạy khỏi
        heartbeat của worker."""
        from app.core import orchestrator

        try:
            with session_scope() as db:
                _short_lock_timeout(db)
                row = db.get(JobStage, (self.job_id, self.stage.value))
                if row is not None and row.status == StageStatus.RUNNING.value:
                    config = dict(row.config or {})
                    config.update(
                        {
                            "adapter": outcome.adapter,
                            "oom_level": outcome.oom_level,
                            "degraded": outcome.degraded,
                        }
                    )
                    row.config = config
        except Exception:
            logger.warning("%s/%s: không ghi được config của khâu", self.job_id, self.stage, exc_info=True)

        where = f"{self.job_id}/{self.stage.value}"
        try:
            if outcome.status == "cancelled":
                call_with_db_retry(
                    orchestrator.on_stage_cancelled, self.job_id, self.stage, what=f"{where} huỷ"
                )
            elif outcome.status in ("done", "failed"):
                _adapter, st = self.resolve_adapter(outcome.oom_level)
                metrics = stage_metrics(self._current, outcome)
                stats = orchestrator.StageRunStats(
                    adapter=outcome.adapter,
                    model=model_label(st) if st is not None else None,
                    profile=self.context.profile,
                    elapsed_sec=outcome.elapsed_sec,
                    gpu_peak_mb=outcome.gpu_peak_mb,
                    metrics=metrics,
                )
                self._report_finished(outcome, stats)
        finally:
            with contextlib.suppress(Exception):
                publish_worker_status(self.context.kind, worker_id=self.context.worker_id)

    def _report_finished(self, outcome: StageOutcome, stats: Any) -> None:
        """orchestrator.on_stage_finished (thử lại khi CSDL lỗi tạm thời). Nhập kết quả khâu thành công mà
        orchestrator ném lỗi không lường trước thì báo khâu lỗi STAGE_FAILED (adapter_code RUNNER_ERROR) để
        job không kẹt ở running với khâu không còn ai chạy."""
        from app.core import orchestrator

        where = f"{self.job_id}/{self.stage.value}"
        ok = outcome.status == "done"
        try:
            call_with_db_retry(
                orchestrator.on_stage_finished,
                self.job_id,
                self.stage,
                ok,
                outcome.error,
                stats=stats,
                what=f"{where} kết thúc",
            )
        except Exception as exc:
            if not ok:
                raise
            logger.exception("%s: orchestrator không nhận được kết quả khâu, báo khâu lỗi", where)
            error = stage_error_payload(
                "STAGE_FAILED",
                f"Không ghi được kết quả của khâu {self.stage.value}: {exc}",
                {"stage": self.stage.value, "adapter": outcome.adapter, "adapter_code": "RUNNER_ERROR"},
            )
            call_with_db_retry(
                orchestrator.on_stage_finished,
                self.job_id,
                self.stage,
                False,
                error,
                stats=stats,
                what=f"{where} báo lỗi",
            )


def _as_fraction(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return min(max(float(value), 0.0), 1.0)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def stage_metrics(attempt: _Attempt | None, outcome: StageOutcome) -> dict[str, Any]:
    """job_stages.metrics của một lần chạy khâu (Bộ metric: stages[].metrics): các số tiến trình con báo qua
    dòng metrics (load_s, compute_s...), cộng vram_peak_mb (đỉnh toàn GPU trừ nền, như gpu_peak_mb),
    vram_reserved_mb và torch_reserved_peak_mb (torch.cuda.max_memory_reserved do tiến trình con báo),
    compute_s = elapsed_sec của dòng done trừ load_s khi tiến trình con không tự báo, oom_level, degraded và
    downgraded (runner đã hạ cấu hình một bậc sau OOM)."""
    metrics: dict[str, Any] = dict(attempt.metrics) if attempt is not None else {}
    if outcome.gpu_peak_mb is not None:
        metrics["vram_peak_mb"] = outcome.gpu_peak_mb
    if outcome.torch_reserved_peak_mb is not None:
        metrics["torch_reserved_peak_mb"] = outcome.torch_reserved_peak_mb
        metrics["vram_reserved_mb"] = outcome.torch_reserved_peak_mb
    done = attempt.done if attempt is not None else None
    elapsed = _number((done or {}).get("elapsed_sec"))
    load_s = _number(metrics.get("load_s"))
    if "compute_s" not in metrics and elapsed is not None and load_s is not None:
        metrics["compute_s"] = round(max(0.0, elapsed - load_s), 2)
    metrics.update(
        {"oom_level": outcome.oom_level, "degraded": outcome.degraded, "downgraded": outcome.degraded}
    )
    return metrics


def normalize_stage_error(error: Mapping[str, Any], *, stage: str) -> dict[str, Any]:
    """Dòng error của tiến trình con -> {code, message, details} với mã lỗi khâu chốt; mã lạ (mã riêng của
    khâu như ADDRESS_MATRIX_NOT_APPROVED) thành STAGE_FAILED, mã gốc vào details.adapter_code."""
    from app.errors import STAGE_ERROR_CODES

    code = str(error.get("code") or "STAGE_FAILED")
    message = error.get("message")
    details = dict(error.get("details") or {})
    details.setdefault("stage", stage)
    if code not in STAGE_ERROR_CODES:
        details.setdefault("adapter_code", code)
        code = "STAGE_FAILED"
    return stage_error_payload(code, message if isinstance(message, str) and message else None, details)


def execute_stage(job_id: str, stage: StageName, attempt: int) -> StageOutcome:
    """Điểm vào của task Celery run_stage: dựng StageRunner với RunnerContext của worker rồi run()."""
    stage = StageName(stage)
    context = current_context(worker_kind_for_stage(stage))
    return StageRunner(job_id, stage, attempt, context=context).run()


# ---- Task lẻ ----
@dataclass(slots=True)
class _TaskRow:
    id: str
    action: str
    job_id: str | None
    segment_idxs: list[int]
    params: dict[str, Any]


class SingleTaskRunner:
    """Chạy một lô task lẻ của cùng job (hoặc preview không gắn job)."""

    def __init__(self, job_id: str | None, task_ids: Sequence[str], *, context: RunnerContext) -> None:
        self.job_id = job_id
        self.task_ids = tuple(task_ids)
        self.context = context
        self._rows: dict[str, _TaskRow] = {}
        self._job_options: dict[str, Any] = {}
        self._job_run_no = 1

    def run(self) -> SingleTasksOutcome:
        """Nhận các task còn queued (FOR UPDATE SKIP LOCKED), cộng task queued khác cùng job, action, adapter;
        đặt running và phát task.updated; chạy một tiến trình con mỗi nhóm; giao kết quả từng task cho
        orchestrator.on_task_finished (nhập vào CSDL, phát segment.updated rồi task.updated). Lỗi chung của
        tiến trình gán cho mọi task chưa có dòng riêng. Không đổi jobs.status."""
        claimed = self._claim()
        skipped = tuple(t for t in self.task_ids if t not in claimed)
        if not claimed:
            return SingleTasksOutcome(skipped=skipped)
        done: list[str] = []
        failed: list[str] = []
        try:
            for group in self.group():
                ok_ids, bad_ids = self._run_group(group)
                done.extend(ok_ids)
                failed.extend(bad_ids)
        finally:
            with contextlib.suppress(Exception):
                publish_worker_status(self.context.kind, worker_id=self.context.worker_id)
        return SingleTasksOutcome(done=tuple(done), failed=tuple(failed), skipped=skipped)

    def _claim(self) -> list[str]:
        with session_scope() as db:
            stmt = (
                select(Task)
                .where(Task.id.in_(self.task_ids), Task.status == TaskStatus.QUEUED.value)
                .order_by(Task.created_at, Task.id)
                .with_for_update(skip_locked=True)
            )
            tasks = list(db.scalars(stmt))
            job: Job | None = None
            if self.job_id is not None:
                job = db.get(Job, self.job_id)
                if job is None:
                    return []
                self._job_options = dict(job.options or {})
                self._job_run_no = job.run_no
                actions = {t.action for t in tasks}
                if actions:
                    extra = (
                        select(Task)
                        .where(
                            Task.job_id == self.job_id,
                            Task.status == TaskStatus.QUEUED.value,
                            Task.action.in_(actions),
                            Task.id.not_in([t.id for t in tasks]),
                        )
                        .order_by(Task.created_at, Task.id)
                        .with_for_update(skip_locked=True)
                    )
                    tasks.extend(db.scalars(extra))
            else:
                # Preview theo voice_id (không gắn job): gom mọi preview không gắn job đang chờ cùng adapter
                # vào một file task (Giao diện nội bộ, lệnh preview).
                adapters = {
                    self._preview_adapter(t.params)
                    for t in tasks
                    if t.job_id is None and t.action == TaskAction.PREVIEW.value
                }
                if adapters:
                    extra_previews = (
                        select(Task)
                        .where(
                            Task.job_id.is_(None),
                            Task.status == TaskStatus.QUEUED.value,
                            Task.action == TaskAction.PREVIEW.value,
                            Task.id.not_in([t.id for t in tasks]),
                        )
                        .order_by(Task.created_at, Task.id)
                        .with_for_update(skip_locked=True)
                    )
                    tasks.extend(
                        t for t in db.scalars(extra_previews) if self._preview_adapter(t.params) in adapters
                    )
            tasks = [t for t in tasks if t.job_id == self.job_id]
            for task in tasks:
                task.status = TaskStatus.RUNNING.value
                params = dict(task.params or {})
                idxs = [task.segment_idx] if task.segment_idx is not None else []
                raw = params.get("segments")
                if not idxs and isinstance(raw, list):
                    idxs = [int(i) for i in raw if isinstance(i, int)]
                self._rows[task.id] = _TaskRow(task.id, task.action, task.job_id, idxs, params)
                if task.job_id is not None:
                    events.task_updated(
                        task.job_id,
                        task_id=task.id,
                        action=task.action,
                        status=TaskStatus.RUNNING.value,
                        segment_id=segment_id(task.segment_idx) if task.segment_idx is not None else None,
                        eta_hint=_running_eta(task.action),
                        after_commit=db,
                    )
            return [t.id for t in tasks]

    def task_adapter(self, row: _TaskRow) -> str:
        """retranslate, shorten, address_suggest: options.translation.adapter; synthesize:
        options.tts.adapter; preview: params.adapter, rồi options.tts.adapter, rồi adapter TTS mặc định
        của cấu hình."""
        cfg = self.context.cfg
        if row.action in TRANSLATE_ACTIONS:
            name = (self._job_options.get("translation") or {}).get("adapter")
            return str(name or cfg["stages"]["translate"]["adapter"])
        if row.action == TaskAction.PREVIEW.value:
            return self._preview_adapter(row.params)
        name = (self._job_options.get("tts") or {}).get("adapter")
        return str(name or cfg["stages"]["tts"]["adapter"])

    def _preview_adapter(self, params: Mapping[str, Any] | None) -> str:
        """Adapter của một preview: params.adapter, rồi options.tts.adapter của job, rồi mặc định."""
        name = (params or {}).get("adapter") or (self._job_options.get("tts") or {}).get("adapter")
        return str(name or self.context.cfg["stages"]["tts"]["adapter"])

    def group(self) -> list[tuple[str, str, list[str]]]:
        """Nhóm (action, adapter, task_ids) theo thứ tự created_at."""
        groups: dict[tuple[str, str], list[str]] = {}
        for row in self._rows.values():
            groups.setdefault((row.action, self.task_adapter(row)), []).append(row.id)
        return [(action, adapter, ids) for (action, adapter), ids in groups.items()]

    def _segment_ids_for(self, task_ids: Sequence[str]) -> list[str]:
        idxs: list[int] = []
        for task_id in task_ids:
            for idx in self._rows[task_id].segment_idxs:
                if idx not in idxs:
                    idxs.append(idx)
        return [segment_id(i) for i in sorted(idxs)]

    def build_command(self, action: str, adapter: str, task_ids: Sequence[str]) -> list[str]:
        """synthesize, retranslate, shorten: stage_command với --segments; address_suggest: không --segments;
        preview: ghi file task {adapter, items: [{task_id, text, ref_audio, ref_text, seed, out}]} rồi
        registry.preview_command."""
        from dubcore.core.registry import preview_command, stage_command

        if action == TaskAction.PREVIEW.value:
            task_file = self._preview_task_file(task_ids[0])
            command = preview_command(self.context.cfg, task_file, self.context.profile, preset=adapter)
        else:
            segments = None if action == TaskAction.ADDRESS_SUGGEST.value else self._segment_ids_for(task_ids)
            assert self.job_id is not None
            command = stage_command(
                self.context.cfg,
                action,
                storage.job_dir(self.job_id),
                self.context.profile,
                segments=segments,
                job_options=self._job_options,
            )
        if get_settings().DUB_TRACE and self.job_id is not None:
            command = wrap_with_viztracer(command, storage.trace_job_stage_path(self.job_id, action))
        return command

    def _preview_task_file(self, first_task_id: str) -> Path:
        if self.job_id is not None:
            return storage.tts_tmp_dir(self.job_id) / f"{first_task_id}.json"
        return storage.preview_task_file_path(first_task_id)

    def _preview_out(self, task_id: str) -> Path:
        if self.job_id is not None:
            return storage.job_preview_path(self.job_id, task_id)
        return storage.voice_preview_path(task_id)

    def write_task_params(self, action: str, task_ids: Sequence[str]) -> None:
        """Xuất job.json kèm task_params {seg_id: {task_id, seed, duration_mode, target_duration,
        duration_factor?}|{task_id, hint}|{task_id, max_chars}}; preview: ghi file task."""
        if action == TaskAction.PREVIEW.value:
            self._write_preview_file(task_ids)
            return
        assert self.job_id is not None
        task_params: dict[str, dict[str, Any]] = {}
        for task_id in task_ids:
            row = self._rows[task_id]
            base = {k: v for k, v in row.params.items() if k not in ("segments", "adapter")}
            for idx in row.segment_idxs:
                sid = segment_id(idx)
                own = dict(base)
                # shorten lưu ngân sách theo câu ({"max_chars": {"seg_00031": 46}}); job.json cần số của
                # đúng câu đó.
                for key in _PER_SEGMENT_PARAMS:
                    if isinstance(own.get(key), Mapping):
                        own[key] = own[key].get(sid)
                task_params[sid] = {"task_id": task_id, **own}
        from app.core import jobfile_sync

        storage.ensure_job_dirs(self.job_id)
        with session_scope() as db:
            jobfile_sync.export_job_json(
                db, self.job_id, TaskAction(action), force=True, task_params=task_params or None
            )

    def _write_preview_file(self, task_ids: Sequence[str]) -> None:
        items: list[dict[str, Any]] = []
        adapter = self.task_adapter(self._rows[task_ids[0]])
        with session_scope() as db:
            for task_id in task_ids:
                row = self._rows[task_id]
                params = row.params
                ref_audio: str | None = None
                ref_text: str | None = None
                voice_id = params.get("voice_id")
                speaker = params.get("speaker_id")
                if isinstance(voice_id, str):
                    voice = db.get(Voice, voice_id)
                    ref_audio = str(storage.voice_audio_path(voice_id))
                    ref_text = voice.ref_text if voice is not None else None
                elif isinstance(speaker, str) and self.job_id is not None:
                    label = parse_speaker_id(speaker) or speaker
                    spk = db.get(Speaker, (self.job_id, label))
                    ref_audio = str(storage.ref_audio_path(self.job_id, label))
                    ref_text = spk.ref_text if spk is not None else None
                out = self._preview_out(task_id)
                out.parent.mkdir(parents=True, exist_ok=True)
                items.append(
                    {
                        "task_id": task_id,
                        "text": params.get("text", ""),
                        "ref_audio": ref_audio,
                        "ref_text": ref_text,
                        "seed": params.get("seed"),
                        "out": str(out),
                    }
                )
        task_file = self._preview_task_file(task_ids[0])
        storage.atomic_write_json(task_file, {"adapter": adapter, "items": items})

    def _log_path(self, action: str, first_task_id: str) -> Path:
        if self.job_id is not None:
            # logs/{lệnh}.log như dubcore.run (logs/synthesize.log, logs/address_suggest.log...)
            return storage.logs_dir(self.job_id) / f"{TaskAction(action).value}.log"
        return storage.voices_tmp_dir() / f"{first_task_id}.log"

    def _run_group(self, group: tuple[str, str, list[str]]) -> tuple[list[str], list[str]]:
        action, adapter, task_ids = group
        from app.core import orchestrator

        per_task_error: dict[str, dict[str, Any]] = {}
        per_task_done: dict[str, dict[str, Any]] = {}
        seg_done: dict[int, str | None] = {}
        seg_failed: dict[int, dict[str, Any]] = {}
        before_doc: dict[str, Any] | None = None
        general_error: dict[str, Any] | None = None
        returncode: int | None = None
        try:
            self.write_task_params(action, task_ids)
            if self.job_id is not None and action == TaskAction.SHORTEN.value:
                before_doc = _load_job_doc(self.job_id)
            command = self.build_command(action, adapter, task_ids)
        except Exception as exc:
            logger.exception("Không chuẩn bị được task %s %s", action, task_ids)
            general_error = stage_error_payload(
                "TTS_FAILED" if action in ("synthesize", "preview") else "STAGE_FAILED",
                f"Không chuẩn bị được tác vụ {action}: {exc}",
                {"adapter": adapter, "adapter_code": getattr(exc, "code", "PREPARE_FAILED")},
            )
            command = []
        if command:
            cwd = storage.job_dir(self.job_id) if self.job_id is not None else storage.voices_tmp_dir()
            cwd.mkdir(parents=True, exist_ok=True)
            try:
                child = spawn_child(
                    command, self._log_path(action, task_ids[0]), cwd=cwd, env=child_env(self.context)
                )
            except OSError as exc:
                general_error = stage_error_payload(
                    "MODEL_LOAD_FAILED",
                    f"Không chạy được tiến trình con ({command[0]}): {exc}",
                    {"adapter": adapter, "adapter_code": "VENV_NOT_FOUND"},
                )
            else:
                with _busy_heartbeat(self.context, job_id=self.job_id, adapter=adapter):
                    returncode, general_error = self._watch(
                        child, action, adapter, per_task_done, per_task_error, seg_done, seg_failed
                    )
        ok_ids: list[str] = []
        bad_ids: list[str] = []
        after_doc = _load_job_doc(self.job_id) if self.job_id is not None else None
        for task_id in task_ids:
            row = self._rows[task_id]
            idxs_done = [i for i in row.segment_idxs if i in seg_done and i not in seg_failed]
            error = per_task_error.get(task_id)
            if error is None and row.segment_idxs and not idxs_done:
                failures = [seg_failed[i] for i in row.segment_idxs if i in seg_failed]
                error = failures[0] if failures else None
            completed = (
                task_id in per_task_done
                or bool(idxs_done)
                or (not row.segment_idxs and returncode == EXIT_OK and general_error is None)
            )
            if error is None and not completed:
                error = general_error or _generic_task_error(action, returncode)
            ok = error is None
            result = None
            if ok:
                try:
                    result = self._result_for(
                        row, adapter, per_task_done.get(task_id), idxs_done, before_doc, after_doc
                    )
                except Exception:
                    logger.exception("Không dựng được kết quả của task %s", task_id)
                    ok = False
                    error = stage_error_payload(
                        "STAGE_FAILED", details={"adapter": adapter, "adapter_code": "BAD_RESULT"}
                    )
            try:
                call_with_db_retry(
                    orchestrator.on_task_finished,
                    task_id,
                    ok,
                    result,
                    None if ok else normalize_stage_error(error or {}, stage=action),
                    segment_ids=idxs_done,
                    what=f"task {task_id}",
                )
            except Exception as exc:
                logger.exception("on_task_finished lỗi cho task %s", task_id)
                if ok:
                    # Không nhập được kết quả: báo task lỗi để task không kẹt ở running.
                    ok = False
                    with contextlib.suppress(Exception):
                        call_with_db_retry(
                            orchestrator.on_task_finished,
                            task_id,
                            False,
                            None,
                            stage_error_payload(
                                "STAGE_FAILED",
                                f"Không ghi được kết quả của tác vụ {action}: {exc}",
                                {"adapter": adapter, "adapter_code": "RUNNER_ERROR"},
                            ),
                            what=f"task {task_id} báo lỗi",
                        )
            (ok_ids if ok else bad_ids).append(task_id)
        return ok_ids, bad_ids

    def task_timeout_sec(self, action: str, adapter: str) -> float:
        """Timeout của một lần chạy task lẻ như khâu: 3 lần độ dài video của job cộng 10 phút, không quá
        timeout_s của khâu gốc (translate cho retranslate, shorten, address_suggest; tts cho synthesize,
        preview) theo adapter của task (ADR 0869)."""
        from dubcore.core.registry import resolve_stage

        duration: float | None = None
        if self.job_id is not None:
            with session_scope() as db:
                job = db.get(Job, self.job_id)
                duration = job.duration if job is not None else None
        stage = StageName.TRANSLATE if action in TRANSLATE_ACTIONS else StageName.TTS
        configured: Any = None
        try:
            st = resolve_stage(self.context.cfg, stage.value, self.context.profile, preset=adapter)
            configured = st.get("timeout_s")
        except Exception:
            logger.debug("Không đọc được timeout_s của %s/%s", stage.value, adapter, exc_info=True)
        return stage_timeout_sec(duration, configured)

    def _watch(
        self,
        child: ChildProcess,
        action: str,
        adapter: str,
        per_task_done: dict[str, dict[str, Any]],
        per_task_error: dict[str, dict[str, Any]],
        seg_done: dict[int, str | None],
        seg_failed: dict[int, dict[str, Any]],
    ) -> tuple[int, dict[str, Any] | None]:
        """Đọc kênh tiến độ tới khi tiến trình con thoát; timeout như khâu (task_timeout_sec)."""
        from dubcore.core.progress import event_error

        terminal_error: dict[str, Any] | None = None
        done_seen = False
        timeout = self.task_timeout_sec(action, adapter)
        timed_out = threading.Event()

        def _on_timeout() -> None:
            timed_out.set()
            terminate_group(child.popen)

        timer = threading.Timer(timeout, _on_timeout)
        timer.daemon = True
        timer.start()
        try:
            for event in iter_progress_events(child.progress, where=f"{self.job_id}/{action}"):
                kind = event.get("event")
                idx = _seg_idx(event.get("segment_id"))
                if kind == "segment_done" and idx is not None:
                    seg_done[idx] = event.get("task_id")
                elif kind == "segment_failed" and idx is not None:
                    seg_failed[idx] = event_error(event) or {}
                elif kind == "task_done" and isinstance(event.get("task_id"), str):
                    per_task_done[event["task_id"]] = dict(event)
                elif kind == "task_failed" and isinstance(event.get("task_id"), str):
                    per_task_error[event["task_id"]] = event_error(event) or {}
                elif kind == "done":
                    done_seen = True
                elif kind == "error":
                    terminal_error = event_error(event)
            returncode = child.wait()
        finally:
            timer.cancel()
            if child.poll() is None:
                terminate_group(child.popen)
            child.close()
        if timed_out.is_set():
            return returncode, stage_error_payload(
                "STAGE_TIMEOUT", details={"adapter_code": "TIMEOUT", "timeout_sec": timeout}
            )
        if returncode == EXIT_OK and done_seen:
            return returncode, None
        if terminal_error is not None:
            return returncode, terminal_error
        return returncode, _generic_task_error(action, returncode)

    def _result_for(
        self,
        row: _TaskRow,
        adapter: str,
        task_done: Mapping[str, Any] | None,
        idxs_done: Sequence[int],
        before_doc: Mapping[str, Any] | None,
        after_doc: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        """tasks.result theo ADR 0641, dựng từ job.json sau khi tiến trình con thoát."""
        action = row.action
        if action == TaskAction.PREVIEW.value:
            duration = (task_done or {}).get("duration")
            return {
                "audio_url": f"/api/v1/tasks/{row.id}/audio",
                "duration": round(float(duration or 0.0), 2),
                "adapter": (task_done or {}).get("adapter") or adapter,
            }
        segs = _segments_by_idx(after_doc)
        if action == TaskAction.SYNTHESIZE.value:
            idx = idxs_done[0]
            tts = segs.get(idx, {}).get("tts") or {}
            assert self.job_id is not None
            return {
                "audio_url": f"/api/v1/jobs/{self.job_id}/segments/{segment_id(idx)}/audio?kind=tts",
                "duration": round(float(tts.get("duration") or 0.0), 2),
                "adapter": tts.get("adapter") or adapter,
            }
        if action == TaskAction.RETRANSLATE.value:
            return {"vi": segs.get(idxs_done[0], {}).get("vi") or ""}
        if action == TaskAction.SHORTEN.value:
            before = _segments_by_idx(before_doc)
            items = []
            for idx in idxs_done:
                seg = segs.get(idx, {})
                vi = seg.get("vi") or ""
                flags = seg.get("flags") if isinstance(seg.get("flags"), Mapping) else {}
                items.append(
                    {
                        "segment_id": segment_id(idx),
                        "vi": vi,
                        "previous_vi": before.get(idx, {}).get("vi") or "",
                        # khâu shorten ghi flags.too_long theo số âm tiết so với vi_max_syllables (ADR 0993)
                        "still_too_long": bool(flags.get("too_long")),
                    }
                )
            return {"items": items}
        if action == TaskAction.ADDRESS_SUGGEST.value:
            matrix = (after_doc or {}).get("address_matrix") or {}
            cells = [c for c in matrix.get("cells") or [] if c.get("suggested_term") or c.get("term")]
            with_addressee = sum(1 for s in segs.values() if s.get("addressee"))
            return {
                "version": int(matrix.get("version") or 1),
                "cells": len(cells),
                "segments_with_addressee": with_addressee,
            }
        raise ValueError(f"action lạ: {action}")


def _running_eta(action: str) -> str:
    if action == TaskAction.ADDRESS_SUGGEST.value:
        return "Đang nạp model dịch, khoảng 30 giây"
    return GPU_STAGE_START_MESSAGE


@contextlib.contextmanager
def _busy_heartbeat(
    context: RunnerContext,
    *,
    job_id: str | None,
    adapter: str | None,
    interval: float = HEARTBEAT_INTERVAL_SEC,
) -> Iterator[None]:
    """Trong lúc tiến trình con của task lẻ chạy: ghi worker:{kind}:status kèm current_job_id và
    current_adapter mỗi `interval` giây (trang Hệ thống thấy adapter thật sự đang chạy; current_stage null vì
    không phải khâu); xong thì xoá thông tin việc đang chạy."""
    stop = threading.Event()

    def _beat() -> None:
        while True:
            with contextlib.suppress(Exception):
                publish_worker_status(
                    context.kind,
                    worker_id=context.worker_id,
                    current_job_id=job_id,
                    current_adapter=adapter,
                )
            if stop.wait(interval):
                return

    thread = threading.Thread(target=_beat, name="task-heartbeat", daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=5)
        with contextlib.suppress(Exception):
            publish_worker_status(context.kind, worker_id=context.worker_id)


def _seg_idx(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, str) and value.startswith("seg_") and value[4:].isdigit():
        return int(value[4:])
    return None


def _load_job_doc(job_id: str | None) -> dict[str, Any] | None:
    if job_id is None:
        return None
    path = storage.job_json_path(job_id)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _segments_by_idx(doc: Mapping[str, Any] | None) -> dict[int, dict[str, Any]]:
    out: dict[int, dict[str, Any]] = {}
    for seg in (doc or {}).get("segments") or []:
        if isinstance(seg, dict):
            idx = _seg_idx(seg.get("id"))
            if idx is not None:
                out[idx] = seg
    return out


def _generic_task_error(action: str, returncode: int | None) -> dict[str, Any]:
    from dubcore.core.errors import error_from_exit

    if returncode is None:
        return stage_error_payload("STAGE_FAILED", details={"adapter_code": "NOT_RUN"})
    return dict(error_from_exit("preview" if action == "preview" else action, int(returncode)))


def execute_single_tasks(job_id: str | None, task_ids: list[str]) -> SingleTasksOutcome:
    """Điểm vào của task Celery run_single_tasks."""
    context = current_context("gpu")
    return SingleTaskRunner(job_id, task_ids, context=context).run()


# ---- Khởi động và trạng thái worker ----
def reconcile_on_startup(kind: WorkerKind) -> ReconcileReport:
    """Khi worker khởi động: khâu running thuộc hàng của worker này mà heartbeat_at cũ hơn 30 giây -> lần đầu
    về pending, attempt + 1 và đẩy lại; lần hai -> failed WORKER_LOST (orchestrator.reconcile, nơi duy nhất
    đổi trạng thái job). Task lẻ running của worker GPU do orchestrator xử lý cùng lúc. Trả báo cáo dựng từ
    trạng thái trước và sau."""
    from app.core import orchestrator

    settings = get_settings()
    queue_name = StageQueue.CPU.value if kind == "cpu" else StageQueue.GPU.value
    cutoff = utcnow() - timedelta(seconds=settings.WORKER_HEARTBEAT_TIMEOUT_SEC)
    with session_scope() as db:
        stale = db.execute(
            select(JobStage.job_id, JobStage.stage).where(
                JobStage.status == StageStatus.RUNNING.value,
                JobStage.queue == queue_name,
                func.coalesce(JobStage.heartbeat_at, JobStage.started_at) < cutoff,
            )
        ).all()
        stale_tasks: list[str] = []
        if kind == "gpu":
            stale_tasks = list(db.scalars(select(Task.id).where(Task.status == TaskStatus.RUNNING.value)))
        orchestrator.reconcile(db, worker_kind=kind)
    requeued: list[tuple[str, str]] = []
    failed: list[tuple[str, str]] = []
    tasks_requeued: list[str] = []
    tasks_failed: list[str] = []
    with session_scope() as db:
        for job_id, stage in stale:
            row = db.get(JobStage, (job_id, stage))
            if row is None:
                continue
            if row.status == StageStatus.FAILED.value:
                failed.append((job_id, stage))
            elif row.status == StageStatus.PENDING.value:
                requeued.append((job_id, stage))
        for task_id in stale_tasks:
            task = db.get(Task, task_id)
            if task is None:
                continue
            if task.status == TaskStatus.FAILED.value:
                tasks_failed.append(task_id)
            elif task.status == TaskStatus.QUEUED.value:
                tasks_requeued.append(task_id)
    report = ReconcileReport(
        requeued=tuple(requeued),
        failed=tuple(failed),
        tasks_requeued=tuple(tasks_requeued),
        tasks_failed=tuple(tasks_failed),
    )
    if stale or stale_tasks:
        logger.warning("Reconcile worker %s: %s", kind, report)
    return report


def fresh_running_stages(kind: WorkerKind) -> list[tuple[str, str, datetime]]:
    """Khâu running thuộc hàng của worker loại `kind` mà heartbeat (hoặc started_at khi chưa có heartbeat)
    chưa quá WORKER_HEARTBEAT_TIMEOUT_SEC: reconcile lúc khởi động chưa coi là mất. Trả (job_id, stage,
    mốc)."""
    settings = get_settings()
    queue_name = StageQueue.CPU.value if kind == "cpu" else StageQueue.GPU.value
    cutoff = utcnow() - timedelta(seconds=settings.WORKER_HEARTBEAT_TIMEOUT_SEC)
    beat = func.coalesce(JobStage.heartbeat_at, JobStage.started_at)
    with session_scope() as db:
        rows = db.execute(
            select(JobStage.job_id, JobStage.stage, beat).where(
                JobStage.status == StageStatus.RUNNING.value,
                JobStage.queue == queue_name,
                beat >= cutoff,
            )
        ).all()
    return [(str(job_id), str(stage), at) for job_id, stage, at in rows]


def reconcile_after_restart(
    kinds: Sequence[WorkerKind], *, wait: Callable[[float], bool] | None = None
) -> list[ReconcileReport]:
    """Worker khởi động lại nhanh (trong vòng 30 giây kể từ heartbeat cuối của khâu đang chạy, ví dụ docker
    restart): khâu đó vẫn running với heartbeat còn mới nên reconcile_on_startup bỏ qua, và không còn ai chạy
    nó. Mỗi loại worker chỉ có một tiến trình nhận khâu (worker GPU concurrency 1; pipeline chỉ một job
    running), nên khâu running của hàng mình lúc này là của lần chạy trước: chờ tới khi heartbeat của khâu đó
    quá WORKER_HEARTBEAT_TIMEOUT_SEC (tối đa 30 + 2 giây) rồi reconcile_on_startup lại (ADR 0869).

    Gọi trong worker_ready, trước khi worker nhận task, nên task lẻ running lúc này cũng là của lần chạy
    trước. Khâu có heartbeat được làm mới trong lúc chờ (một worker khác vẫn chạy nó) không bị đụng tới vì
    reconcile chỉ xét heartbeat quá hạn. wait(giây) trả True khi worker đang tắt (bỏ bước reconcile lại)."""
    settings = get_settings()
    timeout = float(settings.WORKER_HEARTBEAT_TIMEOUT_SEC)
    waiter = wait or threading.Event().wait
    pending: list[WorkerKind] = []
    due: datetime | None = None
    for kind in kinds:
        fresh = fresh_running_stages(kind)
        if not fresh:
            continue
        pending.append(kind)
        newest = max(at for _job_id, _stage, at in fresh)
        kind_due = newest + timedelta(seconds=timeout + 1)
        due = kind_due if due is None or kind_due > due else due
        logger.warning(
            "Worker %s khởi động khi khâu %s còn running với heartbeat mới; chờ quá hạn rồi reconcile",
            kind,
            ", ".join(f"{job_id}/{stage}" for job_id, stage, _at in fresh),
        )
    if not pending or due is None:
        return []
    delay = min(max((due - utcnow()).total_seconds(), 0.0), timeout + 2.0)
    if waiter(delay):
        return []
    return [reconcile_on_startup(kind) for kind in pending]


def _dubcore_version() -> str | None:
    try:
        import dubcore

        return str(getattr(dubcore, "__version__", None))
    except Exception:
        return None


def publish_worker_status(
    kind: WorkerKind,
    *,
    worker_id: str,
    current_job_id: str | None = None,
    current_stage: str | None = None,
    current_adapter: str | None = None,
) -> dict[str, Any]:
    """Ghi worker:{kind}:status (app.core.heartbeat.write_worker_status, TTL 30 giây). Worker GPU thêm
    gpu_name, memory_total_mb, memory_used_mb, utilization_percent, temperature_c (pynvml; không có GPU thì
    bỏ qua), cùng current_job_id, current_stage, current_adapter, dubcore_version, worker_id."""
    payload: dict[str, Any] = {
        "worker_id": worker_id,
        "current_job_id": current_job_id,
        "current_stage": current_stage,
        "current_adapter": current_adapter,
        "dubcore_version": _dubcore_version(),
        "pid": os.getpid(),
        "boot_id": os.environ.get(WORKER_BOOT_ENV),
    }
    if kind == "gpu":
        payload.update(gpu_info())
    return write_worker_status(kind, payload)


def _venv_importable(python: str) -> bool | None:
    """Selfcheck nhẹ (không nạp model): venv của adapter chạy được `import dubcore.core.registry`. True: được;
    False: không có python hoặc import lỗi; None: quá SELFCHECK_TIMEOUT_SEC (máy quá tải) nên chưa kết luận,
    giữ available theo việc python của venv có tồn tại (ADR 0869)."""
    if not python or not Path(python).is_file():
        return False
    try:
        result = subprocess.run(  # noqa: S603 - đường dẫn từ cấu hình
            [python, "-c", "import dubcore.core.registry"],
            capture_output=True,
            timeout=SELFCHECK_TIMEOUT_SEC,
            check=False,
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )
    except subprocess.TimeoutExpired:
        logger.warning(
            "Selfcheck venv %s quá %.0f giây, giữ available theo venv đã dựng", python, SELFCHECK_TIMEOUT_SEC
        )
        return None
    except OSError:
        return False
    if result.returncode != 0:
        logger.warning(
            "Venv %s không import được dubcore: %s", python, result.stderr.decode(errors="replace")[-500:]
        )
    return result.returncode == 0


def describe_adapters(
    cfg: Mapping[str, Any], profile: str, *, check_venvs: bool
) -> dict[str, list[dict[str, Any]]]:
    """Danh sách adapter tts và translate theo registry.describe_stage, thêm uses_context và
    respects_max_chars cho adapter dịch. check_venvs: kiểm python của từng venv import được dubcore (worker);
    False thì giữ available theo việc venv có tồn tại (API khi worker chưa từng chạy tự đặt false)."""
    from dubcore.core.registry import create_from_config, describe_stage, get_spec, resolve_stage

    out: dict[str, list[dict[str, Any]]] = {"tts": [], "translate": []}
    venv_of: dict[tuple[str, str], str | None] = {}
    for stage in ("tts", "translate"):
        for item in describe_stage(cfg, stage, profile):
            entry = dict(item)
            name = str(entry.get("name"))
            try:
                st = resolve_stage(cfg, stage, profile, preset=name)
                spec = get_spec(stage, st["adapter"], st.get("module"))
                venv_of[(stage, name)] = spec.venv
                if stage == "translate":
                    caps: Any = create_from_config(stage, st).capabilities
                    entry["uses_context"] = bool(getattr(caps, "uses_context", False))
                    entry["respects_max_chars"] = bool(getattr(caps, "respects_max_chars", False))
            except Exception:
                venv_of[(stage, name)] = None
                entry["available"] = False
            out[stage].append(entry)
    if check_venvs:
        envs = cfg.get("envs") or {}
        venvs = {v for v in venv_of.values() if v}
        pythons = {v: str((envs.get(v) or {}).get("python", "")) for v in venvs}
        with ThreadPoolExecutor(max_workers=max(1, min(8, len(pythons)))) as pool:
            ok = dict(zip(pythons, pool.map(_venv_importable, pythons.values()), strict=True))
        for stage, items in out.items():
            for entry in items:
                venv = venv_of.get((stage, str(entry.get("name"))))
                # Selfcheck chưa kết luận (None, quá thời gian) thì giữ available theo venv đã dựng.
                if entry.get("available") and (venv is None or ok.get(venv) is False):
                    entry["available"] = False
    return out


def publish_capabilities() -> dict[str, Any]:
    """Worker GPU khi khởi động: describe_stage cho tts và translate với profile của worker, kiểm python của
    venv từng adapter có tồn tại và import được (selfcheck), rồi write_gpu_capabilities({"tts": [...],
    "translate": [...]}). Trả dict đã ghi."""
    context = current_context("gpu")
    adapters = describe_adapters(context.cfg, context.profile, check_venvs=True)
    write_gpu_capabilities(dict(adapters))
    return dict(adapters)


class HeartbeatThread(threading.Thread):
    """Luồng nền gọi publish_worker_status mỗi HEARTBEAT_INTERVAL_SEC giây tới khi stop().

    Khi runner đang chạy (tiến trình con của pool) tự ghi heartbeat kèm việc đang chạy, luồng này giữ lại các
    trường current_* nếu bản ghi đó còn mới (chưa quá 1,5 chu kỳ) và cùng lần khởi động (boot_id) để trang Hệ
    thống không nhấp nháy rảnh; bản ghi của lần chạy trước (worker vừa khởi động lại) thì bỏ."""

    def __init__(self, kind: WorkerKind, worker_id: str, interval: float = HEARTBEAT_INTERVAL_SEC) -> None:
        super().__init__(name=f"heartbeat-{kind}", daemon=True)
        self.kind = kind
        self.worker_id = worker_id
        self.interval = interval
        self._stop_event = threading.Event()

    def beat(self) -> None:
        current: dict[str, Any] = {}
        try:
            status = read_worker_status(self.kind)
        except Exception:
            status = None
        same_boot = status is not None and status.data.get("boot_id") == os.environ.get(WORKER_BOOT_ENV)
        if (
            status is not None
            and same_boot
            and status.last_heartbeat is not None
            and status.data.get("current_job_id")
        ):
            age = (utcnow() - status.last_heartbeat).total_seconds()
            if age <= self.interval * 1.5:
                current = {
                    "current_job_id": status.data.get("current_job_id"),
                    "current_stage": status.data.get("current_stage"),
                    "current_adapter": status.data.get("current_adapter"),
                }
        publish_worker_status(self.kind, worker_id=self.worker_id, **current)

    def run(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.beat()
            except Exception:
                logger.warning("Không ghi được heartbeat của worker %s", self.kind, exc_info=True)
            self._stop_event.wait(self.interval)

    def stop(self) -> None:
        self._stop_event.set()


__all__ = [
    "CANCEL_POLL_SEC",
    "EXIT_OOM",
    "HEARTBEAT_INTERVAL_SEC",
    "HeartbeatThread",
    "ProgressThrottle",
    "ReconcileReport",
    "RunnerContext",
    "SingleTaskRunner",
    "SingleTasksOutcome",
    "StageOutcome",
    "StageRunner",
    "configure_context",
    "current_context",
    "describe_adapters",
    "call_with_db_retry",
    "execute_single_tasks",
    "execute_stage",
    "fresh_running_stages",
    "model_label",
    "publish_capabilities",
    "publish_worker_status",
    "reconcile_after_restart",
    "reconcile_on_startup",
    "stage_timeout_sec",
]
