"""Đọc multipart/form-data theo luồng, ghi thẳng file lớn xuống đĩa (POST /jobs, POST /jobs/import).

Vì sao không dùng UploadFile của FastAPI: FastAPI đọc hết form (spool ra file tạm) trước khi gọi handler,
nên không kiểm được QUEUE_FULL, DISK_FULL trước khi nhận file và không trả 413 ngay khi luồng vượt giới hạn
(docs/adr/0621). Ở đây:

- Content-Length vượt tổng giới hạn thì 413 FILE_TOO_LARGE ngay, chưa đọc byte nào.
- Phần file: kiểm đuôi ngay khi đọc xong header của phần (415 UNSUPPORTED_MEDIA_TYPE), ghi vào
  `<đích>.part` theo từng khối, vượt max_bytes thì 413 FILE_TOO_LARGE; nhận xong mới os.replace sang đích.
- Phần chữ (options, expected_credits) giữ trong bộ nhớ, tối đa max_bytes mỗi phần.
- Trường lạ bị bỏ qua (không giữ dữ liệu).

Lỗi giữa chừng (kể cả client đứt kết nối) xoá file .part; người gọi tự dọn thư mục job.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import IO, Any

import anyio
from python_multipart.multipart import MultipartParser, parse_options_header
from starlette.requests import Request

from app.errors import ApiError, validation_error

_FLUSH_BYTES = 1024 * 1024


@dataclass(frozen=True, slots=True)
class FileField:
    """Một trường file của form.

    dest(ext) trả đường dẫn đích trên đĩa; None thì giữ trong bộ nhớ (job_json). allowed_exts None thì nhận
    mọi đuôi. too_large_details thêm vào details của 413.
    """

    max_bytes: int
    dest: Callable[[str], Path] | None = None
    allowed_exts: frozenset[str] | None = None
    too_large_details: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ReceivedFile:
    filename: str
    ext: str
    size: int
    path: Path | None = None
    data: bytes | None = None


@dataclass(slots=True)
class ParsedForm:
    files: dict[str, ReceivedFile] = field(default_factory=dict)
    texts: dict[str, str] = field(default_factory=dict)


def clean_filename(raw: str) -> str:
    """Tên file gốc do trình duyệt gửi -> chỉ phần tên (bỏ thư mục kiểu Windows, POSIX), tối đa 255 ký tự."""
    name = PureWindowsPath(raw).name
    name = PurePosixPath(name).name
    name = "".join(ch for ch in name if ch >= " " and ch != "\x7f").strip()
    return name[:255]


def file_ext(filename: str) -> str:
    """Đuôi viết thường không có dấu chấm ("Phim.MP4" -> "mp4"); không có đuôi thì chuỗi rỗng."""
    suffix = PurePosixPath(filename).suffix
    return suffix[1:].lower() if suffix else ""


def _decode(value: bytes) -> str:
    try:
        return value.decode("utf-8")
    except UnicodeDecodeError:
        return value.decode("latin-1")


class _Part:
    __slots__ = ("buffer", "fh", "info", "kind", "name", "size", "spec")

    def __init__(self) -> None:
        self.name: str | None = None
        self.kind: str = "skip"  # "file" | "text" | "skip"
        self.spec: FileField | None = None
        self.info: ReceivedFile | None = None
        self.fh: IO[bytes] | None = None
        self.buffer = bytearray()
        self.size = 0


async def parse_multipart(
    request: Request,
    *,
    files: dict[str, FileField],
    texts: dict[str, int],
    max_total_bytes: int,
) -> ParsedForm:
    """Đọc form theo luồng (xem đầu module). Trả ParsedForm; trường file không có thì không có trong files."""
    content_type = request.headers.get("content-type", "")
    ctype, params = parse_options_header(content_type)
    boundary = params.get(b"boundary")
    if ctype != b"multipart/form-data" or not boundary:
        raise validation_error([("file", "body phải là multipart/form-data")])
    length = request.headers.get("content-length")
    if length is not None and length.isdigit() and int(length) > max_total_bytes:
        raise ApiError("FILE_TOO_LARGE", details={"max_bytes": max_total_bytes})

    result = ParsedForm()
    opened: list[Path] = []
    handles: list[IO[bytes]] = []
    state: dict[str, Any] = {"part": None, "header_field": bytearray(), "header_value": bytearray()}
    headers: dict[bytes, bytes] = {}
    pending_error: list[ApiError] = []
    pending_writes: list[tuple[IO[bytes], bytes]] = []

    def on_part_begin() -> None:
        state["part"] = _Part()
        headers.clear()

    def on_header_field(data: bytes, start: int, end: int) -> None:
        state["header_field"] += data[start:end]

    def on_header_value(data: bytes, start: int, end: int) -> None:
        state["header_value"] += data[start:end]

    def on_header_end() -> None:
        headers[bytes(state["header_field"]).lower()] = bytes(state["header_value"])
        state["header_field"] = bytearray()
        state["header_value"] = bytearray()

    def on_headers_finished() -> None:
        part: _Part = state["part"]
        _disp, options = parse_options_header(headers.get(b"content-disposition", b""))
        name = _decode(options.get(b"name", b""))
        part.name = name
        if name in files:
            spec = files[name]
            filename = clean_filename(_decode(options.get(b"filename", b"")))
            ext = file_ext(filename)
            if spec.allowed_exts is not None and ext not in spec.allowed_exts:
                raise ApiError(
                    "UNSUPPORTED_MEDIA_TYPE",
                    details={"field": name, "allowed": sorted(spec.allowed_exts), "ext": ext or None},
                )
            part.kind = "file"
            part.spec = spec
            part.info = ReceivedFile(filename=filename, ext=ext, size=0)
            if spec.dest is not None:
                target = spec.dest(ext)
                target.parent.mkdir(parents=True, exist_ok=True)
                tmp = target.with_name(target.name + ".part")
                part.info.path = target
                part.fh = open(tmp, "wb")  # noqa: SIM115 - đóng ở on_part_end hoặc khi lỗi
                opened.append(tmp)
                handles.append(part.fh)
        elif name in texts:
            part.kind = "text"

    def on_part_data(data: bytes, start: int, end: int) -> None:
        part: _Part = state["part"]
        chunk = data[start:end]
        part.size += len(chunk)
        if part.kind == "file":
            assert part.spec is not None
            if part.size > part.spec.max_bytes:
                raise ApiError(
                    "FILE_TOO_LARGE",
                    details={
                        "field": part.name,
                        "max_bytes": part.spec.max_bytes,
                        **part.spec.too_large_details,
                    },
                )
            if part.fh is not None:
                part.buffer += chunk
                if len(part.buffer) >= _FLUSH_BYTES:
                    pending_writes.append((part.fh, bytes(part.buffer)))
                    part.buffer.clear()
            else:
                part.buffer += chunk
        elif part.kind == "text":
            if part.size > texts[str(part.name)]:
                raise validation_error([(str(part.name), "giá trị quá dài")])
            part.buffer += chunk

    def on_part_end() -> None:
        part: _Part = state["part"]
        if part.kind == "file":
            assert part.info is not None
            part.info.size = part.size
            if part.fh is not None:
                if part.buffer:
                    pending_writes.append((part.fh, bytes(part.buffer)))
                    part.buffer.clear()
                pending_writes.append((part.fh, b""))  # dấu hiệu đóng file
            else:
                part.info.data = bytes(part.buffer)
            if part.name in result.files:
                raise validation_error([(str(part.name), "chỉ gửi một file")])
            result.files[str(part.name)] = part.info
        elif part.kind == "text":
            result.texts[str(part.name)] = _decode(bytes(part.buffer))
        state["part"] = None

    parser = MultipartParser(
        boundary,
        {
            "on_part_begin": on_part_begin,
            "on_header_field": on_header_field,
            "on_header_value": on_header_value,
            "on_header_end": on_header_end,
            "on_headers_finished": on_headers_finished,
            "on_part_data": on_part_data,
            "on_part_end": on_part_end,
        },
    )

    async def flush() -> None:
        while pending_writes:
            handle, data = pending_writes.pop(0)
            if data:
                await anyio.to_thread.run_sync(handle.write, data)
            else:
                await anyio.to_thread.run_sync(_close_and_sync, handle)

    try:
        async for chunk in request.stream():
            if not chunk:
                continue
            try:
                parser.write(chunk)
            except ApiError:
                raise
            except Exception as exc:
                pending_error.append(validation_error([("file", f"multipart hỏng: {exc}")]))
                break
            await flush()
        if pending_error:
            raise pending_error[0]
        parser.finalize()
        await flush()
        for received in result.files.values():
            if received.path is not None:
                tmp = received.path.with_name(received.path.name + ".part")
                os.replace(tmp, received.path)
    except BaseException:
        for handle in handles:
            if not handle.closed:
                handle.close()
        for tmp in opened:
            tmp.unlink(missing_ok=True)
        raise
    return result


def _close_and_sync(handle: IO[bytes]) -> None:
    handle.flush()
    os.fsync(handle.fileno())
    handle.close()


__all__ = ["FileField", "ParsedForm", "ReceivedFile", "clean_filename", "file_ext", "parse_multipart"]
