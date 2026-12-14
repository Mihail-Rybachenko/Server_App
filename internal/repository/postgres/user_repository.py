from uuid import UUID

from psycopg import Error as PsycopgError

from internal.domain.errors import NotFoundError
from internal.domain.models import User
from internal.repository.database import DatabasePool
from internal.repository.postgres.common import normalize_pagination, raise_domain_error


def _user_from_row(row: tuple) -> User:
    return User(
        id=row[0],
        email=row[1],
        password_hash=row[2],
        full_name=row[3],
        role=row[4],
        created_at=row[5],
    )


class PostgresUserRepository:
    def __init__(self, database: DatabasePool) -> None:
        self._database = database

    def create(self, user: User) -> User:
        query = """
            INSERT INTO users (email, password_hash, full_name, role)
            VALUES (%s, %s, %s, %s)
            RETURNING id, email, password_hash, full_name, role, created_at
        """
        try:
            with self._database.connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        query,
                        (user.email, user.password_hash, user.full_name, user.role),
                    )
                    row = cursor.fetchone()
        except PsycopgError as error:
            raise_domain_error(error)
        if row is None:
            raise NotFoundError("created user was not returned")
        return _user_from_row(row)

    def get_by_id(self, user_id: UUID | str) -> User:
        query = """
            SELECT id, email, password_hash, full_name, role, created_at
            FROM users
            WHERE id = %s::uuid
        """
        try:
            with self._database.connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(query, (user_id,))
                    row = cursor.fetchone()
        except PsycopgError as error:
            raise_domain_error(error)
        if row is None:
            raise NotFoundError("user not found")
        return _user_from_row(row)

    def get_by_email(self, email: str) -> User:
        query = """
            SELECT id, email, password_hash, full_name, role, created_at
            FROM users
            WHERE lower(email) = lower(%s)
        """
        try:
            with self._database.connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(query, (email,))
                    row = cursor.fetchone()
        except PsycopgError as error:
            raise_domain_error(error)
        if row is None:
            raise NotFoundError("user not found")
        return _user_from_row(row)

    def list(self, limit: int, offset: int) -> list[User]:
        limit, offset = normalize_pagination(limit, offset)
        query = """
            SELECT id, email, password_hash, full_name, role, created_at
            FROM users
            ORDER BY created_at DESC, id DESC
            LIMIT %s OFFSET %s
        """
        try:
            with self._database.connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(query, (limit, offset))
                    rows = cursor.fetchall()
        except PsycopgError as error:
            raise_domain_error(error)
        return [_user_from_row(row) for row in rows]

    def delete(self, user_id: UUID | str) -> None:
        try:
            with self._database.connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute("DELETE FROM users WHERE id = %s::uuid", (user_id,))
                    affected_rows = cursor.rowcount
        except PsycopgError as error:
            raise_domain_error(error)
        if affected_rows == 0:
            raise NotFoundError("user not found")
