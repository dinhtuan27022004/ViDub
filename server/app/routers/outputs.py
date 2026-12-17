"""Router outputs: Kết quả.

Endpoint: GET /jobs/{job_id}/outputs, GET /jobs/{job_id}/outputs/{kind} (CurrentUser, OwnedJob).

kind nhận chuỗi tuỳ ý ở đường dẫn: kind ngoài video, dubbed_audio, preview, vtt, vocals, background, source,
source_preview, thumbnail, job_json (kể cả srt, bundle) trả 404 INVALID_OUTPUT_KIND chứ không phải 400.

Bản xem trước cho trình phát web (H.264 480p, AAC 96 kbps, +faststart): preview là của video lồng tiếng
(output/r{n}/preview.mp4, dòng outputs kind preview do mix ghi), source_preview là của video gốc
(input/source_preview.mp4, khâu extract). Danh sách chỉ có mục khi file đã có; GET của job cũ chưa có bản xem
trước thì trả file đầy đủ (video cùng lượt, video gốc), Range như mọi kind. Nút tải về vẫn dùng video.

Tên tải về (Content-Disposition) suy từ title của job (docs/adr/0827): video `<title>_vi.mp4`, giọng Việt
`<title>_vi.wav` (bản cũ thêm hậu tố `_r<run_no>`), bản xem trước `<title>_vi_480p.mp4` và
`<title>_480p.mp4`, phụ đề `<title>_vi.vtt` (`_source.vtt`, `_song_ngu.vtt` với subtitle=source, both),
`<title>_vocals.wav`, `<title>_bgm.wav`, video gốc `<title>.<đuôi>`, ảnh `<title>.jpg`, `<title>.json`. File
trên đĩa giữ tên cố định (output/r2/dubbed.mp4...).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request, Response
from fastapi import Path as PathParam
from fastapi.responses import JSONResponse
from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.auth.deps import OwnedJob
from app.core import jobfile_sync as sync
from app.core import storage
from app.core.enums import ApiOutputKind, OutputKind
from app.core.job_views import output_base_name
from app.core.media import (
    MIME_JPEG,
    MIME_JSON,
    MIME_MP4,
    MIME_VTT,
    MIME_WAV,
    content_disposition,
    media_file_response,
)
from app.db.models import Job, Output, Segment
from app.db.session import DbSession
from app.errors import ApiError
from app.schemas.common import error_responses
from app.schemas.outputs import OutputItem, OutputList, SubtitleField

router = APIRouter(tags=["outputs"])

API_PREFIX = "/api/v1"
_BINARY = {"schema": {"type": "string", "format": "binary"}}
_FILE_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {
        "description": (
            "File theo kind, Content-Disposition đặt tên đẹp (ví dụ phim_mau_01_vi.mp4); video và audio có "
            "Accept-Ranges: bytes"
        ),
        "content": {
            "video/mp4": _BINARY,
            "audio/wav": _BINARY,
            "image/jpeg": _BINARY,
            "text/vtt": {"schema": {"type": "string"}},
            "application/json": {"schema": {"type": "object"}},
        },
    },
    206: {
        "description": "Một phần theo header Range (video và audio)",
        "content": {"video/mp4": _BINARY, "audio/wav": _BINARY},
    },
}
_SOURCE_MIME = {"mp4": MIME_MP4, "mkv": "video/x-matroska", "mov": "video/quicktime", "webm": "video/webm"}
_SUBTITLE_SUFFIX: dict[str, str] = {"vi": "_vi", "source": "_source", "both": "_song_ngu"}


def _mtime(path: Path) -> datetime | None:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)
    except OSError:
        return None


def _size(path: Path) -> int | None:
    try:
        return path.stat().st_size
    except OSError:
        return None


def _mix_outputs(db: Session, job: Job) -> list[tuple[Output, Path]]:
    """Dòng outputs (video, dubbed_audio, preview) còn file trên đĩa, run_no mới nhất trước."""
    rows = db.scalars(
        select(Output).where(Output.job_id == job.id).order_by(Output.run_no.desc(), Output.kind)
    ).all()
    out: list[tuple[Output, Path]] = []
    for row in rows:
        try:
            path = storage.resolve_in_job(job.id, row.path)
        except ValueError:
            continue
        if path.is_file():
            out.append((row, path))
    return out


def _latest_runs(items: list[tuple[Output, Path]]) -> dict[str, int]:
    latest: dict[str, int] = {}
    for row, _path in items:
        latest[row.kind] = max(latest.get(row.kind, 0), row.run_no)
    return latest


def _mix_filename(base: str, kind: str, run_no: int, latest: int) -> str:
    suffix = "" if run_no == latest else f"_r{run_no}"
    if kind == OutputKind.PREVIEW:
        return f"{base}_vi_480p{suffix}.mp4"
    if kind == OutputKind.VIDEO_SUBTITLED:
        return f"{base}_vi_phude{suffix}.mp4"
    ext = "mp4" if kind == OutputKind.VIDEO else "wav"
    return f"{base}_vi{suffix}.{ext}"


def _has_vi(db: Session, job_id: str) -> bool:
    return bool(
        db.scalar(
            select(
                exists().where(
                    Segment.job_id == job_id, Segment.vi.is_not(None), func.length(func.trim(Segment.vi)) > 0
                )
            )
        )
    )


def _item(
    job: Job,
    kind: ApiOutputKind,
    filename: str,
    content_type: str,
    size: int | None,
    created_at: datetime | None,
    *,
    run_no: int | None = None,
    tts_adapter: str | None = None,
) -> OutputItem:
    url = f"{API_PREFIX}/jobs/{job.id}/outputs/{kind.value}"
    if run_no is not None:
        url += f"?run_no={run_no}"
    return OutputItem(
        kind=kind,
        run_no=run_no,
        tts_adapter=tts_adapter,
        filename=filename,
        content_type=content_type,
        size=size,
        url=url,
        created_at=created_at,
    )


@router.get(
    "/jobs/{job_id}/outputs",
    response_model=OutputList,
    summary="Liệt kê file kết quả hiện có của job, gồm các lần mix còn giữ và adapter TTS của từng lần",
    responses=error_responses(401, 404),
)
def list_outputs(job: OwnedJob, db: DbSession) -> OutputList:
    """Chỉ file đã có: source và job_json luôn có, thumbnail và source_preview sau extract, vocals và
    background sau separate, vtt khi đã có bản dịch, video, video_subtitled (có phụ đề Việt trong hình,
    docs/adr/1037), dubbed_audio và preview sau mix (mỗi run_no còn giữ một mục, mới nhất trước)."""
    base = output_base_name(job)
    items: list[OutputItem] = []
    mixes = _mix_outputs(db, job)
    latest = _latest_runs(mixes)
    for kind in (OutputKind.VIDEO, OutputKind.VIDEO_SUBTITLED, OutputKind.DUBBED_AUDIO, OutputKind.PREVIEW):
        for row, path in mixes:
            if row.kind != kind:
                continue
            items.append(
                _item(
                    job,
                    ApiOutputKind(kind.value),
                    _mix_filename(base, kind, row.run_no, latest[kind]),
                    row.mime or (MIME_WAV if kind == OutputKind.DUBBED_AUDIO else MIME_MP4),
                    _size(path),
                    row.created_at,
                    run_no=row.run_no,
                    tts_adapter=row.tts_adapter,
                )
            )
    if _has_vi(db, job.id):
        items.append(_item(job, ApiOutputKind.VTT, f"{base}_vi.vtt", "text/vtt", None, None))
    for kind, path, name in (
        (ApiOutputKind.VOCALS, storage.stems_vocals_path(job.id), f"{base}_vocals.wav"),
        (ApiOutputKind.BACKGROUND, storage.stems_bgm_path(job.id), f"{base}_bgm.wav"),
    ):
        if path.is_file():
            items.append(_item(job, kind, name, MIME_WAV, _size(path), _mtime(path)))
    source = storage.input_source_path(job.id, job.input_ext)
    items.append(
        _item(
            job,
            ApiOutputKind.SOURCE,
            f"{base}.{job.input_ext}",
            _SOURCE_MIME.get(job.input_ext, MIME_MP4),
            _size(source) if source.is_file() else (job.media_info or {}).get("size_bytes"),
            job.created_at,
        )
    )
    source_preview = storage.source_preview_path(job.id)
    if source_preview.is_file():
        items.append(
            _item(
                job,
                ApiOutputKind.SOURCE_PREVIEW,
                f"{base}_480p.mp4",
                MIME_MP4,
                _size(source_preview),
                _mtime(source_preview),
            )
        )
    thumb = storage.thumbnail_path(job.id)
    if thumb.is_file():
        items.append(
            _item(job, ApiOutputKind.THUMBNAIL, f"{base}.jpg", MIME_JPEG, _size(thumb), _mtime(thumb))
        )
    items.append(_item(job, ApiOutputKind.JOB_JSON, f"{base}.json", MIME_JSON, None, None))
    return OutputList(job_id=job.id, run_no=job.run_no, outputs_stale=bool(job.outputs_stale), items=items)


def _vtt(db: Session, job: Job, subtitle: str) -> str:
    """Phụ đề WebVTT dựng từ CSDL; both là hai dòng: câu gốc rồi lời Việt (như ví dụ của Hợp đồng API)."""
    from dubcore.mix.subtitles import render_subtitles

    rows = db.scalars(select(Segment).where(Segment.job_id == job.id)).all()
    segments: list[Mapping[str, Any]] = []
    for seg in rows:
        item: dict[str, Any] = {"idx": seg.idx, "start": seg.start_sec, "end": seg.end_sec}
        # Câu giữ tiếng gốc (ADR 0997) không có lời Việt: phụ đề tiếng Việt bỏ qua, song ngữ chỉ còn câu gốc.
        vi = None if seg.keep_original else seg.vi
        if subtitle == "both":
            # render_subtitles(field="both") ghi trường vi trước rồi text: đổi chỗ để câu gốc đứng trên.
            item["vi"], item["text"] = seg.text, vi
        else:
            item["vi"], item["text"] = vi, seg.text
        segments.append(item)
    field = {"vi": "vi", "source": "text", "both": "both"}[subtitle]
    body = render_subtitles(segments, "vtt", field)  # type: ignore[arg-type]
    if body.strip() == "WEBVTT":
        raise ApiError("OUTPUT_NOT_FOUND", details={"kind": "vtt", "subtitle": subtitle})
    return body


@router.get(
    "/jobs/{job_id}/outputs/{kind}",
    response_class=Response,
    summary="Tải hoặc phát một file kết quả theo kind",
    responses={**_FILE_RESPONSES, **error_responses(400, 401, 404)},
)
def get_output(
    request: Request,
    job: OwnedJob,
    db: DbSession,
    kind: Annotated[
        str,
        PathParam(
            description=(
                "video, dubbed_audio, preview, vtt, vocals, background, source, source_preview, thumbnail "
                "hoặc job_json"
            )
        ),
    ],
    run_no: Annotated[
        int | None,
        Query(ge=1, description="Lần mix (video, dubbed_audio, preview), mặc định bản mới nhất"),
    ] = None,
    subtitle: Annotated[
        SubtitleField, Query(description="vtt: vi (mặc định), source (câu gốc) hoặc both (song ngữ)")
    ] = "vi",
) -> Response:
    """vtt sinh động từ CSDL bằng render_subtitles (đánh số 1..N theo start, bỏ qua run_no); job_json dựng từ
    CSDL như GET export. preview và source_preview là bản xem trước 480p cho trình phát web; job cũ chưa có
    thì trả file đầy đủ (video cùng lượt, video gốc). 404 OUTPUT_NOT_FOUND khi file chưa có hoặc run_no không
    tồn tại hay đã bị dọn; 404 INVALID_OUTPUT_KIND khi kind không thuộc danh sách. Bản cũ mang hậu tố lần mix
    (phim_mau_01_vi_r1.mp4)."""
    try:
        api_kind = ApiOutputKind(kind)
    except ValueError:
        raise ApiError("INVALID_OUTPUT_KIND", details={"kind": kind}) from None
    base = output_base_name(job)
    if api_kind == ApiOutputKind.PREVIEW:
        return _preview_response(request, db, job, base, run_no)
    if api_kind == ApiOutputKind.SOURCE_PREVIEW:
        preview = storage.source_preview_path(job.id)
        if preview.is_file():
            return media_file_response(request, preview, media_type=MIME_MP4, filename=f"{base}_480p.mp4")
        api_kind = ApiOutputKind.SOURCE  # job cũ chưa có bản xem trước: video gốc
    if api_kind in (ApiOutputKind.VIDEO, ApiOutputKind.VIDEO_SUBTITLED, ApiOutputKind.DUBBED_AUDIO):
        mixes = [(row, path) for row, path in _mix_outputs(db, job) if row.kind == api_kind.value]
        if not mixes:
            raise ApiError("OUTPUT_NOT_FOUND", details={"kind": api_kind.value})
        latest = max(row.run_no for row, _path in mixes)
        wanted = run_no or latest
        match = next(((row, path) for row, path in mixes if row.run_no == wanted), None)
        if match is None:
            raise ApiError("OUTPUT_NOT_FOUND", details={"kind": api_kind.value, "run_no": wanted})
        row, path = match
        return media_file_response(
            request,
            path,
            media_type=row.mime or (MIME_WAV if api_kind == ApiOutputKind.DUBBED_AUDIO else MIME_MP4),
            filename=_mix_filename(base, api_kind.value, row.run_no, latest),
            disposition="attachment",
        )
    if api_kind == ApiOutputKind.VTT:
        body = _vtt(db, job, subtitle)
        return Response(
            content=body,
            media_type=MIME_VTT,
            headers={
                "Content-Disposition": content_disposition(
                    f"{base}{_SUBTITLE_SUFFIX[subtitle]}.vtt", "inline"
                ),
                "Cache-Control": "no-cache",
            },
        )
    if api_kind == ApiOutputKind.JOB_JSON:
        document = sync.build_job_document(db, job, for_export=True)
        return JSONResponse(
            content=document,
            headers={"Content-Disposition": content_disposition(f"{base}.json", "attachment")},
        )
    if api_kind == ApiOutputKind.VOCALS:
        return media_file_response(
            request, storage.stems_vocals_path(job.id), media_type=MIME_WAV, filename=f"{base}_vocals.wav"
        )
    if api_kind == ApiOutputKind.BACKGROUND:
        return media_file_response(
            request, storage.stems_bgm_path(job.id), media_type=MIME_WAV, filename=f"{base}_bgm.wav"
        )
    if api_kind == ApiOutputKind.THUMBNAIL:
        return media_file_response(
            request, storage.thumbnail_path(job.id), media_type=MIME_JPEG, filename=f"{base}.jpg"
        )
    return media_file_response(
        request,
        storage.input_source_path(job.id, job.input_ext),
        media_type=_SOURCE_MIME.get(job.input_ext, MIME_MP4),
        filename=f"{base}.{job.input_ext}",
        disposition="attachment",
    )


def _preview_response(request: Request, db: Session, job: Job, base: str, run_no: int | None) -> Response:
    """Bản xem trước của lượt run_no (mặc định lượt có video mới nhất); lượt đó chưa có bản xem trước (job cũ,
    tắt preview, ffmpeg lỗi) thì trả video đầy đủ của cùng lượt."""
    mixes = _mix_outputs(db, job)
    videos = {row.run_no: (row, path) for row, path in mixes if row.kind == OutputKind.VIDEO}
    previews = {row.run_no: (row, path) for row, path in mixes if row.kind == OutputKind.PREVIEW}
    runs = videos or previews
    if not runs:
        raise ApiError("OUTPUT_NOT_FOUND", details={"kind": ApiOutputKind.PREVIEW.value})
    latest = max(runs)
    wanted = run_no or latest
    if wanted in previews:
        row, path = previews[wanted]
        return media_file_response(
            request,
            path,
            media_type=row.mime or MIME_MP4,
            filename=_mix_filename(base, OutputKind.PREVIEW, wanted, latest),
        )
    if wanted not in videos:
        raise ApiError("OUTPUT_NOT_FOUND", details={"kind": ApiOutputKind.PREVIEW.value, "run_no": wanted})
    row, path = videos[wanted]
    return media_file_response(
        request,
        path,
        media_type=row.mime or MIME_MP4,
        filename=_mix_filename(base, OutputKind.VIDEO, wanted, latest),
    )
