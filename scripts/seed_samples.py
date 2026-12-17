"""Dựng dữ liệu demo cho ngày bảo vệ (F46; Thiết kế hệ thống: Triển khai, dòng "Ngày bảo vệ").

Script dựng, trong một CSDL mới (chưa có tài khoản nào ngoài tài khoản hệ thống):

1. Tài khoản quản trị quantri@example.com (mã TOTP 6 số bắt buộc; in mã QR và secret ở cuối).
2. Minh Anh (minhanh@example.com, usr_4k8m2q7x): 12 credit, 9 video đúng nghiệm thu F30, F46, F53,
   F61, F72, F77:
   - Phim mẫu 02, Phim mẫu 03: job mẫu (is_sample, "Ví dụ có sẵn", miễn phí, không xoá được), dựng từ
     $DUB_DATA_DIR/samples/<sample_id>/ (source.mp4 + sample.json), job_id = demo_job_id; Phim mẫu 03
     tiếng Trung nhiều nhân vật, ma trận xưng hô đã duyệt;
   - Phim mẫu 01 (job_4n8w2c5r, 5:12): 3 lượt r1, r2, r3, mỗi lượt 6 credit (cộng 18); máy GPU dùng 3
     adapter TTS khác nhau để nghe so sánh; GET /jobs/{id}/metrics?run_no=2 có số đo của r2;
   - Clip tiếng Anh 02 (đã xong), Clip tiếng Anh 03 (đang xử lý ở asr), Phỏng vấn tiếng Anh (chờ thông
     tin nhân vật), Trailer mới (gặp sự cố ở tts, đã hoàn 5 credit), hai video đã huỷ (đã hoàn);
   - sổ credit: 40 đã nạp (10 tặng + Gói Dùng thử) - 23 đã dùng - 5 đang giữ = 12.
3. Dữ liệu khu quản trị (F65, F67): 248 người dùng (31 người mới tuần này), 42 video hôm nay, 3.120
   credit đã dùng tháng này, doanh thu tháng 8.640.000đ từ 60 đơn thành công trong 66 giao dịch (3 thất
   bại, 1 đang chờ, 2 đã hoàn tiền), 2 video gặp sự cố trong 24 giờ, hàng chờ 1 đang chạy, 3 xếp hàng,
   3 chờ thông tin nhân vật, 4 chờ duyệt phụ đề; hai tài khoản bị khoá, một lần điều chỉnh credit.
4. Chạy `python -m app.billing.reconcile --check` và in số liệu Tổng quan để đối chiếu.

Mọi thay đổi credit đi qua CreditService và BillingService (grant_signup, quote, hold, settle_for_job,
create_order/confirm_order, refund, adjust) với "thời gian lùi": đồng hồ app.core.timeutil được đặt về
thời điểm của từng sự kiện, và cột created_at/updated_at mặc định phía CSDL được điền từ cùng đồng hồ.
Video của Minh Anh chạy pipeline thật (`python -m dubcore.run <khâu>` trong venv của adapter, theo
--profile) và nhập kết quả bằng app.core.jobfile_sync như runner; trạng thái job ghi thẳng (không đẩy
Celery, không phát sự kiện SSE cho dữ liệu lịch sử). Video của người dùng khác chỉ là dòng CSDL (trừ 3
video xếp hàng có file đầu vào để worker chạy được). Mốc thời gian tính lùi từ hôm nay (giờ Việt Nam):
docs/adr/0961-du-lieu-seed-va-moc-thoi-gian.md.

Chạy (máy dev; CSDL theo DATABASE_URL, MIGRATION_DATABASE_URL; dữ liệu ở $DUB_DATA_DIR):
    source scripts/dev-env.sh && cd server
    python ../scripts/seed_samples.py                    # profile $DUB_PROFILE (dev: adapter mock)
    python ../scripts/seed_samples.py --reset-db --yes   # xoá sạch schema, alembic upgrade head trước
    python ../scripts/seed_samples.py --profile gpu12    # máy demo: model thật, 3 adapter TTS
Trong Docker: `make seed-docker` (chạy trong container api).
"""

from __future__ import annotations

# ruff: noqa: E402  (import app.* sau khi thêm server/ vào sys.path)
import argparse
import contextlib
import fcntl
import json
import os
import random
import secrets
import shutil
import subprocess
import sys
import time
import unicodedata
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SERVER_DIR = ROOT / "server"
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from sqlalchemy import event, func, select, text
from sqlalchemy.orm import Session

from app.admin.audit import audit
from app.admin.users import lock_account
from app.auth import totp
from app.auth.passwords import hash_password
from app.billing import service as billing
from app.billing.providers import get_provider
from app.core import jobfile_sync as sync
from app.core import storage
from app.core.enums import (
    STAGE_ORDER,
    AuditAction,
    BillingKind,
    JobStatus,
    MatrixStatus,
    OrderMethod,
    StageName,
    StageStatus,
    TaskAction,
    UserRole,
    UserStatus,
    weighted_progress,
)
from app.core.job_options import default_options, pipeline_config
from app.core.orchestrator import create_job_record
from app.core.timeutil import VN_TZ, set_clock, utcnow, vn_month_start_utc, vn_week_start_utc
from app.credits import service as credits
from app.db.models import Base, CreditPack, Job, JobAddressMatrix, JobStage, Segment, User
from app.db.session import _AFTER_COMMIT_KEY, SessionLocal
from app.errors import stage_error_payload
from app.ids import SYSTEM_USER_ID
from app.settings import get_settings

# --------------------------------------------------------------------------------------------- hằng số
ADMIN_EMAIL = "quantri@example.com"
ADMIN_NAME = "Quản trị viên"
MINH_ID = "usr_4k8m2q7x"
MINH_EMAIL = "minhanh@example.com"
MINH_NAME = "Minh Anh"
MINH_PASSWORD = "matkhau-cua-minh-anh"  # mật khẩu ví dụ của Hợp đồng API (POST /auth/register)

PACK_TRIAL = "Gói Dùng thử"
PACK_POPULAR = "Gói Phổ biến"
PACK_LARGE = "Gói Lớn"

# Số liệu Tổng quan quản trị (F65, F67; ví dụ GET /admin/stats).
USERS_TOTAL = 248
USERS_NEW_THIS_WEEK = 31
JOBS_TODAY = 42
CREDITS_USED_THIS_MONTH = 3120
TRIAL_SUCCEEDED_THIS_MONTH = 45
POPULAR_SUCCEEDED_THIS_MONTH = 15
FAILED_ORDERS_THIS_MONTH = 3
QUEUED_OTHERS = 3
AWAITING_SPEAKERS_OTHERS = 2  # cộng Phỏng vấn tiếng Anh của Minh Anh = 3
AWAITING_REVIEW_OTHERS = 4
COMPLETED_OTHERS_TODAY = (
    JOBS_TODAY - 2 - QUEUED_OTHERS - AWAITING_SPEAKERS_OTHERS - AWAITING_REVIEW_OTHERS - 1
)
PREVIOUS_DAYS = 30  # số ngày trước tháng này có dữ liệu dùng credit (biểu đồ 30 ngày)

STAGES: tuple[StageName, ...] = tuple(STAGE_ORDER)
GPU_LOCK = ROOT / ".cache" / "gpu.lock"

FAMILY = [
    "Nguyễn",
    "Trần",
    "Lê",
    "Phạm",
    "Hoàng",
    "Huỳnh",
    "Phan",
    "Vũ",
    "Võ",
    "Đặng",
    "Bùi",
    "Đỗ",
    "Hồ",
    "Ngô",
    "Dương",
    "Lý",
    "Đinh",
    "Mai",
    "Trịnh",
    "Lâm",
]
MIDDLE = [
    "Văn",
    "Thị",
    "Minh",
    "Thu",
    "Quốc",
    "Hoàng",
    "Ngọc",
    "Thanh",
    "Đức",
    "Gia",
    "Bảo",
    "Khánh",
    "Anh",
    "Hữu",
    "Phương",
    "Tuấn",
    "Hải",
    "Diệu",
]
GIVEN = [
    "An",
    "Bình",
    "Châu",
    "Dũng",
    "Giang",
    "Hà",
    "Hải",
    "Hạnh",
    "Hiếu",
    "Hoa",
    "Hùng",
    "Huy",
    "Khoa",
    "Lan",
    "Linh",
    "Long",
    "Mai",
    "My",
    "Nam",
    "Ngân",
    "Nhung",
    "Phong",
    "Phúc",
    "Quân",
    "Quyên",
    "Sơn",
    "Tâm",
    "Thảo",
    "Thắng",
    "Trang",
    "Trí",
    "Tú",
    "Tùng",
    "Uyên",
    "Việt",
    "Vy",
    "Yến",
]
TITLES = [
    "phong_su_bien",
    "bai_hoc_so_3",
    "vlog_da_lat",
    "phim_ngan_tet",
    "hoi_thao_ai",
    "review_dien_thoai",
    "huong_dan_nau_an",
    "trailer_phim_moi",
    "bai_giang_vat_ly",
    "phong_van_ceo",
    "tin_tuc_sang",
    "du_lich_nhat_ban",
    "clip_hai",
    "ban_tin_the_thao",
    "khoa_hoc_tieng_anh",
    "phim_tai_lieu",
    "talkshow_cuoi_tuan",
    "gioi_thieu_san_pham",
    "hoat_hinh_thieu_nhi",
    "podcast_kinh_te",
]
FIXED_PEOPLE = ("Trần Quốc Bảo", "Nguyễn Hoàng Nam", "Lê Thu Hà")
LOCK_REASONS = ["Kiểm tra giao dịch bất thường", "Người dùng yêu cầu tạm khoá tài khoản"]


class SeedError(RuntimeError):
    """Lỗi dừng seed (thông điệp tiếng Việt cho người chạy)."""


# ----------------------------------------------------------------------------------------- đồng hồ lùi
class SeedClock:
    """Đồng hồ giả cho app.core.timeutil: mọi utcnow() trong CreditService, BillingService... trả `now`."""

    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now


CLOCK = SeedClock()


def _fill_timestamps(_mapper: Any, _connection: Any, target: Any) -> None:
    """created_at/updated_at mặc định phía CSDL (now()) không lùi được: điền từ đồng hồ seed khi còn trống."""
    for name in ("created_at", "updated_at"):
        if hasattr(type(target), name) and getattr(target, name, None) is None:
            setattr(target, name, utcnow())


def _touch_updated(_mapper: Any, _connection: Any, target: Any) -> None:
    if hasattr(type(target), "updated_at"):
        target.updated_at = utcnow()


def install_backdating() -> None:
    set_clock(CLOCK)
    event.listen(Base, "before_insert", _fill_timestamps, propagate=True)
    event.listen(Base, "before_update", _touch_updated, propagate=True)


@contextlib.contextmanager
def at(moment: datetime) -> Iterator[None]:
    previous = CLOCK.now
    CLOCK.now = moment
    try:
        yield
    finally:
        CLOCK.now = previous


def commit(db: Session) -> None:
    """Commit mà không chạy hành động sau commit (SSE, Celery): dữ liệu lịch sử không phát sự kiện."""
    db.info.pop(_AFTER_COMMIT_KEY, None)
    db.commit()


# --------------------------------------------------------------------------------------- mốc thời gian
@dataclass(frozen=True, slots=True)
class Anchor:
    """Hôm nay theo giờ Việt Nam và các mốc dẫn xuất; các ví dụ của kế hoạch lấy hôm nay là 10/10/2026."""

    now: datetime
    today: date
    month_start: datetime
    week_start: datetime

    @classmethod
    def from_now(cls, now: datetime) -> Anchor:
        today = now.astimezone(VN_TZ).date()
        return cls(
            now=now, today=today, month_start=vn_month_start_utc(today), week_start=vn_week_start_utc(today)
        )

    def day_utc(self, days_ago: int, hh: int, mm: int, ss: int = 0) -> datetime:
        """Ngày (hôm nay - days_ago) theo giờ Việt Nam, giờ hh:mm:ss UTC (ví dụ của kế hoạch ghi theo UTC)."""
        day = self.today - timedelta(days=days_ago)
        moment = datetime(day.year, day.month, day.day, hh, mm, ss, tzinfo=UTC)
        return min(moment, self.now - timedelta(minutes=1))

    def vn_day_start(self, day: date) -> datetime:
        return datetime(day.year, day.month, day.day, tzinfo=VN_TZ).astimezone(UTC)

    def in_month(self, moment: datetime) -> bool:
        return moment >= self.month_start


# --------------------------------------------------------------------------------------- pipeline thật
@dataclass
class PipelineContext:
    profile: str
    cfg: dict[str, Any]
    cfg_path: Path
    gpu_min_free_mb: int
    log: Callable[[str], None]


def _venv_of(ctx: PipelineContext, name: str, options: dict[str, Any]) -> str:
    from dubcore.core import registry

    cmd = registry.stage_command(ctx.cfg, name, Path("/tmp"), ctx.profile, job_options=options)
    return Path(cmd[0]).parent.parent.name


@contextlib.contextmanager
def gpu_guard(ctx: PipelineContext, venv: str) -> Iterator[None]:
    """Profile GPU và venv khác core: kiểm GPU còn trống đủ rồi giữ khoá .cache/gpu.lock (GPU dùng chung)."""
    if not ctx.profile.startswith("gpu") or venv == "core":
        yield
        return
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        ).stdout.split()
        free = int(out[0]) if out else 0
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise SeedError(f"Không đọc được GPU bằng nvidia-smi: {exc}") from None
    if free < ctx.gpu_min_free_mb:
        raise SeedError(f"GPU chỉ còn {free} MiB trống (< {ctx.gpu_min_free_mb}); chạy lại khi GPU rảnh.")
    GPU_LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(GPU_LOCK, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def run_dubcore(ctx: PipelineContext, job: Job, name: str) -> tuple[str, float]:
    """Chạy `python -m dubcore.run <name>` trong venv của adapter như runner; trả (adapter, giây)."""
    from dubcore.core import registry

    job_dir = storage.job_dir(job.id)
    cmd = registry.stage_command(ctx.cfg, name, job_dir, ctx.profile, job_options=job.options)
    if not Path(cmd[0]).is_file():
        raise SeedError(f"Chưa dựng venv cho {name}: {cmd[0]} (scripts/build_envs.sh)")
    venv = Path(cmd[0]).parent.parent.name
    env = {**os.environ, "DUB_PROFILE": ctx.profile, "DUB_CONFIG": str(ctx.cfg_path)}
    stage_names = {stage.value for stage in STAGES}
    log_path = (
        storage.stage_log_path(job.id, name)
        if name in stage_names
        else storage.logs_dir(job.id) / f"{name}.log"
    )
    log_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    with gpu_guard(ctx, venv), open(log_path, "ab") as err:
        proc = subprocess.run(cmd, check=False, stdout=subprocess.PIPE, stderr=err, cwd=job_dir, env=env)
    elapsed = round(time.monotonic() - started, 2)
    if proc.returncode != 0:
        last = (proc.stdout.decode("utf-8", "replace").strip().splitlines() or [""])[-1]
        raise SeedError(f"{job.id}: {name} lỗi (mã {proc.returncode}): {last[:400]}; log {log_path}")
    try:
        adapter = registry.resolve_stage(ctx.cfg, name, ctx.profile, 0, None, job.options)["adapter"]
    except Exception:  # noqa: BLE001 - tác vụ lẻ không có khối stage riêng
        adapter = None
    ctx.log(f"    {name:<16} {venv:<8} {elapsed:6.1f} s")
    return str(adapter or ""), elapsed


def stage_rows(db: Session, job_id: str) -> dict[StageName, JobStage]:
    rows = db.scalars(select(JobStage).where(JobStage.job_id == job_id)).all()
    return {StageName(row.stage): row for row in rows}


def refresh_progress(db: Session, job: Job) -> None:
    rows = stage_rows(db, job.id)
    job.progress = weighted_progress({s: (StageStatus(r.status), r.progress) for s, r in rows.items()})


def run_stage(db: Session, ctx: PipelineContext, job: Job, stage: StageName) -> None:
    """Một khâu như runner: xuất job.json, chạy tiến trình con, nhập kết quả, ghi job_stages."""
    row = stage_rows(db, job.id)[stage]
    job.status = JobStatus.RUNNING.value
    job.current_stage = stage.value
    row.status = StageStatus.RUNNING.value
    row.started_at = utcnow()
    row.attempt = (row.attempt or 0) + 1
    row.profile = ctx.profile
    sync.export_job_json(db, job.id, stage)
    commit(db)
    adapter, elapsed = run_dubcore(ctx, job, stage.value)
    sync.import_job_json(db, job.id, stage)
    row.status = StageStatus.DONE.value
    row.progress = 1.0
    row.adapter = adapter or None
    row.elapsed_sec = elapsed
    row.finished_at = utcnow()
    row.error = None
    refresh_progress(db, job)
    commit(db)


def suggest_and_approve_matrix(db: Session, ctx: PipelineContext, job: Job) -> None:
    """Như trang Thông tin nhân vật và Ma trận xưng hô: chạy address_suggest rồi duyệt nguyên gợi ý."""
    if db.get(JobAddressMatrix, job.id) is None:
        db.add(
            JobAddressMatrix(
                job_id=job.id, status=MatrixStatus.SUGGESTING.value, version=1, self_terms={}, cells=[]
            )
        )
        db.flush()
    sync.export_job_json(db, job.id, TaskAction.ADDRESS_SUGGEST, force=True)
    commit(db)
    run_dubcore(ctx, job, "address_suggest")
    idxs = list(db.scalars(select(Segment.idx).where(Segment.job_id == job.id)))
    sync.import_task_results(db, job.id, TaskAction.ADDRESS_SUGGEST, idxs)
    matrix = db.get(JobAddressMatrix, job.id)
    assert matrix is not None
    matrix.approved_version = matrix.version
    matrix.approved_at = utcnow()
    job.data_version = (job.data_version or 0) + 1
    commit(db)


def run_pipeline(db: Session, ctx: PipelineContext, job: Job, until: StageName | None = None) -> None:
    """Chạy các khâu còn pending theo thứ tự tới hết (hoặc tới và gồm `until`); tự duyệt ma trận xưng hô
    trước translate."""
    for stage in STAGES:
        row = stage_rows(db, job.id)[stage]
        if row.status in (StageStatus.DONE.value, StageStatus.SKIPPED.value):
            if until is not None and stage == until:
                return
            continue
        if stage == StageName.TRANSLATE:
            matrix = db.get(JobAddressMatrix, job.id)
            if matrix is None or not matrix.is_approved:
                suggest_and_approve_matrix(db, ctx, job)
        run_stage(db, ctx, job, stage)
        if until is not None and stage == until:
            return


# ----------------------------------------------------------------------------------------------- media
def ffprobe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    ).stdout.strip()
    return float(out)


def make_clip(source: Path, dest: Path, duration: float) -> None:
    """Video đầu vào dài đúng `duration` giây: chép nguyên khi khớp, ngược lại lặp và cắt bằng ffmpeg."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    if abs(ffprobe_duration(source) - duration) < 0.5:
        shutil.copyfile(source, part)
    else:
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-y",
                "-v",
                "error",
                "-stream_loop",
                "-1",
                "-i",
                str(source),
                "-t",
                f"{duration:.2f}",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "26",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-movflags",
                "+faststart",
                "-f",
                "mp4",
                str(part),
            ],
            check=True,
            timeout=600,
        )
    os.replace(part, dest)


@dataclass(frozen=True, slots=True)
class Sample:
    sample_id: str
    title: str
    source_lang: str
    duration: float
    demo_job_id: str
    source: Path


def load_samples() -> dict[str, Sample]:
    found: dict[str, Sample] = {}
    base = storage.samples_dir()
    for meta in sorted(base.glob("*/sample.json")):
        data = json.loads(meta.read_text(encoding="utf-8"))
        source = meta.parent / "source.mp4"
        if not source.is_file():
            continue
        found[meta.parent.name] = Sample(
            sample_id=meta.parent.name,
            title=str(data["title"]),
            source_lang=str(data["source_lang"]),
            duration=float(data["duration"]),
            demo_job_id=str(data["demo_job_id"]),
            source=source,
        )
    return found


# ------------------------------------------------------------------------------------------- tài khoản
def ascii_slug(text_: str) -> str:
    text_ = text_.replace("Đ", "D").replace("đ", "d")
    norm = unicodedata.normalize("NFKD", text_).encode("ascii", "ignore").decode()
    return ".".join(part.lower() for part in norm.split())


def create_account(
    db: Session,
    *,
    user_id: str | None,
    email: str,
    name: str,
    password_hash: str,
    role: UserRole,
    totp_secret: str | None = None,
) -> User:
    """Như python -m app.users.create, rồi tặng credit đăng ký qua CreditService (tài khoản user)."""
    user = User(
        id=user_id or _unique(db, User),
        email=email,
        display_name=name,
        password_hash=password_hash,
        role=role.value,
        status=UserStatus.ACTIVE.value,
        balance=0,
        session_version=1,
        email_verified_at=utcnow(),
        totp_secret_enc=totp.encrypt_secret(totp_secret) if totp_secret else None,
    )
    db.add(user)
    db.flush()
    if role == UserRole.USER:
        credits.grant_signup(db, user.id)
    return user


def _unique(db: Session, model: type[Any]) -> str:
    from app.db.session import unique_id

    return unique_id(db, model)


# ------------------------------------------------------------------------------------------------- job
def job_options(source_lang: str, tts_adapter: str | None = None) -> dict[str, Any]:
    options = default_options()
    options["source_lang"] = source_lang
    if tts_adapter:
        options["tts"]["adapter"] = tts_adapter
    return options


def tts_voice_key(options: dict[str, Any]) -> str:
    tts = options["tts"]
    return credits.voice_key(str(tts["adapter"]), int(tts["duration_mode"]))


def new_job(
    db: Session,
    *,
    owner: User,
    title: str,
    filename: str,
    duration: float,
    source_lang: str,
    job_id: str | None = None,
    media: Path | None = None,
    is_sample: bool = False,
    sample_id: str | None = None,
    tts_adapter: str | None = None,
    charge: bool = True,
) -> Job:
    """Như POST /jobs: (file đầu vào), báo giá, tạo job + 7 khâu, giữ credit, ghi job.json ban đầu."""
    job_id = job_id or _unique(db, Job)
    options = job_options(source_lang, tts_adapter)
    size = 0
    media_info: dict[str, Any] = {}
    has_video = True
    if media is not None:
        storage.ensure_job_dirs(job_id)
        dest = storage.input_source_path(job_id, "mp4")
        make_clip(media, dest, duration)
        from app.routers.jobs import probe_upload

        probed = probe_upload(dest)
        duration, has_video, media_info = (probed.duration, probed.has_video, {"probe": probed.info})
        size = dest.stat().st_size
    exempt = not charge
    quote = None
    if not exempt:
        quote = credits.quote(db, None, None, tts_voice_key(options), duration=duration)
    job = create_job_record(
        db,
        job_id=job_id,
        owner=owner,
        title=title,
        input_filename=filename,
        input_ext="mp4",
        size_bytes=size,
        duration=duration,
        has_video=has_video,
        media_info=media_info,
        options=options,
        billing_kind=BillingKind.EXEMPT if exempt else BillingKind(quote.kind if quote else "dub"),
        sample_id=sample_id,
        is_sample=is_sample,
    )
    if quote is not None and quote.credits > 0:
        credits.hold(db, user_id=owner.id, job=job, quote=quote)
    if media is not None:
        sync.export_job_json(db, job_id, None, force=True)
    return job


def finish_job(
    db: Session,
    job: Job,
    status: JobStatus,
    *,
    error_code: str | None = None,
    failed_stage: StageName | None = None,
) -> None:
    """Đặt trạng thái cuối như orchestrator và chốt khoản giữ trong cùng transaction."""
    now = utcnow()
    job.current_stage = None
    job.finished_at = now
    if job.started_at is None and status != JobStatus.CANCELLED:
        job.started_at = now
    if status == JobStatus.COMPLETED:
        job.progress = 1.0
        job.outputs_stale = False
        credits.settle_for_job(db, job, "completed")
    elif status == JobStatus.FAILED:
        assert error_code is not None
        assert failed_stage is not None
        job.error = stage_error_payload(error_code, details={"stage": failed_stage.value})
        row = stage_rows(db, job.id)[failed_stage]
        row.status = StageStatus.FAILED.value
        row.error = job.error
        row.finished_at = now
        credits.settle_for_job(db, job, "failed")
    elif status == JobStatus.CANCELLED:
        job.cancel_requested = True
        credits.settle_for_job(db, job, "cancelled")
    job.status = status.value


def mark_stages(
    db: Session,
    job: Job,
    done_until: StageName | None,
    *,
    profile: str,
    cfg: dict[str, Any],
    running: StageName | None = None,
) -> None:
    """Dòng job_stages cho job không chạy pipeline thật: done tới `done_until`, `running` đang chạy."""
    from dubcore.core import registry

    rows = stage_rows(db, job.id)
    rnd = random.Random(job.id)
    reached = done_until is None
    for stage in STAGES:
        row = rows[stage]
        if not reached:
            row.status = StageStatus.DONE.value
            row.progress = 1.0
            row.profile = profile
            try:
                row.adapter = registry.resolve_stage(cfg, stage.value, profile, 0, None, job.options)[
                    "adapter"
                ]
            except Exception:  # noqa: BLE001
                row.adapter = None
            row.started_at = utcnow()
            row.finished_at = utcnow()
            row.elapsed_sec = round(rnd.uniform(2, 90), 1)
            row.attempt = 1
            if stage == done_until:
                reached = True
        elif stage == running:
            row.status = StageStatus.RUNNING.value
            row.progress = 0.35
            row.started_at = utcnow()
            row.heartbeat_at = utcnow()
            row.attempt = 1
    refresh_progress(db, job)


# -------------------------------------------------------------------------------------------- kế hoạch
@dataclass(order=True)
class Ev:
    """Một sự kiện trong dòng thời gian; chạy theo thứ tự `at`."""

    at: datetime
    seq: int
    kind: str = field(compare=False)
    data: dict[str, Any] = field(compare=False, default_factory=dict)


@dataclass
class FakeUser:
    user_id: str
    name: str
    email: str
    created_at: datetime
    balance: int = 0
    frozen_until: datetime | None = None  # đơn sắp hoàn tiền: không tiêu credit trước lúc hoàn
    locked_at: datetime | None = None


class Planner:
    """Lập dòng thời gian cho người dùng khác Minh Anh, tự bảo đảm số dư không âm (mô phỏng CreditService)."""

    def __init__(
        self, anchor: Anchor, rng: random.Random, minh_month_credits: int, minh_trial_in_month: bool
    ):
        self.anchor = anchor
        self.rng = rng
        self.events: list[Ev] = []
        self._seq = 0
        self.users: list[FakeUser] = []
        self.minh_month_credits = minh_month_credits
        self.minh_trial_in_month = minh_trial_in_month
        self.extra_orders = 0

    def add(self, moment: datetime, kind: str, **data: Any) -> Ev:
        self._seq += 1
        ev = Ev(moment, self._seq, kind, data)
        self.events.append(ev)
        return ev

    # ---- người dùng ----
    def plan_users(self) -> None:
        a, rng = self.anchor, self.rng
        names: set[str] = {MINH_NAME}
        emails: set[str] = {MINH_EMAIL, ADMIN_EMAIL}

        def person(fixed: str | None = None) -> tuple[str, str]:
            while True:
                name = fixed or f"{rng.choice(FAMILY)} {rng.choice(MIDDLE)} {rng.choice(GIVEN)}"
                if name in names and fixed is None:
                    continue
                names.add(name)
                base = ascii_slug(name)
                email = f"{base}@example.com"
                n = 1
                while email in emails:
                    n += 1
                    email = f"{base}{n}@example.com"
                emails.add(email)
                return name, email

        week_window_start = max(a.week_start, a.now - timedelta(days=7)) + timedelta(minutes=1)
        old_end = a.week_start - timedelta(hours=1)
        old_start = a.now - timedelta(days=150)
        others = USERS_TOTAL - 1  # trừ Minh Anh
        fixed_old = list(FIXED_PEOPLE)
        for i in range(others):
            fixed = fixed_old[i] if i < len(fixed_old) else None
            name, email = person(fixed)
            if i >= others - USERS_NEW_THIS_WEEK:
                span = max((a.now - timedelta(minutes=5) - week_window_start).total_seconds(), 60.0)
                created = week_window_start + timedelta(seconds=rng.uniform(0, span))
            else:
                created = old_start + timedelta(seconds=rng.uniform(0, (old_end - old_start).total_seconds()))
            fu = FakeUser(user_id="", name=name, email=email, created_at=created)
            self.users.append(fu)
            self.add(created, "user", user=fu)

    def _by_name(self, name: str) -> FakeUser:
        return next(u for u in self.users if u.name == name)

    # ---- đơn mua ----
    def plan_orders(self) -> None:
        a, rng = self.anchor, self.rng
        bao, nam, ha = (self._by_name(n) for n in ("Trần Quốc Bảo", "Nguyễn Hoàng Nam", "Lê Thu Hà"))
        recent_cut = a.now - timedelta(hours=4)
        month_span = (recent_cut - a.month_start).total_seconds()

        def month_time(user: FakeUser) -> datetime:
            start = max(a.month_start, user.created_at + timedelta(minutes=10))
            if start >= recent_cut:
                start = user.created_at + timedelta(minutes=10)
            return start + timedelta(seconds=rng.uniform(0, max((recent_cut - start).total_seconds(), 60.0)))

        def eligible(t_from: datetime) -> list[FakeUser]:
            return [u for u in self.users if u.created_at < t_from and u.name not in FIXED_PEOPLE]

        trials = TRIAL_SUCCEEDED_THIS_MONTH - (1 if self.minh_trial_in_month else 0)
        buyers = eligible(a.now - timedelta(days=1))
        if month_span <= 0:
            raise SeedError("Hôm nay quá sát đầu tháng để dựng số liệu tháng; chạy với --now muộn hơn.")
        for _ in range(trials - 1):  # một đơn Dùng thử thành công cuối cùng thuộc Lê Thu Hà (trước đơn chờ)
            u = rng.choice(buyers)
            self.add(month_time(u), "order", user=u, pack=PACK_TRIAL, outcome="succeeded")
        self.add(a.now - timedelta(hours=6), "order", user=ha, pack=PACK_TRIAL, outcome="succeeded")
        for _ in range(POPULAR_SUCCEEDED_THIS_MONTH - 1):
            u = rng.choice(buyers)
            self.add(month_time(u), "order", user=u, pack=PACK_POPULAR, outcome="succeeded")
        for _ in range(FAILED_ORDERS_THIS_MONTH):
            u = rng.choice(buyers)
            self.add(
                month_time(u), "order", user=u, pack=rng.choice([PACK_TRIAL, PACK_POPULAR]), outcome="failed"
            )
        # Đơn hoàn tiền: mua rồi quản trị viên hoàn trong ngày; người mua không tiêu credit trước lúc hoàn.
        refund_trial_user = rng.choice(buyers)
        t = month_time(refund_trial_user)
        self.add(
            t,
            "order",
            user=refund_trial_user,
            pack=PACK_TRIAL,
            outcome="succeeded",
            refund_at=t + timedelta(hours=1),
        )
        refund_trial_user.frozen_until = t + timedelta(hours=1, minutes=1)
        t_nam = a.now - timedelta(hours=3)
        self.add(
            t_nam,
            "order",
            user=nam,
            pack=PACK_LARGE,
            outcome="succeeded",
            refund_at=a.now - timedelta(hours=2),
            order_id="ord_9b3d5f7h",
        )
        # Ba đơn mới nhất của Tổng quan: đơn chờ của Lê Thu Hà, Gói Phổ biến của Trần Quốc Bảo,
        # Gói Lớn đã hoàn.
        self.add(
            a.now - timedelta(hours=1),
            "order",
            user=bao,
            pack=PACK_POPULAR,
            outcome="succeeded",
            order_id="ord_7n2q4s6v",
        )
        self.add(
            a.now - timedelta(minutes=2),
            "order",
            user=ha,
            pack=PACK_TRIAL,
            outcome="pending",
            order_id="ord_5h8j2k4m",
        )

    # ---- video ----
    def _daily_targets(self) -> dict[date, int]:
        """Credit đã chốt mỗi ngày; các ngày trong tháng cộng đúng CREDITS_USED_THIS_MONTH trừ phần của
        Minh Anh."""
        a, rng = self.anchor, self.rng
        targets: dict[date, int] = {}
        first = a.month_start.astimezone(VN_TZ).date()
        for back in range(PREVIOUS_DAYS, 0, -1):
            day = first - timedelta(days=back)
            targets[day] = int(rng.uniform(150, 280))
        month_days = [first + timedelta(days=i) for i in range((a.today - first).days + 1)]
        total = CREDITS_USED_THIS_MONTH - self.minh_month_credits
        weights = [1.0 + 0.04 * i + rng.uniform(-0.15, 0.15) for i in range(len(month_days))]
        if len(month_days) > 1:
            weights[-1] *= 0.5  # hôm nay mới qua một phần ngày
        # Hôm nay có đúng COMPLETED_OTHERS_TODAY video đã xong (1..10 credit mỗi video): giữ phần hôm nay
        # trong khoảng đó, phần còn lại chia cho các ngày trước trong tháng.
        today_cap = (COMPLETED_OTHERS_TODAY, COMPLETED_OTHERS_TODAY * 6)
        if len(month_days) == 1:
            if not today_cap[0] <= total <= COMPLETED_OTHERS_TODAY * 10:
                raise SeedError(
                    "Hôm nay là ngày đầu tháng: không dựng được số liệu tháng; chạy với --now muộn hơn."
                )
            targets[month_days[0]] = total
            return targets
        scale = total / sum(weights)
        today_value = min(max(int(weights[-1] * scale), today_cap[0]), today_cap[1])
        rest = total - today_value
        earlier = weights[:-1]
        values = [max(0, int(w * rest / sum(earlier))) for w in earlier]
        values[-1] += rest - sum(values)
        for day, value in zip(month_days[:-1], values, strict=True):
            targets[day] = value
        targets[month_days[-1]] = today_value
        return targets

    def _split_credits(self, total: int, count: int | None = None) -> list[int]:
        """Chia `total` credit thành các video 1..10 credit (1 credit mỗi phút, tối đa 10 phút)."""
        rng = self.rng
        if count is not None:
            if count <= 0:
                return []
            base = [1] * count
            remaining = total - count
            if remaining < 0:
                raise SeedError("Không đủ credit cho số video hôm nay")
            while remaining > 0:
                i = rng.randrange(count)
                if base[i] < 10:
                    base[i] += 1
                    remaining -= 1
                elif all(b >= 10 for b in base):
                    raise SeedError("Số credit hôm nay vượt quá 10 credit mỗi video")
            return base
        parts: list[int] = []
        while total > 0:
            c = min(total, rng.choice([1, 2, 2, 3, 3, 4, 4, 5, 6, 7, 8, 9, 10]))
            parts.append(c)
            total -= c
        return parts

    def plan_jobs(self) -> None:
        a, rng = self.anchor, self.rng
        targets = self._daily_targets()
        today_start = a.vn_day_start(a.today)
        today_end = a.now - timedelta(minutes=3)
        for day, total in sorted(targets.items()):
            day_start = a.vn_day_start(day)
            if day == a.today:
                parts = self._split_credits(total, COMPLETED_OTHERS_TODAY)
            else:
                parts = self._split_credits(total)
            for c in parts:
                if day == a.today:
                    created = today_start + timedelta(
                        seconds=rng.uniform(0, max((today_end - today_start).total_seconds() - 600, 1))
                    )
                    finished = min(created + timedelta(minutes=rng.uniform(4, 9)), today_end)
                else:
                    created = day_start + timedelta(hours=rng.uniform(6.5, 22.5))
                    finished = created + timedelta(minutes=rng.uniform(5, 25))
                    finished = min(finished, day_start + timedelta(hours=23, minutes=59))
                self.add(created, "job", outcome="completed", credits=c, finished=finished, day=day)
        # Sự cố và huỷ trước đây (đã hoàn credit), không rơi vào 24 giờ qua.
        for back in range(2, 26, 3):
            created = a.vn_day_start(a.today - timedelta(days=back)) + timedelta(hours=rng.uniform(8, 20))
            self.add(
                created,
                "job",
                outcome="failed",
                credits=rng.randint(1, 6),
                finished=created + timedelta(minutes=12),
                error=rng.choice(
                    ["TTS_FAILED", "STAGE_TIMEOUT", "LANGUAGE_NOT_SUPPORTED", "GPU_OUT_OF_MEMORY"]
                ),
            )
        for back in (1, 4, 9, 15, 22):
            created = a.vn_day_start(a.today - timedelta(days=back)) + timedelta(hours=rng.uniform(8, 20))
            self.add(
                created,
                "job",
                outcome="cancelled",
                credits=rng.randint(1, 5),
                finished=created + timedelta(minutes=6),
            )
        # Hôm nay: 2 sự cố trong 24 giờ (thẻ "Sự cố cần xem"), 3 xếp hàng, 6 chờ duyệt, 1 đã huỷ.
        bao, ha = self._by_name("Trần Quốc Bảo"), self._by_name("Lê Thu Hà")
        span = max((today_end - today_start).total_seconds(), 600.0)

        def today_at(fraction: float) -> datetime:
            return today_start + timedelta(seconds=span * fraction)

        self.add(
            today_at(0.35),
            "job",
            outcome="failed",
            credits=2,
            finished=today_at(0.36),
            error="NO_SPEECH_DETECTED",
            user=ha,
            title="bai_hoc_so_3",
            job_id="job_2k4m6p8r",
        )
        self.add(
            today_at(0.55),
            "job",
            outcome="failed",
            credits=4,
            finished=today_at(0.57),
            error="GPU_OUT_OF_MEMORY",
            user=bao,
            title="phong_su_bien",
            job_id="job_9w3e5r7t",
        )
        self.add(today_at(0.6), "adjust", user=bao, amount=5, reason="Bù cho video gặp sự cố")
        for i in range(QUEUED_OTHERS):
            self.add(today_at(0.90 + 0.02 * i), "job", outcome="queued", credits=rng.randint(1, 2))
        for i in range(AWAITING_SPEAKERS_OTHERS):
            self.add(today_at(0.6 + 0.05 * i), "job", outcome="awaiting_speakers", credits=rng.randint(1, 4))
        for i in range(AWAITING_REVIEW_OTHERS):
            self.add(today_at(0.4 + 0.08 * i), "job", outcome="awaiting_review", credits=rng.randint(1, 4))
        self.add(
            today_at(0.2), "job", outcome="cancelled", credits=rng.randint(1, 3), finished=today_at(0.22)
        )

    def plan_locks(self) -> None:
        candidates = [u for u in self.users[len(FIXED_PEOPLE) : 80] if u.frozen_until is None]
        for user, reason in zip(self.rng.sample(candidates, 2), LOCK_REASONS, strict=True):
            moment = self.anchor.now - timedelta(days=self.rng.randint(2, 6))
            user.locked_at = moment
            self.add(moment, "lock", user=user, reason=reason)

    # ---- mô phỏng số dư, gán người làm video, thêm đơn tháng trước khi thiếu ----
    def assign(self) -> None:
        a, rng = self.anchor, self.rng
        pack_credits = {PACK_TRIAL: 30, PACK_POPULAR: 100, PACK_LARGE: 300}
        timeline: list[tuple[datetime, int, str, Ev]] = []
        for ev in self.events:
            timeline.append((ev.at, ev.seq, "start", ev))
            if ev.kind == "job" and ev.data["outcome"] in ("completed", "failed", "cancelled"):
                timeline.append((ev.data["finished"], ev.seq, "settle", ev))
            if ev.kind == "order" and ev.data.get("refund_at"):
                timeline.append((ev.data["refund_at"], ev.seq, "refund", ev))
        timeline.sort(key=lambda item: (item[0], item[1], item[2] != "start"))
        last_prev_month = a.month_start - timedelta(hours=2)
        for moment, _seq, phase, ev in timeline:
            if ev.kind == "user" and phase == "start":
                ev.data["user"].balance += 10
            elif ev.kind == "order":
                user = ev.data["user"]
                if phase == "start" and ev.data["outcome"] == "succeeded":
                    user.balance += pack_credits[ev.data["pack"]]
                elif phase == "refund":
                    user.balance -= pack_credits[ev.data["pack"]]
            elif ev.kind == "adjust":
                ev.data["user"].balance += ev.data["amount"]
            elif ev.kind == "job" and phase == "start":
                c = ev.data["credits"]
                user = ev.data.get("user")
                if user is None:
                    pool = [u for u in self.users if self._can_spend(u, moment, c)]
                    user = rng.choice(pool) if pool else self._fund(moment, c, last_prev_month)
                    ev.data["user"] = user
                elif user.balance < c:
                    raise SeedError(f"{user.name} không đủ credit cho video cố định lúc {moment}")
                user.balance -= c
            elif ev.kind == "job" and phase == "settle" and ev.data["outcome"] in ("failed", "cancelled"):
                ev.data["user"].balance += ev.data["credits"]

    def _can_spend(self, u: FakeUser, moment: datetime, c: int) -> bool:
        """Người được chọn làm video ngẫu nhiên: đủ credit, không bị khoá, không chờ hoàn đơn; ba người có
        video và đơn cố định của Tổng quan không tiêu ngẫu nhiên."""
        if u.name in FIXED_PEOPLE or u.created_at > moment - timedelta(minutes=30) or u.balance < c:
            return False
        if u.frozen_until is not None and moment < u.frozen_until:
            return False
        return u.locked_at is None or moment < u.locked_at

    def _fund(self, moment: datetime, c: int, last_prev_month: datetime) -> FakeUser:
        """Không ai đủ credit: thêm một đơn Gói Phổ biến cho một người cũ, đặt ở tháng trước (không ảnh hưởng
        số liệu tháng này), hoặc ngay trước video nếu video cũng ở tháng trước."""
        rng = self.rng
        when = min(moment - timedelta(minutes=20), last_prev_month)
        pool = [
            u
            for u in self.users
            if u.created_at < when - timedelta(minutes=10)
            and u.locked_at is None
            and u.name not in FIXED_PEOPLE
            and u.frozen_until is None
        ]
        if not pool:
            raise SeedError("Không tìm được người mua để đủ credit (thử --seed khác)")
        user = rng.choice(pool)
        self.add(when, "order", user=user, pack=PACK_POPULAR, outcome="succeeded")
        self.extra_orders += 1
        user.balance += 100
        if user.balance < c:
            raise SeedError("Gói Phổ biến không đủ cho một video")
        return user


# -------------------------------------------------------------------------------------------- Minh Anh
@dataclass
class MinhPlan:
    """Dòng thời gian cố định của Minh Anh (ví dụ của kế hoạch lấy hôm nay là 10/10/2026)."""

    anchor: Anchor
    events: list[tuple[datetime, str, dict[str, Any]]] = field(default_factory=list)

    def build(self) -> None:
        d = self.anchor.day_utc
        e = self.events
        e.append((d(9, 2, 14, 9), "signup", {}))
        e.append((d(9, 2, 40), "order", {"order_id": "ord_8c4v6b2n"}))
        e.append((d(9, 3, 0), "samples", {}))
        e.append(
            (
                d(9, 4, 0),
                "cancelled_running",
                {"title": "Video thử nghiệm", "duration": 80.0, "lang": "en", "cancel_at": d(9, 4, 20)},
            )
        )
        e.append(
            (
                d(8, 8, 0),
                "completed",
                {
                    "title": "Clip tiếng Anh 02",
                    "duration": 110.0,
                    "lang": "en",
                    "filename": "clip_tieng_anh_02.mp4",
                    "done_at": d(8, 8, 30),
                },
            )
        )
        e.append(
            (
                d(7, 9, 0),
                "deleted",
                {
                    "title": "Bài giảng ngắn",
                    "duration": 170.0,
                    "done_at": d(7, 9, 40),
                    "delete_at": d(6, 11, 0),
                },
            )
        )
        e.append(
            (
                d(6, 10, 0),
                "cancelled_queued",
                {"title": "Hội thảo trực tuyến", "duration": 200.0, "lang": "en", "cancel_at": d(6, 10, 30)},
            )
        )
        e.append((d(5, 6, 2), "phim01", {"runs": [d(5, 6, 40), d(3, 8, 0), d(2, 5, 0)]}))
        e.append(
            (
                d(4, 3, 5),
                "failed_tts",
                {
                    "title": "Trailer mới",
                    "duration": 270.0,
                    "lang": "en",
                    "job_id": "job_5r8t2w6y",
                    "filename": "trailer_moi.mp4",
                    "fail_at": d(4, 3, 50),
                },
            )
        )
        e.append(
            (
                d(4, 9, 20),
                "awaiting_speakers",
                {
                    "title": "Phỏng vấn tiếng Anh",
                    "duration": 146.0,
                    "lang": "en",
                    "job_id": "job_6p9r2t5v",
                    "filename": "phong_van_tieng_anh.mp4",
                    "ready_at": d(4, 9, 35),
                },
            )
        )
        e.append(
            (
                d(2, 7, 5),
                "running_asr",
                {
                    "title": "Clip tiếng Anh 03",
                    "duration": 95.0,
                    "lang": "en",
                    "job_id": "job_3t6w9y2b",
                    "filename": "clip_tieng_anh_03.mp4",
                },
            )
        )
        e.append((d(2, 14, 30, 12), "last_active", {}))

    def charges(self) -> list[tuple[datetime, int]]:
        """(lúc chốt, credit) của mọi khoản Minh Anh bị trừ."""
        d = self.anchor.day_utc
        return [(d(8, 8, 30), 2), (d(7, 9, 40), 3), (d(5, 6, 40), 6), (d(3, 8, 30), 6), (d(2, 5, 30), 6)]


# ---------------------------------------------------------------------------------------------- seeder
class Seeder:
    def __init__(self, args: argparse.Namespace, anchor: Anchor) -> None:
        self.args = args
        self.anchor = anchor
        self.rng = random.Random(args.seed)
        self.db: Session = SessionLocal()
        cfg_path = Path(get_settings().DUB_CONFIG)
        self.ctx = PipelineContext(
            profile=args.profile,
            cfg=pipeline_config(),
            cfg_path=cfg_path,
            gpu_min_free_mb=args.gpu_min_free_mb,
            log=self.log,
        )
        self.samples = load_samples()
        self.admin: User | None = None
        self.minh: User | None = None
        self.fake_hash = hash_password(secrets.token_urlsafe(24))
        self.admin_secret = totp.generate_secret()
        self.admin_password = args.admin_password or secrets.token_urlsafe(12)
        self.order_ids: dict[int, str] = {}

    def log(self, message: str) -> None:
        print(message, flush=True)

    # ---- kiểm trước ----
    def preflight(self) -> None:
        db = self.db
        try:
            db.execute(text("SELECT 1 FROM pricing_settings LIMIT 1")).first()
        except Exception as exc:  # noqa: BLE001
            raise SeedError(f"CSDL chưa có schema (alembic upgrade head): {exc}") from None
        db.rollback()
        others = db.scalar(select(func.count()).select_from(User).where(User.id != SYSTEM_USER_ID)) or 0
        if others:
            raise SeedError(
                f"CSDL đã có {others} tài khoản. Seed cần CSDL mới (sổ credit chỉ thêm dòng, không xoá "
                "được): chạy lại với --reset-db --yes để xoá sạch schema."
            )
        jobs = db.scalar(select(func.count()).select_from(Job)) or 0
        if jobs:
            raise SeedError(f"CSDL đã có {jobs} video; chạy lại với --reset-db --yes.")
        for sample_id in ("sample_zh_01", "sample_en_01"):
            if sample_id not in self.samples:
                raise SeedError(
                    f"Thiếu {storage.samples_dir() / sample_id}/source.mp4 và sample.json; dựng bằng "
                    "python dubcore/tests/fixtures/media/build_media.py --skip-fixtures"
                )
        pricing = credits.current_pricing(db)
        if pricing.credits_per_minute != 1 or pricing.signup_bonus != 10:
            raise SeedError(
                f"Cài đặt giá hiện hành {pricing.credits_per_minute} credit/phút, tặng "
                f"{pricing.signup_bonus}: số liệu nghiệm thu cần 1 credit/phút và tặng 10 credit."
            )
        for path in (storage.job_dir(j) for j in ("job_4n8w2c5r", "job_7k2m9qxa", "job_2h7k4m9p")):
            if path.exists():
                raise SeedError(f"{path} đã có; xoá thư mục job cũ (hoặc dùng --reset-db --yes).")

    # ---- chạy ----
    def run(self) -> None:
        db = self.db
        a = self.anchor
        with at(a.now - timedelta(days=200)):
            billing.seed_billing(db)
            commit(db)
        with at(a.now - timedelta(days=180)):
            self.admin = create_account(
                db,
                user_id=None,
                email=ADMIN_EMAIL,
                name=ADMIN_NAME,
                password_hash=hash_password(self.admin_password),
                role=UserRole.ADMIN,
                totp_secret=self.admin_secret,
            )
            commit(db)
        minh = MinhPlan(a)
        minh.build()
        month_credits = sum(c for t, c in minh.charges() if a.in_month(t))
        trial_in_month = a.in_month(minh.events[1][0])
        planner = Planner(a, self.rng, month_credits, trial_in_month)
        planner.plan_users()
        planner.plan_orders()
        planner.plan_jobs()
        planner.plan_locks()
        planner.assign()
        self.log(
            f"Kế hoạch: {len(planner.users)} người dùng khác, {len(planner.events)} sự kiện "
            f"(thêm {planner.extra_orders} đơn tháng trước để đủ credit)."
        )
        merged: list[tuple[datetime, int, Callable[[], None]]] = []
        for i, (moment, kind, data) in enumerate(minh.events):
            merged.append((moment, i, self._minh_step(kind, data, moment)))
        offset = len(merged)
        timeline: list[tuple[datetime, int, str, Ev]] = []
        for ev in planner.events:
            timeline.append((ev.at, ev.seq, "start", ev))
            if ev.kind == "job" and ev.data["outcome"] in ("completed", "failed", "cancelled"):
                timeline.append((ev.data["finished"], ev.seq, "settle", ev))
            if ev.kind == "order" and ev.data.get("refund_at"):
                timeline.append((ev.data["refund_at"], ev.seq, "refund", ev))
        for moment, seq, phase, ev in timeline:
            merged.append(
                (
                    moment,
                    offset + seq * 3 + (0 if phase == "start" else 1 if phase == "settle" else 2),
                    self._planned_step(phase, ev),
                )
            )
        merged.sort(key=lambda item: (item[0], item[1]))
        total = len(merged)
        for n, (moment, _order, step) in enumerate(merged, start=1):
            with at(moment):
                step()
            commit(db)
            if n % 500 == 0:
                self.log(f"  ... {n}/{total} sự kiện")
        self._check_planner(planner)

    # ---- bước của người dùng khác ----
    def _planned_step(self, phase: str, ev: Ev) -> Callable[[], None]:
        db = self.db

        def run() -> None:
            data = ev.data
            if ev.kind == "user":
                user = create_account(
                    db,
                    user_id=None,
                    email=data["user"].email,
                    name=data["user"].name,
                    password_hash=self.fake_hash,
                    role=UserRole.USER,
                )
                data["user"].user_id = user.id
                user.last_active_at = utcnow()
            elif ev.kind == "order" and phase == "start":
                self._order(data)
            elif ev.kind == "order" and phase == "refund":
                assert self.admin is not None
                billing.refund(db, data["db_order_id"], admin=self.admin, ip=None)
            elif ev.kind == "adjust":
                self._adjust(data)
            elif ev.kind == "lock":
                assert self.admin is not None
                lock_account(db, self.admin, data["user"].user_id, data["reason"], ip=None)
            elif ev.kind == "job" and phase == "start":
                self._other_job_start(data)
            elif ev.kind == "job" and phase == "settle":
                self._other_job_settle(data)

        return run

    def _order(self, data: dict[str, Any]) -> None:
        db = self.db
        user = db.get(User, data["user"].user_id)
        assert user is not None
        pack = db.scalars(select(CreditPack).where(CreditPack.name == data["pack"])).one()
        method = self.rng.choice(
            [OrderMethod.BANK_QR, OrderMethod.BANK_QR, OrderMethod.E_WALLET, OrderMethod.CARD]
        )
        created = billing.create_order(
            db, user, pack_id=pack.id, method=method, request_key=None, provider=get_provider()
        )
        order = created.order
        if data.get("order_id"):
            order.id = data["order_id"]
            db.flush()
        data["db_order_id"] = order.id
        if data["outcome"] in ("succeeded", "failed"):
            billing.confirm_order(db, order, data["outcome"], provider=get_provider())

    def _adjust(self, data: dict[str, Any]) -> None:
        db = self.db
        assert self.admin is not None
        user = db.get(User, data["user"].user_id)
        assert user is not None
        before = {"balance": user.balance}
        result = credits.adjust(
            db,
            user_id=user.id,
            admin_id=self.admin.id,
            amount=data["amount"],
            reason=data["reason"],
            idempotency_key=f"seed-{secrets.token_hex(8)}",
        )
        audit(
            db,
            self.admin,
            AuditAction.CREDIT_ADJUST,
            user,
            before,
            {"balance": result.balance},
            data["reason"],
            ledger_id=result.entry.id,
        )

    def _other_job_start(self, data: dict[str, Any]) -> None:
        db = self.db
        user = db.get(User, data["user"].user_id)
        assert user is not None
        outcome = data["outcome"]
        credits_ = int(data["credits"])
        duration = round((credits_ - 1) * 60 + self.rng.uniform(5, 58), 2)
        title = data.get("title") or f"{self.rng.choice(TITLES)}_{self.rng.randint(1, 99):02d}"
        lang = self.rng.choice(["en", "zh", "zh"])
        media = None
        if outcome == "queued":  # worker có thể chạy job này thật: cần file đầu vào
            duration = min(duration, 118.0)
            sample = self.samples["sample_en_01" if lang == "en" else "sample_zh_01"]
            media = sample.source
        job = new_job(
            db,
            owner=user,
            title=title,
            filename=f"{title}.mp4",
            duration=duration,
            source_lang=lang,
            job_id=data.get("job_id"),
            media=media,
        )
        data["job_id"] = job.id
        cfg, profile = self.ctx.cfg, self.ctx.profile
        if outcome == "queued":
            return
        job.started_at = utcnow()
        if outcome == "awaiting_speakers":
            mark_stages(db, job, StageName.DIARIZE, profile=profile, cfg=cfg)
            job.status = JobStatus.AWAITING_SPEAKERS.value
            job.progress = 0.45
        elif outcome == "awaiting_review":
            mark_stages(db, job, StageName.TRANSLATE, profile=profile, cfg=cfg)
            job.status = JobStatus.AWAITING_REVIEW.value
            job.progress = 0.60
            db.add(
                JobAddressMatrix(
                    job_id=job.id,
                    status=MatrixStatus.READY.value,
                    version=1,
                    self_terms={},
                    cells=[],
                    approved_version=1,
                    approved_at=utcnow(),
                )
            )
        else:
            job.status = JobStatus.RUNNING.value

    def _other_job_settle(self, data: dict[str, Any]) -> None:
        db = self.db
        job = db.get(Job, data["job_id"])
        assert job is not None
        cfg, profile = self.ctx.cfg, self.ctx.profile
        outcome = data["outcome"]
        if outcome == "completed":
            mark_stages(db, job, StageName.MIX, profile=profile, cfg=cfg)
            finish_job(db, job, JobStatus.COMPLETED)
        elif outcome == "failed":
            stage = {
                "NO_SPEECH_DETECTED": StageName.ASR,
                "LANGUAGE_NOT_SUPPORTED": StageName.ASR,
                "GPU_OUT_OF_MEMORY": StageName.TTS,
                "STAGE_TIMEOUT": StageName.TRANSLATE,
            }.get(data["error"], StageName.TTS)
            previous = STAGES[STAGES.index(stage) - 1]
            mark_stages(db, job, previous, profile=profile, cfg=cfg)
            finish_job(db, job, JobStatus.FAILED, error_code=data["error"], failed_stage=stage)
        else:
            mark_stages(db, job, StageName.EXTRACT, profile=profile, cfg=cfg)
            finish_job(db, job, JobStatus.CANCELLED)

    def _check_planner(self, planner: Planner) -> None:
        db = self.db
        wrong = []
        for u in planner.users:
            row = db.get(User, u.user_id)
            if row is None or row.balance != u.balance:
                wrong.append(f"{u.name}: CSDL {row.balance if row else None}, kế hoạch {u.balance}")
        if wrong:
            raise SeedError("Số dư lệch kế hoạch: " + "; ".join(wrong[:5]))

    # ---- bước của Minh Anh ----
    def _minh_step(self, kind: str, data: dict[str, Any], moment: datetime) -> Callable[[], None]:
        return lambda: self._minh(kind, data, moment)

    def _minh(self, kind: str, data: dict[str, Any], moment: datetime) -> None:
        db, ctx = self.db, self.ctx
        if kind == "signup":
            self.minh = create_account(
                db,
                user_id=MINH_ID,
                email=MINH_EMAIL,
                name=MINH_NAME,
                password_hash=hash_password(self.args.minhanh_password),
                role=UserRole.USER,
            )
            return
        minh = db.get(User, MINH_ID)
        assert minh is not None
        if kind == "order":
            self._order(
                {
                    "user": _Ref(MINH_ID),
                    "pack": PACK_TRIAL,
                    "outcome": "succeeded",
                    "order_id": data["order_id"],
                }
            )
        elif kind == "samples":
            self._sample_jobs(minh)
        elif kind == "last_active":
            minh.last_active_at = utcnow()
        elif kind == "deleted":
            job = new_job(
                db,
                owner=minh,
                title=data["title"],
                filename="bai_giang_ngan.mp4",
                duration=data["duration"],
                source_lang="en",
            )
            mark_stages(db, job, StageName.MIX, profile=ctx.profile, cfg=ctx.cfg)
            with at(data["done_at"]):
                finish_job(db, job, JobStatus.COMPLETED)
            commit(db)
            with at(data["delete_at"]):
                credits.settle_for_job(db, job, "deleted")
                db.delete(job)
        elif kind in ("cancelled_running", "cancelled_queued"):
            sample = self.samples["sample_en_01"]
            job = new_job(
                db,
                owner=minh,
                title=data["title"],
                filename=f"{ascii_slug(data['title'])}.mp4",
                duration=data["duration"],
                source_lang=data["lang"],
                media=sample.source,
            )
            commit(db)
            if kind == "cancelled_running":
                job.started_at = utcnow()
                run_pipeline(db, ctx, job, until=StageName.EXTRACT)
            with at(data["cancel_at"]):
                finish_job(db, job, JobStatus.CANCELLED)
        elif kind == "completed":
            job = self._real_job(minh, data)
            run_pipeline(db, ctx, job)
            with at(data["done_at"]):
                finish_job(db, job, JobStatus.COMPLETED)
        elif kind == "phim01":
            self._phim01(minh, data)
        elif kind == "failed_tts":
            job = self._real_job(minh, data)
            run_pipeline(db, ctx, job, until=StageName.TRANSLATE)
            with at(data["fail_at"]):
                row = stage_rows(db, job.id)[StageName.TTS]
                row.started_at = utcnow() - timedelta(minutes=6)
                row.attempt = 1
                row.profile = ctx.profile
                finish_job(db, job, JobStatus.FAILED, error_code="TTS_FAILED", failed_stage=StageName.TTS)
                job.error = stage_error_payload(
                    "TTS_FAILED", details={"stage": "tts", "adapter_code": "EMPTY_AUDIO"}
                )
                row.error = job.error
        elif kind == "awaiting_speakers":
            job = self._real_job(minh, data)
            run_pipeline(db, ctx, job, until=StageName.DIARIZE)
            with at(data["ready_at"]):
                job.status = JobStatus.AWAITING_SPEAKERS.value
                job.current_stage = None
                job.progress = 0.45
        elif kind == "running_asr":
            job = self._real_job(minh, data)
            run_pipeline(db, ctx, job, until=StageName.SEPARATE)
            row = stage_rows(db, job.id)[StageName.ASR]
            row.status = StageStatus.RUNNING.value
            row.started_at = utcnow()
            row.heartbeat_at = utcnow()
            row.progress = 0.4
            row.attempt = 1
            row.profile = ctx.profile
            job.status = JobStatus.RUNNING.value
            job.current_stage = StageName.ASR.value
            refresh_progress(db, job)

    def _real_job(
        self,
        minh: User,
        data: dict[str, Any],
        *,
        job_id: str | None = None,
        sample: Sample | None = None,
        tts_adapter: str | None = None,
    ) -> Job:
        db = self.db
        sample = sample or self.samples["sample_en_01" if data.get("lang", "en") == "en" else "sample_zh_01"]
        self.log(f"  {data['title']} ({data['duration']:.0f} s, profile {self.ctx.profile})")
        job = new_job(
            db,
            owner=minh,
            title=data["title"],
            filename=data.get("filename") or "video.mp4",
            duration=data["duration"],
            source_lang=data.get("lang", sample.source_lang),
            job_id=job_id or data.get("job_id"),
            media=sample.source,
            tts_adapter=tts_adapter,
        )
        job.started_at = utcnow()
        commit(db)
        return job

    def _sample_jobs(self, minh: User) -> None:
        """Job mẫu (is_sample, exempt): Phim mẫu 03 từ sample_zh_01, Phim mẫu 02 từ sample_en_01, cộng các
        mẫu khác có trong thư mục samples."""
        db = self.db
        titles = {"sample_zh_01": "Phim mẫu 03", "sample_en_01": "Phim mẫu 02"}
        for sample in self.samples.values():
            title = titles.get(sample.sample_id, sample.title)
            self.log(f"  {title} (mẫu {sample.sample_id}, profile {self.ctx.profile})")
            job = new_job(
                db,
                owner=minh,
                title=title,
                filename=f"{ascii_slug(title).replace('.', '_')}.mp4",
                duration=sample.duration,
                source_lang=sample.source_lang,
                job_id=sample.demo_job_id,
                media=sample.source,
                is_sample=True,
                sample_id=sample.sample_id,
                charge=False,
            )
            job.started_at = utcnow()
            commit(db)
            run_pipeline(db, self.ctx, job)
            finish_job(db, job, JobStatus.COMPLETED)
            commit(db)

    def _phim01(self, minh: User, data: dict[str, Any]) -> None:
        """Phim mẫu 01 (5:12, 6 credit mỗi lượt): r1, rồi hai lượt chạy lại từ translate với adapter TTS
        khác."""
        db, ctx = self.db, self.ctx
        adapters = self.run_adapters()
        info = {"title": "Phim mẫu 01", "duration": 312.48, "lang": "zh", "filename": "phim_mau_01.mp4"}
        job = self._real_job(
            minh, info, job_id="job_4n8w2c5r", sample=self.samples["sample_zh_01"], tts_adapter=adapters[0]
        )
        run_pipeline(db, ctx, job)
        with at(data["runs"][0]):
            finish_job(db, job, JobStatus.COMPLETED)
        commit(db)
        for run_index, (start, adapter) in enumerate(
            zip(data["runs"][1:], adapters[1:], strict=True), start=2
        ):
            with at(start):
                self.log(f"  Phim mẫu 01 lượt r{run_index}: chạy lại từ translate, TTS {adapter}")
                options = json.loads(json.dumps(job.options))
                options["tts"]["adapter"] = adapter
                options["tts"]["duration_mode"] = self.duration_mode_for(
                    adapter, int(options["tts"]["duration_mode"])
                )
                job.options = options
                job.run_no = run_index
                job.run_params = {"from_stage": "translate", "only_stale": False, "keep_manual_edits": True}
                job.error = None
                job.finished_at = None
                job.status = JobStatus.QUEUED.value
                rows = stage_rows(db, job.id)
                for stage in (StageName.TRANSLATE, StageName.TTS, StageName.MIX):
                    row = rows[stage]
                    row.status = StageStatus.PENDING.value
                    row.progress = 0.0
                    row.error = None
                refresh_progress(db, job)
                quote = credits.quote(db, job, StageName.TRANSLATE, tts_voice_key(options))
                job.billing_kind = quote.kind
                credits.hold(db, user_id=minh.id, job=job, quote=quote)
                job.data_version = (job.data_version or 0) + 1
                commit(db)
                run_pipeline(db, ctx, job)
            with at(start + timedelta(minutes=30)):
                finish_job(db, job, JobStatus.COMPLETED)
            commit(db)

    def run_adapters(self) -> list[str]:
        """Adapter TTS cho r1, r2, r3 của Phim mẫu 01: --run-adapters, hoặc 3 adapter khác nhau trên GPU, hoặc
        adapter mặc định cho cả ba khi profile không có GPU (dev: mock)."""
        if self.args.run_adapters:
            names = [n.strip() for n in self.args.run_adapters.split(",") if n.strip()]
            if len(names) != 3:
                raise SeedError("--run-adapters cần đúng 3 adapter, ví dụ indextts2_vi,f5tts_vi,vixtts")
            return names
        if self.ctx.profile.startswith("gpu"):
            return ["indextts2_vi", "f5tts_vi", "vixtts"]
        default = str(default_options()["tts"]["adapter"])
        return [default, default, default]

    def duration_mode_for(self, adapter: str, wanted: int) -> int:
        from dubcore.core import registry

        for item in registry.describe_stage(self.ctx.cfg, "tts", self.ctx.profile):
            if item.get("name") == adapter:
                modes = [int(m) for m in item.get("duration_modes") or []]
                if modes and wanted not in modes:
                    return max(modes)
        return wanted

    # ---- kết thúc ----
    def summary(self) -> int:
        db = self.db
        set_clock(None)
        from app.admin.users import stats

        tiles = stats(db, "14d").tiles
        minh = db.get(User, MINH_ID)
        assert minh is not None
        held = credits.held_credits(db, MINH_ID)
        counts = dict(
            db.execute(
                select(Job.status, func.count()).where(Job.owner_id == MINH_ID).group_by(Job.status)
            ).all()
        )
        db.rollback()
        rc = subprocess.run(
            [sys.executable, "-m", "app.billing.reconcile", "--check"], cwd=SERVER_DIR, check=False
        ).returncode
        self.log("")
        self.log("==== Dữ liệu demo đã dựng ====")
        self.log(
            f"Minh Anh  {MINH_EMAIL} / {self.args.minhanh_password}: số dư {minh.balance}, giữ tạm {held}, "
            f"{sum(counts.values())} video {dict(sorted(counts.items()))}"
        )
        self.log(
            f"Tổng quan: người dùng {tiles.users_total} (+{tiles.users_new_this_week} tuần này), "
            f"video hôm nay {tiles.jobs_today}, credit tháng này {tiles.credits_used_this_month}, doanh thu "
            f"{tiles.revenue_this_month_vnd:,}đ, sự cố 24 giờ {tiles.jobs_failed_24h}"
        )
        self.log(f"Quản trị  {ADMIN_EMAIL} / {self.admin_password}")
        from app.users._common import print_totp_setup

        print_totp_setup(ADMIN_EMAIL, self.admin_secret, show_qr=not self.args.no_qr)
        self.log(f"reconcile --check: {'khớp' if rc == 0 else 'CÓ SAI LỆCH'}")
        return rc


@dataclass(frozen=True, slots=True)
class _Ref:
    user_id: str


# ----------------------------------------------------------------------------------------------- reset
def reset_database(log: Callable[[str], None]) -> None:
    """Xoá sạch schema public (role chủ) rồi alembic upgrade head; xoá thư mục job của các job cũ."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine
    from sqlalchemy.pool import NullPool

    settings = get_settings()
    url = settings.MIGRATION_DATABASE_URL or settings.DATABASE_URL
    engine = create_engine(url, poolclass=NullPool)
    with engine.connect() as conn:
        try:
            old_jobs = [row[0] for row in conn.execute(text("SELECT id FROM jobs"))]
        except Exception:  # noqa: BLE001 - chưa có bảng
            conn.rollback()
            old_jobs = []
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    engine.dispose()
    for job_id in [*old_jobs, "job_4n8w2c5r", "job_7k2m9qxa", "job_2h7k4m9p"]:
        with contextlib.suppress(ValueError):
            storage.remove_job_dir(job_id)
    cfg = Config(str(SERVER_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(SERVER_DIR / "alembic"))
    command.upgrade(cfg, "head")
    log(f"Đã xoá schema và chạy alembic upgrade head; xoá {len(old_jobs)} thư mục job cũ.")


# ------------------------------------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python scripts/seed_samples.py",
        description="Dựng job mẫu, tài khoản demo (Minh Anh, quản trị) và dữ liệu khu quản trị (F46).",
    )
    parser.add_argument(
        "--profile",
        default=os.environ.get("DUB_PROFILE", "dev"),
        help="profile chạy pipeline cho video của Minh Anh (dev | cpu_debug | gpu12 | gpu24)",
    )
    parser.add_argument("--run-adapters", help="3 adapter TTS cho r1,r2,r3 của Phim mẫu 01")
    parser.add_argument("--now", help="thời điểm làm mốc, ISO 8601 (mặc định bây giờ)")
    parser.add_argument(
        "--seed", type=int, default=20261010, help="hạt giống ngẫu nhiên (dữ liệu lặp lại được)"
    )
    parser.add_argument("--minhanh-password", default=MINH_PASSWORD)
    parser.add_argument("--admin-password", help="mặc định sinh ngẫu nhiên và in ra")
    parser.add_argument("--gpu-min-free-mb", type=int, default=9000)
    parser.add_argument(
        "--reset-db", action="store_true", help="xoá sạch schema public rồi alembic upgrade head"
    )
    parser.add_argument("--yes", action="store_true", help="không hỏi lại khi --reset-db")
    parser.add_argument("--no-qr", action="store_true", help="không in mã QR (vẫn in secret TOTP)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    now = datetime.fromisoformat(args.now) if args.now else datetime.now(UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    if args.reset_db:
        if not args.yes:
            answer = input("Xoá TOÀN BỘ dữ liệu trong CSDL hiện tại rồi dựng lại? [y/N] ").strip().lower()
            if answer != "y":
                print("Đã huỷ.")
                return 1
        reset_database(print)
    anchor = Anchor.from_now(now.astimezone(UTC))
    install_backdating()
    CLOCK.now = anchor.now
    seeder = Seeder(args, anchor)
    try:
        seeder.preflight()
        started = time.monotonic()
        print(f"Seed mốc {anchor.now.isoformat()} (hôm nay {anchor.today}, profile {args.profile})")
        seeder.run()
        print(f"Xong phần dữ liệu sau {time.monotonic() - started:.0f} giây.")
        return seeder.summary()
    except SeedError as exc:
        seeder.db.rollback()
        print(f"LỖI: {exc}", file=sys.stderr)
        return 2
    finally:
        set_clock(None)
        seeder.db.close()


if __name__ == "__main__":
    raise SystemExit(main())
