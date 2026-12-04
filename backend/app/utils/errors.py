"""
Consistent Error Handling for CampaignIQ FastAPI Application.
Formats API errors using {"status": "error", "message": ..., "errors": ...}
to remain 100% compatible with the existing frontend and test expectations.
"""

from typing import Any, Dict, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class APIError(Exception):
    """Structured API error carrying HTTP status code, message, and optional field errors."""

    def __init__(
        self,
        message: str,
        status_code: int = 400,
        errors: Optional[Dict[str, Any]] = None,
    ):
        self.message = message
        self.status_code = status_code
        self.errors = errors
        super().__init__(message)


def register_exception_handlers(app: FastAPI) -> None:
    """Registers global exception handlers on the FastAPI application."""

    @app.exception_handler(APIError)
    async def api_error_handler(request: Request, exc: APIError):
        payload: Dict[str, Any] = {
            "status": "error",
            "message": exc.message,
        }
        if exc.errors:
            payload["errors"] = exc.errors
        return JSONResponse(status_code=exc.status_code, content=payload)

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        detail = exc.detail
        if isinstance(detail, dict):
            payload = {"status": "error", **detail}
            if "message" not in payload:
                payload["message"] = str(detail)
        else:
            payload = {"status": "error", "message": str(detail)}
        return JSONResponse(status_code=exc.status_code, content=payload)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        field_errors: Dict[str, str] = {}
        messages = []
        for err in exc.errors():
            loc = [str(part) for part in err.get("loc", []) if part not in ("body", "query", "path")]
            field = ".".join(loc) if loc else "request"
            msg = err.get("msg", "Invalid value")
            field_errors[field] = msg
            messages.append(f"{field}: {msg}")

        return JSONResponse(
            status_code=400,
            content={
                "status": "error",
                "message": "; ".join(messages) if messages else "Request validation failed.",
                "errors": field_errors,
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        return JSONResponse(
            status_code=500,
            content={
                "status": "error",
                "message": "Internal Server Error",
            },
        )
