from uuid import UUID

from psycopg import Error as PsycopgError

from internal.domain.errors import InvalidInputError, NotFoundError
from internal.domain.models import Venue
from internal.repository.database import DatabasePool
from internal.repository.postgres.common import normalize_pagination, raise_domain_error


def _venue_from_row(row: tuple) -> Venue:
    return Venue(id=row[0], name=row[1], address=row[2], created_at=row[3])


class PostgresVenueRepository:
    def __init__(self, database: DatabasePool) -> None:
        self._database = database

    def create(self, venue: Venue) -> Venue:
        query = """
            INSERT INTO venues (name, address)
            VALUES (%s, %s)
            RETURNING id, name, address, created_at
        """
        try:
            with self._database.connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(query, (venue.name, venue.address))
                    row = cursor.fetchone()
        except PsycopgError as error:
            raise_domain_error(error)
        if row is None:
            raise NotFoundError("created venue was not returned")
        return _venue_from_row(row)

    def get_by_id(self, venue_id: UUID | str) -> Venue:
        query = """
            SELECT id, name, address, created_at
            FROM venues
            WHERE id = %s::uuid
        """
        try:
            with self._database.connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(query, (venue_id,))
                    row = cursor.fetchone()
        except PsycopgError as error:
            raise_domain_error(error)
        if row is None:
            raise NotFoundError("venue not found")
        return _venue_from_row(row)

    def list(self, limit: int, offset: int, *, after=None) -> list[Venue]:
        limit, offset = normalize_pagination(limit, offset)
        condition = "WHERE (created_at,id)<(%s,%s)" if after else ""
        query = f"""
            SELECT id, name, address, created_at
            FROM venues
            {condition}
            ORDER BY created_at DESC, id DESC
            LIMIT %s OFFSET %s
        """
        try:
            with self._database.connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(query, (*(after or ()), limit, offset))
                    rows = cursor.fetchall()
        except PsycopgError as error:
            raise_domain_error(error)
        return [_venue_from_row(row) for row in rows]

    def update(self, venue: Venue) -> Venue:
        if venue.id is None:
            raise InvalidInputError("venue id is required")
        query = "UPDATE venues SET name = %s, address = %s WHERE id = %s::uuid"
        try:
            with self._database.connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(query, (venue.name, venue.address, venue.id))
                    affected_rows = cursor.rowcount
        except PsycopgError as error:
            raise_domain_error(error)
        if affected_rows == 0:
            raise NotFoundError("venue not found")
        return self.get_by_id(venue.id)

    def delete(self, venue_id: UUID | str) -> None:
        try:
            with self._database.connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute("DELETE FROM venues WHERE id = %s::uuid", (venue_id,))
                    affected_rows = cursor.rowcount
        except PsycopgError as error:
            raise_domain_error(error)
        if affected_rows == 0:
            raise NotFoundError("venue not found")
