"""Tạo bản xem trước 480p cho job có từ trước khi khâu extract và mix tự ghi (bổ sung cho trình phát web).

    python -m app.core.previews --owner tuannd@pthub.vn         # mọi job của một người dùng
    python -m app.core.previews --job job_gcp8t53w --job job_bg8abmjc
    python -m app.core.previews --all [--force] [--dry-run]

Mỗi job có hình: input/source_preview.mp4 từ video gốc (tiếng gốc) và output/r{n}/preview.mp4 từ dubbed.mp4
của mọi lượt còn dòng outputs video (tiếng Việt), cùng thông số với pipeline (dubcore.core.preview: H.264
480p, CRF 28, trần 900 kbps, AAC 96 kbps, +faststart). File đã có thì giữ, trừ khi --force. Sau đó nhập vào
CSDL bằng jobfile_sync.sync_previews (dòng outputs kind preview, media_info.audio.source_preview), commit theo
từng job.
Bỏ qua job đang chạy (queued, running) để không giẫm lên khâu extract hay mix đang ghi.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from sqlalchemy import select

from app.core import jobfile_sync as sync
from app.core import storage
from app.core.enums import ACTIVE_JOB_STATUSES, OutputKind
from app.db.models import Job, Output, User
from app.db.session import session_scope


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.core.previews",
        description="Tạo bản xem trước 480p (source_preview, preview) cho job cũ và nhập vào CSDL.",
    )
    who = parser.add_mutually_exclusive_group(required=True)
    who.add_argument("--job", action="append", default=[], help="ID job (lặp lại được)")
    who.add_argument("--owner", help="Email người dùng: mọi job của người đó")
    who.add_argument("--all", action="store_true", help="Mọi job")
    parser.add_argument("--force", action="store_true", help="Tạo lại cả khi file đã có")
    parser.add_argument("--dry-run", action="store_true", help="Chỉ in việc sẽ làm")
    return parser


def _job_ids(args: argparse.Namespace) -> list[str]:
    with session_scope() as db:
        query = select(Job.id).order_by(Job.created_at)
        if args.job:
            query = query.where(Job.id.in_(args.job))
        elif args.owner:
            owner = db.scalar(select(User.id).where(User.email == str(args.owner).strip().lower()))
            if owner is None:
                raise SystemExit(f"Không có người dùng {args.owner}")
            query = query.where(Job.owner_id == owner)
        ids = list(db.scalars(query).all())
    missing = sorted(set(args.job) - set(ids))
    if missing:
        print(f"Không có job: {', '.join(missing)}", file=sys.stderr)
    return ids


def _render(src: Path, out: Path, total_s: float | None, *, force: bool, dry_run: bool) -> str:
    """Tạo out từ src nếu cần; trả dòng mô tả cho log."""
    from dubcore.core.preview import render_preview

    if out.is_file() and not force:
        return f"{out.name}: đã có ({out.stat().st_size / 1e6:.1f} MB)"
    if not src.is_file():
        return f"{out.name}: thiếu {src.name}, bỏ qua"
    if dry_run:
        return f"{out.name}: sẽ tạo từ {src.name} ({src.stat().st_size / 1e6:.1f} MB)"
    started = time.monotonic()
    render_preview(src, out, total_s=total_s)
    took = time.monotonic() - started
    return (
        f"{out.name}: {src.stat().st_size / 1e6:.1f} MB -> {out.stat().st_size / 1e6:.1f} MB "
        f"trong {took:.1f} giây"
    )


def backfill_job(job_id: str, *, force: bool = False, dry_run: bool = False) -> list[str]:
    """Tạo bản xem trước còn thiếu của một job rồi nhập vào CSDL; trả các dòng log."""
    with session_scope() as db:
        job = db.get(Job, job_id)
        if job is None:
            return [f"{job_id}: không còn"]
        if job.status in ACTIVE_JOB_STATUSES:
            return [f"{job_id}: đang {job.status}, bỏ qua"]
        has_video, duration, ext = bool(job.has_video), job.duration, job.input_ext
        videos = [
            (row.run_no, row.path)
            for row in db.scalars(
                select(Output).where(Output.job_id == job_id, Output.kind == OutputKind.VIDEO.value)
            ).all()
        ]
    lines: list[str] = []
    if not has_video:
        lines.append("không có hình: không cần bản xem trước")
    else:
        lines.append(
            _render(
                storage.input_source_path(job_id, ext),
                storage.source_preview_path(job_id),
                duration,
                force=force,
                dry_run=dry_run,
            )
        )
        for run_no, rel in sorted(videos):
            try:
                video = storage.resolve_in_job(job_id, rel)
            except ValueError:
                lines.append(f"r{run_no}: đường dẫn {rel} sai, bỏ qua")
                continue
            line = _render(
                video, storage.output_preview_path(job_id, run_no), duration, force=force, dry_run=dry_run
            )
            lines.append(f"r{run_no}/{line}")
    if not dry_run:
        with session_scope() as db:
            job = db.get(Job, job_id)
            if job is not None:
                result = sync.sync_previews(db, job)
                lines.append(
                    f"CSDL: preview các lượt {result['preview_runs'] or '-'}, "
                    f"source_preview {'có' if result['source_preview'] else 'không'}"
                )
    return [f"{job_id}: {line}" for line in lines]


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    ids = _job_ids(args)
    failed = 0
    for job_id in ids:
        try:
            for line in backfill_job(job_id, force=args.force, dry_run=args.dry_run):
                print(line, flush=True)
        except Exception as exc:  # một job lỗi không chặn các job khác
            failed += 1
            print(f"{job_id}: lỗi {type(exc).__name__}: {str(exc)[:300]}", file=sys.stderr, flush=True)
    print(f"Xong {len(ids) - failed}/{len(ids)} job.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
