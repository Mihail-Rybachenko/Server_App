from uuid import UUID
from datetime import datetime

from psycopg import Error as PsycopgError

from internal.domain.errors import ConflictError, NotFoundError
from internal.domain.models import Event
from internal.repository.database import DatabasePool
from internal.repository.postgres.common import normalize_pagination, raise_domain_error


def _event_from_row(row: tuple) -> Event:
    return Event(
        id=row[0],
        venue_id=row[1],
        organizer_id=row[2],
        title=row[3],
        description=row[4],
        starts_at=row[5],
        price=row[6],
        status=row[7],
        created_at=row[8],
        ends_at=row[9],
    )


class PostgresEventRepository:
    def cancel(self, event_id: UUID | str, expected_status: str, now: datetime) -> Event:
        query = """
            UPDATE events SET status = 'cancelled'
            WHERE id = %s::uuid AND status = %s AND starts_at > %s
            RETURNING id, venue_id, organizer_id, title, description,
                      starts_at, price, status, created_at, ends_at
        """
        try:
            with self._database.connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(query, (event_id, expected_status, now))
                    row = cursor.fetchone()
        except PsycopgError as error:
            raise_domain_error(error)
        if row is None:
            self.get_by_id(event_id)
            raise ConflictError("Состояние мероприятия изменилось или оно уже началось")
        return _event_from_row(row)

    def __init__(self, database: DatabasePool) -> None:
        self._database = database

    def create(self, event: Event) -> Event:
        query = """
            INSERT INTO events (
                venue_id, organizer_id, title, description, starts_at, price, status, ends_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, venue_id, organizer_id, title, description,
                      starts_at, price, status, created_at, ends_at
        """
        parameters = (
            event.venue_id,
            event.organizer_id,
            event.title,
            event.description,
            event.starts_at,
            event.price,
            event.status,
            event.ends_at,
        )
        try:
            with self._database.connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(query, parameters)
                    row = cursor.fetchone()
        except PsycopgError as error:
            raise_domain_error(error)
        if row is None:
            raise NotFoundError("created event was not returned")
        return _event_from_row(row)

    def get_by_id(self, event_id: UUID | str) -> Event:
        query = """
            SELECT id, venue_id, organizer_id, title, description,
                   starts_at, price, status, created_at, ends_at
            FROM events
            WHERE id = %s::uuid
        """
        try:
            with self._database.connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(query, (event_id,))
                    row = cursor.fetchone()
        except PsycopgError as error:
            raise_domain_error(error)
        if row is None:
            raise NotFoundError("event not found")
        return _event_from_row(row)

    def list(self, limit: int, offset: int, *, organizer_id: UUID | None = None, after=None) -> list[Event]:
        limit, offset = normalize_pagination(limit, offset)
        condition = "AND (created_at,id)<(%s,%s)" if after else ""
        query = f"""
            SELECT id, venue_id, organizer_id, title, description,
                   starts_at, price, status, created_at, ends_at
            FROM events
            WHERE (%s::uuid IS NULL OR organizer_id = %s::uuid)
            {condition}
            ORDER BY created_at DESC, id DESC
            LIMIT %s OFFSET %s
        """
        try:
            with self._database.connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(query, (organizer_id, organizer_id, *(after or ()), limit, offset))
                    rows = cursor.fetchall()
        except PsycopgError as error:
            raise_domain_error(error)
        return [_event_from_row(row) for row in rows]

    def delete(self, event_id: UUID | str) -> None:
        try:
            with self._database.connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute("DELETE FROM events WHERE id = %s::uuid", (event_id,))
                    affected_rows = cursor.rowcount
        except PsycopgError as error:
            raise_domain_error(error)
        if affected_rows == 0:
            raise NotFoundError("event not found")
