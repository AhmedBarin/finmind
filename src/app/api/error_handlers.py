"""One error envelope for every API error, without internals or request input.

Every error response has the same shape::

    {"detail": ..., "error": {"code": "...", "message": "..."}, "trace_id": "..."}

``detail`` keeps FastAPI's usual value so existing clients (the web app reads
``detail``) keep working. Validation errors list only the location, message
and type of each problem: the submitted values are never echoed back, because
they can contain passwords or investor-profile data.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)

_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    502: "upstream_error",
    503: "service_unavailable",
    504: "upstream_timeout",
}


def _trace_id(request: Request) -> str:
    return getattr(request.state, "trace_id", None) or "unknown"


def error_response(
    request: Request,
    status_code: int,
    message: str,
    *,
    detail: Any = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    trace_id = _trace_id(request)
    response_headers = dict(headers or {})
    response_headers["X-Trace-ID"] = trace_id
    return JSONResponse(
        status_code=status_code,
        content={
            "detail": message if detail is None else detail,
            "error": {
                "code": _CODES.get(status_code, f"http_{status_code}"),
                "message": message,
            },
            "trace_id": trace_id,
        },
        headers=response_headers,
    )


async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    detail = exc.detail
    message = (
        detail if isinstance(detail, str) else _CODES.get(exc.status_code, "Request failed")
    )
    return error_response(
        request,
        exc.status_code,
        message,
        detail=detail,
        headers=getattr(exc, "headers", None),
    )


async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    problems = [
        {
            "loc": list(error.get("loc", ())),
            "msg": error.get("msg", ""),
            "type": error.get("type", ""),
        }
        for error in exc.errors()
    ]
    return error_response(request, 422, "Request validation failed", detail=problems)


async def safe_unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    logger.error(
        "Unhandled error trace_id=%s", _trace_id(request), exc_info=exc
    )
    return error_response(request, 500, "Internal server error")


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, http_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(Exception, safe_unhandled_error)
