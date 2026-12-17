"""OpenAPI của API: hợp đồng chung cho backend và frontend (openapi-typescript sinh kiểu TypeScript).

FastAPI mặc định khai báo response 422 HTTPValidationError; API thật trả 400 VALIDATION_ERROR theo định
dạng lỗi chung, nên tài liệu được sửa tương ứng: bỏ 422 HTTPValidationError, thêm 400 ErrorResponse.

In ra màn hình: `python -m app.openapi` (hoặc `python -m app.openapi --output openapi.json`).
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import TYPE_CHECKING, Any

from fastapi.openapi.utils import get_openapi

from app.schemas.common import ErrorResponse

if TYPE_CHECKING:
    from fastapi import FastAPI

_REF_TEMPLATE = "#/components/schemas/{model}"
_ERROR_REF = {"$ref": "#/components/schemas/ErrorResponse"}


def _add_error_schemas(schemas: dict[str, Any]) -> None:
    generated = ErrorResponse.model_json_schema(ref_template=_REF_TEMPLATE)
    for name, definition in generated.pop("$defs", {}).items():
        schemas.setdefault(name, definition)
    schemas.setdefault("ErrorResponse", generated)


def _is_http_validation_error(response: dict[str, Any]) -> bool:
    for media in response.get("content", {}).values():
        ref = media.get("schema", {}).get("$ref", "")
        if ref.endswith("/HTTPValidationError"):
            return True
    return False


def _replace_validation_responses(schema: dict[str, Any]) -> None:
    schemas = schema.setdefault("components", {}).setdefault("schemas", {})
    _add_error_schemas(schemas)
    for path_item in schema.get("paths", {}).values():
        for operation in path_item.values():
            if not isinstance(operation, dict):
                continue
            responses = operation.get("responses", {})
            response_422 = responses.get("422")
            if response_422 is not None and _is_http_validation_error(response_422):
                del responses["422"]
                responses.setdefault(
                    "400",
                    {
                        "description": "Dữ liệu gửi lên không hợp lệ (VALIDATION_ERROR, details.fields)",
                        "content": {"application/json": {"schema": dict(_ERROR_REF)}},
                    },
                )
    schemas.pop("HTTPValidationError", None)
    schemas.pop("ValidationError", None)


def build_openapi(app: FastAPI) -> dict[str, Any]:
    """Sinh (và cache) tài liệu OpenAPI của app."""
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(
        title=app.title,
        version=app.version,
        summary=app.summary,
        description=app.description,
        routes=app.routes,
        tags=app.openapi_tags,
        servers=app.servers,
    )
    _replace_validation_responses(schema)
    app.openapi_schema = schema
    return schema


def install_openapi(app: FastAPI) -> None:
    def _openapi() -> dict[str, Any]:
        return build_openapi(app)

    app.openapi = _openapi  # type: ignore[method-assign]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.openapi", description="In OpenAPI JSON của ViDub API."
    )
    parser.add_argument("--output", "-o", help="Ghi ra file thay vì in ra màn hình")
    args = parser.parse_args(argv)

    from app.main import create_app

    document = json.dumps(create_app().openapi(), ensure_ascii=False, indent=2, sort_keys=False) + "\n"
    if args.output:
        with open(args.output, "w", encoding="utf-8") as handle:
            handle.write(document)
    else:
        sys.stdout.write(document)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
