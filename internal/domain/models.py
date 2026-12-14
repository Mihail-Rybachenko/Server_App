from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID


UserRole = Literal["user", "organizer", "admin"]
EventStatus = Literal["draft", "published", "cancelled", "finished"]


@dataclass(frozen=True, slots=True)
class Actor:
    user_id: UUID
    role: UserRole
    session_id: UUID | None = None


@dataclass(slots=True)
class User:
    email: str
    password_hash: str
    full_name: str
    role: UserRole = "user"
    id: UUID | None = None
    created_at: datetime | None = None

    def to_public_dict(self) -> dict[str, Any]:
        """Return fields safe to expose through an API."""
        return {
            "id": self.id,
            "email": self.email,
            "full_name": self.full_name,
            "role": self.role,
            "created_at": self.created_at,
        }


@dataclass(slots=True)
class Venue:
    name: str
    address: str
    id: UUID | None = None
    created_at: datetime | None = None


@dataclass(slots=True)
class Event:
    venue_id: UUID
    organizer_id: UUID
    title: str
    starts_at: datetime
    price: Decimal
    description: str | None = None
    status: EventStatus = "draft"
    id: UUID | None = None
    created_at: datetime | None = None
    ends_at: datetime | None = None
