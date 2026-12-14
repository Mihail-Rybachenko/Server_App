from dataclasses import dataclass
from time import monotonic
from typing import Literal, Protocol


class DatabaseHealthChecker(Protocol):
    def is_available(self) -> bool: ...


@dataclass(frozen=True)
class HealthStatus:
    status: Literal["pass", "unavailable"]
    db: Literal["up", "down"]
    app: str
    version: str
    environment: str
    uptime: float


class HealthService:
    """Report application and database readiness without depending on HTTP."""

    def __init__(
        self,
        app_name: str,
        version: str,
        environment: str,
        database: DatabaseHealthChecker,
    ) -> None:
        self._app_name = app_name
        self._version = version
        self._environment = environment
        self._database = database
        self._started_at = monotonic()

    def get_status(self) -> HealthStatus:
        database_is_available = self._database.is_available()
        return HealthStatus(
            status="pass" if database_is_available else "unavailable",
            db="up" if database_is_available else "down",
            app=self._app_name,
            version=self._version,
            environment=self._environment,
            uptime=round(monotonic() - self._started_at, 3),
        )
