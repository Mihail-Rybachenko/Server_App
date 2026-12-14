import secrets
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from internal.domain.errors import InvalidInputError, NotFoundError, UnauthorizedError
from internal.domain.models import Actor, User
from internal.repository.interfaces import UserRepository


class TokenManager:
    def __init__(self, secret: str, ttl: int, clock: Callable[[], datetime] | None = None):
        if len(secret) < 32 or not 1 <= ttl <= 86400:
            raise ValueError("JWT requires a secret of at least 32 characters and TTL 1..86400")
        self._secret = secret
        self.ttl = ttl
        self._clock = clock or (lambda: datetime.now(UTC))

    def issue(self, user: User, session_id=None) -> str:
        now = int(self._clock().timestamp())
        return jwt.encode({
            "sub": str(user.id), "userId": str(user.id), "role": user.role,
            **({"sid": str(session_id)} if session_id else {}),
            "jti": secrets.token_hex(16), "iat": now, "exp": now + self.ttl,
        }, self._secret, algorithm="HS256")

    def parse(self, token: str) -> Actor:
        try:
            if len(token) > 8192:
                raise ValueError("oversized token")
            claims = jwt.decode(token, self._secret, algorithms=["HS256"],
                                options={"require": ["sub", "userId", "role", "iat", "exp"]})
            if claims["role"] not in ("user", "organizer", "admin"):
                raise ValueError("invalid role")
            if claims["userId"] != claims["sub"]:
                raise ValueError("inconsistent identity")
            if type(claims["iat"]) is not int or type(claims["exp"]) is not int:
                raise ValueError("invalid timestamp type")
            if not 0 < claims["exp"] - claims["iat"] <= 86400:
                raise ValueError("invalid validity period")
            return Actor(UUID(claims["sub"]), claims["role"], UUID(str(claims["sid"])) if "sid" in claims else None)
        except (jwt.PyJWTError, ValueError, TypeError, KeyError) as error:
            raise UnauthorizedError("invalid or expired token") from error


class AuthService:
    def __init__(self, users: UserRepository, tokens: TokenManager,
                 hasher: PasswordHasher | None = None, *, sessions=None):
        self.sessions = sessions
        self._users, self.tokens = users, tokens
        self._hasher = hasher or PasswordHasher()
        self._dummy_hash = self._hasher.hash(secrets.token_urlsafe(32))

    def register(self, email: str, password: str, full_name: str) -> User:
        email, full_name = email.strip().lower(), full_name.strip()
        if not 8 <= len(password) <= 128 or not password.strip():
            raise InvalidInputError("password must contain 8 to 128 characters")
        if not full_name or len(full_name) > 100:
            raise InvalidInputError("full_name must contain 1 to 100 characters")
        # The unique DB index resolves concurrent registrations atomically.
        return self._users.create(User(
            email=email, password_hash=self._hasher.hash(password),
            full_name=full_name, role="user",
        ))

    def login(self, email: str, password: str) -> tuple[str, str | None]:
        try:
            user = self._users.get_by_email(email.strip().lower())
        except NotFoundError:
            user = None
        hashed = user.password_hash if user else self._dummy_hash
        try:
            valid = self._hasher.verify(hashed, password)
        except (VerificationError, InvalidHashError):
            valid = False
        if user is None or not valid:
            raise UnauthorizedError("invalid email or password")
        if self.sessions is None:
            return self.tokens.issue(user), None
        refresh = secrets.token_urlsafe(48)
        sid = self.sessions.start(user, refresh)
        return self.tokens.issue(user, sid), refresh

    def refresh(self, previous: str):
        refresh = secrets.token_urlsafe(48)
        pair = self.sessions.rotate(previous, refresh) if self.sessions else None
        if not pair:
            raise UnauthorizedError("invalid or expired token")
        sid, user_id = pair
        return self.tokens.issue(self._users.get_by_id(user_id), sid), refresh

    def logout(self, refresh: str):
        if self.sessions:
            self.sessions.revoke(refresh)

    def authenticate(self, token: str) -> Actor:
        actor = self.tokens.parse(token)
        try:
            current = self._users.get_by_id(actor.user_id)
        except NotFoundError as error:
            raise UnauthorizedError("invalid or expired token") from error
        # Deleted accounts and changed roles require a new login.
        if current.role != actor.role or (self.sessions and not self.sessions.active(actor)):
            raise UnauthorizedError("invalid or expired token")
        return actor

    def profile(self, actor: Actor) -> User:
        return self._users.get_by_id(actor.user_id)
