"""Đọc, ghi job.json nguyên tử và các hàm phụ cho thư mục job (/data/jobs/{job_id}/).

- Ghi: file tạm ``job.json.<ngẫu nhiên>.part`` cùng thư mục, fsync, os.replace, fsync thư mục. Huỷ hay
  tiến trình chết giữa chừng không để lại job.json dở.
- Đọc-sửa-ghi trong cùng máy đi qua khoá ``job.json.lock`` (fcntl.flock): edit(), update_segments().
- Kiểm theo schemas/job.schema.json (draft 2020-12) cộng các luật không viết được bằng JSON Schema
  (id câu trùng, start < end, nhân vật tham chiếu phải có...). Lỗi dạng {"field", "issue"} như
  details.fields của VALIDATION_ERROR.
- Ánh xạ id (06-hợp-đồng-api, Ánh xạ sang job.json): seg_00012 <-> "id": 12; spk_0 <-> "SPK_0".
- Mọi đường dẫn trong job.json tương đối với thư mục job; abs_path() chặn đường dẫn tuyệt đối và "..".
"""

from __future__ import annotations

import contextlib
import fcntl
import functools
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping, Sequence

from dubcore.core.config import repo_root

JOB_FILE = "job.json"
LOCK_FILE = "job.json.lock"
SEG_ID_RE = re.compile(r"^seg_(\d{5})$")
SPEAKER_LABEL_RE = re.compile(r"^SPK_(\d+)$")
SPEAKER_ID_RE = re.compile(r"^spk_(\d+)$")
ADDRESSEE_ALL = "all"
# Cờ của câu; job.json mẫu của mục "Định dạng dữ liệu chung" ghi trong khối flags (docs/adr/0102).
# voice_mismatch: giọng Việt đọc chưa khớp lời sau khi nghe lại (khâu tts, docs/adr/1014).
FLAG_NAMES = ("too_long", "too_short", "overlap", "low_confidence", "address_mismatch", "voice_mismatch",
              "speaker_conflict")
TIME_TOLERANCE = 0.05   # giây; mốc làm tròn 10 ms nên cho lệch nhỏ khi so với độ dài media

# Đường dẫn chuẩn trong thư mục job (07-thiết-kế-hệ-thống, Thư mục dữ liệu).
INPUT_DIR = "input"
AUDIO_16K = "audio/source_16k.wav"
AUDIO_44K = "audio/source_44k.wav"
THUMBNAIL = "audio/thumbnail.jpg"
SOURCE_PREVIEW = "input/source_preview.mp4"     # bản xem trước 480p của video gốc (khâu extract)
VOCALS = "stems/vocals.wav"
BACKGROUND = "stems/bgm.wav"
REFS_DIR = "refs"
REF_LINES_DIR = "refs/lines"
REF_EMO_DIR = "refs/emo"
TTS_DIR = "tts"
TTS_TMP_DIR = "tts/tmp"
MIX_DIR = "mix"
OUTPUT_DIR = "output"
LOGS_DIR = "logs"
OUTPUT_VIDEO = "dubbed.mp4"
OUTPUT_AUDIO = "vi_audio.wav"
OUTPUT_PREVIEW = "preview.mp4"                 # bản xem trước 480p của video lồng tiếng (khâu mix)
OUTPUT_VIDEO_SUBTITLED = "dubbed_subtitled.mp4"  # video lồng tiếng có phụ đề Việt trong hình (docs/adr/1037)


class JobFileError(RuntimeError):
    """job.json thiếu, hỏng hoặc đường dẫn trong job sai quy ước."""


class JobSchemaError(JobFileError):
    """job.json không hợp lệ theo job.schema.json; errors là danh sách {"field", "issue"}."""

    def __init__(self, errors: Sequence[Mapping[str, str]]) -> None:
        self.errors = [dict(e) for e in errors]
        head = "; ".join(f"{e['field']}: {e['issue']}" for e in self.errors[:5])
        more = f" (và {len(self.errors) - 5} lỗi khác)" if len(self.errors) > 5 else ""
        super().__init__(f"job.json không hợp lệ: {head}{more}")


class SegmentNotFoundError(KeyError):
    """Không có câu với id này trong job.json."""

    def __str__(self) -> str:  # KeyError mặc định in repr của tham số
        return str(self.args[0]) if self.args else "không có câu"


# ---- ID ----

def seg_id(idx: int) -> str:
    """12 -> "seg_00012" (id API của câu; idx là trường "id" số trong job.json)."""
    if isinstance(idx, bool) or not isinstance(idx, int) or not 0 < idx <= 99_999:
        raise ValueError(f"idx câu phải là số nguyên 1..99999: {idx!r}")
    return f"seg_{idx:05d}"


def seg_idx(segment_id: str | int) -> int:
    """"seg_00012" -> 12. Nhận cả số nguyên (đã là idx)."""
    if isinstance(segment_id, int) and not isinstance(segment_id, bool):
        if segment_id <= 0:
            raise ValueError(f"idx câu phải dương: {segment_id}")
        return segment_id
    m = SEG_ID_RE.fullmatch(str(segment_id))
    if not m:
        raise ValueError(f"id câu sai dạng (cần seg_ + 5 chữ số): {segment_id!r}")
    value = int(m.group(1))
    if value <= 0:
        raise ValueError(f"idx câu phải dương: {segment_id!r}")
    return value


def is_seg_id(value: object) -> bool:
    return isinstance(value, str) and SEG_ID_RE.fullmatch(value) is not None


def speaker_id(label: str) -> str:
    """"SPK_0" -> "spk_0" (id API)."""
    if not SPEAKER_LABEL_RE.fullmatch(label):
        raise ValueError(f"nhãn nhân vật sai dạng (cần SPK_n): {label!r}")
    return label.lower()


def speaker_label(spk_id: str) -> str:
    """"spk_0" -> "SPK_0" (khoá trong speakers của job.json). Nhận cả nhãn đã viết hoa."""
    if SPEAKER_LABEL_RE.fullmatch(spk_id):
        return spk_id
    if not SPEAKER_ID_RE.fullmatch(spk_id):
        raise ValueError(f"id nhân vật sai dạng (cần spk_n): {spk_id!r}")
    return spk_id.upper()


# ---- Đường dẫn ----

def job_path(job_dir: Path | str) -> Path:
    return Path(job_dir) / JOB_FILE


def abs_path(job_dir: Path | str, rel: str | os.PathLike[str]) -> Path:
    """Đường dẫn tương đối trong job.json -> đường dẫn thật. Chặn đường dẫn tuyệt đối và "..",
    vì đường dẫn file luôn suy từ ID, không nhận từ bên ngoài (docs/dev/conventions.md mục 6)."""
    p = Path(rel)
    if p.is_absolute() or ".." in p.parts or str(rel) == "":
        raise JobFileError(f"đường dẫn trong job phải tương đối và nằm trong thư mục job: {rel!s}")
    return Path(job_dir) / p


def rel_path(job_dir: Path | str, path: Path | str) -> str:
    """Đường dẫn thật -> chuỗi tương đối (dấu /) để ghi vào job.json."""
    base = Path(job_dir).resolve()
    p = Path(path)
    p = (p if p.is_absolute() else base / p).resolve()
    try:
        return p.relative_to(base).as_posix()
    except ValueError:
        raise JobFileError(f"{path} không nằm trong thư mục job {job_dir}") from None


def input_rel(ext: str) -> str:
    """input/source.<đuôi> (mp4, mkv, mov, webm)."""
    return f"{INPUT_DIR}/source.{ext.lstrip('.').lower()}"


def ref_rel(label: str) -> str:
    """refs/SPK_0.wav: mẫu giọng của nhân vật."""
    return f"{REFS_DIR}/{speaker_label(label)}.wav"


def emo_ref_rel(idx: int | str) -> str:
    """refs/emo/12.wav: mẫu cảm xúc của câu (đoạn vocals gốc của câu, docs/adr/1020)."""
    return f"{REF_EMO_DIR}/{seg_idx(idx)}.wav"


def line_ref_rel(idx: int | str) -> str:
    """refs/lines/12.wav: mẫu theo câu của voice_mode clone_per_line."""
    return f"{REF_LINES_DIR}/{seg_idx(idx)}.wav"


def tts_rel(idx: int | str) -> str:
    """tts/12.wav: giọng Việt của câu idx 12."""
    return f"{TTS_DIR}/{seg_idx(idx)}.wav"


def output_rel(run_no: int, name: str) -> str:
    """output/r{run_no}/{name}, ví dụ output/r2/dubbed.mp4."""
    if run_no < 1:
        raise ValueError(f"run_no phải từ 1: {run_no}")
    return f"{OUTPUT_DIR}/r{run_no}/{name}"


def log_rel(name: str) -> str:
    """logs/{khâu}.log."""
    return f"{LOGS_DIR}/{name}.log"


# ---- Đọc, ghi ----

def dumps(job: Mapping[str, Any]) -> str:
    return json.dumps(job, ensure_ascii=False, indent=2) + "\n"


def exists(job_dir: Path | str) -> bool:
    return job_path(job_dir).is_file()


def load(job_dir: Path | str, *, validate: bool = False) -> dict[str, Any]:
    """Đọc job.json. Thiếu hoặc hỏng thì JobFileError; validate=True thì kiểm schema (JobSchemaError)."""
    path = job_path(job_dir)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise JobFileError(f"không có job.json trong {job_dir}") from None
    except OSError as e:
        raise JobFileError(f"không đọc được {path}: {e}") from e
    try:
        job = json.loads(text)
    except json.JSONDecodeError as e:
        raise JobFileError(f"job.json hỏng ({path}): {e}") from e
    if not isinstance(job, dict):
        raise JobFileError(f"job.json phải là một object JSON: {path}")
    if validate:
        validate_job(job)
    return job


def _fsync_dir(directory: Path) -> None:
    with contextlib.suppress(OSError):
        fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _new_file_mode(existing: Path) -> int:
    try:
        return existing.stat().st_mode & 0o777
    except OSError:
        mask = os.umask(0)
        os.umask(mask)
        return 0o666 & ~mask


def atomic_write_text(path: Path | str, text: str) -> Path:
    """Ghi file văn bản nguyên tử: .part cùng thư mục, fsync, os.replace, fsync thư mục."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".part", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(text.encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, _new_file_mode(path))
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    _fsync_dir(path.parent)
    return path


def save(job_dir: Path | str, job: Mapping[str, Any], *, validate: bool = False) -> Path:
    """Ghi job.json nguyên tử, giữ nguyên trường lạ. validate=True thì kiểm schema trước khi ghi."""
    if validate:
        validate_job(job)
    job_dir = Path(job_dir)
    if not job_dir.is_dir():
        raise JobFileError(f"không có thư mục job {job_dir}")
    return atomic_write_text(job_path(job_dir), dumps(job))


@contextlib.contextmanager
def locked(job_dir: Path | str) -> Iterator[None]:
    """Khoá độc quyền giữa các tiến trình trên cùng máy cho một lượt đọc-sửa-ghi job.json."""
    lock_path = Path(job_dir) / LOCK_FILE
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o666)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


@contextlib.contextmanager
def edit(job_dir: Path | str, *, validate: bool = False) -> Iterator[dict[str, Any]]:
    """Đọc job.json dưới khoá, cho sửa tại chỗ, ghi lại nguyên tử khi khối with kết thúc không lỗi.

        with jobfile.edit(job_dir) as job:
            job["vocals"] = jobfile.VOCALS
    """
    with locked(job_dir):
        job = load(job_dir)
        yield job
        save(job_dir, job, validate=validate)


def segment_map(job: Mapping[str, Any]) -> dict[int, dict[str, Any]]:
    """id số -> segment (dict trong job, sửa trực tiếp được)."""
    return {int(s["id"]): s for s in job.get("segments") or [] if isinstance(s, dict) and "id" in s}


def find_segments(job: Mapping[str, Any], segment_ids: Iterable[str | int]) -> list[dict[str, Any]]:
    """Các segment theo đúng thứ tự segment_ids ("seg_00012" hoặc 12). Thiếu câu thì SegmentNotFoundError."""
    by_id = segment_map(job)
    out: list[dict[str, Any]] = []
    missing: list[str] = []
    for sid in segment_ids:
        idx = seg_idx(sid)
        if idx in by_id:
            out.append(by_id[idx])
        else:
            missing.append(seg_id(idx))
    if missing:
        raise SegmentNotFoundError(f"job.json không có câu {', '.join(missing)}")
    return out


def task_params_for(job: Mapping[str, Any], segment_id: str | int) -> dict[str, Any]:
    """Tham số tác vụ lẻ của một câu trong job.json (khối task_params do runner ghi), rỗng nếu không có."""
    params = (job.get("task_params") or {}).get(seg_id(seg_idx(segment_id)))
    return dict(params) if isinstance(params, Mapping) else {}


def get_flag(seg: Mapping[str, Any], name: str) -> bool:
    """Đọc cờ của câu từ khối flags; address_mismatch còn đọc được ở cấp segment (dạng của export)."""
    flags = seg.get("flags")
    if isinstance(flags, Mapping) and name in flags:
        return bool(flags[name])
    return bool(seg.get(name, False)) if name == "address_mismatch" else False


def set_flag(seg: dict[str, Any], name: str, value: bool) -> None:
    """Ghi cờ vào khối flags (FLAG_NAMES)."""
    if name not in FLAG_NAMES:
        raise ValueError(f"cờ lạ: {name}")
    flags = seg.get("flags")
    if not isinstance(flags, dict):
        flags = seg["flags"] = {}
    flags[name] = bool(value)
    if name == "address_mismatch" and "address_mismatch" in seg:
        seg["address_mismatch"] = bool(value)   # giữ hai nơi khớp nhau nếu file có cả trường cấp segment


def merge_segment(seg: dict[str, Any], patch: Mapping[str, Any]) -> None:
    """Gộp patch vào segment: khoá của patch thay khoá cũ, riêng flags gộp theo từng cờ (mỗi khâu chỉ
    ghi cờ của mình). Không cho đổi id."""
    for key, value in patch.items():
        if key == "id":
            if seg_idx(value) != int(seg["id"]):
                raise ValueError(f"không được đổi id câu {seg['id']} thành {value}")
            continue
        if key == "flags" and isinstance(value, Mapping):
            for name, flag in value.items():
                set_flag(seg, str(name), bool(flag))
            continue
        seg[key] = json.loads(json.dumps(value)) if isinstance(value, (dict, list)) else value


def update_segments(job_dir: Path | str, patches: Mapping[str | int, Mapping[str, Any]], *,
                    validate: bool = False) -> dict[str, Any]:
    """Cập nhật an toàn một nhóm câu: khoá job.json, đọc bản mới nhất, gộp patch từng câu (merge_segment),
    ghi nguyên tử. Khoá của patches là "seg_00012" hoặc 12. Thiếu câu thì SegmentNotFoundError và không
    ghi gì. Trả job sau khi ghi."""
    with locked(job_dir):
        job = load(job_dir)
        by_id = segment_map(job)
        resolved: list[tuple[dict[str, Any], Mapping[str, Any]]] = []
        missing = []
        for key, patch in patches.items():
            idx = seg_idx(key)
            if idx not in by_id:
                missing.append(seg_id(idx))
            else:
                resolved.append((by_id[idx], patch))
        if missing:
            raise SegmentNotFoundError(f"job.json không có câu {', '.join(missing)}")
        for seg, patch in resolved:
            merge_segment(seg, patch)
        save(job_dir, job, validate=validate)
        return job


# ---- Kiểm schema ----

def schema_path() -> Path:
    """schemas/job.schema.json: biến DUB_JOB_SCHEMA hoặc <gốc repo>/schemas/job.schema.json."""
    env = os.environ.get("DUB_JOB_SCHEMA")
    return Path(env).expanduser() if env else repo_root() / "schemas" / "job.schema.json"


@functools.lru_cache(maxsize=4)
def _load_schema(path: str) -> dict[str, Any]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise JobFileError(f"không đọc được job.schema.json ({path}): {e}") from e
    if not isinstance(data, dict):
        raise JobFileError(f"job.schema.json phải là object: {path}")
    return data


def load_schema() -> dict[str, Any]:
    return _load_schema(str(schema_path()))


@functools.lru_cache(maxsize=4)
def _validator(path: str) -> Any:
    from jsonschema import Draft202012Validator, FormatChecker

    schema = _load_schema(path)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


def format_field(path: Iterable[Any]) -> str:
    """["segments", 3, "start"] -> "segments[3].start"."""
    out = ""
    for part in path:
        if isinstance(part, int):
            out += f"[{part}]"
        else:
            out += f".{part}" if out else str(part)
    return out or "$"


def _semantic_errors(job: Mapping[str, Any]) -> list[dict[str, str]]:
    """Luật không viết được bằng JSON Schema."""
    errors: list[dict[str, str]] = []

    def err(field: str, issue: str) -> None:
        errors.append({"field": field, "issue": issue})

    speakers = job.get("speakers") if isinstance(job.get("speakers"), Mapping) else {}
    duration = job.get("duration")
    has_duration = isinstance(duration, (int, float)) and duration > 0
    media_end = float(duration) + TIME_TOLERANCE if has_duration else None
    seen: dict[int, int] = {}
    for i, seg in enumerate(job.get("segments") or []):
        if not isinstance(seg, Mapping):
            continue
        sid = seg.get("id")
        if isinstance(sid, int):
            if sid in seen:
                err(f"segments[{i}].id", f"id {sid} trùng với segments[{seen[sid]}]")
            else:
                seen[sid] = i
        start, end = seg.get("start"), seg.get("end")
        if isinstance(start, (int, float)) and isinstance(end, (int, float)):
            if not start < end:
                err(f"segments[{i}].end", f"cần start < end (start={start}, end={end})")
            if media_end is not None and end > media_end:
                err(f"segments[{i}].end", f"end={end} vượt độ dài media {duration}")
            for j, w in enumerate(seg.get("words") or []):
                if not isinstance(w, Mapping):
                    continue
                ws, we = w.get("start"), w.get("end")
                if isinstance(ws, (int, float)) and isinstance(we, (int, float)):
                    if ws > we:
                        err(f"segments[{i}].words[{j}]", f"cần start <= end (start={ws}, end={we})")
                    if ws < start - TIME_TOLERANCE or we > end + TIME_TOLERANCE:
                        err(f"segments[{i}].words[{j}]", "từ nằm ngoài khoảng thời gian của câu")
        if speakers:
            spk = seg.get("speaker")
            if spk is not None and spk not in speakers:
                err(f"segments[{i}].speaker", f"không có nhân vật {spk} trong speakers")
            addr = seg.get("addressee")
            if addr is not None and addr != ADDRESSEE_ALL and addr not in speakers:
                err(f"segments[{i}].addressee", f"không có nhân vật {addr} trong speakers")
    matrix = job.get("address_matrix")
    if isinstance(matrix, Mapping) and speakers:
        for label in (matrix.get("self_terms") or {}):
            if label not in speakers:
                err(f"address_matrix.self_terms.{label}", f"không có nhân vật {label} trong speakers")
        for k, cell in enumerate(matrix.get("cells") or []):
            if not isinstance(cell, Mapping):
                continue
            if cell.get("from") not in speakers:
                err(f"address_matrix.cells[{k}].from", f"không có nhân vật {cell.get('from')} trong speakers")
            to = cell.get("to")
            if to != ADDRESSEE_ALL and to not in speakers:
                err(f"address_matrix.cells[{k}].to", f"không có nhân vật {to} trong speakers")
    for key in (job.get("task_params") or {}):
        if is_seg_id(key) and seg_idx(key) not in seen:
            err(f"task_params.{key}", f"không có câu {key} trong segments")
    return errors


def validation_errors(job: Mapping[str, Any], *, semantic: bool = True) -> list[dict[str, str]]:
    """Mọi lỗi của job theo job.schema.json (và luật ngữ nghĩa khi semantic=True), dạng {field, issue}."""
    validator = _validator(str(schema_path()))
    errors = [{"field": format_field(e.absolute_path), "issue": e.message}
              for e in sorted(validator.iter_errors(job), key=lambda e: list(map(str, e.absolute_path)))]
    if semantic and not errors:
        errors = _semantic_errors(job)
    return errors


def validate_job(job: Mapping[str, Any], *, semantic: bool = True) -> None:
    """Kiểm job; sai thì JobSchemaError (errors theo dạng {field, issue})."""
    errors = validation_errors(job, semantic=semantic)
    if errors:
        raise JobSchemaError(errors)


__all__ = [
    "ADDRESSEE_ALL", "AUDIO_16K", "AUDIO_44K", "BACKGROUND", "FLAG_NAMES", "JOB_FILE", "LOGS_DIR", "MIX_DIR",
    "OUTPUT_AUDIO", "OUTPUT_DIR", "OUTPUT_PREVIEW", "OUTPUT_VIDEO", "OUTPUT_VIDEO_SUBTITLED", "REFS_DIR",
    "REF_LINES_DIR",
    "SOURCE_PREVIEW", "THUMBNAIL", "TTS_DIR", "TTS_TMP_DIR", "VOCALS", "JobFileError", "JobSchemaError",
    "SegmentNotFoundError", "abs_path", "atomic_write_text", "dumps", "edit", "exists", "find_segments",
    "format_field", "get_flag", "input_rel", "emo_ref_rel",
    "job_path", "line_ref_rel", "load", "load_schema", "locked", "log_rel", "merge_segment", "output_rel",
    "ref_rel", "rel_path", "save", "schema_path", "seg_id", "seg_idx", "segment_map", "set_flag",
    "speaker_id", "speaker_label", "task_params_for", "tts_rel", "update_segments", "validate_job",
    "validation_errors",
]
