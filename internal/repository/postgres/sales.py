from contextlib import contextmanager

from psycopg import Error
from psycopg.rows import dict_row

from internal.domain.errors import ConflictError, NotFoundError
from internal.repository.postgres.common import raise_domain_error


class SalesRepository:
    def __init__(self, database):
        self.database = database

    @contextmanager
    def transaction(self):
        try:
            with self.database.connection() as conn, conn.transaction():
                with conn.cursor(row_factory=dict_row) as cur:
                    yield SalesTransaction(cur)
        except Error as exc:
            raise_domain_error(exc)


class SalesTransaction:
    def __init__(self, cursor):
        self.cur = cursor

    def add_row(self, venue_id, label, count):
        return self.cur.execute("""
            INSERT INTO seats (venue_id,row_label,seat_number)
            SELECT %s,%s,n FROM generate_series(1,%s) n
            RETURNING id,row_label,seat_number
        """, (venue_id, label, count)).fetchall()

    def publish(self, event_id):
        row = self.cur.execute("""
            UPDATE events SET status='published'
            WHERE id=%s AND status='draft' AND starts_at>now()
              AND EXISTS (SELECT FROM seats WHERE venue_id=events.venue_id)
            RETURNING *
        """, (event_id,)).fetchone()
        if not row:
            raise ConflictError("Нужен будущий черновик и площадка с местами")
        return row

    def catalog(self, limit, after):
        condition = "AND (created_at,id)<(%s,%s)" if after else ""
        return self.cur.execute(f"""
            SELECT * FROM events WHERE status='published' AND starts_at>now()
            {condition} ORDER BY created_at DESC,id DESC LIMIT %s
        """, (*(after or ()), limit)).fetchall()

    def available(self, event_id):
        return self.cur.execute("""
            SELECT s.id,s.row_label,s.seat_number FROM seats s
            JOIN events e ON e.venue_id=s.venue_id
            WHERE e.id=%s AND e.status='published' AND e.starts_at>now()
            AND NOT EXISTS (SELECT FROM tickets t WHERE t.event_id=e.id
                            AND t.seat_id=s.id AND t.status<>'cancelled')
            ORDER BY s.row_label,s.seat_number
        """, (event_id,)).fetchall()

    def lock_event(self, event_id):
        row = self.cur.execute("""
            SELECT venue_id,price,status,starts_at>clock_timestamp() AS future
            FROM events WHERE id=%s FOR SHARE
        """, (event_id,)).fetchone()
        if not row:
            raise NotFoundError("event not found")
        return row

    def sell(self, event_id, venue_id, seat_id, buyer, price):
        ticket = self.cur.execute("""
            INSERT INTO tickets (event_id,seat_id,user_id,price_paid,status)
            SELECT %s,id,%s,%s,'paid' FROM seats WHERE id=%s AND venue_id=%s
            RETURNING id,event_id,seat_id,price_paid,status,created_at
        """, (event_id, buyer, price, seat_id, venue_id)).fetchone()
        if not ticket:
            raise NotFoundError("На этой площадке нет такого места")
        return ticket

    def tickets(self, buyer, limit, after):
        condition = "AND (t.created_at,t.id)<(%s,%s)" if after else ""
        return self.cur.execute(f"""
            SELECT t.id,t.event_id,t.seat_id,t.price_paid,t.status,t.created_at,
                   e.title,e.starts_at,s.row_label,s.seat_number,v.name AS venue
            FROM tickets t JOIN events e ON e.id=t.event_id
            JOIN seats s ON s.id=t.seat_id JOIN venues v ON v.id=s.venue_id
            WHERE t.user_id=%s {condition}
            ORDER BY t.created_at DESC,t.id DESC LIMIT %s
        """, (buyer, *(after or ()), limit)).fetchall()

    def audit(self, limit, before):
        return self.cur.execute("""
            SELECT * FROM admin_audit WHERE id<%s ORDER BY id DESC LIMIT %s
        """, (before, limit)).fetchall()
