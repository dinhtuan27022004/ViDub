"""Router internal: chế độ zip theo lô cho Colab/Kaggle (Giao diện nội bộ, ADR 0644).

Gắn dưới /internal (không có /api/v1), AdminUser (thường gọi bằng X-API-Key):
- GET /internal/jobs/{job_id}/bundle: zip thư mục job để chạy các khâu GPU ở notebook;
- POST /internal/jobs/{job_id}/results: nhận zip kết quả, nhập vào CSDL rồi gọi orchestrator.
Ở chế độ này tác vụ lẻ không chạy được. Logic ở app.worker.batch.
"""

from __future__ import annotations

import contextlib
import os
import tempfile
import time
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Request, Response, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.auth.deps import AdminUser
from app.core import storage
from app.db.session import DbSession
from app.errors import ApiError
from app.ids import IdPrefix, is_valid_id
from app.schemas.common import error_responses
from app.schemas.internal import MIME_ZIP, BatchResultsResponse
from app.schemas.voices import file_responses
from app.settings import get_settings
from app.worker import batch

UPLOAD_CHUNK = 1024 * 1024
# Zip bundle tạm còn sót (client ngắt giữa chừng nên tác vụ nền không xoá được) bị dọn ở lần tải sau.
BUNDLE_TTL_SEC = 6 * 3600


def _job_id_or_404(job_id: str) -> str:
    if not is_valid_id(job_id, IdPrefix.JOB):
        raise ApiError("JOB_NOT_FOUND")
    return job_id


def _unlink(path: Path) -> None:
    path.unlink(missing_ok=True)


def bundles_dir() -> Path:
    """Thư mục zip bundle tạm: /data/jobs/.bundles/ (không phải thư mục job vì tên không đúng dạng id)."""
    return storage.jobs_dir() / ".bundles"


def prune_stale_bundles(directory: Path, max_age_sec: float = BUNDLE_TTL_SEC) -> int:
    """Xoá zip bundle tạm cũ hơn max_age_sec; trả số file đã xoá."""
    cutoff = time.time() - max_age_sec
    removed = 0
    for path in directory.glob("job_*"):
        with contextlib.suppress(OSError):
            if path.is_file() and path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
    return removed


router = APIRouter(tags=["internal"])


@router.get(
    "/jobs/{job_id}/bundle",
    response_class=Response,
    summary="Tải zip thư mục job (job.json, audio/, stems/, refs/, voices/) để chạy khâu GPU theo lô",
    responses={**file_responses(MIME_ZIP, partial=False), **error_responses(401, 403, 404, 409)},
)
def get_bundle(job_id: str, request: Request, admin: AdminUser, db: DbSession) -> Response:
    """Job của mọi người dùng; không có: 404 JOB_NOT_FOUND; job đã lưu trữ: 409 JOB_ARCHIVED. Xuất CSDL ra
    job.json (có options.tts.adapter, options.translation.adapter, ma trận xưng hô đã duyệt) rồi nén job.json,
    audio/, stems/, refs/ và voices/{voice_id}.wav của giọng được gán (paths.voices_dir của job.json trỏ về
    voices/). Không chép input/ (chỉ khâu CPU dùng) và output/. Content-Type application/zip,
    Content-Disposition: attachment; filename="{job_id}.zip" (app.worker.batch.build_bundle)."""
    _job_id_or_404(job_id)
    tmp_dir = bundles_dir()
    tmp_dir.mkdir(parents=True, exist_ok=True)
    prune_stale_bundles(tmp_dir)
    fd, raw_path = tempfile.mkstemp(prefix=f"{job_id}-", suffix=".zip", dir=tmp_dir)
    os.close(fd)
    out_path = Path(raw_path)
    try:
        batch.build_bundle(db, job_id, out_path)
    except BaseException:
        out_path.unlink(missing_ok=True)
        raise
    db.commit()
    return FileResponse(
        out_path,
        media_type=MIME_ZIP,
        filename=f"{job_id}.zip",
        background=BackgroundTask(_unlink, out_path),
    )


@router.post(
    "/jobs/{job_id}/results",
    response_model=BatchResultsResponse,
    summary="Nhận zip kết quả từ notebook, nhập job.json vào CSDL, đặt các khâu đã chạy là done",
    responses=error_responses(400, 401, 403, 404, 409, 413, 415, 507),
)
def post_results(
    job_id: str,
    admin: AdminUser,
    db: DbSession,
    file: Annotated[UploadFile, File(description="Zip gồm job.json cùng stems/, refs/, tts/ mới")],
) -> BatchResultsResponse:
    """Không có job: 404 JOB_NOT_FOUND; job không running hoặc GPU_MODE khác batch: 409 JOB_BUSY; không phải
    zip: 415 UNSUPPORTED_MEDIA_TYPE; zip quá MAX_UPLOAD_MB: 413 FILE_TOO_LARGE; đĩa: 507 DISK_FULL. job.json
    sai job.schema.json, đường dẫn trong zip ra ngoài stems/, refs/, tts/ hoặc khác job id:
    400 VALIDATION_ERROR.
    Giải nén vào thư mục tạm cạnh job rồi os.replace từng thư mục, nhập segments, speakers, ma trận, tts vào
    CSDL như runner nhập sau mỗi khâu, đặt các khâu GPU có kết quả là done (stage.completed), rồi gọi
    orchestrator.advance_job (app.worker.batch.import_results)."""
    _job_id_or_404(job_id)
    batch.check_results_allowed(db, job_id)
    storage.require_free_disk()
    limit = get_settings().max_upload_bytes
    root = storage.job_dir(job_id)
    root.mkdir(parents=True, exist_ok=True)
    fd, raw_path = tempfile.mkstemp(prefix=".results-", suffix=".zip", dir=root)
    tmp_path = Path(raw_path)
    try:
        with open(fd, "wb") as handle:
            file.file.seek(0)
            size = 0
            while chunk := file.file.read(UPLOAD_CHUNK):
                size += len(chunk)
                if size > limit:
                    raise ApiError("FILE_TOO_LARGE", details={"max_mb": get_settings().MAX_UPLOAD_MB})
                handle.write(chunk)
        result = batch.import_results(db, job_id, tmp_path)
    finally:
        tmp_path.unlink(missing_ok=True)
    return BatchResultsResponse(
        job_id=result.job_id,
        imported_stages=[stage.value for stage in result.imported_stages],
        status=result.status,  # type: ignore[arg-type]
        next_stage=result.next_stage.value if result.next_stage is not None else None,
    )
