import logging
from time import sleep

from psycopg import Error as PsycopgError
from psycopg_pool import ConnectionPool, PoolTimeout


logger = logging.getLogger(__name__)


class DatabasePool:
    """PostgreSQL connection pool with bounded startup retries."""

    def __init__(self, dsn: str, max_connections: int, max_attempts: int = 10) -> None:
        self._max_attempts = max_attempts
        self._pool = ConnectionPool(
            conninfo=dsn,
            min_size=1,
            max_size=max_connections,
            kwargs={"autocommit": True},
            open=False,
        )

    def connect(self) -> None:
        self._pool.open()
        for attempt in range(1, self._max_attempts + 1):
            try:
                self._pool.wait(timeout=3)
                logger.info("Database connection pool is ready")
                return
            except PoolTimeout as error:
                if attempt == self._max_attempts:
                    self._pool.close()
                    raise RuntimeError(
                        f"Database is unavailable after {self._max_attempts} attempts"
                    ) from error
                delay = min(attempt, 5)
                logger.warning(
                    "Database connection attempt %s/%s failed; retrying in %ss",
                    attempt,
                    self._max_attempts,
                    delay,
                )
                sleep(delay)

    def is_available(self) -> bool:
        try:
            with self._pool.connection(timeout=2) as connection:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1")
                    return cursor.fetchone() == (1,)
        except (PsycopgError, PoolTimeout):
            logger.warning("Database health check failed", exc_info=True)
            return False

    def connection(self):
        """Borrow a connection and return it to the pool after the context exits."""
        return self._pool.connection(timeout=3)

    def close(self) -> None:
        self._pool.close()
