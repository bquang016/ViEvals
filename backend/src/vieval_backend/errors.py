"""Standardized API error schema and sanitized exception handlers (AR16, P1-AC05, F02)."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from vieval_core.logging import correlation_id_ctx

logger = logging.getLogger("vieval_backend.errors")

_SAFE_VALIDATION_MESSAGES: dict[str, str] = {
    "missing": "Field is required.",
    "string_type": "Expected a string value.",
    "string_too_short": "String value is shorter than the minimum length.",
    "string_too_long": "String value exceeds the maximum length.",
    "int_parsing": "Expected a valid integer value.",
    "int_type": "Expected an integer value.",
    "bool_parsing": "Expected a valid boolean value.",
    "bool_type": "Expected a boolean value.",
    "dict_type": "Expected a JSON object.",
    "list_type": "Expected a JSON array.",
    "literal_error": "Value is not one of the permitted options.",
    "json_invalid": "Request body is not valid JSON.",
    "extra_forbidden": "Unexpected field in payload.",
}


def _sanitize_validation_errors(raw_errors: Any) -> list[dict[str, Any]]:
    """Strip raw input, ctx, and exceptions so secrets never leak in 422 responses (F02)."""
    sanitized: list[dict[str, Any]] = []
    for err in raw_errors:
        if not isinstance(err, dict):
            continue
        code = str(err.get("type", "validation_error"))
        raw_loc = err.get("loc", ())
        loc = [str(part) for part in raw_loc] if isinstance(raw_loc, (list, tuple)) else []
        message = _SAFE_VALIDATION_MESSAGES.get(code, "Invalid field value.")
        sanitized.append(
            {
                "code": code,
                "loc": loc,
                "message": message,
            }
        )
    return sanitized


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    correlation_id: str


class ErrorEnvelope(BaseModel):
    error: ErrorDetail


class AppError(Exception):
    """Domain/HTTP error mapped to standardized ErrorEnvelope."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        corr_id = correlation_id_ctx.get()
        body = ErrorEnvelope(
            error=ErrorDetail(
                code=exc.code,
                message=exc.message,
                details=exc.details,
                correlation_id=corr_id,
            )
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=body.model_dump(),
            headers={"X-Correlation-ID": corr_id},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        corr_id = correlation_id_ctx.get()
        sanitized = _sanitize_validation_errors(exc.errors())
        logger.warning(
            "Validation failed on %s %s (%d field error(s))",
            request.method,
            request.url.path,
            len(sanitized),
        )
        body = ErrorEnvelope(
            error=ErrorDetail(
                code="VALIDATION_ERROR",
                message="Request payload validation failed.",
                details={"errors": sanitized},
                correlation_id=corr_id,
            )
        )
        return JSONResponse(
            status_code=422,
            content=body.model_dump(),
            headers={"X-Correlation-ID": corr_id},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        corr_id = correlation_id_ctx.get()
        logger.error(
            "Unhandled %s on %s %s",
            type(exc).__name__,
            request.method,
            request.url.path,
        )
        body = ErrorEnvelope(
            error=ErrorDetail(
                code="INTERNAL_SERVER_ERROR",
                message="An unexpected internal error occurred.",
                details={},
                correlation_id=corr_id,
            )
        )
        return JSONResponse(
            status_code=500,
            content=body.model_dump(),
            headers={"X-Correlation-ID": corr_id},
        )
