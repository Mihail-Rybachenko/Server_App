class DomainError(Exception):
    """Base exception for errors meaningful to the application domain."""


class NotFoundError(DomainError):
    """Requested entity does not exist."""


class AlreadyExistsError(DomainError):
    """A unique domain value is already in use."""


class ConflictError(DomainError):
    """Operation conflicts with related domain data."""


class InvalidInputError(DomainError):
    """Input violates a domain or database constraint."""


class RepositoryError(DomainError):
    """Unexpected data access failure."""


class UnauthorizedError(DomainError):
    """Authentication failed or credentials are missing."""


class ForbiddenError(DomainError):
    """An authenticated actor lacks permission."""
