"""Trả file media và file tải về (Hợp đồng API, Kiểu nội dung).

- Audio, video hỗ trợ Range (206, 416), có ETag và `Cache-Control: no-cache` để trình duyệt hỏi lại khi file
  đổi; If-None-Match khớp ETag thì 304.
- Tên đẹp khi tải về (ví dụ phim_mau_01_vi.mp4) chỉ đặt ở Content-Disposition (RFC 5987 cho tên có dấu); tên
  trên đĩa luôn cố định theo cấu trúc /data/jobs/{job_id}/.
- File chưa có thì 404 với mã do endpoint chọn (mặc định OUTPUT_NOT_FOUND).

Dùng:

    path = storage.output_video_path(job.id, run_no)
    return media_file_response(request, path, media_type="video/mp4",
                               filename="phim_mau_01_vi.mp4", disposition="attachment")
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from starlette.requests import Request
from starlette.responses import FileResponse, Response

from app.errors import ApiError

Disposition = Literal["inline", "attachment"]

MIME_MP4 = "video/mp4"
MIME_WAV = "audio/wav"
MIME_JPEG = "image/jpeg"
MIME_JSON = "application/json"
MIME_VTT = "text/vtt; charset=utf-8"
MIME_CSV = "text/csv; charset=utf-8"


def content_disposition(filename: str, disposition: Disposition = "attachment") -> str:
    """Giá trị header Content-Disposition; tên có ký tự ngoài ASCII dùng filename*=utf-8''..."""
    encoded = quote(filename)
    if encoded == filename and '"' not in filename and "\\" not in filename:
        return f'{disposition}; filename="{filename}"'
    return f"{disposition}; filename*=utf-8''{encoded}"


def _etag_matches(if_none_match: str, etag: str) -> bool:
    candidates = [value.strip() for value in if_none_match.split(",")]
    weak_etag = etag.removeprefix("W/")
    return "*" in candidates or any(value.removeprefix("W/") == weak_etag for value in candidates)


def media_file_response(
    request: Request,
    path: Path,
    *,
    media_type: str,
    filename: str | None = None,
    disposition: Disposition = "inline",
    cache_control: str = "no-cache",
    missing_code: str = "OUTPUT_NOT_FOUND",
) -> Response:
    """FileResponse có Range, ETag, Cache-Control; 304 khi If-None-Match khớp; thiếu file thì ApiError 404."""
    try:
        stat_result = os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        raise ApiError(missing_code) from None
    if not Path(path).is_file():
        raise ApiError(missing_code)
    headers = {"Cache-Control": cache_control}
    if filename is not None:
        headers["Content-Disposition"] = content_disposition(filename, disposition)
    response = FileResponse(
        path,
        media_type=media_type,
        headers=headers,
        stat_result=stat_result,
        content_disposition_type=disposition,
    )
    etag = response.headers.get("etag")
    if_none_match = request.headers.get("if-none-match")
    if etag and if_none_match and _etag_matches(if_none_match, etag):
        not_modified_headers = {"ETag": etag, "Cache-Control": cache_control}
        last_modified = response.headers.get("last-modified")
        if last_modified:
            not_modified_headers["Last-Modified"] = last_modified
        return Response(status_code=304, headers=not_modified_headers)
    return response
