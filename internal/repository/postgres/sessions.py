from hashlib import sha256


def digest(value: str) -> bytes:
    return sha256(value.encode()).digest()


class Sessions:
    def __init__(self, database):
        self.database = database

    def start(self, user, secret):
        with self.database.connection() as conn, conn.transaction():
            conn.execute("DELETE FROM sessions WHERE expires_at <= now()")
            return conn.execute(
                "INSERT INTO sessions(user_id, role, digest) VALUES (%s,%s,%s) RETURNING id",
                (user.id, user.role, digest(secret)),
            ).fetchone()[0]

    def rotate(self, old, new):
        with self.database.connection() as conn:
            return conn.execute("""
                UPDATE sessions s SET digest=%s FROM users u
                WHERE s.digest=%s AND s.expires_at>now() AND s.user_id=u.id AND s.role=u.role
                RETURNING s.id, s.user_id
            """, (digest(new), digest(old))).fetchone()

    def active(self, actor):
        with self.database.connection() as conn:
            return conn.execute("""
                SELECT 1 FROM sessions WHERE id=%s AND user_id=%s AND role=%s AND expires_at>now()
            """, (actor.session_id, actor.user_id, actor.role)).fetchone() is not None

    def revoke(self, secret):
        with self.database.connection() as conn:
            conn.execute("DELETE FROM sessions WHERE digest=%s", (digest(secret),))
