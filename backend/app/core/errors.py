from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppError(Exception):
    """Expected, client-facing error with a stable machine-readable code."""

    def __init__(self, status_code: int, code: str, message: str):
        self.status_code = status_code
        self.code = code
        self.message = message


def _body(code: str, message: str, errors: list | None = None) -> dict:
    body = {"success": False, "code": code, "message": message}
    if errors:
        body["errors"] = errors
    return body


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError):
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
        return JSONResponse(
            _body(exc.code, exc.message), status_code=exc.status_code, headers=headers
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        errors = []
        for e in exc.errors():
            loc = [str(p) for p in e["loc"] if p not in ("body", "query", "path")]
            msg = e["msg"].removeprefix("Value error, ")
            errors.append({"field": ".".join(loc) or "body", "message": msg})
        return JSONResponse(
            _body("VALIDATION_ERROR", "Invalid or missing input", errors),
            status_code=422,
        )

    @app.exception_handler(RateLimitExceeded)
    async def rate_limited(_: Request, __: RateLimitExceeded):
        return JSONResponse(
            _body("RATE_LIMITED", "Too many attempts. Try again later"),
            status_code=429,
            # Limits are per-minute, so waiting 60s is always enough.
            headers={"Retry-After": "60"},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException):
        code = "NOT_FOUND" if exc.status_code == 404 else "HTTP_ERROR"
        return JSONResponse(_body(code, str(exc.detail)), status_code=exc.status_code)

    @app.exception_handler(PoolTimeoutError)  # no free DB connection within pool_timeout
    @app.exception_handler(OperationalError)  # database unreachable / restarting
    async def db_unavailable(_: Request, exc: Exception):
        import logging

        logging.getLogger("uvicorn.error").error("Database unavailable: %s", type(exc).__name__)
        return JSONResponse(
            _body("SERVICE_UNAVAILABLE", "Service is busy. Please try again shortly"),
            status_code=503,
            headers={"Retry-After": "5"},
        )

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception):
        # Never leak internals. Log server-side (real projects: logging/Sentry).
        import logging

        logging.getLogger("uvicorn.error").exception("Unhandled error", exc_info=exc)
        return JSONResponse(
            _body("SERVER_ERROR", "Something went wrong"), status_code=500
        )
