from uuid import uuid4

from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError


class ApiError(Exception):
    def __init__(self, status, code, message, *, headers=None, **details):
        self.status = status
        self.code = code
        self.message = message
        self.headers = headers or {}
        self.details = details


def invalid_credentials():
    return ApiError(401, "invalid_credentials", "Check your sign-in credentials.",
                    headers={"WWW-Authenticate": "Bearer"})


def temporarily_unavailable():
    return ApiError(503, "service_unavailable", "The backup service is temporarily unavailable.")


def register_errors(app):
    @app.middleware("http")
    async def request_metadata(request, call_next):
        request.state.request_id = uuid4()
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Request-ID"] = str(request.state.request_id)
        return response

    @app.exception_handler(ApiError)
    async def api_error(request, error):
        return JSONResponse(
            status_code=error.status,
            headers=error.headers,
            content={
                "code": error.code,
                "message": error.message,
                "request_id": str(request.state.request_id),
                **error.details,
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, _error):
        return await api_error(request, ApiError(422, "invalid_request", "Check the request fields."))

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request, _error):
        return await api_error(request, temporarily_unavailable())
