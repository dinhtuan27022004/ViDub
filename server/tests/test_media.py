"""Trả file media: Range 206, ETag và 304, Cache-Control, Content-Disposition tên có dấu, thiếu file 404."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import APIRouter, FastAPI, Request
from fastapi.testclient import TestClient
from starlette.responses import Response

from app.core import storage
from app.core.media import MIME_MP4, MIME_WAV, content_disposition, media_file_response
from app.main import create_app

JOB = "job_7k2m9qxa"
router = APIRouter()


@router.get("/api/v1/_m/video")
def video(request: Request) -> Response:
    return media_file_response(
        request,
        storage.output_video_path(JOB, 1),
        media_type=MIME_MP4,
        filename="phim_mau_01_vi.mp4",
        disposition="attachment",
    )


@router.get("/api/v1/_m/audio")
def audio(request: Request) -> Response:
    return media_file_response(
        request, storage.tts_audio_path(JOB, 12), media_type=MIME_WAV, filename="Phim mẫu 01.wav"
    )


@router.get("/api/v1/_m/missing")
def missing(request: Request) -> Response:
    return media_file_response(
        request, storage.ref_audio_path(JOB, "SPK_0"), media_type=MIME_WAV, missing_code="OUTPUT_NOT_FOUND"
    )


def _app() -> FastAPI:
    app = create_app()
    app.include_router(router)
    return app


@pytest.fixture
def media_client(data_dir: Path) -> TestClient:
    storage.atomic_write_bytes(storage.output_video_path(JOB, 1), bytes(range(256)) * 4)
    storage.atomic_write_bytes(storage.tts_audio_path(JOB, 12), b"RIFF" + b"\x00" * 60)
    return TestClient(_app())


def test_full_file_with_headers(media_client: TestClient) -> None:
    response = media_client.get("/api/v1/_m/video")
    assert response.status_code == 200
    assert response.headers["content-type"] == "video/mp4"
    assert response.headers["accept-ranges"] == "bytes"
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["content-disposition"] == 'attachment; filename="phim_mau_01_vi.mp4"'
    assert response.headers["etag"]
    assert len(response.content) == 1024


def test_range_request_returns_206(media_client: TestClient) -> None:
    response = media_client.get("/api/v1/_m/video", headers={"Range": "bytes=0-99"})
    assert response.status_code == 206
    assert response.headers["content-range"] == "bytes 0-99/1024"
    assert response.content == bytes(range(100))
    response = media_client.get("/api/v1/_m/video", headers={"Range": "bytes=5000-6000"})
    assert response.status_code == 416


def test_if_none_match_returns_304(media_client: TestClient) -> None:
    etag = media_client.get("/api/v1/_m/audio").headers["etag"]
    response = media_client.get("/api/v1/_m/audio", headers={"If-None-Match": etag})
    assert response.status_code == 304
    assert response.headers["etag"] == etag
    assert response.content == b""
    assert media_client.get("/api/v1/_m/audio", headers={"If-None-Match": '"khac"'}).status_code == 200


def test_vietnamese_filename_is_rfc5987(media_client: TestClient) -> None:
    response = media_client.get("/api/v1/_m/audio")
    assert response.headers["content-disposition"] == "inline; filename*=utf-8''Phim%20m%E1%BA%ABu%2001.wav"


def test_missing_file_is_output_not_found(media_client: TestClient) -> None:
    response = media_client.get("/api/v1/_m/missing")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "OUTPUT_NOT_FOUND"


def test_content_disposition_helper() -> None:
    assert content_disposition("phim_mau_01.json") == 'attachment; filename="phim_mau_01.json"'
    assert content_disposition("a b.vtt", "inline") == "inline; filename*=utf-8''a%20b.vtt"
    assert content_disposition('x"y.csv') == "attachment; filename*=utf-8''x%22y.csv"
