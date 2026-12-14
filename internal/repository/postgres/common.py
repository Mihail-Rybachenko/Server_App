from typing import NoReturn

from psycopg import Error as PsycopgError
from psycopg.errors import (
    CheckViolation,
    ForeignKeyViolation,
    InvalidTextRepresentation,
    NotNullViolation,
    UniqueViolation,
)

from internal.domain.errors import (
    AlreadyExistsError,
    ConflictError,
    InvalidInputError,
    RepositoryError,
)


DEFAULT_LIMIT = 20
MAX_LIMIT = 100


def normalize_pagination(limit: int, offset: int) -> tuple[int, int]:
    if limit <= 0 or limit > MAX_LIMIT:
        limit = DEFAULT_LIMIT
    if offset < 0:
        offset = 0
    return limit, offset


def raise_domain_error(error: PsycopgError) -> NoReturn:
    if isinstance(error, UniqueViolation):
        raise AlreadyExistsError("unique value already exists") from error
    if isinstance(error, ForeignKeyViolation):
        raise ConflictError("operation conflicts with related data") from error
    if isinstance(error, (CheckViolation, InvalidTextRepresentation, NotNullViolation)):
        raise InvalidInputError("input violates a database constraint") from error
    raise RepositoryError("database operation failed") from error
