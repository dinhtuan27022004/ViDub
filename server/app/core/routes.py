"""Duyệt mọi endpoint của app với đường dẫn đầy đủ và dependency thực dùng.

Từ FastAPI 0.13x, `include_router` gắn router con dạng lười (`_IncludedRouter`) nên `app.routes` không còn
chứa trực tiếp các APIRoute. Dùng `iter_api_routes(app)` cho test kiểm quyền, script vẽ sơ đồ
(scripts/diagrams.py) hay bất cứ chỗ nào cần duyệt route.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute


@dataclass(frozen=True, slots=True)
class ApiRouteInfo:
    path: str
    methods: frozenset[str]
    name: str
    endpoint: Callable[..., Any]
    dependant: Dependant
    original: APIRoute


def iter_api_routes(app: FastAPI) -> Iterator[ApiRouteInfo]:
    """Mọi APIRoute của app (kể cả router con), với path đã gắn tiền tố và dependant đã gộp."""
    try:
        from fastapi.routing import iter_route_contexts
    except ImportError:  # FastAPI cũ: route nằm phẳng trong app.routes
        for route in app.routes:
            if isinstance(route, APIRoute):
                yield ApiRouteInfo(
                    path=route.path,
                    methods=frozenset(route.methods or ()),
                    name=route.name,
                    endpoint=route.endpoint,
                    dependant=route.dependant,
                    original=route,
                )
        return
    for context in iter_route_contexts(app.routes):
        original = context.original_route
        if not isinstance(original, APIRoute):
            continue
        yield ApiRouteInfo(
            path=str(context.path),
            methods=frozenset(context.methods or ()),
            name=str(context.name),
            endpoint=context.endpoint or original.endpoint,
            dependant=context.dependant or original.dependant,
            original=original,
        )


def dependency_calls(dependant: Dependant) -> Iterator[Callable[..., Any]]:
    """Mọi hàm dependency (đệ quy) của một endpoint."""
    for sub in dependant.dependencies:
        if sub.call is not None:
            yield sub.call
        yield from dependency_calls(sub)


def iter_dependants(dependant: Dependant) -> Iterator[Dependant]:
    for sub in dependant.dependencies:
        yield sub
        yield from iter_dependants(sub)
