"""Các router của API, mỗi file ứng với một nhóm endpoint của Hợp đồng API.

`API_ROUTERS` gắn dưới /api/v1 (theo thứ tự này), `INTERNAL_ROUTER` gắn dưới /internal. Router không có
tiền tố riêng: endpoint khai báo đường dẫn đầy đủ sau /api/v1, ví dụ @router.get("/jobs/{job_id}").
"""

from __future__ import annotations

from fastapi import APIRouter

from app.routers import (
    address,
    admin,
    auth,
    billing,
    credits,
    eval,
    events,
    internal,
    jobs,
    me,
    outputs,
    segments,
    speakers,
    system,
    tts,
    voices,
)

API_ROUTERS: tuple[APIRouter, ...] = (
    system.router,
    auth.router,
    me.router,
    credits.router,
    billing.router,
    admin.router,
    jobs.router,
    segments.router,
    speakers.router,
    address.router,
    voices.router,
    tts.router,
    eval.router,
    outputs.router,
    events.router,
)

INTERNAL_ROUTER: APIRouter = internal.router

API_PREFIX = "/api/v1"
INTERNAL_PREFIX = "/internal"
