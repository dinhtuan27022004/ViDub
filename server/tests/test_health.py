"""GET /api/v1/health/live và GET /api/v1/health (Hợp đồng API, System)."""

from __future__ import annotations

import re
from collections import namedtuple
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core import heartbeat, storage
from app.core.timeutil import FakeClock, iso_utc
from app.routers import system as system_router
from app.settings import GIB

ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
DiskUsage = namedtuple("DiskUsage", "total used free")


def test_live_is_always_ok_without_database(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.main import create_app

    def boom(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("health/live không được chạm CSDL hay Redis")

    monkeypatch.setattr(system_router, "get_engine", boom)
    monkeypatch.setattr(system_router, "get_redis", boom)
    client = TestClient(create_app())  # không chạy lifespan
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["content-type"] == "application/json; charset=utf-8"


def test_health_degraded_without_workers(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"status", "checks", "gpu_last_heartbeat", "time"}
    assert body["status"] == "degraded"
    assert body["checks"] == {
        "database": "ok",
        "redis": "ok",
        "gpu_worker": "offline",
        "cpu_worker": "offline",
        "disk": "ok",
    }
    assert body["gpu_last_heartbeat"] is None
    assert ISO_RE.match(body["time"])


def test_health_ok_with_fresh_heartbeats(client: TestClient, fake_clock: FakeClock) -> None:
    gpu = heartbeat.write_worker_status("gpu", {"gpu_name": "NVIDIA GeForce RTX 5070 Ti"})
    heartbeat.write_worker_status("cpu")
    fake_clock.advance(25)
    body = client.get("/api/v1/health").json()
    assert body["status"] == "ok"
    assert body["checks"]["gpu_worker"] == "ok"
    assert body["checks"]["cpu_worker"] == "ok"
    assert body["gpu_last_heartbeat"] == gpu["at"]
    assert body["time"] == iso_utc(fake_clock())
    # Không lộ thông tin worker (tên GPU, phiên bản) ra endpoint công khai.
    assert "RTX" not in client.get("/api/v1/health").text


def test_health_heartbeat_older_than_30s_is_offline(client: TestClient, fake_clock: FakeClock) -> None:
    gpu = heartbeat.write_worker_status("gpu")
    heartbeat.write_worker_status("cpu")
    fake_clock.advance(31)
    body = client.get("/api/v1/health").json()
    assert body["status"] == "degraded"
    assert body["checks"]["gpu_worker"] == "offline"
    assert body["checks"]["cpu_worker"] == "offline"
    assert body["gpu_last_heartbeat"] == gpu["at"]


def test_health_disk_low(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    heartbeat.write_worker_status("gpu")
    heartbeat.write_worker_status("cpu")
    monkeypatch.setattr(storage.shutil, "disk_usage", lambda _path: DiskUsage(500 * GIB, 451 * GIB, 49 * GIB))
    body = client.get("/api/v1/health").json()
    assert body["status"] == "degraded"
    assert body["checks"]["disk"] == "low"


def test_health_down_when_database_unreachable(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    class BrokenEngine:
        def connect(self) -> Any:
            raise OSError("không kết nối được")

    monkeypatch.setattr(system_router, "get_engine", lambda: BrokenEngine())
    response = client.get("/api/v1/health")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "down"
    assert body["checks"]["database"] == "error"
    assert body["checks"]["redis"] == "ok"


def test_health_down_when_redis_unreachable(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    import redis

    broken = redis.Redis(host="127.0.0.1", port=1, socket_connect_timeout=0.2)
    monkeypatch.setattr(system_router, "get_redis", lambda: broken)
    monkeypatch.setattr(heartbeat, "get_redis", lambda: broken)
    response = client.get("/api/v1/health")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "down"
    assert body["checks"]["redis"] == "error"
    assert body["checks"]["gpu_worker"] == "error"
    assert body["checks"]["cpu_worker"] == "error"
    assert body["checks"]["database"] == "ok"


def test_health_is_public_and_listed_in_openapi(client: TestClient) -> None:
    client.cookies.clear()
    assert client.get("/api/v1/health", headers={"Origin": ""}).status_code == 200
    schema = client.get("/api/v1/openapi.json").json()
    operation = schema["paths"]["/api/v1/health"]["get"]
    assert "security" not in operation
    assert "503" in operation["responses"]
