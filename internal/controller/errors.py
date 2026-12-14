import logging
from datetime import UTC, datetime
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from internal.domain.errors import (
    AlreadyExistsError, ConflictError, DomainError, InvalidInputError, NotFoundError,
    UnauthorizedError, ForbiddenError,
)


logger = logging.getLogger(__name__)


def error_response(request: Request, status: int, code: str, message: str, details=None):
    request_id = request.state.request_id
    logger.warning("HTTP %s %s", status, code)
    headers = {"X-Request-ID": request_id}
    if status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    return JSONResponse(status_code=status, headers=headers, content={
        "error": {
            "code": code, "message": message, "details": details or [],
            "requestId": request_id, "timestamp": datetime.now(UTC).isoformat(),
        },
    })


def internal_error(request: Request, error: Exception):
    logger.error("Необработанная ошибка", exc_info=(type(error), error, error.__traceback__))
    return error_response(request, 500, "INTERNAL_ERROR", "internal server error")


def install_error_handlers(app: FastAPI) -> None:
    from internal.controller.middleware import RequestIdMiddleware
    app.add_middleware(RequestIdMiddleware)
    original_openapi = app.openapi

    def openapi():
        schema = original_openapi()
        for path in schema["paths"].values():
            for operation in path.values():
                if not isinstance(operation, dict) or "responses" not in operation:
                    continue
                responses = operation["responses"]
                if "200" in responses and any(p.get("name") == "cursor" for p in operation.get("parameters", [])):
                    responses["200"].setdefault("headers", {})["X-Next-Cursor"] = {
                        "description": "Передайте значение как cursor для следующей страницы",
                        "schema": {"type": "string"},
                    }
                responses.pop("422", None)
                for code, response in responses.items():
                    response.setdefault("headers", {})["X-Request-ID"] = {
                        "description": "Уникальный идентификатор запроса",
                        "schema": {"type": "string", "format": "uuid"},
                    }
        return schema

    app.openapi = openapi

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, error: DomainError):
        mappings = (
            (UnauthorizedError, 401, "UNAUTHORIZED"),
            (ForbiddenError, 403, "FORBIDDEN"),
            (InvalidInputError, 400, "INVALID_INPUT"),
            (NotFoundError, 404, "NOT_FOUND"),
            (AlreadyExistsError, 409, "CONFLICT"),
            (ConflictError, 409, "CONFLICT"),
        )
        for error_type, status, code in mappings:
            if isinstance(error, error_type):
                return error_response(request, status, code, str(error))
        return internal_error(request, error)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError):
        errors = error.errors()
        malformed_types = {
            "json_invalid", "extra_forbidden", "body_type_error", "model_attributes_type",
            "dict_type", "list_type", "string_type", "decimal_type", "decimal_parsing",
            "int_type", "int_parsing", "float_type", "float_parsing", "uuid_type",
            "datetime_type",
        }
        malformed = any(
            item["loc"] and item["loc"][0] == "body" and item["type"] in malformed_types
            for item in errors
        )
        details = []
        for item in errors:
            loc = item["loc"]
            field = ".".join(map(str, loc[1:])) or "body"
            # Do not expose rejected values, validator context or exception text.
            issue = ("unknown field" if item["type"] == "extra_forbidden" else
                     "invalid JSON syntax" if item["type"] == "json_invalid" else
                     "invalid value type" if item["type"] in malformed_types else item["msg"])
            details.append({"field": field, "issue": issue})
        code = "MALFORMED_JSON" if malformed else "VALIDATION_ERROR"
        return error_response(request, 400, code,
                              "request body is not valid JSON for this operation" if malformed
                              else "request validation failed", details)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException):
        status = HTTPStatus(error.status_code)
        code = "NOT_FOUND" if error.status_code == 404 else status.name
        response = error_response(request, error.status_code, code, status.phrase)
        if error.headers:
            response.headers.update(error.headers)
        return response

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, error: Exception):
        return internal_error(request, error)
