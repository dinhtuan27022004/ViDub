"""Đường dẫn trong kho file /data (DUB_DATA_DIR), luôn suy từ ID, không bao giờ nhận từ client.

Cấu trúc theo Thiết kế hệ thống (Thư mục dữ liệu và repo):

    {data}/jobs/{job_id}/job.json, input/source.{ext}, input/source_preview.mp4,
        audio/{source_16k,source_44k}.wav, audio/thumbnail.jpg, stems/{vocals,bgm}.wav, refs/SPK_n.wav,
        refs/lines/{idx}.wav, tts/{idx}.wav, tts/tmp/, mix/, output/r{run_no}/{dubbed.mp4,preview.mp4,
        vi_audio.wav}, logs/{stage}.log
    {data}/voices/{voice_id}.wav, voices/tmp/{task_id}.{wav,json}
    {data}/models/, eval/mos/{set_id}/{item_id}[_ref].wav|.mp4, eval/bench/{suite}/, eval/runs/{run_id}/
    {data}/samples/{sample_id}/, traces/jobs/{job_id}/{stage}.json, traces/api/{name}.json

Mọi hàm kiểm dạng ID (ValueError khi sai) nên không thể dựng đường dẫn ra ngoài /data. Đường dẫn lưu
trong CSDL là đường dẫn tương đối (với thư mục job, hoặc với DUB_DATA_DIR), xem ADR 0206.
Ghi file luôn qua file tạm ".part" rồi os.replace (`atomic_write_*`).
"""

from __future__ import annotations

import json
import os
import re
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO, Any

from app.core.enums import InputExt, StageName
from app.errors import ApiError
from app.ids import IdPrefix, ensure_id, is_speaker_label
from app.settings import get_settings

PART_SUFFIX = ".part"

# Thư mục con của một job, tạo sẵn khi tạo job.
JOB_SUBDIRS: tuple[str, ...] = (
    "input",
    "audio",
    "stems",
    "refs",
    "refs/lines",
    "tts",
    "tts/tmp",
    "mix",
    "output",
    "logs",
)

_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


def _safe_name(value: str, what: str) -> str:
    """Tên thư mục tự do (suite, run_id, sample_id, tên trace): chữ, số, _ . -; không có ".."."""
    if not _SAFE_NAME_RE.fullmatch(value) or ".." in value:
        raise ValueError(f"{what} không hợp lệ: {value!r}")
    return value


def _positive_int(value: int, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{what} phải là số nguyên dương: {value!r}")
    return value


# ---- Gốc ----
def data_dir() -> Path:
    """Thư mục gốc /data (DUB_DATA_DIR), dạng tuyệt đối."""
    return Path(get_settings().DUB_DATA_DIR).resolve()


def jobs_dir() -> Path:
    return data_dir() / "jobs"


def voices_dir() -> Path:
    return data_dir() / "voices"


def voices_tmp_dir() -> Path:
    return voices_dir() / "tmp"


def models_dir() -> Path:
    return data_dir() / "models"


def eval_dir() -> Path:
    return data_dir() / "eval"


def samples_dir() -> Path:
    return data_dir() / "samples"


def traces_dir() -> Path:
    return data_dir() / "traces"


# ---- Một job ----
def job_dir(job_id: str) -> Path:
    return jobs_dir() / ensure_id(job_id, IdPrefix.JOB)


def job_json_path(job_id: str) -> Path:
    return job_dir(job_id) / "job.json"


def input_dir(job_id: str) -> Path:
    return job_dir(job_id) / "input"


def input_source_rel(ext: str) -> str:
    """input/source.{ext}, ext thuộc mp4, mkv, mov, webm."""
    return f"input/source.{InputExt(ext).value}"


def input_source_path(job_id: str, ext: str) -> Path:
    return job_dir(job_id) / input_source_rel(ext)


def source_preview_rel() -> str:
    """input/source_preview.mp4: bản xem trước 480p của video gốc (khâu extract) cho trình phát web."""
    return "input/source_preview.mp4"


def source_preview_path(job_id: str) -> Path:
    return job_dir(job_id) / source_preview_rel()


def audio_source_16k_path(job_id: str) -> Path:
    return job_dir(job_id) / "audio" / "source_16k.wav"


def audio_source_44k_path(job_id: str) -> Path:
    return job_dir(job_id) / "audio" / "source_44k.wav"


def thumbnail_path(job_id: str) -> Path:
    return job_dir(job_id) / "audio" / "thumbnail.jpg"


def stems_vocals_path(job_id: str) -> Path:
    return job_dir(job_id) / "stems" / "vocals.wav"


def stems_bgm_path(job_id: str) -> Path:
    return job_dir(job_id) / "stems" / "bgm.wav"


def refs_dir(job_id: str) -> Path:
    return job_dir(job_id) / "refs"


def ref_audio_rel(label: str) -> str:
    """refs/SPK_0.wav (giá trị cột speakers.ref_audio)."""
    if not is_speaker_label(label):
        raise ValueError(f"label nhân vật không hợp lệ: {label!r}")
    return f"refs/{label}.wav"


def ref_audio_path(job_id: str, label: str) -> Path:
    return job_dir(job_id) / ref_audio_rel(label)


def ref_line_path(job_id: str, idx: int) -> Path:
    """Mẫu giọng theo từng câu (clone_per_line): refs/lines/{idx}.wav."""
    return refs_dir(job_id) / "lines" / f"{_positive_int(idx, 'idx')}.wav"


def tts_dir(job_id: str) -> Path:
    return job_dir(job_id) / "tts"


def tts_audio_rel(idx: int) -> str:
    """tts/12.wav (giá trị cột segments.tts_audio)."""
    return f"tts/{_positive_int(idx, 'idx')}.wav"


def tts_audio_path(job_id: str, idx: int) -> Path:
    return job_dir(job_id) / tts_audio_rel(idx)


def tts_tmp_dir(job_id: str) -> Path:
    return tts_dir(job_id) / "tmp"


def job_preview_path(job_id: str, task_id: str) -> Path:
    """Audio nghe thử gắn job: tts/tmp/{task_id}.wav (xoá sau 24 giờ)."""
    return tts_tmp_dir(job_id) / f"{ensure_id(task_id, IdPrefix.TASK)}.wav"


def mix_dir(job_id: str) -> Path:
    return job_dir(job_id) / "mix"


def output_dir(job_id: str, run_no: int) -> Path:
    return job_dir(job_id) / "output" / f"r{_positive_int(run_no, 'run_no')}"


def output_video_rel(run_no: int) -> str:
    """output/r{run_no}/dubbed.mp4 (outputs.path của kind video)."""
    return f"output/r{_positive_int(run_no, 'run_no')}/dubbed.mp4"


def output_dubbed_audio_rel(run_no: int) -> str:
    """output/r{run_no}/vi_audio.wav (outputs.path của kind dubbed_audio)."""
    return f"output/r{_positive_int(run_no, 'run_no')}/vi_audio.wav"


def output_preview_rel(run_no: int) -> str:
    """output/r{run_no}/preview.mp4 (outputs.path của kind preview: bản xem trước 480p của video lồng)."""
    return f"output/r{_positive_int(run_no, 'run_no')}/preview.mp4"


def output_preview_path(job_id: str, run_no: int) -> Path:
    return job_dir(job_id) / output_preview_rel(run_no)


def output_video_path(job_id: str, run_no: int) -> Path:
    return job_dir(job_id) / output_video_rel(run_no)


def output_dubbed_audio_path(job_id: str, run_no: int) -> Path:
    return job_dir(job_id) / output_dubbed_audio_rel(run_no)


def logs_dir(job_id: str) -> Path:
    return job_dir(job_id) / "logs"


def stage_log_path(job_id: str, stage: str) -> Path:
    return logs_dir(job_id) / f"{StageName(stage).value}.log"


def resolve_in_job(job_id: str, rel_path: str) -> Path:
    """Đổi đường dẫn tương đối lưu trong CSDL hoặc job.json (ví dụ "tts/12.wav") thành đường dẫn tuyệt đối.

    Ném ValueError nếu đường dẫn thoát ra ngoài thư mục job (tuyệt đối, có "..").
    """
    base = job_dir(job_id).resolve()
    candidate = (base / rel_path).resolve()
    if rel_path.startswith(("/", "\\")) or not candidate.is_relative_to(base) or candidate == base:
        raise ValueError(f"đường dẫn nằm ngoài thư mục job: {rel_path!r}")
    return candidate


def rel_to_job(job_id: str, path: Path) -> str:
    """Đường dẫn tuyệt đối trong thư mục job -> chuỗi tương đối dạng POSIX ("tts/12.wav")."""
    return Path(path).resolve().relative_to(job_dir(job_id).resolve()).as_posix()


# ---- Thư viện giọng ----
def voice_audio_rel(voice_id: str) -> str:
    """voices/voice_3h8d1x7k.wav, tương đối với DUB_DATA_DIR (giá trị cột voices.audio_path)."""
    return f"voices/{ensure_id(voice_id, IdPrefix.VOICE)}.wav"


def voice_audio_path(voice_id: str) -> Path:
    return data_dir() / voice_audio_rel(voice_id)


def voice_preview_path(task_id: str) -> Path:
    """Audio nghe thử theo voice_id: voices/tmp/{task_id}.wav (xoá sau 24 giờ)."""
    return voices_tmp_dir() / f"{ensure_id(task_id, IdPrefix.TASK)}.wav"


def preview_task_file_path(task_id: str) -> Path:
    """File mô tả task preview cho `python -m dubcore.run preview --task-file`: voices/tmp/{task_id}.json."""
    return voices_tmp_dir() / f"{ensure_id(task_id, IdPrefix.TASK)}.json"


# ---- Đánh giá ----
def mos_set_dir(set_id: str) -> Path:
    return eval_dir() / "mos" / ensure_id(set_id, IdPrefix.MOS_SET)


def mos_item_audio_path(set_id: str, item_id: str) -> Path:
    """Bài nghe: eval/mos/{set_id}/{item_id}.wav."""
    return mos_set_dir(set_id) / f"{ensure_id(item_id, IdPrefix.MOS_ITEM)}.wav"


def mos_item_reference_path(set_id: str, item_id: str) -> Path:
    """Giọng gốc để chấm similarity: eval/mos/{set_id}/{item_id}_ref.wav."""
    return mos_set_dir(set_id) / f"{ensure_id(item_id, IdPrefix.MOS_ITEM)}_ref.wav"


def mos_item_video_path(set_id: str, item_id: str) -> Path:
    """Clip để chấm sync: eval/mos/{set_id}/{item_id}.mp4."""
    return mos_set_dir(set_id) / f"{ensure_id(item_id, IdPrefix.MOS_ITEM)}.mp4"


def bench_suite_dir(suite: str) -> Path:
    return eval_dir() / "bench" / _safe_name(suite, "suite")


def bench_run_dir(run_id: str) -> Path:
    return eval_dir() / "runs" / _safe_name(run_id, "run_id")


def sample_dir(sample_id: str) -> Path:
    return samples_dir() / _safe_name(sample_id, "sample_id")


def trace_job_stage_path(job_id: str, stage: str) -> Path:
    """viztracer của một khâu khi DUB_TRACE=1: traces/jobs/{job_id}/{stage}.json."""
    return traces_dir() / "jobs" / ensure_id(job_id, IdPrefix.JOB) / f"{_safe_name(stage, 'stage')}.json"


def trace_api_path(name: str) -> Path:
    """viztracer của một test endpoint: traces/api/{name}.json."""
    return traces_dir() / "api" / f"{_safe_name(name, 'tên trace')}.json"


def rel_to_data(path: Path) -> str:
    """Đường dẫn tuyệt đối dưới DUB_DATA_DIR -> chuỗi tương đối dạng POSIX."""
    return Path(path).resolve().relative_to(data_dir()).as_posix()


def resolve_in_data(rel_path: str) -> Path:
    """Đường dẫn tương đối với DUB_DATA_DIR -> tuyệt đối; ném ValueError nếu thoát ra ngoài /data."""
    base = data_dir()
    candidate = (base / rel_path).resolve()
    if rel_path.startswith(("/", "\\")) or not candidate.is_relative_to(base) or candidate == base:
        raise ValueError(f"đường dẫn nằm ngoài DUB_DATA_DIR: {rel_path!r}")
    return candidate


# ---- Tạo, xoá thư mục ----
def ensure_job_dirs(job_id: str) -> Path:
    """Tạo thư mục job cùng các thư mục con; trả thư mục job."""
    root = job_dir(job_id)
    for sub in JOB_SUBDIRS:
        (root / sub).mkdir(parents=True, exist_ok=True)
    return root


def remove_job_dir(job_id: str) -> None:
    """Xoá cả thư mục /data/jobs/{job_id}/ (DELETE job); không có thì bỏ qua."""
    root = job_dir(job_id)
    if root.is_dir():
        shutil.rmtree(root)


def dir_size_bytes(path: Path) -> int:
    """Tổng dung lượng file trong thư mục (không theo symlink)."""
    total = 0
    if not path.exists():
        return 0
    if path.is_file():
        return path.stat().st_size
    for root, _dirs, files in os.walk(path):
        for name in files:
            file_path = Path(root) / name
            if not file_path.is_symlink():
                total += file_path.stat().st_size
    return total


# ---- Ghi nguyên tử ----
def part_path(path: Path) -> Path:
    """Đường dẫn file tạm: source.mp4 -> source.mp4.part."""
    return path.with_name(path.name + PART_SUFFIX)


@contextmanager
def atomic_open(path: Path, mode: str = "wb") -> Iterator[IO[Any]]:
    """Mở file tạm .part để ghi; thoát êm thì fsync và os.replace sang đích, lỗi thì xoá file tạm."""
    if mode not in {"wb", "w"}:
        raise ValueError("atomic_open chỉ nhận mode wb hoặc w")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = part_path(path)
    handle: IO[Any] = open(tmp, mode, encoding=None if "b" in mode else "utf-8")  # noqa: SIM115
    try:
        yield handle
        handle.flush()
        os.fsync(handle.fileno())
        handle.close()
        os.replace(tmp, path)
    except BaseException:
        handle.close()
        tmp.unlink(missing_ok=True)
        raise


def atomic_write_bytes(path: Path, data: bytes) -> None:
    with atomic_open(path, "wb") as handle:
        handle.write(data)


def atomic_write_text(path: Path, text: str) -> None:
    with atomic_open(path, "w") as handle:
        handle.write(text)


def atomic_write_json(path: Path, data: Any) -> None:
    """Ghi JSON UTF-8 (không escape tiếng Việt), thụt 2 dấu cách."""
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


# ---- Dung lượng đĩa ----
def disk_free_bytes() -> int:
    """Chỗ trống của ổ chứa DUB_DATA_DIR (shutil.disk_usage). Thư mục chưa có thì đo thư mục cha gần nhất."""
    probe = data_dir()
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    return shutil.disk_usage(probe).free


def require_free_disk(min_free_bytes: int | None = None) -> None:
    """Ném 507 DISK_FULL khi ổ /data còn ít hơn ngưỡng (mặc định DISK_MIN_FREE_GB = 20 GB)."""
    settings = get_settings()
    threshold = settings.disk_min_free_bytes if min_free_bytes is None else min_free_bytes
    free = disk_free_bytes()
    if free < threshold:
        raise ApiError("DISK_FULL", details={"free_bytes": free, "required_bytes": threshold})
