import logging
from datetime import UTC, datetime

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from internal.domain.errors import (
    AlreadyExistsError, ConflictError, DomainError, InvalidInputError, NotFoundError,
)


def install_error_handlers(app: FastAPI) -> None:
    def response(status: int, code: str, message: str):
        return JSONResponse(status_code=status, content={
            "code": code, "message": message, "timestamp": datetime.now(UTC).isoformat(),
        })

    @app.exception_handler(DomainError)
    async def domain_error(_: Request, error: DomainError):
        mappings = (
            (InvalidInputError, 400, "INVALID_INPUT"),
            (NotFoundError, 404, "NOT_FOUND"),
            (AlreadyExistsError, 409, "ALREADY_EXISTS"),
            (ConflictError, 409, "CONFLICT"),
        )
        for error_type, status, code in mappings:
            if isinstance(error, error_type):
                return response(status, code, str(error))
        logging.getLogger(__name__).error("Ошибка хранилища", exc_info=error)
        return response(500, "INTERNAL_ERROR", "Внутренняя ошибка сервера")

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, error: RequestValidationError):
        # Do not echo request values: they may contain secrets.
        fields = ", ".join(".".join(map(str, item["loc"])) for item in error.errors())
        return response(400, "INVALID_INPUT", "Некорректные поля: " + fields)

    @app.exception_handler(Exception)
    async def unexpected_error(_: Request, error: Exception):
        logging.getLogger(__name__).error("Необработанная ошибка", exc_info=error)
        return response(500, "INTERNAL_ERROR", "Внутренняя ошибка сервера")
