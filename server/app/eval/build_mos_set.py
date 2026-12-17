"""Tạo bộ khảo sát MOS:
python -m app.eval.build_mos_set --name "Bộ chính v1" --run brun_xxxxxxxx --suite mos_v1
[--systems human_ref,indextts2_vi_m2,...] [--sentences 30] [--items-per-session 30] [--main]
[--min-raters 20] [--target-raters 24] [--seed 42] [--dry-run]

Đầu vào (Bộ metric đo hệ thống, Eval MOS; định dạng chốt ở docs/adr/0884-dau-vao-build-mos-set.md):
- /data/eval/runs/{run_id}/mos_candidates.csv (dubcore.bench report --mos-candidates): một dòng cho mỗi
  (câu, hệ thống) ứng viên, cột bắt buộc item_id, system_key; cột tuỳ chọn text_vi, video (clip mp4 có giọng
  Việt của hệ thống đó, đường dẫn tương đối với thư mục run), src_job_id, src_seg_idx. Audio của từng hệ thống
  ở /data/eval/runs/{run_id}/audio/{system_key}/{item_id}.wav (khoá <adapter>_m<mức>);
- /data/eval/bench/{suite}/manifest.jsonl: mỗi dòng một câu {item_id, text_vi, ref_audio, human_ref?, video?}:
  ref_audio là mẫu giọng tham chiếu mà TTS đã clone (nghe cạnh bài để chấm similarity), human_ref là bản thu
  người đọc (hệ thống human_ref), video là clip của human_ref nếu có; đường dẫn tương đối với thư mục suite.

Việc làm: chọn `sentences` câu có đủ mọi hệ thống, chuẩn hoá mọi audio về -16 LUFS (cùng mục tiêu độ to với
cấu hình mix), chép sang /data/eval/mos/{set_id}/ với tên ngẫu nhiên mi_xxxxxxxx (không lộ tên hệ thống), tạo
dòng mos_sets (status open, criteria mặc định, min_respondents, target_respondents) và mos_items trong một
transaction. Số hệ thống phải chia hết items_per_session và items_per_session phải bằng số câu để chia hình
vuông Latin (mỗi câu một lần mỗi phiên). In set_id và link /eval/{set_id}.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import update

from app.core import storage
from app.core.enums import MosSetStatus
from app.core.timeutil import utcnow
from app.db.models import MosItem, MosSet
from app.db.session import session_scope, unique_id
from app.eval.mos import HUMAN_REF_SYSTEM, ordered_systems
from app.schemas.eval import DEFAULT_MOS_CRITERIA
from app.users._common import ScriptError, run

DEFAULT_LOUDNESS_LUFS = -16.0
DEFAULT_MIN_RATERS = 20
DEFAULT_TARGET_RATERS = 24
CANDIDATES_FILE = "mos_candidates.csv"
MANIFEST_FILE = "manifest.jsonl"
OUTPUT_SAMPLE_RATE = 24000
FFMPEG_FILE_TIMEOUT_SEC = 120.0
# Khoá hệ thống và item_id dùng làm tên thư mục, tên file: chỉ chữ, số, _, ., -.
SYSTEM_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


@dataclass(frozen=True, slots=True)
class BuildMosSetArgs:
    name: str
    run_id: str
    suite: str
    systems: tuple[str, ...] | None
    sentences: int
    items_per_session: int
    main: bool
    min_raters: int | None
    target_raters: int | None
    seed: int
    dry_run: bool


@dataclass(frozen=True, slots=True)
class BuiltMosSet:
    set_id: str
    set_dir: Path
    items: int
    systems: tuple[str, ...]
    sentences: int


@dataclass(slots=True)
class _Sentence:
    """Một câu của suite cùng audio của từng hệ thống tìm được trong run."""

    item_id: str
    text_vi: str
    reference: Path
    src_job_id: str | None = None
    src_seg_idx: int | None = None
    audio: dict[str, Path] = field(default_factory=dict)
    video: dict[str, Path] = field(default_factory=dict)


# ---- Đọc đầu vào ----
def _inside(base: Path, rel: str, what: str) -> Path:
    """Đường dẫn tương đối nằm trong base (không cho thoát ra ngoài bằng ..)."""
    candidate = (base / rel).resolve()
    if rel.startswith(("/", "\\")) or not candidate.is_relative_to(base.resolve()):
        raise ValueError(f"{what} {rel!r} nằm ngoài {base}")
    return candidate


def _read_manifest(suite_dir: Path) -> dict[str, _Sentence]:
    path = suite_dir / MANIFEST_FILE
    if not path.is_file():
        raise ValueError(f"Không có {path}")
    sentences: dict[str, _Sentence] = {}
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            raise ValueError(f"{path}:{number} không phải JSON") from None
        if not isinstance(entry, dict):
            raise ValueError(f"{path}:{number} phải là object")
        item_id = str(entry.get("item_id") or entry.get("id") or "").strip()
        text_vi = str(entry.get("text_vi") or entry.get("text") or "").strip()
        ref_rel = entry.get("ref_audio") or entry.get("reference")
        if not item_id or not text_vi or not ref_rel:
            raise ValueError(f"{path}:{number} cần item_id, text_vi và ref_audio")
        sentence = _Sentence(
            item_id=item_id, text_vi=text_vi, reference=_inside(suite_dir, str(ref_rel), "ref_audio")
        )
        human = entry.get("human_ref")
        if human:
            human_path = _inside(suite_dir, str(human), "human_ref")
            if human_path.is_file():
                sentence.audio[HUMAN_REF_SYSTEM] = human_path
        video = entry.get("video")
        if video and HUMAN_REF_SYSTEM in sentence.audio:
            video_path = _inside(suite_dir, str(video), "video")
            if video_path.is_file():
                sentence.video[HUMAN_REF_SYSTEM] = video_path
        sentences[item_id] = sentence
    return sentences


def _read_candidates(run_dir: Path, sentences: dict[str, _Sentence]) -> None:
    path = run_dir / CANDIDATES_FILE
    if not path.is_file():
        raise ValueError(f"Không có {path} (chạy dubcore.bench report --mos-candidates trước)")
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = {"item_id", "system_key"} - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path} thiếu cột {', '.join(sorted(missing))}")
        for row in reader:
            item_id = (row.get("item_id") or "").strip()
            system = (row.get("system_key") or "").strip()
            sentence = sentences.get(item_id)
            if not item_id or not system or sentence is None or system == HUMAN_REF_SYSTEM:
                continue
            if not SYSTEM_KEY_RE.fullmatch(system) or not SYSTEM_KEY_RE.fullmatch(item_id):
                continue
            audio = run_dir / "audio" / system / f"{item_id}.wav"
            if not audio.is_file():
                continue
            sentence.audio[system] = audio
            if (row.get("text_vi") or "").strip() and not sentence.text_vi:
                sentence.text_vi = row["text_vi"].strip()
            video = (row.get("video") or "").strip()
            if video:
                video_path = _inside(run_dir, video, "video")
                if video_path.is_file():
                    sentence.video[system] = video_path
            src_job = (row.get("src_job_id") or "").strip()
            src_idx = (row.get("src_seg_idx") or "").strip()
            if src_job and src_idx.isdigit():
                sentence.src_job_id = src_job
                sentence.src_seg_idx = int(src_idx)


def plan(args: BuildMosSetArgs) -> tuple[list[str], list[_Sentence]]:
    """Kiểm đầu vào và chọn câu: trả (hệ thống, câu đã chọn). Lỗi là ValueError tiếng Việt."""
    if not args.name:
        raise ValueError("--name không được để trống")
    if args.items_per_session != args.sentences:
        raise ValueError(
            "--items-per-session phải bằng --sentences "
            "(mỗi phiên nghe mỗi câu đúng một lần, hình vuông Latin)"
        )
    run_dir = storage.bench_run_dir(args.run_id)
    if not run_dir.is_dir():
        raise ValueError(f"Không có run {args.run_id} ở {run_dir}")
    suite_dir = storage.bench_suite_dir(args.suite)
    if not suite_dir.is_dir():
        raise ValueError(f"Không có bộ test {args.suite} ở {suite_dir}")
    sentences = _read_manifest(suite_dir)
    _read_candidates(run_dir, sentences)

    available = ordered_systems(system for sentence in sentences.values() for system in sentence.audio)
    if args.systems is not None:
        unknown = [system for system in args.systems if system not in available]
        if unknown:
            raise ValueError(f"Không có audio của hệ thống: {', '.join(unknown)}")
        systems = ordered_systems(args.systems)
    else:
        systems = available
    if not systems:
        raise ValueError("Không tìm thấy hệ thống nào có audio")
    if args.items_per_session % len(systems) != 0:
        raise ValueError(
            f"Số hệ thống ({len(systems)}) phải chia hết --items-per-session ({args.items_per_session})"
        )
    complete = [
        sentence
        for _, sentence in sorted(sentences.items())
        if all(system in sentence.audio for system in systems) and sentence.reference.is_file()
    ]
    if len(complete) < args.sentences:
        raise ValueError(
            f"Chỉ có {len(complete)} câu đủ audio của mọi hệ thống và mẫu tham chiếu, cần {args.sentences}"
        )
    chosen = sorted(random.Random(args.seed).sample(complete, args.sentences), key=lambda s: s.item_id)
    return systems, chosen


# ---- Chuẩn hoá độ to ----
def _ffmpeg(cmd: list[str]) -> None:
    binary = shutil.which("ffmpeg")
    if binary is None:
        raise ValueError("Không tìm thấy ffmpeg")
    try:
        result = subprocess.run(
            [binary, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *cmd],
            capture_output=True,
            timeout=FFMPEG_FILE_TIMEOUT_SEC,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise ValueError("ffmpeg chạy quá lâu") from None
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip().splitlines()[-1:] or [""]
        raise ValueError(f"ffmpeg lỗi: {detail[0]}")


def normalize_audio(src: Path, dst: Path, lufs: float = DEFAULT_LOUDNESS_LUFS) -> None:
    """WAV mono 24 kHz, độ to tích hợp lufs (loudnorm một lượt), ghi .part rồi os.replace."""
    part = storage.part_path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        _ffmpeg(
            [
                "-i",
                str(src),
                "-vn",
                "-af",
                f"loudnorm=I={lufs:g}:TP=-1.5:LRA=11",
                "-ac",
                "1",
                "-ar",
                str(OUTPUT_SAMPLE_RATE),
                "-c:a",
                "pcm_s16le",
                "-f",
                "wav",
                str(part),
            ]
        )
        part.replace(dst)
    finally:
        part.unlink(missing_ok=True)


def normalize_video(src: Path, dst: Path, lufs: float = DEFAULT_LOUDNESS_LUFS) -> None:
    """Giữ nguyên hình, chuẩn hoá tiếng về lufs (AAC), mp4 faststart."""
    part = storage.part_path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        _ffmpeg(
            [
                "-i",
                str(src),
                "-map",
                "0:v:0",
                "-map",
                "0:a:0",
                "-c:v",
                "copy",
                "-af",
                f"loudnorm=I={lufs:g}:TP=-1.5:LRA=11",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-ar",
                "48000",
                "-movflags",
                "+faststart",
                "-f",
                "mp4",
                str(part),
            ]
        )
        part.replace(dst)
    finally:
        part.unlink(missing_ok=True)


# ---- Dựng bộ ----
def build_mos_set(args: BuildMosSetArgs) -> BuiltMosSet:
    """Dựng bộ theo mô tả ở đầu module. dry_run: chỉ kiểm đầu vào và in kế hoạch, không ghi file hay CSDL.
    Lỗi đầu vào (thiếu run, thiếu audio của hệ thống, số hệ thống không chia hết) là ValueError với câu tiếng
    Việt; file đã chép bị xoá khi transaction lỗi."""
    systems, chosen = plan(args)
    total = len(systems) * len(chosen)
    if args.dry_run:
        for sentence in chosen:
            print(f"{sentence.item_id}: {sentence.text_vi}")
        return BuiltMosSet(
            set_id="(dry-run)",
            set_dir=storage.eval_dir() / "mos",
            items=total,
            systems=tuple(systems),
            sentences=len(chosen),
        )

    set_dir: Path | None = None
    try:
        with session_scope() as db:
            set_id = unique_id(db, MosSet)
            set_dir = storage.mos_set_dir(set_id)
            set_dir.mkdir(parents=True, exist_ok=False)
            if args.main:
                # Chỉ một bộ chính cho báo cáo.
                db.execute(update(MosSet).where(MosSet.main.is_(True)).values(main=False))
            db.add(
                MosSet(
                    id=set_id,
                    name=args.name,
                    status=MosSetStatus.OPEN.value,
                    main=args.main,
                    min_respondents=args.min_raters,
                    target_respondents=args.target_raters,
                    criteria=[criterion.model_dump(mode="json") for criterion in DEFAULT_MOS_CRITERIA],
                    created_at=utcnow(),
                )
            )
            db.flush()
            pairs = [(sentence, system) for sentence in chosen for system in systems]
            random.Random(args.seed + 1).shuffle(pairs)
            for sentence, system in pairs:
                item_id = unique_id(db, MosItem)
                audio_path = storage.mos_item_audio_path(set_id, item_id)
                reference_path = storage.mos_item_reference_path(set_id, item_id)
                normalize_audio(sentence.audio[system], audio_path)
                normalize_audio(sentence.reference, reference_path)
                video_rel: str | None = None
                video_src = sentence.video.get(system)
                if video_src is not None:
                    video_path = storage.mos_item_video_path(set_id, item_id)
                    normalize_video(video_src, video_path)
                    video_rel = storage.rel_to_data(video_path)
                db.add(
                    MosItem(
                        id=item_id,
                        set_id=set_id,
                        system=system,
                        audio_path=storage.rel_to_data(audio_path),
                        reference_path=storage.rel_to_data(reference_path),
                        video_path=video_rel,
                        text_vi=sentence.text_vi,
                        src_job_id=sentence.src_job_id,
                        src_seg_idx=sentence.src_seg_idx,
                    )
                )
                db.flush()
    except BaseException:
        if set_dir is not None:
            shutil.rmtree(set_dir, ignore_errors=True)
        raise
    return BuiltMosSet(
        set_id=set_id, set_dir=set_dir, items=total, systems=tuple(systems), sentences=len(chosen)
    )


def parse_args(argv: list[str] | None = None) -> BuildMosSetArgs:
    parser = argparse.ArgumentParser(
        prog="python -m app.eval.build_mos_set", description="Tạo bộ khảo sát MOS từ kết quả dubcore.bench."
    )
    parser.add_argument("--name", required=True, help="Tên bộ, ví dụ “Bộ chính v1”")
    parser.add_argument("--run", dest="run_id", required=True, help="run_id trong /data/eval/runs/")
    parser.add_argument("--suite", required=True, help="Bộ test chứa human_ref, ví dụ mos_v1")
    parser.add_argument(
        "--systems", help="Danh sách khoá hệ thống, cách nhau bằng dấu phẩy (mặc định: tất cả)"
    )
    parser.add_argument("--sentences", type=int, default=30)
    parser.add_argument("--items-per-session", type=int, default=30)
    parser.add_argument("--main", action="store_true", help="Đánh dấu bộ chính dùng cho báo cáo")
    parser.add_argument("--min-raters", type=int, default=DEFAULT_MIN_RATERS)
    parser.add_argument("--target-raters", type=int, default=DEFAULT_TARGET_RATERS)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--dry-run", action="store_true")
    ns = parser.parse_args(argv)
    systems = tuple(s.strip() for s in ns.systems.split(",") if s.strip()) if ns.systems else None
    if ns.sentences < 1 or ns.items_per_session < 1:
        parser.error("--sentences và --items-per-session phải lớn hơn 0")
    return BuildMosSetArgs(
        name=ns.name.strip(),
        run_id=ns.run_id,
        suite=ns.suite,
        systems=systems,
        sentences=ns.sentences,
        items_per_session=ns.items_per_session,
        main=ns.main,
        min_raters=ns.min_raters,
        target_raters=ns.target_raters,
        seed=ns.seed,
        dry_run=ns.dry_run,
    )


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        built = build_mos_set(args)
    except ValueError as exc:
        raise ScriptError(str(exc)) from None
    if args.dry_run:
        print(
            f"Kế hoạch (chưa ghi gì): {built.sentences} câu × {len(built.systems)} hệ thống "
            f"= {built.items} bài"
        )
        print(f"Hệ thống: {', '.join(built.systems)}")
        return 0
    print(f"Đã tạo {built.set_id}: {built.sentences} câu × {len(built.systems)} hệ thống = {built.items} bài")
    print(f"Link khảo sát: /eval/{built.set_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(run(main))
